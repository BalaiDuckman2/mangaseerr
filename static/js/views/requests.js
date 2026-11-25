import { api } from "../api.js";
import {
  FAILED_STATES, ago, busy, clear, confirmButton, cover, datetime, h, icon, isEngaged, pendingCount, reducedMotion,
  requestError, requestLive, requestSteps, toast,
} from "../ui.js";
import { emptyBlock, errorBlock, invalidateBrowse } from "./browse.js";

const POLL_MS = 5000;
const PREF_DONE = "mangaseerr.doneCollapsed";

// Trois sections (en cours, terminées, en attente). Le rafraîchissement toutes les 5 s
// met les lignes à jour sur place, par identifiant de demande : une ligne n'est
// reconstruite que si ses données ont changé, et jamais pendant qu'on s'en sert
// (bouton armé ou occupé, édition, focus clavier). Sa progression, sans contrôle,
// est rafraîchie à part et peut donc toujours bouger.
export function renderRequests(focusId = null) {
  const page = h("div", { class: "page" });
  const sections = {
    active: section("En cours", emptyBlock("Aucune demande en cours", "Ouvrez une série depuis Découvrir pour lancer un téléchargement.")),
    done: section("Terminées", emptyBlock("Aucune demande terminée", "Les séries arrivées dans Komga apparaissent ici.")),
    waiting: section("En attente", emptyBlock("Aucune série en attente", "Une série sans résultat VF fiable peut être mise en attente depuis sa fiche ; elle sera relancée chaque nuit.")),
  };
  const delugeSlot = h("div", {});
  sections.active.box.insertBefore(delugeSlot, sections.active.list);
  setupDone(sections.done);
  page.append(
    h("div", { class: "page-head" }, h("h1", { class: "disp" }, "Demandes")),
    h("p", { class: "page-note" }, "« Retirer » enlève la demande de cette liste seulement. « Supprimer du disque » efface aussi le torrent, les fichiers et la série dans Komga."),
    sections.active.box, sections.done.box, sections.waiting.box);

  const rows = new Map(); // id -> { node, section, sig, liveSig, live }
  let timer = null;
  let stopped = false;
  let pendingFocus = focusId;
  let loaded = false;

  async function refresh() {
    if (stopped) return;
    clearTimeout(timer);
    try {
      const data = await api("/requests");
      if (stopped) return;
      loaded = true;
      draw(data);
      document.dispatchEvent(new CustomEvent("requests:count", { detail: pendingCount(data) }));
      if (pendingFocus) { focusRow(pendingFocus); pendingFocus = null; }
    } catch (e) {
      if (!loaded) clear(sections.active.list, errorBlock(e.message, refresh));
    }
    schedule();
  }
  function schedule() {
    clearTimeout(timer);
    if (!stopped && document.visibilityState === "visible") timer = setTimeout(refresh, POLL_MS);
  }
  // après une action : rafraîchit tout de suite et met à jour le compteur
  const changed = () => { invalidateBrowse(); refresh(); };

  function draw(data) {
    clear(delugeSlot, data.deluge_error ? h("div", { class: "notice red", style: "margin:0 0 8px" }, data.deluge_error) : null);
    const lists = {
      active: data.active.filter((it) => it.status !== "available"),
      done: data.active.filter((it) => it.status === "available"),
      waiting: data.waiting,
    };
    const seen = new Set();
    for (const [key, items] of Object.entries(lists)) {
      const sec = sections[key];
      sec.list.querySelectorAll(":scope > :not(.req)").forEach((n) => n.remove()); // squelette, erreur
      sec.count.textContent = String(items.length);
      sec.empty.hidden = items.length > 0;
      items.forEach((it, i) => {
        seen.add(it.id);
        let row = rows.get(it.id);
        const sig = JSON.stringify(staticPart(it));
        if (row && row.section !== key && !isEngaged(row.node)) { row.node.remove(); row = null; }
        if (!row) {
          row = build(key, it, data.komga_enabled);
          row.sig = sig;
          rows.set(it.id, row);
        } else if (row.sig !== sig && !isEngaged(row.node)) {
          const fresh = build(key, it, data.komga_enabled);
          fresh.sig = sig;
          row.node.replaceWith(fresh.node);
          row = fresh;
          rows.set(it.id, row);
        }
        if (row.live) updateLive(row, it);
        // ordre : ne déplace un nœud que s'il n'est pas déjà à sa place (le déplacer
        // ferait perdre le focus)
        if (row.section === key && sec.list.children[i] !== row.node) sec.list.insertBefore(row.node, sec.list.children[i] || null);
      });
      if (key === "done") sec.clearBtn.hidden = items.length === 0;
    }
    // Demande disparue (retirée ici ou ailleurs) : la ligne part, sauf action encore en
    // cours ; si elle avait le focus, il passe à la ligne voisine (ou au titre de section).
    for (const [id, row] of rows) {
      if (seen.has(id) || row.node.querySelector(".busy")) continue;
      if (row.node.contains(document.activeElement)) {
        const next = row.node.nextElementSibling || row.node.previousElementSibling;
        const target = next?.querySelector("h3 a") || sections[row.section].box.querySelector("h2");
        if (target?.tagName === "H2") target.setAttribute("tabindex", "-1");
        target?.focus({ preventScroll: true });
      }
      row.node.remove();
      rows.delete(id);
    }
  }

  function build(key, it, komgaEnabled) {
    if (key === "waiting") return { section: key, node: waitingRow(it, changed) };
    const live = h("div", { class: "row-live" });
    return { section: key, live, liveSig: null, node: activeRow(it, komgaEnabled, live, changed) };
  }

  function focusRow(id) {
    const row = rows.get(id);
    // l'adresse garde #/requests : un rechargement ne remet pas en évidence
    history.replaceState(history.state, "", "#/requests");
    if (!row) { toast("Cette demande n'est plus dans la liste.", "info"); return; }
    if (row.section === "done") sections.done.open(true, false);
    row.node.scrollIntoView({ block: "center", behavior: reducedMotion() ? "auto" : "smooth" });
    row.node.classList.add("flash");
    row.node.querySelector("h3 a")?.focus({ preventScroll: true });
    setTimeout(() => row.node.classList.remove("flash"), 2400);
  }

  sections.done.clearBtn = confirmButton("Retirer les terminées", () => `Confirmer : retirer ${sections.done.list.children.length}`, async () => {
    try {
      const r = await api("/requests/clear-available", { method: "POST" });
      toast(`${r.removed} demande${r.removed > 1 ? "s" : ""} retirée${r.removed > 1 ? "s" : ""} de la liste.`, "ok");
      changed();
    } catch (e) { toast(e.message, "error"); }
  });
  sections.done.clearBtn.hidden = true;
  sections.done.head.append(sections.done.clearBtn);

  const onVis = () => { if (document.visibilityState === "visible") refresh(); else clearTimeout(timer); };
  document.addEventListener("visibilitychange", onVis);
  page.cleanup = () => { stopped = true; clearTimeout(timer); document.removeEventListener("visibilitychange", onVis); };

  clear(sections.active.list, h("div", { class: "skel", style: "height:96px" }));
  sections.active.empty.hidden = true;
  refresh();
  return page;
}

