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
  check: '<path d="m5 12.5 4.5 4.5L19 7.5"/>',
  clock: '<circle cx="12" cy="12" r="8"/><path d="M12 8v4l3 2"/>',
  download: '<path d="M12 4v11M7 10l5 5 5-5M5 19h14"/>',
  bolt: '<path d="M13 3 5 13.5h6L10 21l8-10.5h-6z"/>',
  search: '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
  trash: '<path d="M4 7h16M10 11v6M14 11v6M6 7l1 12a1 1 0 0 0 1 1h8a1 1 0 0 0 1-1l1-12M9 7V4h6v3"/>',
  refresh: '<path d="M20 11a8 8 0 1 0-2.3 5.7"/><path d="M20 5v6h-6"/>',
  external: '<path d="M14 4h6v6M20 4l-9 9"/><path d="M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/>',
  back: '<path d="M15 6l-6 6 6 6"/>',
  folder: '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
};

export function icon(name) {
  const span = document.createElement("span");
  span.innerHTML = `<svg class="icon" viewBox="0 0 24 24" aria-hidden="true">${ICONS[name] || ""}</svg>`;
  return span.firstChild;
}

export function toast(message, kind = "info", ms = 5000) {
  const box = document.getElementById("toasts");
  const t = h("div", { class: `toast ${kind}`, role: kind === "error" ? "alert" : "status" },
    h("span", { class: "toast-text" }, message),
    h("button", { class: "toast-close", type: "button", "aria-label": "Fermer" }, icon("close")));
  t.addEventListener("click", () => t.remove());
  box.append(t);
  if (kind !== "error") setTimeout(() => t.remove(), ms);
}

export async function busy(btn, fn) {
  if (btn.classList.contains("busy")) return;
  btn.classList.add("busy");
  btn.disabled = true;
  try { return await fn(); } finally {
    btn.classList.remove("busy");
    btn.disabled = false;
  }
}

// ---- affiches ----------------------------------------------------------------

export const STATE_LABEL = { available: "Téléchargé", requested: "Demandé" };

export function card(item, platformNames = {}) {
  const img = item.cover_url
    ? h("img", { src: item.cover_url, alt: "", loading: "lazy", decoding: "async" })
    : h("div", { class: "noimg" }, item.title);
  return h("a", { class: "card", href: `#/game/${item.id}`, title: item.title },
    img,
    item.rating ? h("span", { class: "rating" }, item.rating) : null,
    item.state ? h("span", { class: `state ${item.state}`, title: STATE_LABEL[item.state] },
      icon(item.state === "available" ? "check" : "clock")) : null,
    h("div", { class: "overlay" },
      item.year ? h("span", { class: "y" }, item.year) : null,
      h("span", { class: "t" }, item.title),
      h("span", { class: "p" }, (item.platforms || []).slice(0, 4).map((k) => h("span", {}, platformNames[k] || k)))));
}

export function skeletonCards(n = 8) {
  return Array.from({ length: n }, () => h("div", { class: "card skeleton" }));
}

// ---- formats -----------------------------------------------------------------

export function bytes(n) {
  if (n === null || n === undefined) return "";
  const u = ["o", "Ko", "Mo", "Go", "To"];
  let i = 0;
  while (n >= 1024 && i < u.length - 1) { n /= 1024; i++; }
  return `${n.toFixed(n < 10 && i > 0 ? 1 : 0)} ${u[i]}`;
}

export function speed(n) { return n ? `${bytes(n)}/s` : ""; }

export function eta(sec) {
  if (!sec || sec < 0) return "";
  const h_ = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60);
  return h_ ? `${h_} h ${m} min` : m ? `${m} min` : `${sec} s`;
}

export function ago(iso) {
  if (!iso) return "";
  const s = (Date.now() - new Date(iso).getTime()) / 1000;
  if (s < 60) return "à l'instant";
  if (s < 3600) return `il y a ${Math.floor(s / 60)} min`;
  if (s < 86400) return `il y a ${Math.floor(s / 3600)} h`;
  return `il y a ${Math.floor(s / 86400)} j`;
}

export function dateFr(iso) {
  return iso ? new Date(iso).toLocaleDateString("fr-FR", { day: "numeric", month: "long", year: "numeric" }) : "";
}
