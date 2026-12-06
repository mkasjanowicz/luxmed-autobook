/* Search editor: a full-screen flow on phones, a form with a sticky summary on desktop.
   Sections disclose progressively; the coverage calendar shows exactly which days are searched. */
import { html } from "../core/html.js";
import { t } from "../core/i18n.js";
import { api } from "../core/api.js";
import { addDays, dayMonth, durationSeconds, localDay } from "../core/format.js";
import { findWatch, state } from "../core/store.js";
import { href } from "../core/router.js";
import { on, refresh } from "../core/app.js";
import { icon } from "../ui/icons.js";
import { button, empty, fieldError, iconButton, notice, pageHead, toggleSwitch } from "../ui/components.js";
import { confirmSheet, toast } from "../ui/overlays.js";
import { mountPicker } from "../ui/combobox.js";
import { createFacilityMap, hasCoordinates } from "../ui/facility-map.js";
import { bindGridKeys, calendarGrid } from "../ui/calendar-grid.js";
import {
  buildPayload, coverage, defaultDraft, draftFromWatch, isRemote, LOCKED_STATUSES, NOTICE_PRESETS, POLL_PRESETS,
  noticeLabel, sentence, suggestedName, validateDraft, windowsLabel,
} from "../domain/watch.js";

const MAP_PREF = "autobook.facilityMap";
const MAX_WINDOWS = 21;
const RANGE_PRESETS = [14, 30, 60, 90];

let ed = null;

const minPoll = () => Math.max(120, Number(state.dashboard?.worker?.interval_seconds) || 120);
const defaultPoll = () => Number(state.dashboard?.worker?.default_poll_seconds) || 300;
const snapshot = (draft) => JSON.stringify({ ...draft, nameTouched: undefined });
export const editorDirty = () => Boolean(ed && !ed.saved && snapshot(ed.draft) !== ed.initial);

function lastCity() {
  const recent = [...state.watches].filter((watch) => watch.city_id).sort((a, b) => String(b.created_at).localeCompare(String(a.created_at)))[0];
  return recent ? { id: String(recent.city_id), name: recent.city_name } : null;
}

function init(key) {
  const watch = key === "new" ? null : findWatch(key);
  const today = localDay();
  let draft;
  if (watch) draft = draftFromWatch(watch);
  else {
    draft = defaultDraft({ today, canBook: state.connection.can_book !== false, minPoll: minPoll(), defaultPoll: defaultPoll() });
    const city = lastCity();
    if (city) Object.assign(draft, { city_id: city.id, city_name: city.name });
  }
  ed = {
    key, today, draft, initial: snapshot(draft), errors: {}, showErrors: false, saved: false,
    catalog: null, catalogError: "", request: 0, pickers: null, map: null, focusDay: "",
  };
}

/* ---------- markup ---------- */

function section(id, title, body, { hint = "" } = {}) {
  return html`<section class="form-section" aria-labelledby="${id}-title" id="${id}">
    <h2 class="form-section-title" id="${id}-title">${title}</h2>
    ${hint ? html`<p class="form-section-hint">${hint}</p>` : ""}
    ${body}
  </section>`;
}

function errorSlot(key) {
  return html`<div class="error-slot" data-error-for="${key}"></div>`;
}

function modeChoices(draft) {
  const options = [
    ["in_person", "building", t("mode.in_person"), t("editor.modeHint.in_person")],
    ["phone", "phone", t("mode.phone"), t("editor.modeHint.phone")],
    ["video", "video", t("mode.video"), t("editor.modeHint.video")],
  ];
  return html`<fieldset class="field">
    <legend class="label">${t("editor.mode")}</legend>
    <div class="choices cols-3 compact">${options.map(([value, symbol, title, hint]) => html`<label class="choice">
      <input type="radio" name="mode" value="${value}" ${draft.mode === value ? "checked" : ""}>
      ${icon(symbol)}<span class="choice-text"><span class="choice-title">${title}</span><span class="choice-hint">${hint}</span></span>
    </label>`)}</div>
  </fieldset>`;
}

