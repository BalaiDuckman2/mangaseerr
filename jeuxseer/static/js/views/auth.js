import { api } from "../api.js";
import { busy, h } from "../ui.js";

// Écran de création du compte (premier lancement) ou de connexion.
export function renderAuth(setupRequired, onDone) {
  const user = h("input", { class: "field", id: "auth-user", autocomplete: "username", required: true,
    minlength: "2", maxlength: "64", autofocus: true });
  const pass = h("input", { class: "field", id: "auth-pass", type: "password", required: true,
    autocomplete: setupRequired ? "new-password" : "current-password", minlength: setupRequired ? "8" : null });
  const confirm = setupRequired
    ? h("input", { class: "field", id: "auth-confirm", type: "password", required: true, autocomplete: "new-password" })
    : null;
  const error = h("p", { class: "auth-error", role: "alert" });
  const submit = h("button", { class: "btn primary lg", type: "submit" }, setupRequired ? "Créer le compte" : "Se connecter");
  const form = h("form", { class: "auth-card", onsubmit: (e) => {
    e.preventDefault();
    error.textContent = "";
    if (confirm && confirm.value !== pass.value) {
      error.textContent = "Les deux mots de passe diffèrent.";
      return;
    }
    busy(submit, async () => {
      try {
        await api(setupRequired ? "/auth/setup" : "/auth/login", { method: "POST",
          body: { username: user.value, password: pass.value } });
        onDone();
      } catch (err) {
        error.textContent = err.message;
        pass.select();
      }
    });
  } },
    h("div", { class: "brand" }, "Jeux Seer"),
    h("h1", {}, setupRequired ? "Créer le compte" : "Connexion"),
    setupRequired ? h("p", { class: "muted small" }, "Premier lancement : choisissez l'identifiant et le mot de passe qui protégeront Jeux Seer.") : null,
    h("label", { class: "lbl", for: "auth-user" }, "Identifiant"), user,
    h("label", { class: "lbl", for: "auth-pass" }, "Mot de passe"), pass,
    confirm ? [h("label", { class: "lbl", for: "auth-confirm" }, "Confirmation"), confirm] : null,
    error, submit,
    !setupRequired ? h("p", { class: "muted small" }, "Mot de passe oublié, sur le serveur :",
      h("code", {}, "docker exec -it jeuxseer python -m app.reset_password")) : null);
  return h("main", { class: "auth-page" }, form);
}
