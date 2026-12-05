"""Catalogue IGDB : découverte, recherche, fiche, annotés avec l'état des demandes."""
from __future__ import annotations

import asyncio
import re
import time
from datetime import UTC, datetime

from ..context import Context
from ..core import platforms as plat
from ..db import COMPLETED
from ..errors import AppError

PAGE = 20
ADULT_THEME = 42  # « Erotic »
# Jeu principal, extension autonome, remake, remaster, jeu étendu, portage (pas de DLC, pack, mise à jour…)
GAME_TYPES = "(0,4,8,9,10,11)"
CARD_FIELDS = "name,first_release_date,cover.image_id,platforms,total_rating,total_rating_count"
DETAIL_FIELDS = (
    CARD_FIELDS + ",summary,storyline,genres.name,themes,game_modes.name,alternative_names.name,"
    "alternative_names.comment,involved_companies.company.name,involved_companies.developer,"
    "involved_companies.publisher,screenshots.image_id,artworks.image_id,url,"
    "similar_games.name,similar_games.cover.image_id,similar_games.platforms,"
    "similar_games.first_release_date,similar_games.total_rating,similar_games.themes"
)

SECTIONS: dict[str, dict] = {
    "popular": {"title": "Populaires", "where": "total_rating_count > 20", "sort": "popular"},
    "top": {"title": "Les mieux notés", "where": "total_rating >= 85 & total_rating_count >= 40", "sort": "rating"},
    "recent": {"title": "Sorties récentes", "where": "first_release_date >= {year_ago} & "
               "first_release_date <= {now} & total_rating_count > 2", "sort": "newest"},
}

# Tris proposés dans « Tout voir » : clé -> (libellé, tri Apicalypse, condition ajoutée).
# IGDB ne publie pas de nombre de téléchargements : la popularité est le nombre d'avis.
SORTS: dict[str, tuple[str, str, str | None]] = {
    "popular": ("Popularité", "total_rating_count desc", None),
    "rating": ("Meilleure note", "total_rating desc", "total_rating_count >= 10"),
    "newest": ("Plus récents", "first_release_date desc", "first_release_date <= {now}"),
    "oldest": ("Plus anciens", "first_release_date asc", "first_release_date != null"),
    "title": ("Titre (A → Z)", "name asc", None),
}

# Filtres : clé -> (libellé, condition Apicalypse). Identifiants de genres, thèmes et modes IGDB.
GENRES: dict[str, tuple[str, str]] = {
    "action": ("Action", "themes = (1)"),
    "adventure": ("Aventure", "genres = (31)"),
    "rpg": ("RPG", "genres = (12)"),
    "platform": ("Plateforme", "genres = (8)"),
    "fighting": ("Combat", "genres = (4)"),
    "shooter": ("Tir", "genres = (5)"),
    "racing": ("Course", "genres = (10)"),
    "sport": ("Sport", "genres = (14)"),
    "puzzle": ("Réflexion", "genres = (9)"),
    "strategy": ("Stratégie", "genres = (15,11,16,24)"),
    "simulator": ("Simulation", "genres = (13)"),
    "hack": ("Beat'em all", "genres = (25)"),
    "music": ("Musique / rythme", "genres = (7)"),
    "arcade": ("Arcade", "genres = (33)"),
    "horror": ("Horreur", "themes = (19)"),
    "visual_novel": ("Visual novel", "genres = (34)"),
    "indie": ("Indé", "genres = (32)"),
}
MODES: dict[str, tuple[str, str]] = {
    "solo": ("Solo", "game_modes = (1)"),
    "multi": ("Multijoueur", "game_modes = (2)"),
    "coop": ("Coopération", "game_modes = (3)"),
    "split": ("Écran partagé", "game_modes = (4)"),
}
DECADES = (2020, 2010, 2000, 1990, 1980)
MIN_RATINGS = (90, 80, 70, 60)


def _decade_clause(decade: int) -> str:
    start = int(datetime(decade, 1, 1, tzinfo=UTC).timestamp())
    end = int(datetime(decade + 10, 1, 1, tzinfo=UTC).timestamp())
    return f"first_release_date >= {start} & first_release_date < {end}"


def image_url(image_id: str | None, size: str = "t_cover_big") -> str | None:
    return f"/api/img/{size}/{image_id}" if image_id else None


def _year(ts: int | None) -> int | None:
    return datetime.fromtimestamp(ts, UTC).year if ts else None


def _platform_filter(ctx: Context, only: plat.Platform | None = None) -> str:
    ids = only.igdb_ids if only else plat.igdb_ids(ctx.settings.enabled_platforms)
    return "platforms = (" + ",".join(str(i) for i in ids) + ")"


def card(ctx: Context, g: dict) -> dict:
    return {
        "id": g["id"],
        "title": g.get("name") or "Sans titre",
        "year": _year(g.get("first_release_date")),
        "cover_url": image_url((g.get("cover") or {}).get("image_id")),
        "rating": round(g["total_rating"]) if g.get("total_rating") else None,
        "popularity": g.get("total_rating_count") or 0,
        "platforms": [p.key for p in plat.by_igdb(g.get("platforms"), ctx.settings.enabled_platforms)],
    }


