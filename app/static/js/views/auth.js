/* Sign-in and first-run setup. Rendered without the app shell. */
import { html } from "../core/html.js";
import { t } from "../core/i18n.js";
import { icon } from "../ui/icons.js";
import { button, formError, notice, passwordField, textField } from "../ui/components.js";

export function authMarkup(status) {
  const setup = status.setup;
  const sso = status.oidcEnabled && !setup
    ? html`<a class="btn btn-primary btn-block" href="/api/auth/oidc/start">${icon("link")}<span>${status.oidcLabel || t("auth.sso")}</span></a>`
    : "";
  const passwordForm = setup || status.passwordLogin
    ? html`<form class="form" id="auth-form" novalidate>
        ${formError()}
        ${textField({ id: "auth-username", name: "username", label: t("auth.username"), autocomplete: "username", attrs: html`required minlength="3" maxlength="100" autocapitalize="off" spellcheck="false" autofocus` })}
        ${passwordField({ id: "auth-password", name: "password", label: t("auth.password"), autocomplete: setup ? "new-password" : "current-password", minlength: setup ? 12 : 0, hint: setup ? t("auth.passwordHint") : "" })}
        ${setup ? html`<div class="field">
          <label class="label" for="setup-token">${t("auth.setupToken")}</label>
          <input class="input" id="setup-token" name="setup_token" type="password" autocomplete="off" required aria-describedby="setup-token-hint" spellcheck="false">
          <p class="hint" id="setup-token-hint">${t("auth.setupTokenHint")}</p>
        </div>` : ""}
        <button type="submit" class="btn btn-primary btn-block">${setup ? t("auth.createAccount") : t("auth.signIn")}</button>
      </form>`
    : "";
  const proxyOnly = !setup && status.headerAuth && !status.passwordLogin && !status.oidcEnabled;
  return html`<main id="main" class="auth" tabindex="-1">
    <div class="auth-panel">
      <div class="auth-brand"><img src="/static/icons/mark.svg" alt="" width="44" height="44"><span class="brand-name"><strong>AutoBook</strong><span>Luxmed</span></span></div>
      <h1 class="auth-title" data-page-title tabindex="-1">${setup ? t("auth.setupTitle") : t("auth.title")}</h1>
      <p class="auth-text">${setup ? t("auth.setupText") : t("auth.text")}</p>
      ${status.demo ? notice({ tone: "info", text: t("app.demoBanner") }) : ""}
      ${sso}
      ${sso && passwordForm ? html`<p class="or-split"><span>${t("auth.or")}</span></p>` : ""}
      ${passwordForm}
      ${proxyOnly ? notice({ tone: "info", text: t("auth.proxyOnly") }) : ""}
    </div>
    <p class="auth-foot">${t("settings.about.independent")}</p>
  </main>`;
}

export function fatalMarkup(message, { offline = false } = {}) {
  return html`<main id="main" class="auth" tabindex="-1">
    <div class="auth-panel">
      <div class="auth-brand"><img src="/static/icons/mark.svg" alt="" width="44" height="44"><span class="brand-name"><strong>AutoBook</strong><span>Luxmed</span></span></div>
      <h1 class="auth-title" data-page-title tabindex="-1">${offline ? t("errors.offlineTitle") : t("errors.unavailableTitle")}</h1>
      ${offline
        ? html`<p class="auth-text">${t("errors.offlineText")}</p>`
        : notice({ tone: "danger", text: message })}
      ${button(t("common.retry"), { action: "retry-init", variant: "primary", iconName: "refresh" })}
    </div>
  </main>`;
}