function windowItem(window, index, count) {
  return html`<li class="window" data-window="${index}">
    <div class="window-days days" role="group" aria-label="${t("editor.windowDays", { number: index + 1 })}">
      ${[0, 1, 2, 3, 4, 5, 6].map((day) => html`<button type="button" class="day" data-action="window-day" data-window="${index}" data-day="${day}" aria-pressed="${String(window.days.includes(day))}" aria-label="${t(`days.long.${day}`)}" title="${t(`days.long.${day}`)}">${t(`days.short.${day}`)}</button>`)}
    </div>
    <div class="window-times">
      <label class="sr-only" for="window-${index}-start">${t("editor.windowFrom", { number: index + 1 })}</label>
      <input class="input" type="time" id="window-${index}-start" data-window-start="${index}" value="${window.start}" step="300" required>
      <span class="window-dash" aria-hidden="true">–</span>
      <label class="sr-only" for="window-${index}-end">${t("editor.windowTo", { number: index + 1 })}</label>
      <input class="input" type="time" id="window-${index}-end" data-window-end="${index}" value="${window.end === "24:00" ? "23:59" : window.end}" step="300" required>
      ${count > 1 ? iconButton("close", t("editor.removeWindow", { number: index + 1 }), { action: "remove-window", data: { window: index }, className: "compact" }) : ""}
    </div>
  </li>`;
}

function windowsMarkup(draft) {
  return html`<ul class="windows">${draft.time_windows.map((window, index) => windowItem(window, index, draft.time_windows.length))}</ul>
    ${draft.time_windows.length < MAX_WINDOWS ? button(t("editor.addWindow"), { action: "add-window", iconName: "plus", variant: "plain", size: "sm" }) : ""}`;
}

function coverageStats(draft) {
  const cells = coverage(draft, ed.today).filter((cell) => !cell.past);
  const searched = cells.filter((cell) => cell.searched).length;
  const excluded = cells.filter((cell) => cell.excluded).length;
  return { searched, excluded };
}

function coverageMarkup(draft) {
  const { searched, excluded } = coverageStats(draft);
  return html`<div class="coverage-head-line">
      <p class="coverage-summary"><strong class="num">${t("coverage.days", { count: searched })}</strong>${excluded ? html`<span class="dot-sep"></span>${t("coverage.excluded", { count: excluded })}` : ""}</p>
      <ul class="coverage-legend" aria-hidden="true"><li><span class="swatch is-searched"></span>${t("coverage.legend.searched")}</li><li><span class="swatch is-excluded"></span>${t("coverage.legend.excluded")}</li><li><span class="swatch is-idle"></span>${t("coverage.legend.idle")}</li></ul>
    </div>
    ${calendarGrid(draft, ed.today, { focusDay: ed.focusDay })}
    <p class="hint" id="coverage-help">${t("coverage.help")}</p>`;
}

function rangeChips(draft) {
  const span = draft.date_from && draft.date_to ? Math.round((new Date(draft.date_to) - new Date(draft.date_from)) / 86400000) + 1 : 0;
  return html`<div class="chips" role="group" aria-label="${t("editor.rangePresets")}">${RANGE_PRESETS.map((days) => html`<button type="button" class="chip" data-action="range-preset" data-days="${days}" aria-pressed="${String(span === days)}">${t("editor.rangeDays", { count: days })}</button>`)}</div>`;
}

function bookingChoices(draft) {
  const canBook = state.connection.can_book !== false;
  return html`<fieldset class="field">
    <legend class="sr-only">${t("editor.bookingMode")}</legend>
    <div class="choices cols-2">
      <label class="choice${canBook ? "" : " is-disabled"}">
        <input type="radio" name="auto_book" value="true" ${draft.auto_book ? "checked" : ""} ${canBook ? "" : "disabled"}>
        ${icon("bolt")}<span class="choice-text"><span class="choice-title">${t("editor.auto.title")}</span><span class="choice-hint">${canBook ? t("editor.auto.hint") : t("editor.auto.unavailable")}</span></span>
      </label>
      <label class="choice">
        <input type="radio" name="auto_book" value="false" ${draft.auto_book ? "" : "checked"}>
        ${icon("eyeWatch")}<span class="choice-text"><span class="choice-title">${t("editor.monitor.title")}</span><span class="choice-hint">${t("editor.monitor.hint")}</span></span>
      </label>
    </div>
  </fieldset>`;
}

function noticeOptions(current) {
  const values = [...new Set([...NOTICE_PRESETS, Number(current)])].filter((value) => value >= 15).sort((a, b) => a - b);
  return values.map((value) => html`<option value="${value}" ${value === Number(current) ? "selected" : ""}>${noticeLabel(value)}</option>`);
}

function pollOptions(current) {
  const floor = minPoll();
  const values = [...new Set([floor, ...POLL_PRESETS, Number(current)])].filter((value) => value >= floor).sort((a, b) => a - b);
  return values.map((value) => html`<option value="${value}" ${value === Number(current) ? "selected" : ""}>${t("editor.pollEvery", { duration: durationSeconds(value) })}</option>`);
}

