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
from .requests import apply_deluge_status, torrent_hashes

log = logging.getLogger(__name__)

# Toutes les 30 min : demandes restées « introuvables » revérifiées (sans nouveau scan),
# titres Komga à poser, corbeille Komga à vider.
RETRY_NOT_FOUND_SECONDS = 1800.0
_last_retry = float("-inf")
# Titres et corbeille : premier passage 30 min après le démarrage, puis toutes les 30 min.
_last_housekeeping = time.monotonic()
# Corbeille Komga : au-delà de ce nombre de séries disparues d'un coup (et de 10 % de la
# bibliothèque), on ne vide pas. Un disque démonté ferait « disparaître » toute la
# bibliothèque, et vider la corbeille effacerait la progression de lecture.
TRASH_MAX = 3
TRASH_MAX_SHARE = 0.10


class KomgaView:
    """Lectures Komga d'un passage de surveillance, faites une seule fois.

    Avant, chaque série en cours de scan relisait toute la bibliothèque (et la liste
    des bibliothèques) à chaque minute : 5 séries en scan = 10 grosses requêtes."""

    def __init__(self, ctx: Context):
        self.ctx = ctx
        self._series: dict[str | None, list[dict]] = {}
        self._roots: dict[str, str] | None = None

    async def series(self, library_id: str | None) -> list[dict]:
        if library_id not in self._series:
            self._series[library_id] = await self.ctx.komga.list_series(library_id)
        return self._series[library_id]

    async def root(self, library_id: str | None) -> str:
        if not library_id:
            return ""
        if self._roots is None:
            self._roots = {lib["id"]: lib.get("root") or "" for lib in await self.ctx.komga.libraries()}
        return self._roots.get(library_id, "")

    def forget(self, library_id: str | None) -> None:
        self._series.pop(library_id, None)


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
    global _last_retry, _last_housekeeping
    retry_due = time.monotonic() - _last_retry >= RETRY_NOT_FOUND_SECONDS
    if retry_due:
        _last_retry = time.monotonic()
    housekeeping_due = time.monotonic() - _last_housekeeping >= RETRY_NOT_FOUND_SECONDS
    if housekeeping_due:
        _last_housekeeping = time.monotonic()
    view = KomgaView(ctx)
    for row in await ctx.db.requests_by_status(COMPLETED, SCANNING):
        try:
            if row["status"] == COMPLETED and row["scan_requested_at"] is None:
                await trigger_scan(ctx, row)
            elif row["status"] == SCANNING:
                await check_scanned(ctx, row, view)
            elif row["komga_error"] == "KOMGA_SERIES_NOT_FOUND" and retry_due:
                await recheck_not_found(ctx, row, view)
        except AppError as exc:
            # Komga injoignable : on réessaiera au prochain passage.
            log.warning("Surveillance Komga « %s » : %s", row["title"], exc.message)
            await ctx.db.update_request(row["id"], komga_error=exc.code)
    if housekeeping_due:
        try:
            await title_pending(ctx)
            await empty_trash(ctx, view)
        except AppError as exc:
            log.warning("Surveillance Komga (titres, corbeille) : %s", exc.message)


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
    await ctx.db.add_event(row["id"], "scan", "Scan Komga demandé")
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


async def _found(ctx: Context, row: dict, series: dict, verb: str) -> None:
    await ctx.db.update_request(row["id"], status=AVAILABLE, komga_series_id=series["id"], komga_error=None)
    await ctx.db.add_event(row["id"], "available", "Disponible dans Komga")
    log.info("« %s » %s dans Komga (%s)", row["title"], verb, series["id"])
    await set_title(ctx, {**row, "komga_series_id": series["id"]}, series)
    komga_index.invalidate(ctx)


async def check_scanned(ctx: Context, row: dict, view: KomgaView | None = None) -> bool:
    """Le scan Komga est asynchrone : on revérifie à chaque passage, N fois max."""
    view = view or KomgaView(ctx)
    root = await ctx.db.get_root(row["root_folder_id"])
    library_id = (root or {}).get("komga_library_id")
    checks = row["scan_checks"] + 1
    last = checks >= ctx.settings.komga_max_checks
    found = find_in(await view.series(library_id), row,
                    library_root=await view.root(library_id),
                    allow_fallback=last or checks >= FALLBACK_AFTER)
    if found:
        await _found(ctx, row, found, "disponible")
        return True
    if last:
        log.warning("« %s » introuvable dans Komga après %d vérifications", row["title"], checks)
        await ctx.db.update_request(row["id"], status=COMPLETED, scan_checks=checks,
                                    komga_error="KOMGA_SERIES_NOT_FOUND")
        await ctx.db.add_event(row["id"], "not_found", "Introuvable dans Komga après le scan", dedupe=True)
    else:
        await ctx.db.update_request(row["id"], scan_checks=checks)
    return False


async def recheck_not_found(ctx: Context, row: dict, view: KomgaView | None = None) -> None:
    """Série déclarée introuvable : peut-être visible depuis (scan manuel, nouvelle
    correspondance par chemin). On regarde, sans relancer de scan."""
    view = view or KomgaView(ctx)
    root = await ctx.db.get_root(row["root_folder_id"])
    library_id = (root or {}).get("komga_library_id")
    found = find_in(await view.series(library_id), row, library_root=await view.root(library_id))
    if found:
        await _found(ctx, row, found, "retrouvée")


# ---- titre de la série dans Komga -------------------------------------------------

