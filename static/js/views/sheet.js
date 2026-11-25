import { api } from "../api.js";
import {
  FAILED_STATES, STATE, ago, busy, bytes, clear, confirmButton, cover, datetime, h, icon, requestError, requestLive, requestStateKey,
  requestSteps, requestsChanged, setObi, toast,
} from "../ui.js";
import { emptyBlock, errorBlock, lastBrowseHref, markSeries } from "./browse.js";

const MAX_SCORE = 65; // ~ pack + format + VF + 300 seeders : au-delà la barre est pleine
const PREF_ALL = "mangaseerr.allLanguages";
const POLL_MS = 5000;

// Fiche série. `replace` : ouverte depuis « Chercher un autre torrent » (page Demandes),
// la recherche de remplacement est directement dépliée.
export function renderSheet(id, { replace = false, onLoaded = null } = {}) {
  const root = h("aside", { class: "sheet", "aria-label": "Fiche série" });
  root.append(h("div", { class: "skel", style: "height:180px" }));
  const poll = { stopped: false, timer: null, onVis: null };
  root.cleanup = () => {
    poll.stopped = true;
    clearTimeout(poll.timer);
    if (poll.onVis) document.removeEventListener("visibilitychange", poll.onVis);
  };
  load(root, id, { replace, onLoaded, poll });
  return root;
}

async function load(root, id, opts) {
  let series, roots;
  try {
    [series, roots] = await Promise.all([api(`/series/${id}`), api("/roots")]);
  } catch (e) {
    clear(root, closeBtn(), errorBlock(e.message, () => load(root, id, opts)));
    return;
  }
  if (opts.poll.stopped) return;
  opts.onLoaded?.(series);
  const req = series.request;
  const state = {
    series, roots, root, poll: opts.poll,
    query: null, allLanguages: readPref(), data: null, searched: false,
    // remplacement possible tant que la demande n'est pas terminée
    replacing: !!(opts.replace && req && !["waiting", "available"].includes(req.status)),
    item: null, // dernière version connue de la demande (GET /requests/{id})
  };
  const headNode = head(series);
  state.coverEl = headNode.querySelector(".cover");
  state.komgaSlot = h("div", {});
  state.reqSlot = h("div", {});
  state.work = h("div", { class: "sheet-work" });
  state.results = h("div", {});
  clear(root, closeBtn(), headNode, state.komgaSlot, state.reqSlot, state.work);
  buildControls(state);
  state.work.append(state.results);
  renderMode(state);
}

function closeBtn() {
  // vrai lien (accessible, ouvrable ailleurs) ; app.js intercepte le clic pour revenir en arrière
  return h("a", { class: "sheet-close", href: lastBrowseHref(), "aria-label": "Fermer la fiche (Échap)" }, icon("close"));
}

function head(s) {
  const syn = h("p", { class: "synopsis clamped" }, s.description || "Pas de résumé.");
  const toggle = s.description && s.description.length > 260
    ? h("button", { class: "linkish", type: "button", onclick: (e) => {
        syn.classList.toggle("clamped");
        e.target.textContent = syn.classList.contains("clamped") ? "Lire la suite" : "Réduire";
      } }, "Lire la suite")
    : null;
  const c = cover(s.cover_url, s.display_title);
  const st = STATE[s.state];
  if (st) c.append(h("div", { class: `obi ${st.color}` }, st.label));
  return h("div", { class: "sheet-head" },
    c,
    h("div", {},
      h("h1", { class: "disp" }, s.display_title),
      s.title_fr ? h("div", { class: "meta alt" }, s.title) : null,
      h("div", { class: "facts" },
        h("span", {}, "Statut ", h("b", {}, s.status_label || "—")),
        h("span", {}, "Année ", h("b", {}, s.year ?? "—")),
        h("span", {}, "Dernier tome ", h("b", {}, s.last_volume || "—"))),
      syn, toggle,
      s.description_lang === "en" ? h("div", { class: "meta", style: "margin-top:4px" }, "Résumé disponible en anglais uniquement.") : null));
}

