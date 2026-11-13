"""État des services externes (GET /api/status)."""
from __future__ import annotations

import asyncio
import logging

import httpx

from ..context import Context
from ..errors import AppError

log = logging.getLogger(__name__)
CHECK_TIMEOUT = 6.0
SHORT = httpx.Timeout(5.0, connect=3.0)


async def _run(name: str, coro) -> dict:
    try:
        detail = await asyncio.wait_for(coro, CHECK_TIMEOUT)
        return {"ok": True, "detail": detail}
    except AppError as exc:
        return {"ok": False, "code": exc.code, "message": exc.message}
    except asyncio.TimeoutError:
        return {"ok": False, "code": "TIMEOUT", "message": f"{name} ne répond pas (délai dépassé)."}
    except Exception as exc:  # noqa: BLE001 — le statut ne doit jamais planter
        log.exception("Vérification %s", name)
        return {"ok": False, "code": "INTERNAL", "message": f"Erreur inattendue en vérifiant {name} : {type(exc).__name__}"}


async def _jackett(ctx: Context) -> str:
    indexers = await ctx.jackett.check(timeout=SHORT)
    return f"{len(indexers)} indexeur(s) configuré(s)"


async def _deluge(ctx: Context) -> str:
    await ctx.deluge.check()
    return "Connecté au démon"


async def _mangadex(ctx: Context) -> str:
    await ctx.mangadex.ping()
    return "Joignable"


async def _anilist(ctx: Context) -> str:
    await ctx.anilist.ping()
    return "Joignable"


async def _komga(ctx: Context) -> str:
    libs = await ctx.komga.libraries(timeout=SHORT)
    if not libs:
        raise AppError("KOMGA_ERROR", "Komga ne contient aucune bibliothèque. Créez-en une pointant sur votre dossier racine.")
    return f"{len(libs)} bibliothèque(s)"


async def check_all(ctx: Context) -> dict:
    names = ["jackett", "deluge", "mangadex", "anilist"]
    coros = [_run("Jackett", _jackett(ctx)), _run("Deluge", _deluge(ctx)), _run("MangaDex", _mangadex(ctx)),
             _run("AniList", _anilist(ctx))]
    if ctx.komga_enabled:
        names.append("komga")
        coros.append(_run("Komga", _komga(ctx)))
    results = dict(zip(names, await asyncio.gather(*coros)))
    if not ctx.komga_enabled:
        results["komga"] = {"ok": True, "disabled": True, "detail": "Non configuré"}
    return {"ok": all(r["ok"] for r in results.values()), "services": results}