function form(draft, watch) {
  const remote = isRemote(draft.mode);
  return html`<form class="editor" id="editor-form" novalidate>
    <div class="editor-main">
      <div class="form-error" role="alert" data-form-error></div>
      ${section("what", t("editor.sections.what"), html`
        ${modeChoices(draft)}
        <div class="field-grid">
          <div class="field"><label class="label" for="pick-service">${t("editor.service")}</label><div data-picker="service"></div>${errorSlot("service")}</div>
          <div class="field"><label class="label" for="pick-city">${t("editor.city")}</label><div data-picker="city"></div>${errorSlot("city")}</div>
        </div>
        <p class="hint catalog-status" data-catalog-status role="status"></p>
      `)}
      ${section("who", t("editor.sections.who"), html`
        <div class="field" data-facility-field ${remote ? "hidden" : ""}>
          <div class="label-row"><label class="label" for="pick-facilities">${t("editor.facilities")}<span class="optional">${t("editor.anyIfEmpty")}</span></label>
            <button type="button" class="btn btn-plain btn-sm" data-action="toggle-map" aria-controls="facility-map" aria-expanded="false" hidden>${icon("map")}<span>${t("editor.map")}</span></button></div>
          <div data-picker="facilities"></div>
          <div class="map-panel" id="facility-map" hidden></div>
        </div>
        <div class="field"><label class="label" for="pick-doctors">${t("editor.doctors")}<span class="optional">${t("editor.anyIfEmpty")}</span></label><div data-picker="doctors"></div></div>
        <div data-mode-notice>${remote ? notice({ tone: "info", text: t(`editor.remoteNotice.${draft.mode}`) }) : ""}</div>
      `, { hint: t("editor.sections.whoHint") })}
      ${section("when", t("editor.sections.when"), html`
        <div class="field">
          <span class="label" id="dates-label">${t("editor.dates")}</span>
          <div class="date-range" role="group" aria-labelledby="dates-label">
            <label class="date-field"><span class="hint">${t("editor.dateFrom")}</span><input class="input" type="date" name="date_from" id="date-from" value="${draft.date_from}" min="${ed.today}" max="${addDays(ed.today, 89)}" required></label>
            <label class="date-field"><span class="hint">${t("editor.dateTo")}</span><input class="input" type="date" name="date_to" id="date-to" value="${draft.date_to}" min="${draft.date_from || ed.today}" max="${addDays(ed.today, 89)}" required></label>
          </div>
          <div data-range-chips>${rangeChips(draft)}</div>
          ${errorSlot("dates")}
        </div>
        <div class="field">
          <span class="label">${t("editor.hours")}</span>
          <p class="hint">${t("editor.hoursHint")}</p>
          <div data-windows>${windowsMarkup(draft)}</div>
          ${errorSlot("windows")}
        </div>
        <div class="field coverage-field" data-coverage>${coverageMarkup(draft)}</div>
      `)}
      ${section("rules", t("editor.sections.rules"), html`
        ${bookingChoices(draft)}
        <div class="setting">
          <div class="setting-text"><label for="package-only">${t("editor.packageOnly")}</label><p id="package-only-hint">${t("editor.packageOnlyHint")}</p></div>
          ${toggleSwitch("package-only", "package_only", draft.package_only, { describedBy: "package-only-hint" })}
        </div>
        <div class="field" data-price-field ${draft.package_only ? "hidden" : ""}>
          <label class="label" for="max-price">${t("editor.maxPrice")}</label>
          <div class="input-suffix"><input class="input" id="max-price" name="max_price" inputmode="decimal" value="${draft.max_price}" placeholder="150" autocomplete="off"><span aria-hidden="true">zł</span></div>
          ${errorSlot("price")}
        </div>
      `)}
      <details class="disclosure form-more">
        <summary>${icon("chevronRight")}<span>${t("editor.more")}</span><span class="disclosure-note" data-more-note>${t("editor.moreNote", { notice: noticeLabel(draft.min_notice_minutes), poll: durationSeconds(draft.poll_interval_seconds) })}</span></summary>
        <div class="disclosure-body">
          <div class="field">
            <label class="label" for="watch-name">${t("editor.name")}<span class="optional">${t("common.optional")}</span></label>
            <input class="input" id="watch-name" name="name" maxlength="100" value="${draft.nameTouched ? draft.name : ""}" placeholder="${suggestedName(draft)}" autocomplete="off">
            ${errorSlot("name")}
          </div>
          <div class="field-grid">
            <div class="field">
              <label class="label" for="min-notice">${t("editor.notice")}</label>
              <select class="select" id="min-notice" name="min_notice_minutes" aria-describedby="min-notice-hint">${noticeOptions(draft.min_notice_minutes)}</select>
              <p class="hint" id="min-notice-hint">${t("editor.noticeHint")}</p>
              ${errorSlot("notice")}
            </div>
            <div class="field">
              <label class="label" for="poll">${t("editor.poll")}</label>
              <select class="select" id="poll" name="poll_interval_seconds" aria-describedby="poll-hint">${pollOptions(draft.poll_interval_seconds)}</select>
              <p class="hint" id="poll-hint">${t("editor.pollHint")}</p>
              ${errorSlot("poll")}
            </div>
          </div>
        </div>
      </details>
    </div>
    <aside class="editor-aside" aria-label="${t("editor.summary.label")}">
      <div class="editor-summary">
        <h2 class="section-title">${t("editor.summary.title")}</h2>
        <p class="summary-sentence" data-summary></p>
        <dl class="summary-facts" data-summary-facts></dl>
        <div class="form-actions">
          <button type="submit" class="btn btn-primary btn-block" data-submit>${watch ? t("editor.save") : t("editor.start")}</button>
          <a class="btn btn-quiet btn-block" href="${watch ? href("search", { id: watch.id }) : "#searches"}">${t("common.cancel")}</a>
        </div>
      </div>
    </aside>
    <div class="flow-bar">
      <p class="flow-summary" data-flow-summary aria-hidden="true"></p>
      <button type="submit" class="btn btn-primary" data-submit>${watch ? t("editor.save") : t("editor.start")}</button>
    </div>
  </form>`;
}

