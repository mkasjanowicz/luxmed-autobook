/* Settings: LUX MED account, appearance and app, calendar feed, panel sign-in, password, about. */
import { html } from "../core/html.js";
import { t } from "../core/i18n.js";
import { api, setCsrf } from "../core/api.js";
import { dateTime } from "../core/format.js";
import { resetSession, state } from "../core/store.js";
import { SETTINGS_SECTIONS } from "../core/router.js";
import { busy, on, refresh, rerender, renderChrome } from "../core/app.js";
import { getPreference, setPreference } from "../core/theme.js";
import { badgeSupported, canPromptInstall, isAppleMobile, isStandalone, platform, promptInstall } from "../core/pwa.js";
import { icon } from "../ui/icons.js";
import { button, formError, kv, notice, pageHead, passwordField, setting, status, textField, toggleSwitch } from "../ui/components.js";
import { confirmSheet, isPhone, toast } from "../ui/overlays.js";

const ICONS = { account: "user", appearance: "sun", calendar: "calendar", login: "key", security: "lock", about: "info" };
const BADGE_PREF = "autobook.badge";
export const badgeEnabled = () => {
  try { return localStorage.getItem(BADGE_PREF) !== "off"; } catch { return true; }
};

const authMethodLabel = (method) => t(`settings.login.methods.${method}`) || method || "—";

function summaryFor(id) {
  const connection = state.connection;
  const auth = state.authSettings;
  switch (id) {
    case "account": return connection.status === "connected" ? connection.account_label || connection.username || t("connection.connected") : t(`connection.${connection.status || "disconnected"}`);
    case "appearance": return t(`settings.appearance.themes.${getPreference()}`);
    case "calendar": return state.calendarSettings ? (state.calendarSettings.enabled ? t("settings.calendar.on") : t("settings.calendar.off")) : "";
    case "login": return auth ? [auth.password_login !== false && t("settings.login.password"), auth.header_auth?.enabled && t("settings.login.proxy"), auth.oidc?.enabled && "OIDC"].filter(Boolean).join(" · ") : authMethodLabel(state.authMethod);
    case "security": return t("settings.security.summary");
    default: return state.updateInfo?.available
      ? t("settings.about.updateSummary", { version: state.updateInfo.latest })
      : (state.status.version ? t("settings.about.version", { version: state.status.version }) : "");
  }
}

function sectionNav(current) {
  return html`<nav class="settings-nav" aria-label="${t("settings.sections")}"><ul class="list">${SETTINGS_SECTIONS.map((id) => html`<li><a class="row settings-link" href="#settings/${id}" ${current === id ? html`aria-current="page"` : ""}>
    <span class="row-lead">${icon(ICONS[id])}</span>
    <span class="row-main"><span class="row-title">${t(`settings.${id}.title`)}</span><span class="row-meta">${summaryFor(id)}</span></span>
    <span class="row-trail">${icon("chevronRight")}</span>
  </a></li>`)}</ul></nav>`;
}

function head(id, text = "") {
  return html`<header class="settings-head"><h2 class="settings-title" id="settings-title" tabindex="-1">${t(`settings.${id}.title`)}</h2>${text ? html`<p class="page-sub">${text}</p>` : ""}</header>`;
}

/* ----- account ----- */

function connectionForm(connected) {
  const connection = state.connection;
  return html`<form class="form" data-form="connection" novalidate>
    ${formError()}
    ${textField({ id: "lux-username", name: "username", label: t("settings.account.username"), value: connection.username || "", autocomplete: "off", attrs: html`required autocapitalize="off" spellcheck="false"` })}
    ${passwordField({ id: "lux-password", name: "password", label: t("settings.account.password"), autocomplete: "off" })}
    <label class="check"><input type="checkbox" name="remember_password" ${connection.remember_password ? "checked" : ""}><span class="check-text"><strong>${t("settings.account.remember")}</strong><span>${t("settings.account.rememberHint")}</span></span></label>
    <div class="form-actions">
      <button type="submit" class="btn btn-primary">${connected ? t("settings.account.reconnect") : t("settings.account.connect")}</button>
      ${connected ? button(t("common.cancel"), { action: "toggle-reconnect", variant: "quiet" }) : ""}
    </div>
  </form>`;
}

