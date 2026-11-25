"""Demandes : envoi à Deluge, suivi de l'état, suppression."""
from __future__ import annotations

import json
import logging
import posixpath
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta

from ..context import Context
from ..core import paths
from ..core.bencode import info_hash, magnet_infohash, torrent_name
from ..core.torznab import TorrentResult
from ..db import (ACTIVE_STATUSES, AVAILABLE, COMPLETED, DOWNLOADING, SCANNING, SENT, WAITING, now_iso)
from ..errors import AppError, message_for
from . import catalog, torrents

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class SeriesRef:
    mangadex_id: str
    title: str  # titre affiché (FR sinon principal)
    title_main: str
    title_fr: str | None
    folder_name: str
    cover_file: str | None
    match_terms: str | None = None  # JSON {"titles": [...], "authors": [...]}

    @classmethod
    def from_series(cls, s: dict) -> "SeriesRef":
        return cls(s["id"], s["display_title"], s["title"], s.get("title_fr"),
                   paths.sanitize_folder_name(s["display_title"]), s.get("cover_file"),
                   json.dumps(torrents.match_terms(s), ensure_ascii=False))

    @classmethod
    def from_row(cls, r: dict) -> "SeriesRef":
        return cls(r["mangadex_id"], r["title"], r["title_main"], r["title_fr"], r["folder_name"], r["cover_file"],
                   r.get("match_terms"))

    def terms(self) -> dict:
        try:
            data = json.loads(self.match_terms) if self.match_terms else None
        except ValueError:
            data = None
        return data or {"titles": [t for t in (self.title_fr, self.title, self.title_main) if t], "authors": []}


async def resolve_root(ctx: Context, root_id: int | None) -> dict:
    # 0 ou négatif : aucun dossier choisi (sélecteur vide côté interface) → dossier par défaut.
    if root_id is not None and root_id <= 0:
        root_id = None
    root = await ctx.db.get_root(root_id)
    if root is None:
        if root_id is None or not await ctx.db.list_roots():
            raise AppError("NO_ROOT")
        raise AppError("ROOT_NOT_FOUND")
    return root


async def send_from_token(ctx: Context, token: str, root_id: int | None, mode: str, replace: bool = False) -> dict:
    stored = torrents.resolve(ctx, token)
    if mode == "best":
        # Revérification côté serveur : le front ne peut pas forcer un envoi « auto ».
        if not torrents.is_best(ctx, stored) or not stored.analysis.trusted:
            raise AppError("NO_TRUSTED_RESULT")
    root = await resolve_root(ctx, root_id)
    series = SeriesRef.from_series(await catalog.get_series_raw(ctx, stored.mangadex_id))
    return await dispatch(ctx, series, root, stored.result, source="manual", replace=replace)


async def unique_folder(ctx: Context, series: SeriesRef, root_id: int, current: str | None = None) -> str:
    """Nom de dossier propre à la série dans ce dossier racine.

    Deux séries différentes peuvent donner le même nom (« Monster » de deux auteurs,
    titre FR identique) : elles écriraient dans le même dossier et Komga les mélangerait.
    La seconde reçoit alors un suffixe (titre principal, sinon identifiant MangaDex)."""
    rows = await ctx.db.fetchall(
        "SELECT folder_name FROM requests WHERE root_folder_id = ? AND mangadex_id != ?",
        (root_id, series.mangadex_id))
    taken = {r["folder_name"].casefold() for r in rows}
    base = current or series.folder_name
    if base.casefold() not in taken:
        return base
    candidates = []
    if series.title_main and series.title_main.casefold() != series.title.casefold():
        candidates.append(paths.sanitize_folder_name(f"{series.title} ({series.title_main})"))
    candidates.append(paths.sanitize_folder_name(f"{series.title} ({series.mangadex_id[:8]})"))
    for name in candidates:
        if name.casefold() not in taken:
            return name
    return paths.sanitize_folder_name(f"{series.title} ({series.mangadex_id})")


async def _adopt_existing(ctx: Context, infohash: str | None, exc: AppError) -> tuple[str, str]:
    """Le torrent est déjà dans Deluge (demande retirée puis refaite, ajout à la main…) :
    on le reprend au lieu de refuser. Renvoie (infohash, dossier où Deluge l'écrit)."""
    if not infohash:
        raise exc
    st = (await ctx.deluge.torrents_status([infohash])).get(infohash)
    if st is None:
        raise exc
    if (st.get("state") or "").lower() == "paused":
        await ctx.deluge.resume(infohash)
    log.info("Torrent déjà présent dans Deluge, repris : %s (%s)", st.get("name"), st.get("save_path"))
    return infohash, (st.get("save_path") or "").rstrip("/")


