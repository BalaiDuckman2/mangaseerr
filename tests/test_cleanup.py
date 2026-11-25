"""0.3.6 : titre Komga, lecture Komga unique par passage, corbeille Komga, suppression
du disque, ménage après remplacement, historique, petites corrections."""
from datetime import UTC, datetime, timedelta

import aiosqlite
import pytest

from app.config import ConfigError, load_settings
from app.db import MIGRATIONS, Database
from app.services import komga_sync

from . import fakes
from .test_flow import two_results
from .test_services import associate, send_one

LIB = "/media/HDD-Storage/Manga"


async def make_available(client, mock, deluge, komga, id_="ks42", torrent_dir="One Piece T01-T20 FR CBZ"):
    """Demande envoyée → terminée → trouvée dans Komga sous le nom du dossier du torrent."""
    await associate(client)
    r, ih = await send_one(client, mock)
    deluge.finish(ih)
    komga.add_series(torrent_dir, id_=id_, url=f"{LIB}/One Piece (FR)/{torrent_dir}")
    await komga_sync.tick(client.ctx)  # scan
    await komga_sync.tick(client.ctx)  # trouvée
    row = await client.ctx.db.get_request(r.json()["id"])
    assert row["status"] == "available" and row["komga_series_id"] == id_
    return row, ih


# ---- A. titre de la série dans Komga ---------------------------------------------

async def test_komga_title_set_and_locked(client, mock, deluge, komga):
    row, _ = await make_available(client, mock, deluge, komga)
    assert komga.patches == [("ks42", {"title": "One Piece (FR)", "titleLock": True,
                                       "titleSort": "One Piece (FR)", "titleSortLock": True})]
    assert row["komga_titled"] == 1
    await komga_sync.title_pending(client.ctx)  # rien à refaire
    assert len(komga.patches) == 1


async def test_komga_title_locked_by_hand_is_kept(client, mock, deluge, komga):
    await associate(client)
    r, ih = await send_one(client, mock)
    deluge.finish(ih)
    komga.add_series("Pack", id_="ks1", url=f"{LIB}/One Piece (FR)/Pack")
    komga.series[0]["metadata"]["titleLock"] = True
    await komga_sync.tick(client.ctx)
    await komga_sync.tick(client.ctx)
    assert komga.patches == []
    assert (await client.ctx.db.get_request(r.json()["id"]))["komga_titled"] == 1


async def test_komga_title_without_rights_not_retried(client, mock, deluge, komga):
    komga.read_only = True
    row, _ = await make_available(client, mock, deluge, komga)
    assert row["komga_titled"] == -1
    await komga_sync.title_pending(client.ctx)
    assert komga.patches == []


async def test_komga_title_backfilled_for_old_requests(client, mock, deluge, komga):
    row, _ = await make_available(client, mock, deluge, komga)
    await client.ctx.db.update_request(row["id"], komga_titled=None)  # disponible avant la 0.3.6
    komga.series[0]["metadata"] = {"title": "One Piece T01-T20 FR CBZ", "alternateTitles": []}
    komga.patches.clear()
    await komga_sync.title_pending(client.ctx)
    assert [p[0] for p in komga.patches] == ["ks42"]


# ---- D. une seule lecture Komga par passage --------------------------------------

async def test_one_komga_listing_per_tick(client, mock, deluge, komga):
    await associate(client)
    _, ih = await send_one(client, mock)
    deluge.finish(ih)
    await komga_sync.tick(client.ctx)  # scan
    other = dict(await client.ctx.db.get_request(1))
    # deuxième demande en scan dans la même bibliothèque
    await client.ctx.db.insert_request(**{k: v for k, v in other.items() if k not in ("id", "updated_at")} | {
        "mangadex_id": fakes.OTHER_ID, "infohash": "f" * 40, "folder_name": "Autre"})
    komga.lists = 0
    await komga_sync.tick(client.ctx)
    assert komga.lists == 1


