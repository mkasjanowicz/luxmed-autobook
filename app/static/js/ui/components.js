/* Markup builders shared by all views. They return SafeHtml; all data is escaped. */
import { html, join } from "../core/html.js";
import { t } from "../core/i18n.js";
import { dayNumber, monthShort, weekdayShort } from "../core/format.js";
import { icon } from "./icons.js";

export function pageHead({ title, sub = "", actions = null }) {
  return html`<header class="page-head">
    <div class="page-head-text"><h1 class="page-title" tabindex="-1" data-page-title>${title}</h1>${sub ? html`<p class="page-sub">${sub}</p>` : ""}</div>
    ${actions ? html`<div class="page-actions">${actions}</div>` : ""}
  </header>`;
}

export function sectionHead(title, { link = null, note = "", id = "" } = {}) {
  return html`<div class="section-head">
    <h2 class="section-title" ${id ? html`id="${id}"` : ""}>${title}</h2>
    ${note ? html`<span class="section-note">${note}</span>` : ""}
    ${link ? html`<a class="text-link" href="${link.href}">${link.label}${icon("chevronRight")}</a>` : ""}
  </div>`;
}

export function status(tone, label, { live = false } = {}) {
  return html`<span class="status tone-${tone}${live ? " is-live" : ""}">${label}</span>`;
}

export function leaf(value, { large = false, tone = "", muted = false, month = false } = {}) {
  if (!value) return html`<span class="leaf${large ? " leaf-lg" : ""} is-muted" aria-hidden="true"><span class="leaf-day">—</span></span>`;
  return html`<span class="leaf${large ? " leaf-lg" : ""}${tone ? ` tone-${tone}` : ""}${muted ? " is-muted" : ""}" aria-hidden="true">
    <span class="leaf-weekday">${weekdayShort(value)}</span><span class="leaf-day">${dayNumber(value)}</span>${month || large ? html`<span class="leaf-month">${monthShort(value)}</span>` : ""}
  </span>`;
}

export function notice({ tone = "info", title = "", text = "", actions = null, iconName = null }) {
  const symbol = iconName || (tone === "success" ? "check" : tone === "danger" || tone === "warning" ? "alert" : "info");
  return html`<div class="notice tone-${tone}" ${tone === "danger" ? html`role="alert"` : ""}>
    ${icon(symbol)}
    <div class="notice-body">${title ? html`<p class="notice-title">${title}</p>` : ""}${text ? html`<p class="notice-text">${text}</p>` : ""}</div>
    ${actions ? html`<div class="notice-actions">${actions}</div>` : ""}
  </div>`;
}

export function empty({ title, text = "", action = null, centered = false, iconName = "" }) {
  return html`<div class="empty${centered ? " centered" : ""}">
    ${centered && iconName ? html`<span class="empty-icon">${icon(iconName)}</span>` : ""}
    <p class="empty-title">${title}</p>${text ? html`<p class="empty-text">${text}</p>` : ""}${action || ""}
  </div>`;
}

export function skeletonRows(count = 3, { lead = true } = {}) {
  const rows = Array.from({ length: count }, () => html`<div class="row${lead ? "" : " no-lead"}" aria-hidden="true">
    ${lead ? html`<span class="skeleton block"></span>` : ""}
    <span class="row-main"><span class="skeleton w-60"></span><span class="skeleton w-40"></span></span><span></span>
  </div>`);
  return html`<div class="list" role="status" aria-label="${t("common.loading")}">${rows}</div>`;
}

export function button(label, { action = "", variant = "", size = "", iconName = "", id = "", href = "", type = "button", attrs = null, data = {} } = {}) {
  const className = ["btn", variant && `btn-${variant}`, size && `btn-${size}`].filter(Boolean).join(" ");
  const dataAttrs = join(Object.entries(data).map(([key, value]) => html` data-${key}="${value}"`));
  const inner = html`${iconName ? icon(iconName) : ""}<span>${label}</span>`;
  if (href) return html`<a class="${className}" href="${href}"${dataAttrs}${attrs ? html` ${attrs}` : ""}>${inner}</a>`;
  return html`<button type="${type}" class="${className}"${action ? html` data-action="${action}"` : ""}${id ? html` id="${id}"` : ""}${dataAttrs}${attrs ? html` ${attrs}` : ""}>${inner}</button>`;
}

