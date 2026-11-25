import { api } from "../api.js";
import { refreshCount, store } from "../app.js";
import { busy, bytes, card, clear, dateFr, h, icon, toast } from "../ui.js";

const STATUS = {
  sent: ["Envoyé", "info"],
  downloading: ["Téléchargement", "warn"],
  completed: ["Téléchargé", "ok"],
};

function ring(value) {
  const color = value >= 75 ? "var(--ok)" : value >= 50 ? "var(--warn)" : "var(--danger)";
  return h("div", { class: "rating-ring", style: `--v:${value};--c:${color}`, title: "Note IGDB (critiques et joueurs)" },
    h("b", {}, value));
}

export async function renderGame(view, id, params) {
  clear(view, h("div", { class: "loading" }, h("span", { class: "spinner" }), "Chargement…"));
  const g = await api(`/games/${id}`);
  document.title = `${g.title} · Jeux Seer`;

  const options = g.platform_options;
  const requestable = options.filter((p) => !p.request);
  const statusLine = h("div", { class: "status-line" },
    options.filter((p) => p.request).map((p) => {
      const [label, kind] = STATUS[p.request.status] || [p.request.status, ""];
      return h("span", { class: `badge ${kind}` }, `${p.short} · ${label}`);
    }));

  const reload = () => renderGame(view, id, new URLSearchParams());
  const openRequest = (platform) => requestModal(g, platform, reload);
  const openReplace = (platform) => requestModal(g, platform, reload, true);
  const requestBtn = requestable.length
    ? h("button", { class: "btn primary lg", type: "button", onclick: () => openRequest(requestable.length === 1 ? requestable[0].key : null) },
      icon("download"), "Demander")
    : null;

  const facts = h("dl", { class: "facts" },
    [
      ["Sortie", dateFr(g.release_date)],
      ["Développeur", g.developers.join(", ")],
      ["Éditeur", g.publishers.join(", ")],
      ["Genres", g.genres.join(", ")],
      ["Modes", g.modes.join(", ")],
      ["Consoles", options.map((p) => p.short).join(", ") || "Aucune console prise en charge"],
    ].filter(([, v]) => v).map(([k, v]) => h("div", {}, h("dt", {}, k), h("dd", {}, v))),
    g.igdb_url ? h("div", {}, h("dt", {}, "Fiche"), h("dd", {}, h("a", { href: g.igdb_url, target: "_blank", rel: "noopener" }, "IGDB ↗"))) : null);

  clear(view, h("div", { class: "game" },
    h("div", { class: "hero-bg" }, g.backdrop_url ? h("img", { src: g.backdrop_url, alt: "" }) : null),
    h("div", { class: "game-head" },
      h("div", { class: "game-cover" }, g.cover_url ? h("img", { src: g.cover_url, alt: "" }) : null),
      h("div", { class: "game-info" },
        statusLine,
        h("h1", {}, g.title, g.year ? h("span", { class: "year" }, ` (${g.year})`) : null),
        h("div", { class: "sub" },
          g.title_fr && g.title_fr !== g.title ? h("span", {}, g.title_fr) : null,
          g.genres.length ? h("span", {}, g.genres.slice(0, 3).join(" · ")) : null),
        h("div", { class: "game-actions" },
          g.rating ? ring(g.rating) : null,
          requestBtn,
          !options.length ? h("span", { class: "muted" }, "Sorti uniquement sur des consoles non gérées (PC, PS4…).") : null))),
    h("div", { class: "game-body" },
      h("div", {},
        h("h2", {}, "Résumé"),
        h("p", { class: "summary" }, g.summary || "Pas de résumé sur IGDB."),
        options.length ? h("div", { class: "section" },
          h("h2", {}, "Par console"),
          h("div", { class: "platform-requests" }, options.map((p) => p.request
            ? h("div", {}, h("span", {}, h("b", {}, p.name), h("span", { class: "muted" }, `  Roms/${p.folder}`)),
              h("span", { style: "display:flex;gap:8px;align-items:center" },
                h("span", { class: `badge ${(STATUS[p.request.status] || [])[1] || ""}` }, (STATUS[p.request.status] || [p.request.status])[0]),
                h("button", { class: "btn ghost small", type: "button", title: "Remplacer le torrent (bloqué, sans seeders…)",
                  onclick: () => openReplace(p.key) }, "Changer de torrent")))
            : h("div", {}, h("span", {}, h("b", {}, p.name), h("span", { class: "muted" }, `  Roms/${p.folder}`)),
              h("button", { class: "btn small", type: "button", onclick: () => openRequest(p.key) }, "Demander"))))) : null,
        g.screenshots.length ? h("div", { class: "section" }, h("h2", {}, "Captures"),
          h("div", { class: "shots" }, g.screenshots.map((s) => h("img", { src: s, alt: "", loading: "lazy" })))) : null),
      facts),
    g.similar.length ? h("section", { class: "slider section" },
      h("div", { class: "slider-head" }, h("h2", {}, "Jeux similaires")),
      h("div", { class: "row" }, g.similar.map((it) => card(it, store.names)))) : null));

  const wanted = params.get("request");
  if (wanted && requestable.some((p) => p.key === wanted)) openRequest(wanted);
  const swap = params.get("replace");
  if (swap && options.some((p) => p.key === swap && p.request)) openReplace(swap);
  return () => { document.title = "Jeux Seer"; document.querySelector(".modal-back")?.remove(); };
}

