/* Searchable single/multi picker.
   Desktop: ARIA 1.2 combobox (input + popup listbox).
   Phones: a field button opens a full-height sheet with the same combobox inside, so the
   keyboard never covers the list. Polish diacritics are ignored while filtering. */
import { html } from "../core/html.js";
import { t } from "../core/i18n.js";
import { icon } from "./icons.js";
import { isPhone } from "./overlays.js";

const FOLDS = { ą: "a", ć: "c", ę: "e", ł: "l", ń: "n", ó: "o", ś: "s", ź: "z", ż: "z" };
const LIMIT = 200;

function foldChar(char) {
  const lower = char.toLocaleLowerCase("pl");
  return FOLDS[lower] ?? lower.normalize("NFD").replace(/\p{M}/gu, "");
}

export function fold(value) {
  return [...String(value ?? "")].map(foldChar).join("");
}

/** Label split into [before, match, after] for highlighting, diacritic-insensitive. */
function splitMatch(label, query) {
  const needle = fold(query).trim();
  if (!needle) return null;
  const chars = [...label];
  const starts = [];
  let folded = "";
  chars.forEach((char, index) => {
    const piece = foldChar(char);
    for (let offset = 0; offset < piece.length; offset += 1) starts.push(index);
    folded += piece;
  });
  const at = folded.indexOf(needle);
  if (at < 0) return null;
  const start = starts[at];
  const end = starts[at + needle.length - 1] + 1;
  return [chars.slice(0, start).join(""), chars.slice(start, end).join(""), chars.slice(end).join("")];
}

let uid = 0;
const open = new Set();
export function closeAllPickers() {
  for (const picker of open) picker.close();
}

