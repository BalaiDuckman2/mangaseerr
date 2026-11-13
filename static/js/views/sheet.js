import { api } from "../api.js";
import { STATE, ago, busy, bytes, clear, cover, h, icon, toast } from "../ui.js";
import { emptyBlock, errorBlock, lastBrowseHref, markSeries } from "./browse.js";

const MAX_SCORE = 65; // ~ pack + format + VF + 300 seeders : au-delà la barre est pleine
const PREF_ALL = "mangaseerr.allLanguages";

export function renderSheet(id, onChange) {
  const root = h("aside", { class: "sheet", "aria-label": "Fiche série" });
  root.append(h("div", { class: "skel", style: "height:180px" }));
  load(root, id, onChange);
  return root;
}

async function load(root, id, onChange) {
  let series, roots;
  try {
    [series, roots] = await Promise.all([api(`/series/${id}`), api("/roots")]);
  } catch (e) {
    clear(root, closeBtn(), errorBlock(e.message, () => load(root, id, onChange)));
    return;
  }
  const state = { series, roots, query: null, allLanguages: readPref(), data: null };
  const results = h("div", {});
  const sendBar = h("div", { class: "send-bar" });
  clear(root, closeBtn(), head(series), komgaNotice(series), requestNotice(series), sendBar, results);
  buildSendBar(sendBar, results, state, onChange);
  search(results, sendBar, state, onChange);
}

function closeBtn() {
  return h("a", { class: "sheet-close", href: lastBrowseHref(), "aria-label": "Fermer la fiche" }, icon("close"));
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
  if (!s.komga_enabled || !s.komga_url || s.request?.status === "available") return null;
  return h("div", { class: "notice green" },
    h("span", { class: "grow" }, "Cette série est déjà dans Komga. Vous pouvez quand même envoyer un torrent."),
    h("a", { class: "btn ghost small", href: s.komga_url, target: "_blank", rel: "noopener" }, icon("external"), "Ouvrir dans Komga"));
}

function requestNotice(s) {
  const r = s.request;
  if (!r) return null;
  if (r.status === "waiting") {
    return h("div", { class: "notice orange" },
      h("span", { class: "grow" }, "En attente : la recherche est relancée chaque nuit. Vous pouvez aussi envoyer un résultat maintenant."),
      h("a", { class: "btn ghost small", href: "#/requests" }, "Voir"));
  }
  const avail = r.status === "available";
  return h("div", { class: `notice ${avail ? "green" : "yellow"}` },
    h("span", { class: "grow" }, avail ? "Demande terminée : disponible dans Komga." : `Déjà demandée, vers ${r.destination}.`),
    avail && s.komga_url ? h("a", { class: "btn ghost small", href: s.komga_url, target: "_blank", rel: "noopener" }, icon("external"), "Ouvrir dans Komga") : null,
    h("a", { class: "btn ghost small", href: "#/requests" }, "Voir la demande"));
}

function locked(state) {
  const r = state.series.request;
  return r && r.status !== "waiting";
}

function buildSendBar(bar, results, state, onChange) {
  const input = h("input", { class: "field", type: "search", value: "", placeholder: "Requête Jackett", "aria-label": "Requête de recherche de torrents", maxlength: "200" });
  const relaunch = h("button", { class: "btn ghost", type: "submit" }, icon("refresh"), "Relancer");
  const form = h("form", { class: "row", onsubmit: (e) => {
    e.preventDefault();
    state.query = input.value.trim() || null;
    search(results, bar, state, onChange);
  } }, input, relaunch);

  const select = h("select", { class: "select", id: "root-select", "aria-label": "Dossier racine" },
    state.roots.map((r) => h("option", { value: r.id, selected: r.is_default || null }, r.path + (r.is_default ? " (défaut)" : ""))));
  const all = h("input", { type: "checkbox", checked: state.allLanguages || null });
  all.addEventListener("change", () => {
    state.allLanguages = all.checked;
    try { localStorage.setItem(PREF_ALL, all.checked ? "1" : "0"); } catch { /* stockage indisponible */ }
    search(results, bar, state, onChange);
  });

  const best = h("button", { class: "btn obi-btn", type: "button", disabled: true }, icon("star"), "Meilleur résultat");
  const reason = h("div", { class: "best-reason" }, "Recherche en cours…");
  const wait = h("button", { class: "btn ghost", type: "button" }, icon("clock"), "Mettre en attente");
  if (state.series.request) wait.hidden = true;

  best.addEventListener("click", () => {
    if (state.data?.best) send(best, state, state.data.best.token, "best", onChange);
  });
  wait.addEventListener("click", () => busy(wait, async () => {
    try {
      await api("/watchlist", { method: "POST", body: {
        mangadex_id: state.series.id, root_folder_id: Number(select.value), query: state.query || undefined } });
      toast("Série mise en attente : elle sera relancée cette nuit.", "ok");
      markSeries(state.series, "waiting");
      onChange();
    } catch (e) { toast(e.message, "error"); }
  }));

  bar.append(
    form,
    h("div", { class: "row" },
      h("label", { class: "sr", for: "root-select" }, "Dossier racine"),
      select,
      h("label", { class: "check" }, all, "Afficher aussi les résultats écartés")),
    h("div", { class: "row" }, best, wait),
    reason);
  state.ui = { input, best, reason, wait, select };
}

