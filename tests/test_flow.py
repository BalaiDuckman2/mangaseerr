"""Flux de bout en bout via l'API (MangaDex, Jackett, Deluge, Komga simulés)."""
import json

import httpx
import pytest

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
    assert data["query"] == "One Piece FR" and data["queries"] == ["One Piece FR", "One Piece"]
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
    """Les résultats écartés sont renvoyés avec un indicateur : l'interface les filtre
    localement, sans relancer Jackett quand on coche « Afficher aussi les écartés »."""
    fakes.mock_mangadex(mock)
    route = fakes.mock_jackett(mock, fakes.item("One Piece ENG CBZ", indexer=("nyaa", "Nyaa")),
                               fakes.item("One Piece T01 FR CBZ"))
    data = await search_torrents(client)
    assert data["total"] == 2 and data["hidden"] == 1
    by_title = {r["title"]: r for r in data["results"]}
    assert by_title["One Piece ENG CBZ"]["discarded"] is True and by_title["One Piece ENG CBZ"]["vf"] is False
    assert by_title["One Piece T01 FR CBZ"]["discarded"] is False
    # l'ancien paramètre est toléré et ne change rien
    again = await search_torrents(client, all_languages="true")
    assert again["hidden"] == 1 and len(again["results"]) == 2
    assert route.called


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
    r = await client.get(f"/api/series/{fakes.OTHER_ID}/torrents", params={"all_languages": "true"})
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
    route = fakes.mock_anilist(mock, fakes.al_media(), fakes.al_media(id_=29, romaji="Berserk", english=None,
                                                                    cover="bx29-abc.jpg"))
    komga.add_series("Berserk", id_="ks1")
    r = await client.get("/api/discover/popular")
    assert r.status_code == 200, r.text
    one_piece, berserk = r.json()["items"]
    assert berserk["state"] == "in_komga" and berserk["komga_url"] == f"{fakes.KOMGA_PUBLIC}/series/ks1"
    assert berserk["href"] == "#/al/29" and berserk["cover_url"] == "/api/covers/anilist/bx29-abc.jpg"
    assert one_piece["display_title"] == "One Piece" and one_piece["state"] is None
    # requête AniList : manga japonais, jamais adulte, tri par popularité
    body = json.loads(route.calls[0].request.content)
    assert "isAdult: false" in body["query"] and 'countryOfOrigin: "JP"' in body["query"]
    assert body["variables"]["sort"] == ["POPULARITY_DESC"]
    meta = (await client.get("/api/discover")).json()
    assert [s["key"] for s in meta["sections"]] == ["trending", "popular", "top", "finished", "releasing"]
    assert {"value": "Action", "label": "Action"} in meta["genres"]
    assert (await client.get("/api/discover/nope")).status_code == 400
    assert (await client.get("/api/discover/popular", params={"genre": "Hentai"})).status_code == 400


async def test_mangadex_search_excludes_adult(client, mock, komga):
    fakes.mock_mangadex(mock)
    await client.get("/api/search", params={"q": "one"})
    req = [c.request for c in mock.calls if c.request.url.path == "/manga"][0]
    assert req.url.params.get_list("contentRating[]") == ["safe", "suggestive", "erotica"]  # jamais pornographic


async def test_anilist_resolves_to_mangadex_and_caches(client, mock, deluge, komga):
    fakes.mock_mangadex(mock)
    fakes.mock_anilist(mock)
    r = await client.get("/api/anilist/30013/resolve")
    assert r.status_code == 200 and r.json() == {"mangadex_id": fakes.SERIES_ID}
    calls = len(mock.calls)
    assert (await client.get("/api/anilist/30013/resolve")).json()["mangadex_id"] == fakes.SERIES_ID
    assert len(mock.calls) == calls  # réponse servie depuis SQLite
    # une fois résolue, l'affiche pointe directement vers la fiche
    item = (await client.get("/api/discover/popular")).json()["items"][0]
    assert item["href"] == f"#/series/{fakes.SERIES_ID}"


