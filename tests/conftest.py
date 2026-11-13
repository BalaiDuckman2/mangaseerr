from __future__ import annotations

import httpx
import pytest
import respx
from asgi_lifespan import LifespanManager

from app.config import Settings
from app.main import create_app

from . import fakes


def make_settings(tmp_path, **overrides) -> Settings:
    base = dict(
        jackett_url=fakes.JACKETT,
        jackett_api_key="SECRETKEY",
        jackett_french_indexers=frozenset({"yggtorrent"}),
        deluge_url=fakes.DELUGE,
        deluge_password="deluge",
        deluge_download_dir="/media/HDD-Storage/Manga",
        deluge_label="mangaseerr",
        komga_url=fakes.KOMGA,
        komga_public_url=fakes.KOMGA_PUBLIC,
        komga_api_key="KOMGAKEY",
        auto_min_seeders=2,
        data_dir=str(tmp_path),
        nightly_delay=0,
        komga_max_checks=3,
        mangadex_url=fakes.MD,
        mangadex_uploads_url=fakes.UPLOADS,
        anilist_url=fakes.ANILIST,
    )
    base.update(overrides)
    return Settings(**base)


USERNAME, PASSWORD = "raphael", "un-mot-de-passe"


async def login(c):
    r = await c.post("/api/auth/setup", json={"username": USERNAME, "password": PASSWORD})
    assert r.status_code == 200, r.text


@pytest.fixture
def mock():
    with respx.mock(assert_all_called=False, assert_all_mocked=True) as m:
        yield m


@pytest.fixture
def deluge(mock):
    fake = fakes.FakeDeluge()
    mock.post(f"{fakes.DELUGE}/json").mock(side_effect=fake)
    return fake


@pytest.fixture
def komga(mock):
    fake = fakes.FakeKomga()
    mock.route(host="komga.test").mock(side_effect=fake)
    return fake


@pytest.fixture
def settings(tmp_path):
    return make_settings(tmp_path)


@pytest.fixture
async def client(settings, mock):
    app = create_app(settings, start_tasks=False)
    async with LifespanManager(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://mangaseerr.test") as c:
            c.app = app
            c.ctx = app.state.ctx
            await login(c)
            yield c


@pytest.fixture
async def make_client(tmp_path, mock):
    """Pour les tests qui ont besoin d'une config différente."""
    opened = []

    async def factory(authenticate=True, **overrides):
        app = create_app(make_settings(tmp_path, **overrides), start_tasks=False)
        lm = LifespanManager(app)
        await lm.__aenter__()
        c = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://mangaseerr.test")
        c.app, c.ctx = app, app.state.ctx
        opened.append((lm, c))
        if authenticate:
            await login(c)
        return c

    yield factory
    for lm, c in reversed(opened):
        await c.aclose()
        await lm.__aexit__(None, None, None)
