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
        igdb_client_id="CID",
        igdb_client_secret="SECRET",
        igdb_url=fakes.IGDB,
        igdb_images_url=fakes.IMAGES,
        twitch_token_url=fakes.TOKEN,
        jackett_url=fakes.JACKETT,
        jackett_api_key="SECRETKEY",
        deluge_url=fakes.DELUGE,
        deluge_password="deluge",
        roms_dir="/media/HDD-Storage/Roms",
        auto_min_seeders=2,
        data_dir=str(tmp_path),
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
def igdb(mock):
    return fakes.mock_igdb(mock)


@pytest.fixture
def settings(tmp_path):
    return make_settings(tmp_path)


@pytest.fixture
async def make_client(tmp_path, mock):
    opened = []

    async def factory(authenticate=True, **overrides):
        app = create_app(make_settings(tmp_path, **overrides), start_tasks=False)
        lm = LifespanManager(app)
        await lm.__aenter__()
        c = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://jeuxseer.test")
        c.app, c.ctx = app, app.state.ctx
        opened.append((lm, c))
        if authenticate:
            await login(c)
        return c

    yield factory
    for lm, c in reversed(opened):
        await c.aclose()
        await lm.__aexit__(None, None, None)


@pytest.fixture
async def client(make_client):
    return await make_client()