async def _hash_taken(ctx: Context, infohash: str, own_id: int | None) -> bool:
    """Infohash déjà utilisé par une AUTRE demande (renvoyer son propre torrent reste permis)."""
    other = await ctx.db.get_request_by_hash(infohash)
    return other is not None and other["id"] != own_id


async def dispatch(ctx: Context, series: SeriesRef, root: dict, result: TorrentResult, *, source: str,
                   search_query: str | None = None, replace: bool = False,
                   skip_hashes: frozenset[str] = frozenset()) -> dict:
    """Envoie un résultat à Deluge et enregistre/actualise la demande de la série.

    `replace` : la série a déjà une demande envoyée (torrent introuvable, en erreur…) ;
    on lui associe un autre torrent. L'ancien reste dans Deluge : on ne le supprime pas.
    Une demande terminée (disponible dans Komga) ne se remplace pas.
    `skip_hashes` : torrents à ne pas renvoyer (déjà essayés), vérifiés une fois l'infohash connu."""
    async with ctx.series_locks[series.mangadex_id]:
        existing = await ctx.db.get_request_by_series(series.mangadex_id)
        if existing and existing["status"] != WAITING:
            if not replace:
                raise AppError("ALREADY_REQUESTED")
            if existing["status"] == AVAILABLE:
                raise AppError("REPLACE_AVAILABLE")
        own_id = existing["id"] if existing else None
        tried = tried_hashes(existing) if existing else []
        if existing and existing["infohash"] and existing["infohash"] not in tried:
            tried.append(existing["infohash"])
        known_hash = result.infohash or magnet_infohash(result.magnet or "")
        if known_hash and await _hash_taken(ctx, known_hash, own_id):
            raise AppError("ALREADY_REQUESTED")

        if result.link:
            kind, payload = await ctx.jackett.fetch_torrent(result.link)
        elif result.magnet:
            kind, payload = "magnet", result.magnet
        else:
            raise AppError("TORRENT_DOWNLOAD_FAILED", detail="ni lien ni magnet")

        computed = info_hash(payload) if kind == "file" else magnet_infohash(payload)
        if (computed or known_hash) in skip_hashes:
            raise AppError("ALREADY_REQUESTED", detail="torrent déjà essayé pour cette série")
        if computed and computed != known_hash and await _hash_taken(ctx, computed, own_id):
            raise AppError("ALREADY_REQUESTED")

        folder = await unique_folder(ctx, series, root["id"], existing["folder_name"] if existing else None)
        dest = paths.destination(root["path"], folder)
        filename = (torrent_name(payload) if kind == "file" else None) or f"{folder}.torrent"
        try:
            torrent_id = await ctx.deluge.add_torrent(kind, payload, filename, {
                "download_location": dest,
                # Deluge est partagé (Sonarr) : si « déplacer une fois terminé » est actif
                # par défaut, les fichiers partiraient ailleurs et Komga ne les verrait jamais.
                "move_completed": False,
            })
        except AppError as exc:
            if exc.code != "DELUGE_DUPLICATE":
                raise
            torrent_id, save_path = await _adopt_existing(ctx, (computed or known_hash or "").lower() or None, exc)
            if save_path and save_path != dest:
                # Les fichiers restent où Deluge les a mis ; Komga y cherchera la série.
                dest = save_path
                if posixpath.dirname(save_path) == root["path"].rstrip("/"):
                    folder = posixpath.basename(save_path)
        infohash = (torrent_id or computed or known_hash or "").lower() or None
        if torrent_id and ctx.settings.deluge_label:
            await ctx.deluge.apply_label(torrent_id, ctx.settings.deluge_label)
        log.info("Envoyé à Deluge (%s) : %s -> %s", source, result.title, dest)

        fields = dict(
            title=series.title, title_main=series.title_main, title_fr=series.title_fr,
            folder_name=folder, cover_file=series.cover_file, match_terms=series.match_terms,
            root_folder_id=root["id"], destination=dest, status=SENT, source=source,
            infohash=infohash, torrent_title=result.title, indexer=result.indexer,
            size_bytes=result.size, sent_at=now_iso(), komga_error=None,
            # repart de zéro (après un remplacement, rien de l'ancien torrent ne subsiste)
            completed_at=None, scan_requested_at=None, scan_checks=0, komga_series_id=None,
            done_bytes=None, progress_at=None, stalled_at=None, content_name=None,
            # torrents déjà essayés pour cette série : un remplacement automatique ne les reprend pas
            tried_hashes=json.dumps(tried) if tried else None,
        )
        if search_query:
            fields["search_query"] = search_query
        try:
            if existing:
                await ctx.db.update_request(existing["id"], **fields)
                request_id = existing["id"]
            else:
                request_id = await ctx.db.insert_request(mangadex_id=series.mangadex_id, **fields)
        except sqlite3.IntegrityError as exc:
            raise AppError("ALREADY_REQUESTED", detail=str(exc)) from exc
        how = "automatiquement" if source == "auto" else "à Deluge"
        if existing and existing["status"] != WAITING:
            await ctx.db.add_event(request_id, "replaced", f"Torrent remplacé par {result.title}")
            old = existing["infohash"]
            if old and old != infohash:
                await drop_old_torrent(ctx, old, existing.get("content_name"), infohash)
        else:
            await ctx.db.add_event(request_id, "sent", f"Envoyé {how} : {result.title}")
        return await ctx.db.get_request(request_id)


