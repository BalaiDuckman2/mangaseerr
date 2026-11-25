# Déploiement de Mangaseerr sur le ZimaBoard

Ce document s'adresse à **l'agent (Claude) qui tourne sur le NAS**, ou à toute personne qui déploie à la main. L'image est déjà publiée : `balaiduckman2/mangaseerr:0.3.6` (linux/amd64). Rien n'est à compiler sur le NAS.

## Règles pour l'agent

- **Ne jamais afficher un secret en clair** dans un message, un log ou une commande partagée : clé API Jackett, mot de passe Deluge, clé API Komga. Les lire depuis les fichiers de config, les reporter dans les variables de la stack Portainer, et ne montrer que les 4 premiers caractères pour confirmer.
- **Ne rien modifier dans la config de Deluge, Jackett ou Komga sans demander à l'utilisateur**. Changer les montages d'un conteneur existant, c'est le recréer : demander d'abord, et expliquer l'impact (torrents en cours, chemins de bibliothèque Komga).
- Conventions du homelab : configs dans `/DATA/AppData/<app>`, médias dans `/media/HDD-Storage/`. Les images custom tournent en `user: "0:0"`, sans PUID/PGID.
- Accès LAN uniquement : **ne pas exposer** le port de Mangaseerr sur Internet sans reverse proxy HTTPS. Mangaseerr a un compte protégé par mot de passe, mais il est prévu pour le LAN.

## Étape 1 — Relever l'existant

```bash
docker ps --format '{{.Names}}\t{{.Image}}\t{{.Ports}}' | grep -i -E 'jackett|deluge|komga'
```

Montages de chaque conteneur (chemin hôte → chemin conteneur) :

```bash
for c in deluge komga jackett; do echo "== $c"; docker inspect "$c" --format '{{range .Mounts}}{{.Source}} -> {{.Destination}}{{"\n"}}{{end}}'; done
```

(Adapter les noms de conteneurs à ce que liste `docker ps`.)

Noter :
- l'IP LAN du NAS (`hostname -I`). Mangaseerr joint les services par `http://<IP_NAS>:<port>`, ce qui marche quel que soit le réseau Docker ;
- le dossier où Deluge télécharge, **tel que le voit le conteneur Deluge** (ex. `/downloads/...`) ;
- le dossier que lit Komga, **tel que le voit le conteneur Komga**.

## Étape 2 — Aligner les montages Deluge ↔ Komga (le point critique)

Mangaseerr demande à Deluge de télécharger dans `<racine>/<Titre>/`, la racine étant **un chemin vu par Deluge**. Komga doit voir exactement les mêmes fichiers. Le plus simple et le plus fiable est un **même chemin dans les deux conteneurs** :

```yaml
# Deluge
volumes:
  - /media/HDD-Storage/Manga:/media/HDD-Storage/Manga
# Komga
volumes:
  - /media/HDD-Storage/Manga:/media/HDD-Storage/Manga
```

- **Si le dossier hôte des manga est déjà monté dans les deux conteneurs** (même avec des chemins internes différents), rien à changer. Noter les deux chemins internes : la racine Mangaseerr = chemin côté Deluge, et la bibliothèque Komga pointe sur le chemin côté Komga. L'association se fera à la main dans Réglages.
- **Sinon**, proposer à l'utilisateur d'ajouter le montage manquant. Montrer le diff de la stack Portainer concernée et attendre son accord avant de redéployer.
- Vérifier que les deux conteneurs voient le même fichier :

```bash
docker exec deluge sh -c 'touch "<chemin_deluge>/.mangaseerr-test"'
docker exec komga ls -la "<chemin_komga>/.mangaseerr-test"
docker exec deluge rm "<chemin_deluge>/.mangaseerr-test"
```

## Étape 3 — Récupérer les informations des services