/* ---------- view ---------- */

export const editorView = {
  title: () => (state.route.params.id ? t("editor.editTitle") : t("editor.newTitle")),
  live: false,
  flow: true,
  topbar: () => {
    const id = state.route.params.id;
    return { back: { href: id ? href("search", { id }) : "#searches", label: t("common.cancel"), plain: true }, alwaysTitle: true };
  },
  render() {
    const id = state.route.params.id;
    const watch = id ? findWatch(id) : null;
    const title = id ? t("editor.editTitle") : t("editor.newTitle");
    if (!state.loaded) return html`<div class="loading-line" role="status"><span class="spinner"></span>${t("common.loading")}</div>`;
    if (id && !watch) return html`${pageHead({ title })}<div class="list">${empty({ title: t("search.notFound.title"), text: t("search.notFound.text"), action: button(t("nav.searches"), { href: "#searches", size: "sm" }) })}</div>`;
    if (watch && LOCKED_STATUSES.has(watch.status)) {
      return html`${pageHead({ title })}<div class="list">${empty({ title: t("editor.locked.title"), text: t("editor.locked.text"), action: button(t("editor.locked.action"), { href: "#searches/new", size: "sm", variant: "primary" }) })}</div>`;
    }
    if (state.connection.status !== "connected") {
      return html`${pageHead({ title })}<div class="list">${empty({ centered: true, iconName: "link", title: t("editor.connectFirst.title"), text: t("editor.connectFirst.text"), action: button(t("onboarding.connect.action"), { href: "#settings/account", variant: "primary" }) })}</div>`;
    }
    const key = id || "new";
    if (!ed || ed.key !== key || ed.saved) init(key);
    return html`${pageHead({ title, sub: watch ? watch.name : t("editor.newSub") })}${form(ed.draft, watch)}`;
  },
  mount(root) {
    const formElement = root.querySelector("#editor-form");
    if (!formElement || !ed) return;
    mountForm(formElement);
  },
  unmount() {
    if (!ed) return;
    ed.pickers && Object.values(ed.pickers).forEach((picker) => picker.destroy());
    ed.map?.destroy();
    ed.pickers = null;
    ed.map = null;
  },
  canLeave: () => !editorDirty(),
  confirmLeave(proceed) {
    confirmSheet({
      title: t("editor.leave.title"),
      text: t("editor.leave.text"),
      confirmLabel: t("editor.leave.confirm"),
      danger: true,
      onConfirm: async () => {
        ed = null;
        proceed();
      },
    });
  },
};

/* ---------- behaviour ---------- */

const withFallback = (items, ids = [], names = []) => {
  const list = [...(items || [])];
  ids.forEach((id, index) => {
    if (id && !list.some((item) => String(item.id) === String(id))) list.push({ id, name: names[index] || id });
  });
  return list;
};

