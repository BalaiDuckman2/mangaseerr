"""Tâches de fond asyncio lancées dans le lifespan (pas de cron externe)."""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from .context import Context
from .services import komga_sync, watchlist

log = logging.getLogger(__name__)


def seconds_until(hour: int, tz: str, now: datetime | None = None) -> float:
    """Secondes jusqu'à la prochaine occurrence de `hour`:00 dans le fuseau `tz` (pur)."""
    zone = ZoneInfo(tz)
    now = (now or datetime.now(zone)).astimezone(zone)
    target = now.replace(hour=hour, minute=0, second=0, microsecond=0)
    if target <= now:
        target = (target + timedelta(days=1)).replace(hour=hour)
    return max((target - now).total_seconds(), 1.0)


async def completion_watcher(ctx: Context) -> None:
    while True:
        try:
            await komga_sync.tick(ctx)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 — la boucle ne doit jamais mourir
            log.exception("Erreur dans la surveillance des téléchargements")
        await asyncio.sleep(ctx.settings.watch_interval)


async def nightly_search(ctx: Context) -> None:
    while True:
        delay = seconds_until(ctx.settings.auto_search_hour, ctx.settings.tz)
        log.info("Prochaine relance nocturne dans %.0f min", delay / 60)
        await asyncio.sleep(delay)
        try:
            sent = await watchlist.run_all(ctx)
            log.info("Relance nocturne terminée : %d envoi(s)", sent)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001
            log.exception("Erreur pendant la relance nocturne")
