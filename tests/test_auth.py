"""Compte unique, sessions et protection des routes."""
import httpx
import pytest

from app import auth

from . import fakes
from .conftest import PASSWORD, USERNAME


def test_hash_roundtrip():
    h = auth.hash_password("correct horse")
    assert h.startswith("scrypt$") and "correct horse" not in h
    assert auth.verify_password("correct horse", h)
    assert not auth.verify_password("wrong", h)
    assert not auth.verify_password("x", "garbage")
    assert auth.hash_password("a") != auth.hash_password("a")  # sel aléatoire


async def test_first_run_setup_then_locked(make_client, mock):
    c = await make_client(authenticate=False)
    # tout /api est fermé, sauf /api/auth/*
    for path in ("/api/requests", "/api/status", "/api/roots", f"/api/covers/{fakes.SERIES_ID}/c.jpg", "/api/docs"):
        r = await c.get(path)
        assert r.status_code == 401 and r.json()["error"]["code"] == "AUTH_REQUIRED", path
    assert (await c.get("/healthz")).status_code == 200
    assert (await c.get("/")).status_code == 200  # la page elle-même ne contient aucune donnée

    st = (await c.get("/api/auth/state")).json()
    assert st == {"setup_required": True, "authenticated": False, "username": None}
    assert (await c.post("/api/auth/login", json={"username": "a", "password": "b"})).json()["error"]["code"] == "AUTH_SETUP_REQUIRED"

    # validations
    r = await c.post("/api/auth/setup", json={"username": "raph", "password": "court"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "PASSWORD_TOO_SHORT"
    r = await c.post("/api/auth/setup", json={"username": "r", "password": "assez-long"})
    assert r.json()["error"]["code"] == "USERNAME_INVALID"

    r = await c.post("/api/auth/setup", json={"username": "raph", "password": "assez-long"})
    assert r.status_code == 200
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie
    assert (await c.get("/api/roots")).status_code == 200

    # un second compte est impossible
    other = httpx.AsyncClient(transport=httpx.ASGITransport(app=c.app), base_url="http://mangaseerr.test")
    r = await other.post("/api/auth/setup", json={"username": "pirate", "password": "assez-long"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "AUTH_SETUP_DONE"
    await other.aclose()


async def test_login_logout(client):
    c = client
    assert (await c.post("/api/auth/logout")).status_code == 200
    assert (await c.get("/api/roots")).status_code == 401
    r = await c.post("/api/auth/login", json={"username": USERNAME, "password": "mauvais-mdp"})
    assert r.status_code == 401 and r.json()["error"]["message"] == "Identifiant ou mot de passe incorrect."
    r = await c.post("/api/auth/login", json={"username": USERNAME.upper(), "password": PASSWORD})
    assert r.status_code == 200  # identifiant insensible à la casse
    st = (await c.get("/api/auth/state")).json()
    assert st["authenticated"] and st["username"] == USERNAME


async def test_session_token_not_stored_in_clear(client):
    token = client.cookies.get(auth.COOKIE_NAME)
    rows = await client.ctx.db.fetchall("SELECT token_hash FROM sessions")
    assert token and all(token not in r["token_hash"] for r in rows)
    assert rows[0]["token_hash"] == auth.token_hash(token)


async def test_login_throttled(client, monkeypatch):
    await client.post("/api/auth/logout")
    monkeypatch.setattr("app.api_auth.asyncio.sleep", _no_sleep)
    for _ in range(10):
        await client.post("/api/auth/login", json={"username": USERNAME, "password": "faux-faux"})
    r = await client.post("/api/auth/login", json={"username": USERNAME, "password": PASSWORD})
    assert r.status_code == 429 and r.json()["error"]["code"] == "AUTH_THROTTLED"


async def _no_sleep(_):
    return None


async def test_change_password_logs_out_other_sessions(client):
    other = httpx.AsyncClient(transport=httpx.ASGITransport(app=client.app), base_url="http://mangaseerr.test")
    assert (await other.post("/api/auth/login", json={"username": USERNAME, "password": PASSWORD})).status_code == 200
    r = await client.post("/api/auth/password", json={"current": "faux", "new": "nouveau-mdp"})
    assert r.status_code == 401
    r = await client.post("/api/auth/password", json={"current": PASSWORD, "new": "court"})
    assert r.json()["error"]["code"] == "PASSWORD_TOO_SHORT"
    assert (await client.post("/api/auth/password", json={"current": PASSWORD, "new": "nouveau-mdp"})).status_code == 200
    assert (await client.get("/api/roots")).status_code == 200  # cette session reste valide
    assert (await other.get("/api/roots")).status_code == 401  # les autres sont fermées
    r = await other.post("/api/auth/login", json={"username": USERNAME, "password": "nouveau-mdp"})
    assert r.status_code == 200
    await other.aclose()


async def test_expired_session_rejected(client):
    await client.ctx.db.execute("UPDATE sessions SET expires_at = '2000-01-01T00:00:00+00:00'")
    assert (await client.get("/api/roots")).status_code == 401


async def test_adult_series_refused(client, mock):
    m = fakes.manga(contentRating="pornographic")
    mock.get(f"{fakes.MD}/manga/{fakes.SERIES_ID}").mock(return_value=httpx.Response(200, json={"result": "ok", "data": m}))
    r = await client.get(f"/api/series/{fakes.SERIES_ID}")
    assert r.status_code == 404


@pytest.mark.parametrize("path", ["/api/openapi.json"])
async def test_openapi_protected(make_client, mock, path):
    c = await make_client(authenticate=False)
    assert (await c.get(path)).status_code == 401
