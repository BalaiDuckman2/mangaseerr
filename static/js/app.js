import { api } from "./api.js";
import { clear, h, pendingCount, toast } from "./ui.js";
import { renderAuth } from "./views/auth.js";
import { lastBrowseHref, refreshBrowseStates, renderBrowse } from "./views/browse.js";
import { renderRequests } from "./views/requests.js";
import { renderSettings } from "./views/settings.js";
import { renderSheet } from "./views/sheet.js";

const app = document.getElementById("app");
const searchInput = document.getElementById("search-input");
let current = null; // vue plein écran courante (pour arrêter son rafraîchissement)
let lastBrowseRoute = { name: "discover" };
let prevRoute = null; // route précédente, pour savoir d'où une fiche a été ouverte
const BROWSE = new Set(["discover", "section", "search"]);

function parse() {
  const raw = location.hash.replace(/^#/, "") || "/";
  const [path, qs] = raw.split("?");
  const params = new URLSearchParams(qs || "");
  const parts = path.split("/").filter(Boolean);
  if (parts[0] === "series" && parts[1]) return { name: "series", id: parts[1], replace: params.get("replace") === "1" };
  if (parts[0] === "search") return { name: "search", q: params.get("q") || "" };
  if (parts[0] === "requests") return { name: "requests", focus: Number(params.get("focus")) || null };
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

// ---- coquille persistante de navigation -------------------------------------
// Ouvrir ou fermer une fiche ne reconstruit PAS la page : la grille, les rayons et
// leur position de défilement restent en place ; seule la fiche change à droite.
let shell = null; // { layout, pane, node, sheet, sheetId, mobileY }
const narrow = () => window.matchMedia("(max-width: 980px)").matches;

function saveScroll(node) {
  if (!node) return;
  node._scroll = { y: window.scrollY, rails: [...node.querySelectorAll(".rail")].map((r) => r.scrollLeft) };
}

function restoreScroll(node) {
  const s = node?._scroll;
  if (!s) { window.scrollTo(0, 0); return; }
  const apply = () => {
    node.querySelectorAll(".rail").forEach((r, i) => { r.scrollLeft = s.rails[i] || 0; });
    window.scrollTo(0, s.y);
  };
  apply(); // le nœud est déjà dans le DOM : appliquer tout de suite…
  requestAnimationFrame(apply); // …et une fois la mise en page stabilisée
}

function dropSheet() {
  shell.sheet?.cleanup?.();
  shell.sheet?.remove();
  shell.sheet = null;
}

function showBrowse(browseRoute, withSheet) {
  const node = renderBrowse(browseRoute);
  if (!shell || !app.contains(shell.layout)) {
    shell = { layout: h("div", { class: "layout" }), pane: h("main", { class: "pane" }), node: null, sheet: null };
    shell.layout.append(shell.pane);
    clear(app, shell.layout);
  }
  const wasOpen = !!shell.sheet;
  const closedId = shell.sheetId;
  const focusWasInSheet = wasOpen && (shell.sheet.contains(document.activeElement) || document.activeElement === document.body);
  if (shell.node !== node) {
    saveScroll(shell.node);
    shell.pane.replaceChildren(node);
    shell.node = node;
    restoreScroll(node);
  }
  dropSheet();
  shell.layout.classList.toggle("with-sheet", withSheet);
  // Sur mobile la fiche remplace la grille : on l'ouvre en haut, et on revient
  // à la position d'origine en la fermant.
  if (narrow()) {
    if (withSheet && !wasOpen) { shell.mobileY = window.scrollY; window.scrollTo(0, 0); }
    if (!withSheet && wasOpen && shell.mobileY != null) {
      const y = shell.mobileY; shell.mobileY = null;
      requestAnimationFrame(() => window.scrollTo(0, y));
    }
  }
  // Fiche fermée au clavier : le focus revient sur l'affiche de la série.
  if (!withSheet && focusWasInSheet && closedId) {
    node.querySelector(`.poster[href="#/series/${closedId}"]`)?.focus({ preventScroll: true });
  }
  return shell;
}

function openSheet(sheet, id = null) {
  shell.sheet = sheet;
  shell.sheetId = id;
  shell.layout.append(sheet);
}

// Fermer la fiche : si elle a été ouverte depuis la grille dans cette session, on
// revient en arrière (« Précédent » ne la rouvre pas) ; sinon on remplace l'entrée.
function closeSheet() {
  const depth = history.state?.sheetDepth || 0;
  if (depth > 0) history.go(-depth);
  else location.replace(lastBrowseHref());
}

// Nombre d'entrées d'historique à remonter pour retrouver la grille depuis une fiche
// (0 : fiche ouverte directement, depuis Demandes… → on remplacera l'entrée).
function sheetDepthAfter(prev) {
  if (!prev) return 0;
  if (prev.name === "series") return prev.depth > 0 ? prev.depth + 1 : 0;
  if (prev.name === "al") return prev.depth; // l'entrée #/al/… est remplacée par la fiche
  return BROWSE.has(prev.name) ? 1 : 0;
}

function rememberSheetDepth(r) {
  if (typeof history.state?.sheetDepth !== "number") { // sinon : entrée revisitée (Précédent / Suivant)
    // le paramètre ?replace=1 ne sert qu'à l'ouverture : on le retire de l'adresse
    history.replaceState({ ...(history.state || {}), sheetDepth: sheetDepthAfter(prevRoute) }, "", `#/series/${r.id}`);
  }
  r.depth = history.state.sheetDepth;
}

function route() {
  if (document.body.classList.contains("locked")) return;
  const r = parse();
  current?.cleanup?.();
  current = null;
  setNav(r.name);

  if (r.name === "requests" || r.name === "settings") {
    saveScroll(shell?.node);
    if (shell) dropSheet();
    shell = null;
    searchInput.value = "";
    const view = r.name === "requests" ? renderRequests(r.focus) : renderSettings();
    current = view;
    clear(app, view);
    document.title = `${r.name === "requests" ? "Demandes" : "Réglages"} · Mangaseerr`;
    window.scrollTo(0, 0);
    prevRoute = r;
    return;
  }

  if (r.name === "al") {
    r.depth = sheetDepthAfter(prevRoute);
    prevRoute = r;
    resolveAniList(r);
    return;
  }
  if (r.name !== "series") lastBrowseRoute = r;
  // la barre de recherche ne garde sa requête que tant qu'on est dans cette recherche
  searchInput.value = lastBrowseRoute.name === "search" ? lastBrowseRoute.q : "";
  const browseRoute = r.name === "series" ? { ...lastBrowseRoute, id: r.id } : r;
  showBrowse(browseRoute, r.name === "series");
  if (r.name === "series") {
    rememberSheetDepth(r);
    document.title = "Mangaseerr";
    openSheet(renderSheet(r.id, {
      replace: r.replace,
      onLoaded: (series) => {
        if (parse().id === r.id) document.title = `${series.display_title} · Mangaseerr`;
      },
    }), r.id);
  } else {
    document.title = r.name === "search" ? `« ${r.q} » · Mangaseerr` : "Mangaseerr";
  }
  prevRoute = r;
}

// Une affiche AniList sans fiche MangaDex connue : on la résout, puis on ouvre la fiche
// (ou, à défaut, la recherche par titre). replace() évite une entrée d'historique inutile.
async function resolveAniList(r) {
  showBrowse(lastBrowseRoute, true);
  openSheet(h("aside", { class: "sheet", "aria-busy": "true" }, h("div", { class: "skel", style: "height:180px" }),
    h("p", { class: "meta", style: "margin-top:12px" }, "Recherche de la fiche MangaDex…")));
  try {
    const { mangadex_id } = await api(`/anilist/${r.id}/resolve`);
    // l'affiche pointe désormais directement vers la fiche
    shell?.node?.querySelectorAll(`.poster[data-al="${r.id}"]`).forEach((a) => a.setAttribute("href", `#/series/${mangadex_id}`));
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

// Lien de fermeture de la fiche : un vrai lien (accessible, ouvrable dans un onglet),
// mais un clic simple revient en arrière plutôt que d'empiler une entrée.
document.addEventListener("click", (e) => {
  const a = e.target.closest?.("a.sheet-close");
  if (!a || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
  e.preventDefault();
  closeSheet();
});

const TEXT_INPUT = /^(text|search|url|email|number|password|)$/;
document.addEventListener("keydown", (e) => {
  const el = document.activeElement;
  const tag = el?.tagName;
  if (e.key === "/" && !["INPUT", "TEXTAREA", "SELECT"].includes(tag)) {
    e.preventDefault();
    searchInput.focus();
    return;
  }
  if (e.key !== "Escape" || e.defaultPrevented) return;
  // Dans un champ rempli, Échap le vide d'abord ; un second Échap ferme la fiche.
  if ((tag === "INPUT" && TEXT_INPUT.test(el.type)) || tag === "TEXTAREA") {
    if (el.value) {
      e.preventDefault();
      el.value = "";
      el.dispatchEvent(new Event("input", { bubbles: true }));
      return;
    }
  }
  if (tag === "SELECT") return;
  if (shell?.sheet && parse().name === "series") {
    e.preventDefault();
    closeSheet();
  }
});

// ---- compteur de demandes et bandeau de statut ------------------------------
// Le compteur compte ce qui demande encore de l'attention : en cours + en attente
// (pas les demandes terminées, disponibles dans Komga).
const countEl = document.getElementById("req-count");
function setCount(n) { countEl.textContent = n ? `· ${n}` : ""; }
document.addEventListener("requests:count", (e) => setCount(e.detail));
document.addEventListener("requests:changed", () => refreshCount());
async function refreshCount() {
  try {
    setCount(pendingCount(await api("/requests")));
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

// Onglet de nouveau visible : les bandeaux d'état de la grille gardée en mémoire
// sont rafraîchis (au plus une fois par minute), sans la reconstruire.
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState !== "visible" || document.body.classList.contains("locked")) return;
  if (shell?.node && app.contains(shell.layout)) refreshBrowseStates(shell.node);
  refreshCount();
});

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
  if (shell) dropSheet();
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
