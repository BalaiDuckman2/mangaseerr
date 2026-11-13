"""Flux de bout en bout via l'API (MangaDex, Jackett, Deluge, Komga simulés)."""
import httpx

from app.services import komga_sync

from . import fakes


async def search_torrents(client, q=None, **params):
    if q:
        params["q"] = q
    r = await client.get(f"/api/series/{fakes.SERIES_ID}/torrents", params=params)
    assert r.status_code == 200, r.text
    return r.json()


async def test_full_manual_flow(client, mock, deluge, komga):
    """recherche → torrents → envoi → terminé → scan Komga → disponible + lien."""
    fakes.mock_mangadex(mock)
    torrent, ih = fakes.make_torrent()
    fakes.mock_jackett(mock, fakes.item("One Piece T01-T20 FR CBZ", seeders=12, link=fakes.jackett_link(1)))
    mock.get(fakes.jackett_link(1)).mock(return_value=httpx.Response(200, content=torrent))
    # 0. Réglages : le dossier racine par défaut est associé à la bibliothèque Komga
    root = (await client.get("/api/roots")).json()[0]
    assert (await client.patch(f"/api/roots/{root['id']}", json={"komga_library_id": "lib1"})).status_code == 200

    # 1. recherche MangaDex
    r = await client.get("/api/search", params={"q": "one piece"})
    assert r.status_code == 200
    item = r.json()["items"][0]
    assert item["display_title"] == "One Piece (FR)" and item["state"] is None
    assert item["cover_url"] == f"/api/covers/{fakes.SERIES_ID}/cover-abc.jpg"

    # 2. torrents (recherche avec le titre FR) — le lien Jackett n'est jamais exposé
    data = await search_torrents(client)
    assert data["query"] == "One Piece (FR)"
    assert "SECRETKEY" not in str(data) and "link" not in data["results"][0]
    token = data["results"][0]["token"]

    # 3. envoi manuel dans le dossier racine par défaut
    r = await client.post("/api/requests", json={"token": token})
    assert r.status_code == 201, r.text
    assert r.json()["destination"] == "/media/HDD-Storage/Manga/One Piece (FR)"
    assert deluge.torrents[ih]["save_path"] == "/media/HDD-Storage/Manga/One Piece (FR)"
    assert deluge.torrents[ih]["label"] == "mangaseerr"

    # 4. progression
    reqs = (await client.get("/api/requests")).json()
    active = reqs["active"][0]
    assert active["live_state"] == "downloading" and active["progress"] == 12.5 and active["source"] == "manual"

    # 5. fin du téléchargement → la tâche de fond déclenche le scan
    deluge.finish(ih)
    komga.add_series("One Piece (FR)", id_="ks42", after_lists=2)  # visible seulement au 2e listage
    ctx = client.ctx
    await komga_sync.tick(ctx)  # completed + scan
    assert komga.scans == ["lib1"]
    await komga_sync.tick(ctx)  # 1re vérification : pas encore visible
    row = await ctx.db.get_request(active["id"])
    assert row["status"] == "scanning" and row["scan_checks"] == 1
    await komga_sync.tick(ctx)  # 2e vérification : trouvée
    await komga_sync.tick(ctx)  # pas de second scan
    assert komga.scans == ["lib1"]

    reqs = (await client.get("/api/requests")).json()
    active = reqs["active"][0]
    assert active["status"] == "available" and active["live_state"] == "available"
    assert active["komga_url"] == f"{fakes.KOMGA_PUBLIC}/series/ks42"

    # 6. la fiche et la découverte montrent « dans Komga »
    r = await client.get(f"/api/series/{fakes.SERIES_ID}")
    assert r.json()["state"] == "in_komga" and r.json()["komga_url"].endswith("/series/ks42")


async def test_best_button_accepted(client, mock, deluge, komga):
    fakes.mock_mangadex(mock)
    torrent, ih = fakes.make_torrent("Naruto")
    fakes.mock_jackett(
        mock,
        fakes.item("One Piece ENG CBZ", seeders=900, indexer=("nyaa", "Nyaa"), link=fakes.jackett_link(9)),
        fakes.item("One Piece Intégrale", seeders=3, link=fakes.jackett_link(2)),
        fakes.item("One Piece T05 FR", seeders=50, link=fakes.jackett_link(3)),
    )
    mock.get(fakes.jackett_link(2)).mock(return_value=httpx.Response(200, content=torrent))
    data = await search_torrents(client)
    assert data["hidden"] == 1  # le résultat anglais est masqué par défaut
    assert data["best"]["title"] == "One Piece Intégrale"
    r = await client.post("/api/requests", json={"token": data["best"]["token"], "mode": "best"})
    assert r.status_code == 201, r.text
    assert ih in deluge.torrents