function komgaNotice(s) {
  if (!s.komga_enabled || !s.komga_url) return null;
  return h("div", { class: "notice green" },
    h("span", { class: "grow" }, "Cette série est déjà dans Komga. Vous pouvez quand même envoyer un torrent."),
    h("a", { class: "btn ghost small", href: s.komga_url, target: "_blank", rel: "noopener" }, icon("external"), "Ouvrir dans Komga"));
}

// ---- modes de la fiche ------------------------------------------------------------
// sans demande / en attente : commandes + torrents ; demande envoyée : bloc « demande
// en cours », les torrents ne se déplient (et ne se cherchent) que pour un remplacement.
function renderMode(state) {
  const req = state.series.request;
  const sent = req && req.status !== "waiting";
  clear(state.komgaSlot, sent ? null : komgaNotice(state.series));
  const kind = state.reqSlot.firstChild?.dataset?.kind;
  if (!req) clear(state.reqSlot);
  else if (sent && kind !== "sent") clear(state.reqSlot, requestBlock(state));
  else if (!sent && kind !== "waiting") clear(state.reqSlot, waitingBlock(state));
  const showWork = !sent || state.replacing;
  state.work.hidden = !showWork;
  state.ui.replaceNote.hidden = !state.replacing;
  state.ui.wait.hidden = !!req;
  state.ui.sendLabel = state.replacing ? "Remplacer" : "Envoyer";
  if (showWork && !state.searched) search(state);
  else if (showWork && state.data) renderResults(state); // libellés « Envoyer » / « Remplacer »
  if (req) startPolling(state);
}

// Bloc « demande en cours » : frise, progression, erreur, destination, liens.
function requestBlock(state) {
  const req = state.series.request;
  const info = h("div", { class: "req-block-info" }, h("div", { class: "skel", style: "height:64px;margin-top:10px" }));
  const title = h("h2", { class: "disp" }, "Demande en cours");
  const komga = h("a", { class: "btn obi-btn small", target: "_blank", rel: "noopener", hidden: true }, icon("external"), "Ouvrir dans Komga");
  const replaceBtn = h("button", { class: "btn ghost small", type: "button", "aria-expanded": String(state.replacing) },
    icon("refresh"), "Remplacer le torrent");
  replaceBtn.addEventListener("click", () => {
    state.replacing = !state.replacing;
    replaceBtn.setAttribute("aria-expanded", String(state.replacing));
    renderMode(state);
    if (state.replacing) state.ui.query.focus({ preventScroll: false });
  });
  const wipe = confirmButton("Supprimer du disque", "Confirmer : tout effacer", async () => {
    try {
      await api(`/requests/${req.id}?files=true`, { method: "DELETE" });
      toast("Série supprimée du disque.", "ok");
      dropRequest(state);
    } catch (e) { toast(e.message, "error"); }
  });
  const actions = h("div", { class: "req-actions start" },
    komga,
    h("a", { class: "btn ghost small", href: `#/requests?focus=${req.id}` }, "Voir dans Demandes"),
    replaceBtn, wipe);
  const history = h("div", {});
  const block = h("section", { class: "req-block", "aria-label": "Demande", dataset: { kind: "sent" } },
    h("div", { class: "section-head" }, title), info, actions, history);
  block.update = (it) => {
    const failed = FAILED_STATES.includes(it.live_state);
    const done = it.status === "available";
    title.textContent = done ? "Demande terminée" : "Demande en cours";
    clear(info,
      requestSteps(it, it.komga_enabled),
      requestLive(it),
      requestError(it),
      h("div", { class: "dest" }, "Vers ", h("b", {}, `${it.destination}/`)),
      it.torrent_title ? h("div", { class: "dest" }, `${it.torrent_title}${it.source === "auto" ? " · envoi auto (relance nocturne)" : ""}`) : null);
    komga.hidden = !it.komga_url;
    if (it.komga_url) komga.href = it.komga_url;
    updateHistory(history, it.events);
    // Remplacer : mis en avant quand le torrent est perdu ou en erreur ; impossible une fois terminé
    replaceBtn.hidden = done;
    replaceBtn.className = `btn ${failed ? "" : "ghost "}small`;
  };
  if (state.item?.id === req.id) block.update(state.item);
  return block;
}

