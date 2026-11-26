"""Client Deluge 2.x (JSON-RPC de la Web UI, endpoint /json)."""
from __future__ import annotations

import asyncio
import base64
import logging
from typing import Any

import httpx

from ..errors import AppError

log = logging.getLogger(__name__)

STATUS_KEYS = [
    "name", "state", "progress", "download_payload_rate", "eta",
    "is_finished", "total_size", "total_done", "save_path",
    "num_seeds", "num_peers", "total_seeds", "total_peers",
]
NOT_AUTHENTICATED = 1  # code d'erreur JSON-RPC Deluge


class DelugeRPCError(Exception):
    def __init__(self, message: str, code: int | None):
        self.message = message
        self.code = code
        super().__init__(f"{code}: {message}")


class DelugeClient:
    def __init__(self, http: httpx.AsyncClient, url: str, password: str):
        self.http = http
        self.endpoint = f"{url.rstrip('/')}/json"
        self.password = password
        self._session: str | None = None
        self._id = 0
        self._login_lock = asyncio.Lock()

    async def _raw(self, method: str, params: list) -> dict:
        self._id += 1
        headers = {"Content-Type": "application/json"}
        if self._session:
            headers["Cookie"] = f"_session_id={self._session}"
        try:
            resp = await self.http.post(
                self.endpoint, json={"method": method, "params": params, "id": self._id}, headers=headers
            )
        except httpx.HTTPError as exc:
            log.warning("Deluge injoignable : %r", exc)
            raise AppError("DELUGE_UNREACHABLE", detail=repr(exc)) from exc
        if resp.status_code >= 400:
            log.warning("Deluge HTTP %s sur %s", resp.status_code, method)
            raise AppError("DELUGE_UNREACHABLE", detail=f"HTTP {resp.status_code}")
        sid = resp.cookies.get("_session_id")
        if sid:
            self._session = sid
        try:
            return resp.json()
        except ValueError as exc:
            raise AppError("DELUGE_ERROR", detail="réponse non JSON") from exc

    async def login(self) -> None:
        async with self._login_lock:
            self._session = None
            data = await self._raw("auth.login", [self.password])
            if data.get("error") or data.get("result") is not True:
                log.warning("Deluge : mot de passe refusé")
                raise AppError("DELUGE_AUTH_FAILED")

    async def call(self, method: str, *params: Any) -> Any:
        if not self._session:
            await self.login()
        for attempt in range(2):
            data = await self._raw(method, list(params))
            err = data.get("error")
            if not err:
                return data.get("result")
            if err.get("code") == NOT_AUTHENTICATED and attempt == 0:
                log.info("Session Deluge expirée, ré-authentification")
                await self.login()
                continue
            raise DelugeRPCError(err.get("message", "?"), err.get("code"))
        raise AppError("DELUGE_AUTH_FAILED")  # pragma: no cover

    async def _call_app(self, method: str, *params: Any) -> Any:
        try:
            return await self.call(method, *params)
        except DelugeRPCError as exc:
            log.warning("Deluge %s : %s", method, exc)
            raise AppError("DELUGE_ERROR", detail=str(exc)) from exc

    async def ensure_connected(self) -> None:
        """La Web UI doit être reliée à un démon deluged pour les appels core.*."""
        if await self._call_app("web.connected"):
            return
        hosts = await self._call_app("web.get_hosts") or []
        if not hosts:
            raise AppError("DELUGE_NO_DAEMON", detail="aucun hôte")
        for host in hosts:
            try:
                await self.call("web.connect", host[0])
            except DelugeRPCError as exc:
                log.warning("Connexion à l'hôte Deluge %s impossible : %s", host[1:3], exc)
                continue
            if await self._call_app("web.connected"):
                log.info("Web UI Deluge connectée au démon %s:%s", host[1], host[2])
                return
        raise AppError("DELUGE_NO_DAEMON", detail="web.connect sans effet")

    async def add_torrent(self, kind: str, payload: bytes | str, filename: str, options: dict) -> str | None:
        await self.ensure_connected()
        try:
            if kind == "magnet":
                result = await self.call("core.add_torrent_magnet", payload, options)
            else:
                b64 = base64.b64encode(payload).decode("ascii")
                result = await self.call("core.add_torrent_file", filename, b64, options)
        except DelugeRPCError as exc:
            if "already" in exc.message.lower():
                raise AppError("DELUGE_DUPLICATE", detail=exc.message) from exc
            log.warning("Ajout du torrent refusé par Deluge : %s", exc)
            raise AppError("DELUGE_ERROR", detail=exc.message) from exc
        return result.lower() if isinstance(result, str) else None

    async def apply_label(self, torrent_id: str, label: str) -> bool:
        """Applique le label via le plugin Label ; ignoré (avec log) s'il est désactivé."""
        if not label:
            return False
        try:
            plugins = await self.call("core.get_enabled_plugins") or []
            if "Label" not in plugins:
                log.warning("Plugin Label désactivé dans Deluge : label « %s » ignoré", label)
                return False
            labels = await self.call("label.get_labels") or []
            if label not in labels:
                await self.call("label.add", label)
            await self.call("label.set_torrent", torrent_id, label)
            return True
        except (DelugeRPCError, AppError) as exc:
            log.warning("Impossible d'appliquer le label « %s » : %s", label, exc)
            return False

    async def torrents_status(self, hashes: list[str]) -> dict[str, dict]:
        """Un seul appel core.get_torrents_status filtré par infohash."""
        if not hashes:
            return {}
        await self.ensure_connected()
        result = await self._call_app("core.get_torrents_status", {"id": hashes}, STATUS_KEYS)
        return {k.lower(): v for k, v in (result or {}).items()}

    async def files_progress(self, hashes: list[str]) -> dict[str, list[float]]:
        """Avancement par fichier (0..1) : un pack partagé n'est fini pour une demande
        que quand SES fichiers le sont."""
        if not hashes:
            return {}
        await self.ensure_connected()
        result = await self._call_app("core.get_torrents_status", {"id": hashes}, ["file_progress"])
        return {k.lower(): (v or {}).get("file_progress") or [] for k, v in (result or {}).items()}

    async def file_priorities(self, torrent_id: str) -> list[int]:
        await self.ensure_connected()
        result = await self._call_app("core.get_torrent_status", torrent_id, ["file_priorities"])
        return list((result or {}).get("file_priorities") or [])

    async def set_file_priorities(self, torrent_id: str, prios: list[int]) -> None:
        await self.ensure_connected()
        await self._call_app("core.set_torrent_options", [torrent_id], {"file_priorities": prios})

    async def rename_files(self, torrent_id: str, renames: list[tuple[int, str]]) -> bool:
        """Sort le jeu du dossier du pack (best effort : sinon il reste dans le sous-dossier)."""
        if not renames:
            return True
        try:
            await self.ensure_connected()
            await self.call("core.rename_files", torrent_id, [[i, path] for i, path in renames])
            return True
        except (DelugeRPCError, AppError) as exc:
            log.warning("Renommage des fichiers du torrent %s impossible : %s", torrent_id, exc)
            return False

    async def pause(self, torrent_id: str) -> bool:
        """Met un torrent en pause (best effort : un échec est seulement journalisé)."""
        try:
            await self.ensure_connected()
            await self.call("core.pause_torrent", torrent_id)
            return True
        except (DelugeRPCError, AppError) as exc:
            log.warning("Impossible de mettre en pause le torrent %s : %s", torrent_id, exc)
            return False

    async def resume(self, torrent_id: str) -> bool:
        """Relance un torrent en pause (best effort)."""
        try:
            await self.ensure_connected()
            await self.call("core.resume_torrent", torrent_id)
            return True
        except (DelugeRPCError, AppError) as exc:
            log.warning("Impossible de relancer le torrent %s : %s", torrent_id, exc)
            return False

    async def remove(self, torrent_id: str, remove_data: bool) -> bool:
        """Retire un torrent de Deluge, avec ou sans ses fichiers (best effort)."""
        try:
            await self.ensure_connected()
            await self.call("core.remove_torrent", torrent_id, remove_data)
            return True
        except (DelugeRPCError, AppError) as exc:
            log.warning("Impossible de retirer le torrent %s de Deluge : %s", torrent_id, exc)
            return False

    async def check(self) -> None:
        await self.login()
        await self.ensure_connected()
