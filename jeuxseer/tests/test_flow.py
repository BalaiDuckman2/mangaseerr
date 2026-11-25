"""Parcours complet : découverte, fiche, recherche Jackett, envoi Deluge, suivi."""
import httpx

from . import fakes

GOOD = "Legend of Zelda Ocarina of Time (USA) N64"
PC = "The Legend of Zelda Ocarina of Time PC Port Repack"


def setup_jackett(mock, *titles, seeders=10):
    items, hashes = [], {}
    for n, title in enumerate(titles, start=1):
        data, ih = fakes.make_torrent(title)
        link = fakes.jackett_link(n)
        mock.get(link).mock(return_value=httpx.Response(200, content=data))
        items.append(fakes.item(title, seeders=seeders, link=link))
        hashes[title] = ih
    fakes.mock_jackett(mock, *items)
    return hashes


async def test_discover_and_search(client, igdb):
    meta = (await client.get("/api/discover")).json()
    assert {s["key"] for s in meta["sections"]} == {"popular", "top", "recent"}
    assert any(p["key"] == "psx" and p["folder"] == "Ps1" for p in meta["platforms"])

    data = (await client.get("/api/discover/popular")).json()
    item = data["items"][0]
    assert item["title"] == "The Legend of Zelda: Ocarina of Time" and item["year"] == 1998
    assert item["platforms"] == ["n64", "n3ds"] and item["state"] is None
    assert item["cover_url"] == "/api/img/t_cover_big/co3nnx"
    body = igdb.bodies[-1]
    assert "themes != (42)" in body and "platforms = (" in body and "limit 20" in body

    r = await client.get("/api/discover/platform", params={"platform": "ps2"})
    assert r.status_code == 200 and "platforms = (8)" in igdb.bodies[-1]
    r = await client.get("/api/discover/platform", params={"platform": "xbox"})
    assert r.json()["error"]["code"] == "PLATFORM_UNKNOWN"

    r = await client.get("/api/search", params={"q": 'zelda "64'})
    assert r.status_code == 200
    assert any('search "zelda  64"' in b for b in igdb.bodies[-2:])
    assert any('name ~ *"zelda"* & name ~ *"64"*' in b for b in igdb.bodies[-2:])
    assert igdb.tokens == 1  # jeton Twitch réutilisé


async def test_search_partial_title_ranked_by_popularity(client, mock):
    fakes.mock_igdb(
        mock,
        fakes.game(id_=1, name="Zelda Fan Remake", total_rating_count=3),
        fakes.game(id_=2, name="The Legend of Zelda: Breath of the Wild", total_rating_count=4000),
        fakes.game(id_=3, name="Breath of Fire", total_rating_count=300),
    )
    items = (await client.get("/api/search", params={"q": "zelda breath"})).json()["items"]
    assert items[0]["title"] == "The Legend of Zelda: Breath of the Wild"
    items = (await client.get("/api/search", params={"q": "breath of"})).json()["items"]
    assert [i["title"] for i in items][:2] == ["Breath of Fire", "The Legend of Zelda: Breath of the Wild"]


async def test_game_detail(client, igdb):
    g = (await client.get(f"/api/games/{fakes.GAME_ID}")).json()
    assert g["title_fr"] == "La Légende de Zelda : Ocarina of Time"
    assert g["developers"] == ["Nintendo EAD"] and g["publishers"] == ["Nintendo"]
    assert g["backdrop_url"] == "/api/img/t_1080p/ar1"
    assert [p["key"] for p in g["platform_options"]] == ["n64", "n3ds"]
    assert g["platform_options"][0]["request"] is None
    assert g["similar"][0]["title"] == "Majora's Mask"
    assert (await client.get("/api/games/99")).json()["error"]["code"] == "GAME_NOT_FOUND"


async def test_adult_game_refused(client, mock):
    fakes.mock_igdb(mock, fakes.game(themes=[42]))
    assert (await client.get(f"/api/games/{fakes.GAME_ID}")).json()["error"]["code"] == "ADULT_CONTENT"


async def test_request_best_then_track(client, igdb, deluge, mock):
    hashes = setup_jackett(mock, PC, GOOD)
    r = await client.get(f"/api/games/{fakes.GAME_ID}/torrents", params={"platform": "n64"})
    data = r.json()
    assert data["queries"][0] == "The Legend of Zelda Ocarina of Time N64"
    assert data["best"]["title"] == GOOD
    pc = next(x for x in data["results"] if x["title"] == PC)
    assert pc["discarded"] and pc["reason"] == "Version PC"
    assert "SECRETKEY" not in r.text  # le lien Jackett (avec la clé) ne sort jamais

    # « meilleur résultat » refusé pour un autre token
    r = await client.post("/api/requests", json={"token": pc["token"], "mode": "best"})
    assert r.json()["error"]["code"] == "NO_TRUSTED_RESULT"

    r = await client.post("/api/requests", json={"token": data["best"]["token"], "mode": "best"})
    assert r.status_code == 201, r.text
    assert r.json()["destination"] == "/media/HDD-Storage/Roms/n64"
    ih = hashes[GOOD]
    t = deluge.torrents[ih]
    assert t["save_path"] == "/media/HDD-Storage/Roms/n64" and t["move_completed"] is False and t["label"] == "jeuxseer"

    # déjà demandé sur cette console
    r = await client.post("/api/requests", json={"token": data["best"]["token"]})
    assert r.json()["error"]["code"] == "ALREADY_REQUESTED"

    g = (await client.get(f"/api/games/{fakes.GAME_ID}")).json()
    assert g["state"] == "requested" and g["platform_options"][0]["request"]["status"] == "sent"

    lst = (await client.get("/api/requests")).json()
    it = lst["items"][0]
    assert it["status"] == "downloading" and it["live_state"] == "downloading" and it["progress"] == 12.5
    assert it["platform_name"] == "Nintendo 64"

    deluge.finish(ih)
    from app.services import requests as svc
    await svc.tick(client.ctx)
    one = (await client.get(f"/api/requests/{it['id']}")).json()
    assert one["status"] == "completed" and one["live_label"] == "Téléchargé"
    assert [e["kind"] for e in one["events"]] == ["completed", "sent"]
    assert (await client.get("/api/discover/popular")).json()["items"][0]["state"] == "available"

    # suppression du disque : torrent retiré de Deluge avec ses fichiers
    r = await client.delete(f"/api/requests/{it['id']}", params={"files": "true"})
    assert r.status_code == 204
    assert deluge.removed == [(ih, True, t["name"])]
    assert (await client.get("/api/requests")).json()["items"] == []


