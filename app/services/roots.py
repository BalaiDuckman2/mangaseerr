"""Dossiers racine et association avec les bibliothèques Komga."""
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
            (norm, 0 if has_default else 1, now_iso()),
        )
    except sqlite3.IntegrityError as exc:
        raise AppError("ROOT_EXISTS") from exc
    return await ctx.db.get_root(root_id)


async def update_root(ctx: Context, root_id: int, changes: dict) -> dict:
    root = await ctx.db.get_root(root_id)
    if root is None:
        raise AppError("ROOT_NOT_FOUND")
    if changes.get("is_default"):
        assert ctx.db.conn
        await ctx.db.conn.execute("UPDATE root_folders SET is_default = 0 WHERE is_default = 1")
        await ctx.db.execute("UPDATE root_folders SET is_default = 1 WHERE id = ?", (root_id,))
    if "komga_library_id" in changes:
        lib_id = changes["komga_library_id"] or None
        name = None
        if lib_id:
            if not ctx.komga_enabled:
                raise AppError("KOMGA_DISABLED")
            libs = {lib["id"]: lib for lib in await ctx.komga.libraries()}
            if lib_id not in libs:
                raise AppError("VALIDATION", "Bibliothèque Komga inconnue.")
            name = libs[lib_id]["name"]
        await ctx.db.execute(
            "UPDATE root_folders SET komga_library_id = ?, komga_library_name = ? WHERE id = ?",
            (lib_id, name, root_id),
        )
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


async def komga_libraries(ctx: Context) -> dict:
    if not ctx.komga_enabled:
        return {"enabled": False, "libraries": [], "suggestions": {}}
    libs = await ctx.komga.libraries()
    suggestions = {}
    for root in await ctx.db.list_roots():
        if root["komga_library_id"]:
            continue
        sug = paths.suggest_library(root["path"], libs)
        if sug:
            suggestions[str(root["id"])] = sug
    return {"enabled": True, "libraries": libs, "suggestions": suggestions}
