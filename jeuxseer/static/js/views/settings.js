import { api } from "../api.js";
import { busy, clear, h, icon, toast } from "../ui.js";

export async function renderSettings(view) {
  const [cfg, roots, auth] = await Promise.all([api("/config"), api("/roots"), api("/auth/state")]);
  const rootsBox = h("div", { class: "roots" });
  const drawRoots = (list) => clear(rootsBox, list.map((r) => h("div", {},
    icon("folder"), h("code", {}, r.path),
    r.is_default ? h("span", { class: "badge ok" }, "Par défaut")
      : h("button", { class: "btn ghost small", type: "button", onclick: async () => {
        await api(`/roots/${r.id}/default`, { method: "POST" });
        drawRoots(await api("/roots"));
      } }, "Par défaut"),
    h("button", { class: "btn ghost small", type: "button", "aria-label": "Supprimer", onclick: async () => {
      try {
        await api(`/roots/${r.id}`, { method: "DELETE" });
        drawRoots(await api("/roots"));
      } catch (err) { toast(err.message, "error"); }
    } }, icon("trash")))));
  drawRoots(roots);
  const newRoot = h("input", { class: "field", placeholder: "/media/HDD-Storage/Roms", maxlength: "500" });
  const addBtn = h("button", { class: "btn", type: "submit" }, "Ajouter");

  const services = h("div", { class: "svc-grid" }, h("div", { class: "loading" }, h("span", { class: "spinner" }), "Vérification…"));
  api("/status").then((st) => clear(services, Object.entries(st.services).map(([k, v]) =>
    h("div", { class: "svc-card" }, h("b", {}, h("span", { class: `badge ${v.ok ? "ok" : "bad"}` }, v.ok ? "OK" : "Erreur"),
      { igdb: "IGDB", jackett: "Jackett", deluge: "Deluge" }[k] || k), h("p", {}, v.ok ? v.detail : v.message)))))
    .catch((err) => clear(services, h("p", {}, err.message)));

  const indexers = h("div", { class: "chips" });
  api("/jackett/indexers").then((list) => clear(indexers, list.length ? list.map((i) =>
    h("span", { class: "chip", title: i.id }, i.name, i.french ? h("span", { class: "badge ok" }, "FR") : null, h("code", { class: "muted" }, i.id)))
    : h("span", { class: "muted" }, "Aucun indexeur.")))
    .catch((err) => clear(indexers, h("span", { class: "muted" }, err.message)));

  const cur = h("input", { class: "field", type: "password", autocomplete: "current-password" });
  const nw = h("input", { class: "field", type: "password", autocomplete: "new-password", minlength: "8" });
  const pwBtn = h("button", { class: "btn", type: "submit" }, "Changer le mot de passe");

  clear(view,
    h("h1", { class: "page-title" }, "Réglages"),
    h("section", { class: "panel" }, h("h2", {}, "Services"), services),
    h("section", { class: "panel" }, h("h2", {}, "Dossiers racine"),
      h("p", { class: "muted small" }, "Chemin vu par le conteneur Deluge. Chaque console a son sous-dossier, synchronisé vers /Roms sur la carte SD de la Thor."),
      rootsBox,
      h("form", { class: "inline-form", onsubmit: (e) => {
        e.preventDefault();
        busy(addBtn, async () => {
          try {
            await api("/roots", { method: "POST", body: { path: newRoot.value } });
            newRoot.value = "";
            drawRoots(await api("/roots"));
          } catch (err) { toast(err.message, "error"); }
        });
      } }, newRoot, addBtn)),
    h("section", { class: "panel" }, h("h2", {}, "Dossiers des consoles"),
      h("p", { class: "muted small" }, "Modifiables avec PLATFORM_FOLDERS (ex. psx:Ps1,wii:Wii)."),
      h("div", { class: "folders" }, cfg.platforms.map((p) => h("div", {}, `${p.name} → `, h("code", {}, `${p.folder}/`))))),
    h("section", { class: "panel" }, h("h2", {}, "Indexeurs Jackett"), indexers),
    h("section", { class: "panel" }, h("h2", {}, "Configuration"),
      h("dl", { class: "kv" }, Object.entries(cfg.settings).map(([k, v]) => [h("dt", {}, k), h("dd", {}, v)]))),
    h("section", { class: "panel" }, h("h2", {}, `Compte · ${auth.username}`),
      h("form", { onsubmit: (e) => {
        e.preventDefault();
        busy(pwBtn, async () => {
          try {
            await api("/auth/password", { method: "POST", body: { current: cur.value, new: nw.value } });
            cur.value = nw.value = "";
            toast("Mot de passe changé. Les autres appareils sont déconnectés.", "ok");
          } catch (err) { toast(err.message, "error"); }
        });
      } },
        h("label", { class: "lbl" }, "Mot de passe actuel"), cur,
        h("label", { class: "lbl" }, "Nouveau mot de passe (8 caractères minimum)"), nw,
        h("div", { style: "display:flex;gap:8px;margin-top:14px" }, pwBtn,
          h("button", { class: "btn ghost", type: "button", onclick: async () => {
            await api("/auth/logout", { method: "POST" });
            location.reload();
          } }, "Se déconnecter")))));
}