async def set_title(ctx: Context, row: dict, series: dict | None = None) -> None:
    """Komga nomme la série d'après le dossier du torrent (« One Piece T01-T20 FR CBZ ») :
    on lui donne le titre de la demande, verrouillé. Un titre déjà verrouillé dans Komga
    (changé à la main) est respecté. Sans effet bloquant : un échec est retenté plus tard."""
    sid = row.get("komga_series_id")
    if not sid or row.get("komga_titled"):
        return
    try:
        if series is not None and series.get("title") == row["title"]:
            pass  # déjà le bon titre (dossier qui porte déjà le nom de la série)
        elif await ctx.komga.series_title_lock(sid):
            log.info("« %s » : titre Komga verrouillé à la main, laissé tel quel", row["title"])
        else:
            await ctx.komga.set_series_title(sid, row["title"])
            log.info("Titre Komga posé : « %s »", row["title"])
            await ctx.db.add_event(row["id"], "title", f"Titre « {row['title']} » donné à la série dans Komga")
        await ctx.db.update_request(row["id"], komga_titled=1)
    except AppError as exc:
        if exc.code == "KOMGA_BAD_KEY":
            # clé API sans droit d'écriture (compte non administrateur) : inutile d'insister
            log.warning("Titre Komga de « %s » non modifié : la clé API n'a pas le droit "
                        "de modifier les séries (compte administrateur requis)", row["title"])
            await ctx.db.update_request(row["id"], komga_titled=-1)
        else:
            log.warning("Titre Komga de « %s » non modifié (nouvel essai plus tard) : %s", row["title"], exc.message)


async def title_pending(ctx: Context) -> None:
    """Rattrapage : séries disponibles dont le titre Komga n'a pas encore été posé
    (disponibles avant la 0.3.6, ou Komga indisponible au moment voulu)."""
    for row in await ctx.db.requests_by_status(AVAILABLE):
        if row.get("komga_series_id") and row.get("komga_titled") is None:
            await set_title(ctx, row)


# ---- corbeille Komga --------------------------------------------------------------

async def empty_trash(ctx: Context, view: KomgaView | None = None) -> int:
    """Séries dont le dossier a été supprimé : Komga les garde marquées « supprimées »
    (corbeille) jusqu'à ce qu'on la vide à la main. On la vide pour lui, sauf si trop de
    séries ont disparu d'un coup (disque démonté, montage cassé…).

    Les demandes « disponibles » liées à ces séries sont retirées de la liste, et leur
    torrent retiré de Deluge (ses fichiers sont déjà partis). Renvoie le nombre de séries retirées."""
    view = view or KomgaView(ctx)
    removed = 0
    libraries = {r["komga_library_id"] for r in await ctx.db.list_roots() if r.get("komga_library_id")}
    for library_id in sorted(libraries):
        view.forget(library_id)  # l'état « supprimée » doit être frais
        series = await view.series(library_id)
        gone = [s for s in series if s.get("deleted")]
        if not gone:
            continue
        limit = max(TRASH_MAX, int(len(series) * TRASH_MAX_SHARE))
        if len(gone) > limit:
            log.warning("Corbeille Komga non vidée : %d séries sur %d ont disparu d'un coup (disque ou "
                        "montage absent ?). Videz-la à la main dans Komga si c'est voulu.", len(gone), len(series))
            continue
        await ctx.komga.empty_trash(library_id)
        view.forget(library_id)
        removed += len(gone)
        log.info("Corbeille Komga vidée : %s", ", ".join(s["name"] for s in gone))
        await _forget_requests(ctx, {s["id"] for s in gone})
    if removed:
        komga_index.invalidate(ctx)
    return removed


async def _forget_requests(ctx: Context, series_ids: set[str]) -> None:
    for row in await ctx.db.requests_by_status(AVAILABLE):
        if row.get("komga_series_id") not in series_ids:
            continue
        hashes = torrent_hashes(row)
        try:
            present = await ctx.deluge.torrents_status(hashes) if hashes else {}
        except AppError as exc:
            log.warning("Torrent de « %s » laissé dans Deluge : %s", row["title"], exc.message)
            present = {}
        for h in hashes:
            if h in present:
                await ctx.deluge.remove(h, remove_data=False)
        await ctx.db.delete_request(row["id"])
        log.info("« %s » supprimée du disque : demande retirée de la liste", row["title"])


async def rescan_not_found(ctx: Context) -> int:
    """Relance nocturne : scanne chaque bibliothèque associée à un dossier racine, et
    remet en vérification les séries introuvables après leur scan.

    Le scan fait aussi remarquer à Komga les dossiers supprimés à la main : leurs séries
    partent dans la corbeille, vidée au passage suivant de la surveillance (empty_trash).
    Sans ce scan, « introuvable dans Komga » était définitif (seul le bouton « Scanner
    maintenant » en sortait), même si Komga était simplement occupé à ce moment-là."""
    if not ctx.komga_enabled:
        return 0
    scanned: set[str] = set()
    for root in await ctx.db.list_roots():
        library_id = root.get("komga_library_id")
        if not library_id or library_id in scanned:
            continue
        try:
            await ctx.komga.scan(library_id)
            scanned.add(library_id)
        except AppError as exc:
            log.warning("Scan nocturne de la bibliothèque Komga %s impossible : %s", library_id, exc.message)
    rows = [r for r in await ctx.db.requests_by_status(COMPLETED)
            if r["komga_error"] == "KOMGA_SERIES_NOT_FOUND"]
    n = 0
    for row in rows:
        root = await ctx.db.get_root(row["root_folder_id"])
        if (root or {}).get("komga_library_id") not in scanned:
            continue
        await ctx.db.update_request(row["id"], status=SCANNING, scan_requested_at=now_iso(), scan_checks=0,
                                    komga_error=None)
        await ctx.db.add_event(row["id"], "scan", "Nouveau scan Komga (relance nocturne)")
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
