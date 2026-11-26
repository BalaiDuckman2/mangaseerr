"""Le torrent parle-t-il bien de CE jeu ? (pur, sans I/O)

Jackett fait une recherche plein texte : « Halo » remonte aussi « Halo Wars » ou
« Halo 2 ». Les noms de release commencent presque toujours par le titre du jeu :
on exige donc que le nom, nettoyé, COMMENCE par un des titres connus, et que le mot
suivant soit un repère de release (région, langue, console, format, version…).
Le jeu suivant d'une série (« Halo 2 » pour « Halo ») reste donc écarté.
"""
from __future__ import annotations

import re

from .titles import normalize

START = "start"      # commence par le titre du jeu : c'est lui
PARTIAL = "partial"  # le titre apparaît, mais ailleurs ou suivi d'autre chose
NONE = "none"        # aucun rapport

_LEADING_TAGS = re.compile(r"^(?:\s*[\[\(\{][^\]\)\}]*[\]\)\}])+")
_SEPARATORS = re.compile(r"[._+~]+")
_FOLLOW_OK = re.compile(
    r"^(?:"
    # régions et langues
    r"usa|us|eur|europe|eu|pal|ntsc|ntscu|ntscj|jap|jpn|japan|jp|world|fr|fre|france|french|francais|"
    r"en|eng|english|multi\d*|m\d|de|es|it|"
    # consoles
    r"nes|snes|sfc|n64|gb|gbc|gba|nds|ds|3ds|n3ds|gc|ngc|gamecube|wii|wiiu|switch|nsw|ps|ps1|psx|psone|ps2|psp|"
    r"pc|win|windows|psv|vita|playstation|nintendo|sega|megadrive|genesis|saturn|dreamcast|dc|mame|arcade|android|apk|"
    # formats
    r"iso|chd|cso|rvz|wbfs|nsp|xci|nsz|cia|z64|n64|v64|rom|roms|zip|7z|rar|bin|cue|gdi|cdi|vpk|pbp|"
    # versions, éditions
    r"v\d+|rev|rev\d+|update|dlc|dlcs|patch|patched|fix|repack|edition|ed|goty|complete|deluxe|"
    r"collector|collectors|definitive|"
    r"version|the|game|jeu)$"
)

_SUBTITLE_SPLIT = re.compile(r"\s*(?::|–|—|\s-\s)\s*")
_QUERY_PUNCT = re.compile(r"[:–—!?¿¡\"“”«»()\[\]®™©]|\s-\s")


def clean_query(title: str) -> str:
    """Requête Jackett lisible par les trackers : sans « : », tirets longs, ™, guillemets."""
    return " ".join(_QUERY_PUNCT.sub(" ", title or "").split())


def query_candidates(*titles: str | None, limit: int = 3) -> list[str]:
    """Requêtes à lancer : titres donnés, puis titre sans sous-titre (« Zelda: Ocarina
    of Time » est souvent nommé « Legend of Zelda Ocarina of Time » ou juste le titre court)."""
    out, seen = [], set()
    for t in titles:
        q = clean_query(t or "")
        key = normalize(q)
        if q and key not in seen:
            seen.add(key)
            out.append(q)
    return out[:limit]


def clean_release(title: str) -> list[str]:
    """Mots normalisés du nom de release, sans les balises d'équipe/console en tête."""
    t = _LEADING_TAGS.sub(" ", title or "")
    return normalize(_SEPARATORS.sub(" ", t)).split()


def _find(tokens: list[str], needle: list[str]) -> list[int]:
    n = len(needle)
    return [i for i in range(len(tokens) - n + 1) if tokens[i:i + n] == needle]


def match_level(release: str, titles: list[str | None]) -> str:
    tokens = clean_release(release)
    # « The Legend of Zelda » est souvent nommé sans article ; « Pokémon » sans accent.
    if tokens and tokens[0] == "the":
        alt = tokens[1:]
    else:
        alt = None
    best = NONE
    for title in titles:
        needle = normalize(title).split()
        if needle and needle[0] == "the":
            needles = [needle, needle[1:]]
        else:
            needles = [needle]
        for nd in needles:
            if not nd:
                continue
            for toks in (tokens, alt):
                if toks is None:
                    continue
                positions = _find(toks, nd)
                if not positions:
                    continue
                if positions[0] == 0:
                    nxt = toks[len(nd)] if len(toks) > len(nd) else None
                    if nxt is None or _FOLLOW_OK.match(nxt):
                        return START
                best = PARTIAL
    return best
