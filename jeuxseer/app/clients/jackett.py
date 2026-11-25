"""Client Jackett (Torznab, endpoint « all »)."""
from __future__ import annotations

import logging
from urllib.parse import urljoin

import httpx

from ..core.bencode import is_torrent
from ..core.torznab import TorrentResult, TorznabError, parse_indexers, parse_results
from ..errors import AppError

log = logging.getLogger(__name__)

SEARCH_TIMEOUT = httpx.Timeout(60.0, connect=5.0)  # « all » interroge tous les indexeurs
MAX_REDIRECTS = 5
MAX_TORRENT_SIZE = 10 * 1024 * 1024


class JackettClient:
    def __init__(self, http: httpx.AsyncClient, url: str, api_key: str, categories: tuple[str, ...] = ()):
        self.http = http
        self.endpoint = f"{url.rstrip('/')}/api/v2.0/indexers/all/results/torznab/api"
        self.api_key = api_key
        self.categories = categories

    def _map_error(self, err: TorznabError) -> AppError:
        desc = err.description.lower()
        if err.code == "100" or "api key" in desc:
            return AppError("JACKETT_BAD_KEY", detail=err.description)
        if "not configured" in desc or "no indexer" in desc:
            return AppError("JACKETT_NO_INDEXER", detail=err.description)
        log.warning("Erreur Torznab %s : %s", err.code, err.description)
        return AppError("JACKETT_ERROR", detail=err.description)

    async def _get(self, params: dict, timeout=SEARCH_TIMEOUT) -> bytes:
        params = {"apikey": self.api_key, **params}
        try:
            resp = await self.http.get(self.endpoint, params=params, timeout=timeout)
        except httpx.HTTPError as exc:
            # Pas de repr(exc) : l'URL contient la clé API.
            log.warning("Jackett injoignable : %s", type(exc).__name__)
            raise AppError("JACKETT_UNREACHABLE", detail=type(exc).__name__) from exc
        body = resp.content
        if body.lstrip().startswith(b"<"):
            try:
                if params.get("t") == "indexers":
                    parse_indexers(body)
                else:
                    parse_results(body)
            except TorznabError as err:
                if err.code != "parse":
                    raise self._map_error(err) from err
        if resp.status_code in (401, 403):
            raise AppError("JACKETT_BAD_KEY", detail=f"HTTP {resp.status_code}")
        if resp.status_code >= 400:
            log.warning("Jackett HTTP %s : %s", resp.status_code, resp.text[:300])
            raise AppError("JACKETT_ERROR", detail=f"HTTP {resp.status_code}")
        return body

    async def search(self, query: str) -> list[TorrentResult]:
        params = {"t": "search", "q": query}
        if self.categories:
            params["cat"] = ",".join(self.categories)
        body = await self._get(params)
        try:
            return parse_results(body)
        except TorznabError as err:
            raise self._map_error(err) from err

    async def indexers(self, timeout=None) -> list[dict]:
        body = await self._get({"t": "indexers", "configured": "true"}, timeout=timeout or httpx.Timeout(10.0, connect=5.0))
        try:
            return [i for i in parse_indexers(body) if i["configured"]]
        except TorznabError as err:
            raise self._map_error(err) from err

    async def check(self, timeout=None) -> list[dict]:
        indexers = await self.indexers(timeout=timeout)
        if not indexers:
            raise AppError("JACKETT_NO_INDEXER")
        return indexers

    async def fetch_torrent(self, link: str) -> tuple[str, bytes | str]:
        """Télécharge le lien Jackett ; renvoie ("file", octets) ou ("magnet", uri).

        Les redirections sont suivies à la main : certains indexeurs redirigent
        vers un lien magnet:, que httpx ne sait pas suivre.
        """
        url = link
        for _ in range(MAX_REDIRECTS + 1):
            try:
                resp = await self.http.get(url, timeout=httpx.Timeout(30.0, connect=5.0))
            except httpx.HTTPError as exc:
                log.warning("Téléchargement du .torrent impossible : %s", type(exc).__name__)
                raise AppError("TORRENT_DOWNLOAD_FAILED", detail=type(exc).__name__) from exc
            if resp.is_redirect:
                location = resp.headers.get("location", "")
                if location.startswith("magnet:"):
                    return "magnet", location
                url = urljoin(str(resp.url), location)
                continue
            if resp.status_code >= 400:
                log.warning("Téléchargement du .torrent : HTTP %s", resp.status_code)
                raise AppError("TORRENT_DOWNLOAD_FAILED", detail=f"HTTP {resp.status_code}")
            content = resp.content
            if len(content) > MAX_TORRENT_SIZE:
                raise AppError("TORRENT_DOWNLOAD_FAILED", detail="fichier trop volumineux")
            if content.lstrip().startswith(b"magnet:"):
                return "magnet", content.strip().decode("utf-8", "replace")
            if is_torrent(content):
                return "file", content
            log.warning("Contenu reçu qui n'est pas un .torrent (%d octets)", len(content))
            raise AppError("TORRENT_DOWNLOAD_FAILED", detail="contenu non bencodé")
        raise AppError("TORRENT_DOWNLOAD_FAILED", detail="trop de redirections")
