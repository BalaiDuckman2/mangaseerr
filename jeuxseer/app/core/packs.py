"""Packs de toute une console : lister les fichiers d'un .torrent et retrouver le jeu demandé (pur).

Un pack « No-Intro N64 » contient des centaines de ROM. On ne télécharge que le
fichier du jeu (ou ses pistes/disques : « (Track 01).bin » + « .cue », « (Disc 2) »),
les autres passent en priorité 0 dans Deluge, et le jeu est renommé pour arriver
directement dans Roms/<console>/, comme un jeu téléchargé seul.
"""
from __future__ import annotations

import posixpath
import re
from dataclasses import dataclass

from . import matching
from .bencode import BencodeError, decode
from .platforms import DISC_FORMATS, Platform

# Fichiers sans intérêt dans un pack : textes, images, sommes de contrôle…
_JUNK_EXT = {"txt", "nfo", "sfv", "md5", "sha1", "jpg", "jpeg", "png", "gif", "url", "htm", "html", "dat", "xml",
             "db", "ini", "log", "pdf", "torrent"}
# « Legend of Zelda, The - Ocarina of Time (USA) » : article rejeté en fin (convention No-Intro)
_TRAILING_ARTICLE = re.compile(r"^(.+?),\s+(the|a|an|le|la|les|l')(?=\s*(?:[-:(\[]|$))", re.IGNORECASE)
_PART_TAG = re.compile(r"\s*[\(\[](?:disc|disk|cd|track|piste)\s*\d+[^\)\]]*[\)\]]", re.IGNORECASE)
_BAD_DUMP = re.compile(r"[\(\[](?:beta|proto|prototype|demo|sample|kiosk|hack|pirate|unl|b\d*|h\d*|t[+-]?\w*)[\)\]]",
                       re.IGNORECASE)
_REGIONS = (  # du plus souhaitable au moins souhaitable
    (re.compile(r"\b(?:France|Fr|French|Francais|Français)\b", re.IGNORECASE), 3),
    (re.compile(r"\b(?:Europe|Eur|PAL)\b", re.IGNORECASE), 2),
    (re.compile(r"\b(?:World|En,Fr|Fr,)", re.IGNORECASE), 2),
    (re.compile(r"\b(?:USA|US|NTSC-U)\b", re.IGNORECASE), 1),
)
_LEVEL_RANK = {matching.START: 2, matching.PARTIAL: 1, matching.NONE: 0}


class PackError(ValueError):
    pass


@dataclass(frozen=True)
class PackFile:
    index: int   # position dans le torrent = index de fichier Deluge
    path: str    # chemin tel que Deluge le montre (« Pack/Sous-dossier/jeu.z64 »)
    size: int
    pad: bool    # fichier de bourrage BEP 47, jamais affiché ni téléchargé

    @property
    def name(self) -> str:
        return posixpath.basename(self.path)

    @property
    def ext(self) -> str:
        return self.name.rsplit(".", 1)[-1].lower() if "." in self.name else ""

    @property
    def stem(self) -> str:
        return self.name.rsplit(".", 1)[0] if "." in self.name else self.name


def _text(v) -> str:
    return v.decode("utf-8", "replace") if isinstance(v, bytes) else str(v)


def torrent_files(data: bytes) -> list[PackFile]:
    try:
        meta = decode(data)
    except BencodeError as exc:
        raise PackError(str(exc)) from exc
    info = meta.get(b"info") if isinstance(meta, dict) else None
    if not isinstance(info, dict):
        raise PackError("clé info absente")
    name = _text(info.get(b"name.utf-8") or info.get(b"name") or "torrent")
    if b"files" not in info:
        return [PackFile(0, name, int(info.get(b"length") or 0), False)]
    out = []
    for i, f in enumerate(info[b"files"]):
        parts = f.get(b"path.utf-8") or f.get(b"path") or []
        path = "/".join([name, *(_text(p) for p in parts)])
        pad = b"p" in (f.get(b"attr") or b"") or any(_text(p).startswith(".pad") for p in parts[:1])
        out.append(PackFile(i, path, int(f.get(b"length") or 0), pad))
    return out


