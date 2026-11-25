"""SQLite (aiosqlite) : connexion, migrations et accès aux données."""
from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

import aiosqlite

log = logging.getLogger(__name__)

# Statuts persistés d'une demande (voir docs/ARCHITECTURE.md §4)
WAITING, SENT, DOWNLOADING, COMPLETED, SCANNING, AVAILABLE = (
    "waiting", "sent", "downloading", "completed", "scanning", "available",
)
ACTIVE_STATUSES = (SENT, DOWNLOADING, COMPLETED, SCANNING, AVAILABLE)

MIGRATIONS: list[str] = [
    # v1
    """
    CREATE TABLE root_folders (
      id                 INTEGER PRIMARY KEY,
      path               TEXT NOT NULL UNIQUE,
      is_default         INTEGER NOT NULL DEFAULT 0,
      komga_library_id   TEXT,
      komga_library_name TEXT,
      created_at         TEXT NOT NULL
    );
    CREATE UNIQUE INDEX root_folders_one_default ON root_folders(is_default) WHERE is_default = 1;

    CREATE TABLE requests (
      id                 INTEGER PRIMARY KEY,
      mangadex_id        TEXT NOT NULL UNIQUE,
      title              TEXT NOT NULL,
      title_main         TEXT NOT NULL,
      title_fr           TEXT,
      folder_name        TEXT NOT NULL,
      cover_file         TEXT,
      root_folder_id     INTEGER NOT NULL REFERENCES root_folders(id),
      destination        TEXT NOT NULL,
      status             TEXT NOT NULL,
      source             TEXT,
      search_query       TEXT,
      infohash           TEXT UNIQUE,
      torrent_title      TEXT,
      indexer            TEXT,
      size_bytes         INTEGER,
      last_search_at     TEXT,
      last_search_result TEXT,
      scan_requested_at  TEXT,
      scan_checks        INTEGER NOT NULL DEFAULT 0,
      komga_series_id    TEXT,
      komga_error        TEXT,
      created_at         TEXT NOT NULL,
      sent_at            TEXT,
      completed_at       TEXT,
      updated_at         TEXT NOT NULL
    );
    CREATE INDEX requests_status ON requests(status);
    """,
    # v2 : compte unique + sessions
    """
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
    # v3 : correspondance AniList -> MangaDex (découverte)
    """
    CREATE TABLE anilist_map (
      anilist_id   INTEGER PRIMARY KEY,
      mangadex_id  TEXT,              -- NULL = cherché, pas de fiche MangaDex
      resolved_at  TEXT NOT NULL
    );
    """,
    # v4 : titres/auteurs servant à reconnaître la série (relance nocturne)
    """
    ALTER TABLE requests ADD COLUMN match_terms TEXT;
    """,
    # v5 : oublie les « pas de fiche MangaDex » mémorisés quand « erotica » était exclu (Berserk…)
    """
    DELETE FROM anilist_map WHERE mangadex_id IS NULL;
    """,
    # v6 : détection des téléchargements bloqués (plus aucune source)
    """
    ALTER TABLE requests ADD COLUMN done_bytes INTEGER;
    ALTER TABLE requests ADD COLUMN progress_at TEXT;
    ALTER TABLE requests ADD COLUMN stalled_at TEXT;
    ALTER TABLE requests ADD COLUMN tried_hashes TEXT;
    """,
    # v7 : nom du contenu du torrent dans Deluge (sous-dossier créé par un torrent à plusieurs fichiers)
    """
    ALTER TABLE requests ADD COLUMN content_name TEXT;
    """,
    # v8 : titre de la série posé dans Komga (1 = fait ou titre verrouillé à la main, -1 = refusé)
    #      + historique des demandes
    """
    ALTER TABLE requests ADD COLUMN komga_titled INTEGER;
    CREATE TABLE request_events (
      id          INTEGER PRIMARY KEY,
      request_id  INTEGER NOT NULL REFERENCES requests(id) ON DELETE CASCADE,
      at          TEXT NOT NULL,
      kind        TEXT NOT NULL,
      message     TEXT NOT NULL
    );
    CREATE INDEX request_events_request ON request_events(request_id, id);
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
        for i, script in enumerate(MIGRATIONS[version:], start=version + 1):
            log.info("Migration du schéma SQLite vers v%d", i)
            # Une seule transaction par migration (script + numéro de version) : un arrêt
            # au milieu ne laisse pas une migration à moitié faite, impossible à rejouer.
            await self.conn.executescript(
                "BEGIN;\n" + script
                + f"\nINSERT INTO meta(key, value) VALUES('schema_version', '{i}') "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value;\nCOMMIT;"
            )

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
        if not path:
            return
        if await self.fetchone("SELECT id FROM root_folders LIMIT 1"):
            return
        await self.execute(
            "INSERT INTO root_folders(path, is_default, created_at) VALUES(?, 1, ?)", (path, now_iso())
        )
        log.info("Dossier racine initial créé depuis DELUGE_DOWNLOAD_DIR : %s", path)

    async def list_roots(self) -> list[dict]:
        return await self.fetchall("SELECT * FROM root_folders ORDER BY is_default DESC, path")

    async def get_root(self, root_id: int | None) -> dict | None:
        if root_id is None:
            return await self.fetchone("SELECT * FROM root_folders WHERE is_default = 1")
        return await self.fetchone("SELECT * FROM root_folders WHERE id = ?", (root_id,))

    # ---- demandes ----------------------------------------------------------
    async def get_request(self, request_id: int) -> dict | None:
        return await self.fetchone("SELECT * FROM requests WHERE id = ?", (request_id,))

    async def get_request_by_series(self, mangadex_id: str) -> dict | None:
        return await self.fetchone("SELECT * FROM requests WHERE mangadex_id = ?", (mangadex_id,))

    async def get_request_by_hash(self, infohash: str) -> dict | None:
        return await self.fetchone("SELECT * FROM requests WHERE infohash = ?", (infohash.lower(),))

    async def requests_by_status(self, *statuses: str) -> list[dict]:
        marks = ",".join("?" * len(statuses))
        return await self.fetchall(
            f"SELECT * FROM requests WHERE status IN ({marks}) ORDER BY created_at DESC, id DESC", statuses
        )

    async def requests_for_series(self, ids: list[str]) -> dict[str, dict]:
        if not ids:
            return {}
        marks = ",".join("?" * len(ids))
        rows = await self.fetchall(
            f"SELECT id, mangadex_id, status, komga_series_id, infohash FROM requests WHERE mangadex_id IN ({marks})", ids
        )
        return {r["mangadex_id"]: r for r in rows}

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

    async def add_event(self, request_id: int, kind: str, message: str, *, dedupe: bool = False) -> None:
        """Ajoute une ligne à l'historique d'une demande. `dedupe` : ignorée si identique
        à la dernière (relance nocturne qui échoue chaque nuit pour la même raison)."""
        if dedupe:
            last = await self.fetchone(
                "SELECT kind, message FROM request_events WHERE request_id = ? ORDER BY id DESC LIMIT 1",
                (request_id,))
            if last and last["kind"] == kind and last["message"] == message:
                return
        await self.execute("INSERT INTO request_events(request_id, at, kind, message) VALUES(?, ?, ?, ?)",
                           (request_id, now_iso(), kind, message))

    async def events(self, request_id: int, limit: int = 50) -> list[dict]:
        rows = await self.fetchall(
            "SELECT at, kind, message FROM request_events WHERE request_id = ? ORDER BY id DESC LIMIT ?",
            (request_id, limit))
        return rows

    async def delete_request(self, request_id: int) -> bool:
        assert self.conn
        cur = await self.conn.execute("DELETE FROM requests WHERE id = ?", (request_id,))
        await self.conn.commit()
        return cur.rowcount > 0
