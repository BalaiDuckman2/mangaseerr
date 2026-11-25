"""Demandes : envoi à Deluge, suivi de l'état, suppression."""
from __future__ import annotations

import logging
import sqlite3

from ..context import Context
from ..core import paths
from ..core.bencode import info_hash, magnet_infohash, torrent_name
from ..core.platforms import Platform
from ..core.torznab import TorrentResult
from ..db import ACTIVE_STATUSES, COMPLETED, DOWNLOADING, SENT, now_iso
from ..errors import AppError
from . import catalog, torrents

log = logging.getLogger(__name__)


async def resolve_root(ctx: Context, root_id: int | None) -> dict:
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
    if mode == "best" and (not torrents.is_best(ctx, stored) or not stored.analysis.trusted):
        # Revérification côté serveur : le front ne peut pas forcer un envoi « auto ».
        raise AppError("NO_TRUSTED_RESULT")
    game = await catalog.get_game_raw(ctx, stored.igdb_id)
    p = torrents.platform_or_error(ctx, stored.platform)
    existing = await ctx.db.get_request_for(game["id"], p.key) if replace else None
    # Un remplacement garde le dossier racine de la demande d'origine.
    root = await resolve_root(ctx, existing["root_folder_id"] if existing else root_id)
    return await dispatch(ctx, game, p, root, stored.result, source=mode, replace=replace)


async def _adopt_existing(ctx: Context, infohash: str | None, exc: AppError) -> tuple[str, str]:
    """Le torrent est déjà dans Deluge (demande retirée puis refaite…) : on le reprend."""
    if not infohash:
        raise exc
    st = (await ctx.deluge.torrents_status([infohash])).get(infohash)
    if st is None:
        raise exc
    if (st.get("state") or "").lower() == "paused":
        await ctx.deluge.resume(infohash)
    return infohash, (st.get("save_path") or "").rstrip("/")


async def _hash_taken(ctx: Context, infohash: str, own_id: int | None) -> bool:
    other = await ctx.db.get_request_by_hash(infohash)
    return other is not None and other["id"] != own_id


def destination(ctx: Context, root: dict, p: Platform) -> str:
    """<racine>/<dossier de la console> : Deluge y dépose le jeu tel quel, comme sur la Thor."""
    return paths.destination(root["path"], ctx.settings.folder_for(p))


async def dispatch(ctx: Context, game: dict, p: Platform, root: dict, result: TorrentResult, *, source: str,
                   replace: bool = False) -> dict:
    async with ctx.locks[(game["id"], p.key)]:
        existing = await ctx.db.get_request_for(game["id"], p.key)
        if existing and not replace:
            raise AppError("ALREADY_REQUESTED")
        own_id = existing["id"] if existing else None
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
        if computed and computed != known_hash and await _hash_taken(ctx, computed, own_id):
            raise AppError("ALREADY_REQUESTED")

        dest = destination(ctx, root, p)
        title = game.get("name") or "Sans titre"
        filename = (torrent_name(payload) if kind == "file" else None) or f"{paths.sanitize_folder_name(title)}.torrent"
        try:
            torrent_id = await ctx.deluge.add_torrent(kind, payload, filename, {
                "download_location": dest,
                # Deluge peut être partagé : « déplacer une fois terminé » enverrait le jeu ailleurs.
                "move_completed": False,
            })
        except AppError as exc:
            if exc.code != "DELUGE_DUPLICATE":
                raise
            torrent_id, save_path = await _adopt_existing(ctx, (computed or known_hash or "").lower() or None, exc)
            if save_path:
                dest = save_path
        infohash = (torrent_id or computed or known_hash or "").lower() or None
        if torrent_id and ctx.settings.deluge_label:
            await ctx.deluge.apply_label(torrent_id, ctx.settings.deluge_label)
        log.info("Envoyé à Deluge (%s) : %s -> %s", source, result.title, dest)

        fields = dict(
            title=title, cover_id=(game.get("cover") or {}).get("image_id"), year=catalog.card(ctx, game)["year"],
            root_folder_id=root["id"], destination=dest, status=SENT, source=source, infohash=infohash,
            torrent_title=result.title, indexer=result.indexer, size_bytes=result.size, sent_at=now_iso(),
            completed_at=None, content_name=None,
        )
        try:
            if existing:
                await ctx.db.update_request(existing["id"], **fields)
                request_id = existing["id"]
            else:
                request_id = await ctx.db.insert_request(igdb_id=game["id"], platform=p.key, **fields)
        except sqlite3.IntegrityError as exc:
            raise AppError("ALREADY_REQUESTED", detail=str(exc)) from exc
        if existing:
            await ctx.db.add_event(request_id, "replaced", f"Torrent remplacé par {result.title}")
            old = existing["infohash"]
            if old and old != infohash:
                await _drop_old_torrent(ctx, old, infohash)
        else:
            how = "automatiquement (meilleur résultat)" if source == "best" else "à Deluge"
            await ctx.db.add_event(request_id, "sent", f"Envoyé {how} : {result.title}")
        return await ctx.db.get_request(request_id)


