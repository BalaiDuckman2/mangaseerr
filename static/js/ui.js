// Petits utilitaires DOM. Tout le texte passe par textContent : les titres de
// torrents viennent de tiers et ne doivent jamais être interprétés comme du HTML.

export function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") el.className = v;
    else if (k === "style") el.style.cssText = v;
    else if (k.startsWith("on") && typeof v === "function") el.addEventListener(k.slice(2), v);
    else if (k === "dataset") Object.assign(el.dataset, v);
    else if (v === true) el.setAttribute(k, "");
    else el.setAttribute(k, v);
  }
  append(el, children);
  return el;
}

function append(el, children) {
  for (const c of children.flat(Infinity)) {
    if (c === null || c === undefined || c === false) continue;
    el.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
}

export function clear(el, ...children) {
  el.replaceChildren();
  append(el, children);
  return el;
}

const ICONS = {
  close: '<path d="M6 6l12 12M18 6 6 18"/>',
  send: '<path d="M5 12h13M13 6l6 6-6 6"/>',
  refresh: '<path d="M20 11a8 8 0 1 0-2.3 5.7"/><path d="M20 5v6h-6"/>',
  external: '<path d="M14 4h6v6M20 4l-9 9"/><path d="M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/>',
  clock: '<circle cx="12" cy="12" r="8"/><path d="M12 8v4l3 2"/>',
  scan: '<path d="M4 8V5a1 1 0 0 1 1-1h3M16 4h3a1 1 0 0 1 1 1v3M20 16v3a1 1 0 0 1-1 1h-3M8 20H5a1 1 0 0 1-1-1v-3M4 12h16"/>',
  trash: '<path d="M4 7h16M10 11v6M14 11v6M6 7l1 12a1 1 0 0 0 1 1h8a1 1 0 0 0 1-1l1-12M9 7V4h6v3"/>',
  star: '<path d="m12 4 2.4 5 5.4.6-4 3.7 1.1 5.3L12 16l-4.9 2.6L8.2 13.3l-4-3.7L9.6 9z"/>',
};

export function icon(name) {
  const span = document.createElement("span");
  span.innerHTML = `<svg class="icon" viewBox="0 0 24 24" aria-hidden="true">${ICONS[name] || ""}</svg>`;
  return span.firstChild;
}

// Toasts : les erreurs restent jusqu'à ce qu'on les ferme ; les autres disparaissent
// après `ms`, délai mis en pause tant que la souris ou le focus est dessus.
export function toast(message, kind = "info", ms = 6000) {
  const box = document.getElementById("toasts");
  const close = h("button", { class: "toast-close", type: "button", "aria-label": "Fermer la notification" }, icon("close"));
  const t = h("div", { class: `toast ${kind}`, role: kind === "error" ? "alert" : "status" },
    h("span", { class: "toast-text" }, message), close);
  let timer = null;
  let left = ms;
  let started = 0;
  const dismiss = () => { clearTimeout(timer); timer = null; t.remove(); };
  const run = () => {
    if (kind === "error" || timer !== null || !t.isConnected) return;
    started = Date.now();
    timer = setTimeout(dismiss, left);
  };
  const pause = () => {
    if (timer === null) return;
    clearTimeout(timer);
    timer = null;
    left = Math.max(1500, left - (Date.now() - started));
  };
  t.addEventListener("click", dismiss);
  t.addEventListener("mouseenter", pause);
  t.addEventListener("mouseleave", () => { if (!t.contains(document.activeElement)) run(); });
  t.addEventListener("focusin", pause);
  t.addEventListener("focusout", (e) => { if (!t.contains(e.relatedTarget) && !t.matches(":hover")) run(); });
  box.append(t);
  run();
}

// État d'une demande → clé de bandeau (table STATE), pour la fiche et les affiches.
export function requestStateKey(item) {
  if (!item) return null;
  if (["error", "missing"].includes(item.live_state)) return item.live_state;
  return { waiting: "waiting", sent: "requested", downloading: "downloading", completed: "downloaded",
    scanning: "downloaded", available: "in_komga" }[item.status] || null;
}

// Pose (ou retire) le bandeau d'état d'une couverture ; ne rejoue pas l'animation
// si le bandeau affiché est déjà le bon.
export function setObi(coverEl, stateKey) {
  if (!coverEl) return;
  const st = STATE[stateKey];
  const old = coverEl.querySelector(".obi");
  if (old && st && old.textContent === st.label && old.classList.contains(st.color)) return;
  old?.remove();
  if (st) coverEl.append(h("div", { class: `obi ${st.color}` }, st.label));
}

// Frise d'étapes tamponnées (Demandes et fiche) : une étape franchie reste visible.
const ORDER = ["sent", "downloading", "completed", "scanning", "available"];
export function requestSteps(item, komgaEnabled) {
  const idx = ORDER.indexOf(item.status);
  const live = item.live_state;
  const list = [
    { key: "sent", label: "Envoyée", reached: idx >= 0 },
    { key: "downloading", label: "Téléchargement", reached: idx >= 1 },
    { key: "completed", label: "Téléchargée", reached: idx >= 2 },
  ];
  if (komgaEnabled) {
    list.push({ key: "scanning", label: "Scannée", reached: idx >= 3 });
    list.push({ key: "available", label: "Dans Komga", reached: idx >= 4 });
  }
  const now = [...list].reverse().find((s) => s.reached);
  return h("div", { class: "steps", "aria-label": "Étapes de la demande" }, list.map((s) => {
    let cls = "step";
    if (s === now) {
      cls += " now";
      if (s.key === "available") cls += " green";
      if (["error", "missing"].includes(live)) cls = "step done";
    } else if (s.reached) cls += " done";
    return h("span", { class: cls }, s.label);
  }));
}

// Progression, vitesse et temps restant d'une demande envoyée (null si terminée).
// États où la demande n'avancera plus seule : « Chercher un autre torrent » est mis en avant.
export const FAILED_STATES = ["error", "missing", "stalled"];

export function requestLive(it) {
  if (it.live_state === "available") return null;
  const pct = it.progress;
  const known = pct !== null && pct !== undefined;
  const liveColor = { error: "red", missing: "red", stalled: "red", paused: "orange", unknown: "orange" }[it.live_state] || "ink";
  // L'étape tamponnée dit déjà « téléchargement / scannée » : la pastille n'apparaît
  // que pour ce que la frise ne dit pas (pause, erreur, introuvable, seed…).
  const liveTag = ["downloading", "scanning", "completed"].includes(it.live_state) ? null
    : h("span", { class: `tag ${liveColor}` }, it.live_label);
  return h("div", { class: "req-live" },
    known
      ? h("div", { class: "progress", role: "progressbar", "aria-label": "Progression du téléchargement",
          "aria-valuemin": "0", "aria-valuemax": "100", "aria-valuenow": String(pct) },
        h("i", { style: `width:${pct}%` }))
      : null,
    h("div", { class: "req-numbers" },
      liveTag,
      known ? h("span", {}, `${pct.toLocaleString("fr-FR")} %`) : null,
      it.live_state === "downloading" ? h("span", {}, speed(it.speed)) : null,
      it.live_state === "downloading" ? h("span", {}, `reste ${eta(it.eta)}`) : null,
      ["downloading", "stalled"].includes(it.live_state) && it.seeds != null
        ? h("span", {}, `${it.seeds} seeder${it.seeds > 1 ? "s" : ""} connecté${it.seeds > 1 ? "s" : ""}`
          + (it.swarm_seeds != null && it.swarm_seeds >= 0 ? ` sur ${it.swarm_seeds}` : "")) : null));
}

// Problème à afficher sous une demande : celui de Deluge prime sur celui de Komga.
export function requestError(it) {
  if (it.live_state === "stalled") {
    // pastille rouge + ce que la recherche d'un autre torrent a donné
    const found = it.last_search_result && it.last_search_at >= it.stalled_at;
    return h("div", { class: "req-error" }, found ? it.last_search_result
      : "Aucune donnée reçue depuis longtemps : recherche d'un autre torrent en cours…");
  }
  if (["error", "missing"].includes(it.live_state)) return null; // déjà dit par la pastille rouge
  return it.komga_error ? h("div", { class: "req-error" }, it.komga_error) : null;
}

// Vrai si l'utilisateur est en train d'agir dans ce nœud : bouton armé ou occupé,
// édition en cours, ou focus clavier à l'intérieur. On ne le reconstruit pas alors.
export function isEngaged(node) {
  return !!node && (node.querySelector(".armed, .busy, [data-editing]") !== null
    || node.contains(document.activeElement));
}

// Compteur de la navigation : en cours + en attente (les terminées n'y comptent pas).
export function pendingCount(data) {
  return data.active.filter((it) => it.status !== "available").length + data.waiting.length;
}

// Signale à la coquille qu'une demande a changé (compteur de la navigation).
export function requestsChanged() {
  document.dispatchEvent(new CustomEvent("requests:changed"));
}

export function reducedMotion() {
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

export const STATE = {
  waiting: { label: "En attente", color: "orange" },
  requested: { label: "Demandée", color: "yellow" },
  downloading: { label: "Téléchargement", color: "yellow" },
  downloaded: { label: "Téléchargée", color: "yellow" },
  in_komga: { label: "Dans Komga", color: "green" },
  missing: { label: "Introuvable", color: "red" },
  error: { label: "Erreur", color: "red" },
};

export function cover(url, title, cls = "cover", lazy = true) {
  const box = h("div", { class: cls });
  if (url) {
    const img = h("img", { src: url, alt: "", loading: lazy ? "lazy" : "eager", decoding: "async" });
    img.addEventListener("error", () => img.replaceWith(h("div", { class: "noimg" }, title)));
    box.append(img);
  } else {
    box.append(h("div", { class: "noimg" }, title));
  }
  return box;
}

export function poster(item, { current = false } = {}) {
  const c = cover(item.cover_url, item.display_title);
  const st = STATE[item.state];
  if (st) c.append(h("div", { class: `obi ${st.color}` }, st.label));
  const volumes = item.volumes ? `${item.volumes} tome${item.volumes > 1 ? "s" : ""}` : null;
  const facts = [item.year, volumes || item.status_label].filter(Boolean).join(" · ");
  return h(
    "a",
    { class: "poster", href: item.href || `#/series/${item.id}`, "aria-current": current ? "true" : null,
      "data-al": item.anilist_id || null,
      "aria-label": `${item.display_title}${st ? ` — ${st.label}` : ""}` },
    c,
    h("div", { class: "t" }, item.display_title),
    facts ? h("div", { class: "meta" }, facts) : null,
  );
}

export function skeletonGrid(n = 12) {
  return h("div", { class: "grid", "aria-busy": "true" },
    Array.from({ length: n }, () => h("div", {}, h("div", { class: "cover skel" }),
      h("div", { class: "skel", style: "height:12px;margin-top:9px;width:80%" }))));
}

export function bytes(n) {
  if (!n) return "—";
  const u = ["o", "Ko", "Mo", "Go", "To"];
  let i = 0;
  while (n >= 1024 && i < u.length - 1) { n /= 1024; i++; }
  return `${n.toLocaleString("fr-FR", { maximumFractionDigits: n < 10 && i > 1 ? 1 : 0 })} ${u[i]}`;
}

export function speed(n) {
  return n ? `${bytes(n)}/s` : "—";
}

export function eta(sec) {
  if (!sec || sec < 0) return "—";
  if (sec < 60) return `${Math.round(sec)} s`;
  if (sec < 3600) return `${Math.round(sec / 60)} min`;
  const hrs = Math.floor(sec / 3600);
  if (hrs < 48) return `${hrs} h ${String(Math.round((sec % 3600) / 60)).padStart(2, "0")}`;
  return `${Math.round(hrs / 24)} j`;
}

const rtf = new Intl.RelativeTimeFormat("fr", { numeric: "auto" });
export function ago(iso) {
  if (!iso) return "—";
  const d = (new Date(iso).getTime() - Date.now()) / 1000;
  const abs = Math.abs(d);
  if (abs < 60) return "à l'instant";
  if (abs < 3600) return rtf.format(Math.round(d / 60), "minute");
  if (abs < 86400) return rtf.format(Math.round(d / 3600), "hour");
  if (abs < 86400 * 30) return rtf.format(Math.round(d / 86400), "day");
  return new Date(iso).toLocaleDateString("fr-FR", { day: "numeric", month: "short", year: "numeric" });
}

export function datetime(iso) {
  return iso ? new Date(iso).toLocaleString("fr-FR", { dateStyle: "medium", timeStyle: "short" }) : "—";
}

// Bouton qui affiche un état occupé pendant une action asynchrone.
export async function busy(btn, fn) {
  if (btn.classList.contains("busy")) return;
  btn.classList.add("busy");
  btn.setAttribute("aria-busy", "true");
  try {
    return await fn();
  } finally {
    btn.classList.remove("busy");
    btn.removeAttribute("aria-busy");
  }
}

// Bouton destructif en deux temps (pas de modale). `label` peut être une fonction
// (libellé recalculé à chaque armement, ex. « Confirmer : retirer 3 »).
export function confirmButton(label, confirmLabel, onConfirm, cls = "btn ghost danger small") {
  const text = h("span", {}, label);
  const btn = h("button", { class: cls, type: "button" }, icon("trash"), text);
  let timer;
  const disarm = () => { btn.classList.remove("armed"); text.textContent = label; };
  btn.addEventListener("click", async () => {
    if (!btn.classList.contains("armed")) {
      btn.classList.add("armed");
      text.textContent = typeof confirmLabel === "function" ? confirmLabel() : confirmLabel;
      timer = setTimeout(disarm, 4000);
      return;
    }
    clearTimeout(timer);
    await busy(btn, onConfirm);
    if (btn.isConnected) disarm();
  });
  return btn;
}
