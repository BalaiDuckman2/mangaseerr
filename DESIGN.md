---
name: Mangaseerr
description: Demandes de manga VF pour un homelab, lues comme le bandeau (obi) d'un tome relié.
colors:
  papier-couche: "#f2f3ef"
  feuille: "#ffffff"
  creux: "#e9eae4"
  encre: "#14171f"
  encre-2: "#4b505b"
  filet: "#d9dbd4"
  barre: "#14171f"
  chrome: "#14171f"
  chrome-ink: "#ffffff"
  chrome-ink-2: "#b8bcc6"
  chrome-field: "#262a35"
  obi-jaune: "#f4c400"
  obi-vert: "#17703f"
  obi-orange: "#b8470d"
  obi-rouge: "#b42d22"
  danger-ink: "#b42d22"
  on-yellow: "#14171f"
  on-color: "#ffffff"
  tint-jaune: "#fff6cf"
  tint-vert: "#e3f2e9"
  tint-orange: "#fde9dc"
  tint-rouge: "#f8e1de"
  focus: "#1f5fd6"
  select: "#f4c40066"
  papier-couche-dark: "#0f1117"
  feuille-dark: "#171a22"
  creux-dark: "#1e222c"
  encre-dark: "#e9eae4"
  encre-2-dark: "#a3a8b3"
  filet-dark: "#2b303c"
  barre-dark: "#e9eae4"
  chrome-dark: "#090b10"
  chrome-field-dark: "#1c202a"
  danger-ink-dark: "#ef7b70"
  tint-jaune-dark: "#3a3214"
  tint-vert-dark: "#15301f"
  tint-orange-dark: "#3a2112"
  tint-rouge-dark: "#3b1a17"
  focus-dark: "#7aa7ff"
typography:
  display:
    fontFamily: "Archivo, Arial Narrow, sans-serif"
    fontSize: "32px"
    fontWeight: 800
    lineHeight: 1.02
    letterSpacing: "0.01em"
    fontVariation: "'wdth' 75"
  headline:
    fontFamily: "Archivo, Arial Narrow, sans-serif"
    fontSize: "20px"
    fontWeight: 800
    letterSpacing: "0.01em"
    fontVariation: "'wdth' 75"
  obi:
    fontFamily: "Archivo, Arial Narrow, sans-serif"
    fontSize: "clamp(12px, 12.5cqw, 19px)"
    fontWeight: 900
    lineHeight: 1
    letterSpacing: "0.02em"
    fontVariation: "'wdth' 62"
  tag:
    fontFamily: "Archivo, Arial Narrow, sans-serif"
    fontSize: "14px"
    fontWeight: 900
    letterSpacing: "0.02em"
    fontVariation: "'wdth' 70"
  body:
    fontFamily: "Figtree, system-ui, -apple-system, Segoe UI, sans-serif"
    fontSize: "15px"
    fontWeight: 400
    lineHeight: 1.45
    fontFeature: "'tnum'"
  body-compact:
    fontFamily: "Figtree, system-ui, -apple-system, Segoe UI, sans-serif"
    fontSize: "14px"
    fontWeight: 400
    lineHeight: 1.3
  label:
    fontFamily: "Figtree, system-ui, -apple-system, Segoe UI, sans-serif"
    fontSize: "13px"
    fontWeight: 600
rounded:
  sm: "2px"
  md: "3px"
  dot: "50%"
spacing:
  gutter: "28px"
  gutter-mobile: "16px"
  section: "36px"
  header: "64px"
  header-mobile: "108px"
  sheet: "600px"
  sheet-narrow: "520px"
  control: "36px"
  control-small: "30px"
