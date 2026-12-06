/* Dialogs, bottom sheets, action sheets, popover menus and toasts.
   Dialogs use the native <dialog> top layer: background is inert and Escape closes. */
import { html, raw } from "../core/html.js";
import { t } from "../core/i18n.js";
import { icon } from "./icons.js";

const phoneQuery = window.matchMedia("(max-width: 767px)");
export const isPhone = () => phoneQuery.matches;

let openDialogs = 0;
export const dialogOpen = () => openDialogs > 0 || Boolean(document.querySelector(".menu"));

/**
 * openSheet({ title, sub, body, foot, wide, onClose, form }) → { dialog, close }
 * body/foot are SafeHtml. When `form` is true, body+foot are wrapped in a <form method="dialog">.
 */
export function openSheet({ title, sub = "", body, foot = null, wide = false, onClose = null, form = false, label = "" }) {
  closeMenu();
  const returnFocus = document.activeElement;
  const dialog = document.createElement("dialog");
  dialog.className = `sheet${wide ? " is-wide" : ""}`;
  const titleId = `sheet-title-${Math.random().toString(36).slice(2, 8)}`;
  if (title) dialog.setAttribute("aria-labelledby", titleId);
  else dialog.setAttribute("aria-label", label);
  const head = title
    ? html`<div class="sheet-head"><div><h2 class="sheet-title" id="${titleId}">${title}</h2>${sub ? html`<p class="sheet-sub">${sub}</p>` : ""}</div><button type="button" class="icon-btn" data-sheet-close aria-label="${t("common.close")}">${icon("close")}</button></div>`
    : "";
  const inner = html`<div class="sheet-body">${body}</div>${foot ? html`<div class="sheet-foot">${foot}</div>` : ""}`;
  dialog.innerHTML = html`<div class="sheet-grabber" aria-hidden="true"></div>${head}${form ? html`<form class="sheet-form" novalidate>${inner}</form>` : inner}`.toString();
  document.body.append(dialog);
  openDialogs += 1;
  let closed = false;
  const close = (result) => {
    if (closed) return;
    closed = true;
    if (dialog.open) dialog.close();
    dialog.remove();
    openDialogs = Math.max(0, openDialogs - 1);
    onClose?.(result);
    if (returnFocus && document.contains(returnFocus)) returnFocus.focus({ preventScroll: true });
  };
  dialog.addEventListener("click", (event) => {
    if (event.target === dialog) close();
    if (event.target.closest("[data-sheet-close]")) close();
  });
  dialog.addEventListener("cancel", (event) => {
    if (dialog.querySelector("form[data-busy]")) { event.preventDefault(); return; }
    event.preventDefault();
    close();
  });
  attachSwipe(dialog, close);
  dialog.showModal();
  const first = dialog.querySelector("[autofocus], .sheet-body input:not([type=hidden]):not([readonly]), .sheet-body select, .sheet-foot .btn-primary, .actions-list button");
  (first || dialog.querySelector("[data-sheet-close]"))?.focus({ preventScroll: true });
  return { dialog, close };
}

function attachSwipe(dialog, close) {
  const grabber = dialog.querySelector(".sheet-grabber");
  const head = dialog.querySelector(".sheet-head") || grabber;
  let startY = null;
  let delta = 0;
  const start = (event) => {
    if (!isPhone()) return;
    startY = event.touches[0].clientY;
    delta = 0;
    dialog.style.transition = "none";
  };
  const move = (event) => {
    if (startY === null) return;
    delta = Math.max(0, event.touches[0].clientY - startY);
    dialog.style.transform = `translateY(${delta}px)`;
  };
  const end = () => {
    if (startY === null) return;
    dialog.style.transition = "";
    dialog.style.transform = "";
    if (delta > 90) close();
    startY = null;
  };
  for (const target of [grabber, head]) {
    target?.addEventListener("touchstart", start, { passive: true });
    target?.addEventListener("touchmove", move, { passive: true });
    target?.addEventListener("touchend", end);
  }
}