// ---- fenêtre de demande ----------------------------------------------------------

function requestModal(g, initialPlatform, onDone, replace = false) {
  const back = h("div", { class: "modal-back" });
  const close = () => { back.remove(); document.removeEventListener("keydown", onKey); };
  const onKey = (e) => { if (e.key === "Escape") close(); };
  document.addEventListener("keydown", onKey);
  back.addEventListener("click", (e) => { if (e.target === back) close(); });

  const body = h("div", { class: "modal-body" });
  back.append(h("div", { class: "modal", role: "dialog", "aria-modal": "true", "aria-label": `Demander ${g.title}` },
    h("div", { class: "modal-head" },
      g.cover_url ? h("img", { src: g.cover_url, alt: "" }) : null,
      h("div", {}, h("div", { class: "muted small" }, replace ? "Changer de torrent" : "Demander"), h("h2", {}, g.title)),
      h("button", { class: "btn ghost small x", type: "button", "aria-label": "Fermer", onclick: close }, icon("close"))),
    body));
  document.body.append(back);

  let platform = initialPlatform;
  let roots = [];
  const rootSelect = h("select", { class: "field", style: "max-width:320px" });
  const results = h("div", {});

  // En remplacement, seule la console de la demande existante est proposée.
  const choices = replace ? g.platform_options.filter((p) => p.key === initialPlatform) : g.platform_options;
  const platformRow = h("div", { class: "chips" });
  const drawPlatforms = () => clear(platformRow, choices.map((p) => h("button", {
    class: `chip ${platform === p.key ? "on" : ""}`, type: "button", disabled: p.request && !replace ? true : null,
    title: p.request ? "Déjà demandé" : `Dossier Roms/${p.folder}`,
    onclick: () => { platform = p.key; query.value = ""; drawPlatforms(); search(); },
  }, p.name, p.request ? " ✓" : "")));

  const query = h("input", { class: "field", type: "search", placeholder: "Requête Jackett personnalisée", maxlength: "200" });
  const searchBtn = h("button", { class: "btn", type: "submit" }, icon("search"), "Chercher");

  clear(body,
    h("div", { class: "step-title" }, "Console"), platformRow,
    h("div", { class: "rootline", hidden: true }, h("label", { class: "lbl" }, "Dossier racine"), rootSelect),
    results);
  drawPlatforms();

  api("/roots").then((r) => {
    roots = r;
    if (roots.length > 1) {
      clear(rootSelect, roots.map((x) => h("option", { value: x.id, selected: x.is_default ? true : null }, x.path)));
      body.querySelector(".rootline").hidden = false;
    }
  }).catch(() => {});

  const send = async (btn, token, mode) => busy(btn, async () => {
    try {
      const rootId = roots.length > 1 ? Number(rootSelect.value) : null;
      const r = await api("/requests", { method: "POST", body: { token, mode, root_folder_id: rootId, replace } });
      toast(replace ? `Torrent de « ${g.title} » remplacé` : `« ${g.title} » envoyé à Deluge → ${r.destination}`, "ok");
      close();
      refreshCount();
      onDone();
    } catch (err) {
      toast(err.message, "error");
    }
  });

  async function search() {
    if (!platform) {
      clear(results, h("p", { class: "muted", style: "margin-top:16px" }, "Choisissez la console."));
      return;
    }
    const p = choices.find((x) => x.key === platform);
    clear(results, h("div", { class: "loading" }, h("span", { class: "spinner" }), `Recherche des torrents ${p.short} dans Jackett…`));
    const qs = new URLSearchParams({ platform });
    if (query.value.trim()) qs.set("q", query.value.trim());
    let data;
    try {
      data = await api(`/games/${g.id}/torrents?${qs}`);
    } catch (err) {
      clear(results, h("p", { class: "empty" }, err.message));
      return;
    }
    if (!query.value) query.value = data.query;
    let showAll = false;
    const list = h("div", { class: "results" });
    const drawList = () => {
      const items = data.results.filter((r) => showAll || !r.discarded);
      clear(list, items.length ? items.map((r) => {
        const b = h("button", { class: "btn small", type: "button" }, icon("download"), "Envoyer");
        b.addEventListener("click", () => send(b, r.token, "manual"));
        return h("div", { class: `result ${r.trusted ? "trusted" : ""}` },
          h("div", { class: "t" }, r.title),
          h("div", { class: "m" },
            h("span", { class: `seeds ${r.seeders < 2 ? "low" : ""}` }, `▲ ${r.seeders}`),
            h("span", {}, bytes(r.size)),
            h("span", {}, r.indexer),
            r.badges.map((x) => h("span", { class: `badge ${x === p.short ? "ok" : ["PC", "Autre jeu ?", "Pas un jeu ?", "Collection"].includes(x) ? "bad" : ""}` }, x)),
            !r.trusted && r.reason ? h("span", { title: "Pourquoi « Meilleur résultat » ne le choisit pas" }, r.reason) : null),
          h("div", { class: "act" }, b));
      }) : h("p", { class: "muted" }, "Aucun résultat pertinent. Modifiez la requête ou affichez tout."));
    };
    const toggle = data.hidden ? h("button", { class: "btn ghost small toggle", type: "button", onclick: () => {
      showAll = !showAll;
      toggle.textContent = showAll ? "Masquer les résultats écartés" : `Afficher aussi les ${data.hidden} résultats écartés (autre console, PC, autre jeu…)`;
      drawList();
    } }, `Afficher aussi les ${data.hidden} résultats écartés (autre console, PC, autre jeu…)`) : null;

    let best;
    if (data.best) {
      const b = h("button", { class: "btn primary", type: "button" }, icon("bolt"), "Meilleur résultat");
      b.addEventListener("click", () => send(b, data.best.token, "best"));
      best = h("div", { class: "best" },
        h("div", { class: "grow" }, h("div", { class: "muted small" }, "Recommandé"), h("div", { class: "t" }, data.best.title),
          h("div", { class: "muted small" }, `▲ ${data.best.seeders} · ${bytes(data.best.size)} · ${data.best.indexer}`)), b);
    } else {
      best = h("div", { class: "best none" }, h("div", { class: "grow" },
        h("div", { class: "t" }, "Pas de résultat sûr à envoyer automatiquement"),
        h("div", { class: "muted small" }, data.best_reason || "")));
    }
    clear(results,
      h("form", { class: "qbar", onsubmit: (e) => { e.preventDefault(); search(); } }, query, searchBtn),
      h("p", { class: "muted small" }, `${data.total} résultat(s) · destination Roms/${p.folder}/`),
      best, list, toggle);
    drawList();
  }
  search();
}
