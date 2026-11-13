"""Client AniList (GraphQL) : base de référence pour la découverte.

AniList reflète la popularité réelle des manga (One Piece, Berserk, Vagabond…),
contrairement aux compteurs de MangaDex, dominés par le public du site.
Seuls les manga japonais non adultes sont demandés (isAdult: false).
"""
from __future__ import annotations

import asyncio
import html
import logging
import re

import httpx

from ..errors import AppError
from ..http import RateLimiter

log = logging.getLogger(__name__)

URL = "https://graphql.anilist.co"
STATUS_FR = {
    "FINISHED": "Terminée", "RELEASING": "En cours", "HIATUS": "En pause",
    "CANCELLED": "Annulée", "NOT_YET_RELEASED": "À paraître",
}
# Genres AniList (valeurs de l'API) -> libellés français
GENRES = {
    "Action": "Action", "Adventure": "Aventure", "Comedy": "Comédie", "Drama": "Drame",
    "Fantasy": "Fantasy", "Horror": "Horreur", "Mystery": "Mystère", "Psychological": "Psychologique",
    "Romance": "Romance", "Sci-Fi": "Science-fiction", "Slice of Life": "Tranche de vie",
    "Sports": "Sport", "Supernatural": "Surnaturel", "Thriller": "Thriller", "Mecha": "Mecha",
}
COVER_PREFIX = "https://s4.anilist.co/file/anilistcdn/media/manga/cover/"
_COVER_RE = re.compile(r"^https://s4\.anilist\.co/file/anilistcdn/media/manga/cover/(large|medium|extraLarge)/([A-Za-z0-9-]{1,80}\.(?:jpg|jpeg|png|webp))$")

_FIELDS = """
  id
  title { romaji english native }
  synonyms
  status
  startDate { year }
  volumes
  chapters
  genres
  averageScore
  popularity
  coverImage { large }
"""

PAGE_QUERY = """
query ($page: Int, $perPage: Int, $sort: [MediaSort], $status: MediaStatus, $genre: String, $minPop: Int) {
  Page(page: $page, perPage: $perPage) {
    pageInfo { total hasNextPage }
    media(type: MANGA, format: MANGA, countryOfOrigin: "JP", isAdult: false,
          sort: $sort, status: $status, genre: $genre, popularity_greater: $minPop) {""" + _FIELDS + """}
  }
}
"""

MEDIA_QUERY = "query ($id: Int) { Media(id: $id, type: MANGA, isAdult: false) {" + _FIELDS + "} }"


def cover_file(url: str | None) -> str | None:
    """Nom de fichier de la couverture AniList (validé), servi par notre proxy."""
    m = _COVER_RE.match(url or "")
    return m.group(2) if m else None


def to_item(m: dict) -> dict:
    """Convertit un Media AniList en dict de découverte (pur)."""
    t = m.get("title") or {}
    display = t.get("english") or t.get("romaji") or t.get("native") or "Sans titre"
    return {
        "anilist_id": m["id"],
        "display_title": html.unescape(display),
        "title_romaji": t.get("romaji"),
        "title_english": t.get("english"),
        "title_native": t.get("native"),
        "synonyms": m.get("synonyms") or [],
        "year": (m.get("startDate") or {}).get("year"),
        "status_label": STATUS_FR.get(m.get("status") or "", "—"),
        "volumes": m.get("volumes"),
        "chapters": m.get("chapters"),
        "genres": [GENRES.get(g, g) for g in m.get("genres") or []],
        "score": m.get("averageScore"),
        "popularity": m.get("popularity"),
        "cover_file": cover_file((m.get("coverImage") or {}).get("large")),
    }


class AniListClient:
    def __init__(self, http: httpx.AsyncClient, url: str = URL, limiter: RateLimiter | None = None):
        self.http = http
        self.url = url
        # AniList tolère ~30 requêtes/min en mode dégradé : on reste très en dessous.
        self.limiter = limiter or RateLimiter(1)

    async def _query(self, query: str, variables: dict) -> dict:
        for attempt in range(2):
            await self.limiter.wait()
            try:
                resp = await self.http.post(self.url, json={"query": query, "variables": variables},
                                            headers={"Accept": "application/json"})
            except httpx.HTTPError as exc:
                log.warning("AniList injoignable : %r", exc)
                raise AppError("ANILIST_UNAVAILABLE", detail=repr(exc)) from exc
            if resp.status_code == 429 and attempt == 0:
                wait = min(float(resp.headers.get("Retry-After", "2") or 2), 5.0)
                log.warning("AniList 429 : nouvelle tentative dans %.0f s", wait)
                await asyncio.sleep(wait)
                continue
            if resp.status_code == 404:
                raise AppError("SERIES_NOT_FOUND")
            if resp.status_code >= 400:
                log.warning("AniList HTTP %s : %s", resp.status_code, resp.text[:300])
                raise AppError("ANILIST_UNAVAILABLE", detail=f"HTTP {resp.status_code}")
            return resp.json().get("data") or {}
        raise AppError("ANILIST_UNAVAILABLE", detail="429")

    async def page(self, *, sort: str, page: int = 1, per_page: int = 18, status: str | None = None,
                   genre: str | None = None, min_popularity: int | None = None) -> dict:
        sorts = [sort] if sort == "POPULARITY_DESC" else [sort, "POPULARITY_DESC"]
        variables = {"page": page, "perPage": per_page, "sort": sorts}
        if status:
            variables["status"] = status
        if genre:
            variables["genre"] = genre
        if min_popularity:
            variables["minPop"] = min_popularity
        data = (await self._query(PAGE_QUERY, variables)).get("Page") or {}
        info = data.get("pageInfo") or {}
        return {
            "items": [to_item(m) for m in data.get("media") or []],
            "total": info.get("total") or 0,
            "has_next": bool(info.get("hasNextPage")),
            "page": page,
        }

    async def media(self, anilist_id: int) -> dict:
        data = await self._query(MEDIA_QUERY, {"id": anilist_id})
        if not data.get("Media"):
            raise AppError("SERIES_NOT_FOUND")
        return to_item(data["Media"])

    async def non_adult_ids(self, ids: list[int]) -> set[int]:
        """Parmi ces identifiants AniList, ceux qui ne sont PAS du contenu adulte."""
        if not ids:
            return set()
        query = ("query ($ids: [Int]) { Page(perPage: 50) { media(id_in: $ids, type: MANGA, isAdult: false) { id } } }")
        data = await self._query(query, {"ids": ids[:50]})
        return {m["id"] for m in (data.get("Page") or {}).get("media") or []}

    async def cover(self, file_name: str) -> bytes:
        try:
            resp = await self.http.get(f"{COVER_PREFIX}large/{file_name}")
        except httpx.HTTPError as exc:
            raise AppError("ANILIST_UNAVAILABLE", detail=repr(exc)) from exc
        if resp.status_code != 200:
            raise AppError("SERIES_NOT_FOUND")
        return resp.content

    async def ping(self) -> None:
        await self._query("query { Media(id: 30013, type: MANGA) { id } }", {})
