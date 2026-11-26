"""Recherche de torrents (Jackett) + score + tokens opaques.

Le lien Jackett contient la clé API : il reste côté serveur. Le navigateur ne reçoit
qu'un token aléatoire qui pointe vers le résultat gardé en mémoire ~30 min.
"""
from __future__ import annotations

import asyncio
import re
import secrets
from dataclasses import dataclass

from ..context import Context
from ..core import matching, packs, scoring
from ..core.platforms import Platform
from ..core.scoring import Analysis
from ..core.torznab import TorrentResult
from ..errors import AppError
from . import catalog


@dataclass(frozen=True)
class StoredResult:
    token: str
    search_id: str
    igdb_id: int
    platform: str
    result: TorrentResult
    analysis: Analysis
    pack: bool = False  # pack de nombreux jeux : on choisira le fichier du jeu dedans


def platform_or_error(ctx: Context, key: str) -> Platform:
    p = ctx.settings.platform(key)
    if p is None:
        raise AppError("PLATFORM_UNKNOWN")
    return p


def default_queries(game: dict, p: Platform) -> list[str]:
    """« Titre Console » d'abord (filtre les autres versions), puis le titre seul."""
    titles = catalog.titles_of(game)
    main = matching.clean_query(titles[0]) if titles else ""
    return matching.query_candidates(f"{main} {p.short}" if main else None, *titles[:2])


async def multi_search(ctx: Context, queries: list[str]) -> list[TorrentResult]:
    outcomes = await asyncio.gather(*(ctx.jackett.search(q) for q in queries), return_exceptions=True)
    merged: dict[str, TorrentResult] = {}
    errors = []
    for res in outcomes:
        if isinstance(res, BaseException):
            if not isinstance(res, AppError):
                raise res
            errors.append(res)
            continue
        for r in res:
            key = r.infohash or r.link or r.magnet or f"{r.indexer_id}:{r.title}"
            merged.setdefault(key, r)
    if errors and len(errors) == len(queries):
        raise errors[0]
    return list(merged.values())


def public_item(stored: StoredResult) -> dict:
    r, a = stored.result, stored.analysis
    badges, reason = list(a.badges), a.reason
    if stored.pack:
        # Le nom d'un pack ne contient pas le titre du jeu : c'est normal, on choisira dedans.
        badges = ["Pack", *(b for b in badges if b not in ("Autre jeu ?", "Collection"))]
        reason = "Pack : le jeu sera choisi dans la liste de ses fichiers"
    return {
        "token": stored.token,
        "title": r.title,
        "size": r.size,
        "seeders": r.seeders,
        "leechers": r.leechers,
        "date": r.pub_date,
        "indexer": r.indexer,
        "score": a.score,
        "badges": badges,
        "trusted": a.trusted,
        "reason": reason,
        "discarded": scoring.discarded(a) and not stored.pack,
        "pack": stored.pack,
    }


# Indices d'un pack de toute une console (plus large que scoring.COLLECTION_RE, utilisé
# seulement quand on cherche explicitement des packs).
PACK_HINT_RE = re.compile(
    r"rom ?set|full ?set|no-?intro|redump|collection|complete|compilation|pack|all ?games|"
    r"\b\d{2,5} ?(?:games|jeux|roms)\b|\bset\b", re.IGNORECASE)


def pack_queries(p: Platform) -> list[str]:
    return [p.name, f"{p.short} romset", f"{p.short} collection"]


def is_pack(r: TorrentResult, a: Analysis) -> bool:
    return a.collection or (a.platform_ok and not a.junk and not a.pc and bool(PACK_HINT_RE.search(r.title)))


async def search(ctx: Context, igdb_id: int, platform_key: str, query: str | None = None,
                 packs_only: bool = False) -> dict:
    p = platform_or_error(ctx, platform_key)
    game = await catalog.get_game_raw(ctx, igdb_id)
    custom = (query or "").strip()
    queries = [custom] if custom else (pack_queries(p) if packs_only else default_queries(game, p))
    if not queries:
        raise AppError("QUERY_EMPTY")
    titles = catalog.titles_of(game)
    s = ctx.settings
    results = await multi_search(ctx, queries)
    ranked = scoring.rank([
        (r, scoring.analyze(r.title, r.indexer_id, r.seeders, platform=p, titles=titles,
                            french_indexers=s.jackett_french_indexers, min_seeders=s.auto_min_seeders))
        for r in results
    ])
    if packs_only:
        # Packs de la console demandée, les mieux partagés d'abord ; jamais d'envoi automatique.
        ranked = sorted([(r, a) for r, a in ranked if is_pack(r, a) and a.platform_ok],
                        key=lambda it: (it[1].seeders, it[0].size or 0), reverse=True)
        best, best_reason = None, "Choisissez un pack puis le jeu dedans"
    else:
        best, best_reason = scoring.choose_best(ranked)
    search_id = secrets.token_urlsafe(8)
    stored: list[StoredResult] = []
    best_token = None
    for r, a in ranked:
        item = StoredResult(secrets.token_urlsafe(16), search_id, igdb_id, p.key, r, a,
                            pack=packs_only or a.collection)
        ctx.results.set(item.token, item)
        stored.append(item)
        if best is not None and r is best[0]:
            best_token = item.token
    ctx.results.set(("best", search_id), best_token)
    return {
        "query": queries[0],
        "queries": queries,
        "platform": p.key,
        "packs": packs_only,
        "total": len(stored),
        "hidden": sum(scoring.discarded(x.analysis) for x in stored),
        "results": [public_item(x) for x in stored],
        "best": public_item(next(x for x in stored if x.token == best_token)) if best_token else None,
        "best_reason": best_reason,
    }


def resolve(ctx: Context, token: str) -> StoredResult:
    stored = ctx.results.get(token)
    if stored is None:
        raise AppError("TOKEN_EXPIRED")
    return stored


def is_best(ctx: Context, stored: StoredResult) -> bool:
    return ctx.results.get(("best", stored.search_id)) == stored.token


async def payload_for(ctx: Context, result: TorrentResult) -> tuple[str, bytes | str]:
    """Le .torrent (ou le magnet) d'un résultat ; gardé en cache le temps de choisir les fichiers."""
    if result.link:
        cached = ctx.results.get(("payload", result.link))
        if cached is None:
            cached = await ctx.jackett.fetch_torrent(result.link)
            ctx.results.set(("payload", result.link), cached)
        return cached
    if result.magnet:
        return "magnet", result.magnet
    raise AppError("TORRENT_DOWNLOAD_FAILED", detail="ni lien ni magnet")


async def pack_listing(ctx: Context, token: str) -> dict:
    """Fichiers d'un pack et le jeu demandé repéré dedans (cochés d'avance)."""
    stored = resolve(ctx, token)
    kind, payload = await payload_for(ctx, stored.result)
    if kind != "file":
        raise AppError("PACK_NEEDS_TORRENT_FILE")
    try:
        files = packs.torrent_files(payload)
    except packs.PackError as exc:
        raise AppError("PACK_UNREADABLE", detail=str(exc)) from exc
    game = await catalog.get_game_raw(ctx, stored.igdb_id)
    p = platform_or_error(ctx, stored.platform)
    out = packs.analyze(files, catalog.titles_of(game), p)
    return {"token": token, "title": stored.result.title, "total": len(out["files"]), **out}
