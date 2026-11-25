"""Relance nocturne, erreurs Deluge/Jackett, Komga, config, statut."""
import httpx
import pytest

from app.config import ConfigError, load_settings
from app.services import komga_sync, watchlist

from . import fakes


async def put_waiting(client):
    r = await client.post("/api/watchlist", json={"mangadex_id": fakes.SERIES_ID})
    assert r.status_code == 201, r.text
    return r.json()["id"]


# ---- relance nocturne ------------------------------------------------------------

async def test_nightly_sends_trusted_result(client, mock, deluge):
    fakes.mock_mangadex(mock)
    torrent, ih = fakes.make_torrent()
    req_id = await put_waiting(client)
    route = fakes.mock_jackett(mock, fakes.item("One Piece T01-T20 FR CBZ", seeders=5, link=fakes.jackett_link(1)))
    mock.get(fakes.jackett_link(1)).mock(return_value=httpx.Response(200, content=torrent))

    assert await watchlist.run_all(client.ctx) == 1
    asked = {c.request.url.params["q"] for c in route.calls if c.request.url.params.get("t") == "search"}
    assert asked == {"One Piece (FR)", "One Piece FR", "One Piece"}
    row = await client.ctx.db.get_request(req_id)
    assert row["status"] == "sent" and row["source"] == "auto" and row["infohash"] == ih
    assert row["last_search_result"].startswith("Envoyé")
    active = (await client.get("/api/requests")).json()["active"][0]
    assert active["source"] == "auto"


async def test_nightly_no_trusted_result_stays_waiting(client, mock, deluge):
    fakes.mock_mangadex(mock)
    req_id = await put_waiting(client)
    fakes.mock_jackett(mock, fakes.item("One Piece 1080p VOSTFR", seeders=200), fakes.item("One Piece FR", seeders=1))
    assert await watchlist.run_all(client.ctx) == 0
    row = await client.ctx.db.get_request(req_id)
    assert row["status"] == "waiting" and row["last_search_at"]
    assert "aucun fiable" in row["last_search_result"]
    assert deluge.torrents == {}
    data = (await client.get("/api/requests")).json()
    assert data["active"] == [] and data["waiting"][0]["id"] == req_id


async def test_retry_now_button(client, mock, deluge):
    fakes.mock_mangadex(mock)
    req_id = await put_waiting(client)
    fakes.mock_jackett(mock)
    r = await client.post(f"/api/watchlist/{req_id}/retry")
    assert r.status_code == 200 and r.json()["status"] == "waiting"
    assert r.json()["last_search_result"].startswith("0 résultat")


async def test_waiting_series_can_still_be_sent_manually(client, mock, deluge):
    fakes.mock_mangadex(mock)
    torrent, _ = fakes.make_torrent()
    req_id = await put_waiting(client)
    assert (await client.post("/api/watchlist", json={"mangadex_id": fakes.SERIES_ID})).status_code == 409
    fakes.mock_jackett(mock, fakes.item("One Piece T05 FR", link=fakes.jackett_link(1)))
    mock.get(fakes.jackett_link(1)).mock(return_value=httpx.Response(200, content=torrent))
    token = (await client.get(f"/api/series/{fakes.SERIES_ID}/torrents")).json()["results"][0]["token"]
    r = await client.post("/api/requests", json={"token": token})
    assert r.status_code == 201 and r.json()["id"] == req_id


# ---- Deluge ----------------------------------------------------------------------

async def send_one(client, mock, title="One Piece T01-T20 FR CBZ"):
    fakes.mock_mangadex(mock)
    torrent, ih = fakes.make_torrent(title)
    fakes.mock_jackett(mock, fakes.item(title, link=fakes.jackett_link(1)))
    mock.get(fakes.jackett_link(1)).mock(return_value=httpx.Response(200, content=torrent))
    token = (await client.get(f"/api/series/{fakes.SERIES_ID}/torrents")).json()["results"][0]["token"]
    return await client.post("/api/requests", json={"token": token}), ih


async def test_deluge_without_daemon_connects(client, mock, deluge):
    deluge.connected = False
    r, ih = await send_one(client, mock)
    assert r.status_code == 201
    assert "web.get_hosts" in deluge.calls and "web.connect" in deluge.calls


