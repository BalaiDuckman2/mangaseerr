"""Chemins de destination (pur)."""
from __future__ import annotations

import posixpath
import re

_FORBIDDEN = re.compile(r'[<>"/\\|?*\x00-\x1f]')
_SPACES = re.compile(r"\s+")
_WINDOWS_RESERVED = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}
MAX_FOLDER_LEN = 150


def sanitize_folder_name(title: str) -> str:
    """Nom de dossier sûr pour Linux, Windows (partage SMB) et Android (carte SD).

    - « : » devient « - » (« Re:Zero » -> « Re - Zero ») ;
    - les caractères interdits <>"/\\|?* et de contrôle sont retirés ;
    - pas de points ni d'espaces en fin de nom (refusés par Windows) ;
    - les noms réservés Windows (CON, NUL…) sont suffixés.
    """
    name = (title or "").replace(":", " - ")
    name = _FORBIDDEN.sub(" ", name)
    name = _SPACES.sub(" ", name).strip(" .")
    if len(name) > MAX_FOLDER_LEN:
        name = name[:MAX_FOLDER_LEN].rstrip(" .")
    if not name or name in {".", ".."}:
        return "Sans titre"
    if name.lower() in _WINDOWS_RESERVED:
        name += " (jeu)"
    return name


def normalize_root(path: str) -> str:
    path = (path or "").strip()
    if not path.startswith("/"):
        raise ValueError("chemin non absolu")
    norm = posixpath.normpath(path)
    if norm.startswith("//"):
        norm = "/" + norm.lstrip("/")
    return norm


def destination(root: str, folder_name: str) -> str:
    """<racine>/<dossier de la série> (sans slash final)."""
    return posixpath.join(root.rstrip("/") or "/", folder_name)
