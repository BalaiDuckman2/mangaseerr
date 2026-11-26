"""Erreurs métier : un code stable, un message français actionnable, un statut HTTP.

Les détails techniques (exception d'origine, réponse brute) vont dans les logs,
jamais dans le message renvoyé à l'interface.
"""
from __future__ import annotations

MESSAGES: dict[str, tuple[int, str]] = {
    # Jackett
    "JACKETT_UNREACHABLE": (502, "Jackett est injoignable. Vérifiez JACKETT_URL et que le conteneur Jackett tourne."),
    "JACKETT_BAD_KEY": (502, "Clé API Jackett invalide. Copiez-la depuis le tableau de bord Jackett dans JACKETT_API_KEY."),
    "JACKETT_NO_INDEXER": (502, "Aucun indexeur n'est configuré dans Jackett. Ajoutez-en au moins un dans Jackett."),
    "JACKETT_ERROR": (502, "Jackett a renvoyé une erreur. Détails dans les logs de Jeux Seer."),
    "TORRENT_DOWNLOAD_FAILED": (502, "Impossible de récupérer le fichier .torrent depuis Jackett. Essayez un autre résultat."),
    # Deluge
    "DELUGE_UNREACHABLE": (502, "Deluge est injoignable. Vérifiez DELUGE_URL (Web UI, port 8112 par défaut)."),
    "DELUGE_AUTH_FAILED": (502, "Mot de passe Deluge refusé. Vérifiez DELUGE_PASSWORD (mot de passe de la Web UI)."),
    "DELUGE_NO_DAEMON": (502, "La Web UI Deluge n'est connectée à aucun démon. Ouvrez Deluge > Connection Manager et connectez un hôte."),
    "DELUGE_DUPLICATE": (409, "Ce torrent est déjà présent dans Deluge."),
    "DELUGE_ERROR": (502, "Deluge a renvoyé une erreur. Détails dans les logs de Jeux Seer."),
    # IGDB
    "IGDB_AUTH_FAILED": (502, "Identifiants IGDB refusés. Vérifiez IGDB_CLIENT_ID et IGDB_CLIENT_SECRET (application Twitch)."),
    "IGDB_UNAVAILABLE": (502, "IGDB est indisponible pour le moment. Réessayez dans quelques minutes."),
    "IGDB_RATE_LIMITED": (503, "Limite de requêtes IGDB atteinte. Patientez quelques secondes puis réessayez."),
    "GAME_NOT_FOUND": (404, "Jeu introuvable sur IGDB."),
    "ADULT_CONTENT": (404, "Contenu adulte : ce jeu est exclu de Jeux Seer."),
    "PLATFORM_UNKNOWN": (400, "Console inconnue ou désactivée dans PLATFORMS."),
    # Demandes
    "TOKEN_EXPIRED": (410, "Les résultats de recherche ont expiré. Relancez la recherche de torrents."),
    "ALREADY_REQUESTED": (409, "Ce jeu est déjà demandé sur cette console (ou ce torrent a déjà été envoyé)."),
    "NO_TRUSTED_RESULT": (422, "Aucun résultat fiable : choisissez un torrent manuellement."),
    "PACK_FILES_REQUIRED": (422, "Ce torrent est un pack de nombreux jeux : choisissez le fichier du jeu à télécharger."),
    "PACK_NEEDS_TORRENT_FILE": (422, "Ce pack n'a qu'un lien magnet : impossible de lister ses fichiers. Choisissez un autre résultat."),
    "PACK_UNREADABLE": (502, "Impossible de lire la liste des fichiers de ce torrent. Essayez un autre résultat."),
    "PACK_BAD_SELECTION": (400, "Sélection de fichiers invalide : cochez au moins un fichier du pack."),
    "REQUEST_NOT_FOUND": (404, "Demande introuvable (peut-être déjà retirée)."),
    "QUERY_EMPTY": (400, "La requête de recherche ne peut pas être vide."),
    # Dossiers racine
    "ROOT_NOT_FOUND": (404, "Dossier racine introuvable."),
    "ROOT_IN_USE": (409, "Ce dossier racine est utilisé par des demandes. Retirez-les d'abord."),
    "ROOT_EXISTS": (409, "Ce dossier racine existe déjà."),
    "ROOT_INVALID": (400, "Le chemin doit être absolu (commencer par /) tel que vu par le conteneur Deluge."),
    "NO_ROOT": (409, "Aucun dossier racine n'est défini. Ajoutez-en un dans Réglages."),
    # Authentification
    "AUTH_REQUIRED": (401, "Session expirée ou absente : reconnectez-vous."),
    "AUTH_FAILED": (401, "Identifiant ou mot de passe incorrect."),
    "AUTH_THROTTLED": (429, "Trop de tentatives de connexion. Réessayez dans quelques minutes."),
    "AUTH_SETUP_DONE": (409, "Le compte existe déjà : connectez-vous."),
    "AUTH_SETUP_REQUIRED": (409, "Aucun compte n'existe encore : créez-le d'abord."),
    "PASSWORD_TOO_SHORT": (400, "Le mot de passe doit faire au moins 8 caractères."),
    "USERNAME_INVALID": (400, "L'identifiant doit faire entre 2 et 64 caractères."),
    # Divers
    "VALIDATION": (400, "Requête invalide."),
    "INTERNAL": (500, "Erreur interne. Détails dans les logs de Jeux Seer."),
}


class AppError(Exception):
    def __init__(self, code: str, message: str | None = None, *, detail: str | None = None):
        status, default = MESSAGES.get(code, MESSAGES["INTERNAL"])
        self.code = code
        self.status = status
        self.message = message or default
        self.detail = detail
        super().__init__(f"{code}: {detail or self.message}")

    def to_dict(self) -> dict:
        return {"error": {"code": self.code, "message": self.message}}


def message_for(code: str | None) -> str | None:
    if not code:
        return None
    return MESSAGES.get(code, MESSAGES["INTERNAL"])[1]
