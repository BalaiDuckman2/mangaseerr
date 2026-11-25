"""Séries « en attente » et relance (manuelle ou nocturne)."""
from __future__ import annotations

import asyncio
import logging

from ..context import Context
from ..core import paths, scoring
from ..db import WAITING, now_iso
from ..errors import AppError
from . import catalog, komga_sync, stalls, torrents
from .requests import SeriesRef, dispatch, resolve_root, unique_folder

log = logging.getLogger(__name__)


async def add(ctx: Context, mangadex_id: str, root_id: int | None, query: str | None) -> dict:
    root = await resolve_root(ctx, root_id)
    series = await catalog.get_series_raw(ctx, mangadex_id)
    ref = SeriesRef.from_series(series)
    async with ctx.series_locks[mangadex_id]:
        if await ctx.db.get_request_by_series(mangadex_id):
            raise AppError("ALREADY_REQUESTED")
        folder = await unique_folder(ctx, ref, root["id"])
        request_id = await ctx.db.insert_request(
            mangadex_id=mangadex_id, title=ref.title, title_main=ref.title_main, title_fr=ref.title_fr,
            folder_name=folder, cover_file=ref.cover_file, root_folder_id=root["id"],
            match_terms=ref.match_terms,
            destination=paths.destination(root["path"], folder), status=WAITING,
            search_query=(query or "").strip() or torrents.default_query(series),
        )
        await ctx.db.add_event(request_id, "waiting", "Mise en attente : recherche relancée chaque nuit")
    return await ctx.db.get_request(request_id)


async def set_query(ctx: Context, request_id: int, query: str) -> dict:
    """Modifie la requête utilisée par la relance d'une série en attente."""
    query = (query or "").strip()
    if not query:
        raise AppError("QUERY_EMPTY")
    row = await ctx.db.get_request(request_id)
    if row is None or row["status"] != WAITING:
        raise AppError("REQUEST_NOT_FOUND")
    await ctx.db.update_request(request_id, search_query=query)
    return await ctx.db.get_request(request_id)


async def retry(ctx: Context, request_id: int) -> dict:
    row = await ctx.db.get_request(request_id)
    if row is None or row["status"] != WAITING:
        raise AppError("REQUEST_NOT_FOUND")
    await run_one(ctx, row)
    return await ctx.db.get_request(request_id)


async def run_one(ctx: Context, row: dict) -> bool:
    """Relance la recherche d'une série en attente. True si elle a été envoyée."""
    query = row["search_query"] or row["title"]
    try:
        terms = SeriesRef.from_row(row).terms()
        queries = [query, *[q for q in terms.get("queries", []) if q.lower() != query.lower()]][:3]
        ranked = torrents.analyze_all(ctx, await torrents.multi_search(ctx, queries), terms["titles"], terms["authors"])
        best, reason = scoring.choose_best(ranked)
        if best is None:
            summary = f"{len(ranked)} résultat{'s' if len(ranked) > 1 else ''}, aucun fiable ({reason})"
            await ctx.db.update_request(row["id"], last_search_at=now_iso(), last_search_result=summary)
            await ctx.db.add_event(row["id"], "search", f"Relance : {summary}", dedupe=True)
            log.info("Relance « %s » : %s", row["title"], summary)
            return False
        root = await resolve_root(ctx, row["root_folder_id"])
        await dispatch(ctx, SeriesRef.from_row(row), root, best[0], source="auto")
        await ctx.db.update_request(
            row["id"], last_search_at=now_iso(), last_search_result=f"Envoyé : {best[0].title}"
        )
        log.info("Relance « %s » : envoyé automatiquement (%s)", row["title"], best[0].title)
        return True
    except AppError as exc:
        await ctx.db.update_request(row["id"], last_search_at=now_iso(), last_search_result=f"Échec : {exc.message}")
        await ctx.db.add_event(row["id"], "search", f"Relance en échec : {exc.message}", dedupe=True)
        log.warning("Relance « %s » en échec : %s", row["title"], exc)
        return False


async def run_all(ctx: Context) -> int:
    # Séries téléchargées mais restées introuvables dans Komga : nouveau scan.
    try:
        await komga_sync.rescan_not_found(ctx)
    except Exception:  # noqa: BLE001 — ne doit pas empêcher la relance des séries en attente
        log.exception("Nouveau scan Komga des séries introuvables en échec")
    rows = await ctx.db.requests_by_status(WAITING)
    log.info("Relance nocturne : %d série(s) en attente", len(rows))
    sent = 0
    for i, row in enumerate(rows):
        if i:
            await asyncio.sleep(ctx.settings.nightly_delay)  # ménage les indexeurs
        sent += await run_one(ctx, row)
    # Téléchargements bloqués (plus de sources) : un autre torrent fiable a pu apparaître.
    for row in await stalls.stalled_rows(ctx):
        await asyncio.sleep(ctx.settings.nightly_delay)
        sent += await stalls.replace(ctx, row)
    return sent