function accountSection() {
  const connection = state.connection;
  const connected = connection.status === "connected";
  const tone = connected ? "success" : connection.status === "error" ? "danger" : connection.status === "needs_auth" ? "warning" : "neutral";
  return html`${head("account", connected ? t("settings.account.connectedText") : t("settings.account.text"))}
    ${connection.last_error ? notice({ tone: "warning", title: t("settings.account.lastError"), text: connection.last_error }) : ""}
    ${connected ? html`<div class="list">
        <div class="row no-lead account-status">
          <span class="row-main"><span class="row-title">${connection.account_label || connection.username || t("settings.account.patient")}</span><span class="row-meta">${connection.can_book === false ? t("settings.account.searchOnly") : t("settings.account.full")}</span></span>
          <span class="row-trail">${status(tone, t("connection.connected"))}</span>
        </div>
        <div class="list-pad">${kv([
          [t("settings.account.login"), connection.username || "—"],
          [t("settings.account.expires"), connection.expires_at ? dateTime(connection.expires_at) : "—"],
          [t("settings.account.renewal"), connection.has_refresh_token || connection.remember_password ? t("settings.account.renewalOn") : t("settings.account.renewalOff")],
        ])}</div>
        <div class="list-actions" data-account-actions>
          ${button(t("settings.account.reconnectToggle"), { action: "toggle-reconnect" })}
          ${button(t("settings.account.disconnect"), { action: "disconnect", variant: "danger" })}
        </div>
        <div class="list-pad" data-reconnect hidden>${connectionForm(true)}</div>
      </div>
      ${connection.can_book === false ? notice({ tone: "warning", title: t("attention.canBook.title"), text: t("settings.account.canBookHint") }) : ""}`
    : html`<div class="list list-pad">${connectionForm(false)}</div>`}
    <details class="disclosure section-disclosure">
      <summary>${icon("chevronRight")}<span>${t("settings.account.mfa.title")}</span><span class="disclosure-note">${t("settings.account.mfa.note")}</span></summary>
      <div class="list list-pad">
        <p class="hint">${t("settings.account.mfa.text")}</p>
        <form class="form" data-form="token" novalidate>
          ${formError()}
          ${passwordField({ id: "access-token", name: "access_token", label: t("settings.account.mfa.access"), autocomplete: "off" })}
          ${textField({ id: "mobile-token", name: "mobile_access_token", label: t("settings.account.mfa.mobile"), type: "password", optional: t("settings.account.mfa.forBooking") })}
          ${textField({ id: "refresh-token", name: "refresh_token", label: t("settings.account.mfa.refresh"), type: "password", optional: t("common.optional") })}
          ${textField({ id: "client-id", name: "client_id", label: t("settings.account.mfa.client"), optional: t("settings.account.mfa.forRefresh"), attrs: html`autocapitalize="off" spellcheck="false"` })}
          <div class="form-actions"><button type="submit" class="btn">${t("settings.account.mfa.submit")}</button></div>
        </form>
      </div>
    </details>`;
}

/* ----- appearance & app ----- */

function installBlock() {
  if (isStandalone()) return notice({ tone: "success", title: t("settings.app.installed"), text: t("settings.app.installedText") });
  if (canPromptInstall()) {
    return html`<div class="list list-pad install">
      <p class="row-title">${t("settings.app.installTitle")}</p><p class="row-meta">${t("settings.app.installText")}</p>
      <div class="form-actions">${button(t("settings.app.install"), { action: "install-app", variant: "primary", iconName: "download" })}</div>
    </div>`;
  }
  if (isAppleMobile()) {
    const where = platform() === "ipados" ? t("settings.app.ios.shareIpad") : t("settings.app.ios.shareIphone");
    return html`<div class="list list-pad install">
      <p class="row-title">${t("settings.app.installTitle")}</p>
      <ol class="install-steps">
        <li>${icon("share")}<span>${t("settings.app.ios.step1", { where })}</span></li>
        <li>${icon("addSquare")}<span>${t("settings.app.ios.step2")}</span></li>
        <li>${icon("check")}<span>${t("settings.app.ios.step3")}</span></li>
      </ol>
      <p class="hint">${t("settings.app.ios.note")}</p>
    </div>`;
  }
  return html`<div class="list list-pad install"><p class="row-title">${t("settings.app.installTitle")}</p><p class="row-meta">${t("settings.app.installOther")}</p></div>`;
}

