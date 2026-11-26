"""Console, format, langue, score et seuil de confiance d'un résultat (pur, sans I/O)."""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

from . import matching, platforms as plat

_L = r"(?<![A-Za-z0-9])"
_R = r"(?![A-Za-z0-9])"


def _rx(body: str) -> re.Pattern[str]:
    return re.compile(_L + "(?:" + body + ")" + _R, re.IGNORECASE)


FRENCH_RE = _rx(r"FR|FRE|FRA|FRENCH|fran[cç]ais|VF|VFF")
MULTI_RE = _rx(r"MULTi\d{0,2}|M\d{1,2}")
# Version PC : inutile sur la Thor (sauf Winlator, hors périmètre)
PC_RE = _rx(r"PC|Windows|Win(?:32|64)|GOG|Steam(?:Rip)?|FitGirl|DODI|ElAmigos|CODEX|SKIDROW|EMPRESS|TENOKE|"
            r"RUNE|PLAZA|RAZOR1911|Razor|TiNYiSO|DARKSiDERS|KaOs|Portable|MacOS|Linux")
# Autre chose qu'un jeu : musique, film, guide…
JUNK_RE = _rx(r"OST|Soundtrack|Original Sound ?Track|FLAC|MP3|Artbook|Art ?Book|Guide|Strategy|Walkthrough|"
              r"Manual|Trainer|Cheats?|Mods?|Wallpapers?|1080p|720p|2160p|x26[45]|HEVC|BluRay|WEB[\s.-]?DL|"
              r"Movie|Film|Anime|S\d{1,2}E\d{1,3}|Comics?|CBZ|CBR|EPUB|PDF")
# Pack de centaines de jeux : on demande UN jeu
COLLECTION_RE = _rx(r"Rom ?Set|Full ?Set|No-?Intro|Redump|Complete ?Collection|\d{2,5} ?(?:Games|Jeux|ROMs)|"
                    r"Ultimate ?Collection|Mega ?Pack")
FORMAT_RE = _rx(r"\.?(?:" + "|".join(sorted({f for p in plat.PLATFORMS for f in p.formats} | set(plat.DISC_FORMATS))) + r")")

PLATFORM_BONUS = 15.0
FORMAT_BONUS = 8.0
FRENCH_BONUS = 5.0
OTHER_PLATFORM_PENALTY = 80.0
PC_PENALTY = 80.0
JUNK_PENALTY = 100.0
COLLECTION_PENALTY = 40.0
MATCH_PENALTY = {matching.START: 0.0, matching.PARTIAL: 60.0, matching.NONE: 90.0}
OTHER_GAME = "Titre d'un autre jeu (ne commence pas par le titre recherché)"


@dataclass(frozen=True)
class Analysis:
    platforms: tuple[str, ...]  # consoles reconnues dans le titre
    platform_ok: bool  # la console demandée est nommée (alias ou format propre)
    formats: tuple[str, ...]
    french: bool
    multi: bool
    pc: bool
    junk: bool
    collection: bool
    seeders: int
    score: float
    trusted: bool
    reason: str | None
    badges: tuple[str, ...] = field(default=())
    match: str = matching.START


def detect_formats(title: str) -> tuple[str, ...]:
    seen: list[str] = []
    for m in FORMAT_RE.finditer(title):
        fmt = m.group(0).lstrip(".").upper()
        if fmt not in seen:
            seen.append(fmt)
    return tuple(seen)


def trust_reason(a: dict, min_seeders: int, platform_name: str) -> str | None:
    """Seuil de confiance pour « Meilleur résultat » (envoi sans relecture). Toutes
    les conditions sont nécessaires :

    0. pas une bande-son, un guide ou une vidéo, ni une version PC ;
    1. bon jeu : le nom de release commence par le titre (pas la suite, pas un autre jeu) ;
    2. bonne console : nommée dans le titre ou trahie par une extension propre (NSP, RVZ…) ;
       un jeu multi-plateformes sort souvent sous le même nom sur PC ou sur une autre console ;
    3. pas un romset de centaines de jeux ;
    4. seeders ≥ AUTO_MIN_SEEDERS : sinon le torrent risque de ne jamais se terminer.
    """
    if a["junk"]:
        return "Pas un jeu (musique, guide, vidéo…)"
    if a["pc"]:
        return "Version PC"
    if a["match"] != matching.START:
        return OTHER_GAME
    if not a["platform_ok"]:
        if a["platforms"]:
            return "Autre console"
        return f"Console non précisée (pas de « {platform_name} » dans le titre)"
    if a["collection"]:
        return "Collection de nombreux jeux"
    if a["seeders"] < min_seeders:
        n = a["seeders"]
        return f"Seulement {n} seeder{'s' if n > 1 else ''} (minimum {min_seeders})"
    return None


