"""Consoles prises en charge (pensées pour une console Android type AYN Thor) (pur).

Chaque console a :
- `key` : identifiant stable (API, base de données) ;
- `folder` : nom du dossier des ROMs sous la racine, repris de la carte SD de la Thor
  (/Roms/Ps1, /Roms/ps2, /Roms/Wii…, casse comprise). Surchargeable avec PLATFORM_FOLDERS ;
- `igdb_ids` : identifiants de plateforme IGDB ;
- `aliases` : motif reconnaissant la console dans un nom de release ;
- `formats` : extensions de ROM typiques (signal positif « c'est bien un jeu pour elle »).
"""
from __future__ import annotations

import re
from dataclasses import dataclass

_L = r"(?<![A-Za-z0-9])"
_R = r"(?![A-Za-z0-9])"


def _rx(body: str) -> re.Pattern[str]:
    return re.compile(_L + "(?:" + body + ")" + _R, re.IGNORECASE)


@dataclass(frozen=True)
class Platform:
    key: str
    name: str
    short: str  # ajouté à la requête Jackett : « Zelda Ocarina of Time N64 »
    folder: str
    igdb_ids: tuple[int, ...]
    aliases: re.Pattern[str]
    formats: tuple[str, ...]
    family: str  # regroupement dans l'interface

    def public(self, folder: str | None = None) -> dict:
        return {"key": self.key, "name": self.name, "short": self.short, "folder": folder or self.folder,
                "family": self.family, "formats": list(self.formats)}


PLATFORMS: tuple[Platform, ...] = (
    # Nintendo
    Platform("nes", "NES", "NES", "nes", (18, 99, 51), _rx(r"NES|Famicom|Nintendo Entertainment System|FDS"), ("nes", "fds"), "Nintendo"),
    Platform("snes", "Super Nintendo", "SNES", "snes", (19, 58), _rx(r"SNES|Super Nintendo|Super Famicom|SFC"), ("sfc", "smc"), "Nintendo"),
    Platform("n64", "Nintendo 64", "N64", "n64", (4,), _rx(r"N64|Nintendo 64"), ("z64", "n64", "v64"), "Nintendo"),
    Platform("gb", "Game Boy", "Game Boy", "gb", (33,), _rx(r"Game ?Boy(?! ?(?:Color|Colour|Advance))|GB"), ("gb",), "Nintendo"),
    Platform("gbc", "Game Boy Color", "GBC", "gbc", (22,), _rx(r"Game ?Boy ?Colou?r|GBC"), ("gbc",), "Nintendo"),
    Platform("gba", "Game Boy Advance", "GBA", "gba", (24,), _rx(r"Game ?Boy ?Advance|GBA"), ("gba",), "Nintendo"),
    Platform("nds", "Nintendo DS", "NDS", "nds", (20, 159), _rx(r"NDS|Nintendo DS|DSi"), ("nds",), "Nintendo"),
    Platform("n3ds", "Nintendo 3DS", "3DS", "n3ds", (37, 137), _rx(r"3DS|N3DS|Nintendo 3DS"), ("3ds", "cia", "cci", "cxi"), "Nintendo"),
    Platform("gc", "GameCube", "GameCube", "gc", (21,), _rx(r"Game ?Cube|NGC|GCN"), ("rvz", "gcm", "gcz"), "Nintendo"),
    Platform("wii", "Wii", "Wii", "Wii", (5,), _rx(r"Wii(?! ?U)"), ("wbfs", "rvz"), "Nintendo"),
    Platform("wiiu", "Wii U", "Wii U", "wiiu", (41,), _rx(r"Wii ?U"), ("wua", "wux", "rpx"), "Nintendo"),
    Platform("switch", "Nintendo Switch", "Switch", "switch", (130,), _rx(r"Switch|NSW"), ("nsp", "xci", "nsz", "xcz"), "Nintendo"),
    # Sony
    Platform("psx", "PlayStation", "PS1", "Ps1", (7,), _rx(r"PS1|PSX|PS ?One|PlayStation(?! ?(?:[2-5]|Portable|Vita))"), ("pbp",), "Sony"),
    Platform("ps2", "PlayStation 2", "PS2", "ps2", (8,), _rx(r"PS2|PlayStation ?2"), (), "Sony"),
    Platform("psp", "PSP", "PSP", "psp", (38,), _rx(r"PSP|PlayStation Portable"), ("cso",), "Sony"),
    Platform("psvita", "PS Vita", "PS Vita", "psvita", (46,), _rx(r"PS ?Vita|PSV"), ("vpk",), "Sony"),
    # Sega
    Platform("mastersystem", "Master System", "Master System", "mastersystem", (64,), _rx(r"Master ?System|SMS"), ("sms",), "Sega"),
    Platform("megadrive", "Mega Drive", "Mega Drive", "megadrive", (29,), _rx(r"Mega ?Drive|Genesis|SMD"), ("md", "gen"), "Sega"),
    Platform("gamegear", "Game Gear", "Game Gear", "gamegear", (35,), _rx(r"Game ?Gear"), ("gg",), "Sega"),
    Platform("segacd", "Mega-CD", "Mega CD", "segacd", (78,), _rx(r"Mega[ -]?CD|Sega[ -]?CD"), (), "Sega"),
    Platform("saturn", "Saturn", "Saturn", "saturn", (32,), _rx(r"Saturn"), (), "Sega"),
    Platform("dreamcast", "Dreamcast", "Dreamcast", "dreamcast", (23,), _rx(r"Dreamcast|DC"), ("gdi", "cdi"), "Sega"),
    # Autres
    Platform("pcengine", "PC Engine", "PC Engine", "pcengine", (86, 150), _rx(r"PC ?Engine|TurboGrafx(?:[ -]?16)?|TG16|PCE"), ("pce",), "Autres"),
    Platform("neogeo", "Neo Geo", "Neo Geo", "neogeo", (80, 79), _rx(r"Neo ?Geo(?! ?Pocket)"), (), "Autres"),
    Platform("arcade", "Arcade", "MAME", "arcade", (52,), _rx(r"Arcade|MAME|FBNeo|FBA"), (), "Autres"),
    Platform("android", "Android", "Android", "android", (34,), _rx(r"Android|APK"), ("apk", "xapk", "apks"), "Autres"),
)

BY_KEY: dict[str, Platform] = {p.key: p for p in PLATFORMS}

# Formats de disque communs à plusieurs consoles : signal « ROM », mais pas d'une console précise.
DISC_FORMATS = ("iso", "chd", "cue", "bin", "cso", "zip", "7z", "rvz")


def by_igdb(platform_ids: list[int] | None, enabled: tuple[Platform, ...] = PLATFORMS) -> list[Platform]:
    """Consoles (activées) sur lesquelles un jeu IGDB est sorti, dans l'ordre de PLATFORMS."""
    ids = set(platform_ids or [])
    return [p for p in enabled if ids.intersection(p.igdb_ids)]


def igdb_ids(enabled: tuple[Platform, ...] = PLATFORMS) -> list[int]:
    return sorted({i for p in enabled for i in p.igdb_ids})


def detect(release: str) -> set[str]:
    """Consoles nommées dans un nom de release (par alias ou extension propre)."""
    found = {p.key for p in PLATFORMS if p.aliases.search(release)}
    for p in PLATFORMS:
        if p.formats and re.search(_L + r"\.?(?:" + "|".join(p.formats) + r")" + _R, release, re.IGNORECASE):
            found.add(p.key)
    # « Game Boy Color » nomme la GBC, pas la Game Boy ; « 3DS » contient « DS ».
    return found