def request_state(rows: list[dict]) -> str | None:
    """État résumé d'un jeu, toutes consoles confondues (pastille sur l'affiche)."""
    if not rows:
        return None
    if any(r["status"] == COMPLETED for r in rows):
        return "available"
    return "requested"


async def annotate(ctx: Context, cards: list[dict]) -> list[dict]:
    reqs = await ctx.db.requests_for_games([c["id"] for c in cards])
    for c in cards:
        rows = reqs.get(c["id"], [])
        c["state"] = request_state(rows)
        c["requests"] = {r["platform"]: {"id": r["id"], "status": r["status"]} for r in rows}
    return cards


def _adult(g: dict) -> bool:
    return ADULT_THEME in (g.get("themes") or [])


def meta(ctx: Context) -> dict:
    return {
        "sections": [{"key": k, "title": v["title"], "sort": v["sort"]} for k, v in SECTIONS.items()],
        "sorts": [{"key": k, "label": v[0]} for k, v in SORTS.items()],
        "filters": {
            "genres": [{"key": k, "label": v[0]} for k, v in GENRES.items()],
            "modes": [{"key": k, "label": v[0]} for k, v in MODES.items()],
            "decades": [{"key": str(d), "label": f"Années {d % 100:02d}" if d < 2000 else f"Années {d}"}
                        for d in DECADES],
            "ratings": [{"key": str(r), "label": f"{r} et plus"} for r in MIN_RATINGS],
        },
        "platforms": [p.public(ctx.settings.folder_for(p)) for p in ctx.settings.enabled_platforms],
    }


async def section(ctx: Context, key: str, platform: str | None, page: int, sort: str | None = None,
                  genre: str | None = None, mode: str | None = None, decade: int | None = None,
                  min_rating: int | None = None) -> dict:
    p = None
    if platform:
        p = ctx.settings.platform(platform)
        if p is None:
            raise AppError("PLATFORM_UNKNOWN")
    if key == "platform":
        if p is None:
            raise AppError("PLATFORM_UNKNOWN")
        spec = {"title": p.name, "where": "total_rating_count > 3", "sort": "popular"}
    elif key in SECTIONS:
        spec = SECTIONS[key]
    else:
        raise AppError("VALIDATION", "Rayon inconnu.")
    sort = sort or spec["sort"]
    if sort not in SORTS:
        raise AppError("VALIDATION", "Tri inconnu.")
    if genre and genre not in GENRES:
        raise AppError("VALIDATION", "Genre inconnu.")
    if mode and mode not in MODES:
        raise AppError("VALIDATION", "Mode de jeu inconnu.")
    if decade and decade not in DECADES:
        raise AppError("VALIDATION", "Période inconnue.")
    if min_rating and min_rating not in MIN_RATINGS:
        raise AppError("VALIDATION", "Note minimale inconnue.")
    cache_key = (key, platform, page, sort, genre, mode, decade, min_rating)
    raw = ctx.discover_cache.get(cache_key)
    if raw is None:
        now = int(time.time())
        _, order, extra = SORTS[sort]
        clauses = [spec["where"], extra, GENRES[genre][1] if genre else None, MODES[mode][1] if mode else None,
                   _decade_clause(decade) if decade else None,
                   f"total_rating >= {min_rating}" if min_rating else None]
        where = " & ".join(c for c in clauses if c).format(now=now, year_ago=now - 365 * 86400)
        body = (f"fields {CARD_FIELDS}; where {where} & {_platform_filter(ctx, p)} & themes != ({ADULT_THEME}) "
                f"& version_parent = null & game_type = {GAME_TYPES} & cover != null; sort {order}; "
                f"limit {PAGE}; offset {(page - 1) * PAGE};")
        raw = await ctx.igdb.query("games", body)
        ctx.discover_cache.set(cache_key, raw)
    items = await annotate(ctx, [card(ctx, g) for g in raw])
    return {"key": key, "title": spec["title"], "sort": sort, "page": page, "items": items,
            "next_page": page + 1 if len(raw) == PAGE and page < 25 else None}


def _escape(q: str) -> str:
    return q.replace("\\", " ").replace('"', " ").strip()


def _norm(text: str) -> str:
    return " ".join(re.sub(r"[^\w]+", " ", (text or "").lower()).split())


def _search_rank(g: dict, q: str, words: list[str]) -> tuple:
    """Titre exact, puis début de titre, puis tous les mots présents ; à égalité, le plus connu."""
    name = _norm(g.get("name", ""))
    bare = name[4:] if name.startswith("the ") else name
    if q in (name, bare):
        tier = 0
    elif name.startswith(q) or bare.startswith(q):
        tier = 1
    elif all(w in name for w in words):
        tier = 2
    else:
        tier = 3
    return (tier, -(g.get("total_rating_count") or 0))