function appearanceSection() {
  const current = getPreference();
  const themes = [["system", "monitor"], ["light", "sun"], ["dark", "moon"]];
  return html`${head("appearance", t("settings.appearance.text"))}
    <fieldset class="field">
      <legend class="label">${t("settings.appearance.theme")}</legend>
      <div class="choices cols-3 compact">${themes.map(([value, symbol]) => html`<label class="choice"><input type="radio" name="theme" value="${value}" ${current === value ? "checked" : ""}>${icon(symbol)}<span class="choice-text"><span class="choice-title">${t(`settings.appearance.themes.${value}`)}</span></span></label>`)}</div>
    </fieldset>
    <h3 class="subhead">${t("settings.app.title")}</h3>
    ${installBlock()}
    ${badgeSupported() ? html`<div class="list">${setting({ id: "badge-toggle", title: t("settings.app.badge"), text: t("settings.app.badgeText"), control: toggleSwitch("badge-toggle", "badge", badgeEnabled(), { describedBy: "badge-toggle-hint" }) })}</div>` : ""}
    <p class="footnote">${icon("shield", "icon-sm")}<span>${t("settings.app.privacy")}</span></p>`;
}

/* ----- calendar ----- */

const webcal = (url) => String(url).replace(/^https?:/, "webcal:");

function calendarSection() {
  const calendar = state.calendarSettings;
  if (!calendar) return html`${head("calendar")}<div class="loading-line" role="status"><span class="spinner"></span>${t("common.loading")}</div>`;
  const minutes = Number(calendar.reminder_minutes ?? 60);
  const choices = [0, 15, 30, 60, 120, 1440];
  if (!choices.includes(minutes)) choices.push(minutes);
  return html`${head("calendar", t("settings.calendar.text"))}
    <form class="list" data-form="calendar" novalidate>
      <div class="list-pad">${formError()}</div>
      ${setting({ id: "calendar-enabled", title: t("settings.calendar.enabled"), text: t("settings.calendar.enabledText"), control: toggleSwitch("calendar-enabled", "enabled", calendar.enabled, { describedBy: "calendar-enabled-hint" }) })}
      <div class="setting">
        <div class="setting-text"><label for="calendar-reminder">${t("settings.calendar.reminder")}</label><p id="calendar-reminder-hint">${t("settings.calendar.reminderText")}</p></div>
        <select class="select select-inline" id="calendar-reminder" name="reminder_minutes" aria-describedby="calendar-reminder-hint">${choices.sort((a, b) => a - b).map((value) => html`<option value="${value}" ${value === minutes ? "selected" : ""}>${value === 0 ? t("settings.calendar.noReminder") : t("settings.calendar.before", { duration: value % 1440 === 0 ? t("duration.days", { count: value / 1440 }) : value % 60 === 0 ? t("duration.hours", { count: value / 60 }) : t("duration.minutes", { count: value }) })}</option>`)}</select>
      </div>
      ${setting({ id: "calendar-doctor", title: t("settings.calendar.doctor"), text: t("settings.calendar.doctorText"), control: toggleSwitch("calendar-doctor", "include_doctor", calendar.include_doctor !== false, { describedBy: "calendar-doctor-hint" }) })}
      <div class="list-actions"><button type="submit" class="btn btn-primary btn-sm">${t("common.save")}</button></div>
    </form>
    ${calendar.url ? html`<h3 class="subhead">${t("settings.calendar.subscription")}</h3>
      <div class="list list-pad">
        <p class="hint">${t("settings.calendar.private")}</p>
        <div class="copy-row"><label class="sr-only" for="calendar-url">${t("settings.calendar.url")}</label><input class="input" id="calendar-url" readonly value="${calendar.url}"><button type="button" class="btn" data-action="copy-field" data-target="calendar-url">${icon("copy")}<span>${t("common.copy")}</span></button></div>
        <div class="button-row">
          ${button(t("settings.calendar.google"), { href: `https://calendar.google.com/calendar/r?cid=${encodeURIComponent(webcal(calendar.url))}`, iconName: "external", attrs: html`target="_blank" rel="noopener noreferrer"` })}
          ${button(t("settings.calendar.apple"), { href: webcal(calendar.url), iconName: "calendar" })}
        </div>
        ${String(calendar.url).startsWith("https://") ? "" : notice({ tone: "warning", text: t("settings.calendar.httpsOnly") })}
        <p class="hint">${t("settings.calendar.refreshNote")}</p>
      </div>
      <div class="list">${html`<div class="setting"><div class="setting-text"><span class="setting-title">${t("settings.calendar.rotate")}</span><p>${t("settings.calendar.rotateText")}</p></div>${button(t("settings.calendar.rotateAction"), { action: "rotate-calendar", variant: "danger", size: "sm" })}</div>`}</div>` : ""}`;
}

