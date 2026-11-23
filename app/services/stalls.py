"""Téléchargements bloqués : remplacement automatique par un autre torrent fiable.

Un torrent peut rester « Downloading » dans Deluge sans plus jamais recevoir un octet :
plus aucun seeder, ou les seeders annoncés par l'indexeur étaient périmés. La détection
se fait dans `requests.apply_deluge_status` (aucune donnée reçue depuis
STALL_TIMEOUT_HOURS) ; ici on cherche une autre release qui passe le seuil de
confiance, en excluant les torrents déjà essayés pour la série.
"""
from __future__ import annotations

import logging

from ..context import Context
from ..core import scoring
from ..core.bencode import magnet_infohash
from ..db import DOWNLOADING, SENT, now_iso
from ..errors import AppError
from . import torrents
from .requests import SeriesRef, dispatch, resolve_root, tried_hashes

log = logging.getLogger(__name__)
MAX_ATTEMPTS = 3  # candidats essayés par passage (doublon Deluge, lien mort…)


def needs_search(row: dict) -> bool:
    """Bloqué et pas encore cherché depuis le blocage (une recherche par blocage ;
    ensuite la relance nocturne réessaie chaque nuit)."""
    if row["status"] not in (SENT, DOWNLOADING) or not row.get("stalled_at"):
        return False
    return not row.get("last_search_at") or row["last_search_at"] < row["stalled_at"]


async def stalled_rows(ctx: Context) -> list[dict]:
    rows = await ctx.db.requests_by_status(SENT, DOWNLOADING)
    return [r for r in rows if r.get("stalled_at")]


def _already_tried(result, row: dict, tried: set[str]) -> bool:
    h = (result.infohash or magnet_infohash(result.magnet or "") or "").lower()
    if h and h in tried:
        return True
    return bool(row.get("torrent_title")) and result.title.strip().lower() == row["torrent_title"].strip().lower()


async def replace(ctx: Context, row: dict) -> bool:
    """Cherche et envoie un autre torrent pour une demande bloquée. True si remplacé."""
    tried = set(tried_hashes(row))
    if row.get("infohash"):
        tried.add(row["infohash"])
    query = row["search_query"] or row["title"]
    try:
        ref = SeriesRef.from_row(row)
        terms = ref.terms()
        queries = [query, *[q for q in terms.get("queries", []) if q.lower() != query.lower()]][:3]
        ranked = torrents.analyze_all(ctx, await torrents.multi_search(ctx, queries), terms["titles"], terms["authors"])
        candidates = [it for it in ranked if not _already_tried(it[0], row, tried)]
        root = await resolve_root(ctx, row["root_folder_id"])
        reason = None
        for _ in range(MAX_ATTEMPTS):
            best, reason = scoring.choose_best(candidates)
            if best is None:
                break
            candidates.remove(best)
            try:
                await dispatch(ctx, ref, root, best[0], source="auto", replace=True,
                               skip_hashes=frozenset(tried))
            except AppError as exc:
                if exc.code in ("DELUGE_DUPLICATE", "ALREADY_REQUESTED", "TORRENT_DOWNLOAD_FAILED"):
                    log.info("Remplacement de « %s » : %s écarté (%s)", row["title"], best[0].title, exc.code)
                    reason = exc.message
                    continue
                raise
            # L'ancien torrent ne sert plus : en pause, il ne bloque plus une place dans la
            # file active de Deluge. Il n'est pas supprimé (ses fichiers partiels restent).
            if row.get("infohash"):
                await ctx.deluge.pause(row["infohash"])
            await ctx.db.update_request(
                row["id"], last_search_at=now_iso(),
                last_search_result=f"Bloqué sans sources : remplacé par {best[0].title}",
            )
            log.info("Téléchargement bloqué « %s » : remplacé par %s", row["title"], best[0].title)
            return True
        summary = f"Bloqué sans sources : aucun autre torrent fiable ({reason or 'aucun résultat'})"
        await ctx.db.update_request(row["id"], last_search_at=now_iso(), last_search_result=summary)
        log.info("Téléchargement bloqué « %s » : %s", row["title"], summary)
        return False
    except AppError as exc:
        await ctx.db.update_request(row["id"], last_search_at=now_iso(),
                                    last_search_result=f"Bloqué sans sources : recherche en échec ({exc.message})")
        log.warning("Remplacement de « %s » en échec : %s", row["title"], exc)
        return False