async def test_anilist_without_mangadex_match(client, mock):
    fakes.mock_mangadex(mock, fakes.manga(id_=fakes.OTHER_ID, title="Something else", fr=None))
    fakes.mock_anilist(mock, fakes.al_media(id_=999, romaji="Rare Manga", english=None))
    r = await client.get("/api/anilist/999/resolve")
    assert r.status_code == 404 and r.json()["error"]["code"] == "NOT_ON_MANGADEX"


async def test_akira_does_not_send_dragon_ball(client, mock, deluge):
    akira = fakes.manga(title="Akira", fr=None, cover="akira.jpg")
    akira["relationships"][1]["attributes"]["name"] = "Katsuhiro Otomo"
    fakes.mock_mangadex(mock, akira)
    torrent, ih = fakes.make_torrent("Akira Edition Originale")
    fakes.mock_jackett(
        mock,
        fakes.item("Dragon.Ball.Perfect.Edition.Akira.Toriyama.[INTEGRALE].FR.[CBZ]-PRiNTER", seeders=152,
                   link=fakes.jackett_link(1)),
        fakes.item("La.Jeune.Fille.Suppliciee.Akira.Yoshimura.FRENCH.[EPUB]", seeders=383, link=fakes.jackett_link(2)),
        fakes.item("Akira.Edition.Originale.Katsuhiro.Otomo.FR.[CBZ]-NOTAG", seeders=131, link=fakes.jackett_link(3)),
        fakes.item("Berserk.T01.FR.CBZ", seeders=500, link=fakes.jackett_link(4)),
    )
    mock.get(fakes.jackett_link(3)).mock(return_value=httpx.Response(200, content=torrent))
    data = (await client.get(f"/api/series/{fakes.SERIES_ID}/torrents")).json()
    assert data["best"]["title"].startswith("Akira.Edition.Originale")
    shown = [r["title"] for r in data["results"] if not r["discarded"]]
    assert shown[0].startswith("Akira.Edition") and not any(t.startswith("Berserk") for t in shown)
    dbz = next(r for r in data["results"] if r["title"].startswith("Dragon"))
    assert not dbz["trusted"] and "Autre série ?" in dbz["badges"] and not dbz["discarded"]
    assert data["hidden"] == 1  # Berserk : aucun rapport, masqué par défaut
    berserk = next(r for r in data["results"] if r["title"].startswith("Berserk"))
    assert berserk["discarded"] is True
    r = await client.post("/api/requests", json={"token": data["best"]["token"], "mode": "best"})
    assert r.status_code == 201 and ih in deluge.torrents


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


async def test_berserk_erotica_kept_when_anilist_says_not_adult(client, mock, komga):
    """MangaDex range Berserk en « erotica » : AniList (isAdult: false) tranche."""
    berserk = fakes.manga(title="Berserk", fr=None, contentRating="erotica", links={"al": "30002"})
    hentai = fakes.manga(id_=fakes.OTHER_ID, title="Some Hentai", fr=None, contentRating="erotica",
                         links={"al": "999"})
    fakes.mock_mangadex(mock, berserk, hentai)
    route = fakes.mock_anilist(mock, fakes.al_media(id_=30002, romaji="Berserk", english="Berserk"))
    items = (await client.get("/api/search", params={"q": "berserk"})).json()["items"]
    assert [i["title"] for i in items] == ["Berserk"]  # l'autre est adulte selon AniList
    body = route.calls.last.request.content.decode()
    assert "isAdult: false" in body and "id_in" in body
    assert (await client.get(f"/api/series/{fakes.SERIES_ID}")).status_code == 200
    r = await client.get(f"/api/series/{fakes.OTHER_ID}")
    assert r.status_code == 404 and r.json()["error"]["code"] == "ADULT_CONTENT"


