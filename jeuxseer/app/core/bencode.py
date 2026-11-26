"""Décodage bencode minimal et calcul de l'infohash d'un .torrent (pur)."""
from __future__ import annotations

import hashlib
from typing import Any

MAX_DEPTH = 64


class BencodeError(ValueError):
    pass


def _decode(data: bytes, i: int, depth: int = 0) -> tuple[Any, int]:
    if depth > MAX_DEPTH:
        raise BencodeError("imbrication trop profonde")
    try:
        c = data[i : i + 1]
        if c == b"i":
            end = data.index(b"e", i)
            return int(data[i + 1 : end]), end + 1
        if c == b"l":
            i += 1
            out = []
            while data[i : i + 1] != b"e":
                if i >= len(data):
                    raise BencodeError("liste non terminée")
                v, i = _decode(data, i, depth + 1)
                out.append(v)
            return out, i + 1
        if c == b"d":
            i += 1
            out_d: dict = {}
            while data[i : i + 1] != b"e":
                if i >= len(data):
                    raise BencodeError("dictionnaire non terminé")
                k, i = _decode(data, i, depth + 1)
                v, i = _decode(data, i, depth + 1)
                out_d[k] = v
            return out_d, i + 1
        if c.isdigit():
            colon = data.index(b":", i)
            n = int(data[i:colon])
            start = colon + 1
            if start + n > len(data):
                raise BencodeError("chaîne tronquée")
            return data[start : start + n], start + n
    except (ValueError, IndexError) as exc:
        if isinstance(exc, BencodeError):
            raise
        raise BencodeError(str(exc)) from exc
    raise BencodeError(f"octet inattendu à la position {i}")


def decode(data: bytes) -> Any:
    value, _ = _decode(data, 0)
    return value


def info_hash(data: bytes) -> str:
    """SHA-1 hexadécimal du dictionnaire `info` tel qu'encodé dans le fichier."""
    if data[:1] != b"d":
        raise BencodeError("pas un dictionnaire bencode")
    i = 1
    while data[i : i + 1] != b"e":
        if i >= len(data):
            raise BencodeError("dictionnaire non terminé")
        key, i = _decode(data, i, 1)
        start = i
        _, i = _decode(data, i, 1)
        if key == b"info":
            return hashlib.sha1(data[start:i]).hexdigest()
    raise BencodeError("clé info absente")


def is_torrent(data: bytes) -> bool:
    try:
        info_hash(data)
        return True
    except BencodeError:
        return False


def torrent_name(data: bytes) -> str | None:
    try:
        meta = decode(data)
        name = meta.get(b"info", {}).get(b"name")
        return name.decode("utf-8", "replace") if isinstance(name, bytes) else None
    except (BencodeError, AttributeError):
        return None


def magnet_infohash(magnet: str) -> str | None:
    """Extrait l'infohash (hex) d'un lien magnet ; gère le base32."""
    import base64
    import re
    from urllib.parse import unquote

    m = re.search(r"xt=urn:btih:([^&]+)", unquote(magnet or ""), re.IGNORECASE)
    if not m:
        return None
    h = m.group(1).strip()
    if len(h) == 40:
        return h.lower()
    if len(h) == 32:
        try:
            return base64.b32decode(h.upper()).hex()
        except ValueError:
            return None
    return None