function doctorItems() {
  const doctors = ed.catalog?.doctors || [];
  const chosen = new Set(ed.draft.facility_ids.map(String));
  if (!chosen.size || isRemote(ed.draft.mode) || !doctors.some((doctor) => Array.isArray(doctor.facility_ids) && doctor.facility_ids.length)) return doctors;
  const filtered = doctors.filter((doctor) => doctor.facility_ids?.some((id) => chosen.has(String(id))) || ed.draft.doctor_ids.includes(String(doctor.id)));
  return filtered.length ? filtered : doctors;
}

function mountForm(formElement) {
  const draft = ed.draft;
  const host = (name) => formElement.querySelector(`[data-picker="${name}"]`);
  const common = (name) => ({ inputId: `pick-${name}` });
  ed.pickers = {
    service: mountPicker(host("service"), { ...common("service"), label: t("editor.service"), placeholder: t("editor.servicePlaceholder"), items: withFallback([], [draft.service_id], [draft.service_name]), values: [draft.service_id], onChange: (picker) => {
      const item = picker.selected[0];
      Object.assign(ed.draft, { service_id: item ? String(item.id) : "", service_name: item?.name || "" });
      loadCatalog();
      changed();
    } }),
    city: mountPicker(host("city"), { ...common("city"), label: t("editor.city"), placeholder: t("editor.cityPlaceholder"), items: withFallback([], [draft.city_id], [draft.city_name]), values: [draft.city_id], onChange: (picker) => {
      const item = picker.selected[0];
      Object.assign(ed.draft, { city_id: item ? String(item.id) : "", city_name: item?.name || "", facility_ids: [], facility_names: [] });
      loadCatalog();
      changed();
    } }),
    facilities: mountPicker(host("facilities"), { ...common("facilities"), multiple: true, label: t("editor.facilities"), placeholder: t("editor.facilitiesPlaceholder"), emptyLabel: t("editor.anyFacility"), items: withFallback([], draft.facility_ids, draft.facility_names), values: draft.facility_ids, onChange: (picker) => {
      ed.draft.facility_ids = picker.selected.map((item) => String(item.id));
      ed.draft.facility_names = picker.selected.map((item) => item.name);
      ed.map?.refresh();
      ed.pickers.doctors.setItems(withFallback(doctorItems(), ed.draft.doctor_ids, ed.draft.doctor_names));
      changed();
    } }),
    doctors: mountPicker(host("doctors"), { ...common("doctors"), multiple: true, label: t("editor.doctors"), placeholder: t("editor.doctorsPlaceholder"), emptyLabel: t("editor.anyDoctor"), items: withFallback([], draft.doctor_ids, draft.doctor_names), values: draft.doctor_ids, onChange: (picker) => {
      ed.draft.doctor_ids = picker.selected.map((item) => String(item.id));
      ed.draft.doctor_names = picker.selected.map((item) => item.name);
      changed();
    } }),
  };
  bindGridKeys(formElement.querySelector("[data-coverage]"));

  formElement.addEventListener("change", (event) => {
    const target = event.target;
    if (target.name === "mode") {
      ed.draft.mode = target.value;
      if (isRemote(target.value)) Object.assign(ed.draft, { facility_ids: [], facility_names: [] });
      Object.assign(ed.draft, { service_id: "", service_name: "", doctor_ids: [], doctor_names: [] });
      ed.pickers.service.setItems([], []);
      ed.pickers.doctors.setItems([], []);
      ed.pickers.facilities.setItems([], []);
      syncMode(formElement);
      loadCatalog();
    } else if (target.name === "auto_book") ed.draft.auto_book = target.value === "true";
    else if (target.id === "package-only") {
      ed.draft.package_only = target.checked;
      formElement.querySelector("[data-price-field]").hidden = target.checked;
      if (!target.checked) formElement.querySelector("#max-price").focus();
    } else if (target.id === "min-notice") ed.draft.min_notice_minutes = Number(target.value);
    else if (target.id === "poll") ed.draft.poll_interval_seconds = Number(target.value);
    else if (target.id === "date-from" || target.id === "date-to") {
      updateDates(formElement, target);
    } else if (target.matches("[data-window-start], [data-window-end]")) return;
    else return;
    changed();
  });
  formElement.addEventListener("input", (event) => {
    const target = event.target;
    if (target.id === "watch-name") {
      ed.draft.name = target.value;
      ed.draft.nameTouched = target.value.trim().length > 0;
    } else if (target.id === "max-price") ed.draft.max_price = target.value;
    else if (target.matches("[data-window-start]")) ed.draft.time_windows[Number(target.dataset.windowStart)].start = target.value;
    else if (target.matches("[data-window-end]")) ed.draft.time_windows[Number(target.dataset.windowEnd)].end = target.value === "23:59" ? "24:00" : target.value;
    else return;
    changed({ coverage: false });
  });
  formElement.addEventListener("submit", (event) => {
    event.preventDefault();
    submit(formElement, event.submitter);
  });
  syncMode(formElement);
  syncSummary(formElement);
  loadCatalog({ initial: true });
}

