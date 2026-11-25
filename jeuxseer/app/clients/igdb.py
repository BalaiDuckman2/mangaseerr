"""Client IGDB (API v4, authentification Twitch « client credentials »).

Création des identifiants : https://dev.twitch.tv/console/apps → « Register your
application » (catégorie au choix, URL de redirection http://localhost), puis
« New secret ». L'identifiant et le secret vont dans IGDB_CLIENT_ID / IGDB_CLIENT_SECRET.
"""
from __future__ import annotations

import asyncio
import logging
import re
import time

import httpx

from ..errors import AppError
from ..http import RateLimiter

log = logging.getLogger(__name__)

IMAGE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
IMAGE_SIZES = {"t_cover_big", "t_cover_small", "t_screenshot_big", "t_screenshot_med", "t_1080p", "t_720p"}


class IGDBClient:
    def __init__(self, http: httpx.AsyncClient, url: str, images_url: str, token_url: str,
                 client_id: str, client_secret: str):
        self.http = http
        self.url = url.rstrip("/")
        self.images_url = images_url.rstrip("/")
        self.token_url = token_url
        self.client_id = client_id
        self.client_secret = client_secret
        self._token: str | None = None
        self._expires = 0.0
        self._token_lock = asyncio.Lock()
        self.limiter = RateLimiter(4)  # limite IGDB : 4 requêtes/s

    async def _get_token(self, force: bool = False) -> str:
        async with self._token_lock:
            if self._token and not force and time.monotonic() < self._expires:
                return self._token
            try:
                resp = await self.http.post(self.token_url, params={
                    "client_id": self.client_id, "client_secret": self.client_secret,
                    "grant_type": "client_credentials"})
            except httpx.HTTPError as exc:
                raise AppError("IGDB_UNAVAILABLE", detail=type(exc).__name__) from exc
            if resp.status_code in (400, 401, 403):
                raise AppError("IGDB_AUTH_FAILED", detail=resp.text[:200])
            if resp.status_code >= 400:
                raise AppError("IGDB_UNAVAILABLE", detail=f"token HTTP {resp.status_code}")
            data = resp.json()
            self._token = data["access_token"]
            # marge d'une heure : le jeton dure ~60 jours
            self._expires = time.monotonic() + max(int(data.get("expires_in", 3600)) - 3600, 60)
            return self._token

    async def query(self, endpoint: str, body: str) -> list[dict]:
        """Requête Apicalypse (ex. « fields name; where id = 1; »)."""
        for attempt in range(2):
            token = await self._get_token(force=attempt > 0)
            await self.limiter.wait()
            try:
                resp = await self.http.post(f"{self.url}/{endpoint}", content=body.encode(), headers={
                    "Client-ID": self.client_id, "Authorization": f"Bearer {token}", "Accept": "application/json"})
            except httpx.HTTPError as exc:
                raise AppError("IGDB_UNAVAILABLE", detail=type(exc).__name__) from exc
            if resp.status_code == 401 and attempt == 0:
                continue  # jeton révoqué ou expiré : on en redemande un
            if resp.status_code in (401, 403):
                raise AppError("IGDB_AUTH_FAILED", detail=f"HTTP {resp.status_code}")
            if resp.status_code == 429:
                if attempt == 0:
                    await asyncio.sleep(1)
                    continue
                raise AppError("IGDB_RATE_LIMITED")
            if resp.status_code >= 400:
                log.warning("IGDB HTTP %s : %s", resp.status_code, resp.text[:300])
                raise AppError("IGDB_UNAVAILABLE", detail=f"HTTP {resp.status_code}")
            return resp.json()
        raise AppError("IGDB_UNAVAILABLE")

    async def image(self, size: str, image_id: str) -> bytes:
        if size not in IMAGE_SIZES or not IMAGE_ID_RE.match(image_id):
            raise AppError("GAME_NOT_FOUND")
        try:
            resp = await self.http.get(f"{self.images_url}/{size}/{image_id}.jpg")
        except httpx.HTTPError as exc:
            raise AppError("IGDB_UNAVAILABLE", detail=type(exc).__name__) from exc
        if resp.status_code != 200:
            raise AppError("GAME_NOT_FOUND", detail=f"image HTTP {resp.status_code}")
        return resp.content

    async def ping(self) -> None:
        await self.query("platforms", "fields id; limit 1;")
