import { api } from "../api.js";
import { busy, clear, confirmButton, h, toast } from "../ui.js";
import { errorBlock } from "./browse.js";

const SERVICE_NAMES = { jackett: "Jackett", deluge: "Deluge", mangadex: "MangaDex", anilist: "AniList", komga: "Komga" };

export function renderSettings() {
  const rootsBox = h("section", { class: "box roots" });
  const indexersBox = h("section", { class: "box" });
  const statusBox = h("section", { class: "box" });
  const configBox = h("section", { class: "box" });
  const accountBox = h("section", { class: "box" });
  const page = h("div", { class: "page" },
    h("div", { class: "page-head" }, h("h1", { class: "disp" }, "Réglages")),
    h("div", { class: "settings-grid" },
      h("div", {}, rootsBox, indexersBox),
      h("div", {}, statusBox, accountBox)),
    h("div", { class: "settings-config" }, configBox));
  drawRoots(rootsBox);
  drawIndexers(indexersBox);
  drawStatus(statusBox);
  drawConfig(configBox);
  drawAccount(accountBox);
  return page;
}

async function drawAccount(box) {
  let st = { username: "" };
  try { st = await api("/auth/state"); } catch { /* affiché sans nom */ }
  const current = h("input", { class: "field", type: "password", autocomplete: "current-password", required: true, "aria-label": "Mot de passe actuel", placeholder: "Mot de passe actuel" });
  const next = h("input", { class: "field", type: "password", autocomplete: "new-password", required: true, minlength: "8", "aria-label": "Nouveau mot de passe", placeholder: "Nouveau mot de passe (8 caractères min.)" });
  const save = h("button", { class: "btn", type: "submit" }, "Changer le mot de passe");
  const form = h("form", { class: "account-form", onsubmit: (e) => {
    e.preventDefault();
    busy(save, async () => {
      try {
        await api("/auth/password", { method: "POST", body: { current: current.value, new: next.value } });
        current.value = ""; next.value = "";
        toast("Mot de passe changé. Les autres appareils sont déconnectés.", "ok");
      } catch (err) { toast(err.message, "error"); }
    });
  } }, current, next, save);
  const logout = h("button", { class: "btn ghost", type: "button" }, "Se déconnecter");
  logout.addEventListener("click", () => busy(logout, async () => {
    try { await api("/auth/logout", { method: "POST" }); } catch { /* déjà déconnecté */ }
    document.dispatchEvent(new CustomEvent("auth:logout"));
  }));
  clear(box,
    h("h2", { class: "disp" }, "Compte"),
    h("p", { class: "page-note" }, `Connecté en tant que « ${st.username || "?"} ».`),
    form,
    h("div", { style: "margin-top:14px" }, logout));
}

async function drawRoots(box) {
  const head = [
    h("h2", { class: "disp" }, "Dossiers racine"),
    h("p", { class: "page-note" }, "Chemins tels que vus par le conteneur Deluge. Chaque série est téléchargée dans <racine>/<titre>/. Associez chaque dossier à la bibliothèque Komga qui le lit, pour que Mangaseerr lance le scan à la fin du téléchargement."),
  ];
  clear(box, head, h("div", { class: "skel", style: "height:60px" }));
  let roots, komga;
  try {
    [roots, komga] = await Promise.all([api("/roots"), api("/komga/libraries").catch((e) => ({ enabled: true, error: e.message, libraries: [], suggestions: {} }))]);
  } catch (e) {
    clear(box, head, errorBlock(e.message, () => drawRoots(box)));
    return;
  }
  const rows = roots.map((r) => rootRow(r, komga, () => drawRoots(box)));
  const input = h("input", { class: "field", placeholder: "/media/HDD-Storage/Manga/Seinen", "aria-label": "Nouveau dossier racine", required: true });
  const add = h("button", { class: "btn", type: "submit" }, "Ajouter");
  const form = h("form", { class: "add-root", onsubmit: (e) => {
    e.preventDefault();
    busy(add, async () => {
      try { await api("/roots", { method: "POST", body: { path: input.value } }); drawRoots(box); }
      catch (err) { toast(err.message, "error"); }
    });
  } }, input, add);
  clear(box, head,
    komga.error ? h("div", { class: "notice red", style: "margin-bottom:10px" }, `Bibliothèques Komga indisponibles : ${komga.error}`) : null,
    rows.length ? rows : h("div", { class: "notice orange" }, "Aucun dossier racine : ajoutez-en un pour pouvoir envoyer des torrents."),
    form);
}