# ---- corbeille Komga (dossier supprimé à la main) --------------------------------

async def test_trash_emptied_and_request_forgotten(client, mock, deluge, komga):
    row, ih = await make_available(client, mock, deluge, komga)
    for i in range(30):  # bibliothèque bien remplie
        komga.add_series(f"S{i}", id_=f"s{i}", url=f"{LIB}/S{i}")
    komga.series[0]["deleted"] = True  # dossier supprimé à la main, vu par le scan Komga
    assert await komga_sync.empty_trash(client.ctx) == 1
    assert komga.trash_emptied == ["lib1"]
    assert await client.ctx.db.get_request(row["id"]) is None
    assert deluge.removed == [(ih, False, f"t-{ih[:6]}")]  # fichiers déjà partis : torrent seul


async def test_trash_not_emptied_when_too_many_series_vanish(client, mock, deluge, komga):
    row, _ = await make_available(client, mock, deluge, komga)
    for i in range(10):
        komga.add_series(f"S{i}", id_=f"s{i}", url=f"{LIB}/S{i}")
    for s in komga.series:
        s["deleted"] = True  # disque démonté : tout a « disparu »
    assert await komga_sync.empty_trash(client.ctx) == 0
    assert komga.trash_emptied == []
    assert await client.ctx.db.get_request(row["id"]) is not None


async def test_nightly_scans_every_library(client, komga):
    await associate(client)
    await komga_sync.rescan_not_found(client.ctx)
    assert komga.scans == ["lib1"]


# ---- suppression du disque --------------------------------------------------------

async def test_delete_with_files(client, mock, deluge, komga):
    row, ih = await make_available(client, mock, deluge, komga)
    komga.scans.clear()
    r = await client.delete(f"/api/requests/{row['id']}?files=true")
    assert r.status_code == 204
    assert deluge.removed == [(ih, True, f"t-{ih[:6]}")]
    assert komga.scans == ["lib1"]  # Komga voit la série disparaître, puis vide sa corbeille
    assert await client.ctx.db.get_request(row["id"]) is None


async def test_delete_with_files_torrent_gone_asks_komga(client, mock, deluge, komga):
    row, ih = await make_available(client, mock, deluge, komga)
    del deluge.torrents[ih]  # torrent retiré de Deluge à la main, fichiers restés
    assert (await client.delete(f"/api/requests/{row['id']}?files=true")).status_code == 204
    assert komga.deleted_files == ["ks42"]


async def test_remove_without_files_keeps_everything(client, mock, deluge, komga):
    row, ih = await make_available(client, mock, deluge, komga)
    assert (await client.delete(f"/api/requests/{row['id']}")).status_code == 204
    assert ih in deluge.torrents and deluge.removed == [] and komga.deleted_files == []


# ---- G. ménage après un remplacement ----------------------------------------------

async def test_manual_replace_removes_old_torrent_with_files(client, mock, deluge, komga):
    tokens, ih1, ih2 = await two_results(client, mock)
    req_id = (await client.post("/api/requests", json={"token": tokens["One Piece T01-T20 FR CBZ"]})).json()["id"]
    r = await client.post("/api/requests", json={"token": tokens["One Piece Intégrale FR CBZ"], "replace": True})
    assert r.status_code == 201, r.text
    assert [(h, data) for h, data, _ in deluge.removed] == [(ih1, True)]
    events = (await client.get(f"/api/requests/{req_id}")).json()["events"]
    assert [e["kind"] for e in events] == ["replaced", "sent"]


async def test_replace_keeps_files_when_same_name(client, mock, deluge, komga):
    tokens, ih1, ih2 = await two_results(client, mock)
    await client.post("/api/requests", json={"token": tokens["One Piece T01-T20 FR CBZ"]})
    real_call = deluge.__call__

    def same_name(request):  # le nouveau torrent écrit dans les mêmes fichiers
        resp = real_call(request)
        for t in deluge.torrents.values():
            t["name"] = "One Piece"
        return resp

    mock.post(f"{fakes.DELUGE}/json").mock(side_effect=same_name)
    r = await client.post("/api/requests", json={"token": tokens["One Piece Intégrale FR CBZ"], "replace": True})
    assert r.status_code == 201
    assert [(h, data) for h, data, _ in deluge.removed] == [(ih1, False)]


