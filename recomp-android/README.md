# Portier

Un launcher Android, pensé pour la manette, pour les **ports natifs** de jeux (décompilations et
recompilations statiques : Ship of Harkinian, Starship, Ghostship, zelda3, Banjo Recompiled…).
Conçu pour l'AYN Thor, il marche sur n'importe quel appareil Android 8+ arm64.

Sur Android, chaque port est publié par son auteur comme un APK dans les releases GitHub de son
dépôt. Portier rassemble ces ports dans un seul catalogue :

- **Catalogue** de 23 ports (N64, SNES, GBA, Game Boy, PS1, XBLA), marqués « Vérifié » ou « Expérimental ».
- **Installation et mises à jour** : Portier lit la dernière release GitHub, choisit l'APK arm64,
  le télécharge et le passe à l'installeur Android. Les mises à jour d'un port installé par Portier
  se font ensuite sans confirmation (Android 12+).
- **Ta ROM** : tu choisis une fois ton dossier de ROMs (ex. `Carte SD › Roms`). Portier lit l'en-tête
  des fichiers dans `n64/`, `snes/`, `gba/`, `gb/`, `Ps1/`… et te dit quel fichier choisir quand le
  port te demande ta ROM au premier lancement. Il peut aussi calculer le SHA-1 pour le comparer au
  README du port. Le dossier est lu en lecture seule.
- **Lancement** direct, ou depuis Cocoon / Daijisho : chaque port reste une app Android normale.

Portier ne fournit ni ne télécharge aucune ROM ni donnée de jeu : chaque port demande une copie de
ton propre jeu.

## Commandes à la manette

| Touche | Action |
| --- | --- |
| Croix directionnelle / stick | Se déplacer |
| A | Ouvrir / valider |
| B | Retour |
| L1 / R1 | Changer de filtre (Tous, Installés, Mises à jour, N64, Autres) |
| Y | Actualiser le catalogue |

## Installer Portier

1. Télécharge `Portier-<version>.apk` : dans les artefacts de l'action « Portier » d'une PR ou de
   `main`, ou dans la release GitHub d'un tag `portier-v<version>`.
2. Ouvre-le sur le Thor et autorise l'installation depuis le gestionnaire de fichiers.
3. Au premier « Installer » d'un port, Android demande d'autoriser Portier à installer des apps.

Sans jeton, l'API GitHub limite à 60 requêtes par heure, soit environ deux actualisations complètes.
Un jeton GitHub sans aucune permission (Settings › Developer settings › Fine-grained tokens), saisi
dans les réglages, relève la limite à 5 000.

## Ajouter un port

Ajoute une entrée dans [`app/src/main/assets/catalog.json`](app/src/main/assets/catalog.json) :

```json
{
  "id": "starship",
  "title": "Starship",
  "game": "Star Fox 64",
  "console": "n64",
  "repo": "izzy2lost/Starship",
  "status": "verified",
  "match": ["NFX"],
  "rom": "ROM N64 de Star Fox 64 US 1.0 ou 1.1, au format .z64.",
  "setup": "Au premier lancement, choisis ta ROM dans le sélecteur de fichiers Android.",
  "package": "facultatif, sinon lu dans l'APK téléchargé"
}
```

`match` contient des fragments cherchés dans l'identité lue dans l'en-tête de la ROM : le nom
interne et le code (N64 : `N` + 2 lettres du jeu + région, ex. `NSME` pour Super Mario 64 US ;
GBA : code à 4 lettres). Laisse la liste vide pour les jeux sur disque.

Pour mettre à jour la liste sans recompiler l'app, publie un `catalog.json` quelque part et mets son
URL dans les réglages (« Catalogue distant »).

## Compiler

```sh
cd recomp-android
./gradlew testDebugUnitTest assembleRelease   # JDK 17 + SDK Android 35
```

Toutes les builds sont signées avec `app/portier-debug.keystore`, une clé publique de développement
(mot de passe `android`) gardée dans le dépôt pour que chaque nouvelle version s'installe par-dessus
la précédente. Ce n'est pas une clé de publication sur le Play Store.

## Limites connues

- Portier n'installe pas les données du jeu à la place du port : c'est le port qui demande ta ROM.
- Les ports installés avant Portier sont reconnus seulement si leur nom de paquet est connu
  (champ `package`, ou après une première installation via Portier).
- Les ports sur disque (PS1, XBLA) ne sont pas identifiés par leur en-tête : Portier liste juste
  les fichiers du dossier.
