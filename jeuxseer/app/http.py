"""Client httpx partagé et limiteur de débit."""
from __future__ import annotations

import asyncio
import time
from http.cookiejar import CookieJar, DefaultCookiePolicy

import httpx

from . import USER_AGENT

DEFAULT_TIMEOUT = httpx.Timeout(15.0, connect=5.0)


def create_http_client(**kwargs) -> httpx.AsyncClient:
    """Client unique pour toute l'app.

    Le cookie jar refuse tous les cookies : chaque client (Deluge notamment) gère
    explicitement sa session, ce qui évite qu'un cookie d'un service fuite vers un autre.
    """
    jar = CookieJar(policy=DefaultCookiePolicy(allowed_domains=[]))
    return httpx.AsyncClient(
        timeout=DEFAULT_TIMEOUT,
        headers={"User-Agent": USER_AGENT},
        follow_redirects=False,
        cookies=jar,
        limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
        **kwargs,
    )


class RateLimiter:
    """Espace les requêtes d'au moins 1/rate seconde (file FIFO via un verrou)."""

    def __init__(self, rate_per_second: float):
        self.interval = 1.0 / rate_per_second
        self._lock = asyncio.Lock()
        self._next = 0.0

    async def wait(self) -> None:
        async with self._lock:
            now = time.monotonic()
            if self._next > now:
                await asyncio.sleep(self._next - now)
                now = self._next
            self._next = now + self.interval