/* ----- sign-in ----- */

function loginSection() {
  const auth = state.authSettings;
  if (!auth) return html`${head("login")}<div class="loading-line" role="status"><span class="spinner"></span>${t("common.loading")}</div>`;
  const oidc = auth.oidc || {};
  const header = auth.header_auth || {};
  let issuerHost = "";
  try { issuerHost = oidc.issuer ? new URL(oidc.issuer).host : ""; } catch { issuerHost = oidc.issuer; }
  const identities = auth.identities || [];
  return html`${head("login", t("settings.login.text", { method: authMethodLabel(state.authMethod) }))}
    <form class="settings-stack" data-form="auth" novalidate>
      ${formError()}
      <div class="list">${setting({ id: "password-login", title: t("settings.login.passwordTitle"), text: t("settings.login.passwordText"), control: toggleSwitch("password-login", "password_login", auth.password_login !== false, { describedBy: "password-login-hint" }) })}</div>
      <div class="list">
        ${setting({ id: "header-enabled", title: t("settings.login.proxyTitle"), text: header.enabled ? t("settings.login.proxySummary", { header: header.header_name || "Remote-User", proxies: (header.trusted_proxies || []).length, users: (header.allowed_users || []).length }) : t("settings.login.proxyExamples"), control: toggleSwitch("header-enabled", "header_enabled", header.enabled, { describedBy: "header-enabled-hint" }) })}
        <details class="disclosure inner">
          <summary>${icon("chevronRight")}<span>${t("settings.login.configure")}</span></summary>
          <div class="list-pad form">
            ${textField({ id: "header-name", name: "header_name", label: t("settings.login.headerName"), value: header.header_name || "Remote-User", attrs: html`autocapitalize="off" spellcheck="false"` })}
            <div class="field"><label class="label" for="header-proxies">${t("settings.login.proxies")}<span class="optional">${t("settings.login.onePerLine")}</span></label><textarea class="textarea" id="header-proxies" name="trusted_proxies" aria-describedby="header-proxies-hint" spellcheck="false">${(header.trusted_proxies || []).join("\n")}</textarea><p class="hint" id="header-proxies-hint">${t("settings.login.proxiesHint")}</p></div>
            <div class="field"><label class="label" for="header-users">${t("settings.login.users")}<span class="optional">${t("settings.login.onePerLine")}</span></label><textarea class="textarea" id="header-users" name="allowed_users" spellcheck="false">${(header.allowed_users || []).join("\n")}</textarea></div>
          </div>
        </details>
      </div>
      <div class="list">
        ${setting({ id: "oidc-enabled", title: "OpenID Connect", text: oidc.enabled ? issuerHost || t("settings.login.notConfigured") : t("settings.login.oidcExamples"), control: toggleSwitch("oidc-enabled", "oidc_enabled", oidc.enabled, { describedBy: "oidc-enabled-hint" }) })}
        <details class="disclosure inner">
          <summary>${icon("chevronRight")}<span>${t("settings.login.configure")}</span></summary>
          <div class="list-pad form">
            <div class="field"><label class="label" for="redirect-uri">${t("settings.login.redirect")}</label><div class="copy-row"><input class="input" id="redirect-uri" readonly value="${auth.redirect_uri || ""}" aria-describedby="redirect-uri-hint"><button type="button" class="btn" data-action="copy-field" data-target="redirect-uri">${icon("copy")}<span>${t("common.copy")}</span></button></div><p class="hint" id="redirect-uri-hint">${t("settings.login.redirectHint")}</p></div>
            ${textField({ id: "oidc-issuer", name: "issuer", label: t("settings.login.issuer"), value: oidc.issuer || "", attrs: html`placeholder="https://id.example.com" inputmode="url" autocapitalize="off" spellcheck="false"` })}
            <div class="field-grid">
              ${textField({ id: "oidc-client", name: "client_id", label: t("settings.login.clientId"), value: oidc.client_id || "", attrs: html`autocapitalize="off" spellcheck="false"` })}
              ${textField({ id: "oidc-secret", name: "client_secret", label: t("settings.login.clientSecret"), type: "password", optional: oidc.has_client_secret ? t("settings.login.secretSaved") : t("common.optional"), autocomplete: "new-password", attrs: oidc.has_client_secret ? html`placeholder="${t("settings.login.unchanged")}"` : null })}
              ${textField({ id: "oidc-label", name: "button_label", label: t("settings.login.buttonLabel"), value: oidc.button_label || t("auth.sso"), attrs: html`maxlength="60" required` })}
              ${textField({ id: "oidc-scopes", name: "scopes", label: t("settings.login.scopes"), value: oidc.scopes || "openid profile email", attrs: html`autocapitalize="off" spellcheck="false"` })}
            </div>
            ${textField({ id: "oidc-group", name: "required_group", label: t("settings.login.group"), value: oidc.required_group || "", optional: t("common.optional"), attrs: html`autocapitalize="off" spellcheck="false"` })}
            ${oidc.has_client_secret ? html`<label class="check"><input type="checkbox" name="clear_client_secret"><span class="check-text"><strong>${t("settings.login.clearSecret")}</strong></span></label>` : ""}
            <div class="button-row">
              ${button(t("settings.login.test"), { action: "test-oidc", size: "sm" })}
              ${oidc.enabled ? button(t("settings.login.link"), { href: "/api/auth/oidc/link", size: "sm", attrs: html`data-external` }) : ""}
            </div>
            ${identities.length ? html`<div class="identities"><p class="label">${t("settings.login.linked")}</p><ul class="plain-list">${identities.map((item) => html`<li><strong>${item.email || item.subject}</strong><span class="row-meta">${item.issuer}</span></li>`)}</ul>${button(t("settings.login.unlink"), { action: "unlink-oidc", variant: "danger", size: "sm" })}</div>` : ""}
          </div>
        </details>
      </div>
      <div class="form-actions"><button type="submit" class="btn btn-primary">${t("common.saveChanges")}</button></div>
    </form>`;
}