async def test_deluge_no_daemon_available(client, mock, deluge):
    deluge.connected = False
    deluge.connectable = False
    r, _ = await send_one(client, mock)
    assert r.status_code == 502 and r.json()["error"]["code"] == "DELUGE_NO_DAEMON"
    assert (await client.get("/api/requests")).json()["active"] == []


async def test_deluge_no_hosts(client, mock, deluge):
    deluge.connected = False
    deluge.hosts = []
    r, _ = await send_one(client, mock)
    assert r.json()["error"]["code"] == "DELUGE_NO_DAEMON"


async def test_deluge_session_expired_relogin(client, mock, deluge):
    r, ih = await send_one(client, mock)
    assert r.status_code == 201
    logins = deluge.calls.count("auth.login")
    deluge.expire_sessions()
    active = (await client.get("/api/requests")).json()
    assert active["deluge_error"] is None and active["active"][0]["live_state"] == "downloading"
    assert deluge.calls.count("auth.login") == logins + 1


async def test_deluge_bad_password(client, mock, deluge):
    deluge.password = "autre"
    r, _ = await send_one(client, mock)
    assert r.status_code == 502
    assert r.json()["error"]["message"].startswith("Mot de passe Deluge refusé")


async def test_deluge_unreachable(client, mock):
    mock.post(f"{fakes.DELUGE}/json").mock(side_effect=httpx.ConnectError("refused"))
    r, _ = await send_one(client, mock)
    assert r.json()["error"]["code"] == "DELUGE_UNREACHABLE"


async def test_label_plugin_disabled_is_ignored(client, mock, deluge, caplog):
    deluge.plugins = []
    r, ih = await send_one(client, mock)
    assert r.status_code == 201 and deluge.torrents[ih]["label"] is None
    assert "Plugin Label désactivé" in caplog.text


# ---- Jackett ---------------------------------------------------------------------

async def test_jackett_bad_key(make_client, mock):
    client = await make_client(jackett_api_key="WRONG")
    fakes.mock_mangadex(mock)
    fakes.mock_jackett(mock)
    r = await client.get(f"/api/series/{fakes.SERIES_ID}/torrents")
    assert r.status_code == 502 and r.json()["error"]["code"] == "JACKETT_BAD_KEY"
    status = (await client.get("/api/status")).json()
    assert status["services"]["jackett"]["code"] == "JACKETT_BAD_KEY"


async def test_jackett_unreachable_and_no_key_leak(client, mock, caplog):
    fakes.mock_mangadex(mock)
    mock.get(fakes.TORZNAB).mock(side_effect=httpx.ConnectError("refused"))
    r = await client.get(f"/api/series/{fakes.SERIES_ID}/torrents")
    assert r.json()["error"]["code"] == "JACKETT_UNREACHABLE"
    assert "SECRETKEY" not in caplog.text


async def test_jackett_no_indexer_status(client, mock, deluge, komga):
    fakes.mock_mangadex(mock)
    fakes.mock_jackett(mock, indexers=())
    status = (await client.get("/api/status")).json()
    assert status["services"]["jackett"]["code"] == "JACKETT_NO_INDEXER"
    assert status["services"]["deluge"]["ok"] and status["services"]["mangadex"]["ok"]
    assert status["services"]["komga"]["ok"] and status["ok"] is False


# ---- Komga -----------------------------------------------------------------------

async def test_komga_disabled(make_client, mock, deluge):
    client = await make_client(komga_url="", komga_api_key="")
    r, ih = await send_one(client, mock)
    deluge.finish(ih)
    await komga_sync.tick(client.ctx)
    row = (await client.get("/api/requests")).json()["active"][0]
    assert row["status"] == "completed" and row["komga_error"] is None and row["can_scan"] is False
    status = (await client.get("/api/status")).json()
    assert status["services"]["komga"] == {"ok": True, "disabled": True, "detail": "Non configuré"}
    assert (await client.get("/api/komga/libraries")).json()["enabled"] is False
    assert (await client.post(f"/api/requests/{row['id']}/scan")).json()["error"]["code"] == "KOMGA_DISABLED"
    assert not [c for c in mock.calls if c.request.url.host == "komga.test"]


