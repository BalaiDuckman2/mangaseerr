"""Client MangaDex : découverte, recherche, fiche série, couvertures."""
from __future__ import annotations

import asyncio
import logging
import time

import httpx

from ..core.titles import pick_description, pick_french_title, pick_main_title
from ..errors import AppError
from ..http import RateLimiter

log = logging.getLogger(__name__)

# Pas de contenu adulte : « erotica » et « pornographic » sont exclus partout.
CONTENT_RATINGS = ("safe", "suggestive")
ADULT_RATINGS = ("erotica", "pornographic")
STATUS_FR = {"ongoing": "En cours", "completed": "Terminée", "hiatus": "En pause", "cancelled": "Annulée"}
MAX_RETRY_WAIT = 5.0


def to_series(data: dict) -> dict:
    """Convertit un objet manga MangaDex en dict utilisé par l'app (pur)."""
    attrs = data.get("attributes") or {}
    main = pick_main_title(attrs.get("title"))
    fr = pick_french_title(attrs.get("altTitles"), attrs.get("title"))
    if fr and fr.strip().lower() == main.strip().lower():
        fr = None
    description, desc_lang = pick_description(attrs.get("description"))
    cover = None
    authors: list[str] = []
    for rel in data.get("relationships") or []:
        rattrs = rel.get("attributes") or {}
        if rel.get("type") == "cover_art" and cover is None:
            cover = rattrs.get("fileName")
        elif rel.get("type") in ("author", "artist") and rattrs.get("name") and rattrs["name"] not in authors:
            authors.append(rattrs["name"])
    # Titres utiles pour reconnaître les noms de release (FR, EN, romaji)
    alt_titles = [v for entry in attrs.get("altTitles") or [] for lang, v in entry.items()
                  if lang in ("fr", "en", "ja-ro") and v]
    status = attrs.get("status")
    return {
        "id": data.get("id"),
        "title": main,
        "title_fr": fr,
        "display_title": fr or main,
        "cover_file": cover,
        "description": description,
        "description_lang": desc_lang,
        "status": status,
        "status_label": STATUS_FR.get(status or "", status or "—"),
        "year": attrs.get("year"),
        "last_volume": attrs.get("lastVolume") or None,
        "content_rating": attrs.get("contentRating"),
        "anilist_id": _int_or_none((attrs.get("links") or {}).get("al")),
        "alt_titles": alt_titles[:30],
        "authors": authors,
    }


def _int_or_none(value) -> int | None:
    try:
        return int(value) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None


class MangaDexClient:
    def __init__(self, http: httpx.AsyncClient, base_url: str, uploads_url: str, limiter: RateLimiter | None = None):
        self.http = http
        self.base_url = base_url.rstrip("/")
        self.uploads_url = uploads_url.rstrip("/")
        self.limiter = limiter or RateLimiter(5)

    async def _send(self, url: str, params=None) -> httpx.Response:
        for attempt in range(2):
            await self.limiter.wait()
            try:
                resp = await self.http.get(url, params=params)
            except httpx.HTTPError as exc:
                log.warning("MangaDex injoignable (%s) : %r", url, exc)
                raise AppError("MANGADEX_UNAVAILABLE", detail=repr(exc)) from exc
            if resp.status_code == 429:
                wait = 1.0
                retry_after = resp.headers.get("X-RateLimit-Retry-After")  # timestamp UNIX
                if retry_after:
                    try:
                        wait = float(retry_after) - time.time()
                    except ValueError:
                        pass
                wait = min(max(wait, 0.5), MAX_RETRY_WAIT)
                log.warning("MangaDex 429 : nouvelle tentative dans %.1f s", wait)
                if attempt == 0:
                    await asyncio.sleep(wait)
                    continue
                raise AppError("MANGADEX_RATE_LIMITED")
            if resp.status_code == 404:
                raise AppError("SERIES_NOT_FOUND")
            if resp.status_code >= 400:
                log.warning("MangaDex HTTP %s sur %s : %s", resp.status_code, url, resp.text[:300])
                raise AppError("MANGADEX_UNAVAILABLE", detail=f"HTTP {resp.status_code}")
            return resp
        raise AppError("MANGADEX_RATE_LIMITED")  # pragma: no cover

    def _base_params(self, limit: int, offset: int) -> list[tuple[str, str]]:
        params = [("limit", str(limit)), ("offset", str(offset)), ("includes[]", "cover_art"),
                  ("includes[]", "author"), ("includes[]", "artist")]
        params += [("contentRating[]", r) for r in CONTENT_RATINGS]
        return params

    async def _list(self, params: list[tuple[str, str]]) -> dict:
        resp = await self._send(f"{self.base_url}/manga", params)
        payload = resp.json()
        return {
            "items": [to_series(m) for m in payload.get("data", [])],
            "total": payload.get("total", 0),
            "offset": payload.get("offset", 0),
            "limit": payload.get("limit", 0),
        }

    async def popular(self, limit: int = 24, offset: int = 0) -> dict:
        params = self._base_params(limit, offset) + [("order[followedCount]", "desc")]
        return await self._list(params)

    async def recent(self, limit: int = 24, offset: int = 0) -> dict:
        # hasAvailableChapters écarte les fiches vides créées en masse.
        params = self._base_params(limit, offset) + [
            ("order[createdAt]", "desc"),
            ("hasAvailableChapters", "true"),
        ]
        return await self._list(params)

    async def search(self, query: str, limit: int = 30, offset: int = 0) -> dict:
        params = self._base_params(limit, offset) + [("title", query), ("order[relevance]", "desc")]
        return await self._list(params)

    async def find_by_anilist(self, anilist_id: int, titles: list[str]) -> dict | None:
        """Retrouve la fiche MangaDex d'une série AniList.

        MangaDex stocke l'identifiant AniList dans `links.al` : on cherche par titre
        (romaji, puis anglais, puis natif) et on ne retient que la fiche dont le
        lien AniList correspond exactement — pas de devinette sur un titre proche.
        """
        seen: set[str] = set()
        for title in titles:
            if not title or title.lower() in seen:
                continue
            seen.add(title.lower())
            page = await self.search(title, limit=10)
            for s in page["items"]:
                if s.get("anilist_id") == anilist_id:
                    return s
        return None

    async def get_manga(self, manga_id: str) -> dict:
        params = [("includes[]", "cover_art"), ("includes[]", "author"), ("includes[]", "artist")]
        resp = await self._send(f"{self.base_url}/manga/{manga_id}", params)
        data = resp.json().get("data") or {}
        series = to_series(data)
        if series.get("content_rating") in ADULT_RATINGS:
            raise AppError("SERIES_NOT_FOUND")
        return series

    async def cover(self, manga_id: str, file_name: str) -> bytes:
        resp = await self._send(f"{self.uploads_url}/covers/{manga_id}/{file_name}.512.jpg")
        return resp.content

    async def ping(self) -> None:
        resp = await self._send(f"{self.base_url}/ping")
        if "pong" not in resp.text:
            raise AppError("MANGADEX_UNAVAILABLE", detail="réponse /ping inattendue")