/** Confirmation in a sheet. Resolves after onConfirm succeeds; errors stay in the sheet. */
export function confirmSheet({ title, text = "", body = null, confirmLabel, danger = false, checkbox = "", onConfirm }) {
  const checkboxHtml = checkbox
    ? html`<label class="check"><input type="checkbox" required data-confirm-check><span class="check-text"><strong>${checkbox}</strong></span></label>`
    : "";
  const sheet = openSheet({
    title,
    form: true,
    body: html`<div class="form-error" role="alert" data-form-error></div>${text ? html`<p class="muted">${text}</p>` : ""}${body || ""}${checkboxHtml}`,
    foot: html`<button type="button" class="btn" data-sheet-close>${t("common.cancel")}</button><button type="submit" class="btn ${danger ? "btn-danger-solid" : "btn-primary"}" data-confirm>${confirmLabel}</button>`,
  });
  const form = sheet.dialog.querySelector("form");
  const submit = sheet.dialog.querySelector("[data-confirm]");
  const check = sheet.dialog.querySelector("[data-confirm-check]");
  if (check) {
    submit.disabled = true;
    check.addEventListener("change", () => { submit.disabled = !check.checked; });
  }
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (form.dataset.busy) return;
    form.dataset.busy = "true";
    submit.dataset.busy = "true";
    const box = form.querySelector("[data-form-error]");
    box.textContent = "";
    try {
      await onConfirm();
      delete form.dataset.busy;
      sheet.close(true);
    } catch (error) {
      box.textContent = error.message || String(error);
    } finally {
      delete form.dataset.busy;
      delete submit.dataset.busy;
    }
  });
  return sheet;
}

/* ---------- Menus: popover on desktop, action sheet on phones ---------- */

let currentMenu = null;

export function closeMenu({ restoreFocus = false } = {}) {
  if (!currentMenu) return;
  const { element, anchor, cleanup } = currentMenu;
  currentMenu = null;
  cleanup();
  element.remove();
  anchor?.setAttribute("aria-expanded", "false");
  if (restoreFocus) anchor?.focus();
}