async def test_komga_bad_key(make_client, mock, deluge, komga):
    client = await make_client(komga_api_key="WRONG")
    fakes.mock_mangadex(mock)
    fakes.mock_anilist(mock)
    status = (await client.get("/api/status")).json()
    assert status["services"]["komga"]["code"] == "KOMGA_BAD_KEY"
    # la découverte ne casse pas si Komga refuse
    assert (await client.get("/api/discover/popular")).status_code == 200


async def test_komga_root_without_library(client, mock, deluge, komga):
    r, ih = await send_one(client, mock)
    deluge.finish(ih)
    await komga_sync.tick(client.ctx)
    row = (await client.get("/api/requests")).json()["active"][0]
    assert row["status"] == "completed" and row["komga_error_code"] == "KOMGA_NO_LIBRARY"
    assert komga.scans == []
    r = await client.post(f"/api/requests/{row['id']}/scan")
    assert r.status_code == 409 and "associé à aucune bibliothèque" in r.json()["error"]["message"]


async def associate(client, library="lib1"):
    root = (await client.get("/api/roots")).json()[0]
    r = await client.patch(f"/api/roots/{root['id']}", json={"komga_library_id": library})
    assert r.status_code == 200, r.text


async def test_komga_series_not_found_after_retries(client, mock, deluge, komga):
    await associate(client)
    r, ih = await send_one(client, mock)
    deluge.finish(ih)
    for _ in range(1 + client.ctx.settings.komga_max_checks):
        await komga_sync.tick(client.ctx)
    row = (await client.get("/api/requests")).json()["active"][0]
    assert row["status"] == "completed" and row["komga_error_code"] == "KOMGA_SERIES_NOT_FOUND"
    assert komga.scans == ["lib1"]
    # « Scanner maintenant » relance, puis la série apparaît (par titre normalisé)
    komga.add_series("one piece fr", id_="ks9")
    assert (await client.post(f"/api/requests/{row['id']}/scan")).status_code == 200
    await komga_sync.tick(client.ctx)
    row = (await client.get("/api/requests")).json()["active"][0]
    assert row["status"] == "available" and row["komga_url"].endswith("/series/ks9")
    assert komga.scans == ["lib1", "lib1"]


async def test_komga_series_found_in_torrent_subfolder(client, mock, deluge, komga):
    """Torrent à plusieurs fichiers : Deluge crée son propre sous-dossier et Komga
    nomme la série d'après lui. On la retrouve par son chemin, pas par son nom."""
    await associate(client)
    r, ih = await send_one(client, mock)
    assert deluge.torrents[ih]["move_completed"] is False
    deluge.finish(ih)
    komga.add_series("Autre série", id_="ks0", url="/data/manga/Autre série")
    komga.add_series("[Team] One Piece T01-T20 FR CBZ", id_="ks7",
                     url="/data/manga/One Piece (FR)/[Team] One Piece T01-T20 FR CBZ")
    await komga_sync.tick(client.ctx)  # scan
    await komga_sync.tick(client.ctx)  # vérification
    row = (await client.get("/api/requests")).json()["active"][0]
    assert row["status"] == "available" and row["komga_url"].endswith("/series/ks7")


def test_find_in_by_path_variants():
    row = {"folder_name": "Re - Zero", "title": "Re:Zero", "title_main": None, "title_fr": None}
    vol = {"id": "v", "name": "Vol 01", "title": "Vol 01", "alt_titles": [],
           "url": "file:/data/manga/Re%20-%20Zero/Pack/Vol%2001"}
    pack = {"id": "p", "name": "Pack", "title": "Pack", "alt_titles": [],
            "url": "D:\\Manga\\Re - Zero\\Pack"}
    other = {"id": "o", "name": "Re - Zero Ex", "title": "x", "alt_titles": [], "url": "/data/manga/Re - Zero Ex"}
    assert komga_sync.find_in([other, vol, pack], row)["id"] == "p"  # le plus proche du dossier
    assert komga_sync.find_in([other, vol], row)["id"] == "v"
    assert komga_sync.find_in([other], row) is None
    assert komga_sync.find_in([dict(pack, deleted=True)], row) is None


