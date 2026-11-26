"""Routes d'authentification (/api/auth/*), seules routes /api accessibles sans session."""
from __future__ import annotations

import asyncio
import logging

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, Field

from . import auth
from .errors import AppError

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/auth")
MAX_FAILURES = 10


class Credentials(BaseModel):
    username: str = Field(max_length=200)
    password: str = Field(max_length=500)


class PasswordChange(BaseModel):
    current: str = Field(max_length=500)
    new: str = Field(max_length=500)


def _set_cookie(request: Request, response: Response, token: str) -> None:
    response.set_cookie(
        auth.COOKIE_NAME, token, max_age=auth.SESSION_DAYS * 86400, httponly=True,
        samesite="lax", secure=request.url.scheme == "https", path="/",
    )


def _validate(username: str, password: str) -> None:
    if not 2 <= len(username.strip()) <= 64:
        raise AppError("USERNAME_INVALID")
    if len(password) < auth.MIN_PASSWORD:
        raise AppError("PASSWORD_TOO_SHORT")


@router.get("/state")
async def state(request: Request):
    db = request.app.state.ctx.db
    user = await auth.session_user(db, request.cookies.get(auth.COOKIE_NAME))
    return {
        "setup_required": await auth.user_count(db) == 0,
        "authenticated": user is not None,
        "username": user["username"] if user else None,
    }


@router.post("/setup")
async def setup(request: Request, body: Credentials, response: Response):
    db = request.app.state.ctx.db
    if await auth.user_count(db) > 0:
        raise AppError("AUTH_SETUP_DONE")
    _validate(body.username, body.password)
    user_id = await auth.create_user(db, body.username, body.password)
    _set_cookie(request, response, await auth.create_session(db, user_id))
    log.info("Compte « %s » créé", body.username.strip())
    return {"username": body.username.strip()}


@router.post("/login")
async def login(request: Request, body: Credentials, response: Response):
    ctx = request.app.state.ctx
    if await auth.user_count(ctx.db) == 0:
        raise AppError("AUTH_SETUP_REQUIRED")
    ip = request.client.host if request.client else "?"
    failures = ctx.login_failures.get(ip, 0)
    if failures >= MAX_FAILURES:
        raise AppError("AUTH_THROTTLED")
    user = await auth.get_user_by_name(ctx.db, body.username)
    if not user or not auth.verify_password(body.password, user["password_hash"]):
        ctx.login_failures.set(ip, failures + 1)
        log.warning("Échec de connexion depuis %s", ip)
        await asyncio.sleep(0.5)  # ralentit le bourrinage
        raise AppError("AUTH_FAILED")
    ctx.login_failures.delete(ip)
    await auth.purge_expired(ctx.db)
    _set_cookie(request, response, await auth.create_session(ctx.db, user["id"]))
    return {"username": user["username"]}


@router.post("/logout")
async def logout(request: Request, response: Response):
    await auth.delete_session(request.app.state.ctx.db, request.cookies.get(auth.COOKIE_NAME))
    response.delete_cookie(auth.COOKIE_NAME, path="/")
    return {"ok": True}


@router.post("/password")
async def change_password(request: Request, body: PasswordChange):
    db = request.app.state.ctx.db
    token = request.cookies.get(auth.COOKIE_NAME)
    current = await auth.session_user(db, token)
    if not current:
        raise AppError("AUTH_REQUIRED")
    user = await auth.get_user_by_name(db, current["username"])
    if not auth.verify_password(body.current, user["password_hash"]):
        raise AppError("AUTH_FAILED", "Mot de passe actuel incorrect.")
    if len(body.new) < auth.MIN_PASSWORD:
        raise AppError("PASSWORD_TOO_SHORT")
    await auth.set_password(db, user["id"], body.new)
    await auth.delete_sessions(db, user["id"], keep=token)  # déconnecte les autres appareils
    return {"ok": True}
