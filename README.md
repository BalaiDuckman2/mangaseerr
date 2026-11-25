# Mangaseerr

Mangaseerr est une application auto-hébergée dans l'esprit d'Overseerr/Radarr, pour les **manga en VF**. Elle s'utilise ainsi :

1. Découvrir ou chercher une série (MangaDex).
2. Lancer la recherche de torrents (Jackett) : les résultats VF sont détectés et notés.
3. Envoyer le torrent choisi à Deluge, à la main ou via le bouton « Meilleur résultat ».
4. Suivre la demande jusqu'à la fin du téléchargement.
5. Mangaseerr lance alors un scan Komga et affiche un lien direct vers la série dans Komga.

Une série sans résultat fiable peut être mise **en attente** : sa recherche est relancée automatiquement chaque nuit, avec une requête modifiable depuis la fiche ou la page Demandes.

Si un torrent disparaît de Deluge ou passe en erreur, « Remplacer le torrent » (fiche) ou « Chercher un autre torrent » (Demandes) permet d'en envoyer un autre pour la même demande. L'ancien torrent est retiré de Deluge avec ses fichiers partiels (gardés seulement s'il porte le même nom que le nouveau, qui peut les reprendre).

Quand une série arrive dans Komga, Mangaseerr lui donne son titre (au lieu du nom du dossier du torrent) et le verrouille. Un titre déjà verrouillé à la main dans Komga est laissé tel quel. La clé API Komga doit appartenir à un compte administrateur.

La fiche d'une série demandée montre l'**historique** de la demande : envoi, blocage, remplacement, scan, arrivée dans Komga, relances.

## Compte et sécurité

- **Premier lancement :** l'interface demande de créer le compte unique (identifiant + mot de passe d'au moins 8 caractères). Il n'y a pas de deuxième compte, et pas d'inscription ensuite.
- Le mot de passe est stocké haché (scrypt) dans `/data/mangaseerr.db`. La session est un cookie HttpOnly valable 30 jours.
- Toutes les routes `/api` exigent une session, y compris les couvertures et la documentation de l'API. Seul `/healthz` reste ouvert, pour le HEALTHCHECK.
- Après 10 échecs de connexion en 15 minutes depuis une même IP, les connexions sont bloquées temporairement.
- Changer le mot de passe et se déconnecter : Réglages → Compte. Changer le mot de passe déconnecte les autres appareils.
- **Mot de passe oublié :**

  ```bash
  docker exec -it mangaseerr python -m app.reset_password
  ```

- Contenu adulte exclu partout. `pornographic` n'est jamais demandé à MangaDex. MangaDex range aussi en `erotica` des seinen grand public (Berserk…) : un titre `erotica` n'est gardé que si AniList confirme qu'il n'est pas adulte (`isAdult: false`).

> ⚠️ Mangaseerr reste prévu pour le **réseau local**. Pour l'exposer sur Internet, passez par un reverse proxy en HTTPS avec `TRUST_PROXY=true` (le cookie est alors marqué `Secure` automatiquement, et le blocage après 10 échecs vise l'IP du vrai client, pas celle du proxy), idéalement avec une authentification en plus (Authelia, Authentik…).

## Fonctionnement en bref

| Étape | Détail |
|---|---|
| Découverte | Rayons AniList (Tendances, Populaires, Mieux notés, Séries terminées, En cours) filtrables par genre, manga japonais uniquement, contenu adulte exclu (cache 1 h) ; un clic ouvre la fiche MangaDex correspondante ; recherche sur MangaDex (titres FR), couvertures servies par le backend (cache disque `/data/covers`) |
| Recherche | Jusqu'à 3 requêtes Jackett en parallèle (titre FR, titre anglais, sous-titre distinctif, titre principal), résultats fusionnés : « JoJo no Kimyou na Bouken: Part 7 - Steel Ball Run » trouve « JoJo's Bizarre Adventure - Part 7 Steel Ball Run » |
| Langue | Un résultat est VF si son indexeur est listé dans `JACKETT_FRENCH_INDEXERS` **ou** si son titre contient VF / FR / French. « VOSTFR » n'est jamais considéré comme de la VF |
| Score | Seeders (échelle logarithmique), bonus format (CBZ/CBR/PDF/EPUB) et pack, forte pénalité pour la vidéo |
| Bonne série | Le nom de release doit **commencer** par un titre de la série (FR, principal, alternatif), suivi d'un repère (tome, intégrale, FR, CBZ…) ou de l'auteur : « Akira » n'envoie jamais « Dragon Ball … Akira Toriyama » |
| Seuil de confiance | Bonne série + VF + pas de vidéo + (format **ou** pack) + seeders ≥ `AUTO_MIN_SEEDERS`. Utilisé par « Meilleur résultat » et par la relance nocturne |
| Destination | `<dossier racine>/<Titre de la série>/` : Deluge télécharge directement à cet endroit, Mangaseerr ne déplace aucun fichier |
| Komga | Quand Deluge termine, Mangaseerr scanne la bibliothèque associée au dossier racine, puis confirme que la série est bien visible dans Komga |

