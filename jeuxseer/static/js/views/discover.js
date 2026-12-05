import { api } from "../api.js";
import { store } from "../app.js";
import { card, clear, h, skeletonCards } from "../ui.js";

// Consoles mises en avant sur l'accueil (si activées), dans cet ordre.
const FEATURED = ["switch", "n3ds", "ps2", "gc", "wii", "nds", "psp", "gba", "psx", "n64", "snes"];

function slider(title, path, href) {
  const row = h("div", { class: "row" }, skeletonCards(8));
  const el = h("section", { class: "slider" },
    h("div", { class: "slider-head" }, h("h2", {}, title), h("a", { href }, "Tout voir →")), row);
  let loaded = false;
  const load = async () => {
    if (loaded) return;
    loaded = true;
    try {
      const data = await api(path);
      if (!data.items.length) { el.remove(); return; }
      clear(row, data.items.map((it) => card(it, store.names)));
    } catch (err) {
      clear(row, h("p", { class: "muted small" }, err.message));
    }
  };
  return { el, load };
}

export async function renderDiscover(view) {
  const sliders = [
    ...store.sections.map((s) => slider(s.title, `/discover/${s.key}`, `#/browse/${s.key}`)),
    ...FEATURED.map((k) => store.platforms.find((p) => p.key === k)).filter(Boolean)
      .map((p) => slider(`Incontournables ${p.name}`, `/discover/platform?platform=${p.key}`, `#/console/${p.key}`)),
  ];
  clear(view, h("h1", { class: "page-title" }, "Découvrir"), sliders.map((s) => s.el));
  // Les rayons se chargent quand ils approchent de l'écran (IGDB : 4 requêtes/s).
  const io = new IntersectionObserver((entries) => {
    for (const e of entries) {
      if (!e.isIntersecting) continue;
      io.unobserve(e.target);
      sliders.find((s) => s.el === e.target)?.load();
    }
  }, { rootMargin: "300px" });
  sliders.forEach((s) => io.observe(s.el));
  return () => io.disconnect();
}

function platformChips(current, onPick) {
  return h("div", { class: "chips scroll", style: "margin-bottom:18px" },
    h("button", { class: `chip ${current ? "" : "on"}`, type: "button", onclick: () => onPick(null) }, "Toutes"),
    store.platforms.map((p) => h("button", { class: `chip ${current === p.key ? "on" : ""}`, type: "button",
      onclick: () => onPick(p.key) }, p.short)));
}

// Menus déroulants de tri et de filtres : chaque choix est gardé dans l'adresse (#/browse/...?sort=...).
function select(name, label, options, current, onPick) {
  const sel = h("select", { class: "field filter", "aria-label": label, name },
    options.map((o) => h("option", { value: o.key, selected: o.key === (current || "") }, o.label)));
  sel.addEventListener("change", () => onPick(name, sel.value));
  return h("label", { class: "filter-wrap" }, h("span", {}, label), sel);
}

const FILTER_KEYS = ["sort", "genre", "mode", "decade", "min_rating"];

function browseHash(key, platform, params) {
  const qs = new URLSearchParams();
  for (const k of FILTER_KEYS) if (params.get(k)) qs.set(k, params.get(k));
  if (key === "platform") return `#/console/${platform}${qs.size ? `?${qs}` : ""}`;
  if (platform) qs.set("platform", platform);
  return `#/browse/${key}${qs.size ? `?${qs}` : ""}`;
}

function filterBar(key, platform, params, defaultSort) {
  const f = store.filters;
  const pick = (name, value) => {
    const next = new URLSearchParams(params);
    if (value && !(name === "sort" && value === defaultSort)) next.set(name, value); else next.delete(name);
    location.hash = browseHash(key, platform, next);
  };
  const any = (label) => [{ key: "", label }];
  const active = FILTER_KEYS.slice(1).some((k) => params.get(k));
  return h("div", { class: "filters" },
    select("sort", "Trier par", store.sorts, params.get("sort") || defaultSort, pick),
    select("genre", "Genre", [...any("Tous"), ...f.genres], params.get("genre"), pick),
    select("mode", "Mode", [...any("Tous"), ...f.modes], params.get("mode"), pick),
    select("decade", "Période", [...any("Toutes"), ...f.decades], params.get("decade"), pick),
    select("min_rating", "Note", [...any("Toutes"), ...f.ratings], params.get("min_rating"), pick),
    active ? h("button", { class: "btn ghost filter-reset", type: "button", onclick: () => {
      const next = new URLSearchParams();
      if (params.get("sort")) next.set("sort", params.get("sort"));
      location.hash = browseHash(key, platform, next);
    } }, "Effacer les filtres") : null);
}

