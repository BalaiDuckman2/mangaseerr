"""Lecture et validation de la configuration (variables d'environnement)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


class ConfigError(Exception):
    """Configuration invalide : le message liste toutes les erreurs trouvées."""


@dataclass(frozen=True)
class Settings:
    jackett_url: str
    jackett_api_key: str
    deluge_url: str
    deluge_password: str
    deluge_download_dir: str
    jackett_categories: tuple[str, ...] = ()
    jackett_french_indexers: frozenset[str] = frozenset()
    deluge_label: str = "mangaseerr"
    komga_url: str = ""
    komga_public_url: str = ""
    komga_api_key: str = ""
    komga_user: str = ""
    komga_password: str = ""
    auto_min_seeders: int = 2
    auto_search_hour: int = 3
    # Heures sans aucun octet reçu avant de déclarer un téléchargement bloqué (0 = jamais)
    stall_hours: float = 6.0
    port: int = 8080
    # Derrière un reverse proxy : lire l'IP réelle et le HTTPS dans X-Forwarded-For / -Proto
    trust_proxy: bool = False
    log_level: str = "INFO"
    tz: str = "Europe/Paris"
    data_dir: str = "/data"
    # Réglages internes (surchargés dans les tests)
    watch_interval: float = 60.0
    nightly_delay: float = 15.0
    komga_max_checks: int = 30  # ~30 min : un gros scan Komga peut être long
    mangadex_url: str = "https://api.mangadex.org"
    mangadex_uploads_url: str = "https://uploads.mangadex.org"
    anilist_url: str = "https://graphql.anilist.co"
    extra: dict = field(default_factory=dict, compare=False)

    @property
    def komga_enabled(self) -> bool:
        return bool(self.komga_url)

    @property
    def komga_link_base(self) -> str:
        return (self.komga_public_url or self.komga_url).rstrip("/")

    def public_view(self) -> dict:
        """Configuration affichable dans l'interface (sans aucun secret)."""
        return {
            "JACKETT_URL": self.jackett_url,
            "JACKETT_API_KEY": "définie" if self.jackett_api_key else "absente",
            "JACKETT_CATEGORIES": ",".join(self.jackett_categories) or "(toutes)",
            "JACKETT_FRENCH_INDEXERS": ",".join(sorted(self.jackett_french_indexers)) or "(aucun)",
            "DELUGE_URL": self.deluge_url,
            "DELUGE_PASSWORD": "défini" if self.deluge_password else "absent",
            "DELUGE_DOWNLOAD_DIR": self.deluge_download_dir,
            "DELUGE_LABEL": self.deluge_label or "(aucun)",
            "KOMGA_URL": self.komga_url or "(désactivé)",
            "KOMGA_PUBLIC_URL": self.komga_link_base or "(désactivé)",
            "KOMGA_AUTH": (
                "clé API" if self.komga_api_key
                else ("identifiants" if self.komga_user else "(aucune)")
            ),
            "AUTO_MIN_SEEDERS": str(self.auto_min_seeders),
            "AUTO_SEARCH_HOUR": f"{self.auto_search_hour} h",
            "STALL_TIMEOUT_HOURS": f"{self.stall_hours:g} h" if self.stall_hours else "(désactivé)",
            "TRUST_PROXY": "oui" if self.trust_proxy else "non",
            "TZ": self.tz,
            "LOG_LEVEL": self.log_level,
        }


def _split(value: str) -> list[str]:
    return [p.strip() for p in value.split(",") if p.strip()]


def _int(env, name: str, default: int, lo: int, hi: int, errors: list[str]) -> int:
    raw = env.get(name, "").strip()
    if not raw:
        return default
    try:
        val = int(raw)
    except ValueError:
        errors.append(f"{name} doit être un nombre entier (reçu « {raw} »).")
        return default
    if not lo <= val <= hi:
        errors.append(f"{name} doit être compris entre {lo} et {hi} (reçu {val}).")
        return default
    return val


