"""Index des séries déjà présentes dans Komga (cache ~10 min)."""
from __future__ import annotations

import logging

from ..context import Context
from ..core.titles import normalize, title_keys
from ..errors import AppError

log = logging.getLogger(__name__)
_KEY = "all"


async def get_index(ctx: Context) -> dict[str, str]:
    """{titre normalisé: id de série Komga}. Vide si Komga est désactivé ou en erreur
    (la découverte ne doit jamais casser à cause de Komga)."""
    if not ctx.komga_enabled:
        return {}
    cached = ctx.komga_index.get(_KEY)
    if cached is not None:
        return cached
    try:
        series = await ctx.komga.list_series()
    except AppError as exc:
        log.warning("Index Komga indisponible : %s", exc)
        ctx.komga_index.set(_KEY, {})  # évite de marteler Komga s'il est en panne
        return {}
    index: dict[str, str] = {}
    for s in series:
        for t in (s["name"], s["title"], *s["alt_titles"]):
            key = normalize(t)
            if key:
                index.setdefault(key, s["id"])
    ctx.komga_index.set(_KEY, index)
    return index


def invalidate(ctx: Context) -> None:
    ctx.komga_index.clear()


def match(index: dict[str, str], *titles: str | None) -> str | None:
    for key in title_keys(*titles):
        if key in index:
            return index[key]
    return None
