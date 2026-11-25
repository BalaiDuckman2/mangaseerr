"""Point d'entrée FastAPI."""
from __future__ import annotations

import asyncio
import logging
import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import __version__, auth
from .api import router
from .api_auth import router as auth_router
from .clients.anilist import AniListClient
from .clients.deluge import DelugeClient
from .clients.jackett import JackettClient
from .clients.komga import KomgaClient
from .clients.mangadex import MangaDexClient
from .config import ConfigError, Settings, load_settings
from .context import Context
from .db import Database
from .errors import AppError
from .http import create_http_client
from .tasks import completion_watcher, nightly_search

log = logging.getLogger("mangaseerr")
STATIC_DIR = Path(__file__).resolve().parent.parent / "static"


def setup_logging(level: str) -> None:
    logging.basicConfig(
        level=level, stream=sys.stdout,
        format="%(asctime)s %(levelname)-7s %(name)s : %(message)s",
    )
    # httpx journalise les URL complètes en INFO, or celles de Jackett contiennent la clé API.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)


async def build_context(settings: Settings, http=None) -> Context:
    os.makedirs(os.path.join(settings.data_dir, "covers"), exist_ok=True)
    db = Database(os.path.join(settings.data_dir, "mangaseerr.db"))
    await db.connect()
    await db.seed_root(settings.deluge_download_dir)
    http = http or create_http_client()
    komga = (
        KomgaClient(http, settings.komga_url, settings.komga_api_key, settings.komga_user, settings.komga_password)
        if settings.komga_enabled else None
    )
    return Context(
        settings=settings,
        db=db,
        http=http,
        mangadex=MangaDexClient(http, settings.mangadex_url, settings.mangadex_uploads_url),
        jackett=JackettClient(http, settings.jackett_url, settings.jackett_api_key, settings.jackett_categories),
        deluge=DelugeClient(http, settings.deluge_url, settings.deluge_password),
        komga=komga,
        anilist=AniListClient(http, settings.anilist_url),
    )


def create_app(settings: Settings | None = None, *, start_tasks: bool = True) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        s = settings or load_settings()
        setup_logging(s.log_level)
        ctx = await build_context(s)
        app.state.ctx = ctx
        log.info("Mangaseerr %s démarré (Komga %s)", __version__, "activé" if ctx.komga_enabled else "désactivé")
        tasks = []
        if start_tasks:
            tasks = [
                asyncio.create_task(completion_watcher(ctx), name="completion_watcher"),
                asyncio.create_task(nightly_search(ctx), name="nightly_search"),
            ]
        try:
            yield
        finally:
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            await ctx.http.aclose()
            await ctx.db.close()

    app = FastAPI(title="Mangaseerr", version=__version__, lifespan=lifespan, docs_url="/api/docs",
                  redoc_url=None, openapi_url="/api/openapi.json")

    @app.middleware("http")
    async def require_session(request: Request, call_next):
        """Toute route /api exige une session, sauf /api/auth/*. Le HTML et les
        fichiers statiques restent publics : ils n'exposent aucune donnée."""
        path = request.url.path
        if path.startswith("/api/") and not path.startswith("/api/auth/"):
            user = await auth.session_user(request.app.state.ctx.db, request.cookies.get(auth.COOKIE_NAME))
            if user is None:
                return JSONResponse(AppError("AUTH_REQUIRED").to_dict(), status_code=401)
        return await call_next(request)

    @app.exception_handler(AppError)
    async def app_error_handler(_: Request, exc: AppError):
        if exc.detail:
            log.debug("%s : %s", exc.code, exc.detail)
        return JSONResponse(exc.to_dict(), status_code=exc.status)

    @app.exception_handler(RequestValidationError)
    async def validation_handler(_: Request, exc: RequestValidationError):
        log.debug("Validation : %s", exc.errors())
        return JSONResponse(AppError("VALIDATION").to_dict(), status_code=400)

    @app.exception_handler(Exception)
    async def unhandled(_: Request, exc: Exception):
        log.exception("Erreur non gérée")
        return JSONResponse(AppError("INTERNAL").to_dict(), status_code=500)

    app.include_router(auth_router)
    app.include_router(router)

    @app.get("/healthz", include_in_schema=False)
    async def healthz(request: Request):
        await request.app.state.ctx.db.fetchone("SELECT 1")
        return {"ok": True}

    @app.get("/", include_in_schema=False)
    async def index():
        return FileResponse(STATIC_DIR / "index.html", headers={"Cache-Control": "no-cache"})

    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    return app


def run() -> None:
    try:
        settings = load_settings()
    except ConfigError as exc:
        print(f"\n[Mangaseerr] {exc}\n", file=sys.stderr)
        sys.exit(2)
    import uvicorn

    setup_logging(settings.log_level)
    # Sans TRUST_PROXY, les en-têtes X-Forwarded-* sont ignorés : n'importe quel client
    # pourrait sinon s'inventer une IP (et contourner le blocage après 10 échecs). Avec,
    # derrière un reverse proxy, chaque client garde sa propre IP (sinon 10 échecs d'un
    # seul bloquent tout le monde) et le cookie passe en Secure quand le proxy est en HTTPS.
    uvicorn.run(create_app(settings), host="0.0.0.0", port=settings.port, log_level=settings.log_level.lower(),
                proxy_headers=settings.trust_proxy, forwarded_allow_ips="*" if settings.trust_proxy else None)


if __name__ == "__main__":
    run()