async function search(results, bar, state, onChange) {
  const { input, best, reason } = state.ui;
  best.disabled = true;
  reason.textContent = "Recherche en cours sur Jackett…";
  clear(results, h("div", { class: "results-head" }, h("h2", { class: "disp" }, "Torrents")),
    ...Array.from({ length: 5 }, () => h("div", { class: "skel", style: "height:44px;margin:10px 0" })));
  const params = new URLSearchParams();
  if (state.query) params.set("q", state.query);
  if (state.allLanguages) params.set("all_languages", "true");
  let data;
  try {
    data = await api(`/series/${state.series.id}/torrents?${params}`);
  } catch (e) {
    reason.textContent = "";
    clear(results, h("div", { class: "results-head" }, h("h2", { class: "disp" }, "Torrents")),
      errorBlock(e.message, () => search(results, bar, state, onChange)));
    return;
  }
  state.data = data;
  // Requêtes automatiques : affichées en indication, le champ reste libre pour une requête perso.
  if (!state.query) input.placeholder = `Auto : ${data.queries.join(" · ")}`;

  if (locked(state)) {
    reason.textContent = "Une demande existe déjà pour cette série.";
  } else if (data.best) {
    best.disabled = false;
    reason.textContent = `Enverra « ${data.best.title} » (${bytes(data.best.size)}, ${data.best.seeders} seeders).`;
  } else {
    reason.textContent = `Bouton indisponible : ${data.best_reason}.`;
  }

  const head = h("div", { class: "results-head" },
    h("h2", { class: "disp" }, "Torrents"),
    h("span", { class: "meta" }, `${data.results.length} affiché${data.results.length > 1 ? "s" : ""}` +
      (data.hidden ? ` · ${data.hidden} écarté${data.hidden > 1 ? "s" : ""} (autre langue ou autre série)` : "")));
  if (!data.results.length) {
    clear(results, head, emptyBlock(
      data.total ? "Aucun résultat VF" : "Aucun résultat",
      data.total
        ? "Des résultats ont été écartés (autre langue ou autre série). Essayez une autre requête, affichez les résultats écartés, ou mettez la série en attente."
        : "Essayez une autre requête (titre original, « intégrale »…) ou mettez la série en attente."));
    return;
  }
  const bestToken = data.best?.token;
  const ordered = bestToken ? [data.best, ...data.results.filter((r) => r.token !== bestToken)] : data.results;
  const cols = h("div", { class: "result-cols", "aria-hidden": "true" },
    h("span", {}, "Torrent"), h("span", {}, "Taille"), h("span", { title: "Seeders / leechers" }, "S / L"), h("span", {}, "Score"), h("span", {}));
  clear(results, head, cols, ordered.map((r) => resultRow(r, r.token === bestToken, state, onChange)));
}

function resultRow(r, isBest, state, onChange) {
  const pct = Math.max(0, Math.min(100, (r.score / MAX_SCORE) * 100));
  const btn = h("button", { class: "btn small", type: "button", disabled: locked(state) || null,
    "aria-label": `Envoyer ${r.title} à Deluge` }, icon("send"), "Envoyer");
  btn.addEventListener("click", () => send(btn, state, r.token, "manual", onChange));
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

async function send(btn, state, token, mode, onChange) {
  await busy(btn, async () => {
    try {
      const res = await api("/requests", { method: "POST", body: {
        token, mode, root_folder_id: Number(state.ui.select.value) } });
      toast(`Envoyé à Deluge → ${res.destination}`, "ok");
      markSeries(state.series, "requested");
      onChange();
    } catch (e) {
      toast(e.message, "error");
      if (e.code === "TOKEN_EXPIRED") state.ui.reason.textContent = e.message;
    }
  });
}

function readPref() {
  try { return localStorage.getItem(PREF_ALL) === "1"; } catch { return false; }
}
