"""Fin de téléchargement → scan Komga → confirmation de la série."""
from __future__ import annotations

import logging
import time

from ..context import Context
from ..core import paths
from ..core.titles import normalize, title_keys
from ..db import AVAILABLE, COMPLETED, DOWNLOADING, SCANNING, SENT, now_iso
from ..errors import AppError
from . import komga_index, stalls
from .requests import apply_deluge_status

log = logging.getLogger(__name__)

# Les demandes restées « introuvables » sont revérifiées (sans nouveau scan) toutes les 30 min.
RETRY_NOT_FOUND_SECONDS = 1800.0
_last_retry = float("-inf")


async def tick(ctx: Context) -> None:
    """Un passage de la tâche de surveillance (toutes les ~60 s)."""
    rows = await ctx.db.requests_by_status(SENT, DOWNLOADING, COMPLETED, SCANNING)
    downloading = [r for r in rows if r["status"] in (SENT, DOWNLOADING) and r["infohash"]]
    if downloading:
        try:
            statuses = await ctx.deluge.torrents_status([r["infohash"] for r in downloading])
            await apply_deluge_status(ctx, downloading, statuses)
        except AppError as exc:
            log.warning("Surveillance : Deluge indisponible (%s)", exc.message)
        else:
            for row in downloading:
                if stalls.needs_search(row):
                    await stalls.replace(ctx, row)
    if not ctx.komga_enabled:
        return
    global _last_retry
    retry_due = time.monotonic() - _last_retry >= RETRY_NOT_FOUND_SECONDS
    if retry_due:
        _last_retry = time.monotonic()
    for row in await ctx.db.requests_by_status(COMPLETED, SCANNING):
        try:
            if row["status"] == COMPLETED and row["scan_requested_at"] is None:
                await trigger_scan(ctx, row)
            elif row["status"] == SCANNING:
                await check_scanned(ctx, row)
            elif row["komga_error"] == "KOMGA_SERIES_NOT_FOUND" and retry_due:
                await recheck_not_found(ctx, row)
        except AppError as exc:
            # Komga injoignable : on réessaiera au prochain passage.
            log.warning("Surveillance Komga « %s » : %s", row["title"], exc.message)
            await ctx.db.update_request(row["id"], komga_error=exc.code)


async def trigger_scan(ctx: Context, row: dict) -> None:
    """POST /libraries/{id}/scan — une seule fois par demande (scan_requested_at)."""
    root = await ctx.db.get_root(row["root_folder_id"])
    library_id = (root or {}).get("komga_library_id")
    if not library_id:
        if row["komga_error"] != "KOMGA_NO_LIBRARY":
            log.warning("« %s » : dossier racine sans bibliothèque Komga associée", row["title"])
            await ctx.db.update_request(row["id"], komga_error="KOMGA_NO_LIBRARY")
        row["komga_error"] = "KOMGA_NO_LIBRARY"
        return
    await ctx.komga.scan(library_id)
    await ctx.db.update_request(
        row["id"], status=SCANNING, scan_requested_at=now_iso(), scan_checks=0, komga_error=None
    )
    log.info("Scan Komga demandé pour « %s » (bibliothèque %s)", row["title"], library_id)


FALLBACK_AFTER = 5  # vérifications avant d'accepter une série trouvée seulement par son nom


def find_in(series: list[dict], row: dict, library_root: str = "", allow_fallback: bool = True) -> dict | None:
    """Retrouve la série Komga d'une demande.

    1. Par chemin : Deluge écrit dans <racine>/<dossier de la série>, mais un torrent
       à plusieurs fichiers y crée son propre sous-dossier (« One Piece T01-T20 FR CBZ »)
       et Komga nomme la série d'après ce sous-dossier. On cherche donc toute série
       dont le chemin, sous la racine de la bibliothèque, passe par <dossier de la série>.
       S'il y en a plusieurs (un ancien torrent remplacé a laissé ses fichiers), celle du
       torrent de la demande (`content_name`, nom donné par Deluge) gagne, puis la plus proche.
    2. Par nom de dossier (torrent à un seul fichier).
    3. Par titre normalisé, en secours (série renommée dans Komga).

    Les étapes 2 et 3 peuvent tomber sur une série plus ancienne, rangée ailleurs, qui
    porte le même titre. Tant que le scan peut encore être en cours (`allow_fallback`
    faux), elles ne retiennent que les séries dont le chemin est inconnu.
    """
    series = [s for s in series if not s.get("deleted")]  # anciens dossiers disparus
    folder = row["folder_name"].casefold()
    content = (row.get("content_name") or "").casefold()
    under: list[tuple[int, int, str, dict]] = []
    for s in series:
        segs = paths.below_root(s.get("url", ""), library_root)
        if segs is None:
            segs = paths.path_segments(s.get("url", ""))
        segs = [seg.casefold() for seg in segs]
        if folder in segs:
            pos = len(segs) - 1 - segs[::-1].index(folder)
            rest = segs[pos + 1:]
            other_torrent = bool(content and rest and rest[0] != content)
            under.append((other_torrent, len(rest), s.get("url", ""), s))
    if under:
        return min(under, key=lambda t: t[:3])[3]
    pool = series if allow_fallback else [s for s in series if not s.get("url")]
    for s in pool:
        if s["name"].casefold() == folder:
            return s
    keys = title_keys(row["folder_name"], row["title"], row["title_main"], row["title_fr"])
    for s in pool:
        if {normalize(s["name"]), normalize(s["title"]), *map(normalize, s["alt_titles"])} & keys:
            return s
    return None