function updateDates(formElement, target) {
  const from = formElement.querySelector("#date-from");
  const to = formElement.querySelector("#date-to");
  ed.draft.date_from = from.value;
  ed.draft.date_to = to.value;
  if (target === from && from.value) {
    to.min = from.value;
    if (!to.value || to.value < from.value) {
      to.value = addDays(from.value, 13) > addDays(ed.today, 89) ? addDays(ed.today, 89) : addDays(from.value, 13);
      ed.draft.date_to = to.value;
    }
  }
  formElement.querySelector("[data-range-chips]").innerHTML = rangeChips(ed.draft).toString();
}

function syncMode(formElement) {
  const remote = isRemote(ed.draft.mode);
  formElement.querySelector("[data-facility-field]").hidden = remote;
  formElement.querySelector("[data-mode-notice]").innerHTML = remote ? notice({ tone: "info", text: t(`editor.remoteNotice.${ed.draft.mode}`) }).toString() : "";
  syncMap(formElement);
}

function syncMap(formElement, { refit = true } = {}) {
  const toggle = formElement.querySelector('[data-action="toggle-map"]');
  const panel = formElement.querySelector("#facility-map");
  if (!toggle || !panel) return;
  const items = (ed.catalog?.facilities || []).filter(hasCoordinates);
  const usable = items.length > 0 && !isRemote(ed.draft.mode);
  let pref = null;
  try { pref = localStorage.getItem(MAP_PREF); } catch { pref = null; }
  const open = usable && (pref ? pref === "open" : window.innerWidth >= 1024);
  toggle.hidden = !usable;
  toggle.setAttribute("aria-expanded", String(open));
  panel.hidden = !open;
  if (!open) {
    ed.map?.destroy();
    ed.map = null;
    return;
  }
  if (!ed.map) {
    ed.map = createFacilityMap(panel, { selected: () => ed.pickers?.facilities.values || [], onToggle: (id) => ed.pickers?.facilities.toggle(id) });
    refit = true;
  }
  if (refit) ed.map.update(items);
}

async function loadCatalog({ initial = false } = {}) {
  const formElement = document.getElementById("editor-form");
  if (!formElement || !ed?.pickers) return;
  const request = (ed.request += 1);
  const draft = ed.draft;
  const params = new URLSearchParams({ mode: draft.mode });
  if (draft.city_id) params.set("city_id", draft.city_id);
  if (draft.service_id) params.set("service_id", draft.service_id);
  const status = formElement.querySelector("[data-catalog-status]");
  status.textContent = t("editor.catalog.loading");
  status.classList.remove("is-error");
  const dependents = ["facilities", "doctors"];
  if (initial) ed.pickers.service.setDisabled(true);
  dependents.forEach((name) => ed.pickers[name].setDisabled(true));
  try {
    const catalog = await api(`/catalogs?${params}`);
    if (!ed?.pickers || request !== ed.request) return;
    ed.catalog = catalog;
    ed.pickers.city.setItems(withFallback(catalog.cities, [draft.city_id], [draft.city_name]), [draft.city_id]);
    const services = catalog.services || [];
    const serviceStillValid = services.some((item) => String(item.id) === draft.service_id);
    ed.pickers.service.setItems(withFallback(services, initial && draft.id ? [draft.service_id] : [], [draft.service_name]), serviceStillValid || (initial && draft.id) ? [draft.service_id] : []);
    if (!ed.pickers.service.value && draft.service_id) Object.assign(draft, { service_id: "", service_name: "" });
    const facilities = catalog.facilities || [];
    ed.pickers.facilities.setItems(withFallback(facilities, draft.facility_ids, draft.facility_names), draft.facility_ids);
    ed.pickers.doctors.setItems(withFallback(doctorItems(), draft.doctor_ids, draft.doctor_names), draft.doctor_ids);
    const ready = draft.city_id && draft.service_id;
    status.textContent = ready
      ? (isRemote(draft.mode) ? "" : t("editor.catalog.facilities", { count: facilities.length }))
      : !draft.service_id && !draft.city_id ? t("editor.catalog.pickBoth") : !draft.service_id ? t("editor.catalog.pickService") : t("editor.catalog.pickCity");
    syncMap(formElement);
    syncSummary(formElement);
  } catch (error) {
    if (!ed?.pickers || request !== ed.request) return;
    ed.catalogError = error.message;
    status.textContent = error.message;
    status.classList.add("is-error");
  } finally {
    if (ed?.pickers && request === ed.request) {
      ed.pickers.service.setDisabled(false);
      dependents.forEach((name) => ed.pickers[name].setDisabled(false));
    }
  }
}