def _readable(stem: str) -> str:
    return _TRAILING_ARTICLE.sub(lambda m: f"{m.group(2)} {m.group(1)}", stem.strip())


def _group_key(f: PackFile) -> tuple[str, str]:
    """Pistes et disques d'un même jeu partagent cette clé."""
    return posixpath.dirname(f.path), _PART_TAG.sub("", f.stem).strip().lower()


def _region(stem: str) -> int:
    for rx, score in _REGIONS:
        if rx.search(stem):
            return score
    return 0


def file_level(f: PackFile, titles: list[str]) -> str:
    level = matching.match_level(_readable(f.stem), titles)
    if level != matching.START:
        # Jeu rangé dans son propre dossier : « Pack/Zelda Ocarina of Time (USA)/track01.bin »
        parent = posixpath.basename(posixpath.dirname(f.path))
        if parent and matching.match_level(_readable(parent), titles) == matching.START:
            return matching.START
    return level


def useful(f: PackFile) -> bool:
    return not f.pad and f.ext not in _JUNK_EXT


def analyze(files: list[PackFile], titles: list[str], platform: Platform) -> dict:
    """Fichiers affichables, notés, et la sélection proposée (le jeu + ses pistes/disques)."""
    formats = set(platform.formats) | set(DISC_FORMATS)
    rows = []
    for f in files:
        if not useful(f):
            continue
        level = file_level(f, titles)
        rows.append({
            "file": f,
            "level": level,
            "score": (_LEVEL_RANK[level], f.ext in formats, not _BAD_DUMP.search(f.stem), _region(f.stem), f.size),
        })
    rows.sort(key=lambda r: r["score"], reverse=True)
    suggested: list[int] = []
    if rows and rows[0]["level"] == matching.START:
        best = rows[0]["file"]
        key = _group_key(best)
        parent = posixpath.dirname(best.path)
        # Le titre vient du dossier, pas du nom du fichier : on prend tout le dossier du jeu.
        own_dir = "/" in parent and matching.match_level(_readable(best.stem), titles) != matching.START
        suggested = sorted(
            r["file"].index for r in rows
            if (own_dir and posixpath.dirname(r["file"].path) == parent)
            or (not own_dir and _group_key(r["file"]) == key)
        )
    return {
        "files": [{"index": r["file"].index, "path": r["file"].path, "name": r["file"].name,
                   "size": r["file"].size, "match": r["level"]} for r in rows],
        "suggested": suggested,
    }


def priorities(files: list[PackFile], selected: set[int], current: list[int] | None = None) -> list[int]:
    """Priorité Deluge par fichier : 1 (normale) pour la sélection, 0 (ne pas télécharger) sinon.
    `current` : priorités déjà en place quand le pack est partagé par plusieurs demandes."""
    out = []
    for f in files:
        keep = bool(current and f.index < len(current) and current[f.index] > 0)
        out.append(1 if (f.index in selected and not f.pad) or keep else 0)
    return out


def renames(files: list[PackFile], selected: set[int]) -> list[tuple[int, str]]:
    """Nouveaux chemins (relatifs au dossier de la console) : le jeu sort du dossier du pack.
    Plusieurs fichiers d'un même sous-dossier (pistes .bin/.cue) gardent ce sous-dossier."""
    chosen = [f for f in files if f.index in selected and not f.pad]
    if not chosen:
        return []
    dirs = {posixpath.dirname(f.path) for f in chosen}
    keep_dir = None
    if len(dirs) == 1:
        d = next(iter(dirs))
        # Dossier propre au jeu (pas la racine du pack) : on le garde pour regrouper les pistes.
        if d.count("/") >= 1 and len(chosen) > 1 and len(chosen) == sum(
                1 for f in files if posixpath.dirname(f.path) == d and not f.pad):
            keep_dir = posixpath.basename(d)
    out, seen = [], set()
    for f in chosen:
        new = f"{keep_dir}/{f.name}" if keep_dir else f.name
        if new in seen:  # deux fichiers de même nom dans des dossiers différents : on n'y touche pas
            return []
        seen.add(new)
        if new != f.path:
            out.append((f.index, new))
    return out
