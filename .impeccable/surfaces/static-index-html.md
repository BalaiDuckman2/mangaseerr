---
version: 1
slug: "static-index-html"
primary_target: "static/index.html"
related_targets: ["static/js"]
---

# Mangaseerr — application (toutes les pages)

Scope : SPA vanilla servie par FastAPI (`static/`), pages Découvrir, Recherche, Fiche série + torrents, Demandes, Réglages. Mode : **Operate**. PC d'abord (écran large, souris), téléphone propre. Écrans prioritaires : fiche série + torrents, et découverte.

Audience : utilisateur unique d'un homelab, lecteur de manga VF. Tâche : trouver une série, envoyer un torrent VF fiable, le voir arriver dans Komga.

## Direction contract

THESIS: L'état d'une série se lit comme le bandeau (obi) passé autour d'un tome relié : une bande de couleur pleine en bas de l'affiche, en gothique grasse condensée. Refuse le dashboard sombre arrondi façon Overseerr (sidebar ardoise, pastilles flottantes, accent indigo).

OWN-WORLD: Papier couché blanc froid (#f2f3ef) et encre bleu-noir (#14171f) ; barre d'outils encre. Bandeaux en couleur pleine : jaune obi (demandé / meilleur résultat), vert (dans Komga), orange (en attente), rouge brique (erreur). Archivo condensé 800-900 en capitales pour titres et bandeaux, Figtree pour le texte. Coins à 2-4 px, filets 1 px, aucune ombre décorative.

STORY: L'utilisateur parcourt des affiches denses et voit d'un coup d'œil ce qu'il a déjà. Il ouvre une série, comprend pourquoi un torrent est fiable (badges, barre de score proportionnelle) et l'envoie en un clic, ou met la série en attente. Il suit ensuite la demande jusqu'au lien Komga.

FIRST VIEWPORT: Barre encre de 64 px (logotype, Découvrir / Demandes·n / Réglages, recherche à droite). Dessous, à gauche, la grille d'affiches (5-7 colonnes) titrée en capitales condensées ; à droite, la fiche série ouverte en panneau de 600 px : couverture, titres, méta, encart Komga, requête + « Relancer » + « Meilleur résultat » (jaune), puis la liste des torrents. Le meilleur résultat fiable est ceinturé d'un bandeau jaune. Raises : une seule taille de texte courant ; rien ne disparaît, les étapes d'une demande restent tamponnées ; longueur de barre = quantité exacte ; un état n'est affiché qu'une fois, par son bandeau ; quatre pas typographiques francs.

FORM: Bandeau (obi), position 3 de ma liste de sept. seed:4621ce1fa1595760

FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance

Signature : le bandeau d'état sur les affiches et sur le meilleur résultat ; sur Demandes, une frise d'étapes tamponnées (Envoyée → Téléchargée → Scannée → Dans Komga). Motion : un seul moment, le bandeau qui se pose (translation verticale courte, ease-out) quand un état change ; respect de prefers-reduced-motion.