export function mountPicker(host, options) {
  const multiple = Boolean(options.multiple);
  const id = options.inputId || `picker-${(uid += 1)}`;
  const listId = `${id}-list`;
  let items = [...(options.items || [])];
  let selected = (options.values || []).map(String).filter(Boolean);
  let disabled = false;
  let expanded = false;
  let active = -1;
  let query = "";
  let sheet = null;

  host.classList.add("picker");
  host.innerHTML = html`
    <div class="picker-control">
      <input class="input picker-input" id="${id}" type="text" role="combobox" aria-autocomplete="list" aria-expanded="false" aria-controls="${listId}" autocomplete="off" autocapitalize="off" spellcheck="false" placeholder="${options.placeholder || ""}" ${options.describedBy ? html`aria-describedby="${options.describedBy}"` : ""}>
      <button type="button" class="picker-field" aria-haspopup="dialog" hidden><span class="picker-value"></span>${icon("chevronDown")}</button>
      <span class="picker-caret" aria-hidden="true">${icon("chevronDown")}</span>
    </div>
    <ul class="picker-list" id="${listId}" role="listbox" ${multiple ? html`aria-multiselectable="true"` : ""} aria-label="${options.label}" hidden></ul>
    ${multiple ? html`<div class="chips picker-chips" aria-live="polite"></div>` : ""}`.toString();

  const input = host.querySelector(".picker-input");
  const field = host.querySelector(".picker-field");
  const caret = host.querySelector(".picker-caret");
  const list = host.querySelector(".picker-list");
  const chips = host.querySelector(".picker-chips");
  field.setAttribute("aria-label", options.label);

  const byId = (value) => items.find((item) => String(item.id) === String(value));
  const selectedItems = () => selected.map(byId).filter(Boolean);
  const filtered = () => {
    const needle = fold(query).trim();
    return needle ? items.filter((item) => fold(item.name).includes(needle)) : items;
  };

  function summary() {
    const chosen = selectedItems();
    if (!chosen.length) return options.emptyLabel || options.placeholder || "";
    if (!multiple || chosen.length === 1) return chosen[0].name;
    return t("picker.selected", { count: chosen.length });
  }

  function paintField() {
    const phone = isPhone();
    input.hidden = phone && !sheet;
    caret.hidden = phone;
    field.hidden = !phone;
    field.disabled = disabled;
    input.disabled = disabled;
    const chosen = selectedItems();
    field.querySelector(".picker-value").textContent = summary();
    field.classList.toggle("is-empty", !chosen.length);
    if (!expanded) input.value = multiple || !chosen.length ? "" : chosen[0].name;
    input.placeholder = multiple && chosen.length ? t("picker.addMore") : options.placeholder || "";
    if (chips) {
      chips.innerHTML = html`${chosen.map((item) => html`<span class="chip is-removable"><span>${item.name}</span><button type="button" data-remove="${item.id}" aria-label="${t("picker.remove", { name: item.name })}">${icon("close", "icon-sm")}</button></span>`)}`.toString();
    }
  }

  function paintList(target = list, controller = input) {
    const shown = filtered();
    const visible = shown.slice(0, LIMIT);
    if (active >= visible.length) active = visible.length - 1;
    target.innerHTML = html`${visible.length ? visible.map((item, index) => {
      const parts = splitMatch(String(item.name ?? ""), query);
      const isSelected = selected.includes(String(item.id));
      return html`<li class="picker-option${index === active ? " is-active" : ""}" role="option" id="${target.id}-${index}" data-index="${index}" aria-selected="${String(isSelected)}">
        ${multiple ? html`<span class="picker-check" aria-hidden="true">${isSelected ? icon("check", "icon-sm") : ""}</span>` : ""}
        <span class="picker-label">${parts ? html`${parts[0]}<mark>${parts[1]}</mark>${parts[2]}` : item.name}</span>
        ${!multiple && isSelected ? icon("check", "icon-sm picker-tick") : ""}
      </li>`;
    }) : html`<li class="picker-empty" role="presentation">${items.length ? t("picker.noResults") : t("picker.noItems")}</li>`}
    ${shown.length > LIMIT ? html`<li class="picker-empty" role="presentation">${t("picker.narrow", { count: shown.length })}</li>` : ""}`.toString();
    const option = active >= 0 ? target.querySelector(`[data-index="${active}"]`) : null;
    if (option) {
      controller.setAttribute("aria-activedescendant", option.id);
      option.scrollIntoView({ block: "nearest" });
    } else controller.removeAttribute("aria-activedescendant");
    return visible;
  }

  function emit() {
    paintField();
    options.onChange?.(api);
  }

  function choose(item, { fromSheet = false } = {}) {
    const value = String(item.id);
    if (multiple) {
      selected = selected.includes(value) ? selected.filter((entry) => entry !== value) : [...selected, value];
      emit();
      if (fromSheet) paintSheet();
      else paintList();
      return;
    }
    selected = [value];
    query = "";
    if (fromSheet) closeSheet();
    else collapse();
    emit();
  }

  function onKey(event, target, controller, fromSheet) {
    const visible = filtered().slice(0, LIMIT);
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      if (!fromSheet && !expanded) { expand(); return; }
      if (!visible.length) return;
      active = event.key === "ArrowDown" ? Math.min(visible.length - 1, active + 1) : Math.max(0, active - 1);
      paintList(target, controller);
    } else if (event.key === "Enter") {
      if (!fromSheet && !expanded) return;
      event.preventDefault();
      if (visible[active]) choose(visible[active], { fromSheet });
    } else if (event.key === "Escape") {
      if (fromSheet) return;
      if (expanded) { event.preventDefault(); event.stopPropagation(); collapse(); }
    } else if (event.key === "Backspace" && multiple && !controller.value && selected.length) {
      selected = selected.slice(0, -1);
      emit();
      if (fromSheet) paintSheet();
      else paintList();
    } else if (event.key === "Tab" && !fromSheet) collapse();
  }

  function expand() {
    if (disabled || expanded) return;
    closeAllPickers();
    expanded = true;
    open.add(api);
    active = -1;
    input.setAttribute("aria-expanded", "true");
    list.hidden = false;
    host.classList.add("is-open");
    paintList();
    document.addEventListener("pointerdown", outside, true);
  }

  function collapse() {
    if (!expanded) return;
    expanded = false;
    open.delete(api);
    query = "";
    input.setAttribute("aria-expanded", "false");
    input.removeAttribute("aria-activedescendant");
    list.hidden = true;
    host.classList.remove("is-open");
    document.removeEventListener("pointerdown", outside, true);
    paintField();
  }

  function outside(event) {
    if (!host.contains(event.target)) collapse();
  }

  /* ----- phone sheet ----- */
  function paintSheet() {
    if (!sheet) return;
    const count = sheet.querySelector(".picker-sheet-count");
    count.textContent = multiple ? (selected.length ? t("picker.selected", { count: selected.length }) : options.emptyLabel || "") : "";
    paintList(sheet.querySelector(".picker-list"), sheet.querySelector(".picker-input"));
  }

  function fit() {
    const view = window.visualViewport;
    if (!sheet || !view) return;
    sheet.style.setProperty("--vv-height", `${view.height}px`);
    sheet.style.setProperty("--vv-top", `${view.offsetTop}px`);
  }

  function openSheet() {
    if (disabled || sheet) return;
    closeAllPickers();
    query = "";
    active = -1;
    sheet = document.createElement("dialog");
    sheet.className = "picker-sheet";
    sheet.setAttribute("aria-labelledby", `${id}-sheet-title`);
    sheet.innerHTML = html`
      <div class="picker-sheet-head">
        <div><h2 class="sheet-title" id="${id}-sheet-title">${options.label}</h2><p class="picker-sheet-count row-meta"></p></div>
        <button type="button" class="btn btn-primary btn-sm" data-picker-done>${t("picker.done")}</button>
      </div>
      <div class="picker-sheet-search">${icon("search")}<input class="input picker-input" type="search" role="combobox" aria-autocomplete="list" aria-expanded="true" aria-controls="${id}-sheet-list" aria-label="${t("picker.searchIn", { label: options.label })}" autocomplete="off" autocapitalize="off" spellcheck="false" enterkeyhint="done" placeholder="${t("picker.search")}"></div>
      <ul class="picker-list" id="${id}-sheet-list" role="listbox" ${multiple ? html`aria-multiselectable="true"` : ""} aria-label="${options.label}"></ul>`.toString();
    document.body.append(sheet);
    const searchInput = sheet.querySelector(".picker-input");
    const sheetList = sheet.querySelector(".picker-list");
    searchInput.addEventListener("input", () => { query = searchInput.value; active = -1; paintSheet(); });
    searchInput.addEventListener("keydown", (event) => {
      if (event.key === "Enter" && active < 0) { event.preventDefault(); searchInput.blur(); return; }
      onKey(event, sheetList, searchInput, true);
    });
    sheetList.addEventListener("pointerdown", (event) => event.preventDefault());
    sheetList.addEventListener("click", (event) => {
      const option = event.target.closest("[data-index]");
      if (option) choose(filtered()[Number(option.dataset.index)], { fromSheet: true });
    });
    sheet.querySelector("[data-picker-done]").addEventListener("click", closeSheet);
    sheet.addEventListener("cancel", (event) => { event.preventDefault(); closeSheet(); });
    window.visualViewport?.addEventListener("resize", fit);
    window.visualViewport?.addEventListener("scroll", fit);
    document.documentElement.classList.add("picker-open");
    sheet.showModal();
    fit();
    paintSheet();
    const selectedOption = sheetList.querySelector('[aria-selected="true"]');
    selectedOption?.scrollIntoView({ block: "center" });
    if (items.length > 8) searchInput.focus({ preventScroll: true });
    else sheet.querySelector("[data-picker-done]").focus({ preventScroll: true });
  }

  function closeSheet() {
    if (!sheet) return;
    window.visualViewport?.removeEventListener("resize", fit);
    window.visualViewport?.removeEventListener("scroll", fit);
    sheet.close();
    sheet.remove();
    sheet = null;
    query = "";
    document.documentElement.classList.remove("picker-open");
    paintField();
    field.focus({ preventScroll: true });
  }

  /* ----- events ----- */
  input.addEventListener("focus", () => { if (!isPhone()) { input.select(); } });
  input.addEventListener("click", () => expand());
  input.addEventListener("input", () => { query = input.value; active = filtered().length ? 0 : -1; if (!expanded) expand(); else paintList(); });
  input.addEventListener("keydown", (event) => onKey(event, list, input, false));
  list.addEventListener("pointerdown", (event) => event.preventDefault());
  list.addEventListener("click", (event) => {
    const option = event.target.closest("[data-index]");
    if (option) choose(filtered()[Number(option.dataset.index)]);
  });
  caret.addEventListener("pointerdown", (event) => { event.preventDefault(); if (expanded) collapse(); else { input.focus(); expand(); } });
  field.addEventListener("click", openSheet);
  chips?.addEventListener("click", (event) => {
    const button = event.target.closest("[data-remove]");
    if (!button || disabled) return;
    const next = button.closest(".chip")?.nextElementSibling?.querySelector("button") || (isPhone() ? field : input);
    selected = selected.filter((value) => value !== String(button.dataset.remove));
    emit();
    next.focus({ preventScroll: true });
  });
  const media = window.matchMedia("(max-width: 767px)");
  const onMedia = () => { collapse(); paintField(); };
  media.addEventListener("change", onMedia);

  const api = {
    get values() { return [...selected]; },
    get value() { return selected[0] || ""; },
    get selected() { return selectedItems(); },
    get items() { return items; },
    close() { collapse(); closeSheet(); },
    toggle(value) {
      const item = byId(value);
      if (item && !disabled) choose(item);
    },
    setItems(next, keep = selected) {
      items = [...(next || [])];
      const wanted = keep.map(String);
      selected = wanted.filter((value) => items.some((item) => String(item.id) === value));
      paintField();
      if (expanded) paintList();
    },
    setDisabled(next) {
      disabled = Boolean(next);
      host.classList.toggle("is-disabled", disabled);
      if (disabled) collapse();
      paintField();
    },
    focus() { (isPhone() ? field : input).focus(); },
    destroy() {
      api.close();
      media.removeEventListener("change", onMedia);
      open.delete(api);
    },
  };
  paintField();
  return api;
}