async def test_berserk_resolves_from_discovery(client, mock, komga):
    berserk = fakes.manga(title="Berserk", fr=None, contentRating="erotica", links={"al": "30002"})
    fakes.mock_mangadex(mock, berserk)
    fakes.mock_anilist(mock, fakes.al_media(id_=30002, romaji="Berserk", english="Berserk"))
    r = await client.get("/api/anilist/30002/resolve")
    assert r.status_code == 200 and r.json()["mangadex_id"] == fakes.SERIES_ID
    assert (await client.get(f"/api/series/{fakes.SERIES_ID}")).status_code == 200


async def test_erotica_without_anilist_link_dropped(client, mock, komga):
    fakes.mock_mangadex(mock, fakes.manga(title="Unknown", fr=None, contentRating="erotica", links={}))
    assert (await client.get("/api/search", params={"q": "x"})).json()["items"] == []


async def test_jojo_sbr_found_with_english_title(client, mock, deluge, komga):
    """Le romaji complet ne trouve rien sur les trackers : on interroge aussi le titre
    anglais et le sous-titre, et la release anglaise est reconnue comme la bonne série."""
    sbr = fakes.manga(title="x", fr=None, cover="sbr.jpg")
    sbr["attributes"]["title"] = {"ja-ro": "JoJo no Kimyou na Bouken: Part 7 - Steel Ball Run"}
    sbr["attributes"]["altTitles"] = [{"ja-ro": "JoJo no Kimyou na Bouken"},
                                      {"en": "JoJo's Bizarre Adventure: Part 7 – Steel Ball Run"}]
    fakes.mock_mangadex(mock, sbr)
    good = "JoJo's Bizarre Adventure - Part 7 Steel Ball Run Integrale T01-24 [eBooks officiels color jap][FR][CBZ]"
    asked = []

    def handler(request):
        q = request.url.params.get("q")
        asked.append(q)
        items = []
        if q in ("JoJo's Bizarre Adventure Part 7 Steel Ball Run", "Steel Ball Run"):
            items.append(fakes.item(good, seeders=40, link=fakes.jackett_link(1)))
        if q == "Steel Ball Run":
            items.append(fakes.item("JoJo.no.Kimyou.na.Bouken.Part.3.Stardust.Crusaders.FR.CBZ", seeders=90))
        return httpx.Response(200, text=fakes.torznab(*items))

    mock.get(fakes.TORZNAB).mock(side_effect=handler)
    data = (await client.get(f"/api/series/{fakes.SERIES_ID}/torrents")).json()
    assert sorted(asked) == sorted(["JoJo's Bizarre Adventure Part 7 Steel Ball Run", "Steel Ball Run",
                                    "JoJo no Kimyou na Bouken Part 7 Steel Ball Run"])
    assert data["best"]["title"] == good
    assert len([r for r in data["results"] if r["title"] == good]) == 1  # dédoublonné
    # la Part 3 ne passe pas : « JoJo no Kimyou na Bouken » seul n'est qu'un nom de franchise
    assert not any(r["title"].startswith("JoJo.no.Kimyou.na.Bouken.Part.3") and r["trusted"] for r in data["results"])


# ---- remplacement d'un torrent ------------------------------------------------------

async def two_results(client, mock):
    """Deux torrents distincts pour la même série ; renvoie ({titre: token}, infohash 1, infohash 2)."""
    fakes.mock_mangadex(mock)
    t1, ih1 = fakes.make_torrent("One Piece T01-T20 FR CBZ")
    t2, ih2 = fakes.make_torrent("One Piece Intégrale FR CBZ")
    fakes.mock_jackett(
        mock,
        fakes.item("One Piece T01-T20 FR CBZ", link=fakes.jackett_link(1)),
        fakes.item("One Piece Intégrale FR CBZ", link=fakes.jackett_link(2)),
    )
    mock.get(fakes.jackett_link(1)).mock(return_value=httpx.Response(200, content=t1))
    mock.get(fakes.jackett_link(2)).mock(return_value=httpx.Response(200, content=t2))
    data = await search_torrents(client)
    return {r["title"]: r["token"] for r in data["results"]}, ih1, ih2


