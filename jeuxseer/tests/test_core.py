"""Modules purs : consoles, correspondance des titres, score, configuration."""
import pytest

from app.config import ConfigError, load_settings
from app.core import matching, platforms as plat, scoring

ZELDA = ["The Legend of Zelda: Ocarina of Time", "Zelda 64"]


@pytest.mark.parametrize("title,expected", [
    ("Super Mario 64 (USA).z64", {"n64"}),
    ("God of War II [PS2] [PAL] [MULTi5]", {"ps2"}),
    ("Pokemon Emerald Version (USA, Europe) GBA", {"gba"}),
    ("Zelda Tears of the Kingdom NSP", {"switch"}),
    ("Pokemon Crystal Game Boy Color", {"gbc"}),
    ("Mario Kart 8 Wii U", {"wiiu"}),
    ("Wii Sports Resort WBFS", {"wii"}),
    ("Crash Bandicoot PlayStation", {"psx"}),
    ("Crash Bandicoot PlayStation 2", {"ps2"}),
    ("Pokemon X 3DS CIA", {"n3ds"}),
    ("Persona 4 Golden PS Vita VPK", {"psvita"}),
    ("Sonic the Hedgehog 2 Mega Drive", {"megadrive"}),
    ("Final Fantasy X HD Remaster", set()),
])
def test_detect_platform(title, expected):
    assert plat.detect(title) == expected


def test_platform_folders_match_the_thor():
    # Dossiers de /Roms sur la carte SD de la Thor (casse comprise)
    assert plat.BY_KEY["psx"].folder == "Ps1"
    assert plat.BY_KEY["wii"].folder == "Wii"
    assert plat.BY_KEY["n3ds"].folder == "n3ds"
    assert {p.key for p in plat.by_igdb([4, 37, 6])} == {"n64", "n3ds"}  # 6 = PC, non géré


@pytest.mark.parametrize("release,level", [
    ("The Legend of Zelda - Ocarina of Time (USA) (Rev 2).z64", matching.START),
    ("Legend of Zelda Ocarina of Time N64", matching.START),
    ("[N64] The Legend of Zelda Ocarina of Time [EUR]", matching.START),
    ("Zelda 64 USA", matching.START),
    ("The Legend of Zelda Ocarina of Time 3D 3DS", matching.PARTIAL),  # « 3d » : autre version
    ("Super Mario 64", matching.NONE),
])
def test_match_level(release, level):
    assert matching.match_level(release, ZELDA) == level


def analyze(title, seeders=10, platform="n64", titles=ZELDA):
    return scoring.analyze(title, None, seeders, platform=plat.BY_KEY[platform], titles=titles)


def test_trusted_result():
    a = analyze("Legend of Zelda Ocarina of Time (USA) N64 z64")
    assert a.trusted and a.platform_ok and "N64" in a.badges and "Z64" in a.badges


@pytest.mark.parametrize("title,reason", [
    ("Legend of Zelda Ocarina of Time (USA)", "Console non précisée"),
    ("Legend of Zelda Ocarina of Time 3DS CIA", "Autre console"),
    ("Legend of Zelda Ocarina of Time OST FLAC", "Pas un jeu"),
    ("Super Mario 64 N64", "Titre d'un autre jeu"),
])
def test_untrusted_reasons(title, reason):
    a = analyze(title)
    assert not a.trusted and a.reason.startswith(reason)


def test_pc_release_rejected():
    a = analyze("God of War II PC FitGirl Repack", platform="ps2", titles=["God of War II"])
    assert a.pc and not a.trusted and a.reason == "Version PC" and scoring.discarded(a)


def test_collection_and_seeders():
    assert analyze("Legend of Zelda Ocarina of Time N64 Romset", 50).reason.startswith("Collection")
    assert analyze("Legend of Zelda Ocarina of Time N64", 1).reason.startswith("Seulement 1 seeder")


def test_best_is_trusted_not_highest_score():
    good = analyze("Legend of Zelda Ocarina of Time N64", 3)
    bad = analyze("Legend of Zelda Ocarina of Time", 500)
    ranked = scoring.rank([("bad", bad), ("good", good)])
    best, reason = scoring.choose_best(ranked)
    assert best[0] == "good" and reason is None


ENV = {"IGDB_CLIENT_ID": "a", "IGDB_CLIENT_SECRET": "b", "JACKETT_URL": "http://j:9117", "JACKETT_API_KEY": "k",
       "DELUGE_URL": "http://d:8112", "DELUGE_PASSWORD": "p", "ROMS_DIR": "/roms/"}


def test_config_ok():
    s = load_settings({**ENV, "PLATFORMS": "switch,PS2", "PLATFORM_FOLDERS": "ps2:PS2 Games"})
    assert s.roms_dir == "/roms"
    assert [p.key for p in s.enabled_platforms] == ["switch", "ps2"]
    assert s.folder_for(plat.BY_KEY["ps2"]) == "PS2 Games"
    assert s.public_view()["IGDB_CLIENT_SECRET"] == "défini"


def test_config_errors_listed_together():
    with pytest.raises(ConfigError) as exc:
        load_settings({"PLATFORMS": "xbox", "PLATFORM_FOLDERS": "psx:../x", "ROMS_DIR": "roms"})
    msg = str(exc.value)
    for needle in ("IGDB_CLIENT_ID", "JACKETT_URL", "xbox", "psx:../x", "ROMS_DIR doit être un chemin absolu"):
        assert needle in msg


def test_pack_disc_tracks_and_game_folder():
    from app.core import packs

    from . import fakes
    from app.core.platforms import BY_KEY

    data, _ = fakes.make_pack("PS1 Redump Collection", [
        ("Final Fantasy VII (France)/Final Fantasy VII (France) (Disc 1).bin", 700),
        ("Final Fantasy VII (France)/Final Fantasy VII (France) (Disc 2).bin", 700),
        ("Final Fantasy VII (France)/Final Fantasy VII (France).cue", 1),
        ("Final Fantasy VIII (France)/Final Fantasy VIII (France).bin", 700),
        ("Crash Bandicoot (Europe)/Crash Bandicoot (Europe) (Track 01).bin", 600),
        ("Crash Bandicoot (Europe)/Crash Bandicoot (Europe) (Track 02).bin", 10),
        ("Crash Bandicoot (Europe)/Crash Bandicoot (Europe).cue", 1),
    ])
    files = packs.torrent_files(data)
    ps1 = BY_KEY["psx"]
    ff7 = packs.analyze(files, ["Final Fantasy VII"], ps1)
    assert ff7["suggested"] == [0, 1, 2]  # disques + .cue, pas FF VIII
    assert packs.renames(files, set(ff7["suggested"])) == [
        (0, "Final Fantasy VII (France)/Final Fantasy VII (France) (Disc 1).bin"),
        (1, "Final Fantasy VII (France)/Final Fantasy VII (France) (Disc 2).bin"),
        (2, "Final Fantasy VII (France)/Final Fantasy VII (France).cue"),
    ]
    crash = packs.analyze(files, ["Crash Bandicoot"], ps1)
    assert crash["suggested"] == [4, 5, 6]
    assert packs.priorities(files, {4, 5, 6}) == [0, 0, 0, 0, 1, 1, 1]
    assert packs.analyze(files, ["Spyro the Dragon"], ps1)["suggested"] == []
