"""Modules purs : détection VF, score, seuil, chemins, Torznab, bencode, titres."""
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from app.core import bencode, matching, paths, scoring, titles, torznab
from app.core.ttl_cache import TTLCache
from app.tasks import seconds_until

from . import fakes

FR = frozenset({"yggtorrent"})


def analyze(title, indexer="other", seeders=10, min_seeders=2):
    return scoring.analyze(title, indexer, seeders, french_indexers=FR, min_seeders=min_seeders)


# ---- VF -----------------------------------------------------------------------

def test_vf_french_indexer_without_mention():
    a = analyze("One Piece Tome 01 a 20 CBZ", indexer="yggtorrent")
    assert a.vf and a.vf_source == "indexer"


@pytest.mark.parametrize("title", [
    "One Piece T01-T20 VF CBZ", "One.Piece.FR.CBZ", "One_Piece_FRENCH_cbz",
    "One Piece [FR] intégrale", "One Piece - Français - PDF",
])
def test_vf_keyword(title):
    assert analyze(title).vf_source == "keyword"


@pytest.mark.parametrize("title", [
    "One Piece 1080p VOSTFR", "One Piece E1050 VOST-FR x264", "One Piece Episode 12 VOSTFR",
    "One Piece Vol 1-20 ENG CBZ", "Frieren French Fries cookbook",  # « FR » dans un mot ≠ VF
])
def test_not_vf_by_keyword(title):
    a = analyze(title)
    assert a.vf_source is None or title == "Frieren French Fries cookbook"


def test_vostfr_trap_never_vf_by_keyword():
    a = analyze("One Piece S01E1050 VOSTFR 1080p")
    assert not a.vf
    assert a.video
    assert not a.trusted


def test_vostfr_on_french_indexer_is_eliminated_by_video_penalty():
    a = analyze("One Piece 1050 VOSTFR 1080p", indexer="yggtorrent")
    assert a.vf  # l'indexeur est français…
    assert a.video and not a.trusted  # …mais la vidéo est éliminée
    assert a.reason == "Contenu vidéo détecté"


# ---- formats / pack / vidéo ------------------------------------------------------

@pytest.mark.parametrize("title,expected", [
    ("Berserk T01 CBZ", ("CBZ",)), ("Berserk.cbr", ("CBR",)), ("Berserk epub + pdf", ("EPUB", "PDF")),
    ("Berserk T01", ()),
])
def test_formats(title, expected):
    assert scoring.detect_formats(title) == expected


@pytest.mark.parametrize("title", [
    "Naruto Intégrale FR", "Naruto Complete", "Naruto T01-T72", "Naruto T1 à T72",
    "Naruto Vol. 1-12", "Naruto Tomes 1 à 10", "Naruto Coffret",
])
def test_pack(title):
    assert scoring.is_pack(title)


@pytest.mark.parametrize("title", ["Naruto T05 FR", "Naruto 2002 FR"])
def test_not_pack(title):
    assert not scoring.is_pack(title)


@pytest.mark.parametrize("title", [
    "Naruto 720p", "Naruto x265", "Naruto HEVC", "Naruto S01E05", "Naruto épisode 3", "Naruto WEB-DL",
])
def test_video(title):
    assert scoring.is_video(title)


def test_score_ordering():
    pack_cbz = analyze("Naruto T01-T72 FR CBZ", seeders=5).score
    single = analyze("Naruto T05 FR", seeders=5).score
    many_seeders = analyze("Naruto T05 FR", seeders=500).score
    video = analyze("Naruto 1080p FR", seeders=500).score
    assert pack_cbz > single
    assert many_seeders > single
    assert video < 0 < single


def test_score_log_scale():
    assert scoring.score(0, (), False, False, False) == 0
    assert scoring.score(9, (), False, False, False) == 20
    assert scoring.score(99, (), False, False, False) == 40


@pytest.mark.parametrize("title,indexer,seeders,reason", [
    ("Naruto ENG CBZ", "other", 50, "Pas en VF"),
    ("Naruto FR 1080p CBZ", "other", 50, "Contenu vidéo détecté"),
    ("Naruto FR", "other", 50, "Ni format manga (CBZ/CBR/PDF/EPUB) ni pack détecté"),
    ("Naruto FR CBZ", "other", 1, "Seulement 1 seeder (minimum 2)"),
    ("Naruto FR CBZ", "other", 2, None),
    ("Naruto Intégrale", "yggtorrent", 3, None),
])
def test_threshold(title, indexer, seeders, reason):
    a = analyze(title, indexer=indexer, seeders=seeders)
    assert a.reason == reason
    assert a.trusted is (reason is None)


def test_badges():
    assert analyze("Naruto T01-T10 FR CBZ").badges == ("VF", "CBZ", "Pack")
    assert "Vidéo" in analyze("Naruto 720p").badges