/* ----- password & about ----- */

function securitySection() {
  return html`${head("security", t("settings.security.text"))}
    <form class="list list-pad form" data-form="password" novalidate>
      ${formError()}
      ${passwordField({ id: "current-password", name: "current_password", label: t("settings.security.current") })}
      ${passwordField({ id: "new-password", name: "new_password", label: t("settings.security.new"), autocomplete: "new-password", minlength: 12, hint: t("settings.security.hint") })}
      <div class="form-actions"><button type="submit" class="btn btn-primary">${t("settings.security.submit")}</button></div>
    </form>`;
}

function updateBlock() {
  const info = state.updateInfo;
  if (!info) return "";
  const notes = [];
  if (info.available) {
    const text = info.pending_booking ? t("settings.about.updateWaiting") : (info.can_apply ? t("settings.about.updateAuto") : t("settings.about.updateManual"));
    const release = info.url ? button(t("settings.about.release"), { href: info.url, iconName: "external", size: "sm", attrs: html`target="_blank" rel="noopener noreferrer"` }) : null;
    notes.push(notice({ tone: "info", title: t("settings.about.updateTitle", { version: info.latest }), text, actions: release }));
  } else if (info.error) {
    notes.push(notice({ tone: "warning", text: t("settings.about.updateError") }));
  } else if (info.checked_at) {
    notes.push(html`<p class="hint">${t("settings.about.upToDate")}</p>`);
  }
  const command = info.available && !info.can_apply && info.command ? html`<div class="field"><label class="label" for="update-command">${t("settings.about.command")}</label><div class="copy-row"><input class="input" id="update-command" readonly value="${info.command}"><button type="button" class="btn" data-action="copy-field" data-target="update-command">${icon("copy")}<span>${t("common.copy")}</span></button></div></div>` : "";
  return html`<div class="update-offer">${notes}<div class="list">${setting({
    id: "auto-update",
    title: t("settings.about.auto"),
    text: info.can_apply ? t("settings.about.autoOn") : t("settings.about.autoOff"),
    control: toggleSwitch("auto-update", "auto_update", info.auto, { describedBy: "auto-update-hint" }),
  })}</div>${command}<div class="button-row">${button(t("settings.about.check"), { action: "check-update", size: "sm", iconName: "refresh" })}</div></div>`;
}