async def drop_old_torrent(ctx: Context, old: str, old_name: str | None, new: str | None) -> None:
    """Torrent remplacé : retiré de Deluge avec ses fichiers partiels, qui sinon
    formeraient une deuxième série dans Komga.

    Si l'ancien et le nouveau torrent portent le même nom, ils écrivent dans les mêmes
    fichiers (Deluge peut reprendre les données déjà là) : on garde alors les fichiers."""
    try:
        statuses = await ctx.deluge.torrents_status([h for h in (old, new) if h])
    except AppError as exc:  # le nouveau torrent est parti : ne pas faire échouer l'envoi
        log.warning("Ancien torrent %s laissé dans Deluge : %s", old, exc.message)
        return
    if old not in statuses:
        return  # déjà parti de Deluge (supprimé à la main, par Sonarr…)
    old_name = statuses[old].get("name") or old_name
    new_name = (statuses.get(new or "") or {}).get("name")
    keep_files = bool(old_name and new_name and old_name == new_name)
    if await ctx.deluge.remove(old, remove_data=not keep_files):
        log.info("Ancien torrent retiré de Deluge%s : %s", " (fichiers gardés)" if keep_files else " avec ses fichiers",
                 old_name or old)


def tried_hashes(row: dict) -> list[str]:
    try:
        data = json.loads(row.get("tried_hashes") or "[]")
    except ValueError:
        return []
    return [h for h in data if isinstance(h, str)]


def torrent_hashes(row: dict) -> list[str]:
    """Torrent actuel de la demande, puis ceux qu'il a remplacés."""
    out = [row["infohash"]] if row.get("infohash") else []
    return out + [h for h in tried_hashes(row) if h not in out]


# ---- suivi --------------------------------------------------------------------

LIVE_LABELS = {
    "downloading": "Téléchargement",
    "seeding": "Seed",
    "paused": "En pause",
    "error": "Erreur Deluge",
    "missing": "Introuvable dans Deluge",
    "stalled": "Bloqué : plus de sources",
    "queued": "En file d'attente",
    "checking": "Vérification",
    "completed": "Terminé",
    "scanning": "Scan Komga en cours",
    "available": "Disponible dans Komga",
    "unknown": "État Deluge inconnu",
}


def live_state(row: dict, st: dict | None, deluge_ok: bool) -> str:
    if row["status"] == AVAILABLE:
        return "available"
    if not deluge_ok:
        return "unknown"
    if st is None:
        return "missing"
    state = (st.get("state") or "").lower()
    finished = st.get("is_finished") or (st.get("progress") or 0) >= 100
    if state == "error":
        return "error"
    if row["status"] == SCANNING:
        return "scanning"
    if state == "paused":
        return "completed" if finished else "paused"
    if state == "seeding" or finished:
        return "seeding"
    if state in ("queued",):
        return "queued"
    if state in ("checking", "allocating", "moving"):
        return "checking"
    if row.get("stalled_at"):
        return "stalled"
    return "downloading"