# ---- H. historique ---------------------------------------------------------------

async def test_history_of_a_request(client, mock, deluge, komga):
    row, _ = await make_available(client, mock, deluge, komga)
    events = (await client.get(f"/api/requests/{row['id']}")).json()["events"]
    assert [e["kind"] for e in events] == ["title", "available", "scan", "completed", "sent"]
    assert events[-1]["message"] == "Envoyé à Deluge : One Piece T01-T20 FR CBZ"


async def test_history_dedupes_repeated_search_results(client):
    db = client.ctx.db
    await db.execute("INSERT INTO root_folders(path, is_default, created_at) VALUES('/x', 0, 'now')")
    req_id = await db.insert_request(mangadex_id=fakes.SERIES_ID, title="T", title_main="T", folder_name="T",
                                     root_folder_id=1, destination="/x/T", status="waiting")
    for _ in range(3):
        await db.add_event(req_id, "search", "Relance : 0 résultat", dedupe=True)
    assert len(await db.events(req_id)) == 1


# ---- I. petites corrections -------------------------------------------------------

async def test_paused_torrent_not_written_every_refresh(client, mock, deluge):
    r, ih = await send_one(client, mock)
    deluge.torrents[ih]["state"] = "Paused"
    await client.get("/api/requests")  # premier passage
    first = (await client.ctx.db.get_request(r.json()["id"]))["progress_at"]
    old = (datetime.now(UTC) - timedelta(minutes=2)).isoformat(timespec="seconds")
    await client.ctx.db.update_request(r.json()["id"], progress_at=old)
    await client.get("/api/requests")
    assert (await client.ctx.db.get_request(r.json()["id"]))["progress_at"] == old  # < 5 min : pas réécrit
    assert first


async def test_migration_upgrades_v7_database(tmp_path):
    path = str(tmp_path / "old.db")
    async with aiosqlite.connect(path) as conn:
        await conn.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)")
        for script in MIGRATIONS[:7]:
            await conn.executescript(script)
        await conn.execute("INSERT INTO meta VALUES('schema_version', '7')")
        await conn.commit()
    db = Database(path)
    await db.connect()
    assert (await db.fetchone("SELECT value FROM meta WHERE key='schema_version'"))["value"] == str(len(MIGRATIONS))
    assert await db.fetchall("SELECT * FROM request_events") == []
    await db.close()


async def test_failed_migration_leaves_nothing_behind(tmp_path, monkeypatch):
    path = str(tmp_path / "broken.db")
    broken = [*MIGRATIONS[:1], "CREATE TABLE half (x INTEGER); SELECT * FROM table_absente;"]
    monkeypatch.setattr("app.db.MIGRATIONS", broken)
    db = Database(path)
    with pytest.raises(Exception):
        await db.connect()
    await db.conn.close() if db.conn else None
    async with aiosqlite.connect(path) as conn:
        tables = {r[0] for r in await (await conn.execute("SELECT name FROM sqlite_master")).fetchall()}
        version = await (await conn.execute("SELECT value FROM meta")).fetchone()
    assert "half" not in tables and version == ("1",)


def test_trust_proxy_setting():
    base = {"JACKETT_URL": "http://j", "JACKETT_API_KEY": "k", "DELUGE_URL": "http://d",
            "DELUGE_PASSWORD": "p", "DELUGE_DOWNLOAD_DIR": "/m"}
    assert load_settings(base).trust_proxy is False
    assert load_settings({**base, "TRUST_PROXY": "true"}).trust_proxy is True
    with pytest.raises(ConfigError, match="TRUST_PROXY"):
        load_settings({**base, "TRUST_PROXY": "peut-être"})