function aboutSection() {
  const connection = state.connection;
  const worker = state.dashboard?.worker;
  return html`${head("about", t("settings.about.text"))}
    <div class="list list-pad">${kv([
      [t("settings.about.versionLabel"), state.status.version || "—"],
      [t("settings.about.environment"), state.status.demo ? t("settings.about.demo") : t("settings.about.live")],
      [t("settings.about.worker"), worker?.running ? status("success", t("settings.about.workerOn")) : status("neutral", t("settings.about.workerOff"))],
      [t("settings.about.session"), connection.status === "connected" ? (connection.expires_at ? dateTime(connection.expires_at) : t("connection.connected")) : t("settings.about.noSession")],
      [t("settings.about.method"), authMethodLabel(state.authMethod)],
      [t("settings.about.timezone"), "Europe/Warsaw"],
    ])}</div>
    ${updateBlock()}
    <h3 class="subhead">${t("settings.about.good")}</h3>
    <ul class="list list-pad facts">
      <li>${t("settings.about.fact1")}</li>
      <li>${t("settings.about.fact2")}</li>
      <li>${t("settings.about.fact3")}</li>
      <li>${t("settings.about.fact4")}</li>
    </ul>
    <div class="button-row">${button(t("booking.portal"), { href: "https://portalpacjenta.luxmed.pl/", iconName: "external", variant: "quiet", attrs: html`target="_blank" rel="noopener noreferrer"` })}</div>
    <p class="footnote">${t("settings.about.independent")}</p>`;
}

const SECTIONS = { account: accountSection, appearance: appearanceSection, calendar: calendarSection, login: loginSection, security: securitySection, about: aboutSection };

async function ensureData() {
  const tasks = [];
  if (!state.calendarSettings) tasks.push(api("/settings/calendar").then((value) => { state.calendarSettings = value; }));
  if (!state.authSettings) tasks.push(api("/settings/auth").then((value) => { state.authSettings = value; state.authMethod = value.auth_method || state.authMethod; }));
  if (!state.updateInfo) tasks.push(api("/update").then((value) => { state.updateInfo = value; }));
  if (!tasks.length) return;
  try {
    await Promise.all(tasks);
    if (state.route.name === "settings") rerender({ soft: true });
  } catch (error) {
    if (error.status !== 401) toast(error.message, { type: "error" });
  }
}

/* Between the phone layout and the two-pane layout the detail sits below the section list. */
const STACKED_SETTINGS = "(min-width: 768px) and (max-width: 1023px)";
let revealedSection = null;

