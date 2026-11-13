"""Détection de langue/format/pack/vidéo, score et seuil de confiance (pur, sans I/O)."""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

from . import matching

# Frontières « maison » : \b considère « _ » comme une lettre, or les noms de
# release utilisent souvent « _ » et « . » comme séparateurs (ex. « One_Piece_FR »).
_L = r"(?<![A-Za-z0-9])"
_R = r"(?![A-Za-z0-9])"


def _rx(body: str) -> re.Pattern[str]:
    return re.compile(_L + "(?:" + body + ")" + _R, re.IGNORECASE)


# « VOSTFR » = vidéo en VO sous-titrée : ce n'est PAS de la VF. Grâce aux frontières,
# le motif VF ci-dessous ne matche jamais « FR » à l'intérieur de « VOSTFR » ; « VOST-FR »
# est géré explicitement en neutralisant la détection par mot-clé quand VOST est présent.
VOST_RE = _rx(r"VOST(?:[\s._-]?FR|A)?|SUBFRENCH")
VF_RE = _rx(r"VF|VFF|VFQ|VFI|FR|FRA|FRENCH|TRUEFRENCH|fran[cç]ais|fran[cç]aise")
FORMAT_RE = _rx(r"CBZ|CBR|PDF|EPUB")
PACK_RE = re.compile(
    "|".join(
        [
            _L + r"int[ée]grale?s?" + _R,
            _L + r"compl[eè]te?s?" + _R,
            _L + r"coffret" + _R,
            # T01-T20, T1 à T12, T.01-T.10
            _L + r"T\.?\s?\d{1,3}\s*(?:-|à|a|au|–)\s*T?\.?\s?\d{1,3}" + _R,
            # Vol. 1-12, Volumes 1 à 5, Tomes 1-10
            _L + r"(?:vol(?:ume)?s?|tomes?)\.?\s*\d{1,3}\s*(?:-|à|a|au|–)\s*\d{1,3}" + _R,
        ]
    ),
    re.IGNORECASE,
)
VIDEO_RE = _rx(
    r"\d{3,4}p|x\.?26[45]|h\.?26[45]|HEVC|AVC|S\d{1,2}\s?E\d{1,4}|[ée]pisodes?|"
    r"WEB[\s.-]?DL|WEB[\s.-]?Rip|BluRay|BDRip|BRRip|DVDRip|HDTV|MKV|MP4|AVI|"
    r"VOST(?:[\s._-]?FR|A)?|SUBFRENCH|10\s?bits?"
)

FORMAT_BONUS = 15.0
PACK_BONUS = 10.0
VF_BONUS = 5.0
VIDEO_PENALTY = 100.0
# Titre d'une autre série : pénalité plus forte que n'importe quel cumul de bonus
MATCH_PENALTY = {matching.START: 0.0, matching.PARTIAL: 60.0, matching.NONE: 90.0}
OTHER_SERIES = "Titre d'une autre série (ne commence pas par le titre recherché)"


@dataclass(frozen=True)
class Analysis:
    vf: bool
    vf_source: str | None  # "indexer" | "keyword" | None
    formats: tuple[str, ...]
    pack: bool
    video: bool
    seeders: int
    score: float
    trusted: bool
    reason: str | None  # pourquoi le résultat ne passe pas le seuil
    badges: tuple[str, ...] = field(default=())
    match: str = matching.START  # correspondance du titre avec la série


def detect_vf(title: str, indexer_id: str | None, french_indexers: frozenset[str] | set[str]) -> str | None:
    """Renvoie la source de la détection VF, ou None.

    - indexeur listé dans JACKETT_FRENCH_INDEXERS : les trackers français n'écrivent
      souvent pas « VF » dans leurs titres ;
    - sinon mot-clé VF/FR/French dans le titre, sauf si le titre est un VOST(FR).
    """
    if indexer_id and indexer_id.lower() in french_indexers:
        return "indexer"
    if not VOST_RE.search(title) and VF_RE.search(title):
        return "keyword"
    return None


def detect_formats(title: str) -> tuple[str, ...]:
    seen: list[str] = []
    for m in FORMAT_RE.finditer(title):
        fmt = m.group(0).upper()
        if fmt not in seen:
            seen.append(fmt)
    return tuple(seen)


def is_pack(title: str) -> bool:
    return bool(PACK_RE.search(title))