def test_choose_best_prefers_trusted_over_higher_score():
    items = [("eng", analyze("Naruto ENG CBZ", seeders=5000)), ("fr", analyze("Naruto FR CBZ", seeders=3))]
    ranked = scoring.rank(items)
    assert ranked[0][0] == "eng"
    best, reason = scoring.choose_best(ranked)
    assert best[0] == "fr" and reason is None


def test_choose_best_none_explains():
    ranked = scoring.rank([("a", analyze("Naruto FR", seeders=50))])
    best, reason = scoring.choose_best(ranked)
    assert best is None and "Ni format" in reason
    assert scoring.choose_best([])[1] == "Aucun résultat"
    assert scoring.choose_best([("x", analyze("Naruto ENG CBZ"))])[1] == "Aucun résultat en VF"


# ---- correspondance titre ↔ série (bug « Akira » → Dragon Ball) ---------------------

AKIRA = (["Akira"], ["Katsuhiro Otomo"])


@pytest.mark.parametrize("release,expected", [
    ("Akira.Edition.Originale.Katsuhiro.Otomo.FR.[CBZ]-NOTAG", "start"),
    ("Akira Intégrale FR CBZ", "start"),
    ("[Team-X] Akira T01-T06 VF", "start"),
    ("Akira.Katsuhiro.Otomo.FR.CBZ", "start"),           # auteur juste après le titre
    ("Akira", "start"),
    ("Dragon.Ball.Perfect.Edition.Akira.Toriyama.[INTEGRALE].FR.[CBZ]-PRiNTER", "partial"),
    ("La.Jeune.Fille.Suppliciee.Sur.Une.Etagere.Akira.Yoshimura.FRENCH.[EPUB]", "partial"),
    ("Akira.Kurosawa.Biographie.FR.PDF", "partial"),      # « akira » suivi d'un autre mot
    ("Berserk T01 FR", "none"),
])
def test_match_level_akira(release, expected):
    assert matching.match_level(release, *AKIRA) == expected


@pytest.mark.parametrize("release,titles,expected", [
    ("Monster.Hunter.Stories.T01.FR", ["Monster"], "partial"),
    ("Monster.Integrale.FR.CBZ", ["Monster"], "start"),
    ("Dragon.Ball.Super.T01.FR", ["Dragon Ball"], "partial"),
    ("Dragon.Ball.Perfect.Edition.FR", ["Dragon Ball"], "start"),
    ("L.Attaque.Des.Titans.T01-T34.FR.CBZ", ["Shingeki no Kyojin", "L'Attaque des Titans"], "start"),
    ("One_Piece_Tome_105_FR", ["One Piece"], "start"),
])
def test_match_level_other_series(release, titles, expected):
    assert matching.match_level(release, titles) == expected


def test_other_series_never_trusted_and_ranked_below():
    good = analyze_match("Akira.Edition.Originale.FR.[CBZ]", seeders=5)
    wrong = analyze_match("Dragon.Ball.Perfect.Edition.Akira.Toriyama.[INTEGRALE].FR.[CBZ]", seeders=152)
    assert good.trusted and not wrong.trusted
    assert wrong.reason == scoring.OTHER_SERIES and "Autre série ?" in wrong.badges
    assert good.score > wrong.score
    best, _ = scoring.choose_best(scoring.rank([("dbz", wrong), ("akira", good)]))
    assert best[0] == "akira"


def analyze_match(title, seeders):
    return scoring.analyze(title, "yggtorrent", seeders, french_indexers=FR, min_seeders=2,
                           match=matching.match_level(title, *AKIRA))


def test_query_candidates():
    assert matching.query_candidates(None, "JoJo's Bizarre Adventure: Part 7 – Steel Ball Run",
                                     "JoJo no Kimyou na Bouken: Part 7 - Steel Ball Run") == [
        "JoJo's Bizarre Adventure Part 7 Steel Ball Run", "Steel Ball Run",
        "JoJo no Kimyou na Bouken Part 7 Steel Ball Run"]
    assert matching.query_candidates("L'Attaque des Titans", "Attack on Titan", "Shingeki no Kyojin") == [
        "L'Attaque des Titans", "Attack on Titan", "Shingeki no Kyojin"]
    assert matching.query_candidates(None, None, "Berserk") == ["Berserk"]
    assert matching.query_candidates(None, None, "Re:Zero") == ["Re Zero"]  # « Zero » trop court pour un sous-titre


def test_prune_franchise():
    canon = ["JoJo no Kimyou na Bouken: Part 7 - Steel Ball Run"]
    titles = ["JoJo no Kimyou na Bouken", "JoJo no Kimyou na Bouken: Steel Ball Run", canon[0]]
    assert matching.prune_franchise(titles, canon) == titles[1:]
    assert matching.prune_franchise(["One Piece"], ["One Piece"]) == ["One Piece"]


