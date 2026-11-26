"""Tâche de fond : suivi des téléchargements (pas de cron externe)."""
from __future__ import annotations

import asyncio
import logging

from .context import Context
from .services import requests

log = logging.getLogger(__name__)


async def completion_watcher(ctx: Context) -> None:
    while True:
        try:
            await requests.tick(ctx)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 — la boucle ne doit jamais mourir
            log.exception("Erreur dans la surveillance des téléchargements")
        await asyncio.sleep(ctx.settings.watch_interval)