export const settingsView = {
  title: () => (state.route.params.section ? t(`settings.${state.route.params.section}.title`) : t("nav.settings")),
  live: false,
  topbar: () => (state.route.params.section ? { back: { href: "#settings", label: t("nav.settings") } } : {}),
  render() {
    const section = state.route.params.section;
    const current = section || (isPhone() ? null : "account");
    const detail = current ? SECTIONS[current]() : "";
    return html`<div class="settings${section ? " has-section" : ""}">
      ${pageHead({ title: t("nav.settings"), sub: t("settings.sub") })}
      <div class="settings-body">
        ${sectionNav(current)}
        ${current ? html`<section class="settings-detail" aria-labelledby="settings-title">${detail}</section>` : ""}
      </div>
    </div>`;
  },
  mount(root) {
    ensureData();
    const section = state.route.params.section;
    if (section && section !== revealedSection && window.matchMedia(STACKED_SETTINGS).matches) {
      root.querySelector(".settings-detail")?.scrollIntoView({ block: "start" });
    }
    revealedSection = section;
    root.querySelector(".settings")?.addEventListener("change", (event) => {
      if (event.target.name === "theme") {
        setPreference(event.target.value);
        renderChrome();
        const link = root.querySelector('a[href="#settings/appearance"] .row-meta');
        if (link) link.textContent = summaryFor("appearance");
      }
      if (event.target.id === "auto-update") {
        api("/update", { method: "PUT", body: { auto: event.target.checked } }).then((value) => {
          state.updateInfo = value;
          rerender({ soft: true });
        }).catch((error) => toast(error.message, { type: "error" }));
      }
      if (event.target.id === "badge-toggle") {
        try { localStorage.setItem(BADGE_PREF, event.target.checked ? "on" : "off"); } catch { /* preference only */ }
        renderChrome();
      }
    });
    root.querySelector(".settings")?.addEventListener("submit", (event) => {
      const form = event.target.closest("form[data-form]");
      if (!form) return;
      event.preventDefault();
      submitForm(form);
    });
  },
};

const lines = (value) => String(value || "").split(/[\n,]/).map((item) => item.trim()).filter(Boolean);

const HANDLERS = {
  async connection(data) {
    state.connection = await api("/connection/login", { method: "POST", body: { username: String(data.get("username") || "").trim(), password: data.get("password"), remember_password: data.has("remember_password") } });
    await refresh({ quiet: true });
    toast(t("toast.connected"), { type: "success" });
  },
  async token(data) {
    const clean = (value) => String(value || "").trim().replace(/^Bearer\s+/i, "");
    const payload = { access_token: clean(data.get("access_token")) };
    for (const key of ["mobile_access_token", "refresh_token", "client_id"]) {
      const value = clean(data.get(key));
      if (value) payload[key] = value;
    }
    state.connection = await api("/connection/token", { method: "POST", body: payload });
    await refresh({ quiet: true });
    toast(t("toast.imported"));
  },
  async calendar(data) {
    state.calendarSettings = await api("/settings/calendar", { method: "PUT", body: { enabled: data.has("enabled"), reminder_minutes: Number(data.get("reminder_minutes")), include_doctor: data.has("include_doctor") } });
    toast(t("toast.calendarSaved"));
  },
  async auth(data) {
    state.authSettings = await api("/settings/auth", {
      method: "PUT",
      body: {
        password_login: data.has("password_login"),
        oidc: {
          enabled: data.has("oidc_enabled"), button_label: String(data.get("button_label") || t("auth.sso")),
          issuer: String(data.get("issuer") || "").trim(), client_id: String(data.get("client_id") || "").trim(),
          client_secret: String(data.get("client_secret") || ""), clear_client_secret: data.has("clear_client_secret"),
          scopes: String(data.get("scopes") || "openid profile email"), required_group: String(data.get("required_group") || ""),
        },
        header_auth: {
          enabled: data.has("header_enabled"), header_name: String(data.get("header_name") || "Remote-User").trim(),
          trusted_proxies: lines(data.get("trusted_proxies")), allowed_users: lines(data.get("allowed_users")),
        },
      },
    });
    Object.assign(state.status, { passwordLogin: state.authSettings.password_login !== false, oidcEnabled: Boolean(state.authSettings.oidc?.enabled), oidcLabel: state.authSettings.oidc?.button_label || state.status.oidcLabel });
    toast(t("toast.loginSaved"));
  },
  async password(data) {
    await api("/auth/password", { method: "POST", body: { current_password: data.get("current_password"), new_password: data.get("new_password") } });
    setCsrf("");
    resetSession();
    toast(t("toast.passwordChanged"));
    location.hash = "#overview";
    rerender({ force: true });
    return "stop";
  },
};