def is_video(title: str) -> bool:
    return bool(VIDEO_RE.search(title))


def score(seeders: int, formats: tuple[str, ...], pack: bool, video: bool, vf: bool) -> float:
    # Échelle log : 0 seeder -> 0, 9 -> 20, 99 -> 40. Au-delà de quelques dizaines
    # de seeders, la différence de disponibilité devient négligeable.
    s = 20.0 * math.log10(1 + max(seeders, 0))
    if formats:
        s += FORMAT_BONUS
    if pack:
        s += PACK_BONUS
    if vf:
        s += VF_BONUS
    if video:
        s -= VIDEO_PENALTY
    return round(s, 1)


def trust_reason(vf: bool, video: bool, formats: tuple[str, ...], pack: bool, seeders: int, min_seeders: int,
                 match: str = matching.START) -> str | None:
    """Seuil de confiance pour un envoi sans relecture humaine (bouton « Meilleur
    résultat » et relance nocturne). Toutes les conditions sont nécessaires :

    0. bonne série : le nom de release commence par le titre de la série
       (voir core/matching.py — « Akira » ne doit pas envoyer « Dragon Ball… Akira Toriyama ») ;
    1. VF : c'est le périmètre de l'app, un tome dans une autre langue est inutile ;
    2. pas de vidéo : sur les trackers, les animes portent souvent le même titre
       que le manga, c'est la confusion la plus fréquente ;
    3. format manga (CBZ/CBR/PDF/EPUB) OU pack : un signal *positif* que c'est bien
       de la lecture. Un titre nu (« One Piece FR ») est trop ambigu pour un envoi
       automatique — l'utilisateur peut toujours le choisir à la main ;
    4. seeders ≥ AUTO_MIN_SEEDERS : sinon le torrent risque de ne jamais se terminer.

    Renvoie None si le résultat passe, sinon la première raison d'échec.
    """
    if match != matching.START:
        return OTHER_SERIES
    if not vf:
        return "Pas en VF"
    if video:
        return "Contenu vidéo détecté"
    if not formats and not pack:
        return "Ni format manga (CBZ/CBR/PDF/EPUB) ni pack détecté"
    if seeders < min_seeders:
        return f"Seulement {seeders} seeder{'s' if seeders > 1 else ''} (minimum {min_seeders})"
    return None


def analyze(title: str, indexer_id: str | None, seeders: int, *, french_indexers, min_seeders: int,
            match: str = matching.START) -> Analysis:
    vf_source = detect_vf(title, indexer_id, french_indexers)
    vf = vf_source is not None
    formats = detect_formats(title)
    pack = is_pack(title)
    video = is_video(title)
    reason = trust_reason(vf, video, formats, pack, seeders, min_seeders, match)
    badges: list[str] = []
    if vf:
        badges.append("VF")
    badges.extend(formats)
    if pack:
        badges.append("Pack")
    if video:
        badges.append("Vidéo")
    if match != matching.START:
        badges.append("Autre série ?")
    return Analysis(
        vf=vf,
        vf_source=vf_source,
        formats=formats,
        pack=pack,
        video=video,
        seeders=seeders,
        score=round(score(seeders, formats, pack, video, vf) - MATCH_PENALTY[match], 1),
        trusted=reason is None,
        reason=reason,
        badges=tuple(badges),
        match=match,
    )


def rank(items: list, key=lambda item: item[1]) -> list:
    """Trie (résultat, Analysis) par score décroissant, puis seeders."""
    return sorted(items, key=lambda it: (key(it).score, key(it).seeders), reverse=True)


def choose_best(ranked: list, key=lambda item: item[1]) -> tuple[object | None, str | None]:
    """Meilleur résultat *fiable* d'une liste déjà triée.

    On prend le mieux noté parmi ceux qui passent le seuil (et non le mieux noté tout
    court) : un résultat non VF très seedé peut avoir un gros score sans jamais être
    envoyable. Si aucun ne passe, on explique pourquoi le meilleur résultat VF échoue.
    """
    for item in ranked:
        if key(item).trusted:
            return item, None
    if not ranked:
        return None, "Aucun résultat"
    vf_items = [it for it in ranked if key(it).vf]
    if not vf_items:
        return None, "Aucun résultat en VF"
    return None, f"Meilleur résultat VF non fiable : {key(vf_items[0]).reason}"
