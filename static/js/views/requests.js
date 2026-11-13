import { api } from "../api.js";
import { ago, busy, clear, confirmButton, cover, datetime, eta, h, icon, speed, toast } from "../ui.js";
import { emptyBlock, errorBlock, invalidateBrowse } from "./browse.js";

const POLL_MS = 5000;

// Étapes tamponnées : une étape franchie reste visible (rien ne disparaît).
const ORDER = ["sent", "downloading", "completed", "scanning", "available"];
function steps(item, komgaEnabled) {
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

export function renderRequests() {
  const page = h("div", { class: "page" });
  const activeBox = h("section", { class: "section" });
  const waitingBox = h("section", { class: "section" });
  page.append(
    h("div", { class: "page-head" }, h("h1", { class: "disp" }, "Demandes")),
    h("p", { class: "page-note" }, "Retirer une demande de cette liste ne supprime ni le torrent ni les fichiers dans Deluge."),
    activeBox, waitingBox);

  let timer = null;
  let stopped = false;
  async function refresh() {
    if (stopped) return;
    try {
      const data = await api("/requests");
      drawActive(activeBox, data, refresh);
      drawWaiting(waitingBox, data, refresh);
      document.dispatchEvent(new CustomEvent("requests:count", { detail: data.active.length + data.waiting.length }));
    } catch (e) {
      if (!activeBox.childElementCount) clear(activeBox, errorBlock(e.message, refresh));
    }
    schedule();
  }
  function schedule() {
    clearTimeout(timer);
    if (!stopped && document.visibilityState === "visible") timer = setTimeout(refresh, POLL_MS);
  }
  const onVis = () => { if (document.visibilityState === "visible") refresh(); else clearTimeout(timer); };
  document.addEventListener("visibilitychange", onVis);
  page.cleanup = () => { stopped = true; clearTimeout(timer); document.removeEventListener("visibilitychange", onVis); };

  clear(activeBox, h("div", { class: "skel", style: "height:96px" }));
  refresh();
  return page;
}

function drawActive(box, data, refresh) {
  const head = h("div", { class: "section-head" }, h("h2", { class: "disp" }, "En cours et terminées"),
    h("span", { class: "meta" }, String(data.active.length)));
  const nodes = [head];
  if (data.deluge_error) nodes.push(h("div", { class: "notice red", style: "margin-bottom:8px" }, data.deluge_error));
  if (!data.active.length) nodes.push(emptyBlock("Aucune demande", "Ouvrez une série depuis Découvrir pour lancer un téléchargement."));
  data.active.forEach((it) => nodes.push(activeRow(it, data.komga_enabled, refresh)));
  clear(box, nodes);
}

function activeRow(it, komgaEnabled, refresh) {
  const pct = it.progress;
  const known = pct !== null && pct !== undefined;
  const failed = ["error", "missing"].includes(it.live_state);
  const showLive = it.live_state !== "available";
  const actions = h("div", { class: "req-actions" });
  if (it.komga_url) {
    actions.append(h("a", { class: "btn obi-btn small", href: it.komga_url, target: "_blank", rel: "noopener" }, icon("external"), "Ouvrir dans Komga"));
  }
  if (it.can_scan && it.status !== "available") {
    const scan = h("button", { class: "btn ghost small", type: "button" }, icon("scan"), "Scanner maintenant");
    scan.addEventListener("click", () => busy(scan, async () => {
      try { await api(`/requests/${it.id}/scan`, { method: "POST" }); toast("Scan Komga lancé.", "ok"); refresh(); }
      catch (e) { toast(e.message, "error"); }
    }));
    actions.append(scan);
  }
  actions.append(confirmButton("Retirer", "Confirmer le retrait", async () => {
    try { await api(`/requests/${it.id}`, { method: "DELETE" }); invalidateBrowse(); refresh(); }
    catch (e) { toast(e.message, "error"); }
  }));

  const liveColor = { error: "red", missing: "red", paused: "orange", unknown: "orange" }[it.live_state] || "ink";
  // L'étape tamponnée dit déjà « téléchargement / scannée » : la pastille n'apparaît
  // que pour ce que la frise ne dit pas (pause, erreur, introuvable, seed…).
  const liveTag = ["downloading", "scanning", "completed"].includes(it.live_state) ? null
    : h("span", { class: `tag ${liveColor}` }, it.live_label);
  return h("article", { class: "req" },
    h("a", { href: `#/series/${it.mangadex_id}`, "aria-hidden": "true", tabindex: "-1" }, thumb(it)),
    h("div", {},
      h("h3", {}, h("a", { href: `#/series/${it.mangadex_id}` }, it.title)),
      h("div", { class: "dest" }, `${it.destination}/`),
      h("div", { class: "dest" }, `${it.torrent_title || ""}${it.source === "auto" ? " · envoi auto (relance nocturne)" : ""}`),
      steps(it, komgaEnabled),
      showLive ? h("div", { class: "req-live" },
        known
          ? h("div", { class: "progress", role: "progressbar", "aria-valuemin": "0", "aria-valuemax": "100", "aria-valuenow": String(pct) },
              h("i", { style: `width:${pct}%` }))
          : null,
        h("div", { class: "req-numbers" },
          liveTag,
          known ? h("span", {}, `${pct.toLocaleString("fr-FR")} %`) : null,
          it.live_state === "downloading" ? h("span", {}, speed(it.speed)) : null,
          it.live_state === "downloading" ? h("span", {}, `reste ${eta(it.eta)}`) : null)) : null,
      // une seule erreur à la fois : le problème Deluge prime sur celui de Komga
      it.komga_error && !failed ? h("div", { class: "req-error" }, it.komga_error) : null),
    actions);
}

function drawWaiting(box, data, refresh) {
  const head = h("div", { class: "section-head" }, h("h2", { class: "disp" }, "En attente"),
    h("span", { class: "meta" }, String(data.waiting.length)));
  if (!data.waiting.length) {
    clear(box, head, emptyBlock("Aucune série en attente", "Une série sans résultat VF fiable peut être mise en attente depuis sa fiche ; elle sera relancée chaque nuit."));
    return;
  }
  clear(box, head, data.waiting.map((it) => {
    const retry = h("button", { class: "btn ghost small", type: "button" }, icon("refresh"), "Relancer maintenant");
    retry.addEventListener("click", () => busy(retry, async () => {
      try {
        const r = await api(`/watchlist/${it.id}/retry`, { method: "POST" });
        toast(r.status === "waiting" ? r.last_search_result : "Résultat fiable trouvé : envoyé à Deluge.", r.status === "waiting" ? "info" : "ok");
        invalidateBrowse();
        refresh();
      } catch (e) { toast(e.message, "error"); }
    }));
    return h("article", { class: "req" },
      h("a", { href: `#/series/${it.mangadex_id}`, "aria-hidden": "true", tabindex: "-1" }, thumb(it)),
      h("div", {},
        h("h3", {}, h("a", { href: `#/series/${it.mangadex_id}` }, it.title)),
        h("div", { class: "dest" }, `${it.destination}/ · requête « ${it.search_query} »`),
        h("div", { class: "steps" }, h("span", { class: "step now", style: "background:var(--obi-orange);border-color:var(--obi-orange);color:var(--on-color)" }, "En attente")),
        h("div", { class: "req-numbers", style: "margin-top:8px" },
          it.last_search_at
            ? h("span", { title: datetime(it.last_search_at) }, `Dernière tentative ${ago(it.last_search_at)} : ${it.last_search_result}`)
            : h("span", {}, "Pas encore relancée : première tentative cette nuit."))),
      h("div", { class: "req-actions" }, retry,
        confirmButton("Retirer", "Confirmer le retrait", async () => {
          try { await api(`/requests/${it.id}`, { method: "DELETE" }); invalidateBrowse(); refresh(); }
          catch (e) { toast(e.message, "error"); }
        })));
  }));
}

// Le rafraîchissement toutes les 5 s reconstruit les lignes : on réutilise les
// vignettes déjà chargées pour éviter qu'elles clignotent ou se rechargent.
const thumbs = new Map();
function thumb(it) {
  const key = `${it.id}:${it.cover_url}`;
  if (!thumbs.has(key)) thumbs.set(key, cover(it.cover_url, it.title, "cover", false));
  return thumbs.get(key);
}