async def test_same_game_other_platform_and_replace(client, igdb, deluge, mock):
    title3ds = "Legend of Zelda Ocarina of Time 3D (EUR) 3DS CIA"
    hashes = setup_jackett(mock, GOOD, "Legend of Zelda Ocarina of Time N64 EUR z64")
    data = (await client.get(f"/api/games/{fakes.GAME_ID}/torrents", params={"platform": "n64"})).json()
    first = next(x for x in data["results"] if x["title"] == GOOD)
    other = next(x for x in data["results"] if x["title"] != GOOD)
    assert (await client.post("/api/requests", json={"token": first["token"]})).status_code == 201
    # remplacement : nouveau torrent, l'ancien part de Deluge avec ses fichiers
    r = await client.post("/api/requests", json={"token": other["token"], "replace": True})
    assert r.status_code == 201
    assert hashes[GOOD] not in deluge.torrents and deluge.removed[0][1] is True
    assert len((await client.get("/api/requests")).json()["items"]) == 1

    # même jeu sur 3DS : une demande à part, dans Roms/n3ds
    setup_jackett(mock, title3ds)
    data = (await client.get(f"/api/games/{fakes.GAME_ID}/torrents", params={"platform": "n3ds"})).json()
    r = await client.post("/api/requests", json={"token": data["results"][0]["token"]})
    assert r.json()["destination"] == "/media/HDD-Storage/Roms/n3ds"
    assert len((await client.get("/api/requests")).json()["items"]) == 2


async def test_platform_folder_override(make_client, igdb, deluge, mock):
    c = await make_client(platform_folders={"n64": "Nintendo64"})
    setup_jackett(mock, GOOD)
    data = (await c.get(f"/api/games/{fakes.GAME_ID}/torrents", params={"platform": "n64"})).json()
    r = await c.post("/api/requests", json={"token": data["best"]["token"]})
    assert r.json()["destination"] == "/media/HDD-Storage/Roms/Nintendo64"


async def test_disabled_platform(make_client, igdb, mock):
    c = await make_client(platforms=("switch",))
    r = await c.get(f"/api/games/{fakes.GAME_ID}/torrents", params={"platform": "n64"})
    assert r.json()["error"]["code"] == "PLATFORM_UNKNOWN"
    g = (await c.get(f"/api/games/{fakes.GAME_ID}")).json()
    assert g["platform_options"] == []


async def test_expired_token(client, igdb):
    r = await client.post("/api/requests", json={"token": "nope"})
    assert r.status_code == 410 and r.json()["error"]["code"] == "TOKEN_EXPIRED"


async def test_image_proxy_cached(client, igdb, mock, tmp_path):
    r = await client.get("/api/img/t_cover_big/co3nnx")
    assert r.status_code == 200 and r.content.startswith(b"\xff\xd8")
    assert (tmp_path / "images" / "t_cover_big" / "co3nnx.jpg").exists()
    assert (await client.get("/api/img/t_cover_big/..%2Fetc")).status_code == 404
    assert (await client.get("/api/img/original/co3nnx")).status_code == 404


async def test_status_and_igdb_bad_credentials(make_client, mock, deluge):
    fakes.mock_igdb(mock)
    fakes.mock_jackett(mock)
    c = await make_client(igdb_client_secret="WRONG")
    st = (await c.get("/api/status")).json()
    assert st["services"]["igdb"]["code"] == "IGDB_AUTH_FAILED"
    assert st["services"]["jackett"]["ok"] and st["services"]["deluge"]["ok"]
    assert not st["ok"]


async def test_roots(client):
    roots = (await client.get("/api/roots")).json()
    assert roots[0]["path"] == "/media/HDD-Storage/Roms" and roots[0]["is_default"]
    r = await client.post("/api/roots", json={"path": "/sd/Roms/"})
    new = r.json()
    assert new["path"] == "/sd/Roms" and not new["is_default"]
    await client.post(f"/api/roots/{new['id']}/default")
    roots = (await client.get("/api/roots")).json()
    assert [x["path"] for x in roots if x["is_default"]] == ["/sd/Roms"]
    assert (await client.post("/api/roots", json={"path": "relatif"})).json()["error"]["code"] == "ROOT_INVALID"
