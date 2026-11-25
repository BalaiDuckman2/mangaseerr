"""Lecture et validation de la configuration (variables d'environnement)."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .core import platforms as plat


class ConfigError(Exception):
    """Configuration invalide : le message liste toutes les erreurs trouvées."""


@dataclass(frozen=True)
class Settings:
    igdb_client_id: str
    igdb_client_secret: str
    jackett_url: str
    jackett_api_key: str
    deluge_url: str
    deluge_password: str
    roms_dir: str
    jackett_categories: tuple[str, ...] = ()
    jackett_french_indexers: frozenset[str] = frozenset()
    deluge_label: str = "jeuxseer"
    # Consoles proposées (vide = toutes) et dossiers renommés {clé: dossier}
    platforms: tuple[str, ...] = ()
    platform_folders: dict = field(default_factory=dict, compare=False)
    auto_min_seeders: int = 2
    port: int = 8080
    trust_proxy: bool = False
    log_level: str = "INFO"
    tz: str = "Europe/Paris"
    data_dir: str = "/data"
    # Réglages internes (surchargés dans les tests)
    watch_interval: float = 60.0
    igdb_url: str = "https://api.igdb.com/v4"
    igdb_images_url: str = "https://images.igdb.com/igdb/image/upload"
    twitch_token_url: str = "https://id.twitch.tv/oauth2/token"

    @property
    def enabled_platforms(self) -> tuple[plat.Platform, ...]:
        if not self.platforms:
            return plat.PLATFORMS
        return tuple(p for p in plat.PLATFORMS if p.key in self.platforms)

    def platform(self, key: str) -> plat.Platform | None:
        return next((p for p in self.enabled_platforms if p.key == key), None)

    def folder_for(self, p: plat.Platform) -> str:
        return self.platform_folders.get(p.key) or p.folder

    def public_view(self) -> dict:
        """Configuration affichable dans l'interface (sans aucun secret)."""
        return {
            "IGDB_CLIENT_ID": "défini" if self.igdb_client_id else "absent",
            "IGDB_CLIENT_SECRET": "défini" if self.igdb_client_secret else "absent",
            "JACKETT_URL": self.jackett_url,
            "JACKETT_API_KEY": "définie" if self.jackett_api_key else "absente",
            "JACKETT_CATEGORIES": ",".join(self.jackett_categories) or "(toutes)",
            "JACKETT_FRENCH_INDEXERS": ",".join(sorted(self.jackett_french_indexers)) or "(aucun)",
            "DELUGE_URL": self.deluge_url,
            "DELUGE_PASSWORD": "défini" if self.deluge_password else "absent",
            "ROMS_DIR": self.roms_dir,
            "DELUGE_LABEL": self.deluge_label or "(aucun)",
            "PLATFORMS": ",".join(self.platforms) or "(toutes)",
            "AUTO_MIN_SEEDERS": str(self.auto_min_seeders),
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


_FOLDER_RE = re.compile(r"^[^/\\<>:\"|?*\x00-\x1f]{1,100}$")


def load_settings(env=None) -> Settings:
    env = os.environ if env is None else env
    errors: list[str] = []

    jackett_url = _url(env, "JACKETT_URL", errors, True)
    deluge_url = _url(env, "DELUGE_URL", errors, True)

    def req(name: str) -> str:
        val = env.get(name, "").strip()
        if not val:
            errors.append(f"{name} est obligatoire.")
        return val

    igdb_id = req("IGDB_CLIENT_ID")
    igdb_secret = req("IGDB_CLIENT_SECRET")
    jackett_key = req("JACKETT_API_KEY")
    deluge_password = req("DELUGE_PASSWORD")
    roms_dir = req("ROMS_DIR").rstrip("/") or ("/" if env.get("ROMS_DIR") else "")
    if roms_dir and not roms_dir.startswith("/"):
        errors.append("ROMS_DIR doit être un chemin absolu (vu par le conteneur Deluge).")

    keys = [k.lower() for k in _split(env.get("PLATFORMS", ""))]
    unknown = [k for k in keys if k not in plat.BY_KEY]
    if unknown:
        errors.append(f"PLATFORMS : console(s) inconnue(s) {', '.join(unknown)}. "
                      f"Valeurs possibles : {', '.join(plat.BY_KEY)}.")

    folders: dict[str, str] = {}
    for pair in _split(env.get("PLATFORM_FOLDERS", "")):
        key, _, folder = pair.partition(":")
        key, folder = key.strip().lower(), folder.strip()
        if key not in plat.BY_KEY or not _FOLDER_RE.match(folder) or folder in (".", ".."):
            errors.append(f"PLATFORM_FOLDERS : « {pair} » invalide (format console:dossier, ex. psx:Ps1).")
            continue
        folders[key] = folder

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

    settings = Settings(
        igdb_client_id=igdb_id,
        igdb_client_secret=igdb_secret,
        jackett_url=jackett_url,
        jackett_api_key=jackett_key,
        jackett_categories=tuple(_split(env.get("JACKETT_CATEGORIES", ""))),
        jackett_french_indexers=frozenset(i.lower() for i in _split(env.get("JACKETT_FRENCH_INDEXERS", ""))),
        deluge_url=deluge_url,
        deluge_password=deluge_password,
        roms_dir=roms_dir,
        deluge_label=env.get("DELUGE_LABEL", "jeuxseer").strip().lower(),
        platforms=tuple(k for k in keys if k in plat.BY_KEY),
        platform_folders=folders,
        auto_min_seeders=_int(env, "AUTO_MIN_SEEDERS", 2, 0, 10_000, errors),
        port=_int(env, "PORT", 8080, 1, 65535, errors),
        trust_proxy=raw_proxy in ("true", "1", "yes", "oui"),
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
