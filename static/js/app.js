import { api } from "./api.js";
import { clear, h } from "./ui.js";
import { renderBrowse } from "./views/browse.js";
import { renderRequests } from "./views/requests.js";
import { renderSettings } from "./views/settings.js";
import { renderSheet } from "./views/sheet.js";

const app = document.getElementById("app");
const searchInput = document.getElementById("search-input");
let current = null; // vue plein écran courante (pour arrêter son rafraîchissement)
let lastBrowseRoute = { name: "discover" };

function parse() {
  const raw = location.hash.replace(/^#/, "") || "/";
  const [path, qs] = raw.split("?");
  const params = new URLSearchParams(qs || "");
  const parts = path.split("/").filter(Boolean);
  if (parts[0] === "series" && parts[1]) return { name: "series", id: parts[1] };
  if (parts[0] === "search") return { name: "search", q: params.get("q") || "" };
  if (parts[0] === "requests") return { name: "requests" };
  if (parts[0] === "settings") return { name: "settings" };
  return { name: "discover" };
}

function setNav(name) {
  const active = { discover: "discover", search: "discover", series: "discover", requests: "requests", settings: "settings" }[name];
  document.querySelectorAll("[data-nav]").forEach((a) => {
    if (a.dataset.nav === active) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  });
}

function route() {
  const r = parse();
  current?.cleanup?.();
  current = null;
  setNav(r.name);

  if (r.name === "requests" || r.name === "settings") {
    const view = r.name === "requests" ? renderRequests() : renderSettings();
    current = view;
    clear(app, view);
    document.title = `${r.name === "requests" ? "Demandes" : "Réglages"} · Mangaseerr`;
    window.scrollTo(0, 0);
    return;
  }

  if (r.name !== "series") lastBrowseRoute = r;
  if (r.name === "search") searchInput.value = r.q;
  const browseRoute = r.name === "series" ? { ...lastBrowseRoute, id: r.id } : r;
  const pane = h("main", { class: "pane" }, renderBrowse(browseRoute));
  const layout = h("div", { class: `layout${r.name === "series" ? " with-sheet" : ""}` }, pane);
  if (r.name === "series") {
    layout.append(renderSheet(r.id, () => route()));
    document.title = "Fiche · Mangaseerr";
  } else {
    document.title = r.name === "search" ? `« ${r.q} » · Mangaseerr` : "Mangaseerr";
  }
  clear(app, layout);
}

document.getElementById("search-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const q = searchInput.value.trim();
  if (q) location.hash = `#/search?q=${encodeURIComponent(q)}`;
});
document.addEventListener("keydown", (e) => {
  if (e.key === "/" && !["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement?.tagName)) {
    e.preventDefault();
    searchInput.focus();
  }
});

// ---- compteur de demandes et bandeau de statut ------------------------------
const countEl = document.getElementById("req-count");
document.addEventListener("requests:count", (e) => { countEl.textContent = e.detail ? `· ${e.detail}` : ""; });
async function refreshCount() {
  try {
    const d = await api("/requests");
    countEl.textContent = d.active.length + d.waiting.length ? `· ${d.active.length + d.waiting.length}` : "";
  } catch { /* le bandeau de statut signale déjà le problème */ }
}

const banner = document.getElementById("status-banner");
const NAMES = { jackett: "Jackett", deluge: "Deluge", mangadex: "MangaDex", komga: "Komga" };
async function refreshStatus() {
  try {
    const st = await api("/status");
    const bad = Object.entries(st.services).filter(([, s]) => !s.ok);
    if (!bad.length) { banner.classList.remove("on"); clear(banner); return; }
    clear(banner, bad.map(([k, s], i) => [i ? " " : "", h("b", {}, `${NAMES[k] || k} : `), s.message]),
      " ", h("a", { href: "#/settings" }, "Voir les réglages"));
    banner.classList.add("on");
  } catch (e) {
    clear(banner, h("b", {}, "Mangaseerr : "), e.message);
    banner.classList.add("on");
  }
}

window.addEventListener("hashchange", route);
route();
refreshStatus();
refreshCount();
setInterval(() => { if (document.visibilityState === "visible") refreshStatus(); }, 60_000);
