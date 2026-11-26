import { api } from "../api.js";
import { refreshCount } from "../app.js";
import { ago, busy, bytes, clear, eta, h, icon, speed, toast } from "../ui.js";

const KIND = { downloading: "warn", seeding: "ok", completed: "ok", paused: "", queued: "", checking: "info",
  error: "bad", missing: "bad", unknown: "" };

function row(it, reload) {
  const done = it.status === "completed";
  const pct = it.progress ?? 0;
  const remove = h("button", { class: "btn ghost small", type: "button", title: "Retirer de la liste (le jeu reste sur le disque)" }, "Retirer");
  remove.addEventListener("click", () => busy(remove, async () => {
    await api(`/requests/${it.id}`, { method: "DELETE" });
    reload();
  }));
  let armed = false;
  const del = h("button", { class: "btn danger small", type: "button", title: "Retire le torrent de Deluge et supprime le jeu du disque" }, icon("trash"), "Supprimer");
  del.addEventListener("click", () => {
    if (!armed) {
      armed = true;
      del.lastChild.textContent = "Confirmer la suppression";
      setTimeout(() => { armed = false; del.lastChild.textContent = "Supprimer"; }, 4000);
      return;
    }
    busy(del, async () => {
      try {
        await api(`/requests/${it.id}?files=true`, { method: "DELETE" });
        toast(`« ${it.title} » supprimé du disque`, "ok");
        reload();
      } catch (err) { toast(err.message, "error"); }
    });
  });
  const failed = ["error", "missing"].includes(it.live_state);
  return h("article", { class: "req", dataset: { id: it.id } },
    h("div", { class: "bg" }, it.cover_url ? h("img", { src: it.cover_url, alt: "" }) : null),
    h("a", { class: "thumb", href: `#/game/${it.igdb_id}` }, it.cover_url ? h("img", { src: it.cover_url, alt: "" }) : null),
    h("div", {},
      h("h3", {}, h("a", { href: `#/game/${it.igdb_id}` }, it.title), it.year ? h("span", { class: "muted" }, ` (${it.year})`) : null),
      h("div", { class: "line" },
        h("span", { class: "badge info" }, it.platform_name),
        h("span", { class: `badge ${KIND[it.live_state] ?? ""}` }, it.live_label),
        !done && it.speed ? h("span", {}, speed(it.speed)) : null,
        !done && it.eta ? h("span", {}, `reste ${eta(it.eta)}`) : null,
        it.size ? h("span", {}, bytes(it.size)) : null,
        h("span", {}, ago(it.sent_at))),
      h("div", { class: "line" }, h("span", { class: "dest" }, it.destination + "/")),
      it.pack_files ? h("div", { class: "line muted small" }, `Depuis un pack : ${it.pack_files}`) : null,
      done ? h("div", { class: "line" }, "Sur le NAS : Syncthing l'envoie sur la Thor.")
        : it.progress !== null ? h("div", { class: `bar ${done ? "done" : ""}` }, h("i", { style: `width:${pct}%` })) : null,
      failed ? h("div", { class: "line", style: "color:var(--danger)" },
        "Torrent perdu ou en erreur : ", h("a", { href: `#/game/${it.igdb_id}?replace=${it.platform}`, style: "text-decoration:underline" }, "en choisir un autre")) : null),
    h("div", { class: "acts" },
      !done ? h("a", { class: "btn ghost small", href: `#/game/${it.igdb_id}?replace=${it.platform}`,
        title: "Choisir un autre torrent (bloqué, sans seeders…)" }, icon("refresh"), "Changer de torrent") : null,
      remove, del));
}

export async function renderRequests(view) {
  let filter = "all";
  const list = h("div", { class: "req-list" });
  const tabs = h("div", { class: "tabs" });
  const clearBtn = h("button", { class: "btn ghost small", type: "button", style: "margin-left:auto" }, "Retirer les terminées");
  const note = h("div", {});
  clear(view, h("h1", { class: "page-title" }, "Demandes"), h("div", { style: "display:flex;align-items:center" }, tabs, clearBtn), note, list);
  let data = { items: [] };

  const draw = () => {
    const counts = { all: data.items.length, active: data.items.filter((i) => i.status !== "completed").length,
      done: data.items.filter((i) => i.status === "completed").length };
    clear(tabs, [["all", "Toutes"], ["active", "En cours"], ["done", "Terminées"]].map(([k, label]) =>
      h("button", { class: `chip ${filter === k ? "on" : ""}`, type: "button", onclick: () => { filter = k; draw(); } },
        `${label} · ${counts[k]}`)));
    clearBtn.hidden = !counts.done;
    clear(note, data.deluge_error ? h("p", { class: "status-banner", style: "margin:0 0 12px" }, data.deluge_error) : null);
    const items = data.items.filter((i) => filter === "all" || (filter === "done") === (i.status === "completed"));
    clear(list, items.length ? items.map((it) => row(it, load))
      : h("p", { class: "empty" }, "Aucune demande. Cherchez un jeu et cliquez sur « Demander »."));
  };
  const load = async () => {
    data = await api("/requests");
    draw();
    refreshCount();
  };
  clearBtn.addEventListener("click", () => busy(clearBtn, async () => {
    const r = await api("/requests/clear-completed", { method: "POST" });
    toast(`${r.removed} demande(s) retirée(s)`, "ok");
    load();
  }));
  await load();
  const timer = setInterval(() => {
    if (document.visibilityState === "visible" && !list.querySelector(".busy")) load().catch(() => {});
  }, 5000);
  return () => clearInterval(timer);
}
