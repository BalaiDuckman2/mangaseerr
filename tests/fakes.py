"""Faux services (MangaDex, Jackett, Deluge, Komga) pour respx."""
from __future__ import annotations

import base64
import hashlib
import json
from xml.sax.saxutils import escape

import httpx

MD = "http://md.test"
UPLOADS = "http://uploads.test"
JACKETT = "http://jackett.test"
DELUGE = "http://deluge.test"
KOMGA = "http://komga.test"
KOMGA_PUBLIC = "https://komga.example.lan"
TORZNAB = f"{JACKETT}/api/v2.0/indexers/all/results/torznab/api"

ANILIST = "http://anilist.test/graphql"
SERIES_ID = "a1c7c817-4e59-43b7-9365-09675a149a6f"
OTHER_ID = "32d76d19-8a05-4db0-9fc2-e0b0648fe9d0"


# ---- bencode -------------------------------------------------------------------

def bencode(v) -> bytes:
    if isinstance(v, int):
        return b"i%de" % v
    if isinstance(v, str):
        v = v.encode()
    if isinstance(v, bytes):
        return b"%d:%s" % (len(v), v)
    if isinstance(v, list):
        return b"l" + b"".join(bencode(x) for x in v) + b"e"
    if isinstance(v, dict):
        items = sorted((k.encode() if isinstance(k, str) else k, val) for k, val in v.items())
        return b"d" + b"".join(bencode(k) + bencode(val) for k, val in items) + b"e"
    raise TypeError(v)


def make_torrent(name: str = "One Piece T01-T20 FR CBZ") -> tuple[bytes, str]:
    info = {"name": name, "piece length": 16384, "pieces": b"\x00" * 20, "length": 1234}
    data = bencode({"announce": "http://tracker.test/announce", "info": info})
    return data, hashlib.sha1(bencode(info)).hexdigest()


# ---- MangaDex ------------------------------------------------------------------

def manga(id_=SERIES_ID, title="One Piece", fr="One Piece (FR)", cover="cover-abc.jpg", **attrs):
    alt = [{"ja": "ワンピース"}]
    if fr:
        alt.append({"fr": fr})
    return {
        "id": id_,
        "type": "manga",
        "attributes": {
            "title": {"en": title},
            "altTitles": alt,
            "description": {"en": "Pirates.", "fr": "Des pirates."},
            "status": "ongoing",
            "year": 1997,
            "lastVolume": "",
            "contentRating": "safe",
            "links": {"al": "30013"} if id_ == SERIES_ID else {},
            **attrs,
        },
        "relationships": [{"type": "cover_art", "id": "c1", "attributes": {"fileName": cover}},
                          {"type": "author", "id": "a1", "attributes": {"name": "Eiichiro Oda"}}],
    }


def manga_list(*items):
    return {"result": "ok", "data": list(items), "total": len(items), "offset": 0, "limit": 24}


def mock_mangadex(mock, *mangas):
    mangas = mangas or (manga(),)
    for m in mangas:
        mock.get(f"{MD}/manga/{m['id']}").mock(return_value=httpx.Response(200, json={"result": "ok", "data": m}))
    mock.get(f"{MD}/manga").mock(return_value=httpx.Response(200, json=manga_list(*mangas)))
    mock.get(f"{MD}/ping").mock(return_value=httpx.Response(200, text="pong"))


# ---- AniList -------------------------------------------------------------------

def al_media(id_=30013, romaji="ONE PIECE", english="One Piece", volumes=None, status="RELEASING",
             cover="bx30013-tZVlfBCHbrNL.jpg"):
    return {
        "id": id_, "title": {"romaji": romaji, "english": english, "native": "ワンピース"},
        "synonyms": [], "status": status, "startDate": {"year": 1997}, "volumes": volumes, "chapters": None,
        "genres": ["Action", "Adventure"], "averageScore": 89, "popularity": 200000,
        "coverImage": {"large": f"https://s4.anilist.co/file/anilistcdn/media/manga/cover/large/{cover}"},
    }


def mock_anilist(mock, *media):
    media = media or (al_media(),)

    def handler(request: httpx.Request):
        body = json.loads(request.content)
        if "id_in" in body["query"]:
            ids = body["variables"]["ids"]
            return httpx.Response(200, json={"data": {"Page": {"media": [{"id": m["id"]} for m in media if m["id"] in ids]}}})
        if "Page(" in body["query"]:
            return httpx.Response(200, json={"data": {"Page": {
                "pageInfo": {"total": len(media), "hasNextPage": False}, "media": list(media)}}})
        wanted = body["variables"].get("id")
        found = next((m for m in media if m["id"] == wanted), None)
        return httpx.Response(200, json={"data": {"Media": found}})

    return mock.post(ANILIST).mock(side_effect=handler)


