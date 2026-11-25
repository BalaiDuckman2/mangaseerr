# Déploiement de Jeux Seer sur le ZimaBoard (+ Syncthing vers la Thor)

Ce document s'adresse à **l'agent (Claude) qui tourne sur le NAS**, ou à toute personne qui déploie à la main. L'image est publiée sur Docker Hub sous `balaiduckman2/jeuxseer:<version>` (linux/amd64) dès qu'un tag `jeuxseer-v<version>` est poussé.

## Règles pour l'agent

- **Ne jamais afficher un secret en clair** : secret IGDB, clé API Jackett, mot de passe Deluge. Ne montrer que les 4 premiers caractères pour confirmer.
- **Ne rien modifier dans Deluge ou Jackett sans demander**. Changer les montages d'un conteneur existant, c'est le recréer : demander d'abord.
- Conventions du homelab : configs dans `/DATA/AppData/<app>`, médias dans `/media/HDD-Storage/`.
- Accès LAN uniquement.

## Étape 1 — Le dossier des ROMs, vu par Deluge

Jeux Seer demande à Deluge de télécharger chaque jeu dans `<ROMS_DIR>/<console>/` (ex. `/media/HDD-Storage/Roms/ps2/`). Deluge doit donc voir ce dossier.

```bash
mkdir -p /media/HDD-Storage/Roms
docker inspect deluge --format '{{range .Mounts}}{{.Source}} -> {{.Destination}}{{"\n"}}{{end}}'
```

- Si `/media/HDD-Storage` (ou `/media/HDD-Storage/Roms`) est déjà monté dans Deluge, noter le chemin **côté conteneur** : c'est `ROMS_DIR`.
- Sinon, proposer d'ajouter `- /media/HDD-Storage/Roms:/media/HDD-Storage/Roms` à Deluge, montrer le diff et attendre l'accord.

## Étape 2 — Identifiants IGDB

IGDB fournit les fiches, jaquettes et la recherche. C'est gratuit :

1. Se connecter sur https://dev.twitch.tv/console/apps (compte Twitch avec la double authentification activée).
2. « Register your application » : nom au choix, URL de redirection `http://localhost`, catégorie « Application Integration », type « Confidential ».
3. « Manage » sur l'application : copier le **Client ID**, puis « New Secret » pour le **Client Secret**.

## Étape 3 — Déployer la stack

Portainer > Stacks > Add stack > Web editor : coller [`portainer-stack.yml`](portainer-stack.yml), puis les variables :

| Variable | Valeur |
|---|---|
| `IGDB_CLIENT_ID`, `IGDB_CLIENT_SECRET` | étape 2 |
| `JACKETT_URL`, `JACKETT_API_KEY` | comme pour Mangaseerr |
| `DELUGE_URL`, `DELUGE_PASSWORD` | comme pour Mangaseerr |
| `ROMS_DIR` | étape 1 (défaut `/media/HDD-Storage/Roms`) |
| `PORT` | `8081` (Mangaseerr occupe déjà 8080) |
| `JACKETT_CATEGORIES` | vide au début ; `1000` (Console) si trop de bruit |

Ouvrir `http://<IP_NAS>:8081`, créer le compte, vérifier que les trois services sont au vert dans Réglages.

## Étape 4 — Syncthing : du NAS vers la carte SD de la Thor

La Thor range ses jeux dans `/storage/4A21-0000/Roms/<console>` (carte SD), lus par Cocoon. Jeux Seer utilise exactement les mêmes noms de dossiers (`Ps1` et `Wii` avec la majuscule, le reste en minuscules). Syncthing recopie donc le dossier du NAS tel quel.

**Sur le NAS** (conteneur `syncthing` de la stack, interface `http://<IP_NAS>:8384`) :

1. Actions > Settings > GUI : définir un identifiant et un mot de passe.
2. « Add Folder » : label `Roms`, Folder ID `roms`, chemin `/media/HDD-Storage/Roms`.
3. Onglet Advanced : **Folder Type = Send Only** (le NAS est la source).

**Sur la Thor** :

1. Installer **Syncthing-Fork** (F-Droid, ou via Obtainium déjà installé sur la Thor).
2. Au premier lancement, accorder **l'accès à tous les fichiers** (nécessaire pour écrire sur la carte SD).
3. Ajouter le NAS comme appareil (scanner le QR code affiché sur le NAS : Actions > Show ID), accepter sur le NAS, puis partager le dossier `roms` avec la Thor.
4. Sur la Thor, accepter le dossier partagé avec le chemin **`/storage/4A21-0000/Roms`** et le type **Receive Only**.
5. Réglages de l'appli : synchroniser seulement en Wi-Fi, et (au choix) seulement en charge.

Points à connaître :

- Les jeux déjà présents sur la Thor mais pas sur le NAS restent en place. Syncthing les signale comme « Locally Changed Items » : c'est normal. **Ne jamais cliquer « Revert Local Changes »** sur la Thor, cela les supprimerait.
- « Supprimer » dans Jeux Seer efface le jeu du NAS, puis Syncthing l'efface de la Thor.
- Si Android refuse l'écriture sur la carte SD, utiliser un dossier de la mémoire interne (ex. `/storage/emulated/0/Roms`, 151 Go libres) et l'ajouter comme dossier de ROMs dans Cocoon.

## Étape 5 — Ajouter les nouveaux dossiers dans Cocoon et les émulateurs

Les dossiers déjà connus de Cocoon (nes, snes, n64, gba, nds, n3ds, gc, Wii, switch, Ps1, ps2, psvita) n'ont rien à changer. Pour une console demandée pour la première fois (ex. `psp`), créer le dossier dans Cocoon et l'indiquer à l'émulateur (PPSSPP lit aujourd'hui `/sdcard/Pssspp/PSP`).

Jeux Vita : Vita3K installe les jeux (`.vpk`) dans sa propre mémoire. Un jeu Vita téléchargé dans `Roms/psvita` s'installe depuis Vita3K (« Install .vpk »).
