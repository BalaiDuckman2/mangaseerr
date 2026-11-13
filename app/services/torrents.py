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
from ..core.scoring import Analysis
from ..core.torznab import TorrentResult
from ..errors import AppError
from . import catalog


@dataclass(frozen=True)
class StoredResult:
    token: str
    search_id: str
    mangadex_id: str
    result: TorrentResult
    analysis: Analysis


def analyze_all(ctx: Context, results: list[TorrentResult], titles: list[str | None],
                authors: list[str] | None = None) -> list[tuple[TorrentResult, Analysis]]:
    """Score chaque résultat, en vérifiant qu'il concerne bien la série (titres/auteurs)."""
    s = ctx.settings
    titles = [t for t in titles if t]
    analyzed = [
        (r, scoring.analyze(r.title, r.indexer_id, r.seeders,
                            french_indexers=s.jackett_french_indexers, min_seeders=s.auto_min_seeders,
                            match=matching.match_level(r.title, titles, authors or [])))
        for r in results
    ]
    return scoring.rank(analyzed)


def default_query(series: dict) -> str:
    return series.get("title_fr") or series.get("title") or ""


def match_terms(series: dict) -> dict:
    """Titres, auteurs et requêtes servant à trouver et reconnaître la série."""
    canonical = [series.get("title_fr"), series.get("title_en"), series.get("title")]
    titles = [series.get("title_fr"), series.get("title_en"), series.get("title"), *series.get("alt_titles", [])]
    seen, out = set(), []
    for t in titles:
        if t and t.lower() not in seen:
            seen.add(t.lower())
            out.append(t)
    return {
        "titles": matching.prune_franchise(out, canonical),
        "authors": series.get("authors", []),
        "queries": matching.query_candidates(series.get("title_fr"), series.get("title_en"), series.get("title")),
    }


async def multi_search(ctx: Context, queries: list[str]) -> list[TorrentResult]:
    """Lance les requêtes en parallèle et fusionne les résultats sans doublons.
    Échoue seulement si toutes les requêtes échouent."""
    outcomes = await asyncio.gather(*(ctx.jackett.search(q) for q in queries), return_exceptions=True)
    merged: dict[str, TorrentResult] = {}
    errors = []
    for q, res in zip(queries, outcomes):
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


def discarded(a: Analysis) -> bool:
    """Masqué par défaut dans la fiche : autre langue, ou sans rapport avec la série."""
    return not (a.vf and a.match != matching.NONE)


def public_item(stored: StoredResult) -> dict:
    r, a = stored.result, stored.analysis
    return {
        "discarded": discarded(a),
        "token": stored.token,
        "title": r.title,
        "size": r.size,
        "seeders": r.seeders,
        "leechers": r.leechers,
        "date": r.pub_date,
        "indexer": r.indexer,
        "score": a.score,
        "badges": list(a.badges),
        "vf": a.vf,
        "trusted": a.trusted,
        "reason": a.reason,
    }


async def search(ctx: Context, mangadex_id: str, query: str | None = None) -> dict:
    series = await catalog.get_series_raw(ctx, mangadex_id)
    terms = match_terms(series)
    custom = (query or "").strip()
    queries = [custom] if custom else (terms["queries"] or [default_query(series)])
    q = queries[0]
    ranked = analyze_all(ctx, await multi_search(ctx, queries), terms["titles"], terms["authors"])
    best, best_reason = scoring.choose_best(ranked)

    search_id = secrets.token_urlsafe(8)
    stored: list[StoredResult] = []
    best_token = None
    for r, a in ranked:
        item = StoredResult(secrets.token_urlsafe(16), search_id, mangadex_id, r, a)
        ctx.results.set(item.token, item)
        stored.append(item)
        if best is not None and r is best[0]:
            best_token = item.token
    ctx.results.set(("best", search_id), best_token)

    # Tous les résultats partent vers l'interface : les écartés (autres langues, sans rapport
    # avec la série) portent `discarded` et y sont masqués par défaut, sans nouvelle recherche.
    hidden = sum(discarded(s.analysis) for s in stored)
    return {
        "query": q,
        "queries": queries,
        "total": len(stored),
        "hidden": hidden,
        "results": [public_item(s) for s in stored],
        "best": public_item(next(s for s in stored if s.token == best_token)) if best_token else None,
        "best_reason": best_reason,
    }


def resolve(ctx: Context, token: str) -> StoredResult:
    stored = ctx.results.get(token)
    if stored is None:
        raise AppError("TOKEN_EXPIRED")
    return stored


def is_best(ctx: Context, stored: StoredResult) -> bool:
    return ctx.results.get(("best", stored.search_id)) == stored.token
