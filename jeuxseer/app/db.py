"""SQLite (aiosqlite) : connexion, migrations et accès aux données."""
from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

import aiosqlite

log = logging.getLogger(__name__)

# Statuts persistés d'une demande
SENT, DOWNLOADING, COMPLETED = "sent", "downloading", "completed"
ACTIVE_STATUSES = (SENT, DOWNLOADING, COMPLETED)

MIGRATIONS: list[str] = [
    # v1
    """
    CREATE TABLE root_folders (
      id          INTEGER PRIMARY KEY,
      path        TEXT NOT NULL UNIQUE,
      is_default  INTEGER NOT NULL DEFAULT 0,
      created_at  TEXT NOT NULL
    );
    CREATE UNIQUE INDEX root_folders_one_default ON root_folders(is_default) WHERE is_default = 1;

    -- Une demande = un jeu sur une console (Zelda sur Wii et sur GameCube : deux demandes)
    CREATE TABLE requests (
      id              INTEGER PRIMARY KEY,
      igdb_id         INTEGER NOT NULL,
      platform        TEXT NOT NULL,
      title           TEXT NOT NULL,
      cover_id        TEXT,
      year            INTEGER,
      root_folder_id  INTEGER NOT NULL REFERENCES root_folders(id),
      destination     TEXT NOT NULL,
      status          TEXT NOT NULL,
      source          TEXT,
      infohash        TEXT UNIQUE,
      torrent_title   TEXT,
      indexer         TEXT,
      size_bytes      INTEGER,
      content_name    TEXT,
      created_at      TEXT NOT NULL,
      sent_at         TEXT,
      completed_at    TEXT,
      updated_at      TEXT NOT NULL,
      UNIQUE(igdb_id, platform)
    );
    CREATE INDEX requests_status ON requests(status);

    CREATE TABLE request_events (
      id          INTEGER PRIMARY KEY,
      request_id  INTEGER NOT NULL REFERENCES requests(id) ON DELETE CASCADE,
      at          TEXT NOT NULL,
      kind        TEXT NOT NULL,
      message     TEXT NOT NULL
    );
    CREATE INDEX request_events_request ON request_events(request_id, id);

    CREATE TABLE users (
      id            INTEGER PRIMARY KEY,
      username      TEXT NOT NULL UNIQUE COLLATE NOCASE,
      password_hash TEXT NOT NULL,
      created_at    TEXT NOT NULL,
      updated_at    TEXT NOT NULL
    );
    CREATE TABLE sessions (
      token_hash  TEXT PRIMARY KEY,
      user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      created_at  TEXT NOT NULL,
      expires_at  TEXT NOT NULL
    );
    """,
    # v2 : packs de console. Plusieurs demandes peuvent partager un torrent (chacune son
    # jeu dans le pack) : infohash n'est plus unique ; `files` = [[index, taille], …] du pack.
    """
    CREATE TABLE requests_v2 (
      id              INTEGER PRIMARY KEY,
      igdb_id         INTEGER NOT NULL,
      platform        TEXT NOT NULL,
      title           TEXT NOT NULL,
      cover_id        TEXT,
      year            INTEGER,
      root_folder_id  INTEGER NOT NULL REFERENCES root_folders(id),
      destination     TEXT NOT NULL,
      status          TEXT NOT NULL,
      source          TEXT,
      infohash        TEXT,
      files           TEXT,
      torrent_title   TEXT,
      indexer         TEXT,
      size_bytes      INTEGER,
      content_name    TEXT,
      created_at      TEXT NOT NULL,
      sent_at         TEXT,
      completed_at    TEXT,
      updated_at      TEXT NOT NULL,
      UNIQUE(igdb_id, platform)
    );
    INSERT INTO requests_v2 (id, igdb_id, platform, title, cover_id, year, root_folder_id, destination, status,
      source, infohash, torrent_title, indexer, size_bytes, content_name, created_at, sent_at, completed_at,
      updated_at)
    SELECT id, igdb_id, platform, title, cover_id, year, root_folder_id, destination, status,
      source, infohash, torrent_title, indexer, size_bytes, content_name, created_at, sent_at, completed_at,
      updated_at FROM requests;
    DROP TABLE requests;
    ALTER TABLE requests_v2 RENAME TO requests;
    CREATE INDEX requests_status ON requests(status);
    CREATE INDEX requests_infohash ON requests(infohash);
    """,
]


