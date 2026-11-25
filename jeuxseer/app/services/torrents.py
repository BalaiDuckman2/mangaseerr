"""Recherche de torrents (Jackett) + score + tokens opaques.

Le lien Jackett contient la clé API : il reste côté serveur. Le navigateur ne reçoit
qu'un token aléatoire qui pointe vers le résultat gardé en mémoire ~30 min.
"""
from __future__ import annotations

import asyncio
import secrets
from dataclasses import dataclass

from ..context import Context
from ..core import matching, scoring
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
    return {
        "token": stored.token,
        "title": r.title,
        "size": r.size,
        "seeders": r.seeders,
        "leechers": r.leechers,
        "date": r.pub_date,
        "indexer": r.indexer,
        "score": a.score,
        "badges": list(a.badges),
        "trusted": a.trusted,
        "reason": a.reason,
        "discarded": scoring.discarded(a),
    }


async def search(ctx: Context, igdb_id: int, platform_key: str, query: str | None = None) -> dict:
    p = platform_or_error(ctx, platform_key)
    game = await catalog.get_game_raw(ctx, igdb_id)
    custom = (query or "").strip()
    queries = [custom] if custom else default_queries(game, p)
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
    best, best_reason = scoring.choose_best(ranked)
    search_id = secrets.token_urlsafe(8)
    stored: list[StoredResult] = []
    best_token = None
    for r, a in ranked:
        item = StoredResult(secrets.token_urlsafe(16), search_id, igdb_id, p.key, r, a)
        ctx.results.set(item.token, item)
        stored.append(item)
        if best is not None and r is best[0]:
            best_token = item.token
    ctx.results.set(("best", search_id), best_token)
    return {
        "query": queries[0],
        "queries": queries,
        "platform": p.key,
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
