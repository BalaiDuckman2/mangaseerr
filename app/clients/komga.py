"""Client Komga (clé API X-API-Key, ou basic auth en secours)."""
from __future__ import annotations

import logging

import httpx

from ..errors import AppError

log = logging.getLogger(__name__)


class KomgaClient:
    def __init__(self, http: httpx.AsyncClient, url: str, api_key: str = "", user: str = "", password: str = ""):
        self.http = http
        self.url = url.rstrip("/")
        self.headers = {"X-API-Key": api_key} if api_key else {}
        self.auth = None if api_key else httpx.BasicAuth(user, password)

    async def _req(self, method: str, path: str, *, timeout=None, ok_statuses=(), **kwargs) -> httpx.Response:
        try:
            resp = await self.http.request(
                method, f"{self.url}{path}", headers=self.headers, auth=self.auth,
                timeout=timeout or httpx.Timeout(15.0, connect=5.0), **kwargs,
            )
        except httpx.HTTPError as exc:
            log.warning("Komga injoignable : %r", exc)
            raise AppError("KOMGA_UNREACHABLE", detail=repr(exc)) from exc
        if resp.status_code in (401, 403):
            raise AppError("KOMGA_BAD_KEY", detail=f"HTTP {resp.status_code}")
        if resp.status_code >= 400 and resp.status_code not in ok_statuses:
            log.warning("Komga HTTP %s sur %s %s : %s", resp.status_code, method, path, resp.text[:300])
            raise AppError("KOMGA_ERROR", detail=f"HTTP {resp.status_code}")
        return resp

    async def libraries(self, timeout=None) -> list[dict]:
        resp = await self._req("GET", "/api/v1/libraries", timeout=timeout)
        return [
            {"id": lib["id"], "name": lib.get("name", lib["id"]), "root": lib.get("root", "")}
            for lib in resp.json()
        ]

    async def scan(self, library_id: str) -> None:
        await self._req("POST", f"/api/v1/libraries/{library_id}/scan")

    async def list_series(self, library_id: str | None = None) -> list[dict]:
        """Toutes les séries (d'une bibliothèque ou de toutes).

        POST /api/v1/series/list (Komga ≥ 1.19) ; repli sur GET /api/v1/series,
        déprécié mais présent sur les versions plus anciennes.
        """
        body: dict = {}
        if library_id:
            body["condition"] = {"libraryId": {"operator": "is", "value": library_id}}
        resp = await self._req(
            "POST", "/api/v1/series/list", params={"unpaged": "true"}, json=body, ok_statuses=(404, 405)
        )
        if resp.status_code in (404, 405):
            params = {"unpaged": "true"}
            if library_id:
                params["library_id"] = library_id
            resp = await self._req("GET", "/api/v1/series", params=params)
        out = []
        for s in resp.json().get("content", []):
            meta = s.get("metadata") or {}
            out.append(
                {
                    "id": s["id"],
                    "name": s.get("name", ""),
                    "title": meta.get("title") or s.get("name", ""),
                    "library_id": s.get("libraryId"),
                    "url": s.get("url") or "",
                    "deleted": bool(s.get("deleted")),
                    "alt_titles": [a.get("title", "") for a in meta.get("alternateTitles") or []],
                }
            )
        return out