// Historique de la demande (du plus récent au plus ancien), replié par défaut.
// Reconstruit seulement s'il a changé, pour ne pas refermer un historique déplié.
function updateHistory(slot, events) {
  const sig = JSON.stringify(events || []);
  if (slot.dataset.sig === sig) return;
  slot.dataset.sig = sig;
  const wasOpen = slot.querySelector("details")?.open;
  if (!events?.length) { clear(slot); return; }
  clear(slot, h("details", { class: "history", open: wasOpen || null },
    h("summary", {}, `Historique (${events.length})`),
    h("ol", {}, events.map((e) => h("li", { class: `ev-${e.kind}` },
      h("time", { datetime: e.at, title: datetime(e.at) }, ago(e.at)), " ", e.message)))));
}

// Bloc « en attente » : requête de relance modifiable, annulation de l'attente.
function waitingBlock(state) {
  const req = state.series.request;
  const input = h("input", { class: "field", id: "wait-query", type: "search", maxlength: "200", value: "" });
  const save = h("button", { class: "btn ghost", type: "submit" }, "Enregistrer");
  const last = h("div", { class: "meta" });
  const form = h("form", { class: "row", onsubmit: (e) => {
    e.preventDefault();
    const query = input.value.trim();
    if (!query) { toast("La requête de recherche ne peut pas être vide.", "error"); return; }
    busy(save, async () => {
      try {
        const r = await api(`/watchlist/${req.id}`, { method: "PATCH", body: { query } });
        input.value = r.search_query;
        input.defaultValue = r.search_query;
        toast("Requête de relance enregistrée.", "ok");
      } catch (e2) { toast(e2.message, "error"); }
    });
  } }, input, save);
  const history = h("div", {});
  const cancel = confirmButton("Annuler l'attente", "Confirmer l'annulation", async () => {
    try {
      await api(`/requests/${req.id}`, { method: "DELETE" });
      toast("Attente annulée.", "ok");
      dropRequest(state);
    } catch (e) { toast(e.message, "error"); }
  });
  const block = h("section", { class: "req-block", "aria-label": "Série en attente", dataset: { kind: "waiting" } },
    h("div", { class: "section-head" }, h("h2", { class: "disp" }, "En attente")),
    h("p", { class: "block-note" }, "La recherche est relancée chaque nuit avec la requête ci-dessous. Vous pouvez aussi envoyer un résultat maintenant."),
    h("label", { class: "lbl", for: "wait-query" }, "Requête de relance"),
    form, last,
    h("div", { class: "req-actions start" },
      h("a", { class: "btn ghost small", href: `#/requests?focus=${req.id}` }, "Voir dans Demandes"), cancel),
    history);
  block.update = (it) => {
    // ne pas écraser une saisie en cours
    if (document.activeElement !== input && input.value === input.defaultValue) {
      input.value = it.search_query || "";
      input.defaultValue = input.value;
    }
    last.textContent = it.last_search_at
      ? `Dernière tentative ${ago(it.last_search_at)} : ${it.last_search_result}`
      : "Pas encore relancée : première tentative cette nuit.";
    updateHistory(history, it.events);
  };
  if (state.item?.id === req.id) block.update(state.item);
  return block;
}

// La demande a disparu (annulée ici ou retirée ailleurs) : retour à la fiche normale.
function dropRequest(state) {
  state.series.request = null;
  state.item = null;
  state.replacing = false;
  const key = state.series.komga_url ? "in_komga" : null;
  setObi(state.coverEl, key);
  markSeries(state.series, key);
  requestsChanged();
  renderMode(state);
}