async def test_replace_after_missing_torrent(client, mock, deluge, komga):
    tokens, ih1, ih2 = await two_results(client, mock)
    req_id = (await client.post("/api/requests", json={"token": tokens["One Piece T01-T20 FR CBZ"]})).json()["id"]
    # état hérité de l'ancien torrent, qui ne doit pas survivre au remplacement
    await client.ctx.db.update_request(req_id, status="completed", completed_at="2025-01-01T00:00:00+00:00",
                                       scan_requested_at="2025-01-01T00:00:00+00:00", scan_checks=2,
                                       komga_error="KOMGA_SERIES_NOT_FOUND", komga_series_id="old")
    del deluge.torrents[ih1]  # supprimé à la main dans Deluge
    assert (await client.get(f"/api/requests/{req_id}")).json()["live_state"] == "missing"

    r = await client.post("/api/requests", json={"token": tokens["One Piece Intégrale FR CBZ"], "replace": True})
    assert r.status_code == 201, r.text
    assert r.json()["id"] == req_id and r.json()["status"] == "sent"
    row = await client.ctx.db.get_request(req_id)
    assert row["infohash"] == ih2 and row["torrent_title"] == "One Piece Intégrale FR CBZ"
    assert row["scan_requested_at"] is None and row["scan_checks"] == 0 and row["komga_error"] is None
    assert row["completed_at"] is None and row["komga_series_id"] is None
    assert ih2 in deluge.torrents
    one = (await client.get(f"/api/requests/{req_id}")).json()
    assert one["live_state"] == "downloading" and one["progress"] == 12.5 and one["root_folder_id"]


async def test_replace_with_same_torrent_allowed(client, mock, deluge):
    """Le torrent a disparu de Deluge : on peut renvoyer le même (son infohash est le sien)."""
    tokens, ih1, _ = await two_results(client, mock)
    tok = tokens["One Piece T01-T20 FR CBZ"]
    req_id = (await client.post("/api/requests", json={"token": tok})).json()["id"]
    del deluge.torrents[ih1]
    r = await client.post("/api/requests", json={"token": tok, "replace": True})
    assert r.status_code == 201 and r.json()["id"] == req_id and ih1 in deluge.torrents


async def test_replace_refused_without_flag(client, mock, deluge):
    tokens, _, ih2 = await two_results(client, mock)
    await client.post("/api/requests", json={"token": tokens["One Piece T01-T20 FR CBZ"]})
    r = await client.post("/api/requests", json={"token": tokens["One Piece Intégrale FR CBZ"]})
    assert r.status_code == 409 and r.json()["error"]["code"] == "ALREADY_REQUESTED"
    assert ih2 not in deluge.torrents


async def test_replace_refused_when_available(client, mock, deluge):
    tokens, _, ih2 = await two_results(client, mock)
    req_id = (await client.post("/api/requests", json={"token": tokens["One Piece T01-T20 FR CBZ"]})).json()["id"]
    await client.ctx.db.update_request(req_id, status="available")
    r = await client.post("/api/requests", json={"token": tokens["One Piece Intégrale FR CBZ"], "replace": True})
    assert r.status_code == 409 and r.json()["error"]["code"] == "REPLACE_AVAILABLE"
    assert ih2 not in deluge.torrents


async def test_replace_refuses_hash_of_another_request(client, mock, deluge):
    tokens, _, _ = await two_results(client, mock)
    assert (await client.post("/api/requests", json={"token": tokens["One Piece T01-T20 FR CBZ"]})).status_code == 201
    fakes.mock_mangadex(mock, fakes.manga(), fakes.manga(id_=fakes.OTHER_ID, title="Other", fr=None))
    r = await client.get(f"/api/series/{fakes.OTHER_ID}/torrents")
    other = {x["title"]: x["token"] for x in r.json()["results"]}
    assert (await client.post("/api/requests", json={"token": other["One Piece Intégrale FR CBZ"]})).status_code == 201
    # « Other » tente de reprendre le torrent déjà utilisé par One Piece
    r = await client.post("/api/requests", json={"token": other["One Piece T01-T20 FR CBZ"], "replace": True})
    assert r.status_code == 409 and r.json()["error"]["code"] == "ALREADY_REQUESTED"