function section(title, empty) {
  const count = h("span", { class: "meta" }, "");
  const heading = h("h2", { class: "disp" }, title);
  const head = h("div", { class: "section-head" }, heading, count);
  const list = h("div", { class: "req-list" });
  const box = h("section", { class: "section" }, head, list, empty);
  return { box, head, heading, count, list, empty };
}

// « Terminées » repliable ; l'état est mémorisé (si le stockage est disponible).
function setupDone(sec) {
  let collapsed = false;
  try { collapsed = localStorage.getItem(PREF_DONE) === "1"; } catch { /* stockage indisponible */ }
  const toggle = h("button", { class: "fold", type: "button", "aria-controls": "done-list" },
    h("span", { class: "chev", "aria-hidden": "true" }), "Terminées");
  sec.heading.replaceChildren(toggle);
  sec.list.id = "done-list";
  sec.open = (open, remember = true) => {
    toggle.setAttribute("aria-expanded", String(open));
    sec.list.hidden = !open;
    sec.box.classList.toggle("folded", !open);
    if (remember) { try { localStorage.setItem(PREF_DONE, open ? "0" : "1"); } catch { /* idem */ } }
  };
  toggle.addEventListener("click", () => sec.open(toggle.getAttribute("aria-expanded") !== "true"));
  sec.open(!collapsed, false);
}