function rootRow(r, komga, redraw) {
  const def = h("label", { class: "check" },
    h("input", { type: "radio", name: "default-root", checked: r.is_default || null, onchange: async () => {
      try { await api(`/roots/${r.id}`, { method: "PATCH", body: { is_default: true } }); redraw(); }
      catch (e) { toast(e.message, "error"); }
    } }), "Par défaut");

  let libCell = null;
  if (komga.enabled) {
    const sug = komga.suggestions?.[String(r.id)];
    const select = h("select", { class: "select", "aria-label": `Bibliothèque Komga pour ${r.path}` },
      h("option", { value: "" }, "Aucune bibliothèque"),
      komga.libraries.map((l) => h("option", { value: l.id, selected: l.id === r.komga_library_id || null }, `${l.name} — ${l.root}`)));
    select.addEventListener("change", async () => {
      try { await api(`/roots/${r.id}`, { method: "PATCH", body: { komga_library_id: select.value } }); toast("Association enregistrée.", "ok"); redraw(); }
      catch (e) { toast(e.message, "error"); redraw(); }
    });
    let hint = null;
    if (!r.komga_library_id && sug) {
      const apply = h("button", { class: "linkish", type: "button" }, `Associer à « ${sug.library_name} »`);
      apply.addEventListener("click", async () => {
        try { await api(`/roots/${r.id}`, { method: "PATCH", body: { komga_library_id: sug.library_id } }); redraw(); }
        catch (e) { toast(e.message, "error"); }
      });
      hint = h("div", { class: "hint" }, sug.exact ? "Même chemin dans Komga. " : "Nom de dossier identique, chemins différents : vérifiez les montages Docker. ", apply);
    } else if (!r.komga_library_id) {
      hint = h("div", { class: "hint" }, "Non associé : pas de scan Komga automatique pour ce dossier.");
    }
    libCell = h("div", {}, select, hint);
  }
  const del = r.requests
    ? h("span", { class: "meta" }, `${r.requests} demande${r.requests > 1 ? "s" : ""}`)
    : confirmButton("Supprimer", "Confirmer", async () => {
        try { await api(`/roots/${r.id}`, { method: "DELETE" }); redraw(); }
        catch (e) { toast(e.message, "error"); }
      });
  return h("div", { class: "root" },
    h("div", {}, h("div", { class: "path" }, r.path), h("div", { style: "margin-top:4px" }, def)),
    libCell || h("div", { class: "meta" }, "Komga non configuré"),
    del);
}

async function drawIndexers(box) {
  const head = [
    h("h2", { class: "disp" }, "Indexeurs Jackett"),
    h("p", { class: "page-note" }, "Identifiants à reporter dans JACKETT_FRENCH_INDEXERS pour les trackers français (en gras : déjà déclarés)."),
  ];
  clear(box, head, h("div", { class: "skel", style: "height:30px" }));
  try {
    const list = await api("/jackett/indexers");
    clear(box, head, list.length
      ? h("div", { class: "chips" }, list.map((i) => h("span", { class: `chip${i.french ? " fr" : ""}`, title: i.name }, i.id)))
      : h("div", { class: "notice orange" }, "Aucun indexeur configuré dans Jackett."));
  } catch (e) {
    clear(box, head, errorBlock(e.message, () => drawIndexers(box)));
  }
}

export async function drawStatus(box) {
  const head = [h("h2", { class: "disp" }, "État des services")];
  clear(box, head, h("div", { class: "skel", style: "height:120px;margin-top:10px" }));
  try {
    const st = await api("/status");
    clear(box, head, Object.entries(st.services).map(([k, s]) => h("div", { class: "svc" },
      h("span", { class: `dot${s.disabled ? " off" : s.ok ? "" : " bad"}`, "aria-hidden": "true" }),
      h("b", {}, `${SERVICE_NAMES[k] || k} ${s.disabled ? "· désactivé" : s.ok ? "· OK" : "· problème"}`),
      h("span", { class: "msg" }, s.ok ? s.detail : s.message))),
      h("button", { class: "btn ghost small", type: "button", style: "margin-top:12px", onclick: () => drawStatus(box) }, "Revérifier"));
  } catch (e) {
    clear(box, head, errorBlock(e.message, () => drawStatus(box)));
  }
}

async function drawConfig(box) {
  const head = [
    h("h2", { class: "disp" }, "Configuration"),
    h("p", { class: "page-note" }, "Lue depuis les variables d'environnement (lecture seule, secrets masqués)."),
  ];
  try {
    const { settings } = await api("/config");
    clear(box, head, h("table", { class: "kv" }, h("tbody", {},
      Object.entries(settings).map(([k, v]) => h("tr", {}, h("th", { scope: "row" }, k), h("td", {}, v))))));
  } catch (e) {
    clear(box, head, errorBlock(e.message, () => drawConfig(box)));
  }
}