async function submitForm(form) {
  const kind = form.dataset.form;
  const box = form.querySelector("[data-form-error]");
  const submit = form.querySelector('[type="submit"]');
  if (box) box.textContent = "";
  const invalid = [...form.querySelectorAll("input[required], textarea[required]")].find((input) => !input.value.trim());
  if (invalid) {
    if (box) box.textContent = t("errors.required", { field: form.querySelector(`label[for="${invalid.id}"]`)?.textContent.trim() || "" });
    invalid.setAttribute("aria-invalid", "true");
    invalid.focus();
    return;
  }
  await busy(submit, async () => {
    try {
      const result = await HANDLERS[kind](new FormData(form));
      if (result === "stop") return;
      form.reset();
      rerender({ soft: true, keepFocus: "#settings-title" });
    } catch (error) {
      if (box) box.textContent = error.message;
      else toast(error.message, { type: "error" });
    }
  });
}

on({
  "toggle-reconnect": () => {
    const panel = document.querySelector("[data-reconnect]");
    const actions = document.querySelector("[data-account-actions]");
    if (!panel) return;
    const open = panel.hidden;
    panel.hidden = !open;
    actions.hidden = open;
    if (open) document.getElementById("lux-password")?.focus();
    else actions.querySelector("button")?.focus();
  },
  disconnect: () => confirmSheet({
    title: t("settings.account.disconnectTitle"),
    text: t("settings.account.disconnectText"),
    confirmLabel: t("settings.account.disconnect"),
    danger: true,
    onConfirm: async () => {
      await api("/connection", { method: "DELETE" });
      await refresh({ quiet: true });
      rerender({ soft: true });
      toast(t("toast.disconnected"));
    },
  }),
  "rotate-calendar": () => confirmSheet({
    title: t("settings.calendar.rotateTitle"),
    text: t("settings.calendar.rotateConfirmText"),
    confirmLabel: t("settings.calendar.rotateConfirm"),
    danger: true,
    onConfirm: async () => {
      state.calendarSettings = await api("/settings/calendar/rotate", { method: "POST", body: {} });
      rerender({ soft: true });
      toast(t("toast.rotated"));
    },
  }),
  "unlink-oidc": () => confirmSheet({
    title: t("settings.login.unlinkTitle"),
    text: t("settings.login.unlinkText"),
    confirmLabel: t("settings.login.unlink"),
    danger: true,
    onConfirm: async () => {
      await api("/auth/oidc/unlink", { method: "POST", body: {} });
      state.authSettings = await api("/settings/auth");
      rerender({ soft: true });
      toast(t("toast.unlinked"));
    },
  }),
  "test-oidc": (target) => busy(target, async () => {
    try {
      const result = await api("/settings/auth/oidc/test", { method: "POST", body: { issuer: document.getElementById("oidc-issuer")?.value.trim() || "" } });
      toast(t("toast.oidcOk", { issuer: result.issuer }));
    } catch (error) {
      toast(error.message, { type: "error" });
    }
  }),
  "check-update": (target) => busy(target, async () => {
    try {
      state.updateInfo = await api("/update/check", { method: "POST", body: {} });
      rerender({ soft: true });
      const info = state.updateInfo;
      toast(info.available ? t("settings.about.updateTitle", { version: info.latest }) : (info.error ? t("settings.about.updateError") : t("settings.about.upToDate")));
    } catch (error) {
      toast(error.message, { type: "error" });
    }
  }),
  "install-app": async () => {
    const accepted = await promptInstall();
    if (accepted) toast(t("toast.installed"));
    rerender({ soft: true });
  },
});
