import { api } from "../api.js";
import { clear, h, poster, setObi, skeletonGrid } from "../ui.js";

// Le panneau de navigation (découverte / recherche) est conservé quand on ouvre une
// fiche : la grille ne se recharge pas et reste à gauche, la fiche s'ouvre à droite.
// Plusieurs vues gardées en mémoire (découverte, rayon, recherche) : revenir en
// arrière retrouve la même page, avec ses rayons et sa position de défilement.
const views = new Map(); // href -> node
const MAX_VIEWS = 6;
const STATES_TTL = 60_000; // bandeaux d'état d'une vue gardée : rafraîchis au plus 1×/min
let lastHref = "#/";
let metaPromise = null;

function routeHref(route) {
  const g = route.genre ? `?genre=${encodeURIComponent(route.genre)}` : "";
  if (route.name === "search") return `#/search?q=${encodeURIComponent(route.q)}`;
  if (route.name === "section") return `#/discover/${route.key}${g}`;
  return `#/${g}`;
}

export function renderBrowse(route) {
  const href = routeHref(route);
  let node = views.get(href);
  if (!node) {
    node = h("div", {});
    node._sources = new Set(); // URL d'API déjà chargées : relues pour rafraîchir les bandeaux
    node._statesAt = Date.now();
    if (route.name === "search") loadSearch(node, route.q);
    else if (route.name === "section") loadSection(node, route.key, route.genre);
    else loadDiscover(node, route.genre);
    views.set(href, node);
    while (views.size > MAX_VIEWS) views.delete(views.keys().next().value);
  } else {
    views.delete(href);
    views.set(href, node); // le plus récent en dernier
    if (lastHref !== href) refreshBrowseStates(node); // retour sur une vue gardée en mémoire
  }
  lastHref = href;
  markCurrent(node, route.id);
  return node;
}

export function lastBrowseHref() {
  return lastHref;
}

// Oublie les vues gardées en mémoire (après un retrait de demande, par exemple).
export function invalidateBrowse() {
  views.clear();
}

// Met à jour le bandeau d'une série partout où son affiche apparaît, sans recharger.
export function markSeries(series, stateKey) {
  for (const node of views.values()) {
    node.querySelectorAll(".poster").forEach((a) => {
      const same = a.getAttribute("href") === `#/series/${series.id}`
        || (series.anilist_id && a.dataset.al === String(series.anilist_id));
      if (!same) return;
      a.setAttribute("href", `#/series/${series.id}`);
      setObi(a.querySelector(".cover"), stateKey);
    });
  }
}

// Relit les pages déjà chargées d'une vue (réponses en cache côté serveur) et met à
// jour les seuls bandeaux d'état : ni la grille ni la position de défilement ne bougent.
export async function refreshBrowseStates(node, force = false) {
  if (!node?._sources || (!force && Date.now() - node._statesAt < STATES_TTL)) return;
  node._statesAt = Date.now();
  for (const url of node._sources) {
    try {
      const page = await api(url);
      page.items.forEach((it) => {
        const sel = it.id ? `.poster[href="#/series/${it.id}"]` : null;
        const posters = [...(sel ? node.querySelectorAll(sel) : []),
          ...(it.anilist_id ? node.querySelectorAll(`.poster[data-al="${it.anilist_id}"]`) : [])];
        posters.forEach((a) => {
          if (it.id) a.setAttribute("href", `#/series/${it.id}`);
          setObi(a.querySelector(".cover"), it.state);
        });
      });
    } catch { /* silencieux : le bandeau de statut signale les services en panne */ }
  }
}

function markCurrent(node, id) {
  node.querySelectorAll(".poster").forEach((a) => {
    a.setAttribute("aria-current", a.getAttribute("href") === `#/series/${id}` ? "true" : "false");
  });
}

function meta() {
  metaPromise = metaPromise || api("/discover").catch((e) => { metaPromise = null; throw e; });
  return metaPromise;
}

// Lien d'une affiche AniList : vers la fiche si la correspondance MangaDex est connue,
// sinon vers la résolution (#/al/…), qui garde le titre pour se replier sur la recherche.
function alHref(it) {
  return it.id ? it.href : `${it.href}?t=${encodeURIComponent(it.display_title)}`;
}

function genreBar(active, base) {
  const link = (value, label) => h("a", {
    class: "genre", href: value ? `${base}?genre=${encodeURIComponent(value)}` : base,
    "aria-current": (active || "") === (value || "") ? "true" : null,
  }, label);
  const bar = h("nav", { class: "genres", "aria-label": "Filtrer par genre" }, link(null, "Tous les genres"));
  meta().then((m) => m.genres.forEach((g) => bar.append(link(g.value, g.label)))).catch(() => {});
  return bar;
}

async function loadDiscover(node, genre) {
  clear(node, genreBar(genre, "#/"), h("div", { class: "skel", style: "height:280px;margin-top:20px" }));
  let m;
  try {
    m = await meta();
  } catch (e) {
    clear(node, errorBlock(e.message, () => { invalidateBrowse(); loadDiscover(node, genre); }));
    return;
  }
  clear(node, genreBar(genre, "#/"), m.sections.map((s) => rail(s, genre, node)));
}