def _parse(ts: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(ts) if ts else None
    except ValueError:
        return None


PAUSE_REFRESH = timedelta(minutes=5)


async def _track_progress(ctx: Context, row: dict, st: dict | None) -> None:
    """Détecte un téléchargement bloqué : Deluge le dit « Downloading » mais plus aucun
    octet n'arrive (aucun seeder joignable, magnet sans métadonnées…). Deluge ne signale
    jamais ce cas lui-même : sans ce suivi, la demande resterait « en cours » indéfiniment."""
    now = now_iso()
    # Torrent disparu de Deluge (supprimé à la main, par Sonarr…) ou en erreur : il ne
    # reprendra pas seul. On le traite comme un blocage, remplacé après le même délai.
    lost = st is None or (st.get("state") or "").lower() == "error"
    done = int(st.get("total_done") or 0) if st else 0
    state = "downloading" if lost else (st.get("state") or "").lower()
    fields: dict = {}
    if not lost and (row.get("done_bytes") is None or done > row["done_bytes"]):
        fields = dict(done_bytes=done, progress_at=now, stalled_at=None)
    elif state != "downloading":
        # en pause, en file d'attente, en vérification : ce n'est pas un manque de sources,
        # le chronomètre ne tourne pas. Il est recalé au plus toutes les 5 min (et non à
        # chaque rafraîchissement de la page Demandes, toutes les 5 s).
        since = _parse(row.get("progress_at"))
        if since is None or datetime.fromisoformat(now) - since >= PAUSE_REFRESH:
            fields = dict(progress_at=now)
    elif ctx.settings.stall_hours > 0 and not row.get("stalled_at"):
        since = _parse(row.get("progress_at"))
        if since is None:
            fields = dict(progress_at=now)
        elif datetime.fromisoformat(now) - since >= timedelta(hours=ctx.settings.stall_hours):
            fields = dict(stalled_at=now)
            await ctx.db.add_event(row["id"], "stalled", (
                ("Introuvable dans Deluge" if st is None else "En erreur dans Deluge") if lost
                else "Bloqué : plus aucune donnée reçue") + f" depuis {ctx.settings.stall_hours:g} h")
            if lost:
                log.warning("Torrent %s depuis %s : %s", "introuvable dans Deluge" if st is None else "en erreur",
                            row["progress_at"], row["title"])
            else:
                log.warning("Téléchargement bloqué depuis %s (aucune donnée reçue, %s seeder(s) connecté(s) "
                            "sur %s annoncé(s) par le tracker) : %s",
                            row["progress_at"], st.get("num_seeds", "?"), st.get("total_seeds", "?"), row["title"])
    if fields:
        await ctx.db.update_request(row["id"], **fields)
        row.update(fields)


async def apply_deluge_status(ctx: Context, rows: list[dict], statuses: dict[str, dict]) -> None:
    """Fait avancer sent → downloading → completed d'après Deluge."""
    for row in rows:
        if row["status"] not in (SENT, DOWNLOADING) or not row["infohash"]:
            continue
        st = statuses.get(row["infohash"])
        if st is None:
            await _track_progress(ctx, row, None)
            continue
        finished = st.get("is_finished") or (st.get("progress") or 0) >= 100
        if finished:
            # Nom du torrent dans Deluge = sous-dossier créé dans <racine>/<série> s'il a
            # plusieurs fichiers : sert à reconnaître SA série Komga (komga_sync.find_in).
            await ctx.db.update_request(row["id"], status=COMPLETED, completed_at=now_iso(),
                                        content_name=st.get("name") or None)
            row["status"] = COMPLETED
            await ctx.db.add_event(row["id"], "completed", "Téléchargement terminé")
            log.info("Téléchargement terminé : %s", row["title"])
            continue
        if row["status"] == SENT:
            await ctx.db.update_request(row["id"], status=DOWNLOADING)
            row["status"] = DOWNLOADING
        await _track_progress(ctx, row, st)


def _public_row(ctx: Context, row: dict) -> dict:
    return {
        "id": row["id"],
        "mangadex_id": row["mangadex_id"],
        "title": row["title"],
        "cover_url": catalog.cover_url(row["mangadex_id"], row["cover_file"]),
        "destination": row["destination"],
        "status": row["status"],
        "source": row["source"],
        "torrent_title": row["torrent_title"],
        "indexer": row["indexer"],
        "size": row["size_bytes"],
        "created_at": row["created_at"],
        "sent_at": row["sent_at"],
        "completed_at": row["completed_at"],
        "komga_url": ctx.komga_link(row["komga_series_id"]),
        "komga_error": message_for(row["komga_error"]),
        "komga_error_code": row["komga_error"],
        "search_query": row["search_query"],
        "last_search_at": row["last_search_at"],
        "last_search_result": row["last_search_result"],
        "stalled_at": row.get("stalled_at"),
        "progress_at": row.get("progress_at"),
    }


async def _live_items(ctx: Context, active: list[dict]) -> tuple[list[dict], str | None]:
    """Fusionne des demandes envoyées avec l'état Deluge (un seul appel pour toutes)."""
    statuses: dict[str, dict] = {}
    deluge_error = None
    hashes = [r["infohash"] for r in active if r["infohash"] and r["status"] != AVAILABLE]
    if hashes:
        try:
            statuses = await ctx.deluge.torrents_status(hashes)
            await apply_deluge_status(ctx, active, statuses)
        except AppError as exc:
            deluge_error = exc.message
    items = []
    for row in active:
        st = statuses.get(row["infohash"] or "")
        state = live_state(row, st, deluge_error is None)
        item = _public_row(ctx, row)
        item.update(
            live_state=state,
            live_label=LIVE_LABELS[state],
            # progression inconnue (torrent perdu, Deluge muet) : None, jamais un faux 0 %
            progress=round(st.get("progress", 0), 1) if st else (100.0 if row["status"] == AVAILABLE else None),
            speed=st.get("download_payload_rate") if st else None,
            eta=st.get("eta") if st else None,
            seeds=st.get("num_seeds") if st else None,
            peers=st.get("num_peers") if st else None,
            # seeders annoncés par le tracker : 0 connecté sur N connus ≠ torrent mort (0 sur 0)
            swarm_seeds=st.get("total_seeds") if st else None,
            can_scan=ctx.komga_enabled and row["status"] in (COMPLETED, SCANNING, AVAILABLE),
        )
        items.append(item)
    return items, deluge_error


async def list_requests(ctx: Context) -> dict:
    active = await ctx.db.requests_by_status(*ACTIVE_STATUSES)
    waiting = await ctx.db.requests_by_status(WAITING)
    items, deluge_error = await _live_items(ctx, active)
    return {
        "active": items,
        "waiting": [_public_row(ctx, r) for r in waiting],
        "deluge_error": deluge_error,
        "komga_enabled": ctx.komga_enabled,
    }


async def get_one(ctx: Context, request_id: int) -> dict:
    """Une seule demande avec son état Deluge (bloc « demande en cours » de la fiche)."""
    row = await ctx.db.get_request(request_id)
    if row is None:
        raise AppError("REQUEST_NOT_FOUND")
    if row["status"] == WAITING:
        item, deluge_error = _public_row(ctx, row), None
    else:
        items, deluge_error = await _live_items(ctx, [row])
        item = items[0]
    return {**item, "root_folder_id": row["root_folder_id"], "deluge_error": deluge_error,
            "komga_enabled": ctx.komga_enabled, "events": await ctx.db.events(request_id)}


async def remove(ctx: Context, request_id: int, delete_files: bool = False) -> None:
    """Retire la demande de la liste. Par défaut, le torrent et les fichiers restent.

    `delete_files` : supprime aussi la série du disque. Les torrents de la demande
    (actuel et remplacés) sont retirés de Deluge avec leurs fichiers ; si Deluge ne les
    a plus mais que Komga connaît la série, Komga supprime ses fichiers. Un scan Komga
    est ensuite demandé : la série part dans la corbeille, vidée automatiquement."""
    row = await ctx.db.get_request(request_id)
    if row is None:
        raise AppError("REQUEST_NOT_FOUND")
    if delete_files:
        await _delete_files(ctx, row)
    if not await ctx.db.delete_request(request_id):
        raise AppError("REQUEST_NOT_FOUND")


async def _delete_files(ctx: Context, row: dict) -> None:
    hashes = torrent_hashes(row)
    present = await ctx.deluge.torrents_status(hashes) if hashes else {}
    removed = False
    for h in hashes:
        if h in present:
            removed = await ctx.deluge.remove(h, remove_data=True) or removed
    log.info("« %s » supprimée : %d torrent(s) retiré(s) de Deluge avec leurs fichiers",
             row["title"], sum(h in present for h in hashes))
    if not ctx.komga_enabled:
        return
    root = await ctx.db.get_root(row["root_folder_id"])
    library_id = (root or {}).get("komga_library_id")
    try:
        if not removed and row.get("komga_series_id"):
            await ctx.komga.delete_series_files(row["komga_series_id"])
            log.info("« %s » : fichiers supprimés par Komga (torrent absent de Deluge)", row["title"])
        elif library_id:
            await ctx.komga.scan(library_id)
    except AppError as exc:
        log.warning("Suppression de « %s » côté Komga incomplète : %s", row["title"], exc.message)


async def clear_available(ctx: Context) -> int:
    """« Retirer les terminées » : retire de la liste les demandes disponibles dans Komga."""
    rows = await ctx.db.requests_by_status(AVAILABLE)
    for row in rows:
        await ctx.db.delete_request(row["id"])
    return len(rows)