components:
  button-primary:
    backgroundColor: "{colors.encre}"
    textColor: "{colors.papier-couche}"
    rounded: "{rounded.md}"
    padding: "0 14px"
    height: "36px"
  button-primary-hover:
    backgroundColor: "{colors.encre-2}"
  button-ghost:
    backgroundColor: "transparent"
    textColor: "{colors.encre}"
    rounded: "{rounded.md}"
    padding: "0 14px"
    height: "36px"
  button-obi:
    backgroundColor: "{colors.obi-jaune}"
    textColor: "{colors.on-yellow}"
    rounded: "{rounded.md}"
    padding: "0 14px"
    height: "36px"
  button-danger-armed:
    backgroundColor: "{colors.obi-rouge}"
    textColor: "{colors.on-color}"
    rounded: "{rounded.md}"
  button-small:
    height: "30px"
    padding: "0 10px"
  field:
    backgroundColor: "{colors.feuille}"
    textColor: "{colors.encre}"
    rounded: "{rounded.md}"
    padding: "0 10px"
    height: "36px"
  search-field:
    backgroundColor: "{colors.chrome-field}"
    textColor: "{colors.chrome-ink}"
    rounded: "{rounded.md}"
    padding: "0 12px 0 38px"
    height: "38px"
  topbar:
    backgroundColor: "{colors.chrome}"
    textColor: "{colors.chrome-ink}"
    height: "64px"
    padding: "0 28px"
  obi-band:
    typography: "{typography.obi}"
    backgroundColor: "{colors.obi-jaune}"
    textColor: "{colors.on-yellow}"
    height: "19%"
  tag:
    typography: "{typography.tag}"
    backgroundColor: "{colors.obi-jaune}"
    textColor: "{colors.on-yellow}"
    rounded: "{rounded.sm}"
    padding: "0 10px"
    height: "24px"
  step:
    textColor: "{colors.encre-2}"
    rounded: "{rounded.sm}"
    padding: "2px 8px"
  step-now:
    backgroundColor: "{colors.obi-jaune}"
    textColor: "{colors.on-yellow}"
  notice:
    backgroundColor: "{colors.tint-jaune}"
    textColor: "{colors.encre}"
    rounded: "{rounded.md}"
    padding: "10px 12px"
  toast:
    backgroundColor: "{colors.chrome}"
    textColor: "{colors.chrome-ink}"
    rounded: "{rounded.md}"
    padding: "12px 14px"
---

# Design System: Mangaseerr

## Overview

**Creative North Star: "Le Bandeau"**

L'état d'une série se lit comme l'obi, la bande de papier glissée autour d'un tome relié : une bande de couleur pleine posée en bas de l'affiche, composée en capitales condensées très grasses. Tout le reste de l'interface est du papier couché froid et de l'encre bleu-noir, pour que ces bandes soient la seule chose qui crie. Un état n'est dit qu'une fois, par sa bande.

La densité est celle d'un rayon de librairie : grilles d'affiches serrées, listes de torrents en colonnes tabulaires, filets de 1 px au lieu de cartes. L'outil est d'abord un poste de travail sur grand écran (grille à gauche, fiche série en panneau de 600 px à droite) et reste propre au téléphone, où le panneau prend toute la page.

Le système refuse le tableau de bord sombre arrondi à la Overseerr : pas de barre latérale ardoise, pas de pastilles flottantes, pas d'accent indigo, pas de cartes ombrées.

**Key Characteristics:**
- Papier couché clair et encre bleu-noir ; barre d'outils pleine encre.
- Quatre couleurs d'état pleines (jaune, vert, orange, rouge brique), réservées aux états.
- Archivo condensé 800-900 en capitales pour titres, bandeaux et tampons ; Figtree pour tout le texte.
- Coins de 2-3 px, filets de 1 px, aucune ombre décorative.
- Un seul geste de mouvement : le bandeau qui se pose.

## Colors

Une palette restreinte : deux neutres chauds-froids qui portent tout, une encre, et quatre couleurs d'état utilisées pleines ou en teinte très claire. Chaque jeton a sa valeur sombre (suffixe `-dark`), appliquée via `prefers-color-scheme: dark`.

### Primary
- **Jaune obi** (obi-jaune) : la couleur de la demande. Bandeau « Demandée / Téléchargement / Téléchargée », ceinture du meilleur résultat fiable, bouton « Meilleur résultat », onglet de navigation actif, étape en cours. Identique en clair et en sombre ; le texte posé dessus est toujours l'encre (on-yellow), jamais le blanc.

### Secondary
- **Vert reliure** (obi-vert) : « Dans Komga », service en ligne, toast de succès.
- **Orange brûlé** (obi-orange) : « En attente », avertissements non bloquants (aucun dossier racine, aucun indexeur).
- **Rouge brique** (obi-rouge) : « Introuvable », « Erreur », bouton destructif armé, toast d'erreur. En sombre, le texte d'erreur passe à danger-ink-dark pour rester lisible ; les bandes pleines gardent leur valeur.