async def test_get_one_request_and_clear_available(client, mock, deluge, komga):
    tokens, _, _ = await two_results(client, mock)
    req_id = (await client.post("/api/requests", json={"token": tokens["One Piece T01-T20 FR CBZ"]})).json()["id"]
    assert (await client.get("/api/requests/999")).status_code == 404
    series = (await client.get(f"/api/series/{fakes.SERIES_ID}")).json()
    assert series["request"]["id"] == req_id and series["request"]["root_folder_id"]
    # rien à retirer tant que la demande n'est pas terminée
    assert (await client.post("/api/requests/clear-available")).json() == {"removed": 0}
    await client.ctx.db.update_request(req_id, status="available")
    assert (await client.post("/api/requests/clear-available")).json() == {"removed": 1}
    assert (await client.get(f"/api/requests/{req_id}")).status_code == 404


# ---- dossier racine absent et pagination de la recherche ---------------------------

async def test_no_root_folder(client, mock, deluge):
    fakes.mock_mangadex(mock)
    fakes.mock_jackett(mock, fakes.item("One Piece T01-T20 FR CBZ", link=fakes.jackett_link(1)))
    root = (await client.get("/api/roots")).json()[0]
    assert (await client.delete(f"/api/roots/{root['id']}")).status_code == 204
    token = (await search_torrents(client))["results"][0]["token"]
    for body in ({"token": token}, {"token": token, "root_folder_id": 0}, {"token": token, "root_folder_id": 42}):
        r = await client.post("/api/requests", json=body)
        assert r.status_code == 409 and r.json()["error"]["code"] == "NO_ROOT", body
    r = await client.post("/api/watchlist", json={"mangadex_id": fakes.SERIES_ID, "root_folder_id": 0})
    assert r.json()["error"]["code"] == "NO_ROOT"
    assert deluge.torrents == {}


async def test_unknown_root_with_roots_defined(client, mock, deluge):
    fakes.mock_mangadex(mock)
    fakes.mock_jackett(mock, fakes.item("One Piece T01-T20 FR CBZ", link=fakes.jackett_link(1)))
    token = (await search_torrents(client))["results"][0]["token"]
    r = await client.post("/api/requests", json={"token": token, "root_folder_id": 42})
    assert r.status_code == 404 and r.json()["error"]["code"] == "ROOT_NOT_FOUND"


async def test_search_next_offset(client, mock, komga):
    many = [fakes.manga(id_=f"00000000-0000-4000-8000-{i:012d}", title=f"Serie {i}", fr=None) for i in range(3)]
    fakes.mock_mangadex(mock, *many)
    page = {"result": "ok", "data": many, "total": 60, "offset": 0, "limit": 24}
    route = mock.get(f"{fakes.MD}/manga").mock(return_value=httpx.Response(200, json=page))
    assert (await client.get("/api/search", params={"q": "serie"})).json()["next_offset"] == 24
    r = await client.get("/api/search", params={"q": "serie", "offset": 48})
    assert r.json()["next_offset"] is None
    assert route.calls.last.request.url.params["offset"] == "48"


# ---- téléchargements bloqués (plus de sources) ---------------------------------------

async def stall(client, req_id, hours=7):
    """Recule l'horloge de progression : rien reçu depuis `hours` heures."""
    from datetime import UTC, datetime, timedelta
    past = (datetime.now(UTC) - timedelta(hours=hours)).isoformat(timespec="seconds")
    await client.ctx.db.update_request(req_id, progress_at=past)