export async function renderBrowse(view, key, platform, params = new URLSearchParams()) {
  const p = store.platforms.find((x) => x.key === platform);
  const section = store.sections.find((s) => s.key === key);
  const title = key === "platform" ? (p ? p.name : "Console") : section ? section.title : "Jeux";
  const defaultSort = section ? section.sort : "popular";
  const grid = h("div", { class: "grid" }, skeletonCards(12));
  // Repère en bas de liste : quand il approche de l'écran, la page suivante se charge toute seule.
  const sentinel = h("div", { class: "load-more" });
  const chips = key === "platform" ? null : platformChips(platform, (k) => {
    location.hash = browseHash(key, k, params);
  });
  clear(view, h("h1", { class: "page-title" }, title),
    p && key === "platform" ? h("p", { class: "muted", style: "margin:-12px 0 18px" }, `Dossier : ${p.folder}/`) : null,
    chips, filterBar(key, platform, params, defaultSort), grid, sentinel);
  let page = 1;
  let first = true;
  let loading = false;
  let done = false;
  let io = null;
  const load = async () => {
    if (loading || done) return;
    loading = true;
    sentinel.replaceChildren(h("div", { class: "spinner" }));
    try {
      const qs = new URLSearchParams({ page: String(page) });
      if (platform) qs.set("platform", platform);
      for (const k of FILTER_KEYS) if (params.get(k)) qs.set(k, params.get(k));
      const data = await api(`/discover/${key}?${qs}`);
      if (first) { grid.replaceChildren(); first = false; }
      grid.append(...data.items.map((it) => card(it, store.names)));
      if (!grid.children.length) {
        grid.replaceWith(h("p", { class: "empty" }, "Aucun jeu ne correspond à ces filtres."));
      }
      done = !data.next_page;
      page = data.next_page || page;
      sentinel.replaceChildren();
    } catch (err) {
      // Pas de boucle d'erreurs : on propose de réessayer.
      done = true;
      sentinel.replaceChildren(h("p", { class: "muted small" }, err.message, " "),
        h("button", { class: "btn ghost", type: "button", onclick: () => { done = false; load(); } }, "Réessayer"));
      if (first) grid.replaceChildren();
    } finally {
      loading = false;
    }
    if (done) { io?.disconnect(); return; }
    // Si la page ne remplit pas encore l'écran, on enchaîne sans attendre un scroll.
    if (sentinel.getBoundingClientRect().top < window.innerHeight + 600) load();
  };
  io = new IntersectionObserver((entries) => {
    if (entries.some((e) => e.isIntersecting)) load();
  }, { rootMargin: "600px" });
  await load();
  if (!done) io.observe(sentinel);
  return () => { done = true; io.disconnect(); };
}

const SEARCH_SORTS = [
  { key: "", label: "Pertinence" },
  { key: "popular", label: "Popularité" },
  { key: "rating", label: "Meilleure note" },
  { key: "newest", label: "Plus récents" },
  { key: "oldest", label: "Plus anciens" },
  { key: "title", label: "Titre (A → Z)" },
];

function sortItems(items, sort) {
  const by = {
    popular: (a, b) => (b.popularity || 0) - (a.popularity || 0),
    rating: (a, b) => (b.rating || 0) - (a.rating || 0),
    newest: (a, b) => (b.year || 0) - (a.year || 0),
    oldest: (a, b) => (a.year || 9999) - (b.year || 9999),
    title: (a, b) => a.title.localeCompare(b.title, "fr"),
  }[sort];
  return by ? [...items].sort(by) : items;
}

export async function renderSearch(view, q, platform, params = new URLSearchParams()) {
  const input = document.getElementById("search-input");
  if (input.value !== q) input.value = q;
  const sort = params.get("sort") || "";
  const hashFor = (k, s) => `#/search?q=${encodeURIComponent(q)}${k ? `&platform=${k}` : ""}${s ? `&sort=${s}` : ""}`;
  const grid = h("div", { class: "grid" }, skeletonCards(12));
  clear(view, h("h1", { class: "page-title" }, `Résultats pour « ${q} »`),
    platformChips(platform, (k) => { location.hash = hashFor(k, sort); }),
    h("div", { class: "filters" },
      select("sort", "Trier par", SEARCH_SORTS, sort, (_, v) => { location.hash = hashFor(platform, v); })),
    grid);
  const qs = new URLSearchParams({ q });
  if (platform) qs.set("platform", platform);
  const data = await api(`/search?${qs}`);
  if (!data.items.length) {
    grid.replaceWith(h("p", { class: "empty" }, "Aucun jeu trouvé sur les consoles activées. Essayez le titre anglais."));
    return;
  }
  clear(grid, sortItems(data.items, sort).map((it) => card(it, store.names)));
}

export async function renderConsoles(view) {
  const families = [...new Set(store.platforms.map((p) => p.family))];
  clear(view, h("h1", { class: "page-title" }, "Consoles"),
    h("p", { class: "muted", style: "margin-top:-12px" }, "Chaque jeu demandé arrive dans le dossier de sa console, comme sur la carte SD de la Thor."),
    families.map((f) => [
      h("h2", { class: "family-title" }, f),
      h("div", { class: "consoles" }, store.platforms.filter((p) => p.family === f).map((p) =>
        h("a", { class: "console-tile", href: `#/console/${p.key}`, dataset: { family: p.family } },
          h("b", {}, p.name), h("span", {}, `Roms/${p.folder}`)))),
    ]));
}
