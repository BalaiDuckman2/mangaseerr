"""Routes HTTP (fines : la logique est dans services/)."""
from __future__ import annotations

import logging
import os
import tempfile
from typing import Literal

from fastapi import APIRouter, Path, Query, Request
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field

from .clients.igdb import IMAGE_ID_RE, IMAGE_SIZES
from .context import Context
from .errors import AppError
from .services import catalog, requests, roots, status, torrents

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api")


def ctx_of(request: Request) -> Context:
    return request.app.state.ctx


# ---- catalogue -------------------------------------------------------------------

@router.get("/discover")
async def discover_meta(request: Request):
    return catalog.meta(ctx_of(request))


@router.get("/discover/{key}")
async def discover_section(request: Request, key: str, platform: str | None = Query(None, max_length=20),
                           page: int = Query(1, ge=1, le=25), sort: str | None = Query(None, max_length=20),
                           genre: str | None = Query(None, max_length=20), mode: str | None = Query(None, max_length=20),
                           decade: int | None = Query(None), min_rating: int | None = Query(None)):
    return await catalog.section(ctx_of(request), key, platform, page, sort=sort, genre=genre, mode=mode,
                                 decade=decade, min_rating=min_rating)


@router.get("/search")
async def search(request: Request, q: str = Query(..., min_length=1, max_length=200),
                 platform: str | None = Query(None, max_length=20)):
    return await catalog.search(ctx_of(request), q, platform)


@router.get("/games/{game_id}")
async def game(request: Request, game_id: int):
    return await catalog.get_game(ctx_of(request), game_id)


@router.get("/games/{game_id}/torrents")
async def game_torrents(request: Request, game_id: int, platform: str = Query(..., max_length=20),
                        q: str | None = Query(None, max_length=200), packs: bool = False):
    return await torrents.search(ctx_of(request), game_id, platform, q, packs_only=packs)


@router.get("/torrents/{token}/files")
async def torrent_files(request: Request, token: str = Path(min_length=1, max_length=64)):
    return await torrents.pack_listing(ctx_of(request), token)


# ---- demandes --------------------------------------------------------------------

class SendBody(BaseModel):
    token: str = Field(min_length=1, max_length=64)
    root_folder_id: int | None = None
    mode: Literal["manual", "best"] = "manual"
    replace: bool = False
    files: list[int] | None = Field(None, max_length=200)


@router.post("/requests", status_code=201)
async def create_request(request: Request, body: SendBody):
    row = await requests.send_from_token(ctx_of(request), body.token, body.root_folder_id, body.mode, body.replace,
                                       files=body.files)
    return {"id": row["id"], "status": row["status"], "destination": row["destination"]}


@router.get("/requests")
async def list_requests(request: Request):
    return await requests.list_requests(ctx_of(request))


@router.post("/requests/clear-completed")
async def clear_completed(request: Request):
    return {"removed": await requests.clear_completed(ctx_of(request))}


@router.get("/requests/{request_id}")
async def get_request(request: Request, request_id: int):
    return await requests.get_one(ctx_of(request), request_id)


@router.delete("/requests/{request_id}", status_code=204)
async def delete_request(request: Request, request_id: int, files: bool = False):
    await requests.remove(ctx_of(request), request_id, delete_files=files)
    return Response(status_code=204)


# ---- réglages --------------------------------------------------------------------

class RootBody(BaseModel):
    path: str = Field(min_length=1, max_length=500)


@router.get("/roots")
async def get_roots(request: Request):
    return await roots.list_roots(ctx_of(request))


@router.post("/roots", status_code=201)
async def post_root(request: Request, body: RootBody):
    return await roots.add_root(ctx_of(request), body.path)


@router.post("/roots/{root_id}/default")
async def default_root(request: Request, root_id: int):
    return await roots.set_default(ctx_of(request), root_id)


@router.delete("/roots/{root_id}", status_code=204)
async def del_root(request: Request, root_id: int):
    await roots.delete_root(ctx_of(request), root_id)
    return Response(status_code=204)


@router.get("/jackett/indexers")
async def jackett_indexers(request: Request):
    ctx = ctx_of(request)
    french = ctx.settings.jackett_french_indexers
    return [{**i, "french": i["id"].lower() in french} for i in await ctx.jackett.indexers()]


@router.get("/config")
async def config(request: Request):
    ctx = ctx_of(request)
    return {"settings": ctx.settings.public_view(), "platforms": catalog.meta(ctx)["platforms"]}


@router.get("/status")
async def get_status(request: Request):
    return await status.check_all(ctx_of(request))


# ---- images (proxy + cache disque) ----------------------------------------------

@router.get("/img/{size}/{image_id}")
async def image(request: Request, size: str, image_id: str):
    # Validation stricte : ni traversée de chemin, ni requête arbitraire vers IGDB.
    if size not in IMAGE_SIZES or not IMAGE_ID_RE.match(image_id):
        return Response(status_code=404)
    ctx = ctx_of(request)
    folder = os.path.join(ctx.settings.data_dir, "images", size)
    path = os.path.join(folder, f"{image_id}.jpg")
    if not os.path.exists(path):
        try:
            data = await ctx.igdb.image(size, image_id)
        except AppError as exc:
            log.info("Image indisponible %s/%s : %s", size, image_id, exc.code)
            return Response(status_code=404)
        os.makedirs(folder, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=folder, suffix=".part")
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        os.replace(tmp, path)
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "public, max-age=604800, immutable"})
