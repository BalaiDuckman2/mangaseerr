"""Le torrent parle-t-il bien de CETTE série ? (pur, sans I/O)

Jackett fait une recherche plein texte : « Akira » remonte aussi
« Dragon.Ball…Akira.Toriyama » (l'auteur) ou « …Akira.Yoshimura… ». Les noms de
release commencent presque toujours par le titre de la série : on exige donc que
le nom, nettoyé, COMMENCE par un des titres connus, et que le mot suivant soit un
repère de release (tome, intégrale, FR, CBZ, édition…) ou un nom d'auteur — sinon
« Monster » accepterait « Monster Hunter », « Dragon Ball » « Dragon Ball Super ».
"""
from __future__ import annotations

import re

from .titles import normalize

START = "start"      # commence par le titre de la série : c'est elle
PARTIAL = "partial"  # le titre apparaît, mais ailleurs ou suivi d'autre chose
NONE = "none"        # aucun rapport

_LEADING_TAGS = re.compile(r"^(?:\s*[\[\(\{][^\]\)\}]*[\]\)\}])+")
_SEPARATORS = re.compile(r"[._+~]+")
# Mots qui peuvent suivre le titre dans un nom de release sans changer de série.
_FOLLOW_OK = re.compile(
    r"^(?:\d{1,4}|t\d{1,3}|v\d{1,3}|vol\d*|volumes?|tomes?|chapitres?|ch\d*|"
    r"int[eé]grales?|integral|complete?|complet|collection|coffret|pack|"
    r"fr|vf|vff|french|francais|vostfr|eng|english|multi|"
    r"cbz|cbr|pdf|epub|zip|rar|"
    r"edition|ed|editions|deluxe|perfect|ultimate|kanzenban|collector|"
    r"couleur|couleurs|color|colour|colored|original|originale|"
    r"digital|numerique|hd|hq|scan|scans|webrip|"
    r"part|partie|saison|season|arc|"
    r"the|manga|mangas|bd|l|le|la|les|by|par|de|du|des|et|and)$"
)


def clean_release(title: str) -> list[str]:
    """Mots normalisés du nom de release, sans les balises d'équipe en tête."""
    t = _LEADING_TAGS.sub(" ", title or "")
    return normalize(_SEPARATORS.sub(" ", t)).split()


def _find(tokens: list[str], needle: list[str]) -> list[int]:
    n = len(needle)
    return [i for i in range(len(tokens) - n + 1) if tokens[i:i + n] == needle]


def match_level(release: str, titles: list[str | None], authors: list[str | None] | tuple = ()) -> str:
    tokens = clean_release(release)
    author_words = {w for a in authors for w in normalize(a).split()}
    best = NONE
    for title in titles:
        needle = normalize(title).split()
        if not needle:
            continue
        positions = _find(tokens, needle)
        if not positions:
            continue
        if positions[0] == 0:
            nxt = tokens[len(needle)] if len(tokens) > len(needle) else None
            if nxt is None or _FOLLOW_OK.match(nxt) or nxt in author_words:
                return START
        best = PARTIAL
    return best
