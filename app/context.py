"""Conteneur des dépendances partagées (créé dans le lifespan)."""
from __future__ import annotations

import asyncio
from collections import defaultdict
from dataclasses import dataclass, field

import httpx

from .clients.anilist import AniListClient
from .clients.deluge import DelugeClient
from .clients.jackett import JackettClient
from .clients.komga import KomgaClient
from .clients.mangadex import MangaDexClient
from .config import Settings
from .core.ttl_cache import TTLCache
from .db import Database


@dataclass
class Context:
    settings: Settings
    db: Database
    http: httpx.AsyncClient
    mangadex: MangaDexClient
    jackett: JackettClient
    deluge: DelugeClient
    komga: KomgaClient | None
    anilist: AniListClient
    # caches
    anilist_cache: TTLCache = field(default_factory=lambda: TTLCache(3600))
    series_cache: TTLCache = field(default_factory=lambda: TTLCache(3600))
    search_cache: TTLCache = field(default_factory=lambda: TTLCache(600))
    results: TTLCache = field(default_factory=lambda: TTLCache(1800, maxsize=10_000))
    komga_index: TTLCache = field(default_factory=lambda: TTLCache(600))
    adult_cache: TTLCache = field(default_factory=lambda: TTLCache(86400, maxsize=20_000))  # anilist_id -> non adulte ?
    live_cache: TTLCache = field(default_factory=lambda: TTLCache(20))
    login_failures: TTLCache = field(default_factory=lambda: TTLCache(900))  # par IP, 15 min
    # un verrou par série : envoi manuel, relance et mise en attente ne se croisent pas
    series_locks: defaultdict = field(default_factory=lambda: defaultdict(asyncio.Lock))

    @property
    def komga_enabled(self) -> bool:
        return self.komga is not None

    def komga_link(self, series_id: str | None) -> str | None:
        if not series_id or not self.komga_enabled:
            return None
        return f"{self.settings.komga_link_base}/series/{series_id}"
