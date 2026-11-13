import { api } from "../api.js";
import { clear, h, poster, skeletonGrid } from "../ui.js";

// Le panneau de navigation (découverte / recherche) est conservé quand on ouvre une
// fiche : la grille ne se recharge pas et reste à gauche, la fiche s'ouvre à droite.
let cached = { key: null, node: null };

export function browseKey(route) {
  return route.name === "search" ? `search:${route.q}` : "discover";
}

export function renderBrowse(route) {
  const key = browseKey(route);
  if (cached.key !== key || !cached.node) {
    cached = { key, node: h("div", {}) };
    if (route.name === "search") loadSearch(cached.node, route.q);
    else loadDiscover(cached.node);
  }
  markCurrent(cached.node, route.id);
  return cached.node;
}

export function lastBrowseHref() {
  return cached.key?.startsWith("search:") ? `#/search?q=${encodeURIComponent(cached.key.slice(7))}` : "#/";
}

export function invalidateBrowse() {
  cached = { key: null, node: null };
}

function markCurrent(node, id) {
  node.querySelectorAll(".poster").forEach((a) => {
    a.setAttribute("aria-current", a.getAttribute("href") === `#/series/${id}` ? "true" : "false");
  });
}

function loadDiscover(node) {
  clear(node,
    section("Populaires", "popular"),
    section("Récemment ajoutés", "recent"));
}

function section(title, kind) {
  const grid = skeletonGrid(12);
  const box = h("section", { class: "section" },
    h("div", { class: "section-head" }, h("h2", { class: "disp" }, title)),
    grid);
  let offset = 0;
  const more = h("button", { class: "btn ghost more", type: "button", hidden: true }, "Afficher plus");

  async function load() {
    try {
      const page = await api(`/discover/${kind}?offset=${offset}`);
      if (offset === 0) clear(grid);
      grid.removeAttribute("aria-busy");
      page.items.forEach((it) => grid.append(poster(it)));
      offset += page.items.length;
      more.hidden = offset >= page.total || page.items.length === 0;
      if (!page.items.length && offset === 0) grid.replaceWith(emptyBlock("Rien à afficher", "MangaDex n'a renvoyé aucune série."));
    } catch (e) {
      grid.replaceWith(errorBlock(e.message, () => { box.replaceWith(section(title, kind)); }));
    }
  }
  more.addEventListener("click", async () => { more.disabled = true; await load(); more.disabled = false; });
  box.append(more);
  load();
  return box;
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
