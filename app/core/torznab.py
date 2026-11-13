"""Analyse des réponses XML Torznab de Jackett (pur)."""
from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass
from email.utils import parsedate_to_datetime

TORZNAB_NS = "http://torznab.com/schemas/2015/feed"


class TorznabError(Exception):
    def __init__(self, code: str, description: str):
        self.code = code
        self.description = description
        super().__init__(f"Torznab {code}: {description}")


@dataclass(frozen=True)
class TorrentResult:
    title: str
    size: int
    seeders: int
    leechers: int
    pub_date: str | None
    indexer: str
    indexer_id: str
    link: str | None  # contient la clé API Jackett : ne jamais l'envoyer au navigateur
    magnet: str | None
    infohash: str | None


def _int(value: str | None) -> int:
    try:
        return int(float(value)) if value not in (None, "") else 0
    except ValueError:
        return 0


def _date(value: str | None) -> str | None:
    if not value:
        return None
    try:
        return parsedate_to_datetime(value).isoformat()
    except (TypeError, ValueError):
        return None


def _root(xml: bytes | str) -> ET.Element:
    try:
        root = ET.fromstring(xml)
    except ET.ParseError as exc:
        raise TorznabError("parse", f"XML invalide : {exc}") from exc
    if root.tag == "error":
        raise TorznabError(root.get("code", "?"), root.get("description", ""))
    return root


def parse_results(xml: bytes | str) -> list[TorrentResult]:
    root = _root(xml)
    results: list[TorrentResult] = []
    for item in root.iter("item"):
        attrs = {
            a.get("name"): a.get("value")
            for a in item.findall(f"{{{TORZNAB_NS}}}attr")
        }
        indexer_el = item.find("jackettindexer")
        indexer_id = (indexer_el.get("id") if indexer_el is not None else None) or ""
        indexer_name = (indexer_el.text if indexer_el is not None else None) or indexer_id or "?"
        link = item.findtext("link") or None
        enclosure = item.find("enclosure")
        if not link and enclosure is not None:
            link = enclosure.get("url")
        magnet = attrs.get("magneturl") or None
        if link and link.startswith("magnet:"):
            magnet = magnet or link
            link = None
        seeders = _int(attrs.get("seeders"))
        peers = _int(attrs.get("peers"))
        size = _int(item.findtext("size")) or _int(attrs.get("size"))
        if not size and enclosure is not None:
            size = _int(enclosure.get("length"))
        infohash = (attrs.get("infohash") or "").lower() or None
        results.append(
            TorrentResult(
                title=(item.findtext("title") or "").strip(),
                size=size,
                seeders=seeders,
                leechers=max(peers - seeders, 0),
                pub_date=_date(item.findtext("pubDate")),
                indexer=indexer_name.strip(),
                indexer_id=indexer_id.strip().lower(),
                link=link,
                magnet=magnet,
                infohash=infohash,
            )
        )
    return results


def parse_indexers(xml: bytes | str) -> list[dict]:
    root = _root(xml)
    out = []
    for idx in root.iter("indexer"):
        out.append(
            {
                "id": idx.get("id", ""),
                "name": (idx.findtext("title") or idx.get("id", "")).strip(),
                "language": (idx.findtext("language") or "").strip(),
                "configured": idx.get("configured", "true") == "true",
            }
        )
    return out