async def _drop_old_torrent(ctx: Context, old: str, new: str | None) -> None:
    """Torrent remplacé : retiré de Deluge avec ses fichiers partiels (sinon deux copies
    du jeu partiraient vers la Thor), sauf s'il porte le même nom que le nouveau."""
    try:
        statuses = await ctx.deluge.torrents_status([h for h in (old, new) if h])
    except AppError as exc:
        log.warning("Ancien torrent %s laissé dans Deluge : %s", old, exc.message)
        return
    if old not in statuses:
        return
    old_name = statuses[old].get("name")
    new_name = (statuses.get(new or "") or {}).get("name")
    keep = bool(old_name and new_name and old_name == new_name)
    await ctx.deluge.remove(old, remove_data=not keep)


# ---- suivi --------------------------------------------------------------------

LIVE_LABELS = {
    "downloading": "Téléchargement",
    "seeding": "Téléchargé",
    "paused": "En pause",
    "error": "Erreur Deluge",
    "missing": "Introuvable dans Deluge",
    "queued": "En file d'attente",
    "checking": "Vérification",
    "completed": "Téléchargé",
    "unknown": "État Deluge inconnu",
}


def live_state(row: dict, st: dict | None, deluge_ok: bool) -> str:
    if not deluge_ok:
        return "completed" if row["status"] == COMPLETED else "unknown"
    if st is None:
        return "completed" if row["status"] == COMPLETED else "missing"
    state = (st.get("state") or "").lower()
    finished = st.get("is_finished") or (st.get("progress") or 0) >= 100
    if state == "error":
        return "error"
    if state == "paused":
        return "completed" if finished else "paused"
    if state == "seeding" or finished:
        return "seeding"
    if state == "queued":
        return "queued"
    if state in ("checking", "allocating", "moving"):
        return "checking"
    return "downloading"


async def apply_deluge_status(ctx: Context, rows: list[dict], statuses: dict[str, dict]) -> None:
    """Fait avancer sent → downloading → completed d'après Deluge."""
    for row in rows:
        if row["status"] not in (SENT, DOWNLOADING) or not row["infohash"]:
            continue
        st = statuses.get(row["infohash"])
        if st is None:
            continue
        if st.get("is_finished") or (st.get("progress") or 0) >= 100:
            await ctx.db.update_request(row["id"], status=COMPLETED, completed_at=now_iso(),
                                        content_name=st.get("name") or None)
            row["status"] = COMPLETED
            await ctx.db.add_event(row["id"], "completed", "Téléchargement terminé : prêt pour la synchro vers la Thor")
            log.info("Téléchargement terminé : %s (%s)", row["title"], row["platform"])
        elif row["status"] == SENT:
            await ctx.db.update_request(row["id"], status=DOWNLOADING)
            row["status"] = DOWNLOADING


