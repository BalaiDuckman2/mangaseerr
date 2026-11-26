"""Faux services (IGDB, Jackett, Deluge) pour respx."""
from __future__ import annotations

import base64
import hashlib
import json
from xml.sax.saxutils import escape

import httpx

IGDB = "http://igdb.test/v4"
IMAGES = "http://images.test/upload"
TOKEN = "http://twitch.test/oauth2/token"
JACKETT = "http://jackett.test"
DELUGE = "http://deluge.test"
TORZNAB = f"{JACKETT}/api/v2.0/indexers/all/results/torznab/api"
GAME_ID = 1029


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


def make_pack(name: str, files: list[tuple[str, int]]) -> tuple[bytes, str]:
    """Torrent multi-fichiers ; chemins « dossier/fichier » relatifs à la racine du pack."""
    info = {"name": name, "piece length": 16384, "pieces": b"\x00" * 20,
            "files": [{"length": size, "path": path.split("/")} for path, size in files]}
    data = bencode({"announce": "http://tracker.test/announce", "info": info})
    return data, hashlib.sha1(bencode(info)).hexdigest()


def make_torrent(name: str = "Legend of Zelda Ocarina of Time (USA) N64") -> tuple[bytes, str]:
    info = {"name": name, "piece length": 16384, "pieces": b"\x00" * 20, "length": 1234}
    data = bencode({"announce": "http://tracker.test/announce", "info": info})
    return data, hashlib.sha1(bencode(info)).hexdigest()


# ---- IGDB ----------------------------------------------------------------------

def game(id_=GAME_ID, name="The Legend of Zelda: Ocarina of Time", platforms=(4, 37), **extra):
    return {
        "id": id_, "name": name, "first_release_date": 911606400, "cover": {"id": 1, "image_id": "co3nnx"},
        "platforms": list(platforms), "total_rating": 95.4, "total_rating_count": 2500,
        "summary": "Link part sauver Hyrule.", "genres": [{"id": 31, "name": "Adventure"}],
        "alternative_names": [{"name": "Zelda 64", "comment": "Abbreviation"},
                              {"name": "La Légende de Zelda : Ocarina of Time", "comment": "French title"}],
        "involved_companies": [{"company": {"name": "Nintendo EAD"}, "developer": True, "publisher": False},
                               {"company": {"name": "Nintendo"}, "developer": False, "publisher": True}],
        "screenshots": [{"image_id": "sc1"}], "artworks": [{"image_id": "ar1"}],
        "url": "https://www.igdb.com/games/the-legend-of-zelda-ocarina-of-time",
        "similar_games": [{"id": 1030, "name": "Majora's Mask", "platforms": [4], "cover": {"image_id": "co2"}}],
        **extra,
    }


class FakeIGDB:
    def __init__(self, *games, client_id="CID", secret="SECRET"):
        self.games = list(games) or [game()]
        self.client_id = client_id
        self.secret = secret
        self.bodies: list[str] = []
        self.tokens = 0

    def token(self, request: httpx.Request) -> httpx.Response:
        p = request.url.params
        if p.get("client_id") != self.client_id or p.get("client_secret") != self.secret:
            return httpx.Response(403, json={"status": 403, "message": "invalid client secret"})
        self.tokens += 1
        return httpx.Response(200, json={"access_token": f"tok{self.tokens}", "expires_in": 5_000_000})

    def api(self, request: httpx.Request) -> httpx.Response:
        if request.headers.get("client-id") != self.client_id or not request.headers.get("authorization", "").startswith("Bearer tok"):
            return httpx.Response(401)
        body = request.content.decode()
        self.bodies.append(body)
        if "where id = " in body:
            wanted = int(body.split("where id = ")[1].split(";")[0])
            return httpx.Response(200, json=[g for g in self.games if g["id"] == wanted])
        return httpx.Response(200, json=self.games)

    def image(self, request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"\xff\xd8JPEG")


def mock_igdb(mock, *games) -> FakeIGDB:
    fake = FakeIGDB(*games)
    mock.post(TOKEN).mock(side_effect=fake.token)
    mock.route(host="igdb.test").mock(side_effect=fake.api)
    mock.route(host="images.test").mock(side_effect=fake.image)
    return fake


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
        self.options: dict[str, dict] = {}
        self.renamed: dict[str, dict[int, str]] = {}
        self.file_progress: dict[str, list[float]] = {}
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
            self.options[ih] = dict(opts)
            self.renamed.setdefault(ih, {})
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
            if params[1] == ["file_progress"]:
                return ok({h: {"file_progress": self.file_progress.get(h, [])} for h in ids if h in self.torrents})
            return ok({h: self.torrents[h] for h in ids if h in self.torrents})
        if method == "core.get_torrent_status":
            return ok({"file_priorities": self.options.get(params[0], {}).get("file_priorities", [])})
        if method == "core.set_torrent_options":
            for h in params[0]:
                self.options[h].update(params[1])
            return ok(None)
        if method == "core.rename_files":
            for i, path in params[1]:
                self.renamed[params[0]][i] = path
            return ok(None)
        return err(f"Unknown method {method}", code=2)