async def test_stalled_download_replaced_automatically(client, mock, deluge, komga):
    tokens, ih1, ih2 = await two_results(client, mock)
    req_id = (await client.post("/api/requests", json={"token": tokens["One Piece T01-T20 FR CBZ"]})).json()["id"]
    deluge.torrents[ih1].update(total_done=500, num_seeds=0, download_payload_rate=0)
    await komga_sync.tick(client.ctx)  # premier passage : point de départ de la progression
    row = await client.ctx.db.get_request(req_id)
    assert row["done_bytes"] == 500 and row["progress_at"] and row["stalled_at"] is None

    await komga_sync.tick(client.ctx)  # toujours 500 octets, mais pas encore assez longtemps
    assert (await client.ctx.db.get_request(req_id))["stalled_at"] is None

    await stall(client, req_id)
    await komga_sync.tick(client.ctx)
    row = await client.ctx.db.get_request(req_id)
    # bloqué → un autre torrent fiable a été envoyé, l'ancien retiré de Deluge
    assert row["infohash"] == ih2 and row["status"] == "sent" and row["stalled_at"] is None
    assert json.loads(row["tried_hashes"]) == [ih1]
    # l'ancien torrent est retiré de Deluge avec ses fichiers partiels
    assert ih1 not in deluge.torrents and ih2 in deluge.torrents
    assert [(h, data) for h, data, _ in deluge.removed] == [(ih1, True)]
    assert row["last_search_result"].startswith("Bloqué sans sources : remplacé par One Piece Intégrale")


async def test_stalled_without_alternative_is_shown(client, mock, deluge, komga):
    tokens, ih1, ih2 = await two_results(client, mock)
    req_id = (await client.post("/api/requests", json={"token": tokens["One Piece T01-T20 FR CBZ"]})).json()["id"]
    # l'autre torrent a déjà été essayé (et bloqué) : il ne doit pas être repris
    await client.ctx.db.update_request(req_id, tried_hashes=json.dumps([ih2]))
    await komga_sync.tick(client.ctx)
    await stall(client, req_id)
    await komga_sync.tick(client.ctx)
    row = await client.ctx.db.get_request(req_id)
    assert row["infohash"] == ih1 and row["stalled_at"]
    assert "aucun autre torrent fiable" in row["last_search_result"]
    one = (await client.get(f"/api/requests/{req_id}")).json()
    assert one["live_state"] == "stalled" and one["live_label"] == "Bloqué : plus de sources"
    assert one["seeds"] == 3 and one["swarm_seeds"] == 5

    calls = len([c for c in mock.calls if "torznab" in str(c.request.url)])
    await komga_sync.tick(client.ctx)  # une seule recherche par blocage
    assert len([c for c in mock.calls if "torznab" in str(c.request.url)]) == calls

    # des données arrivent de nouveau : le blocage est levé
    deluge.torrents[ih1]["total_done"] = 10_000
    await komga_sync.tick(client.ctx)
    assert (await client.ctx.db.get_request(req_id))["stalled_at"] is None
    assert (await client.get(f"/api/requests/{req_id}")).json()["live_state"] == "downloading"


async def test_paused_or_queued_torrent_is_not_stalled(client, mock, deluge):
    tokens, ih1, _ = await two_results(client, mock)
    req_id = (await client.post("/api/requests", json={"token": tokens["One Piece T01-T20 FR CBZ"]})).json()["id"]
    await komga_sync.tick(client.ctx)
    for state in ("Paused", "Queued"):
        deluge.torrents[ih1]["state"] = state
        await stall(client, req_id)
        await komga_sync.tick(client.ctx)
        assert (await client.ctx.db.get_request(req_id))["stalled_at"] is None


async def test_stall_detection_disabled(client, mock, deluge):
    from dataclasses import replace
    client.ctx.settings = replace(client.ctx.settings, stall_hours=0)
    tokens, ih1, _ = await two_results(client, mock)
    req_id = (await client.post("/api/requests", json={"token": tokens["One Piece T01-T20 FR CBZ"]})).json()["id"]
    await komga_sync.tick(client.ctx)
    await stall(client, req_id, hours=1000)
    await komga_sync.tick(client.ctx)
    assert (await client.ctx.db.get_request(req_id))["stalled_at"] is None