Deux façons d'enlever une demande :

- **Retirer** l'enlève de la liste seulement : le torrent et les fichiers restent.
- **Supprimer du disque** retire aussi ses torrents de Deluge avec leurs fichiers (ou demande à Komga de supprimer les fichiers si Deluge n'a plus le torrent), puis Komga oublie la série.

Une série dont vous supprimez le dossier à la main disparaît aussi de Komga toute seule : chaque nuit, Mangaseerr scanne les bibliothèques associées, et toutes les 30 min il vide la corbeille Komga (les séries dont les fichiers ont disparu). Sécurité : si plus de 3 séries (et plus de 10 % de la bibliothèque) disparaissent d'un coup, par exemple un disque démonté, la corbeille n'est pas vidée et un avertissement part dans les logs.

## Installation (stack Portainer)

> Le plus simple : l'image publiée `balaiduckman2/mangaseerr:0.3.6` et la stack [`deploy/portainer-stack.yml`](deploy/portainer-stack.yml). La procédure pas à pas est dans [`deploy/DEPLOIEMENT.md`](deploy/DEPLOIEMENT.md). La suite de cette section décrit la construction depuis les sources.

### 1. Préparer les services existants

**Jackett**
- Copiez la clé API affichée en haut à droite du tableau de bord : elle va dans `JACKETT_API_KEY`.
- Identifiants des indexeurs français : dans Jackett, survolez le bouton « Copy Torznab Feed » d'un indexeur. L'URL contient `/indexers/<identifiant>/`. Une fois Mangaseerr démarré, la page **Réglages** liste aussi tous les identifiants configurés. Exemple : `JACKETT_FRENCH_INDEXERS=yggtorrent,sharewood`.
- Catégories : laissez `JACKETT_CATEGORIES` vide au début. Si vous voyez trop de bruit, restreignez aux catégories livres/comics de vos indexeurs (ex. `7000,7020,8000`).

**Deluge**
- `DELUGE_PASSWORD` est le mot de passe de la **Web UI**.
- Plugin Label : Préférences → Plugins → cochez **Label**. S'il est désactivé, le label est simplement ignoré, avec un avertissement dans les logs.
- La Web UI doit être connectée à un démon. Si ce n'est pas le cas, Mangaseerr tente de se connecter au premier hôte de la liste (Connection Manager).

**Komga** (optionnel)
- Compte → **Clés API** → créez une clé : elle va dans `KOMGA_API_KEY`.
- Créez une bibliothèque qui pointe sur le dossier où Deluge télécharge les manga.

### 2. Aligner les montages de volumes ⚠️

C'est le point qui fait échouer le plus d'installations. Les chemins saisis dans Mangaseerr sont ceux **vus par le conteneur Deluge**, et Komga doit voir les mêmes fichiers. L'idéal est le **même chemin dans les deux conteneurs** :

```yaml
# conteneur Deluge
volumes:
  - /media/HDD-Storage/Manga:/media/HDD-Storage/Manga
# conteneur Komga
volumes:
  - /media/HDD-Storage/Manga:/media/HDD-Storage/Manga
```

Le dossier racine dans Mangaseerr (`/media/HDD-Storage/Manga`) et la racine de la bibliothèque Komga sont alors identiques, et Mangaseerr propose l'association tout seul.

Si les chemins diffèrent (par ex. `/downloads/manga` côté Deluge et `/data/manga` côté Komga), faites l'association **à la main** dans Réglages. Mangaseerr la propose quand le dernier dossier du chemin a le même nom.

### 3. Déployer

Dans Portainer → Stacks → Add stack → **Repository**, ou en ligne de commande sur le NAS, avec ce dépôt :

```bash
cp .env.example .env
```

Remplissez ensuite `.env` (au minimum `JACKETT_URL`, `JACKETT_API_KEY`, `DELUGE_URL`, `DELUGE_PASSWORD`, `DELUGE_DOWNLOAD_DIR`), puis :

```bash
docker compose up -d --build
```

- Les données (SQLite et cache des couvertures) vont dans `/DATA/AppData/mangaseerr`.
- L'image tourne en `user: "0:0"`, sans PUID/PGID.
- Si une variable obligatoire manque, le conteneur s'arrête avec un message qui la nomme : voir `docker logs mangaseerr`.

Avec l'éditeur web de Portainer, collez `docker-compose.yml` et saisissez les variables dans « Environment variables » au lieu d'utiliser `env_file`.

### 4. Premier lancement

1. Ouvrez `http://<IP_NAS>:8080`.
2. **Réglages** :
   - vérifiez l'état des services ;
   - associez chaque dossier racine à sa bibliothèque Komga ;
   - si besoin, ajoutez d'autres dossiers racine (« Shonen », « Seinen »…).
3. Le dossier racine initial vient de `DELUGE_DOWNLOAD_DIR`.

## Checklist de vérification

- [ ] `docker logs mangaseerr` : `Mangaseerr … démarré`, aucune erreur de configuration.
- [ ] `docker ps` : le conteneur est `healthy`.
- [ ] Réglages → état des services : Jackett, Deluge, MangaDex et Komga en vert. Sinon, le message indique quoi corriger.
- [ ] Réglages → indexeurs Jackett : vos indexeurs français sont marqués « FR ».
- [ ] Réglages → chaque dossier racine est associé à une bibliothèque Komga.
- [ ] Rechercher une série, ouvrir la fiche : des résultats VF apparaissent.
- [ ] « Meilleur résultat » (ou un choix manuel) : le torrent apparaît dans Deluge, dans `<racine>/<Titre>/`, avec le label.
- [ ] Demandes : la progression se met à jour toute seule.
- [ ] Dans les ~2 minutes après la fin du téléchargement : état « Disponible dans Komga » et bouton « Ouvrir dans Komga » fonctionnel.
- [ ] Mettre en attente une série introuvable, puis cliquer « Relancer maintenant » : la date et le résultat de la tentative s'affichent.

## Dépannage

| Message | Cause probable |
|---|---|
| Clé API Jackett invalide | Clé recopiée avec une espace, ou régénérée dans Jackett |
| Aucun démon Deluge connecté | La Web UI n'a pas d'hôte (Connection Manager), ou deluged est arrêté |
| Mot de passe Deluge refusé | C'est le mot de passe de la Web UI, pas celui d'un compte du démon |
| Dossier racine non associé à une bibliothèque Komga | Réglages → associer le dossier |
| Série introuvable dans Komga après le scan | Mangaseerr cherche la série par son chemin (y compris le sous-dossier créé par le torrent), puis par titre, pendant ~30 min ; un nouveau scan est redemandé chaque nuit. Si l'erreur reste : Komga ne voit pas le même dossier que Deluge (voir « Aligner les montages ») ; corrigez, puis « Scanner maintenant » |
| Limite MangaDex atteinte | Attendez quelques secondes ; Mangaseerr limite déjà le débit à ~5 requêtes/s |

Les détails techniques sont dans les logs (`LOG_LEVEL=DEBUG` pour plus de détails). Les clés API n'y apparaissent jamais.

## Variables d'environnement

Voir [`.env.example`](.env.example). Les variables Komga sont optionnelles : sans `KOMGA_URL`, toutes les fonctions Komga sont désactivées.

## Développement

```bash
pip install -r requirements-dev.txt
pytest
```

Sans Python 3.12 en local, les tests tournent dans Docker :

```bash
docker run --rm -v "$PWD:/src" -w /src python:3.12-slim sh -c "pip install -q -r requirements-dev.txt && pytest -q"
```

Les tests tournent sur GitHub à chaque push et pull request (`.github/workflows/ci.yml`).

### Publier une version

1. Mettre la nouvelle version dans `app/__init__.py`, `Dockerfile` (`ARG VERSION`) et `deploy/portainer-stack.yml`.
2. Une fois la PR fusionnée, créer le tag `v<version>` sur `main` (GitHub → Releases → « Draft a new release », ou `git tag v0.3.6 && git push origin v0.3.6`).
3. GitHub construit l'image et la publie sur Docker Hub (`balaiduckman2/mangaseerr:<version>` et `:latest`). Il faut le secret `DOCKERHUB_TOKEN` dans le dépôt.

Architecture : [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md). Les modules de détection et de score (`app/core/`) sont purs et testés sans I/O.
