"""Authentification : compte unique, mot de passe haché (scrypt), sessions en base.

- Le compte est créé au premier lancement depuis l'interface (aucun secret en clair
  dans les variables d'environnement).
- Le cookie de session est opaque, HttpOnly et SameSite=Lax ; seule son empreinte
  SHA-256 est stockée, donc une fuite de la base ne donne pas de session valable.
- SameSite=Lax empêche un autre site d'envoyer des requêtes POST avec le cookie.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta

from .db import Database, now_iso

COOKIE_NAME = "mangaseerr_session"
SESSION_DAYS = 30
MIN_PASSWORD = 8
_SCRYPT = {"n": 2**14, "r": 8, "p": 1}


# ---- hachage (pur) ------------------------------------------------------------------

def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, dklen=32, **_SCRYPT)
    b64 = lambda b: base64.b64encode(b).decode()  # noqa: E731
    return f"scrypt${_SCRYPT['n']}${_SCRYPT['r']}${_SCRYPT['p']}${b64(salt)}${b64(digest)}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, n, r, p, salt, digest = stored.split("$")
        if algo != "scrypt":
            return False
        expected = base64.b64decode(digest)
        actual = hashlib.scrypt(password.encode(), salt=base64.b64decode(salt), dklen=len(expected),
                                n=int(n), r=int(r), p=int(p))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(actual, expected)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


# ---- comptes et sessions -----------------------------------------------------------

async def user_count(db: Database) -> int:
    row = await db.fetchone("SELECT COUNT(*) AS n FROM users")
    return row["n"] if row else 0


async def get_user_by_name(db: Database, username: str) -> dict | None:
    return await db.fetchone("SELECT * FROM users WHERE username = ?", (username.strip(),))


async def create_user(db: Database, username: str, password: str) -> int:
    ts = now_iso()
    return await db.execute(
        "INSERT INTO users(username, password_hash, created_at, updated_at) VALUES(?, ?, ?, ?)",
        (username.strip(), hash_password(password), ts, ts),
    )


async def set_password(db: Database, user_id: int, password: str) -> None:
    await db.execute("UPDATE users SET password_hash = ?, updated_at = ? WHERE id = ?",
                     (hash_password(password), now_iso(), user_id))


async def create_session(db: Database, user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    now = datetime.now(UTC)
    await db.execute(
        "INSERT INTO sessions(token_hash, user_id, created_at, expires_at) VALUES(?, ?, ?, ?)",
        (token_hash(token), user_id, now.isoformat(timespec="seconds"),
         (now + timedelta(days=SESSION_DAYS)).isoformat(timespec="seconds")),
    )
    return token


async def session_user(db: Database, token: str | None) -> dict | None:
    if not token:
        return None
    return await db.fetchone(
        "SELECT u.id, u.username FROM sessions s JOIN users u ON u.id = s.user_id "
        "WHERE s.token_hash = ? AND s.expires_at > ?",
        (token_hash(token), now_iso()),
    )


async def delete_session(db: Database, token: str | None) -> None:
    if token:
        await db.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash(token),))


async def delete_sessions(db: Database, user_id: int, keep: str | None = None) -> None:
    if keep:
        await db.execute("DELETE FROM sessions WHERE user_id = ? AND token_hash != ?", (user_id, token_hash(keep)))
    else:
        await db.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))


async def purge_expired(db: Database) -> None:
    await db.execute("DELETE FROM sessions WHERE expires_at <= ?", (now_iso(),))