### Neutral
- **Papier couché** (papier-couche) : fond de page.
- **Feuille** (feuille) : panneau fiche série et champs.
- **Creux** (creux) : fond des couvertures absentes, rail des barres de score et de progression, tag neutre.
- **Encre** (encre) : texte, bouton principal, contour de l'affiche sélectionnée, remplissage des barres (barre).
- **Encre seconde** (encre-2) : méta, libellés, en-têtes de colonnes.
- **Filet** (filet) : tous les séparateurs 1 px, contours des boutons fantômes et des champs.
- **Chrome** (chrome, chrome-ink, chrome-ink-2, chrome-field) : la barre d'outils encre et sa recherche, les toasts neutres.
- **Teintes d'état** (tint-jaune, tint-vert, tint-orange, tint-rouge) : fonds des encarts (notice), du bandeau de statut des services et du meilleur résultat.
- **Focus** (focus) : anneau de focus clavier 2 px, bleu distinct de toute couleur d'état.

### Named Rules
**The One State, One Band Rule.** Les quatre couleurs pleines ne servent qu'à dire un état (via la table état → bandeau de `js/ui.js` : en attente → orange ; demandée, téléchargement, téléchargée → jaune ; dans Komga → vert ; introuvable, erreur → rouge). Jamais de décoration, jamais deux signaux pour le même état.

**The Ink On Yellow Rule.** Sur le jaune, le texte est l'encre ; sur vert, orange et rouge, il est blanc (on-color).

## Typography

**Display Font:** Archivo (Google Fonts, axe de largeur 62-125, graisses 700-900), repli Arial Narrow
**Body Font:** Figtree (Google Fonts, 400 / 600 / 700), repli system-ui

**Character:** Une gothique grasse comprimée comme on en voit sur les bandeaux d'éditeur, posée en face d'une sans humaniste calme et lisible pour les données ; les chiffres sont tabulaires partout.

### Hierarchy
- **Display** (Archivo 800, largeur 75 %, 32px, 1.02, capitales ; 26px sous 720px) : titre de page et titre de la fiche série.
- **Headline** (Archivo 800, largeur 75 %, 20px, capitales) : têtes de section (« Torrents », « En attente », « Dossiers racine »), titre d'un état vide.
- **Obi** (Archivo 900, largeur 62 %, clamp 12-19px selon la largeur de la couverture, capitales) : texte des bandeaux sur affiche.
- **Tag / tampon** (Archivo 900, largeur 70 %, 14px, capitales ; 800 / 13px pour les étapes) : tags d'état dans la fiche, ceinture du meilleur résultat, étapes de demande.
- **Body** (Figtree 400, 15px, 1.45) : texte courant, bandeau de statut.
- **Body compact** (Figtree 400-600, 14px) : lignes de torrents, titres d'affiches (600, 1.3, 2 lignes max), synopsis (70ch max), encarts, petits boutons.
- **Label** (Figtree 600, 13px, encre-2) : méta, libellés de champs, compteurs.

### Named Rules
**The Capitals Are Display Rule.** Les capitales condensées sont réservées à Archivo (titres, bandeaux, tampons). Figtree reste en casse normale.

## Layout

Grille à une colonne qui devient deux quand une série est ouverte : contenu fluide à gauche, fiche en panneau collant de 600px à droite (520px sous 1180px), séparé par un filet. Sous 980px le panneau remplace la grille. Pages pleines (Demandes, Réglages) centrées à 1240px max.

Grille d'affiches en `auto-fill` : colonnes minimales de 140px (124px avec panneau ouvert, 104px sous 720px), interstices 22 × 18px (18 × 12px mobile). Couvertures au ratio 2/3.

Gouttière latérale 28px (16px sous 720px), 36px entre sections. Barre d'outils 64px ; sous 720px elle passe sur deux lignes (logotype + recherche, puis navigation de 44px). Les listes (torrents, demandes, dossiers, services, configuration) sont des rangées séparées par des filets, pas des cartes ; les lignes de torrents gardent cinq colonnes fixes sur grand écran et se replient en flex sous 720px. Réglages : colonne fluide + colonne de 380px, empilées sous 980px.

## Elevation & Depth

Système plat. La profondeur vient du contraste papier / feuille / creux et des filets de 1px. Seule exception : les toasts, qui flottent au-dessus de tout et portent une ombre fonctionnelle.

### Shadow Vocabulary
- **Toast** (`box-shadow: 0 8px 24px rgba(0, 0, 0, .18)`) : détacher une notification flottante du contenu.
- **Onglet actif** (`box-shadow: inset 0 -3px var(--obi-yellow)`) : soulignement jaune de la navigation, pas une élévation.

