"""Réinitialise le mot de passe du compte (mot de passe oublié).

    docker exec -it mangaseerr python -m app.reset_password

Déconnecte toutes les sessions. Sans compte existant, indique d'utiliser l'interface.
"""
from __future__ import annotations

import asyncio
import getpass
import os
import sys

from . import auth
from .db import Database


async def main() -> int:
    db = Database(os.path.join(os.environ.get("DATA_DIR", "/data"), "mangaseerr.db"))
    await db.connect()
    try:
        user = await db.fetchone("SELECT id, username FROM users ORDER BY id LIMIT 1")
        if not user:
            print("Aucun compte : ouvrez l'interface pour le créer.")
            return 1
        print(f"Nouveau mot de passe pour « {user['username']} »")
        pw = getpass.getpass("Mot de passe : ")
        if len(pw) < auth.MIN_PASSWORD:
            print(f"Trop court (minimum {auth.MIN_PASSWORD} caractères).")
            return 1
        if getpass.getpass("Confirmation : ") != pw:
            print("Les deux saisies diffèrent.")
            return 1
        await auth.set_password(db, user["id"], pw)
        await auth.delete_sessions(db, user["id"])
        print("Mot de passe changé ; toutes les sessions ont été fermées.")
        return 0
    finally:
        await db.close()


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
