# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Stack

FastAPI (Python 3.12) qui sert un front HTML/CSS/JS vanilla, sans étape de build. Spécifié par l'utilisateur.

## Users

Un seul utilisateur : le propriétaire d'un homelab (ZimaBoard / ZimaOS, Docker via Portainer) qui lit des manga en français dans Komga. Il utilise l'app **surtout sur PC** (écran large, souris et clavier) ; le téléphone doit rester propre, mais il passe en second.

Son travail : trouver une série, récupérer une version française fiable sans vérifier chaque torrent à la main, puis la retrouver dans Komga sans rien déplacer lui-même.

## Product Purpose

L'esprit d'Overseerr/Radarr, appliqué aux manga. Le parcours : découverte et recherche (MangaDex), recherche de torrents (Jackett), envoi à Deluge (manuel ou automatique), suivi de la demande, scan Komga, puis lien direct vers la série dans Komga. Une demande porte toujours sur la **série entière**. Les séries sans résultat fiable sont mises en attente et relancées chaque nuit.

Le succès : chercher un titre, cliquer, et retrouver la série lisible dans Komga sans autre intervention.

## Positioning

L'app est pensée pour la **VF uniquement** et les trackers français. Elle détecte la VF par indexeur et par mot-clé, et évite le piège « VOSTFR ». Un seuil de confiance explicite décide de ce qui part tout seul. La fin du parcours est reliée à Komga : scan, puis confirmation que la série y est bien visible.

## Operating Context

- Accès en LAN uniquement, protégé par un compte unique (identifiant + mot de passe, session par cookie).
- Services existants : Jackett (:9117), Deluge 2.x Web UI (:8112), Komga (:25600).
- Les chemins des dossiers racine sont ceux **vus par le conteneur Deluge**. Ceux de Komga peuvent différer selon les montages Docker.
- Les couvertures passent par le proxy du backend, jamais par un lien direct vers MangaDex.

## Capabilities and Constraints

- Hors périmètre V1 : multi-utilisateur, comptes, validation des demandes, renommage, suivi des nouveaux tomes, comparaison tome par tome, notifications.
- Contenu MangaDex filtré (safe, suggestive, erotica ; pas de pornographic).
- Komga est optionnel : sans `KOMGA_URL`, toutes les fonctions Komga disparaissent sans erreur.
- Retirer une demande ne supprime ni le torrent ni les fichiers dans Deluge ; « Supprimer du disque » le fait, sur confirmation.

## Brand Commitments

- Nom : **Mangaseerr**. Interface en français.
- Ton : **vouvoiement, neutre, sobre, tourné vers l'action**. Chaque erreur dit quoi vérifier (quelle variable, quel service).
- Pas de logo existant.
- Contraintes de l'utilisateur (règles globales) : pas de dégradés violet/bleu, pas de texte en dégradé, pas d'emojis dans les titres, pas de grilles de cartes identiques avec une icône en haut, pas de phrases marketing creuses, pas d'Inter par défaut. Une vraie paire de polices (Google Fonts) et une palette restreinte, consignées dans DESIGN.md.
- Les couvertures sont l'élément visuel central (grilles d'affiches).
- Thème clair/sombre selon `prefers-color-scheme`.

## Evidence on Hand

Aucun visuel, logo ni capture existant. Les seules données réelles viennent des API (MangaDex, Jackett, Deluge, Komga).

## Product Principles

1. Ne jamais envoyer quelque chose de douteux tout seul : l'automatique se limite à ce qui passe le seuil, et la raison d'un refus est toujours affichée.
2. L'état réel avant tout : progression, erreurs de service et présence dans Komga viennent des services eux-mêmes.
3. Un message d'erreur est une consigne : il dit quoi corriger. Les détails techniques restent dans les logs.
4. Les couvertures guident la navigation, l'outil reste discret autour.