# ---- Jackett -------------------------------------------------------------------

def item(title, *, seeders=10, peers=12, indexer=("yggtorrent", "YGG Torrent"), link=None, magnet=None,
         infohash=None, size=1_000_000):
    attrs = [f'<torznab:attr name="seeders" value="{seeders}"/>', f'<torznab:attr name="peers" value="{peers}"/>']
    if magnet:
        attrs.append(f'<torznab:attr name="magneturl" value="{escape(magnet)}"/>')
    if infohash:
        attrs.append(f'<torznab:attr name="infohash" value="{infohash}"/>')
    link_xml = f"<link>{escape(link)}</link>" if link else ""
    return f"""<item><title>{escape(title)}</title>{link_xml}<size>{size}</size>
      <pubDate>Mon, 10 Nov 2025 12:00:00 +0100</pubDate>
      <jackettindexer id="{indexer[0]}">{indexer[1]}</jackettindexer>{''.join(attrs)}</item>"""


def torznab(*items) -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?><rss version="2.0" '
        'xmlns:torznab="http://torznab.com/schemas/2015/feed"><channel>'
        + "".join(items) + "</channel></rss>"
    )


def jackett_link(n: int) -> str:
    return f"{JACKETT}/dl/ygg/?jackett_apikey=SECRETKEY&path={n}&file=t"


def mock_jackett(mock, *items, indexers=(("yggtorrent", "YGG Torrent"),)):
    def handler(request: httpx.Request):
        t = request.url.params.get("t")
        if request.url.params.get("apikey") != "SECRETKEY":
            return httpx.Response(400, text='<error code="100" description="Invalid API Key" />')
        if t == "indexers":
            xml = "<indexers>" + "".join(
                f'<indexer id="{i}" configured="true"><title>{n}</title><language>fr-FR</language></indexer>'
                for i, n in indexers
            ) + "</indexers>"
            return httpx.Response(200, text=xml)
        return httpx.Response(200, text=torznab(*items))

    return mock.get(TORZNAB).mock(side_effect=handler)


# ---- Deluge --------------------------------------------------------------------

class FakeDeluge:
    def __init__(self, password="deluge", connected=True, hosts=(("h1", "127.0.0.1", 58846, "localclient"),),
                 connectable=True, plugins=("Label",)):
        self.password = password
        self.connected = connected
        self.hosts = [list(h) for h in hosts]
        self.connectable = connectable
        self.plugins = list(plugins)
        self.sessions: set[str] = set()
        self.torrents: dict[str, dict] = {}
        self.labels: list[str] = []
        self.calls: list[str] = []
        self.removed: list[tuple[str, bool, str]] = []  # (infohash, avec fichiers, nom)
        self.n = 0

    def expire_sessions(self):
        self.sessions.clear()

    def finish(self, infohash, state="Seeding"):
        self.torrents[infohash].update(progress=100.0, is_finished=True, state=state)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        method, params = body["method"], body["params"]
        self.calls.append(method)
        cookie = request.headers.get("cookie", "")
        sid = cookie.split("_session_id=")[-1] if "_session_id=" in cookie else None

        def ok(result, headers=None):
            return httpx.Response(200, json={"id": body["id"], "result": result, "error": None}, headers=headers)

        def err(message, code=3):
            return httpx.Response(200, json={"id": body["id"], "result": None, "error": {"message": message, "code": code}})

        if method == "auth.login":
            if params[0] != self.password:
                return ok(False)
            self.n += 1
            new = f"sess{self.n}"
            self.sessions.add(new)
            return ok(True, headers={"Set-Cookie": f"_session_id={new}; Path=/json"})
        if sid not in self.sessions:
            return err("Not authenticated", code=1)
        if method == "web.connected":
            return ok(self.connected)
        if method == "web.get_hosts":
            return ok(self.hosts)
        if method == "web.connect":
            if self.connectable:
                self.connected = True
            return ok([])
        if not self.connected:
            return err("Unknown method", code=2)
        if method in ("core.add_torrent_file", "core.add_torrent_magnet"):
            if method == "core.add_torrent_file":
                from app.core.bencode import info_hash

                ih = info_hash(base64.b64decode(params[1]))
                opts = params[2]
            else:
                from app.core.bencode import magnet_infohash

                ih = magnet_infohash(params[0])
                opts = params[1]
            if ih in self.torrents:
                return err("Torrent already in session (%s)." % ih)
            self.torrents[ih] = {"name": f"t-{ih[:6]}", "state": "Downloading", "progress": 12.5, "is_finished": False,
                                 "download_payload_rate": 1024, "eta": 600, "total_size": 1, "total_done": 0,
                                 "save_path": opts.get("download_location"), "label": None,
                                 "move_completed": opts.get("move_completed"),
                                 "num_seeds": 3, "num_peers": 1, "total_seeds": 5, "total_peers": 2}
            return ok(ih)
        if method == "core.get_enabled_plugins":
            return ok(self.plugins)
        if method == "label.get_labels":
            return ok(self.labels)
        if method == "label.add":
            self.labels.append(params[0])
            return ok(None)
        if method == "label.set_torrent":
            self.torrents[params[0]]["label"] = params[1]
            return ok(None)
        if method in ("core.pause_torrent", "core.resume_torrent"):
            if params[0] not in self.torrents:
                return err("Torrent not found")
            self.torrents[params[0]]["state"] = "Paused" if method == "core.pause_torrent" else "Downloading"
            return ok(None)
        if method == "core.remove_torrent":
            if params[0] not in self.torrents:
                return err("Torrent not found")
            t = self.torrents.pop(params[0])
            self.removed.append((params[0], params[1], t["name"]))
            return ok(True)
        if method == "core.get_torrents_status":
            ids = params[0]["id"]
            return ok({h: self.torrents[h] for h in ids if h in self.torrents})
        return err(f"Unknown method {method}", code=2)