/** items: [{ label, icon, action, data, danger, href }] or "separator". Selecting dispatches a click on a hidden proxy. */
export function openMenu(anchor, items, { title = "" } = {}) {
  if (currentMenu?.anchor === anchor) { closeMenu({ restoreFocus: true }); return; }
  closeMenu();
  const entries = items.filter(Boolean);
  if (isPhone()) {
    const list = html`<div class="actions-list">${entries.filter((item) => item !== "separator").map((item) => item.href
      ? html`<a href="${item.href}" class="${item.danger ? "danger" : ""}">${icon(item.icon || "chevronRight")}<span>${item.label}</span></a>`
      : html`<button type="button" class="${item.danger ? "danger" : ""}" data-menu-index="${entries.indexOf(item)}">${icon(item.icon || "chevronRight")}<span>${item.label}</span></button>`)}</div>`;
    const sheet = openSheet({ body: raw(""), label: title || t("common.actions") });
    const body = sheet.dialog.querySelector(".sheet-body");
    body.outerHTML = list.toString();
    const cancel = document.createElement("div");
    cancel.className = "sheet-foot";
    cancel.innerHTML = html`<button type="button" class="btn btn-block" data-sheet-close>${t("common.cancel")}</button>`.toString();
    sheet.dialog.append(cancel);
    sheet.dialog.querySelector(".actions-list button, .actions-list a")?.focus();
    sheet.dialog.addEventListener("click", (event) => {
      const button = event.target.closest("[data-menu-index]");
      const link = event.target.closest(".actions-list a");
      if (link) { sheet.close(); return; }
      if (!button) return;
      const item = entries[Number(button.dataset.menuIndex)];
      sheet.close();
      item.run?.();
    });
    return;
  }
  const element = document.createElement("div");
  element.className = "menu";
  element.setAttribute("role", "menu");
  element.innerHTML = html`${entries.map((item, index) => item === "separator"
    ? html`<hr>`
    : html`<button type="button" role="menuitem" tabindex="-1" class="${item.danger ? "danger" : ""}" data-menu-index="${index}">${icon(item.icon || "chevronRight")}<span>${item.label}</span></button>`)}`.toString();
  document.body.append(element);
  const rect = anchor.getBoundingClientRect();
  const width = element.offsetWidth;
  const height = element.offsetHeight;
  const left = Math.min(window.innerWidth - width - 8, Math.max(8, rect.right - width));
  const top = rect.bottom + 6 + height > window.innerHeight ? Math.max(8, rect.top - height - 6) : rect.bottom + 6;
  element.style.left = `${left}px`;
  element.style.top = `${top}px`;
  anchor.setAttribute("aria-expanded", "true");
  const buttons = [...element.querySelectorAll("button")];
  buttons[0]?.focus();
  const onKey = (event) => {
    const index = buttons.indexOf(document.activeElement);
    if (event.key === "Escape") { event.preventDefault(); closeMenu({ restoreFocus: true }); }
    else if (event.key === "ArrowDown") { event.preventDefault(); buttons[(index + 1) % buttons.length].focus(); }
    else if (event.key === "ArrowUp") { event.preventDefault(); buttons[(index - 1 + buttons.length) % buttons.length].focus(); }
    else if (event.key === "Home") { event.preventDefault(); buttons[0].focus(); }
    else if (event.key === "End") { event.preventDefault(); buttons.at(-1).focus(); }
    else if (event.key === "Tab") closeMenu();
  };
  const onPointer = (event) => {
    if (element.contains(event.target) || anchor.contains(event.target)) return;
    closeMenu();
  };
  const onScroll = () => closeMenu();
  element.addEventListener("click", (event) => {
    const button = event.target.closest("[data-menu-index]");
    if (!button) return;
    const item = entries[Number(button.dataset.menuIndex)];
    closeMenu({ restoreFocus: true });
    if (item.href) location.hash = item.href.replace(/^#/, "");
    else item.run?.();
  });
  document.addEventListener("keydown", onKey, true);
  document.addEventListener("pointerdown", onPointer, true);
  window.addEventListener("scroll", onScroll, { passive: true, once: true });
  window.addEventListener("resize", onScroll, { once: true });
  currentMenu = {
    element, anchor,
    cleanup: () => {
      document.removeEventListener("keydown", onKey, true);
      document.removeEventListener("pointerdown", onPointer, true);
      window.removeEventListener("scroll", onScroll);
      window.removeEventListener("resize", onScroll);
    },
  };
}

/* ---------- Toasts ---------- */

/** type: "done" (routine, neutral), "success" (a real outcome such as a confirmed booking), "info", "warning" or "error". */
export function toast(message, { type = "done", action = null, duration } = {}) {
  const root = document.getElementById("toasts");
  if (!root) return;
  const element = document.createElement("div");
  element.className = `toast is-${type}`;
  element.setAttribute("role", type === "error" ? "alert" : "status");
  element.innerHTML = html`${icon(type === "error" || type === "warning" ? "alert" : type === "info" ? "info" : "check")}<span class="toast-text">${message}</span>${action ? html`<button type="button" class="btn btn-sm" data-toast-action>${action.label}</button>` : ""}<button type="button" class="icon-btn" data-toast-close aria-label="${t("common.dismiss")}">${icon("close")}</button>`.toString();
  const remove = () => element.remove();
  element.querySelector("[data-toast-close]").addEventListener("click", remove);
  element.querySelector("[data-toast-action]")?.addEventListener("click", () => { remove(); action.run(); });
  root.append(element);
  while (root.children.length > 3) root.firstElementChild.remove();
  const timeout = duration ?? (type === "error" ? 10000 : action ? 15000 : 5000);
  if (timeout > 0) setTimeout(remove, timeout);
}