async def test_not_found_rechecked_without_new_scan(client, mock, deluge, komga, monkeypatch):
    """Les demandes déjà en erreur sont retrouvées toutes seules (ex. après la mise à jour)."""
    await associate(client)
    r, ih = await send_one(client, mock)
    deluge.finish(ih)
    for _ in range(1 + client.ctx.settings.komga_max_checks):
        await komga_sync.tick(client.ctx)
    row = (await client.get("/api/requests")).json()["active"][0]
    assert row["komga_error_code"] == "KOMGA_SERIES_NOT_FOUND"
    komga.add_series("Pack", id_="ks5", url="/manga/One Piece (FR)/Pack")
    monkeypatch.setattr(komga_sync, "_last_retry", float("-inf"))
    await komga_sync.tick(client.ctx)
    row = (await client.get("/api/requests")).json()["active"][0]
    assert row["status"] == "available" and row["komga_url"].endswith("/series/ks5")
    assert komga.scans == ["lib1"]


def _s(id_, url, name=None, title=None):
    name = name or url.rsplit("/", 1)[-1]
    return {"id": id_, "name": name, "title": title or name, "alt_titles": [], "url": url}


def test_find_in_ignores_library_root_segments():
    """Une série intitulée « Manga » ne doit pas « trouver » toute la bibliothèque /data/Manga."""
    row = {"folder_name": "Manga", "title": "Manga", "title_main": None, "title_fr": None}
    other = _s("o", "/data/Manga/One Piece")
    assert komga_sync.find_in([other], row, library_root="/data/Manga", allow_fallback=False) is None
    mine = _s("m", "/data/Manga/Manga/[Team] Manga T01")
    assert komga_sync.find_in([other, mine], row, library_root="file:/data/manga")["id"] == "m"


def test_find_in_prefers_torrent_of_the_request():
    """Un torrent remplacé a laissé ses fichiers à côté : la série du torrent actuel gagne."""
    row = {"folder_name": "One Piece", "title": "One Piece", "title_main": None, "title_fr": None,
           "content_name": "[B] One Piece T01-T10"}
    old = _s("old", "/m/One Piece/[A] One Piece T01-T10")
    new = _s("new", "/m/One Piece/[B] One Piece T01-T10")
    assert komga_sync.find_in([old, new], row, library_root="/m")["id"] == "new"


def test_find_in_waits_before_title_fallback():
    """Une ancienne série du même titre, rangée ailleurs, n'est pas prise pendant le scan."""
    row = {"folder_name": "One Piece (FR)", "title": "One Piece (FR)", "title_main": "One Piece", "title_fr": None}
    old = _s("old", "/m/Ancien/One Piece", name="One Piece")
    assert komga_sync.find_in([old], row, library_root="/m", allow_fallback=False) is None
    assert komga_sync.find_in([old], row, library_root="/m", allow_fallback=True)["id"] == "old"


async def test_komga_old_series_with_same_title_not_taken_too_early(client, mock, deluge, komga):
    await associate(client)
    r, ih = await send_one(client, mock)
    deluge.finish(ih)
    komga.add_series("One Piece (FR)", id_="old", url="/media/HDD-Storage/Manga/Ancien/OP")
    await komga_sync.tick(client.ctx)  # scan
    await komga_sync.tick(client.ctx)  # 1re vérification : le scan n'a pas encore vu nos fichiers
    row = await client.ctx.db.get_request(r.json()["id"])
    assert row["status"] == "scanning"
    komga.add_series("[Team] One Piece T01-T20", id_="new",
                     url="/media/HDD-Storage/Manga/One Piece (FR)/[Team] One Piece T01-T20")
    await komga_sync.tick(client.ctx)
    row = await client.ctx.db.get_request(r.json()["id"])
    assert row["status"] == "available" and row["komga_series_id"] == "new"
    assert row["content_name"] == f"t-{ih[:6]}"  # nom du torrent donné par Deluge


async def test_nightly_rescans_series_not_found(client, mock, deluge, komga):
    await associate(client)
    r, ih = await send_one(client, mock)
    deluge.finish(ih)
    for _ in range(1 + client.ctx.settings.komga_max_checks):
        await komga_sync.tick(client.ctx)
    assert (await client.ctx.db.get_request(r.json()["id"]))["komga_error"] == "KOMGA_SERIES_NOT_FOUND"
    await watchlist.run_all(client.ctx)
    row = await client.ctx.db.get_request(r.json()["id"])
    assert row["status"] == "scanning" and row["scan_checks"] == 0 and row["komga_error"] is None
    assert komga.scans == ["lib1", "lib1"]
    komga.add_series("x", id_="ks5", url="/media/HDD-Storage/Manga/One Piece (FR)/x")
    await komga_sync.tick(client.ctx)
    assert (await client.ctx.db.get_request(r.json()["id"]))["status"] == "available"


