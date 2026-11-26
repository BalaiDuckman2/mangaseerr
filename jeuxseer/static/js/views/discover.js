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

export async function renderBrowse(view, key, platform) {
  const p = store.platforms.find((x) => x.key === platform);
  const section = store.sections.find((s) => s.key === key);
  const title = key === "platform" ? (p ? p.name : "Console") : section ? section.title : "Jeux";
  const grid = h("div", { class: "grid" }, skeletonCards(12));
  const more = h("button", { class: "btn", type: "button", style: "margin:24px auto 0;display:flex" }, "Afficher plus");
  more.hidden = true;
  const chips = key === "platform" ? null : platformChips(platform, (k) => {
    location.hash = `#/browse/${key}${k ? `?platform=${k}` : ""}`;
  });
  clear(view, h("h1", { class: "page-title" }, title),
    p && key === "platform" ? h("p", { class: "muted", style: "margin:-12px 0 18px" }, `Dossier : ${p.folder}/`) : null,
    chips, grid, more);
  let page = 1;
  let first = true;
  const load = async () => {
    const qs = new URLSearchParams({ page: String(page) });
    if (platform) qs.set("platform", platform);
    const data = await api(`/discover/${key}?${qs}`);
    if (first) { grid.replaceChildren(); first = false; }
    grid.append(...data.items.map((it) => card(it, store.names)));
    if (!grid.children.length) grid.replaceWith(h("p", { class: "empty" }, "Aucun jeu."));
    more.hidden = !data.next_page;
    page = data.next_page || page;
  };
  more.addEventListener("click", async () => {
    more.disabled = true;
    try { await load(); } finally { more.disabled = false; }
  });
  await load();
}

export async function renderSearch(view, q, platform) {
  const input = document.getElementById("search-input");
  if (input.value !== q) input.value = q;
  const grid = h("div", { class: "grid" }, skeletonCards(12));
  clear(view, h("h1", { class: "page-title" }, `Résultats pour « ${q} »`),
    platformChips(platform, (k) => {
      location.hash = `#/search?q=${encodeURIComponent(q)}${k ? `&platform=${k}` : ""}`;
    }), grid);
  const qs = new URLSearchParams({ q });
  if (platform) qs.set("platform", platform);
  const data = await api(`/search?${qs}`);
  if (!data.items.length) {
    grid.replaceWith(h("p", { class: "empty" }, "Aucun jeu trouvé sur les consoles activées. Essayez le titre anglais."));
    return;
  }
  clear(grid, data.items.map((it) => card(it, store.names)));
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
