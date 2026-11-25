# Mangaseerr — Architecture (V1, à valider)

## 1. Arborescence

```
mangarr/
├── app/
│   ├── main.py              # FastAPI, lifespan (DB, client httpx, tâches de fond), montage /static
│   ├── config.py            # lecture + validation des variables d'env, erreurs claires au démarrage
│   ├── db.py                # aiosqlite, migrations versionnées (table meta.schema_version)
│   ├── errors.py            # AppError(code, message FR, http_status) + handler FastAPI
│   ├── http.py              # client httpx partagé, timeouts explicites, RateLimiter (token bucket)
│   ├── core/                # ⚠ modules PURS, sans I/O → testables unitairement
│   │   ├── scoring.py       # is_vf, detect_format, is_pack, is_video, score, passes_threshold, badges
│   │   ├── titles.py        # normalize() (minuscules, sans accents/ponctuation), pick_titles()
│   │   ├── paths.py         # sanitize_folder_name(), destination(root, title)
│   │   ├── torznab.py       # parse XML Torznab → list[TorrentResult]
│   │   ├── bencode.py       # décodage minimal + calcul infohash d'un .torrent
│   │   └── ttl_cache.py     # cache TTL générique (résultats Jackett, listes MangaDex, séries Komga)
│   ├── clients/             # un client par service externe, lève des AppError typées
│   │   ├── mangadex.py      # search, popular, recent, get_manga, cover (rate-limit 5 req/s, 429)
│   │   ├── jackett.py       # search(q, cats), indexers(), caps()
│   │   ├── deluge.py        # JSON-RPC /json, session cookie, relogin auto, connect démon, label
│   │   └── komga.py         # libraries, scan, search_series, list_all_series (X-API-Key ou basic)
│   ├── services/            # logique métier, orchestre clients + DB
│   │   ├── catalog.py       # découverte/recherche/fiche + annotation d'état (demande, Komga)
│   │   ├── torrents.py      # recherche Jackett + scoring + tokens opaques
│   │   ├── requests.py      # envoi Deluge, doublons, état fusionné avec Deluge, suppression
│   │   ├── watchlist.py     # mise en attente, relance (unitaire et nocturne)
│   │   ├── komga_sync.py    # fin de téléchargement → scan → confirmation
│   │   └── status.py        # santé des services
│   ├── tasks.py             # boucles asyncio : nightly_search(), completion_watcher()
│   └── api/                 # routers FastAPI (fins, sans logique)
│       ├── catalog.py  torrents.py  requests.py  watchlist.py
│       └── settings.py  status.py  covers.py
├── static/                  # front vanilla, ES modules, sans build
│   ├── index.html
│   ├── css/  (tokens.css, base.css, components.css)
│   ├── fonts/               # polices auto-hébergées (woff2)
│   └── js/   (app.js routeur hash, api.js, views/*.js, components/*.js)
├── tests/                   # pytest + pytest-asyncio + respx, fixtures XML/JSON
├── DESIGN.md                # paire de polices + palette restreinte (règle anti AI-slop)
├── Dockerfile  docker-compose.yml  .env.example  .dockerignore
├── requirements.txt  requirements-dev.txt   # versions figées
└── README.md
```

## 2. Routes API