async def test_series_in_torrent_subfolder_marked_in_komga(client, mock, komga):
    """Retirée de la liste des demandes, une série rangée dans <dossier>/<torrent> reste « dans Komga »."""
    fakes.mock_mangadex(mock)
    komga.add_series("[Team] OP T01-T20 FR CBZ", id_="ks8",
                     url="/media/HDD-Storage/Manga/One Piece/[Team] OP T01-T20 FR CBZ")
    item = (await client.get("/api/search", params={"q": "one"})).json()["items"][0]
    assert item["state"] == "in_komga" and item["komga_url"].endswith("/series/ks8")


async def test_komga_library_suggestions(client, mock, komga):
    data = (await client.get("/api/komga/libraries")).json()
    root = (await client.get("/api/roots")).json()[0]
    assert data["suggestions"][str(root["id"])]["exact"] is True
    await associate(client)
    root = (await client.get("/api/roots")).json()[0]
    assert root["komga_library_name"] == "Manga"
    assert (await client.patch(f"/api/roots/{root['id']}", json={"komga_library_id": "nope"})).status_code == 400


async def test_series_already_in_komga_marked_on_search(client, mock, komga):
    fakes.mock_mangadex(mock)
    komga.add_series("One Piece", id_="ks7")  # titre principal
    item = (await client.get("/api/search", params={"q": "one"})).json()["items"][0]
    assert item["state"] == "in_komga" and item["komga_url"] == f"{fakes.KOMGA_PUBLIC}/series/ks7"


# ---- config ----------------------------------------------------------------------

def test_config_missing_vars():
    with pytest.raises(ConfigError) as exc:
        load_settings({"JACKETT_URL": "jackett:9117", "KOMGA_URL": "http://k"})
    msg = str(exc.value)
    for name in ("JACKETT_API_KEY", "DELUGE_URL", "DELUGE_PASSWORD", "DELUGE_DOWNLOAD_DIR", "KOMGA_API_KEY", "http://"):
        assert name in msg


def test_config_ok_and_public_view_hides_secrets():
    s = load_settings({
        "JACKETT_URL": "http://j:9117/", "JACKETT_API_KEY": "k", "DELUGE_URL": "http://d:8112",
        "DELUGE_PASSWORD": "p", "DELUGE_DOWNLOAD_DIR": "/media/Manga/", "JACKETT_FRENCH_INDEXERS": "YggTorrent, sharewood",
        "JACKETT_CATEGORIES": "7000, 7020",
    })
    assert s.jackett_url == "http://j:9117" and s.deluge_download_dir == "/media/Manga"
    assert s.jackett_french_indexers == {"yggtorrent", "sharewood"} and s.jackett_categories == ("7000", "7020")
    assert not s.komga_enabled
    view = s.public_view()
    assert "k" != view["JACKETT_API_KEY"] and "p" != view["DELUGE_PASSWORD"]


# ---- requête d'une série en attente -------------------------------------------------

async def test_watchlist_query_can_be_edited(client, mock, deluge):
    fakes.mock_mangadex(mock)
    req_id = await put_waiting(client)
    r = await client.patch(f"/api/watchlist/{req_id}", json={"query": "  One Piece Intégrale  "})
    assert r.status_code == 200, r.text
    assert r.json()["search_query"] == "One Piece Intégrale"
    route = fakes.mock_jackett(mock)
    await client.post(f"/api/watchlist/{req_id}/retry")
    asked = {c.request.url.params["q"] for c in route.calls if c.request.url.params.get("t") == "search"}
    assert "One Piece Intégrale" in asked
    r = await client.patch(f"/api/watchlist/{req_id}", json={"query": "   "})
    assert r.status_code == 400 and r.json()["error"]["code"] == "QUERY_EMPTY"
    assert (await client.patch("/api/watchlist/999", json={"query": "x"})).status_code == 404


async def test_watchlist_query_refused_once_sent(client, mock, deluge):
    resp, _ = await send_one(client, mock)
    r = await client.patch(f"/api/watchlist/{resp.json()['id']}", json={"query": "autre"})
    assert r.status_code == 404 and r.json()["error"]["code"] == "REQUEST_NOT_FOUND"
