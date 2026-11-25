"""Dossiers racine (où se trouvent les dossiers des consoles, vus par Deluge)."""
from __future__ import annotations

import sqlite3

from ..context import Context
from ..core import paths
from ..db import now_iso
from ..errors import AppError


async def list_roots(ctx: Context) -> list[dict]:
    rows = await ctx.db.list_roots()
    counts = {
        r["root_folder_id"]: r["n"]
        for r in await ctx.db.fetchall("SELECT root_folder_id, COUNT(*) AS n FROM requests GROUP BY root_folder_id")
    }
    return [{**r, "is_default": bool(r["is_default"]), "requests": counts.get(r["id"], 0)} for r in rows]


async def add_root(ctx: Context, path: str) -> dict:
    try:
        norm = paths.normalize_root(path)
    except ValueError as exc:
        raise AppError("ROOT_INVALID") from exc
    has_default = await ctx.db.get_root(None) is not None
    try:
        root_id = await ctx.db.execute(
            "INSERT INTO root_folders(path, is_default, created_at) VALUES(?, ?, ?)",
            (norm, 0 if has_default else 1, now_iso()))
    except sqlite3.IntegrityError as exc:
        raise AppError("ROOT_EXISTS") from exc
    return await ctx.db.get_root(root_id)


async def set_default(ctx: Context, root_id: int) -> dict:
    if await ctx.db.get_root(root_id) is None:
        raise AppError("ROOT_NOT_FOUND")
    assert ctx.db.conn
    await ctx.db.conn.execute("UPDATE root_folders SET is_default = 0 WHERE is_default = 1")
    await ctx.db.execute("UPDATE root_folders SET is_default = 1 WHERE id = ?", (root_id,))
    return await ctx.db.get_root(root_id)


async def delete_root(ctx: Context, root_id: int) -> None:
    root = await ctx.db.get_root(root_id)
    if root is None:
        raise AppError("ROOT_NOT_FOUND")
    if await ctx.db.fetchone("SELECT id FROM requests WHERE root_folder_id = ? LIMIT 1", (root_id,)):
        raise AppError("ROOT_IN_USE")
    await ctx.db.execute("DELETE FROM root_folders WHERE id = ?", (root_id,))
    if root["is_default"]:
        nxt = await ctx.db.fetchone("SELECT id FROM root_folders ORDER BY id LIMIT 1")
        if nxt:
            await ctx.db.execute("UPDATE root_folders SET is_default = 1 WHERE id = ?", (nxt["id"],))