// Rafraîchit le bloc de demande tant que la fiche est ouverte et la demande pas terminée.
function startPolling(state) {
  const poll = state.poll;
  if (poll.running) return;
  poll.running = true;
  const tick = async () => {
    clearTimeout(poll.timer);
    const req = state.series.request;
    if (poll.stopped || !state.root.isConnected || !req) { poll.running = false; return; }
    if (document.visibilityState !== "visible" || poll.inflight) return; // repris par visibilitychange
    let it;
    poll.inflight = true;
    try {
      it = await api(`/requests/${req.id}`);
    } catch (e) {
      if (e.code === "REQUEST_NOT_FOUND") { poll.running = false; dropRequest(state); return; }
      poll.timer = setTimeout(tick, POLL_MS * 2); // service muet : on réessaie plus tard
      return;
    } finally {
      poll.inflight = false;
    }
    if (poll.stopped || state.series.request?.id !== it.id) { poll.running = false; return; }
    const changed = state.series.request.status !== it.status;
    const wasWaiting = state.series.request.status === "waiting";
    state.item = it;
    state.series.request = { ...state.series.request, status: it.status, destination: it.destination,
      root_folder_id: it.root_folder_id };
    // envoyée entre-temps (relance nocturne, autre onglet) : la fiche change de mode
    if (wasWaiting && it.status !== "waiting") renderMode(state);
    state.reqSlot.firstChild?.update?.(it);
    const key = requestStateKey(it);
    setObi(state.coverEl, key);
    markSeries(state.series, key);
    if (changed) requestsChanged();
    if (it.status === "available") { poll.running = false; return; } // terminé : plus rien à suivre
    poll.timer = setTimeout(tick, POLL_MS);
  };
  poll.kick = tick;
  if (!poll.onVis) {
    poll.onVis = () => { if (document.visibilityState === "visible" && poll.running) tick(); };
    document.addEventListener("visibilitychange", poll.onVis);
  }
  tick();
}

// ---- commandes : action principale, destination, requête, filtre ------------------
function buildControls(state) {
  const noRoot = !state.roots.length;
  const best = h("button", { class: "btn obi-btn", type: "button", disabled: true }, icon("star"), "Meilleur résultat");
  const wait = h("button", { class: "btn ghost", type: "button", disabled: noRoot || null }, icon("clock"), "Mettre en attente");
  const reason = h("div", { class: "best-reason", "aria-live": "polite" }, "Recherche en cours…");

  const current = state.series.request?.root_folder_id;
  const select = noRoot ? null : h("select", { class: "select", id: "root-select" },
    state.roots.map((r) => h("option", {
      value: r.id,
      selected: (current ? r.id === current : r.is_default) || null,
    }, r.path + (r.is_default ? " (défaut)" : ""))));
  const rootRow = noRoot
    ? h("div", { class: "notice orange no-root" },
        h("span", { class: "grow" }, "Aucun dossier racine : ajoutez-en un dans Réglages pour pouvoir envoyer un torrent ou mettre la série en attente."),
        h("a", { class: "btn ghost small", href: "#/settings" }, "Ouvrir les réglages"))
    : h("div", { class: "field-group" }, h("label", { class: "lbl", for: "root-select" }, "Télécharger dans"), select);

  const input = h("input", { class: "field", id: "torrent-query", type: "search", value: "", placeholder: "Requête automatique", maxlength: "200" });
  const form = h("form", { class: "field-group", onsubmit: (e) => {
    e.preventDefault();
    state.query = input.value.trim() || null;
    search(state);
  } },
  h("label", { class: "lbl", for: "torrent-query" }, "Requête de recherche"),
  h("div", { class: "row" }, input, h("button", { class: "btn ghost", type: "submit" }, icon("refresh"), "Rechercher")));

  const all = h("input", { type: "checkbox", checked: state.allLanguages || null });
  all.addEventListener("change", () => {
    state.allLanguages = all.checked;
    try { localStorage.setItem(PREF_ALL, all.checked ? "1" : "0"); } catch { /* stockage indisponible */ }
    if (state.data) renderResults(state); // filtre local : pas de nouvelle recherche Jackett
  });

  best.addEventListener("click", () => {
    if (state.data?.best) send(best, state, state.data.best.token, "best");
  });
  wait.addEventListener("click", () => busy(wait, async () => {
    const rootId = rootIdOf(state);
    if (rootId === null) return;
    try {
      const r = await api("/watchlist", { method: "POST", body: {
        mangadex_id: state.series.id, root_folder_id: rootId, query: state.query || undefined } });
      toast("Série mise en attente : elle sera relancée cette nuit.", "ok");
      state.series.request = { id: r.id, status: "waiting", root_folder_id: rootId };
      setObi(state.coverEl, "waiting");
      markSeries(state.series, "waiting");
      requestsChanged();
      renderMode(state);
    } catch (e) { toast(e.message, "error"); }
  }));

  const replaceNote = h("div", { class: "notice yellow", hidden: true },
    h("span", { class: "grow" }, "Remplacement : le torrent choisi remplacera celui de la demande. L'ancien reste dans Deluge ; supprimez-le depuis Deluge si besoin."),
    h("button", { class: "btn ghost small", type: "button", onclick: () => {
      state.replacing = false;
      state.reqSlot.querySelector("[aria-expanded]")?.setAttribute("aria-expanded", "false");
      renderMode(state);
    } }, "Annuler"));

  state.work.append(replaceNote, h("div", { class: "send-bar" },
    h("div", { class: "primary-actions" }, h("div", { class: "row" }, best, wait), reason),
    rootRow,
    form,
    h("label", { class: "check" }, all, "Afficher aussi les résultats écartés")));
  state.ui = { query: input, best, reason, wait, select, noRoot, replaceNote, sendLabel: "Envoyer" };
}

