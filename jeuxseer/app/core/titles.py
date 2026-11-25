"""Normalisation des titres (pur)."""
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