### Named Rules
**The Flat Paper Rule.** Aucune ombre décorative sur une surface au repos. Ni cartes ombrées, ni survol qui soulève.

## Shapes

Formes d'imprimé : coins de 3px pour boutons, champs, encarts et toasts ; 2px pour couvertures, tags, badges, puces et étapes ; les pastilles d'état de service sont les seuls cercles. Le bandeau obi est un rectangle sans arrondi qui occupe toute la largeur du bas de la couverture (19 % de sa hauteur, 24px min). Les barres de score et de progression sont des rails droits (6px et 8px) sans arrondi ; leur longueur est la quantité exacte.

## Components

### Buttons
- **Shape:** coins légèrement cassés (3px), hauteur 36px, padding horizontal 14px ; petit format 30px / 10px.
- **Primary:** encre pleine, texte papier, Figtree 600 ; survol vers encre seconde (150ms).
- **Obi:** jaune plein, texte encre ; une seule action par vue (« Meilleur résultat »).
- **Ghost:** transparent, contour filet, survol vers contour encre.
- **Danger:** fantôme qui s'arme en rouge plein au premier clic, se désarme après 4s ; pas de modale.
- **Disabled / busy:** opacité 0,45 / 0,7, curseur adapté.

### Chips
- **Puces** (langues, etc.) : contour filet 1px, 13px, coins 2px ; la puce FR prend un contour encre et 700.
- **Badges** de torrent : 11px 700, contour encre ; VF en encre pleine ; vidéo en contour et texte danger-ink.

### Cards / Containers
- Pas de cartes. Les conteneurs sont la fiche (feuille + filet gauche), les rangées à filet, et les **encarts** : teinte d'état en fond, coins 3px, padding 10 × 12px, texte 14px.

### Inputs / Fields
- **Style:** fond feuille, contour filet 1px, coins 3px, hauteur 36px ; select avec chevron SVG intégré.
- **Focus:** contour encre + halo de sélection jaune translucide de 2px. La recherche du chrome passe à un contour jaune.

### Navigation
- Barre d'outils encre collante de 64px : logotype Archivo en capitales, liens Figtree 600 en chrome-ink-2, survol chrome-ink ; page courante en blanc avec soulignement jaune de 3px pleine hauteur. Le compteur de demandes est en 13px. Recherche à droite (420px max, 40vw).

### Bandeau obi (signature)
Bande pleine en bas de la couverture, couleur issue de la table état → bandeau, texte Archivo 900 comprimé, centré, sans retour à la ligne. Il entre par une translation verticale depuis le bas (420ms, `cubic-bezier(.16, 1, .3, 1)`). Le même geste ceinture le **meilleur résultat fiable** : la ligne passe en teinte jaune et reçoit une bande jaune de 26px « Meilleur résultat fiable » à sa base.

### Frise d'étapes (signature)
Tampons en ligne (Envoyée → Téléchargée → Scannée → Dans Komga) : à venir en contour filet, faits en contour encre, en cours en couleur d'état pleine. Rien ne disparaît.

### Toasts
Bas droite (pleine largeur moins 16px sur mobile), chrome par défaut, vert ou rouge selon l'issue, entrée de 8px en 320ms.

## Do's and Don'ts

### Do:
- **Do** passer chaque état par la table état → bandeau et l'afficher une seule fois, en bande pleine.
- **Do** mettre l'encre sur le jaune et le blanc sur vert, orange, rouge.
- **Do** séparer les rangées par des filets de 1px plutôt que de créer des cartes.
- **Do** dessiner les barres de score et de progression comme des rails droits proportionnels à la valeur exacte.
- **Do** utiliser `cubic-bezier(.16, 1, .3, 1)` pour le bandeau, le zoom de couverture (1.03, 300ms) et la progression, et tout couper sous `prefers-reduced-motion`.
- **Do** dessiner les icônes en SVG trait 2px, 18px, `currentColor`.

### Don't:
- **Don't** reproduire le dashboard sombre arrondi façon Overseerr : barre latérale ardoise, pastilles flottantes, accent indigo.
- **Don't** utiliser une couleur d'état comme décoration ou comme accent de marque.
- **Don't** poser d'ombre sur une surface au repos ; seuls les toasts flottent.
- **Don't** arrondir au-delà de 3px (hors pastilles de service).
- **Don't** composer du texte courant en Archivo ni des titres en Figtree capitales.
- **Don't** utiliser de dégradés de couleur ; le seul dégradé autorisé est le reflet neutre des squelettes de chargement.