function rootIdOf(state) {
  const v = Number(state.ui.select?.value);
  return Number.isInteger(v) && v > 0 ? v : null;
}

async function search(state) {
  const { query, best, reason } = state.ui;
  state.searched = true;
  best.disabled = true;
  reason.textContent = "Recherche en cours sur Jackett…";
  clear(state.results, h("div", { class: "results-head" }, h("h2", { class: "disp" }, "Torrents")),
    ...Array.from({ length: 5 }, () => h("div", { class: "skel", style: "height:44px;margin:10px 0" })));
  const params = new URLSearchParams();
  if (state.query) params.set("q", state.query);
  let data;
  try {
    data = await api(`/series/${state.series.id}/torrents?${params}`);
  } catch (e) {
    reason.textContent = "";
    clear(state.results, h("div", { class: "results-head" }, h("h2", { class: "disp" }, "Torrents")),
      errorBlock(e.message, () => search(state)));
    return;
  }
  state.data = data;
  // Requêtes automatiques : affichées en indication, le champ reste libre pour une requête perso.
  if (!state.query) query.placeholder = `Auto : ${data.queries.join(" · ")}`;
  renderResults(state);
}

function renderResults(state) {
  const { best, reason, noRoot } = state.ui;
  const data = state.data;
  if (noRoot) {
    best.disabled = true;
    reason.textContent = "Envoi impossible : aucun dossier racine.";
  } else if (data.best) {
    best.disabled = false;
    reason.textContent = `${state.replacing ? "Remplacera par" : "Enverra"} « ${data.best.title} » (${bytes(data.best.size)}, ${data.best.seeders} seeders).`;
  } else {
    best.disabled = true;
    reason.textContent = `Bouton indisponible : ${data.best_reason}.`;
  }

  const visible = state.allLanguages ? data.results : data.results.filter((r) => !r.discarded);
  const hidden = data.results.length - visible.length;
  const s = (n) => (n > 1 ? "s" : "");
  const summary = state.allLanguages
    ? `${visible.length} résultat${s(visible.length)}${data.hidden ? `, dont ${data.hidden} écarté${s(data.hidden)}` : ""}`
    : `${visible.length} affiché${s(visible.length)}` + (hidden ? ` · ${hidden} écarté${s(hidden)} (autre langue ou autre série)` : "");
  const head = h("div", { class: "results-head" }, h("h2", { class: "disp" }, "Torrents"), h("span", { class: "meta" }, summary));
  if (!visible.length) {
    clear(state.results, head, emptyBlock(
      data.total ? "Aucun résultat VF" : "Aucun résultat",
      data.total
        ? "Des résultats ont été écartés (autre langue ou autre série). Essayez une autre requête, affichez les résultats écartés, ou mettez la série en attente."
        : "Essayez une autre requête (titre original, « intégrale »…) ou mettez la série en attente."));
    return;
  }
  const bestToken = data.best?.token;
  const top = visible.find((r) => r.token === bestToken);
  const ordered = top ? [top, ...visible.filter((r) => r !== top)] : visible;
  const cols = h("div", { class: "result-cols", "aria-hidden": "true" },
    h("span", {}, "Torrent"), h("span", {}, "Taille"), h("span", { title: "Seeders / leechers" }, "S / L"), h("span", {}, "Score"), h("span", {}));
  clear(state.results, head, cols, ordered.map((r) => resultRow(r, r.token === bestToken, state)));
}

