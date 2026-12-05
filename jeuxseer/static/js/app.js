import { api } from "./api.js";
import { clear, h, toast } from "./ui.js";
import { renderAuth } from "./views/auth.js";
import { renderBrowse, renderConsoles, renderDiscover, renderSearch } from "./views/discover.js";
import { renderGame } from "./views/game.js";
import { renderRequests } from "./views/requests.js";
import { renderSettings } from "./views/settings.js";

// État partagé : consoles activées (noms, dossiers) et rayons de découverte.
export const store = { platforms: [], names: {}, sections: [], sorts: [], filters: {} };

const app = document.getElementById("app");
const shell = document.getElementById("shell");
const authRoot = document.getElementById("auth");
const searchInput = document.getElementById("search-input");
let cleanup = null;

function parseHash() {
  const raw = location.hash.slice(1) || "/";
  const [path, query = ""] = raw.split("?");
  return { parts: path.split("/").filter(Boolean), params: new URLSearchParams(query) };
}

async function route() {
  if (cleanup) { cleanup(); cleanup = null; }
  const { parts, params } = parseHash();
  const [section, arg] = parts;
  document.querySelectorAll("[data-nav]").forEach((a) => {
    const nav = a.dataset.nav;
    const active = (nav === "discover" && (!section || section === "browse" || section === "search"))
      || nav === section || (nav === "consoles" && section === "console");
    a.classList.toggle("active", active);
  });
  if (section !== "search") searchInput.value = "";
  window.scrollTo(0, 0);
  const view = h("div", { class: "view" });
  clear(app, view);
  try {
    if (!section) cleanup = await renderDiscover(view);
    else if (section === "search") cleanup = await renderSearch(view, params.get("q") || "", params.get("platform"), params);
    else if (section === "browse") cleanup = await renderBrowse(view, arg, params.get("platform"), params);
    else if (section === "consoles") cleanup = await renderConsoles(view);
    else if (section === "console") cleanup = await renderBrowse(view, "platform", arg, params);
    else if (section === "game") cleanup = await renderGame(view, Number(arg), params);
    else if (section === "requests") cleanup = await renderRequests(view);
    else if (section === "settings") cleanup = await renderSettings(view);
    else clear(view, h("p", { class: "empty" }, "Page introuvable."));
  } catch (err) {
    if (err.code === "AUTH_REQUIRED") return;
    clear(view, h("p", { class: "empty" }, err.message));
  }
}

document.getElementById("search-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const q = searchInput.value.trim();
  if (q) location.hash = `#/search?q=${encodeURIComponent(q)}`;
});
let searchTimer = null;
searchInput.addEventListener("input", () => {
  clearTimeout(searchTimer);
  const q = searchInput.value.trim();
  if (q.length < 2) return;
  searchTimer = setTimeout(() => {
    const target = `#/search?q=${encodeURIComponent(q)}`;
    if (location.hash.startsWith("#/search")) history.replaceState(null, "", target), route();
    else location.hash = target;
  }, 450);
});

// ---- compteur de demandes et état des services ----------------------------------

export async function refreshCount() {
  try {
    const data = await api("/requests");
    const pending = data.items.filter((r) => r.status !== "completed").length;
    document.getElementById("req-count").textContent = pending || "";
  } catch { /* silencieux */ }
}

const SERVICE_NAMES = { igdb: "IGDB", jackett: "Jackett", deluge: "Deluge" };

async function refreshStatus() {
  const side = document.getElementById("side-status");
  const banner = document.getElementById("status-banner");
  try {
    const st = await api("/status");
    clear(side, Object.entries(st.services).map(([k, v]) =>
      h("span", { class: `svc ${v.ok ? "" : "bad"}`, title: v.ok ? v.detail : v.message }, SERVICE_NAMES[k] || k)));
    const bad = Object.entries(st.services).filter(([, v]) => !v.ok);
    clear(banner, bad.length ? bad.map(([k, v]) => h("div", {}, `${SERVICE_NAMES[k] || k} : ${v.message}`)) : null);
  } catch { /* le bandeau reste tel quel */ }
}

// ---- démarrage ---------------------------------------------------------------

let started = false;

async function start() {
  const meta = await api("/discover");
  store.platforms = meta.platforms;
  store.sections = meta.sections;
  store.sorts = meta.sorts;
  store.filters = meta.filters;
  store.names = Object.fromEntries(meta.platforms.map((p) => [p.key, p.short]));
  authRoot.replaceChildren();
  shell.hidden = false;
  if (!started) {
    started = true;
    window.addEventListener("hashchange", route);
    setInterval(() => { if (document.visibilityState === "visible") refreshStatus(); }, 60_000);
    setInterval(() => { if (document.visibilityState === "visible") refreshCount(); }, 20_000);
  }
  refreshStatus();
  refreshCount();
  route();
}

async function boot() {
  let state;
  try {
    state = await api("/auth/state");
  } catch (err) {
    clear(app, h("p", { class: "empty" }, err.message));
    shell.hidden = false;
    return;
  }
  if (!state.authenticated) {
    shell.hidden = true;
    clear(authRoot, renderAuth(state.setup_required, boot));
    return;
  }
  try {
    await start();
  } catch (err) {
    toast(err.message, "error");
  }
}

document.addEventListener("auth:required", () => { if (!shell.hidden) boot(); });
boot();