function changed({ coverage: redrawCoverage = true } = {}) {
  const formElement = document.getElementById("editor-form");
  if (!formElement || !ed) return;
  if (redrawCoverage) {
    const container = formElement.querySelector("[data-coverage]");
    const focused = document.activeElement?.closest?.(".coverage-day")?.dataset.day || "";
    container.innerHTML = coverageMarkup(ed.draft).toString();
    if (focused) container.querySelector(`[data-day="${focused}"]`)?.focus({ preventScroll: true });
  }
  const name = formElement.querySelector("#watch-name");
  if (name) name.placeholder = suggestedName(ed.draft);
  if (ed.showErrors) {
    ed.errors = validateDraft(ed.draft, { today: ed.today, minPoll: minPoll() });
    paintErrors(formElement);
  }
  syncSummary(formElement);
}

function syncSummary(formElement) {
  const draft = ed.draft;
  const { searched, excluded } = coverageStats(draft);
  formElement.querySelector("[data-summary]").textContent = sentence(draft);
  const facts = [
    [t("editor.summary.days"), t("coverage.days", { count: searched }) + (excluded ? ` · ${t("coverage.excluded", { count: excluded })}` : "")],
    [t("editor.summary.hours"), windowsLabel(draft.time_windows) || "—"],
    [t("editor.summary.booking"), draft.auto_book ? t("search.autoBookShort") : t("search.monitorShort")],
    [t("editor.summary.price"), draft.package_only ? t("search.packageOnly") : draft.max_price ? t("search.maxPrice", { amount: `${draft.max_price} zł` }) : "—"],
  ];
  formElement.querySelector("[data-summary-facts]").innerHTML = html`${facts.map(([term, value]) => html`<div><dt>${term}</dt><dd>${value}</dd></div>`)}`.toString();
  formElement.querySelector("[data-flow-summary]").textContent = [t("coverage.days", { count: searched }), draft.auto_book ? t("search.autoBookShort") : t("search.monitorShort")].join(" · ");
  const note = formElement.querySelector("[data-more-note]");
  if (note) note.textContent = t("editor.moreNote", { notice: noticeLabel(draft.min_notice_minutes), poll: durationSeconds(draft.poll_interval_seconds) });
}

const ERROR_FOCUS = { service: "#pick-service", city: "#pick-city", dates: "#date-from", windows: "[data-window-start]", price: "#max-price", notice: "#min-notice", poll: "#poll", name: "#watch-name" };

function paintErrors(formElement) {
  for (const slot of formElement.querySelectorAll("[data-error-for]")) {
    const message = ed.errors[slot.dataset.errorFor];
    slot.innerHTML = message ? fieldError(message, `error-${slot.dataset.errorFor}`).toString() : "";
    const control = formElement.querySelector(ERROR_FOCUS[slot.dataset.errorFor]);
    if (control) {
      if (message) {
        control.setAttribute("aria-invalid", "true");
        control.setAttribute("aria-errormessage", `error-${slot.dataset.errorFor}`);
      } else {
        control.removeAttribute("aria-invalid");
        control.removeAttribute("aria-errormessage");
      }
    }
  }
}