async def test_nightly_retries_stalled_download(client, mock, deluge, komga):
    from app.services import watchlist
    tokens, ih1, ih2 = await two_results(client, mock)
    req_id = (await client.post("/api/requests", json={"token": tokens["One Piece T01-T20 FR CBZ"]})).json()["id"]
    await client.ctx.db.update_request(req_id, tried_hashes=json.dumps([ih2]))
    await komga_sync.tick(client.ctx)
    await stall(client, req_id)
    await komga_sync.tick(client.ctx)
    assert (await client.ctx.db.get_request(req_id))["stalled_at"]
    # entre-temps l'autre torrent redevient envisageable (ex. oubli de l'historique) : la nuit le reprend
    await client.ctx.db.update_request(req_id, tried_hashes=None)
    assert await watchlist.run_all(client.ctx) == 1
    row = await client.ctx.db.get_request(req_id)
    assert row["infohash"] == ih2 and row["stalled_at"] is None


# ---- torrent disparu / en erreur, torrent déjà dans Deluge, dossiers homonymes ----------

@pytest.mark.parametrize("lost", ["missing", "error"])
async def test_lost_torrent_replaced_like_a_stall(client, mock, deluge, komga, lost):
    """Torrent supprimé de Deluge ou en erreur : remplacé après le délai de blocage."""
    tokens, ih1, ih2 = await two_results(client, mock)
    req_id = (await client.post("/api/requests", json={"token": tokens["One Piece T01-T20 FR CBZ"]})).json()["id"]
    await komga_sync.tick(client.ctx)  # point de départ de la progression
    if lost == "missing":
        del deluge.torrents[ih1]
    else:
        deluge.torrents[ih1]["state"] = "Error"
    await komga_sync.tick(client.ctx)
    assert (await client.ctx.db.get_request(req_id))["stalled_at"] is None  # pas encore assez longtemps
    await stall(client, req_id)
    await komga_sync.tick(client.ctx)
    row = await client.ctx.db.get_request(req_id)
    assert row["infohash"] == ih2 and row["status"] == "sent"
    assert json.loads(row["tried_hashes"]) == [ih1]


async def test_torrent_already_in_deluge_is_adopted(client, mock, deluge, komga):
    """Demande retirée puis refaite avec le même torrent : il est repris (et relancé)."""
    tokens, ih1, _ = await two_results(client, mock)
    token = tokens["One Piece T01-T20 FR CBZ"]
    req_id = (await client.post("/api/requests", json={"token": token})).json()["id"]
    assert (await client.delete(f"/api/requests/{req_id}")).status_code == 204
    deluge.torrents[ih1]["state"] = "Paused"
    r = await client.post("/api/requests", json={"token": token})
    assert r.status_code == 201, r.text
    row = await client.ctx.db.get_request(r.json()["id"])
    assert row["infohash"] == ih1 and deluge.torrents[ih1]["state"] == "Downloading"
    assert row["destination"] == deluge.torrents[ih1]["save_path"]


async def test_same_folder_name_gets_its_own_folder(client, mock, deluge, komga):
    """Deux séries au même nom de dossier n'écrivent pas dans le même dossier."""
    root = (await client.get("/api/roots")).json()[0]
    await client.ctx.db.insert_request(
        mangadex_id="autre-serie", title="One Piece (FR)", title_main="Autre", folder_name="One Piece (FR)",
        root_folder_id=root["id"], destination=root["path"] + "/One Piece (FR)", status="waiting")
    tokens, ih1, _ = await two_results(client, mock)
    r = await client.post("/api/requests", json={"token": tokens["One Piece T01-T20 FR CBZ"]})
    assert r.status_code == 201, r.text
    assert r.json()["destination"] == root["path"] + "/One Piece (FR) (One Piece)"
    assert deluge.torrents[ih1]["save_path"] == r.json()["destination"]