def _public_row(ctx: Context, row: dict) -> dict:
    p = ctx.settings.platform(row["platform"])
    return {
        "id": row["id"],
        "igdb_id": row["igdb_id"],
        "platform": row["platform"],
        "platform_name": p.name if p else row["platform"],
        "title": row["title"],
        "year": row["year"],
        "cover_url": catalog.image_url(row["cover_id"]),
        "destination": row["destination"],
        "status": row["status"],
        "source": row["source"],
        "torrent_title": row["torrent_title"],
        "indexer": row["indexer"],
        "size": row["size_bytes"],
        "created_at": row["created_at"],
        "sent_at": row["sent_at"],
        "completed_at": row["completed_at"],
    }


async def _live_items(ctx: Context, rows: list[dict]) -> tuple[list[dict], str | None]:
    statuses: dict[str, dict] = {}
    deluge_error = None
    hashes = [r["infohash"] for r in rows if r["infohash"]]
    if hashes:
        try:
            statuses = await ctx.deluge.torrents_status(hashes)
            await apply_deluge_status(ctx, rows, statuses)
        except AppError as exc:
            deluge_error = exc.message
    items = []
    for row in rows:
        st = statuses.get(row["infohash"] or "")
        state = live_state(row, st, deluge_error is None)
        item = _public_row(ctx, row)
        item.update(
            status=row["status"],
            live_state=state,
            live_label=LIVE_LABELS[state],
            progress=round(st.get("progress", 0), 1) if st else (100.0 if row["status"] == COMPLETED else None),
            speed=st.get("download_payload_rate") if st else None,
            eta=st.get("eta") if st else None,
            seeds=st.get("num_seeds") if st else None,
            peers=st.get("num_peers") if st else None,
        )
        items.append(item)
    return items, deluge_error


async def list_requests(ctx: Context) -> dict:
    rows = await ctx.db.requests_by_status(*ACTIVE_STATUSES)
    items, deluge_error = await _live_items(ctx, rows)
    return {"items": items, "deluge_error": deluge_error}


async def get_one(ctx: Context, request_id: int) -> dict:
    row = await ctx.db.get_request(request_id)
    if row is None:
        raise AppError("REQUEST_NOT_FOUND")
    items, deluge_error = await _live_items(ctx, [row])
    return {**items[0], "root_folder_id": row["root_folder_id"], "deluge_error": deluge_error,
            "events": await ctx.db.events(request_id)}


async def remove(ctx: Context, request_id: int, delete_files: bool = False) -> None:
    """Retire la demande. `delete_files` : retire aussi le torrent de Deluge avec le jeu
    (Syncthing le supprimera ensuite de la Thor si le dossier est en mode « envoi »)."""
    row = await ctx.db.get_request(request_id)
    if row is None:
        raise AppError("REQUEST_NOT_FOUND")
    if delete_files and row["infohash"]:
        present = await ctx.deluge.torrents_status([row["infohash"]])
        if row["infohash"] in present:
            await ctx.deluge.remove(row["infohash"], remove_data=True)
            log.info("« %s » supprimé du disque", row["title"])
    if not await ctx.db.delete_request(request_id):
        raise AppError("REQUEST_NOT_FOUND")


async def clear_completed(ctx: Context) -> int:
    rows = await ctx.db.requests_by_status(COMPLETED)
    for row in rows:
        await ctx.db.delete_request(row["id"])
    return len(rows)


async def tick(ctx: Context) -> None:
    """Surveillance périodique : fait avancer les demandes même sans interface ouverte."""
    rows = await ctx.db.requests_by_status(SENT, DOWNLOADING)
    hashes = [r["infohash"] for r in rows if r["infohash"]]
    if hashes:
        await apply_deluge_status(ctx, rows, await ctx.deluge.torrents_status(hashes))