# ---- Komga ---------------------------------------------------------------------

class FakeKomga:
    def __init__(self, api_key="KOMGAKEY", libraries=(("lib1", "Manga", "/media/HDD-Storage/Manga"),)):
        self.api_key = api_key
        self.libraries = [{"id": i, "name": n, "root": r} for i, n, r in libraries]
        self.series: list[dict] = []
        self.pending: list[tuple[int, dict]] = []  # (listes avant apparition, série)
        self.scans: list[str] = []
        self.trash_emptied: list[str] = []
        self.patches: list[tuple[str, dict]] = []
        self.deleted_files: list[str] = []
        self.read_only = False
        self.lists = 0

    def add_series(self, name, id_="ks1", library="lib1", title=None, after_lists=0, url=None):
        s = {"id": id_, "name": name, "libraryId": library, "url": url or "",
             "metadata": {"title": title or name, "alternateTitles": []}}
        if after_lists:
            self.pending.append((after_lists, s))
        else:
            self.series.append(s)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.headers.get("x-api-key") != self.api_key:
            return httpx.Response(401)
        path = request.url.path
        if path == "/api/v1/libraries":
            return httpx.Response(200, json=self.libraries)
        if path.endswith("/scan"):
            self.scans.append(path.split("/")[-2])
            return httpx.Response(202)
        if path.endswith("/empty-trash"):
            lib = path.split("/")[-2]
            self.trash_emptied.append(lib)
            self.series = [s for s in self.series if not (s["libraryId"] == lib and s.get("deleted"))]
            return httpx.Response(204)
        if path.startswith("/api/v1/series/") and path != "/api/v1/series/list":
            sid = path.split("/")[4]
            s = next((x for x in self.series if x["id"] == sid), None)
            if s is None:
                return httpx.Response(404)
            if request.method == "GET":
                return httpx.Response(200, json=s)
            if request.method == "PATCH" and path.endswith("/metadata"):
                if self.read_only:
                    return httpx.Response(403)
                s["metadata"].update(json.loads(request.content))
                self.patches.append((sid, json.loads(request.content)))
                return httpx.Response(204)
            if request.method == "DELETE" and path.endswith("/file"):
                self.series.remove(s)
                self.deleted_files.append(sid)
                return httpx.Response(204)
        if path == "/api/v1/series/list":
            self.lists += 1
            remaining = []
            for n, s in self.pending:
                if n <= 1:
                    self.series.append(s)
                else:
                    remaining.append((n - 1, s))
            self.pending = remaining
            body = json.loads(request.content or b"{}")
            lib = ((body.get("condition") or {}).get("libraryId") or {}).get("value")
            content = [s for s in self.series if not lib or s["libraryId"] == lib]
            return httpx.Response(200, json={"content": content, "totalElements": len(content)})
        return httpx.Response(404)
