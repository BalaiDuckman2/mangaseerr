"""Routes HTTP (fines : la logique est dans services/)."""
from __future__ import annotations

import logging
import os
import re
import tempfile
from typing import Literal

from fastapi import APIRouter, Query, Request
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field

from .context import Context
from .errors import AppError
from .services import catalog, discovery, komga_sync, requests, roots, status, torrents, watchlist

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api")

UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
COVER_RE = re.compile(r"^[A-Za-z0-9-]{1,80}\.(?:jpg|jpeg|png|webp|gif)$")
ANILIST_COVER_RE = re.compile(r"^[A-Za-z0-9-]{1,80}\.(?:jpg|jpeg|png|webp)$")


def ctx_of(request: Request) -> Context:
    return request.app.state.ctx


def check_series_id(series_id: str) -> str:
    if not UUID_RE.match(series_id):
        raise AppError("SERIES_NOT_FOUND")
    return series_id


# ---- catalogue -------------------------------------------------------------------

@router.get("/discover")
async def discover_meta():
    return discovery.meta()


@router.get("/discover/{key}")
async def discover_section(request: Request, key: str, genre: str | None = Query(None, max_length=40),
                           page: int = Query(1, ge=1, le=50)):
    return await discovery.section(ctx_of(request), key, genre, page)


@router.get("/anilist/{anilist_id}/resolve")
async def anilist_resolve(request: Request, anilist_id: int):
    return {"mangadex_id": await discovery.resolve(ctx_of(request), anilist_id)}


@router.get("/search")
async def search(request: Request, q: str = Query(..., min_length=1, max_length=200), offset: int = Query(0, ge=0, le=9000)):
    return await catalog.search(ctx_of(request), q, offset)


@router.get("/series/{series_id}")
async def series(request: Request, series_id: str):
    return await catalog.get_series(ctx_of(request), check_series_id(series_id))


@router.get("/series/{series_id}/torrents")
async def series_torrents(request: Request, series_id: str, q: str | None = Query(None, max_length=200)):
    # Tous les résultats sont renvoyés ; ceux à masquer par défaut portent `discarded: true`
    # (le paramètre historique `all_languages` est ignoré : le filtre se fait côté interface).
    return await torrents.search(ctx_of(request), check_series_id(series_id), q)


# ---- demandes --------------------------------------------------------------------

class SendBody(BaseModel):
    token: str = Field(min_length=1, max_length=64)
    root_folder_id: int | None = None
    mode: Literal["manual", "best"] = "manual"
    # Remplace le torrent d'une demande déjà envoyée (introuvable, en erreur…) ; sans lui,
    # une série déjà demandée est refusée (ALREADY_REQUESTED).
    replace: bool = False


class WatchBody(BaseModel):
    mangadex_id: str
    root_folder_id: int | None = None
    query: str | None = Field(None, max_length=200)


class WatchPatch(BaseModel):
    query: str = Field(max_length=200)


@router.post("/requests", status_code=201)
async def create_request(request: Request, body: SendBody):
    row = await requests.send_from_token(ctx_of(request), body.token, body.root_folder_id, body.mode, body.replace)
    return {"id": row["id"], "status": row["status"], "destination": row["destination"]}


@router.get("/requests")
async def list_requests(request: Request):
    return await requests.list_requests(ctx_of(request))


# Déclarée avant /requests/{request_id} : « clear-available » n'est pas un identifiant.
@router.post("/requests/clear-available")
async def clear_available(request: Request):
    return {"removed": await requests.clear_available(ctx_of(request))}


@router.get("/requests/{request_id}")
async def get_request(request: Request, request_id: int):
    return await requests.get_one(ctx_of(request), request_id)


@router.delete("/requests/{request_id}", status_code=204)
async def delete_request(request: Request, request_id: int, files: bool = False):
    # files=true : supprime aussi la série du disque (Deluge, puis Komga)
    await requests.remove(ctx_of(request), request_id, delete_files=files)
    return Response(status_code=204)


@router.post("/requests/{request_id}/scan")
async def scan_request(request: Request, request_id: int):
    row = await komga_sync.scan_now(ctx_of(request), request_id)
    return {"id": row["id"], "status": row["status"]}