def now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class Database:
    def __init__(self, path: str):
        self.path = path
        self.conn: aiosqlite.Connection | None = None

    async def connect(self) -> None:
        conn = await aiosqlite.connect(self.path)
        conn.row_factory = aiosqlite.Row
        await conn.execute("PRAGMA foreign_keys = ON")
        await conn.execute("PRAGMA journal_mode = WAL")
        self.conn = conn
        await self.migrate()

    async def close(self) -> None:
        if self.conn:
            await self.conn.close()
            self.conn = None

    async def migrate(self) -> None:
        assert self.conn
        await self.conn.execute("CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT)")
        row = await self.fetchone("SELECT value FROM meta WHERE key = 'schema_version'")
        version = int(row["value"]) if row else 0
        # Reconstruction de table (v2) : sans ça, DROP TABLE effacerait l'historique en cascade.
        await self.conn.execute("PRAGMA foreign_keys = OFF")
        for i, script in enumerate(MIGRATIONS[version:], start=version + 1):
            log.info("Migration du schéma SQLite vers v%d", i)
            await self.conn.executescript(
                "BEGIN;\n" + script
                + f"\nINSERT INTO meta(key, value) VALUES('schema_version', '{i}') "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value;\nCOMMIT;"
            )
        await self.conn.execute("PRAGMA foreign_keys = ON")

    async def fetchone(self, sql: str, params: tuple | list = ()) -> dict | None:
        assert self.conn
        async with self.conn.execute(sql, params) as cur:
            row = await cur.fetchone()
        return dict(row) if row else None

    async def fetchall(self, sql: str, params: tuple | list = ()) -> list[dict]:
        assert self.conn
        async with self.conn.execute(sql, params) as cur:
            rows = await cur.fetchall()
        return [dict(r) for r in rows]

    async def execute(self, sql: str, params: tuple | list = ()) -> int:
        """Exécute et valide ; renvoie lastrowid."""
        assert self.conn
        cur = await self.conn.execute(sql, params)
        await self.conn.commit()
        return cur.lastrowid

    # ---- dossiers racine -------------------------------------------------
    async def seed_root(self, path: str) -> None:
        if not path or await self.fetchone("SELECT id FROM root_folders LIMIT 1"):
            return
        await self.execute("INSERT INTO root_folders(path, is_default, created_at) VALUES(?, 1, ?)", (path, now_iso()))
        log.info("Dossier racine initial créé depuis ROMS_DIR : %s", path)

    async def list_roots(self) -> list[dict]:
        return await self.fetchall("SELECT * FROM root_folders ORDER BY is_default DESC, path")

    async def get_root(self, root_id: int | None) -> dict | None:
        if root_id is None:
            return await self.fetchone("SELECT * FROM root_folders WHERE is_default = 1")
        return await self.fetchone("SELECT * FROM root_folders WHERE id = ?", (root_id,))

    # ---- demandes ----------------------------------------------------------
    async def get_request(self, request_id: int) -> dict | None:
        return await self.fetchone("SELECT * FROM requests WHERE id = ?", (request_id,))

    async def get_request_for(self, igdb_id: int, platform: str) -> dict | None:
        return await self.fetchone("SELECT * FROM requests WHERE igdb_id = ? AND platform = ?", (igdb_id, platform))

    async def requests_by_hash(self, infohash: str) -> list[dict]:
        return await self.fetchall("SELECT * FROM requests WHERE infohash = ?", (infohash.lower(),))

    async def requests_by_status(self, *statuses: str) -> list[dict]:
        marks = ",".join("?" * len(statuses))
        return await self.fetchall(
            f"SELECT * FROM requests WHERE status IN ({marks}) ORDER BY created_at DESC, id DESC", statuses)

    async def requests_for_games(self, ids: list[int]) -> dict[int, list[dict]]:
        if not ids:
            return {}
        marks = ",".join("?" * len(ids))
        rows = await self.fetchall(
            f"SELECT id, igdb_id, platform, status FROM requests WHERE igdb_id IN ({marks})", ids)
        out: dict[int, list[dict]] = {}
        for r in rows:
            out.setdefault(r["igdb_id"], []).append(r)
        return out

    async def update_request(self, request_id: int, **fields: Any) -> None:
        fields["updated_at"] = now_iso()
        cols = ", ".join(f"{k} = ?" for k in fields)
        await self.execute(f"UPDATE requests SET {cols} WHERE id = ?", (*fields.values(), request_id))

    async def insert_request(self, **fields: Any) -> int:
        ts = now_iso()
        fields.setdefault("created_at", ts)
        fields["updated_at"] = ts
        cols = ", ".join(fields)
        marks = ", ".join("?" * len(fields))
        return await self.execute(f"INSERT INTO requests({cols}) VALUES({marks})", tuple(fields.values()))

    async def add_event(self, request_id: int, kind: str, message: str) -> None:
        await self.execute("INSERT INTO request_events(request_id, at, kind, message) VALUES(?, ?, ?, ?)",
                           (request_id, now_iso(), kind, message))

    async def events(self, request_id: int, limit: int = 50) -> list[dict]:
        return await self.fetchall(
            "SELECT at, kind, message FROM request_events WHERE request_id = ? ORDER BY id DESC LIMIT ?",
            (request_id, limit))

    async def delete_request(self, request_id: int) -> bool:
        assert self.conn
        cur = await self.conn.execute("DELETE FROM requests WHERE id = ?", (request_id,))
        await self.conn.commit()
        return cur.rowcount > 0