async def search(ctx: Context, q: str, platform: str | None = None) -> dict:
    q = _escape(q)
    if not q:
        raise AppError("QUERY_EMPTY")
    p = ctx.settings.platform(platform) if platform else None
    if platform and p is None:
        raise AppError("PLATFORM_UNKNOWN")
    cache_key = (q.lower(), platform)
    raw = ctx.search_cache.get(cache_key)
    if raw is None:
        where = (f"{_platform_filter(ctx, p)} & themes != ({ADULT_THEME}) "
                 f"& version_parent = null & game_type = {GAME_TYPES}")
        fields = f"fields {CARD_FIELDS},themes"
        # 1) recherche plein texte d'IGDB (mots entiers, titres alternatifs)
        # 2) chaque mot tapé comme sous-chaîne du titre, triée par popularité :
        #    « zelda », « zelda breath » ou « breath o » trouvent Breath of the Wild.
        words = _norm(q).split()[:6]
        queries = [ctx.igdb.query("games", f'search "{q}"; {fields}; where {where}; limit 50;')]
        if words:
            contains = " & ".join(f'name ~ *"{w}"*' for w in words)
            queries.append(ctx.igdb.query(
                "games", f"{fields}; where {where} & {contains}; sort total_rating_count desc; limit 50;"))
        merged: dict[int, dict] = {}
        for rows in await asyncio.gather(*queries):
            for g in rows:
                merged.setdefault(g["id"], g)
        norm_q = " ".join(words)
        raw = sorted(merged.values(), key=lambda g: _search_rank(g, norm_q, words))[:40]
        ctx.search_cache.set(cache_key, raw)
    return {"query": q, "items": await annotate(ctx, [card(ctx, g) for g in raw if not _adult(g)])}


async def get_game_raw(ctx: Context, game_id: int) -> dict:
    raw = ctx.game_cache.get(game_id)
    if raw is None:
        rows = await ctx.igdb.query("games", f"fields {DETAIL_FIELDS}; where id = {int(game_id)};")
        if not rows:
            raise AppError("GAME_NOT_FOUND")
        raw = rows[0]
        ctx.game_cache.set(game_id, raw)
    if _adult(raw):
        raise AppError("ADULT_CONTENT")
    return raw


def french_title(g: dict) -> str | None:
    for alt in g.get("alternative_names") or []:
        comment = (alt.get("comment") or "").lower()
        if "french" in comment or "français" in comment or "france" in comment:
            return alt.get("name")
    return None


def titles_of(g: dict) -> list[str]:
    """Titres servant à reconnaître le jeu dans les noms de release."""
    out = [g.get("name"), french_title(g)]
    for alt in g.get("alternative_names") or []:
        comment = (alt.get("comment") or "").lower()
        if any(w in comment for w in ("english", "european", "american", "abbreviation", "acronym")):
            out.append(alt.get("name"))
    seen, res = set(), []
    for t in out:
        if t and t.lower() not in seen:
            seen.add(t.lower())
            res.append(t)
    return res


async def get_game(ctx: Context, game_id: int) -> dict:
    g = await get_game_raw(ctx, game_id)
    enabled = ctx.settings.enabled_platforms
    supported = plat.by_igdb(g.get("platforms"), enabled)
    reqs = (await ctx.db.requests_for_games([g["id"]])).get(g["id"], [])
    by_platform = {r["platform"]: r for r in reqs}
    companies = g.get("involved_companies") or []
    backdrop = next(iter(g.get("artworks") or []), None) or next(iter(g.get("screenshots") or []), None)
    similar = [s for s in g.get("similar_games") or [] if isinstance(s, dict) and not _adult(s)]
    similar_cards = [card(ctx, s) for s in similar]
    similar_cards = [c for c in similar_cards if c["platforms"]]
    return {
        **card(ctx, g),
        "title_fr": french_title(g),
        "release_date": datetime.fromtimestamp(g["first_release_date"], UTC).date().isoformat()
        if g.get("first_release_date") else None,
        "rating_count": g.get("total_rating_count"),
        "summary": g.get("summary") or "",
        "storyline": g.get("storyline") or "",
        "genres": [x["name"] for x in g.get("genres") or [] if x.get("name")],
        "modes": [x["name"] for x in g.get("game_modes") or [] if x.get("name")],
        "developers": [c["company"]["name"] for c in companies if c.get("developer") and c.get("company")],
        "publishers": [c["company"]["name"] for c in companies if c.get("publisher") and c.get("company")],
        "backdrop_url": image_url((backdrop or {}).get("image_id"), "t_1080p"),
        "screenshots": [image_url(s["image_id"], "t_screenshot_big") for s in (g.get("screenshots") or [])[:8]
                        if s.get("image_id")],
        "igdb_url": g.get("url"),
        "platform_options": [{
            **p.public(ctx.settings.folder_for(p)),
            "request": ({"id": by_platform[p.key]["id"], "status": by_platform[p.key]["status"]}
                        if p.key in by_platform else None),
        } for p in supported],
        "state": request_state(reqs),
        "similar": await annotate(ctx, similar_cards[:12]),
    }