async function submit(formElement, submitter) {
  if (formElement.dataset.busy) return;
  ed.showErrors = true;
  ed.errors = validateDraft(ed.draft, { today: ed.today, minPoll: minPoll() });
  paintErrors(formElement);
  const box = formElement.querySelector("[data-form-error]");
  box.textContent = "";
  const keys = Object.keys(ed.errors);
  if (keys.length) {
    const first = keys.sort((a, b) => Object.keys(ERROR_FOCUS).indexOf(a) - Object.keys(ERROR_FOCUS).indexOf(b))[0];
    if (["name", "notice", "poll"].includes(first)) formElement.querySelector(".form-more").open = true;
    const control = formElement.querySelector(ERROR_FOCUS[first]);
    control?.scrollIntoView({ block: "center", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
    control?.focus({ preventScroll: true });
    toast(t("editor.fixErrors", { count: keys.length }), { type: "error", duration: 4000 });
    return;
  }
  formElement.dataset.busy = "true";
  const buttons = [...formElement.querySelectorAll("[data-submit]")];
  buttons.forEach((element) => { element.dataset.busy = "true"; element.disabled = true; });
  try {
    const payload = buildPayload(ed.draft);
    const id = ed.draft.id;
    const result = await api(id ? `/watches/${encodeURIComponent(id)}` : "/watches", { method: id ? "PUT" : "POST", body: payload });
    ed.saved = true;
    await refresh({ quiet: true });
    toast(id ? t("toast.saved") : t("toast.created"));
    location.replace(href("search", { id: result.id || id }));
  } catch (error) {
    box.textContent = error.message;
    if (error.fields?.length) box.textContent += ` (${error.fields.map((field) => field.path).join(", ")})`;
    (submitter || buttons[0])?.focus();
    box.scrollIntoView({ block: "nearest" });
    toast(error.message, { type: "error" });
  } finally {
    delete formElement.dataset.busy;
    buttons.forEach((element) => { delete element.dataset.busy; element.disabled = false; });
  }
}

/* ---------- delegated actions ---------- */

function rerenderWindows(focus = null) {
  const formElement = document.getElementById("editor-form");
  if (!formElement) return;
  formElement.querySelector("[data-windows]").innerHTML = windowsMarkup(ed.draft).toString();
  if (focus) formElement.querySelector(focus)?.focus();
  changed();
}

on({
  "window-day": (target) => {
    const window = ed?.draft.time_windows[Number(target.dataset.window)];
    if (!window) return;
    const day = Number(target.dataset.day);
    window.days = window.days.includes(day) ? window.days.filter((value) => value !== day) : [...window.days, day].sort((a, b) => a - b);
    target.setAttribute("aria-pressed", String(window.days.includes(day)));
    changed();
  },
  "add-window": () => {
    if (!ed || ed.draft.time_windows.length >= MAX_WINDOWS) return;
    const last = ed.draft.time_windows.at(-1);
    ed.draft.time_windows.push({ days: last ? [...last.days] : [0, 1, 2, 3, 4], start: "08:00", end: "12:00" });
    rerenderWindows(`#window-${ed.draft.time_windows.length - 1}-start`);
  },
  "remove-window": (target) => {
    if (!ed || ed.draft.time_windows.length <= 1) return;
    const index = Number(target.dataset.window);
    ed.draft.time_windows.splice(index, 1);
    rerenderWindows(`#window-${Math.max(0, index - 1)}-start`);
  },
  "range-preset": (target) => {
    if (!ed) return;
    const from = ed.draft.date_from && ed.draft.date_from >= ed.today ? ed.draft.date_from : ed.today;
    const limit = addDays(ed.today, 89);
    let to = addDays(from, Number(target.dataset.days) - 1);
    if (to > limit) to = limit;
    Object.assign(ed.draft, { date_from: from, date_to: to });
    const formElement = document.getElementById("editor-form");
    formElement.querySelector("#date-from").value = from;
    const toInput = formElement.querySelector("#date-to");
    toInput.min = from;
    toInput.value = to;
    formElement.querySelector("[data-range-chips]").innerHTML = rangeChips(ed.draft).toString();
    formElement.querySelector(`[data-action="range-preset"][data-days="${target.dataset.days}"]`)?.focus();
    changed();
  },
  "toggle-day": (target) => {
    if (!ed || target.getAttribute("aria-disabled") === "true") return;
    const day = target.dataset.day;
    const excluded = new Set(ed.draft.excluded_dates);
    if (excluded.has(day)) excluded.delete(day);
    else if (excluded.size < 90) excluded.add(day);
    ed.draft.excluded_dates = [...excluded].sort();
    ed.focusDay = day;
    changed();
    const status = document.querySelector("[data-live-region]");
    if (status) status.textContent = excluded.has(day) ? t("coverage.announceExcluded", { day: dayMonth(day) }) : t("coverage.announceIncluded", { day: dayMonth(day) });
  },
  "toggle-map": (target) => {
    const open = target.getAttribute("aria-expanded") !== "true";
    try { localStorage.setItem(MAP_PREF, open ? "open" : "closed"); } catch { /* preference only */ }
    syncMap(document.getElementById("editor-form"));
  },
});

window.addEventListener("beforeunload", (event) => {
  if (state.route.name === "editor" && editorDirty()) {
    event.preventDefault();
    event.returnValue = "";
  }
});
