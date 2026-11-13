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
    "JACKETT_ERROR": (502, "Jackett a renvoyé une erreur. Détails dans les logs de Mangaseerr."),
    "TORRENT_DOWNLOAD_FAILED": (502, "Impossible de récupérer le fichier .torrent depuis Jackett. Essayez un autre résultat."),
    # Deluge
    "DELUGE_UNREACHABLE": (502, "Deluge est injoignable. Vérifiez DELUGE_URL (Web UI, port 8112 par défaut)."),
    "DELUGE_AUTH_FAILED": (502, "Mot de passe Deluge refusé. Vérifiez DELUGE_PASSWORD (mot de passe de la Web UI)."),
    "DELUGE_NO_DAEMON": (502, "La Web UI Deluge n'est connectée à aucun démon. Ouvrez Deluge > Connection Manager et connectez un hôte."),
    "DELUGE_DUPLICATE": (409, "Ce torrent est déjà présent dans Deluge."),
    "DELUGE_ERROR": (502, "Deluge a renvoyé une erreur. Détails dans les logs de Mangaseerr."),
    # MangaDex
    "MANGADEX_UNAVAILABLE": (502, "MangaDex est indisponible pour le moment. Réessayez dans quelques minutes."),
    "MANGADEX_RATE_LIMITED": (503, "Limite de requêtes MangaDex atteinte. Patientez quelques secondes puis réessayez."),
    "SERIES_NOT_FOUND": (404, "Série introuvable sur MangaDex."),
    "ADULT_CONTENT": (404, "Contenu adulte : cette série est exclue de Mangaseerr."),
    "ANILIST_UNAVAILABLE": (502, "AniList est indisponible : la découverte est vide pour le moment. La recherche reste disponible."),
    "NOT_ON_MANGADEX": (404, "Cette série n'a pas de fiche MangaDex correspondante : utilisez la recherche par titre."),
    # Demandes
    "TOKEN_EXPIRED": (410, "Les résultats de recherche ont expiré. Relancez la recherche de torrents."),
    "ALREADY_REQUESTED": (409, "Cette série est déjà demandée (ou ce torrent a déjà été envoyé)."),
    "NO_TRUSTED_RESULT": (422, "Aucun résultat VF fiable : choisissez un torrent manuellement ou mettez la série en attente."),
    "REQUEST_NOT_FOUND": (404, "Demande introuvable (peut-être déjà retirée)."),
    "NOT_COMPLETED": (409, "Le téléchargement n'est pas encore terminé."),
    "REPLACE_AVAILABLE": (409, "Cette série est déjà disponible dans Komga : il n'y a pas de torrent à remplacer."),
    "QUERY_EMPTY": (400, "La requête de recherche ne peut pas être vide."),
    # Dossiers racine
    "ROOT_NOT_FOUND": (404, "Dossier racine introuvable."),
    "ROOT_IN_USE": (409, "Ce dossier racine est utilisé par des demandes. Retirez-les d'abord."),
    "ROOT_EXISTS": (409, "Ce dossier racine existe déjà."),
    "ROOT_INVALID": (400, "Le chemin doit être absolu (commencer par /) tel que vu par le conteneur Deluge."),
    "NO_ROOT": (409, "Aucun dossier racine n'est défini. Ajoutez-en un dans Réglages."),
    # Komga
    "KOMGA_DISABLED": (409, "Komga n'est pas configuré (KOMGA_URL vide)."),
    "KOMGA_UNREACHABLE": (502, "Komga est injoignable. Vérifiez KOMGA_URL et que le conteneur Komga tourne."),
    "KOMGA_BAD_KEY": (502, "Authentification Komga refusée. Vérifiez KOMGA_API_KEY (ou KOMGA_USER / KOMGA_PASSWORD)."),
    "KOMGA_NO_LIBRARY": (409, "Ce dossier racine n'est associé à aucune bibliothèque Komga. Associez-le dans Réglages."),
    "KOMGA_SERIES_NOT_FOUND": (404, "Série introuvable dans Komga après le scan. Vérifiez que Komga voit le même dossier que Deluge, puis « Scanner maintenant »."),
    "KOMGA_ERROR": (502, "Komga a renvoyé une erreur. Détails dans les logs de Mangaseerr."),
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
    "INTERNAL": (500, "Erreur interne. Détails dans les logs de Mangaseerr."),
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