def analyze(title: str, indexer_id: str | None, seeders: int, *, platform: plat.Platform, titles: list[str],
            french_indexers=frozenset(), min_seeders: int = 2) -> Analysis:
    found = plat.detect(title)
    # « Game Boy Color » contient « Game Boy », « 3DS » n'est pas « DS »… : on ne garde la
    # console demandée que si elle est explicitement nommée.
    platform_ok = platform.key in found
    # Une autre console est nommée : PS2 demandée, release « PS3 » (non gérée) aussi
    formats = detect_formats(title)
    french = bool(FRENCH_RE.search(title)) or bool(indexer_id and indexer_id.lower() in french_indexers)
    multi = bool(MULTI_RE.search(title))
    pc = bool(PC_RE.search(title)) and platform.key != "android" and not platform_ok
    junk = bool(JUNK_RE.search(title))
    collection = bool(COLLECTION_RE.search(title))
    match = matching.match_level(title, titles)
    data = dict(match=match, junk=junk, pc=pc, platform_ok=platform_ok, platforms=found, collection=collection,
                seeders=seeders)
    reason = trust_reason(data, min_seeders, platform.short)

    s = 20.0 * math.log10(1 + max(seeders, 0))
    if platform_ok:
        s += PLATFORM_BONUS
    elif found:
        s -= OTHER_PLATFORM_PENALTY
    if formats:
        s += FORMAT_BONUS
    if french or multi:
        s += FRENCH_BONUS
    if pc:
        s -= PC_PENALTY
    if junk:
        s -= JUNK_PENALTY
    if collection:
        s -= COLLECTION_PENALTY
    s -= MATCH_PENALTY[match]

    badges: list[str] = []
    for key in sorted(found, key=lambda k: list(plat.BY_KEY).index(k)):
        badges.append(plat.BY_KEY[key].short)
    badges.extend(formats)
    if french:
        badges.append("FR")
    elif multi:
        badges.append("Multi")
    if pc:
        badges.append("PC")
    if collection:
        badges.append("Collection")
    if junk:
        badges.append("Pas un jeu ?")
    if match != matching.START:
        badges.append("Autre jeu ?")
    badges = list(dict.fromkeys(badges))
    return Analysis(
        platforms=tuple(sorted(found)), platform_ok=platform_ok, formats=formats, french=french, multi=multi,
        pc=pc, junk=junk, collection=collection, seeders=seeders, score=round(s, 1), trusted=reason is None,
        reason=reason, badges=tuple(badges), match=match,
    )


def rank(items: list, key=lambda item: item[1]) -> list:
    """Trie (résultat, Analysis) par score décroissant, puis seeders."""
    return sorted(items, key=lambda it: (key(it).score, key(it).seeders), reverse=True)


def choose_best(ranked: list, key=lambda item: item[1]) -> tuple[object | None, str | None]:
    """Meilleur résultat *fiable* d'une liste déjà triée, sinon la raison."""
    for item in ranked:
        if key(item).trusted:
            return item, None
    if not ranked:
        return None, "Aucun résultat"
    return None, f"Meilleur résultat non fiable : {key(ranked[0]).reason}"


def discarded(a: Analysis) -> bool:
    """Masqué par défaut : autre jeu, autre console, version PC ou pas un jeu.
    Un pack de la bonne console reste visible : le jeu peut être dedans."""
    if a.collection and a.platform_ok and not a.junk:
        return False
    return a.match == matching.NONE or a.junk or a.pc or (bool(a.platforms) and not a.platform_ok)
