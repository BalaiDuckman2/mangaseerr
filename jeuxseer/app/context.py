"""Conteneur des dépendances partagées (créé dans le lifespan)."""
from __future__ import annotations

import asyncio
from collections import defaultdict
from dataclasses import dataclass, field

import httpx

from .clients.deluge import DelugeClient
from .clients.igdb import IGDBClient
from .clients.jackett import JackettClient
from .config import Settings
from .core.ttl_cache import TTLCache
from .db import Database


@dataclass
class Context:
    settings: Settings
    db: Database
    http: httpx.AsyncClient
    igdb: IGDBClient
    jackett: JackettClient
    deluge: DelugeClient
    # caches
    discover_cache: TTLCache = field(default_factory=lambda: TTLCache(3600))
    game_cache: TTLCache = field(default_factory=lambda: TTLCache(3600))
    search_cache: TTLCache = field(default_factory=lambda: TTLCache(600))
    results: TTLCache = field(default_factory=lambda: TTLCache(1800, maxsize=10_000))
    live_cache: TTLCache = field(default_factory=lambda: TTLCache(20))
    login_failures: TTLCache = field(default_factory=lambda: TTLCache(900))
    # un verrou par (jeu, console) : deux envois simultanés ne se croisent pas
    locks: defaultdict = field(default_factory=lambda: defaultdict(asyncio.Lock))