@router.post("/watchlist", status_code=201)
async def add_watch(request: Request, body: WatchBody):
    row = await watchlist.add(ctx_of(request), check_series_id(body.mangadex_id), body.root_folder_id, body.query)
    return {"id": row["id"], "status": row["status"]}


@router.patch("/watchlist/{request_id}")
async def patch_watch(request: Request, request_id: int, body: WatchPatch):
    row = await watchlist.set_query(ctx_of(request), request_id, body.query)
    return {"id": row["id"], "status": row["status"], "search_query": row["search_query"]}


@router.post("/watchlist/{request_id}/retry")
async def retry_watch(request: Request, request_id: int):
    row = await watchlist.retry(ctx_of(request), request_id)
    return {"id": row["id"], "status": row["status"], "last_search_result": row["last_search_result"]}


# ---- réglages --------------------------------------------------------------------

class RootBody(BaseModel):
    path: str = Field(min_length=1, max_length=500)


class RootPatch(BaseModel):
    is_default: bool | None = None
    komga_library_id: str | None = None


@router.get("/roots")
async def get_roots(request: Request):
    return await roots.list_roots(ctx_of(request))


@router.post("/roots", status_code=201)
async def post_root(request: Request, body: RootBody):
    return await roots.add_root(ctx_of(request), body.path)


@router.patch("/roots/{root_id}")
async def patch_root(request: Request, root_id: int, body: RootPatch):
    changes = {k: getattr(body, k) for k in body.model_fields_set}
    return await roots.update_root(ctx_of(request), root_id, changes)


@router.delete("/roots/{root_id}", status_code=204)
async def del_root(request: Request, root_id: int):
    await roots.delete_root(ctx_of(request), root_id)
    return Response(status_code=204)


@router.get("/komga/libraries")
async def komga_libraries(request: Request):
    return await roots.komga_libraries(ctx_of(request))


@router.get("/jackett/indexers")
async def jackett_indexers(request: Request):
    ctx = ctx_of(request)
    french = ctx.settings.jackett_french_indexers
    return [{**i, "french": i["id"].lower() in french} for i in await ctx.jackett.indexers()]


@router.get("/config")
async def config(request: Request):
    ctx = ctx_of(request)
    return {"settings": ctx.settings.public_view(), "komga_enabled": ctx.komga_enabled}


@router.get("/status")
async def get_status(request: Request):
    return await status.check_all(ctx_of(request))


# ---- couvertures -----------------------------------------------------------------

async def _cached_cover(folder: str, name: str, fetch, label: str) -> Response:
    path = os.path.join(folder, name)
    if not os.path.exists(path):
        try:
            data = await fetch()
        except AppError as exc:
            log.info("Couverture indisponible %s : %s", label, exc.code)
            return Response(status_code=404)
        os.makedirs(folder, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=folder, suffix=".part")
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        os.replace(tmp, path)
    media = "image/png" if name.endswith(".png") else "image/webp" if name.endswith(".webp") else "image/jpeg"
    return FileResponse(path, media_type=media, headers={"Cache-Control": "public, max-age=604800, immutable"})


# Déclarée avant la route MangaDex générique, sinon « anilist » serait pris pour un id.
@router.get("/covers/anilist/{file_name}")
async def anilist_cover(request: Request, file_name: str):
    if not ANILIST_COVER_RE.match(file_name):
        return Response(status_code=404)
    ctx = ctx_of(request)
    return await _cached_cover(os.path.join(ctx.settings.data_dir, "covers", "anilist"), file_name,
                               lambda: ctx.anilist.cover(file_name), f"anilist/{file_name}")


@router.get("/covers/{series_id}/{file_name}")
async def cover(request: Request, series_id: str, file_name: str):
    # Validation stricte : empêche toute traversée de chemin ou requête arbitraire.
    if not UUID_RE.match(series_id) or not COVER_RE.match(file_name):
        return Response(status_code=404)
    ctx = ctx_of(request)
    return await _cached_cover(os.path.join(ctx.settings.data_dir, "covers", series_id), f"{file_name}.512.jpg",
                               lambda: ctx.mangadex.cover(series_id, file_name), f"{series_id}/{file_name}")