**Clé API Jackett**, dans la config de Jackett (sans l'afficher) :

```bash
grep -o '"APIKey": *"[^"]*"' /DATA/AppData/jackett/Jackett/ServerConfig.json | head -c 20; echo '…'
```

(Le chemin peut varier : `find /DATA/AppData -name ServerConfig.json -path '*ackett*'`.)

**Identifiants des indexeurs français** : ce sont les noms des fichiers dans `.../Jackett/Indexers/*.json`, sans l'extension. Retenir ceux des trackers français (ex. `yggtorrent`, `sharewood`…) pour `JACKETT_FRENCH_INDEXERS`. Une fois Mangaseerr lancé, Réglages → Indexeurs Jackett les liste aussi.

**Deluge** :
- `DELUGE_PASSWORD` est le mot de passe de la **Web UI**. Le demander à l'utilisateur s'il n'est pas connu ; ne pas le lire dans `web.conf`, où il est haché.
- Plugin Label : `grep -A5 enabled_plugins /DATA/AppData/deluge/core.conf` (chemin à adapter). S'il manque `Label`, proposer à l'utilisateur de l'activer (Web UI → Préférences → Plugins). Sinon, Mangaseerr ignore simplement le label.
- Vérifier que la Web UI est connectée à un démon (Connection Manager).

**Komga** :
- L'utilisateur crée une clé API dans Komga → Compte → **Clés API** (Komga ≥ 1.20). À défaut : `KOMGA_USER` / `KOMGA_PASSWORD`.
- Vérifier qu'une **bibliothèque** pointe sur le dossier des manga (chemin côté Komga). Sinon, l'utilisateur la crée dans Komga → Bibliothèques → Ajouter.
- `KOMGA_PUBLIC_URL` est l'URL que **le navigateur** utilise pour ouvrir Komga (ex. `http://<IP_NAS>:25600`).

## Étape 4 — Déployer la stack

1. Créer le dossier de données :

   ```bash
   mkdir -p /DATA/AppData/mangaseerr
   ```

2. Ouvrir Portainer → **Stacks** → **Add stack** → nom `mangaseerr` → **Web editor**, puis coller [`portainer-stack.yml`](portainer-stack.yml).
3. Dans **Environment variables**, renseigner au minimum :

   | Variable | Exemple |
   |---|---|
   | `JACKETT_URL` | `http://192.168.1.10:9117` |
   | `JACKETT_API_KEY` | (clé relevée à l'étape 3) |
   | `JACKETT_FRENCH_INDEXERS` | `yggtorrent,sharewood` |
   | `DELUGE_URL` | `http://192.168.1.10:8112` |
   | `DELUGE_PASSWORD` | (mot de passe Web UI) |
   | `DELUGE_DOWNLOAD_DIR` | chemin **côté Deluge**, ex. `/media/HDD-Storage/Manga` |
   | `KOMGA_URL` | `http://192.168.1.10:25600` |
   | `KOMGA_PUBLIC_URL` | `http://192.168.1.10:25600` |
   | `KOMGA_API_KEY` | (clé créée par l'utilisateur) |
   | `PORT` | `8080` (ou un port libre du NAS) |

4. **Deploy the stack**.

Si le port 8080 est déjà pris sur le NAS (`ss -ltn | grep :8080`), choisir un autre `PORT`.

## Étape 5 — Vérifications

```bash
docker logs mangaseerr --tail 30
```

On attend `Mangaseerr 0.3.6 démarré`. Une variable manquante arrête le conteneur avec un message qui la nomme.

```bash
docker inspect mangaseerr --format '{{.State.Health.Status}}'
```

On attend `healthy` après ~30 s.

```bash
curl -s http://127.0.0.1:8080/api/status | python3 -m json.tool
```

Chaque service doit être `"ok": true`. Sinon, le `message` dit quoi corriger.

Puis, dans le navigateur (`http://<IP_NAS>:8080`) :

- [ ] Au premier accès, l'écran **« Créer le compte »** s'affiche. C'est **l'utilisateur** qui choisit son identifiant et son mot de passe ; l'agent ne doit pas les créer à sa place.

- [ ] Réglages → état des services : tout en vert.
- [ ] Réglages → indexeurs Jackett : les indexeurs français sont en gras (déjà déclarés).
- [ ] Réglages → dossier racine `DELUGE_DOWNLOAD_DIR` présent et **associé à la bibliothèque Komga** (suggestion automatique si les chemins sont identiques, sinon choisir dans la liste).
- [ ] Chercher une série courte et récente, ouvrir sa fiche : des résultats VF apparaissent.
- [ ] « Meilleur résultat » ou « Envoyer » : le torrent apparaît dans Deluge, dans `<racine>/<Titre>/`, avec le label `mangaseerr`.
- [ ] Demandes : la progression avance toute seule (rafraîchissement toutes les 5 s).
- [ ] Après la fin du téléchargement (≤ ~2 min) : « Dans Komga » + bouton « Ouvrir dans Komga » qui ouvre la bonne série.
- [ ] Mettre en attente une série sans résultat, puis « Relancer maintenant » : la date et le résultat de la tentative s'affichent.

## Mise à jour

Depuis la 0.3.6, l'image est publiée sur Docker Hub par GitHub (tag `v<version>` sur le dépôt) : plus besoin de la construire sur le NAS ni de la pousser depuis le PC. Pour une nouvelle version, changer le tag `image:` dans la stack (ex. `0.3.6`) puis **Update the stack** avec « Re-pull image », une fois l'image visible sur Docker Hub. Les données dans `/DATA/AppData/mangaseerr` (SQLite et cache des couvertures) sont conservées.

## Dépannage rapide

| Symptôme | Piste |
|---|---|
| `JACKETT_BAD_KEY` | Clé recopiée avec une espace ou régénérée dans Jackett |
| `DELUGE_NO_DAEMON` | Web UI sans hôte connecté (Connection Manager) |
| `DELUGE_AUTH_FAILED` | Mot de passe de la Web UI, pas celui d'un compte du démon |
| « Série introuvable dans Komga après le scan » | Depuis 0.3.3, la série est cherchée par chemin (sous-dossier du torrent compris) pendant ~30 min, puis un nouveau scan est demandé chaque nuit (0.3.4). Si l'erreur reste, Komga ne voit pas le dossier où Deluge a écrit (étape 2) ; corrigez, puis « Scanner maintenant » |
| « Dossier racine non associé à une bibliothèque Komga » | Réglages → associer |