export function iconButton(name, label, { action = "", data = {}, className = "", attrs = null } = {}) {
  const dataAttrs = join(Object.entries(data).map(([key, value]) => html` data-${key}="${value}"`));
  return html`<button type="button" class="icon-btn ${className}" aria-label="${label}" title="${label}"${action ? html` data-action="${action}"` : ""}${dataAttrs}${attrs ? html` ${attrs}` : ""}>${icon(name)}</button>`;
}

export function toggleSwitch(id, name, checked, { disabled = false, describedBy = "" } = {}) {
  return html`<span class="switch"><input id="${id}" name="${name}" type="checkbox" role="switch" ${checked ? "checked" : ""} ${disabled ? "disabled" : ""} ${describedBy ? html`aria-describedby="${describedBy}"` : ""}><span class="switch-track" aria-hidden="true"></span></span>`;
}

export function setting({ id, title, text = "", control }) {
  return html`<div class="setting"><div class="setting-text"><label for="${id}">${title}</label>${text ? html`<p id="${id}-hint">${text}</p>` : ""}</div>${control}</div>`;
}

export function kv(rows) {
  return html`<dl class="kv">${rows.filter(Boolean).map(([term, value]) => html`<div><dt>${term}</dt><dd>${value}</dd></div>`)}</dl>`;
}

export function segmented(name, options, current, { label = "", action = "" } = {}) {
  return html`<div class="segmented" role="group" aria-label="${label}">${options.map(([value, text, count]) => html`<button type="button" data-action="${action}" data-value="${value}" aria-pressed="${String(current === value)}">${text}${count !== undefined && count !== null ? html`<span class="count">${count}</span>` : ""}</button>`)}</div>`;
}

export function passwordField({ id, name, label, autocomplete = "current-password", minlength = 0, hint = "" }) {
  return html`<div class="field">
    <label class="label" for="${id}">${label}</label>
    <div class="input-affix">
      <input class="input" id="${id}" name="${name}" type="password" autocomplete="${autocomplete}" required ${minlength ? html`minlength="${minlength}"` : ""} ${hint ? html`aria-describedby="${id}-hint"` : ""} spellcheck="false" autocapitalize="off">
      <button type="button" class="icon-btn" data-action="toggle-password" data-target="${id}" aria-label="${t("common.showPassword")}" aria-pressed="false">${icon("eye")}</button>
    </div>
    ${hint ? html`<p class="hint" id="${id}-hint">${hint}</p>` : ""}
  </div>`;
}

export function textField({ id, name, label, value = "", type = "text", hint = "", optional = "", attrs = null, autocomplete = "off", error = "" }) {
  return html`<div class="field">
    <label class="label" for="${id}"><span>${label}</span>${optional ? html`<span class="optional">${optional}</span>` : ""}</label>
    <input class="input" id="${id}" name="${name}" type="${type}" value="${value}" autocomplete="${autocomplete}" ${hint ? html`aria-describedby="${id}-hint"` : ""} ${error ? html`aria-invalid="true"` : ""}${attrs ? html` ${attrs}` : ""}>
    ${hint ? html`<p class="hint" id="${id}-hint">${hint}</p>` : ""}
    ${error ? fieldError(error) : ""}
  </div>`;
}

export function fieldError(message, id = "") {
  return html`<p class="field-error" ${id ? html`id="${id}"` : ""}>${icon("alert")}<span>${message}</span></p>`;
}

export function formError() {
  return html`<div class="form-error" role="alert" data-form-error></div>`;
}
