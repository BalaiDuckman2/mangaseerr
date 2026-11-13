"""Normalisation et sélection des titres (pur)."""
from __future__ import annotations

import re
import unicodedata

_LIGATURES = str.maketrans({"œ": "oe", "Œ": "oe", "æ": "ae", "Æ": "ae", "ß": "ss", "’": "'"})
_NON_ALNUM = re.compile(r"[^0-9a-z]+")


def normalize(title: str | None) -> str:
    """Minuscules, sans accents ni ponctuation, espaces réduits.

    « L'Attaque des Titans ! » -> « l attaque des titans »
    """
    if not title:
        return ""
    text = title.translate(_LIGATURES)
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c)).lower()
    return _NON_ALNUM.sub(" ", text).strip()


_MAIN_LANG_ORDER = ("en", "ja-ro", "ko-ro", "zh-ro", "ja", "fr")


def pick_main_title(title_map: dict[str, str] | None) -> str:
    title_map = title_map or {}
    for lang in _MAIN_LANG_ORDER:
        if title_map.get(lang):
            return title_map[lang]
    return next(iter(title_map.values()), "") or "Sans titre"


def pick_french_title(alt_titles: list[dict[str, str]] | None, title_map: dict | None = None) -> str | None:
    if title_map and title_map.get("fr"):
        return title_map["fr"]
    for entry in alt_titles or []:
        if entry.get("fr"):
            return entry["fr"]
    return None


def pick_description(desc_map: dict[str, str] | None) -> tuple[str, str | None]:
    """Résumé FR sinon EN. Retourne (texte, langue)."""
    desc_map = desc_map or {}
    for lang in ("fr", "en"):
        if desc_map.get(lang):
            return desc_map[lang].strip(), lang
    return "", None


def title_keys(*titles: str | None) -> set[str]:
    return {k for k in (normalize(t) for t in titles) if k}