async def _library_root(ctx: Context, library_id: str | None) -> str:
    if not library_id:
        return ""
    for lib in await ctx.komga.libraries():
        if lib["id"] == library_id:
            return lib.get("root") or ""
    return ""


async def check_scanned(ctx: Context, row: dict) -> bool:
    """Le scan Komga est asynchrone : on revérifie à chaque passage, N fois max."""
    root = await ctx.db.get_root(row["root_folder_id"])
    library_id = (root or {}).get("komga_library_id")
    checks = row["scan_checks"] + 1
    last = checks >= ctx.settings.komga_max_checks
    found = find_in(await ctx.komga.list_series(library_id), row,
                    library_root=await _library_root(ctx, library_id),
                    allow_fallback=last or checks >= FALLBACK_AFTER)
    if found:
        await ctx.db.update_request(row["id"], status=AVAILABLE, komga_series_id=found["id"], komga_error=None)
        komga_index.invalidate(ctx)
        log.info("« %s » disponible dans Komga (%s)", row["title"], found["id"])
        return True
    if last:
        log.warning("« %s » introuvable dans Komga après %d vérifications", row["title"], checks)
        await ctx.db.update_request(row["id"], status=COMPLETED, scan_checks=checks,
                                    komga_error="KOMGA_SERIES_NOT_FOUND")
    else:
        await ctx.db.update_request(row["id"], scan_checks=checks)
    return False


async def recheck_not_found(ctx: Context, row: dict) -> None:
    """Série déclarée introuvable : peut-être visible depuis (scan manuel, nouvelle
    correspondance par chemin). On regarde, sans relancer de scan."""
    root = await ctx.db.get_root(row["root_folder_id"])
    library_id = (root or {}).get("komga_library_id")
    found = find_in(await ctx.komga.list_series(library_id), row,
                    library_root=await _library_root(ctx, library_id))
    if found:
        await ctx.db.update_request(row["id"], status=AVAILABLE, komga_series_id=found["id"], komga_error=None)
        komga_index.invalidate(ctx)
        log.info("« %s » retrouvée dans Komga (%s)", row["title"], found["id"])


async def rescan_not_found(ctx: Context) -> int:
    """Relance nocturne : redemande un scan pour les séries introuvables après leur scan.

    Sans elle, « introuvable dans Komga » était définitif (seul le bouton « Scanner
    maintenant » en sortait), même si Komga était simplement occupé à ce moment-là."""
    if not ctx.komga_enabled:
        return 0
    rows = [r for r in await ctx.db.requests_by_status(COMPLETED)
            if r["komga_error"] == "KOMGA_SERIES_NOT_FOUND"]
    scanned: set[str] = set()
    n = 0
    for row in rows:
        root = await ctx.db.get_root(row["root_folder_id"])
        library_id = (root or {}).get("komga_library_id")
        if not library_id:
            continue
        try:
            if library_id not in scanned:
                await ctx.komga.scan(library_id)
                scanned.add(library_id)
        except AppError as exc:
            log.warning("Nouveau scan Komga pour « %s » impossible : %s", row["title"], exc.message)
            continue
        await ctx.db.update_request(row["id"], status=SCANNING, scan_requested_at=now_iso(), scan_checks=0,
                                    komga_error=None)
        log.info("Nouveau scan Komga pour « %s », introuvable jusqu'ici", row["title"])
        n += 1
    return n


async def scan_now(ctx: Context, request_id: int) -> dict:
    """Bouton « Scanner maintenant » : relance un scan, même déjà fait."""
    if not ctx.komga_enabled:
        raise AppError("KOMGA_DISABLED")
    row = await ctx.db.get_request(request_id)
    if row is None:
        raise AppError("REQUEST_NOT_FOUND")
    if row["status"] not in (COMPLETED, SCANNING, AVAILABLE):
        raise AppError("NOT_COMPLETED")
    await trigger_scan(ctx, row)
    if row.get("komga_error") == "KOMGA_NO_LIBRARY":
        raise AppError("KOMGA_NO_LIBRARY")
    return await ctx.db.get_request(request_id)