function rail(spec, genre, node) {
  const g = genre ? `?genre=${encodeURIComponent(genre)}` : "";
  const url = `/discover/${spec.key}${g}`;
  const track = h("div", { class: "rail", "aria-busy": "true" },
    Array.from({ length: 8 }, () => h("div", {}, h("div", { class: "cover skel" }))));
  const box = h("section", { class: "section" },
    h("div", { class: "section-head" },
      h("h2", { class: "disp" }, spec.label),
      spec.note ? h("span", { class: "meta" }, spec.note) : null,
      h("a", { class: "see-all", href: `#/discover/${spec.key}${g}` }, "Tout voir")),
    track);
  api(url).then((page) => {
    track.removeAttribute("aria-busy");
    node._sources.add(url);
    if (!page.items.length) {
      track.replaceWith(emptyBlock("Rien dans ce rayon", "Aucune série pour ce genre."));
      return;
    }
    clear(track, page.items.map((it) => poster({ ...it, href: alHref(it) })));
  }).catch((e) => track.replaceWith(errorBlock(e.message, () => box.replaceWith(rail(spec, genre, node)))));
  return box;
}

// Grille paginée avec « Afficher plus » : une erreur sur une page suivante n'efface pas
// les affiches déjà chargées, elle s'affiche sous la grille avec « Réessayer ».
function pagedGrid(node, { head = null, skeleton, fetchPage, onFirst, empty }) {
  const grid = skeletonGrid(skeleton);
  const more = h("button", { class: "btn ghost more", type: "button", hidden: true }, "Afficher plus");
  const errSlot = h("div", { class: "grid-error" });
  const section = h("section", { class: "section" }, head, grid, errSlot, more);
  let first = true;
  async function load() {
    clear(errSlot);
    grid.hidden = false;
    let res;
    try {
      res = await fetchPage();
    } catch (e) {
      // 1re page : le squelette laisse place à l'erreur ; pages suivantes : la grille reste
      if (first) grid.hidden = true;
      more.hidden = true; // « Réessayer » prend sa place
      clear(errSlot, errorBlock(e.message, () => load()));
      return;
    }
    node._sources.add(res.url);
    if (first) {
      clear(grid);
      grid.removeAttribute("aria-busy");
      onFirst?.(res);
      if (!res.items.length) { grid.replaceWith(empty); more.hidden = true; return; }
    }
    first = false;
    res.items.forEach((it) => grid.append(res.render(it)));
    more.hidden = !res.hasMore;
  }
  more.addEventListener("click", async () => {
    more.disabled = true;
    await load();
    more.disabled = false;
  });
  load();
  return section;
}

async function loadSection(node, key, genre) {
  const title = h("h1", { class: "disp page-title" }, "…");
  let page = 1;
  const g = genre ? `&genre=${encodeURIComponent(genre)}` : "";
  const grid = pagedGrid(node, {
    skeleton: 18,
    empty: emptyBlock("Rien dans ce rayon", "Aucune série pour ce genre."),
    onFirst: (res) => { title.textContent = res.label; },
    fetchPage: async () => {
      const url = `/discover/${key}?page=${page}${g}`;
      const data = await api(url);
      page += 1;
      return { url, items: data.items, label: data.label, hasMore: data.has_next,
        render: (it) => poster({ ...it, href: alHref(it) }) };
    },
  });
  clear(node,
    h("a", { class: "back", href: genre ? `#/?genre=${encodeURIComponent(genre)}` : "#/" }, "← Découvrir"),
    title, genreBar(genre, `#/discover/${key}`), grid);
}

async function loadSearch(node, q) {
  const count = h("span", { class: "meta" });
  const head = h("div", { class: "section-head" }, h("h2", { class: "disp" }, `Résultats pour « ${q} »`), count);
  let offset = 0;
  let shown = 0;
  const grid = pagedGrid(node, {
    head,
    skeleton: 12,
    empty: emptyBlock("Aucune série trouvée", "Essayez le titre original ou anglais : MangaDex indexe mal certains titres français."),
    fetchPage: async () => {
      const url = `/search?q=${encodeURIComponent(q)}${offset ? `&offset=${offset}` : ""}`;
      const page = await api(url);
      shown += page.items.length;
      // « 24 sur 153 » tant qu'il en reste ; le total seul quand tout est affiché
      const total = `${page.total} série${page.total > 1 ? "s" : ""}`;
      count.textContent = page.next_offset != null ? `${shown} sur ${total}` : total;
      if (page.next_offset != null) offset = page.next_offset;
      return { url, items: page.items, hasMore: page.next_offset != null, render: (it) => poster(it) };
    },
  });
  clear(node, grid);
}

export function emptyBlock(title, text) {
  return h("div", { class: "empty" }, h("b", {}, title), text);
}

export function errorBlock(message, retry) {
  return h("div", { class: "notice red" },
    h("span", { class: "grow" }, message),
    retry ? h("button", { class: "btn ghost small", type: "button", onclick: retry }, "Réessayer") : null);
}
