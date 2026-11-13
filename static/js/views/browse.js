import { api } from "../api.js";
import { STATE, clear, h, poster, skeletonGrid } from "../ui.js";

// Le panneau de navigation (découverte / recherche) est conservé quand on ouvre une
// fiche : la grille ne se recharge pas et reste à gauche, la fiche s'ouvre à droite.
// Plusieurs vues gardées en mémoire (découverte, rayon, recherche) : revenir en
// arrière retrouve la même page, avec ses rayons et sa position de défilement.
const views = new Map(); // href -> node
const MAX_VIEWS = 6;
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
    if (route.name === "search") loadSearch(node, route.q);
    else if (route.name === "section") loadSection(node, route.key, route.genre);
    else loadDiscover(node, route.genre);
    views.set(href, node);
    while (views.size > MAX_VIEWS) views.delete(views.keys().next().value);
  } else {
    views.delete(href);
    views.set(href, node); // le plus récent en dernier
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
  const st = STATE[stateKey];
  for (const node of views.values()) {
    node.querySelectorAll(".poster").forEach((a) => {
      const same = a.getAttribute("href") === `#/series/${series.id}`
        || (series.anilist_id && a.dataset.al === String(series.anilist_id));
      if (!same) return;
      a.setAttribute("href", `#/series/${series.id}`);
      const c = a.querySelector(".cover");
      c.querySelector(".obi")?.remove();
      if (st) c.append(h("div", { class: `obi ${st.color}` }, st.label));
    });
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
  clear(node, genreBar(genre, "#/"), m.sections.map((s) => rail(s, genre)));
}

function rail(spec, genre) {
  const g = genre ? `?genre=${encodeURIComponent(genre)}` : "";
  const track = h("div", { class: "rail", "aria-busy": "true" },
    Array.from({ length: 8 }, () => h("div", {}, h("div", { class: "cover skel" }))));
  const box = h("section", { class: "section" },
    h("div", { class: "section-head" },
      h("h2", { class: "disp" }, spec.label),
      spec.note ? h("span", { class: "meta" }, spec.note) : null,
      h("a", { class: "see-all", href: `#/discover/${spec.key}${g}` }, "Tout voir")),
    track);
  api(`/discover/${spec.key}${g}`).then((page) => {
    track.removeAttribute("aria-busy");
    if (!page.items.length) {
      track.replaceWith(emptyBlock("Rien dans ce rayon", "Aucune série pour ce genre."));
      return;
    }
    clear(track, page.items.map((it) => poster({ ...it, href: alHref(it) })));
  }).catch((e) => track.replaceWith(errorBlock(e.message, () => box.replaceWith(rail(spec, genre)))));
  return box;
}

async function loadSection(node, key, genre) {
  const title = h("h1", { class: "disp page-title" }, "…");
  const grid = skeletonGrid(18);
  const more = h("button", { class: "btn ghost more", type: "button", hidden: true }, "Afficher plus");
  clear(node,
    h("a", { class: "back", href: genre ? `#/?genre=${encodeURIComponent(genre)}` : "#/" }, "← Découvrir"),
    title, genreBar(genre, `#/discover/${key}`), h("section", { class: "section" }, grid, more));
  let page = 1;
  async function load() {
    try {
      const g = genre ? `&genre=${encodeURIComponent(genre)}` : "";
      const data = await api(`/discover/${key}?page=${page}${g}`);
      title.textContent = data.label;
      if (page === 1) clear(grid);
      grid.removeAttribute("aria-busy");
      data.items.forEach((it) => grid.append(poster({ ...it, href: alHref(it) })));
      if (page === 1 && !data.items.length) grid.replaceWith(emptyBlock("Rien dans ce rayon", "Aucune série pour ce genre."));
      more.hidden = !data.has_next;
      page += 1;
    } catch (e) {
      grid.replaceWith(errorBlock(e.message, () => { invalidateBrowse(); loadSection(node, key, genre); }));
    }
  }
  more.addEventListener("click", async () => { more.disabled = true; await load(); more.disabled = false; });
  load();
}

async function loadSearch(node, q) {
  const head = h("div", { class: "section-head" },
    h("h2", { class: "disp" }, `Résultats pour « ${q} »`));
  const grid = skeletonGrid(12);
  clear(node, h("section", { class: "section" }, head, grid));
  try {
    const page = await api(`/search?q=${encodeURIComponent(q)}`);
    if (!page.items.length) {
      grid.replaceWith(emptyBlock("Aucune série trouvée", "Essayez le titre original ou anglais : MangaDex indexe mal certains titres français."));
      return;
    }
    clear(grid);
    grid.removeAttribute("aria-busy");
    head.append(h("span", { class: "meta" }, `${page.total} série${page.total > 1 ? "s" : ""}`));
    page.items.forEach((it) => grid.append(poster(it)));
  } catch (e) {
    grid.replaceWith(errorBlock(e.message, () => { invalidateBrowse(); location.hash = location.hash; window.dispatchEvent(new HashChangeEvent("hashchange")); }));
  }
}

export function emptyBlock(title, text) {
  return h("div", { class: "empty" }, h("b", {}, title), text);
}

export function errorBlock(message, retry) {
  return h("div", { class: "notice red" },
    h("span", { class: "grow" }, message),
    retry ? h("button", { class: "btn ghost small", type: "button", onclick: retry }, "Réessayer") : null);
}