// Champs qui font reconstruire une ligne ; la progression (vitesse, reste…) est à part.
function staticPart(it) {
  const { progress, speed, eta, seeds, peers, swarm_seeds, live_state, live_label, ...rest } = it;
  return { ...rest, failed: FAILED_STATES.includes(live_state), tag: live_state };
}

function updateLive(row, it) {
  const sig = JSON.stringify([it.progress, it.speed, it.eta, it.seeds, it.swarm_seeds, it.live_state]);
  if (row.liveSig === sig) return;
  row.liveSig = sig;
  const bar = row.live.querySelector(".progress");
  const fresh = requestLive(it);
  // même structure : on ne fait qu'allonger la barre (la transition reste fluide)
  if (bar && fresh?.querySelector(".progress")) {
    bar.setAttribute("aria-valuenow", String(it.progress));
    bar.firstChild.style.width = `${it.progress}%`;
    row.live.querySelector(".req-numbers").replaceWith(fresh.querySelector(".req-numbers"));
  } else {
    clear(row.live, fresh);
  }
}

function activeRow(it, komgaEnabled, live, changed) {
  const failed = FAILED_STATES.includes(it.live_state);
  const actions = h("div", { class: "req-actions" });
  if (failed && it.status !== "available") {
    actions.append(h("a", { class: "btn small", href: `#/series/${it.mangadex_id}?replace=1` }, icon("refresh"), "Chercher un autre torrent"));
  }
  if (it.komga_url) {
    actions.append(h("a", { class: "btn obi-btn small", href: it.komga_url, target: "_blank", rel: "noopener" }, icon("external"), "Ouvrir dans Komga"));
  }
  if (it.can_scan && it.status !== "available") {
    const scan = h("button", { class: "btn ghost small", type: "button" }, icon("scan"), "Scanner maintenant");
    scan.addEventListener("click", () => busy(scan, async () => {
      try { await api(`/requests/${it.id}/scan`, { method: "POST" }); toast("Scan Komga lancé.", "ok"); changed(); }
      catch (e) { toast(e.message, "error"); }
    }));
    actions.append(scan);
  }
  actions.append(removeButton(it, changed), deleteFilesButton(it, changed));
  return h("article", { class: "req", dataset: { id: it.id } },
    h("a", { href: `#/series/${it.mangadex_id}`, "aria-hidden": "true", tabindex: "-1" }, thumb(it)),
    h("div", {},
      h("h3", {}, h("a", { href: `#/series/${it.mangadex_id}` }, it.title)),
      h("div", { class: "dest" }, `${it.destination}/`),
      h("div", { class: "dest" }, `${it.torrent_title || ""}${it.source === "auto" ? " · envoi auto (relance nocturne)" : ""}`),
      requestSteps(it, komgaEnabled),
      live,
      requestError(it)),
    actions);
}

function removeButton(it, changed) {
  return confirmButton("Retirer", "Confirmer le retrait", async () => {
    try { await api(`/requests/${it.id}`, { method: "DELETE" }); changed(); }
    catch (e) { toast(e.message, "error"); }
  });
}