def _url(env, name: str, errors: list[str], required: bool) -> str:
    raw = env.get(name, "").strip().rstrip("/")
    if not raw:
        if required:
            errors.append(f"{name} est obligatoire.")
        return ""
    if not raw.startswith(("http://", "https://")):
        errors.append(f"{name} doit commencer par http:// ou https:// (reçu « {raw} »).")
    return raw


def load_settings(env=None) -> Settings:
    env = os.environ if env is None else env
    errors: list[str] = []

    jackett_url = _url(env, "JACKETT_URL", errors, True)
    deluge_url = _url(env, "DELUGE_URL", errors, True)
    komga_url = _url(env, "KOMGA_URL", errors, False)
    komga_public = _url(env, "KOMGA_PUBLIC_URL", errors, False)

    def req(name: str) -> str:
        val = env.get(name, "").strip()
        if not val:
            errors.append(f"{name} est obligatoire.")
        return val

    jackett_key = req("JACKETT_API_KEY")
    deluge_password = req("DELUGE_PASSWORD")
    download_dir = req("DELUGE_DOWNLOAD_DIR").rstrip("/") or ("/" if env.get("DELUGE_DOWNLOAD_DIR") else "")
    if download_dir and not download_dir.startswith("/"):
        errors.append("DELUGE_DOWNLOAD_DIR doit être un chemin absolu (vu par le conteneur Deluge).")

    komga_key = env.get("KOMGA_API_KEY", "").strip()
    komga_user = env.get("KOMGA_USER", "").strip()
    komga_password = env.get("KOMGA_PASSWORD", "")
    if komga_url and not komga_key and not (komga_user and komga_password):
        errors.append("KOMGA_URL est défini : renseignez KOMGA_API_KEY (recommandé) ou KOMGA_USER + KOMGA_PASSWORD.")

    tz = env.get("TZ", "").strip() or "Europe/Paris"
    try:
        ZoneInfo(tz)
    except (ZoneInfoNotFoundError, ValueError):
        errors.append(f"TZ « {tz} » n'est pas un fuseau horaire valide (ex. Europe/Paris).")
        tz = "UTC"

    log_level = (env.get("LOG_LEVEL", "").strip() or "INFO").upper()
    if log_level not in {"DEBUG", "INFO", "WARNING", "ERROR"}:
        errors.append("LOG_LEVEL doit valoir DEBUG, INFO, WARNING ou ERROR.")
        log_level = "INFO"

    raw_proxy = env.get("TRUST_PROXY", "").strip().lower()
    if raw_proxy not in ("", "true", "false", "1", "0", "yes", "no", "oui", "non"):
        errors.append(f"TRUST_PROXY doit valoir true ou false (reçu « {raw_proxy} »).")
    trust_proxy = raw_proxy in ("true", "1", "yes", "oui")

    settings = Settings(
        jackett_url=jackett_url,
        jackett_api_key=jackett_key,
        jackett_categories=tuple(_split(env.get("JACKETT_CATEGORIES", ""))),
        jackett_french_indexers=frozenset(i.lower() for i in _split(env.get("JACKETT_FRENCH_INDEXERS", ""))),
        deluge_url=deluge_url,
        deluge_password=deluge_password,
        deluge_download_dir=download_dir,
        deluge_label=env.get("DELUGE_LABEL", "mangaseerr").strip().lower(),
        komga_url=komga_url,
        komga_public_url=komga_public,
        komga_api_key=komga_key,
        komga_user=komga_user,
        komga_password=komga_password,
        auto_min_seeders=_int(env, "AUTO_MIN_SEEDERS", 2, 0, 10_000, errors),
        auto_search_hour=_int(env, "AUTO_SEARCH_HOUR", 3, 0, 23, errors),
        stall_hours=float(_int(env, "STALL_TIMEOUT_HOURS", 6, 0, 720, errors)),
        port=_int(env, "PORT", 8080, 1, 65535, errors),
        trust_proxy=trust_proxy,
        log_level=log_level,
        tz=tz,
        data_dir=env.get("DATA_DIR", "").strip() or "/data",
    )
    if errors:
        raise ConfigError(
            "Configuration invalide :\n  - " + "\n  - ".join(errors)
            + "\nVoir .env.example pour la liste des variables."
        )
    return settings