async def test_best_button_refused_below_threshold(client, mock, deluge):
    fakes.mock_mangadex(mock)
    fakes.mock_jackett(
        mock,
        fakes.item("One Piece T05 FR", seeders=50, link=fakes.jackett_link(3)),  # ni format ni pack
        fakes.item("One Piece FR CBZ", seeders=1, link=fakes.jackett_link(4)),  # trop peu de seeders
    )
    data = await search_torrents(client)
    assert data["best"] is None
    assert data["best_reason"].startswith("Meilleur résultat VF non fiable")
    # même en forçant un token, le serveur refuse le mode « best »
    r = await client.post("/api/requests", json={"token": data["results"][0]["token"], "mode": "best"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "NO_TRUSTED_RESULT"
    assert deluge.torrents == {}


async def test_show_other_languages(client, mock):
    fakes.mock_mangadex(mock)
    fakes.mock_jackett(mock, fakes.item("One Piece ENG CBZ", indexer=("nyaa", "Nyaa")))
    assert (await search_torrents(client))["results"] == []
    data = await search_torrents(client, all_languages="true")
    assert len(data["results"]) == 1 and data["results"][0]["vf"] is False


async def test_custom_query(client, mock):
    fakes.mock_mangadex(mock)
    route = fakes.mock_jackett(mock)
    data = await search_torrents(client, q="One Piece Intégrale")
    assert data["query"] == "One Piece Intégrale"
    assert route.calls.last.request.url.params["q"] == "One Piece Intégrale"


async def test_magnet_redirect(client, mock, deluge):
    fakes.mock_mangadex(mock)
    magnet = "magnet:?xt=urn:btih:" + "c" * 40 + "&dn=OP"
    fakes.mock_jackett(mock, fakes.item("One Piece T01-T10 FR CBZ", link=fakes.jackett_link(5)))
    mock.get(fakes.jackett_link(5)).mock(return_value=httpx.Response(302, headers={"Location": magnet}))
    token = (await search_torrents(client))["results"][0]["token"]
    r = await client.post("/api/requests", json={"token": token})
    assert r.status_code == 201, r.text
    assert "c" * 40 in deluge.torrents
    assert "core.add_torrent_magnet" in deluge.calls


async def test_magnet_only_result(client, mock, deluge):
    fakes.mock_mangadex(mock)
    magnet = "magnet:?xt=urn:btih:" + "d" * 40
    fakes.mock_jackett(mock, fakes.item("One Piece T01-T10 FR CBZ", magnet=magnet))
    token = (await search_torrents(client))["results"][0]["token"]
    assert (await client.post("/api/requests", json={"token": token})).status_code == 201
    assert "d" * 40 in deluge.torrents


async def test_expired_token(client, mock):
    r = await client.post("/api/requests", json={"token": "nope"})
    assert r.status_code == 410
    assert r.json()["error"]["message"].startswith("Les résultats de recherche ont expiré")


async def test_duplicates_refused(client, mock, deluge):
    fakes.mock_mangadex(mock)
    torrent, _ = fakes.make_torrent()
    fakes.mock_jackett(
        mock,
        fakes.item("One Piece T01-T20 FR CBZ", link=fakes.jackett_link(1)),
        fakes.item("One Piece T21-T40 FR CBZ", link=fakes.jackett_link(2)),
    )
    mock.get(fakes.jackett_link(1)).mock(return_value=httpx.Response(200, content=torrent))
    data = await search_torrents(client)
    assert (await client.post("/api/requests", json={"token": data["results"][0]["token"]})).status_code == 201
    # même série : refus
    r = await client.post("/api/requests", json={"token": data["results"][1]["token"]})
    assert r.status_code == 409 and r.json()["error"]["code"] == "ALREADY_REQUESTED"
    # même infohash depuis une autre série : refus aussi
    other = fakes.manga(id_=fakes.OTHER_ID, title="Other", fr=None)
    fakes.mock_mangadex(mock, fakes.manga(), other)
    r = await client.get(f"/api/series/{fakes.OTHER_ID}/torrents")
    tok = [x for x in r.json()["results"] if x["title"] == "One Piece T01-T20 FR CBZ"][0]["token"]
    r = await client.post("/api/requests", json={"token": tok})
    assert r.status_code == 409 and r.json()["error"]["code"] == "ALREADY_REQUESTED"
    assert len(deluge.torrents) == 1


async def test_choose_root_folder_and_remove(client, mock, deluge):
    fakes.mock_mangadex(mock)
    torrent, ih = fakes.make_torrent()
    fakes.mock_jackett(mock, fakes.item("One Piece T01-T20 FR CBZ", link=fakes.jackett_link(1)))
    mock.get(fakes.jackett_link(1)).mock(return_value=httpx.Response(200, content=torrent))
    root = (await client.post("/api/roots", json={"path": "/media/HDD-Storage/Shonen/"})).json()
    assert root["path"] == "/media/HDD-Storage/Shonen" and root["is_default"] == 0
    token = (await search_torrents(client))["results"][0]["token"]
    r = await client.post("/api/requests", json={"token": token, "root_folder_id": root["id"]})
    assert r.json()["destination"] == "/media/HDD-Storage/Shonen/One Piece (FR)"
    # dossier utilisé : suppression refusée
    assert (await client.delete(f"/api/roots/{root['id']}")).status_code == 409
    # retirer la demande ne touche pas Deluge
    assert (await client.delete(f"/api/requests/{r.json()['id']}")).status_code == 204
    assert ih in deluge.torrents
    assert (await client.delete(f"/api/roots/{root['id']}")).status_code == 204


async def test_missing_in_deluge(client, mock, deluge, komga):
    fakes.mock_mangadex(mock)
    torrent, ih = fakes.make_torrent()
    fakes.mock_jackett(mock, fakes.item("One Piece T01-T20 FR CBZ", link=fakes.jackett_link(1)))
    mock.get(fakes.jackett_link(1)).mock(return_value=httpx.Response(200, content=torrent))
    token = (await search_torrents(client))["results"][0]["token"]
    await client.post("/api/requests", json={"token": token})
    del deluge.torrents[ih]
    active = (await client.get("/api/requests")).json()["active"][0]
    assert active["live_state"] == "missing" and active["live_label"] == "Introuvable dans Deluge"
    assert active["progress"] is None  # jamais un faux 0 %
    # l'affiche de la série porte un bandeau d'erreur, pas « Téléchargement »
    item = (await client.get("/api/search", params={"q": "one"})).json()["items"][0]
    assert item["state"] == "missing"


async def test_discover_marks_states(client, mock, komga):
    fakes.mock_mangadex(mock)
    komga.add_series("One Piece (FR)", id_="ks1")
    r = await client.get("/api/discover/popular")
    assert r.status_code == 200
    item = r.json()["items"][0]
    assert item["state"] == "in_komga" and item["komga_url"] == f"{fakes.KOMGA_PUBLIC}/series/ks1"
    params = dict(mock.calls[0].request.url.params.multi_items())
    url = str(mock.calls[0].request.url)
    assert "pornographic" not in url and "erotica" not in url
    assert mock.calls[0].request.url.params.get_list("contentRating[]") == ["safe", "suggestive"]
    assert params["order[followedCount]"] == "desc"


async def test_cover_proxy_cached(client, mock, tmp_path):
    route = mock.get(f"{fakes.UPLOADS}/covers/{fakes.SERIES_ID}/cover-abc.jpg.512.jpg").mock(
        return_value=httpx.Response(200, content=b"JPEG")
    )
    for _ in range(2):
        r = await client.get(f"/api/covers/{fakes.SERIES_ID}/cover-abc.jpg")
        assert r.status_code == 200 and r.content == b"JPEG"
    assert route.call_count == 1
    assert (await client.get(f"/api/covers/{fakes.SERIES_ID}/..%2F..%2Fetc.jpg")).status_code == 404


async def test_mangadex_rate_limited(client, mock):
    mock.get(f"{fakes.MD}/manga").mock(return_value=httpx.Response(429, headers={"X-RateLimit-Retry-After": "0"}))
    r = await client.get("/api/search", params={"q": "x"})
    assert r.status_code == 503 and r.json()["error"]["code"] == "MANGADEX_RATE_LIMITED"