// Suppression complète : torrent(s) et fichiers dans Deluge, série dans Komga.
function deleteFilesButton(it, changed) {
  return confirmButton("Supprimer du disque", "Confirmer : tout effacer", async () => {
    try {
      await api(`/requests/${it.id}?files=true`, { method: "DELETE" });
      toast(`« ${it.title} » supprimée du disque.`, "ok");
      changed();
    } catch (e) { toast(e.message, "error"); }
  });
}

function waitingRow(it, changed) {
  const retry = h("button", { class: "btn ghost small", type: "button" }, icon("refresh"), "Relancer maintenant");
  retry.addEventListener("click", () => busy(retry, async () => {
    try {
      const r = await api(`/watchlist/${it.id}/retry`, { method: "POST" });
      toast(r.status === "waiting" ? r.last_search_result : "Résultat fiable trouvé : envoyé à Deluge.", r.status === "waiting" ? "info" : "ok");
      changed();
    } catch (e) { toast(e.message, "error"); }
  }));
  return h("article", { class: "req", dataset: { id: it.id } },
    h("a", { href: `#/series/${it.mangadex_id}`, "aria-hidden": "true", tabindex: "-1" }, thumb(it)),
    h("div", {},
      h("h3", {}, h("a", { href: `#/series/${it.mangadex_id}` }, it.title)),
      h("div", { class: "dest" }, `${it.destination}/`),
      queryEditor(it, changed),
      h("div", { class: "steps" }, h("span", { class: "step now waiting" }, "En attente")),
      h("div", { class: "req-numbers", style: "margin-top:8px" },
        it.last_search_at
          ? h("span", { title: datetime(it.last_search_at) }, `Dernière tentative ${ago(it.last_search_at)} : ${it.last_search_result}`)
          : h("span", {}, "Pas encore relancée : première tentative cette nuit."))),
    h("div", { class: "req-actions" }, retry, removeButton(it, changed)));
}

// Requête de relance : texte + « Modifier », qui devient un petit formulaire sur place.
function queryEditor(it, changed) {
  const box = h("div", { class: "dest query-line" });
  const show = () => {
    delete box.dataset.editing;
    const edit = h("button", { class: "linkish", type: "button", "aria-label": `Modifier la requête de relance de ${it.title}` }, "Modifier");
    edit.addEventListener("click", () => { editMode(); });
    clear(box, h("span", {}, `Requête « ${it.search_query} »`), " ", edit);
  };
  const editMode = () => {
    box.dataset.editing = "1";
    const id = `q-${it.id}`;
    const input = h("input", { class: "field", id, type: "search", maxlength: "200", value: it.search_query || "" });
    const save = h("button", { class: "btn small", type: "submit" }, "Enregistrer");
    const cancel = h("button", { class: "btn ghost small", type: "button" }, "Annuler");
    const done = () => { show(); box.querySelector("button")?.focus(); };
    cancel.addEventListener("click", done);
    input.addEventListener("keydown", (e) => { if (e.key === "Escape" && !input.value) { e.preventDefault(); done(); } });
    const form = h("form", { class: "query-form", onsubmit: (e) => {
      e.preventDefault();
      busy(save, async () => {
        try {
          const r = await api(`/watchlist/${it.id}`, { method: "PATCH", body: { query: input.value } });
          it.search_query = r.search_query;
          toast("Requête de relance enregistrée.", "ok");
          done();
          changed();
        } catch (e2) { toast(e2.message, "error"); }
      });
    } }, h("label", { class: "sr", for: id }, "Requête de relance"), input, save, cancel);
    clear(box, form);
    input.focus();
    input.select();
  };
  show();
  return box;
}

// Les lignes peuvent être reconstruites : on réutilise les vignettes déjà chargées
// pour éviter qu'elles clignotent ou se rechargent.
const thumbs = new Map();
function thumb(it) {
  const key = `${it.id}:${it.cover_url}`;
  if (!thumbs.has(key)) thumbs.set(key, cover(it.cover_url, it.title, "cover", false));
  return thumbs.get(key);
}
