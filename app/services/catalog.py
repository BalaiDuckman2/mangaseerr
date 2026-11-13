"""Découverte, recherche et fiche série (MangaDex + état local + Komga)."""
from __future__ import annotations

from ..context import Context
from ..db import AVAILABLE, COMPLETED, DOWNLOADING, SCANNING, SENT, WAITING
from ..errors import AppError
from . import komga_index

PAGE_SIZE = 24

STATE_BY_STATUS = {
    WAITING: "waiting",
    SENT: "requested",
    DOWNLOADING: "downloading",
    COMPLETED: "downloaded",
    SCANNING: "downloaded",
    AVAILABLE: "in_komga",
}


def cover_url(series_id: str, cover_file: str | None) -> str | None:
    return f"/api/covers/{series_id}/{cover_file}" if cover_file else None


async def _deluge_problems(ctx: Context, requests: dict[str, dict]) -> dict[str, str]:
    """{infohash: 'missing'|'error'} pour les demandes en cours que Deluge ne suit plus
    ou signale en erreur. Mis en cache 20 s ; muet si Deluge est indisponible."""
    hashes = sorted(r["infohash"] for r in requests.values()
                    if r.get("infohash") and r["status"] in (SENT, DOWNLOADING, COMPLETED, SCANNING))
    if not hashes:
        return {}
    key = tuple(hashes)
    cached = ctx.live_cache.get(key)
    if cached is not None:
        return cached
    try:
        statuses = await ctx.deluge.torrents_status(hashes)
    except AppError:
        return {}
    problems = {}
    for h in hashes:
        st = statuses.get(h)
        if st is None:
            problems[h] = "missing"
        elif (st.get("state") or "").lower() == "error":
            problems[h] = "error"
    ctx.live_cache.set(key, problems)
    return problems


async def annotate(ctx: Context, items: list[dict]) -> list[dict]:
    """Ajoute l'état (demande / Komga) à chaque série, sans muter le cache."""
    requests = await ctx.db.requests_for_series([s["id"] for s in items])
    index = await komga_index.get_index(ctx)
    problems = await _deluge_problems(ctx, requests)
    out = []
    for s in items:
        req = requests.get(s["id"])
        komga_id = (req or {}).get("komga_series_id") or komga_index.match(index, s["title_fr"], s["title"])
        state = STATE_BY_STATUS.get(req["status"]) if req else None
        if req and req.get("infohash") in problems:
            state = problems[req["infohash"]]
        if state is None and komga_id:
            state = "in_komga"
        out.append(
            {
                **s,
                "cover_url": cover_url(s["id"], s["cover_file"]),
                "state": state,
                "request_id": req["id"] if req else None,
                "komga_url": ctx.komga_link(komga_id),
            }
        )
    return out


async def discover(ctx: Context, kind: str, offset: int = 0) -> dict:
    key = (kind, offset)
    page = ctx.discover_cache.get(key)
    if page is None:
        fetch = ctx.mangadex.popular if kind == "popular" else ctx.mangadex.recent
        page = await fetch(limit=PAGE_SIZE, offset=offset)
        ctx.discover_cache.set(key, page)
    return {**page, "items": await annotate(ctx, page["items"])}


async def search(ctx: Context, query: str, offset: int = 0) -> dict:
    key = (query.strip().lower(), offset)
    page = ctx.search_cache.get(key)
    if page is None:
        page = await ctx.mangadex.search(query.strip(), limit=PAGE_SIZE, offset=offset)
        ctx.search_cache.set(key, page)
    return {**page, "items": await annotate(ctx, page["items"])}


async def get_series_raw(ctx: Context, series_id: str) -> dict:
    series = ctx.series_cache.get(series_id)
    if series is None:
        series = await ctx.mangadex.get_manga(series_id)
        ctx.series_cache.set(series_id, series)
    return series


async def get_series(ctx: Context, series_id: str) -> dict:
    series = (await annotate(ctx, [await get_series_raw(ctx, series_id)]))[0]
    req = await ctx.db.get_request_by_series(series_id)
    series["request"] = (
        {"id": req["id"], "status": req["status"], "destination": req["destination"]} if req else None
    )
    series["komga_enabled"] = ctx.komga_enabled
    return series
