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
        return {"ok": True, "detail": await asyncio.wait_for(coro, CHECK_TIMEOUT)}
    except AppError as exc:
        return {"ok": False, "code": exc.code, "message": exc.message}
    except asyncio.TimeoutError:
        return {"ok": False, "code": "TIMEOUT", "message": f"{name} ne répond pas (délai dépassé)."}
    except Exception as exc:  # noqa: BLE001 — le statut ne doit jamais planter
        log.exception("Vérification %s", name)
        return {"ok": False, "code": "INTERNAL", "message": f"Erreur inattendue en vérifiant {name} : {type(exc).__name__}"}


async def _jackett(ctx: Context) -> str:
    return f"{len(await ctx.jackett.check(timeout=SHORT))} indexeur(s) configuré(s)"


async def _deluge(ctx: Context) -> str:
    await ctx.deluge.check()
    return "Connecté au démon"


async def _igdb(ctx: Context) -> str:
    await ctx.igdb.ping()
    return "Joignable"


async def check_all(ctx: Context) -> dict:
    names = ["igdb", "jackett", "deluge"]
    results = dict(zip(names, await asyncio.gather(
        _run("IGDB", _igdb(ctx)), _run("Jackett", _jackett(ctx)), _run("Deluge", _deluge(ctx)))))
    return {"ok": all(r["ok"] for r in results.values()), "services": results}
