"""Découverte, recherche et fiche série (MangaDex + état local + Komga)."""
from __future__ import annotations

import logging

from ..context import Context
from ..db import AVAILABLE, COMPLETED, DOWNLOADING, SCANNING, SENT, WAITING
from ..clients.mangadex import NEEDS_CHECK
from ..errors import AppError
from . import komga_index

log = logging.getLogger(__name__)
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


async def drop_adult(ctx: Context, items: list[dict]) -> list[dict]:
    """Retire le contenu adulte. MangaDex range en « erotica » à la fois des titres
    adultes et des seinen grand public (Berserk…) : on garde un titre « erotica »
    seulement si sa fiche AniList existe et n'est pas marquée adulte. En cas de doute
    (pas de lien AniList, AniList injoignable), le titre est écarté."""
    to_check = [s["anilist_id"] for s in items if s.get("content_rating") == NEEDS_CHECK and s.get("anilist_id")]
    unknown = [i for i in to_check if ctx.adult_cache.get(i) is None]
    if unknown:
        try:
            allowed = await ctx.anilist.non_adult_ids(unknown)
        except AppError as exc:
            log.warning("Vérification AniList du contenu adulte impossible : %s", exc.code)
            allowed = None
        if allowed is not None:
            for i in unknown:
                ctx.adult_cache.set(i, i in allowed)
    ok = {i for i in to_check if ctx.adult_cache.get(i)}
    return [s for s in items if s.get("content_rating") != NEEDS_CHECK or s.get("anilist_id") in ok]


async def search(ctx: Context, query: str, offset: int = 0) -> dict:
    key = (query.strip().lower(), offset)
    page = ctx.search_cache.get(key)
    if page is None:
        page = await ctx.mangadex.search(query.strip(), limit=PAGE_SIZE, offset=offset)
        page = {**page, "items": await drop_adult(ctx, page["items"])}
        ctx.search_cache.set(key, page)
    # Page suivante : décalage MangaDex (le filtre adulte peut raccourcir une page, pas la décaler).
    nxt = offset + PAGE_SIZE
    return {**page, "items": await annotate(ctx, page["items"]),
            "next_offset": nxt if nxt < page.get("total", 0) and nxt <= 9000 else None}


async def get_series_raw(ctx: Context, series_id: str) -> dict:
    series = ctx.series_cache.get(series_id)
    if series is None:
        series = await ctx.mangadex.get_manga(series_id)
        if not await drop_adult(ctx, [series]):
            raise AppError("ADULT_CONTENT")
        ctx.series_cache.set(series_id, series)
    return series


async def get_series(ctx: Context, series_id: str) -> dict:
    series = (await annotate(ctx, [await get_series_raw(ctx, series_id)]))[0]
    req = await ctx.db.get_request_by_series(series_id)
    series["request"] = (
        {"id": req["id"], "status": req["status"], "destination": req["destination"],
         "root_folder_id": req["root_folder_id"]} if req else None
    )
    series["komga_enabled"] = ctx.komga_enabled
    return series
