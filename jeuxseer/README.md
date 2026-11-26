# Jeux Seer

Jeux Seer est la version jeux vidéo de Mangaseerr : on découvre ou cherche un jeu, on clique sur « Demander », on choisit la console, et le jeu part dans Deluge, rangé dans le dossier de sa console. Syncthing le recopie ensuite sur la carte SD de la console portable (pensé pour une AYN Thor sous Android, avec Cocoon comme frontend).

L'interface reprend la logique d'Overseerr : barre latérale, rayons d'affiches, fiche avec grand visuel, fenêtre de demande, page des demandes avec progression.

## Parcours

1. **Découvrir** : rayons IGDB (Populaires, Mieux notés, Sorties récentes, incontournables par console), page **Consoles**, recherche instantanée. Contenu adulte exclu.
2. **Fiche** : jaquette, visuel, note, résumé, développeur, captures, jeux similaires, état par console.
3. **Demander** : choisir la console (seules celles où le jeu est sorti et qui sont activées), Jeux Seer interroge Jackett (`Titre Console` puis `Titre`) et note chaque résultat.
4. **Meilleur résultat** envoie le torrent le mieux noté parmi ceux qui passent le seuil de confiance. On peut aussi en choisir un à la main.
5. **Demandes** : progression Deluge en direct, « Retirer » (garde le jeu) ou « Supprimer » (retire le torrent de Deluge avec le jeu).

## Seuil de confiance

Un résultat est envoyable par « Meilleur résultat » si **toutes** ces conditions sont réunies :

| Condition | Pourquoi |
|---|---|
| Pas une bande-son, un guide, une vidéo, ni une version PC (FitGirl, GOG, Steam…) | Les jeux multi-plateformes sortent sous le même nom sur PC |
| Le nom de release **commence** par le titre du jeu, suivi d'un repère (région, console, format, version) | « Halo » ne prend pas « Halo 2 », « Metroid Prime » ne prend pas « Metroid Prime 2 » |
| La console demandée est nommée (`PS2`, `GameCube`…) ou trahie par une extension propre (`NSP`, `RVZ`, `CIA`, `Z64`…) | Un titre sans console est trop ambigu |
| Pas un romset de centaines de jeux | On demande un seul jeu (les packs passent par « Packs de la console ») |
| Seeders ≥ `AUTO_MIN_SEEDERS` | Sinon le téléchargement risque de ne jamais finir |

Les résultats d'une autre console, PC, sans rapport ou qui ne sont pas des jeux sont masqués par défaut (un bouton les affiche).

## Jeux dans un pack de toute la console

Certains jeux ne se trouvent que dans un romset (« Nintendo 64 No-Intro », « PS1 Redump »…). Dans la fenêtre de demande, l'onglet **Packs de la console** cherche ces packs. « Choisir le jeu » lit la liste des fichiers du `.torrent` et coche le jeu demandé : région France/Europe d'abord, sans les betas ni les démos, avec ses disques et pistes (`.cue` + `.bin`). Un filtre permet de cocher un autre fichier.

Deluge ne télécharge que les fichiers cochés (les autres sont en priorité « ne pas télécharger »). Ils sont renommés pour sortir du dossier du pack et arriver directement dans `<ROMS_DIR>/<console>/`. Un jeu sur plusieurs fichiers rangés dans leur propre dossier garde ce dossier. Plusieurs jeux peuvent venir du même pack : le torrent est partagé, et chaque demande suit l'avancement de ses propres fichiers. « Supprimer » sur l'un d'eux arrête seulement ses fichiers.

Les packs n'ayant qu'un lien magnet ne sont pas pris en charge (leur liste de fichiers n'est pas connue à l'avance). Deluge peut laisser un fichier caché `.<hash>.parts` dans le dossier de la console : ajoutez `.*.parts` aux exclusions Syncthing pour qu'il ne parte pas vers la console.

## Dossiers

Chaque jeu arrive dans `<ROMS_DIR>/<console>/`. Les noms reprennent ceux de la carte SD de la Thor : `nes`, `snes`, `n64`, `gb`, `gbc`, `gba`, `nds`, `n3ds`, `gc`, `Wii`, `wiiu`, `switch`, `Ps1`, `ps2`, `psp`, `psvita`, `mastersystem`, `megadrive`, `gamegear`, `segacd`, `saturn`, `dreamcast`, `pcengine`, `neogeo`, `arcade`, `android`. `PLATFORM_FOLDERS` les renomme (ex. `psp:PSP`), `PLATFORMS` limite les consoles proposées.

Deluge télécharge directement à cet endroit (« déplacer une fois terminé » est désactivé pour ces torrents) : Jeux Seer ne déplace aucun fichier.

## Installation

Stack Portainer et procédure pas à pas (Syncthing compris) : [`deploy/DEPLOIEMENT.md`](deploy/DEPLOIEMENT.md). Variables : [`.env.example`](.env.example).

```bash
cp .env.example .env   # puis remplir
docker compose up -d --build
```

Mot de passe oublié : `docker exec -it jeuxseer python -m app.reset_password`.

## Développement

```bash
pip install -r requirements-dev.txt
python -m pytest -q
```

Même architecture que Mangaseerr (FastAPI + front vanilla sans build, SQLite, compte unique) : `app/core` est pur et testé unitairement, `app/clients` parle aux services (IGDB, Jackett, Deluge), `app/services` porte la logique. Les clients Jackett et Deluge, l'authentification et le décodage des torrents sont repris de Mangaseerr.

## Hors périmètre (V1)

Relance nocturne des jeux sans résultat fiable, remplacement automatique d'un torrent bloqué, état de la synchro Syncthing dans l'interface, installation automatique des `.vpk` Vita.
