"""Découverte : rayons AniList, annotés avec l'état local (demandes, Komga)."""
from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

from ..clients.anilist import GENRES
from ..context import Context
from ..core.titles import title_keys
from ..db import now_iso
from ..errors import AppError
from . import komga_index
from .catalog import STATE_BY_STATUS, _deluge_problems

log = logging.getLogger(__name__)

PAGE_SIZE = 18
# Rayons : (libellé, tri AniList, statut, popularité minimale)
SECTIONS: dict[str, dict] = {
    "trending": {"label": "Tendances", "sort": "TRENDING_DESC", "min_pop": 20000},
    "popular": {"label": "Les plus populaires", "sort": "POPULARITY_DESC"},
    "top": {"label": "Les mieux notés", "sort": "SCORE_DESC", "min_pop": 15000},
    "finished": {"label": "Séries terminées", "sort": "POPULARITY_DESC", "status": "FINISHED",
                 "note": "Idéal pour les intégrales"},
    "releasing": {"label": "En cours de publication", "sort": "POPULARITY_DESC", "status": "RELEASING"},
}
NOT_FOUND_RETRY = timedelta(days=7)  # une série absente de MangaDex est recherchée à nouveau après 7 jours


def meta() -> dict:
    return {
        "sections": [{"key": k, "label": v["label"], "note": v.get("note")} for k, v in SECTIONS.items()],
        "genres": [{"value": k, "label": v} for k, v in GENRES.items()],
    }


async def section(ctx: Context, key: str, genre: str | None = None, page: int = 1) -> dict:
    spec = SECTIONS.get(key)
    if spec is None:
        raise AppError("VALIDATION", "Rayon inconnu.")
    if genre and genre not in GENRES:
        raise AppError("VALIDATION", "Genre inconnu.")
    cache_key = (key, genre, page)
    data = ctx.anilist_cache.get(cache_key)
    if data is None:
        data = await ctx.anilist.page(sort=spec["sort"], status=spec.get("status"), genre=genre,
                                      min_popularity=spec.get("min_pop"), page=page, per_page=PAGE_SIZE)
        ctx.anilist_cache.set(cache_key, data)
    return {**data, "key": key, "label": spec["label"], "genre": genre, "items": await annotate(ctx, data["items"])}


async def annotate(ctx: Context, items: list[dict]) -> list[dict]:
    """Relie chaque série AniList à la fiche MangaDex connue, à une demande et à Komga."""
    if not items:
        return []
    ids = [it["anilist_id"] for it in items]
    marks = ",".join("?" * len(ids))
    mapped = {r["anilist_id"]: r["mangadex_id"] for r in await ctx.db.fetchall(
        f"SELECT anilist_id, mangadex_id FROM anilist_map WHERE anilist_id IN ({marks})", ids)}
    rows = await ctx.db.fetchall(
        "SELECT id, mangadex_id, status, komga_series_id, infohash, title, title_main, title_fr FROM requests")
    by_md = {r["mangadex_id"]: r for r in rows}
    by_title: dict[str, dict] = {}
    for r in rows:
        for k in title_keys(r["title"], r["title_main"], r["title_fr"]):
            by_title.setdefault(k, r)
    problems = await _deluge_problems(ctx, by_md)
    index = await komga_index.get_index(ctx)

    out = []
    for it in items:
        titles = [it["title_romaji"], it["title_english"], it["title_native"], *it["synonyms"]]
        md_id = mapped.get(it["anilist_id"])
        req = by_md.get(md_id) if md_id else None
        if req is None:
            req = next((by_title[k] for k in title_keys(*titles) if k in by_title), None)
        komga_id = (req or {}).get("komga_series_id") or komga_index.match(index, *titles)
        state = STATE_BY_STATUS.get(req["status"]) if req else None
        if req and req.get("infohash") in problems:
            state = problems[req["infohash"]]
        if state is None and komga_id:
            state = "in_komga"
        md_id = md_id or (req or {}).get("mangadex_id")
        out.append({
            **it,
            "id": md_id,
            "href": f"#/series/{md_id}" if md_id else f"#/al/{it['anilist_id']}",
            "cover_url": f"/api/covers/anilist/{it['cover_file']}" if it["cover_file"] else None,
            "state": state,
            "komga_url": ctx.komga_link(komga_id),
        })
    return out


async def resolve(ctx: Context, anilist_id: int) -> str:
    """Identifiant MangaDex d'une série AniList (mis en cache dans SQLite)."""
    row = await ctx.db.fetchone("SELECT * FROM anilist_map WHERE anilist_id = ?", (anilist_id,))
    if row and row["mangadex_id"]:
        return row["mangadex_id"]
    if row and datetime.fromisoformat(row["resolved_at"]) > datetime.now(UTC) - NOT_FOUND_RETRY:
        raise AppError("NOT_ON_MANGADEX")
    media = await ctx.anilist.media(anilist_id)
    titles = [media["title_romaji"], media["title_english"], media["title_native"]]
    found = await ctx.mangadex.find_by_anilist(anilist_id, [t for t in titles if t])
    await ctx.db.execute(
        "INSERT INTO anilist_map(anilist_id, mangadex_id, resolved_at) VALUES(?, ?, ?) "
        "ON CONFLICT(anilist_id) DO UPDATE SET mangadex_id = excluded.mangadex_id, resolved_at = excluded.resolved_at",
        (anilist_id, found["id"] if found else None, now_iso()),
    )
    if not found:
        log.info("AniList %s (%s) : pas de fiche MangaDex", anilist_id, media["display_title"])
        raise AppError("NOT_ON_MANGADEX")
    ctx.series_cache.set(found["id"], found)  # même forme que get_manga : évite un appel
    return found["id"]
