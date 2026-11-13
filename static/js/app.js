import { api } from "./api.js";
import { clear, h, toast } from "./ui.js";
import { renderAuth } from "./views/auth.js";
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
  if (parts[0] === "al" && /^\d+$/.test(parts[1] || "")) return { name: "al", id: Number(parts[1]), title: params.get("t") || "" };
  const genre = params.get("genre") || null;
  if (parts[0] === "discover" && parts[1]) return { name: "section", key: parts[1], genre };
  return { name: "discover", genre };
}

function setNav(name) {
  const active = { discover: "discover", section: "discover", al: "discover", search: "discover", series: "discover",
    requests: "requests", settings: "settings" }[name];
  document.querySelectorAll("[data-nav]").forEach((a) => {
    if (a.dataset.nav === active) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  });
}

function route() {
  if (document.body.classList.contains("locked")) return;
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

  if (r.name === "al") {
    resolveAniList(r);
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

// Une affiche AniList sans fiche MangaDex connue : on la résout, puis on ouvre la fiche
// (ou, à défaut, la recherche par titre). replace() évite une entrée d'historique inutile.
async function resolveAniList(r) {
  const pane = h("main", { class: "pane" }, renderBrowse(lastBrowseRoute));
  const sheet = h("aside", { class: "sheet", "aria-busy": "true" }, h("div", { class: "skel", style: "height:180px" }),
    h("p", { class: "meta", style: "margin-top:12px" }, "Recherche de la fiche MangaDex…"));
  clear(app, h("div", { class: "layout with-sheet" }, pane, sheet));
  try {
    const { mangadex_id } = await api(`/anilist/${r.id}/resolve`);
    if (parse().name === "al") location.replace(`#/series/${mangadex_id}`);
  } catch (e) {
    toast(e.message, e.code === "NOT_ON_MANGADEX" ? "info" : "error");
    if (parse().name === "al") location.replace(r.title ? `#/search?q=${encodeURIComponent(r.title)}` : "#/");
  }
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
const NAMES = { jackett: "Jackett", deluge: "Deluge", mangadex: "MangaDex", anilist: "AniList", komga: "Komga" };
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

// ---- démarrage : connexion d'abord ------------------------------------------
let started = false;
let statusTimer = null;

async function boot() {
  let st;
  try {
    st = await api("/auth/state");
  } catch (e) {
    clear(app, h("main", { class: "auth-page" }, h("div", { class: "notice red" }, e.message)));
    return;
  }
  if (!st.authenticated) {
    lock(st.setup_required);
    return;
  }
  document.body.classList.remove("locked");
  if (!started) {
    started = true;
    window.addEventListener("hashchange", route);
  }
  route();
  refreshStatus();
  refreshCount();
  clearInterval(statusTimer);
  statusTimer = setInterval(() => { if (document.visibilityState === "visible") refreshStatus(); }, 60_000);
}

function lock(setupRequired) {
  current?.cleanup?.();
  current = null;
  clearInterval(statusTimer);
  banner.classList.remove("on");
  document.body.classList.add("locked");
  document.title = "Connexion · Mangaseerr";
  clear(app, renderAuth(setupRequired, boot));
}

document.addEventListener("auth:required", () => {
  if (!document.body.classList.contains("locked")) lock(false);
});
document.addEventListener("auth:logout", () => lock(false));

boot();