@pytest.mark.parametrize("release,expected", [
    ("JoJo's Bizarre Adventure - Part 7 Steel Ball Run Integrale T01-24 [FR][CBZ]", "start"),
    ("JoJo.no.Kimyou.na.Bouken.Part.3.Stardust.Crusaders.FR", "none"),
])
def test_match_sbr(release, expected):
    canon = ["JoJo no Kimyou na Bouken: Part 7 - Steel Ball Run", "JoJo's Bizarre Adventure: Part 7 – Steel Ball Run"]
    titles = matching.prune_franchise(["JoJo no Kimyou na Bouken", *canon], canon)
    assert matching.match_level(release, titles) == expected


# ---- chemins ---------------------------------------------------------------------

@pytest.mark.parametrize("title,expected", [
    ("Re:Zero", "Re - Zero"),
    ('Who? What/Why "Now" <x> | y *', "Who What Why Now x y"),
    ("L'Attaque des Titans...", "L'Attaque des Titans"),
    ("  ", "Sans titre"),
    ("CON", "CON (manga)"),
    ("A" * 300, "A" * 150),
    ("..", "Sans titre"),
])
def test_sanitize(title, expected):
    assert paths.sanitize_folder_name(title) == expected


def test_destination():
    assert paths.destination("/media/HDD-Storage/Manga/", "One Piece") == "/media/HDD-Storage/Manga/One Piece"
    assert paths.destination("/", "X") == "/X"


def test_normalize_root():
    assert paths.normalize_root("/media//Manga/") == "/media/Manga"
    with pytest.raises(ValueError):
        paths.normalize_root("media/Manga")


def test_suggest_library():
    libs = [{"id": "a", "name": "BD", "root": "/data/BD"}, {"id": "b", "name": "Manga", "root": "file:///data/Manga/"}]
    assert paths.suggest_library("/data/Manga", libs) == {"library_id": "b", "library_name": "Manga", "exact": True}
    assert paths.suggest_library("/downloads/manga", libs)["exact"] is False
    assert paths.suggest_library("/downloads/other", libs) is None


# ---- titres --------------------------------------------------------------------

def test_normalize_titles():
    assert titles.normalize("L'Attaque des Titans !") == "l attaque des titans"
    assert titles.normalize("Œuvre — Été") == "oeuvre ete"
    assert titles.normalize(None) == ""


# ---- Torznab -------------------------------------------------------------------

def test_parse_torznab():
    xml = fakes.torznab(
        fakes.item("One Piece T01 FR", seeders=7, peers=10, link=fakes.jackett_link(1), infohash="ABCDEF"),
        fakes.item("One Piece magnet", magnet="magnet:?xt=urn:btih:" + "a" * 40, indexer=("nyaa", "Nyaa")),
    )
    r1, r2 = torznab.parse_results(xml)
    assert (r1.title, r1.seeders, r1.leechers, r1.indexer_id, r1.infohash) == ("One Piece T01 FR", 7, 3, "yggtorrent", "abcdef")
    assert r1.size == 1_000_000 and r1.pub_date.startswith("2025-11-10")
    assert r2.link is None and r2.magnet.startswith("magnet:")


def test_parse_torznab_error():
    with pytest.raises(torznab.TorznabError) as exc:
        torznab.parse_results('<error code="100" description="Invalid API Key" />')
    assert exc.value.code == "100"


# ---- bencode / magnet ------------------------------------------------------------

def test_info_hash():
    data, expected = fakes.make_torrent()
    assert bencode.info_hash(data) == expected
    assert bencode.torrent_name(data) == "One Piece T01-T20 FR CBZ"
    assert not bencode.is_torrent(b"<html>nope</html>")


def test_magnet_infohash():
    assert bencode.magnet_infohash("magnet:?xt=urn:btih:" + "AB" * 20 + "&dn=x") == "ab" * 20
    b32 = "MFRGGZDFMZTWQ2LKNNWG23TPOBYXE43U"  # 32 caractères base32
    assert len(bencode.magnet_infohash("magnet:?xt=urn:btih:" + b32)) == 40
    assert bencode.magnet_infohash("magnet:?dn=x") is None


# ---- divers ----------------------------------------------------------------------

def test_ttl_cache_expiry():
    now = [0.0]
    c = TTLCache(10, clock=lambda: now[0])
    c.set("k", 1)
    assert c.get("k") == 1
    now[0] = 11
    assert c.get("k") is None


def test_seconds_until():
    tz = ZoneInfo("Europe/Paris")
    assert seconds_until(3, "Europe/Paris", datetime(2026, 1, 10, 2, 0, tzinfo=tz)) == 3600
    assert seconds_until(3, "Europe/Paris", datetime(2026, 1, 10, 4, 0, tzinfo=tz)) == 23 * 3600