| Méthode | Route | Rôle |
|---|---|---|
| GET | `/api/discover/{popular\|recent}?offset=` | Grilles d'accueil (cache 1 h), annotées avec l'état |
| GET | `/api/search?q=&offset=` | Recherche MangaDex, annotée, par pages de 24 ; `next_offset` (ou `null`) pour « Afficher plus » |
| GET | `/api/series/{mangadex_id}` | Fiche : titres, résumé FR/EN, statut, année, dernier tome, état demande, correspondance Komga (+ lien) |
| GET | `/api/series/{id}/torrents?q=` | Recherche Jackett (requête par défaut = titre FR sinon principal). Retourne **tous** les résultats triés (`token`, titre, taille, seeders, leechers, date, indexeur, score, badges, `vf`, `trusted`, `discarded`) + `hidden`/`total` + `best: {token}` ou `best: null, reason: "…"`. Les `discarded` (autre langue, autre série) sont masqués par l'interface, qui filtre localement ; `all_languages` est ignoré |
| POST | `/api/requests` | `{token, root_folder_id, mode: "manual"\|"best", replace?}` — en mode `best`, le backend revérifie que le token est bien le meilleur et passe le seuil. `replace: true` remplace le torrent d'une demande déjà envoyée (non terminée) : nouvel infohash, statut `sent`, suivi Komga remis à zéro ; l'ancien torrent reste dans Deluge. Sans `replace` : `ALREADY_REQUESTED` ; demande terminée : `REPLACE_AVAILABLE`. Sans dossier racine (id absent ou ≤ 0 et aucun défaut) : `NO_ROOT` |
| GET | `/api/requests` | `{active: [...], waiting: [...]}` ; actifs fusionnés avec **un seul** `core.get_torrents_status` |
| GET | `/api/requests/{id}` | Une demande avec son état Deluge (bloc « demande en cours » de la fiche) |
| POST | `/api/requests/clear-available` | « Retirer les terminées » : `{removed: n}` |
| DELETE | `/api/requests/{id}` | Retire de la liste (ne touche pas Deluge) |
| POST | `/api/requests/{id}/scan` | « Scanner maintenant » |
| POST | `/api/watchlist` | `{mangadex_id, root_folder_id, query?}` — mettre en attente |
| PATCH | `/api/watchlist/{id}` | `{query}` — modifier la requête de relance d'une série en attente |
| POST | `/api/watchlist/{id}/retry` | « Relancer maintenant » |
| GET/POST | `/api/roots` | Lister / ajouter un dossier racine |
| PATCH/DELETE | `/api/roots/{id}` | Défaut, bibliothèque Komga associée / supprimer (refusé s'il est utilisé par une demande active) |
| GET | `/api/komga/libraries` | Bibliothèques + suggestions d'association |
| GET | `/api/config` | Config lue de l'env, secrets masqués, `komga_enabled` |
| GET | `/api/status` | Santé Jackett / Deluge / MangaDex / Komga (timeout court, checks en parallèle) |
| GET | `/api/covers/{manga_id}/{file}` | Proxy couverture `.512.jpg`, cache disque `/data/covers` (params validés par regex → pas de SSRF ni path traversal) |
| GET | `/healthz` | HEALTHCHECK Docker (process + DB, ne dépend pas des services externes) |

Erreurs : JSON `{"error": {"code": "DELUGE_AUTH_FAILED", "message": "Mot de passe Deluge refusé. Vérifie DELUGE_PASSWORD."}}`. Détails techniques uniquement dans les logs.

## 3. Schéma SQLite

**Choix : une seule table `requests` porte aussi les séries « en attente »** (statut `waiting`). Ça rend la règle « une seule demande active par série » triviale (UNIQUE) et le passage attente → envoyée est un simple UPDATE.

```sql
CREATE TABLE root_folders (
  id                 INTEGER PRIMARY KEY,
  path               TEXT NOT NULL UNIQUE,      -- chemin vu par le conteneur Deluge
  is_default         INTEGER NOT NULL DEFAULT 0,
  komga_library_id   TEXT,                      -- NULL = non associé
  komga_library_name TEXT,
  created_at         TEXT NOT NULL
);
CREATE UNIQUE INDEX one_default ON root_folders(is_default) WHERE is_default = 1;

CREATE TABLE requests (
  id               INTEGER PRIMARY KEY,
  mangadex_id      TEXT NOT NULL UNIQUE,        -- 1 demande max par série
  title            TEXT NOT NULL,               -- titre affiché (FR sinon principal)
  folder_name      TEXT NOT NULL,               -- titre nettoyé
  cover_file       TEXT,
  root_folder_id   INTEGER NOT NULL REFERENCES root_folders(id),
  destination      TEXT NOT NULL,               -- <racine>/<folder_name>/
  status           TEXT NOT NULL,               -- voir §4
  source           TEXT,                        -- 'manual' | 'auto'
  search_query     TEXT,
  -- torrent envoyé
  infohash         TEXT UNIQUE,                 -- NULL tant que waiting ; refus si déjà pris par une autre demande (un torrent déjà dans Deluge est repris)
  torrent_title    TEXT, indexer TEXT, size_bytes INTEGER,
  content_name     TEXT,                        -- nom du torrent dans Deluge (sous-dossier s'il a plusieurs fichiers), noté à la fin du téléchargement
  -- relance
  last_search_at   TEXT, last_search_result TEXT,   -- ex. "12 résultats, aucun fiable (meilleur : 0 seeders)"
  -- Komga
  scan_requested_at TEXT, scan_checks INTEGER DEFAULT 0,
  komga_series_id  TEXT,
  komga_error      TEXT,                        -- code : KOMGA_NO_LIBRARY, KOMGA_SERIES_NOT_FOUND…
  created_at TEXT NOT NULL, sent_at TEXT, completed_at TEXT, updated_at TEXT NOT NULL
);

CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT);  -- schema_version
```

Au premier démarrage : si `root_folders` est vide → insertion de `DELUGE_DOWNLOAD_DIR` comme défaut.

## 4. Machine à états d'une demande

```
             mettre en attente
   (fiche) ─────────────────────▶ waiting ──relance OK (auto)──┐
      │                              │                          │
      │ envoi manuel / meilleur      │ envoi manuel depuis la   │
      ▼                              ▼ fiche                    ▼
                          sent  (torrent ajouté à Deluge)
                            │ vu dans Deluge, progress < 100
                            ▼
                       downloading
                            │ is_finished / progress = 100
                            ▼
                        completed ──(Komga désactivé)──▶ reste completed (terminal)
                            │      ──(racine sans bibliothèque)──▶ completed + komga_error=KOMGA_NO_LIBRARY
                            │ POST /libraries/{id}/scan (une seule fois)
                            ▼
                        scanning ──série trouvée──▶ available (komga_series_id, lien)
                            │
                            └─ N vérifications sans succès ─▶ completed + komga_error=KOMGA_SERIES_NOT_FOUND
                                                             (« Scanner maintenant » → scanning)
```

- États **persistés** : `waiting, sent, downloading, completed, scanning, available`.
- États **live** (calculés à l'affichage depuis Deluge, non stockés) : en pause, seed, erreur Deluge, **introuvable dans Deluge**, progression, vitesse, ETA. Un torrent introuvable ou en erreur depuis STALL_TIMEOUT_HOURS est traité comme bloqué et remplacé. Deux séries au même nom de dossier dans une racine reçoivent des dossiers distincts (suffixe titre principal ou identifiant MangaDex).
- `sent → downloading → completed` est avancé par la tâche de surveillance (et opportunément par `GET /api/requests`).
- **Téléchargement bloqué** (live `stalled`) : Deluge dit « Downloading » mais `total_done` n'a pas augmenté depuis `STALL_TIMEOUT_HOURS` (6 h par défaut ; le chronomètre est figé en pause, file d'attente ou vérification). Deluge ne signale jamais ce cas (plus aucun seeder, magnet sans métadonnées). `done_bytes`/`progress_at` mémorisent la dernière progression, `stalled_at` le blocage. La surveillance cherche alors **une fois** un autre torrent qui passe le seuil de confiance, hors torrents déjà essayés (`tried_hashes`) : trouvé → envoi en remplacement (`replace`), l'ancien torrent est mis en pause (pas supprimé) ; sinon `last_search_result` l'explique et la relance nocturne réessaie chaque nuit. Le blocage est levé dès que des données arrivent.
- Erreurs d'envoi (Deluge injoignable, token expiré…) : pas de demande créée, erreur renvoyée à l'UI. En relance nocturne : la série reste `waiting` et `last_search_result` décrit l'échec.

## 5. Tâches de fond (asyncio, lancées dans le lifespan)

1. **`completion_watcher`** — toutes les 60 s :
   - un `core.get_torrents_status` pour toutes les demandes `sent/downloading/completed/scanning` ;
   - transitions de statut ; pour chaque `completed` sans scan → POST scan sur la bibliothèque associée (une fois) ;
   - pour chaque `scanning` : recherche Komga par chemin sous la racine de la bibliothèque (dossier de la série, sous-dossier du torrent `content_name` en priorité), puis par nom de dossier et titre normalisé, ces deux derniers seulement après 5 vérifications (une ancienne série du même titre ne doit pas être prise avant la fin du scan) ; max **30 vérifications** (≈ 30 min) avant `KOMGA_SERIES_NOT_FOUND`. La relance nocturne redemande un scan pour ces demandes. Pas de `sleep` dédié par demande : on réutilise le tick.
2. **`nightly_search`** — calcule la prochaine occurrence de `AUTO_SEARCH_HOUR` dans `TZ` (zoneinfo), dort, puis relance chaque série `waiting`, puis chaque téléchargement bloqué, avec **15 s** entre deux requêtes Jackett.
- Chaque boucle est protégée (try/except + log, jamais de crash du process) et annulée proprement à l'arrêt.
- Un `asyncio.Lock` par série empêche « Relancer maintenant » et la relance nocturne de s'exécuter en même temps.

## 6. Points clés de la logique

**Tokens de résultats** : `torrents.py` stocke chaque résultat (avec le lien Jackett contenant l'apikey) dans un `TTLCache` 30 min sous une clé `secrets.token_urlsafe(16)`. Le front ne voit que le token. Token absent → `TOKEN_EXPIRED` (« Les résultats ont expiré, relance la recherche »).

**Téléchargement du .torrent** : GET avec `follow_redirects=False`, on suit à la main (max 5) ; `Location: magnet:` → `core.add_torrent_magnet` ; contenu bencodé → `core.add_torrent_file(name, b64, options)` ; seul `magneturl` disponible → magnet. Infohash pris dans le retour Deluge (fallback : `infohash` Torznab / calcul bencode) → contrôle doublon **avant** l'envoi.

**Deluge** : `auth.login` → cookie conservé dans le client ; réponse d'erreur « Not authenticated » → relogin + 1 retry. `web.connected` faux → `web.get_hosts` → `web.connect` sur le premier hôte. Label : si `Label` ∈ `core.get_enabled_plugins` → `label.add` (ignore « existe déjà ») + `label.set_torrent`, sinon warning log.

**Score (pur)** :
- `20 × log10(1 + seeders)` ; +15 format CBZ/CBR/PDF/EPUB ; +10 pack (`intégrale|complete|T\d+\s*-\s*T?\d+|Vol\.?\s*\d+\s*-\s*\d+`…) ; −100 vidéo (`1080p|720p|x26[45]|HEVC|S\d+E\d+|épisode|VOSTFR`…).
- **VF** = indexeur ∈ `JACKETT_FRENCH_INDEXERS` OU mot `VF|VFF|FRENCH|FR` isolé ; `VOSTFR`/`VOST` ne déclenche jamais la VF par mot-clé (`\bFR\b` ne matche pas dans « VOSTFR »).
- **Seuil de confiance** : VF ∧ ¬vidéo ∧ (format ∨ pack) ∧ seeders ≥ `AUTO_MIN_SEEDERS`. Raison : l'envoi auto n'a pas d'humain pour relire le titre ; on exige donc la langue, l'absence de vidéo, **un signal positif que c'est bien un manga** (un titre sans format ni pack est trop ambigu) et des seeders pour qu'il se télécharge vraiment. `passes_threshold` renvoie aussi la raison de l'échec (affichée sur le bouton désactivé).

**Komga** : désactivé si `KOMGA_URL` vide (services renvoient `None`, aucun bandeau). Cache 10 min des séries (`{titre_normalisé: id}`). Correspondance série MangaDex ↔ Komga : titre FR et titre principal normalisés. Suggestion d'association racine ↔ bibliothèque : égalité de chemin, sinon égalité du dernier segment (avec avertissement montages Docker).

**MangaDex** : User-Agent `Mangaseerr/0.1 (+self-hosted)`, token bucket 5 req/s, sur 429 attente `X-RateLimit-Retry-After` (≤ 5 s) puis 1 retry, sinon `MANGADEX_RATE_LIMITED`. `contentRating[]=safe,suggestive,erotica`, `includes[]=cover_art`.

## 7. Front

- SPA vanilla à routage par hash : `#/` découverte, `#/search?q=`, `#/series/:id` (`?replace=1` : ouvre directement la recherche de remplacement), `#/requests` (`?focus=<id>` : fait défiler jusqu'à la demande et la met brièvement en évidence), `#/settings`.
- Fiche d'une série déjà envoyée : bloc « demande en cours » (frise, progression, liens) rafraîchi toutes les 5 s via `GET /api/requests/{id}` ; Jackett n'est interrogé que si l'on choisit « Remplacer le torrent ». Fermer la fiche (lien ou Échap) revient en arrière dans l'historique quand elle a été ouverte depuis la grille.
- Demandes : sections En cours / Terminées (repliable) / En attente, mises à jour ligne par ligne sans casser un bouton armé, une édition ou le focus.
- Grilles d'affiches (`grid-template-columns: repeat(auto-fill, minmax(…))`), pastille d'état sur chaque affiche, `prefers-color-scheme`, polling 5 s sur Demandes uniquement si `document.visibilityState === "visible"`.
- Bandeau de statut global (appel `/api/status` au chargement puis toutes les 60 s).
- Univers visuel « Bandeau (obi) » choisi via Impeccable ; tokens et règles dans `DESIGN.md`. Polices Archivo (condensée) + Figtree **chargées depuis Google Fonts** (et non auto-hébergées comme prévu initialement) ; sans Internet côté navigateur, repli sur les polices système.

## 10. Décisions prises pendant l'implémentation

- 0.3.6 : un passage de surveillance lit chaque bibliothèque Komga une seule fois (`KomgaView`). Une série devenue disponible reçoit le titre de la demande dans Komga, verrouillé (`komga_titled` : 1 fait ou verrouillé à la main, -1 clé sans droit d'écriture ; rattrapage toutes les 30 min). Toutes les 30 min, la corbeille Komga des bibliothèques associées est vidée (séries `deleted`), sauf si plus de max(3, 10 %) des séries ont disparu ; les demandes disponibles liées sont retirées et leur torrent retiré de Deluge (sans fichiers). La relance nocturne scanne chaque bibliothèque associée. Un remplacement retire l'ancien torrent de Deluge avec ses fichiers (sauf même nom de torrent). `DELETE /api/requests/{id}?files=true` supprime torrents et fichiers (Deluge, sinon `DELETE /api/v1/series/{id}/file` de Komga) puis scanne. Table `request_events` : historique d'une demande, renvoyé par `GET /api/requests/{id}` (`events`). Chaque migration SQLite tourne dans une transaction. `TRUST_PROXY` active les en-têtes X-Forwarded-* d'uvicorn.

- Komga : `POST /api/v1/series/list?unpaged=true` (repli `GET /api/v1/series` si 404/405). La confirmation après scan liste les séries de la bibliothèque et compare le nom du dossier, puis le titre normalisé.
- VOSTFR sur indexeur français : reste « VF » (indexeur) mais la pénalité vidéo l'empêche de passer le seuil.
- « Récemment ajoutés » : filtre `hasAvailableChapters=true`.
- « Meilleur résultat » = le mieux noté **parmi ceux qui passent le seuil** (le serveur revérifie en mode `best`).
- Les affiches d'une demande perdue ou en erreur dans Deluge portent un bandeau rouge (un appel Deluge mis en cache 20 s).

## 8. Dépendances (figées au moment de l'implémentation, après vérification context7)

`fastapi`, `uvicorn[standard]`, `httpx`, `aiosqlite`, `pydantic-settings` ; dev : `pytest`, `pytest-asyncio`, `respx`.

## 9. Points incertains / à trancher

1. **Recherche de séries Komga** : `GET /api/v1/series?search=` est déprécié au profit de `POST /api/v1/series/list` dans Komga 1.x → je vérifierai via context7 et viserai l'endpoint récent (avec repli).
2. **Jackett « all »** : format exact des erreurs (clé invalide = `<error code="100">`, aucun indexeur configuré) à confirmer. Je compte utiliser `t=indexers&configured=true` pour le statut et pour **afficher dans Réglages la liste des identifiants d'indexeurs** (aide à remplir `JACKETT_FRENCH_INDEXERS`).
3. **VOSTFR sur un indexeur français** : je propose qu'il reste « VF » via l'indexeur mais soit éliminé par la pénalité vidéo. OK ?
4. **« Récemment ajoutés »** (`order[createdAt]=desc`) remonte beaucoup de séries obscures sans chapitres. Filtrer avec `hasAvailableChapters=true` ?
5. **Terminé** = `is_finished` Deluge (couvre « Seeding » et un torrent mis en pause après 100 %).
6. **Plusieurs hôtes Deluge** : connexion au premier hôte en ligne de `web.get_hosts`.
7. **Série déjà « disponible »** : pour la redemander, il faut d'abord la retirer de la liste (contrainte UNIQUE). Suffisant pour la V1 ?
8. **Suppression d'un dossier racine** utilisé par une demande non terminée → refusée avec message.
- 0.3.0 : découverte sur **AniList** (popularité réelle ; MangaDex reflète surtout son propre public). Correspondance AniList → MangaDex par `links.al` de la fiche MangaDex, mise en cache dans `anilist_map`.
- 0.3.0 : `core/matching.py` vérifie que le nom de release commence par un titre de la série ; titres et auteurs sont enregistrés avec la demande (`match_terms`) pour la relance nocturne.
