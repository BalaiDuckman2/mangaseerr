"""Chemins de destination et association dossiers ↔ bibliothèques Komga (pur)."""
from __future__ import annotations

import posixpath
import re
from urllib.parse import unquote

_FORBIDDEN = re.compile(r'[<>"/\\|?*\x00-\x1f]')
_SPACES = re.compile(r"\s+")
_WINDOWS_RESERVED = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}
MAX_FOLDER_LEN = 150


def sanitize_folder_name(title: str) -> str:
    """Nom de dossier sûr pour Linux, Windows (partage SMB) et Komga.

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
        name += " (manga)"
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


def suggest_library(root_path: str, libraries: list[dict]) -> dict | None:
    """Propose la bibliothèque Komga la plus probable pour un dossier racine.

    Les chemins Deluge et Komga peuvent différer selon les montages Docker
    (/downloads/manga côté Deluge, /data/manga côté Komga) : on accepte donc aussi
    une correspondance sur le dernier segment, signalée comme « approximative ».
    """
    def clean(p: str) -> str:
        return (p or "").replace("file://", "").rstrip("/") or "/"

    root = clean(root_path)
    for lib in libraries:
        if clean(lib.get("root", "")) == root:
            return {"library_id": lib["id"], "library_name": lib.get("name"), "exact": True}
    last = posixpath.basename(root).lower()
    if last:
        for lib in libraries:
            if posixpath.basename(clean(lib.get("root", ""))).lower() == last:
                return {"library_id": lib["id"], "library_name": lib.get("name"), "exact": False}
    return None


def path_segments(url: str) -> list[str]:
    """Chemin Komga (série ou bibliothèque) → segments.

    Accepte « /a/b », « file:/a/b » (encodé en %XX) et « C:\\a\\b »."""
    path = (url or "").replace("\\", "/")
    if path.startswith("file:"):
        path = unquote(path[5:])
    return [seg for seg in path.split("/") if seg]


def below_root(url: str, root: str) -> list[str] | None:
    """Segments d'un chemin situés sous la racine `root` (comparaison sans casse).

    None si le chemin n'est pas sous cette racine (ou racine inconnue) : l'appelant
    décide alors quoi faire, sans confondre un dossier de série avec un dossier
    de la racine (« /data/Manga » et une série intitulée « Manga »)."""
    segs = path_segments(url)
    base = [seg.casefold() for seg in path_segments(root)]
    if not base or [seg.casefold() for seg in segs[: len(base)]] != base:
        return None
    return segs[len(base):]