function resultRow(r, isBest, state) {
  const pct = Math.max(0, Math.min(100, (r.score / MAX_SCORE) * 100));
  const label = state.ui.sendLabel;
  const btn = h("button", { class: "btn small send", type: "button", disabled: state.ui.noRoot || null,
    "aria-label": `${label} : ${r.title}` }, icon("send"), label);
  btn.addEventListener("click", () => send(btn, state, r.token, "manual"));
  return h("div", { class: `result${isBest ? " best" : ""}` },
    h("div", { class: "c-main" },
      h("div", { class: "rt" }, r.title),
      h("div", { class: "rmeta" }, `${r.indexer} · ${ago(r.date)}`),
      h("div", { class: "badges" }, r.badges.map((b) =>
        h("span", { class: `badge${b === "VF" ? " vf" : ""}${b === "Vidéo" || b === "Autre série ?" ? " video" : ""}` }, b))),
      !r.trusted && r.reason ? h("div", { class: "why" }, `Non fiable : ${r.reason}`) : null),
    h("div", { class: "num c-size" }, bytes(r.size)),
    h("div", { class: "num c-seed", title: "Seeders / leechers" }, `${r.seeders} / ${r.leechers}`),
    h("div", { class: "c-score", title: `Score ${r.score}` },
      h("div", { class: "scorebar", role: "meter", "aria-valuemin": "0", "aria-valuemax": String(MAX_SCORE),
        "aria-valuenow": String(Math.max(0, r.score)), "aria-label": "Score" }, h("i", { style: `width:${pct}%` })),
      h("div", { class: "score-num" }, `score ${Math.round(r.score)}`)),
    btn);
}

async function send(btn, state, token, mode) {
  const rootId = rootIdOf(state);
  if (rootId === null) { toast("Aucun dossier racine : ajoutez-en un dans Réglages.", "error"); return; }
  const replacing = state.replacing;
  await busy(btn, async () => {
    try {
      const res = await api("/requests", { method: "POST", body: {
        token, mode, root_folder_id: rootId, replace: replacing || undefined } });
      toast(replacing ? `Torrent remplacé → ${res.destination}` : `Envoyé à Deluge → ${res.destination}`, "ok");
      // la fiche passe en « demande en cours » sans tout recharger ni relancer Jackett
      state.series.request = { id: res.id, status: res.status, destination: res.destination, root_folder_id: rootId };
      state.item = null;
      state.replacing = false;
      setObi(state.coverEl, "requested");
      markSeries(state.series, "requested");
      requestsChanged();
      clear(state.reqSlot); // le bloc est reconstruit pour la nouvelle demande
      renderMode(state);
      state.poll.kick?.(); // état Deluge tout de suite, sans attendre le prochain passage
      state.reqSlot.querySelector("h2")?.setAttribute("tabindex", "-1");
      state.reqSlot.querySelector("h2")?.focus({ preventScroll: false });
    } catch (e) {
      toast(e.message, "error");
      if (e.code === "TOKEN_EXPIRED") state.ui.reason.textContent = e.message;
    }
  });
}

function readPref() {
  try { return localStorage.getItem(PREF_ALL) === "1"; } catch { return false; }
}
