/* Pure search-rule helpers shared by views and tests. No DOM access. */
import { t } from "../core/i18n.js";
import { addDays, dateRange, daysBetween, durationMinutes, localDay, money, weekdayIndex } from "../core/format.js";

export const WATCH_STATUS = {
  active: { tone: "accent", key: "status.watch.active" },
  paused: { tone: "neutral", key: "status.watch.paused" },
  booked: { tone: "success", key: "status.watch.booked" },
  needs_auth: { tone: "warning", key: "status.watch.needs_auth" },
  error: { tone: "danger", key: "status.watch.error" },
  verification_required: { tone: "warning", key: "status.watch.verification_required" },
  expired: { tone: "neutral", key: "status.watch.expired" },
  archived: { tone: "neutral", key: "status.watch.archived" },
};

export const LOCKED_STATUSES = new Set(["booked", "verification_required", "archived"]);
export const RUNNING_STATUSES = new Set(["active", "paused", "needs_auth", "error", "verification_required"]);
export const ATTENTION_STATUSES = new Set(["needs_auth", "error", "verification_required"]);

export const MODES = ["in_person", "phone", "video"];
export const isRemote = (mode) => mode === "phone" || mode === "video";

export function watchStatus(status) {
  const meta = WATCH_STATUS[status] || { tone: "neutral", key: "" };
  return { tone: meta.tone, label: meta.key ? t(meta.key) : String(status || "") };
}

export function modeLabel(mode) {
  return t(`mode.${MODES.includes(mode) ? mode : "in_person"}`);
}

export function modeIcon(mode) {
  return { phone: "phone", video: "video" }[mode] || "building";
}

/** [0,1,2,3,4] → "Pn–Pt"; all → "Codziennie"; runs of three or more collapse to ranges. */
export function daysLabel(days) {
  const sorted = [...new Set((days || []).map(Number))].filter((day) => day >= 0 && day <= 6).sort((a, b) => a - b);
  if (sorted.length === 7) return t("days.everyday");
  if (!sorted.length) return t("days.none");
  const short = (day) => t(`days.short.${day}`);
  const parts = [];
  let start = 0;
  for (let index = 1; index <= sorted.length; index += 1) {
    if (index < sorted.length && sorted[index] === sorted[index - 1] + 1) continue;
    const run = sorted.slice(start, index);
    if (run.length >= 3) parts.push(`${short(run[0])}–${short(run.at(-1))}`);
    else parts.push(...run.map(short));
    start = index;
  }
  return parts.join(", ");
}

export function windowLabel(window) {
  return `${daysLabel(window.days)} ${window.start}–${window.end}`;
}

export function windowsLabel(windows) {
  return (windows || []).map(windowLabel).join(" · ");
}

export function placeLabel(watch) {
  if (isRemote(watch.mode)) return modeLabel(watch.mode);
  const facilities = watch.facility_names || [];
  if (!facilities.length) return t("search.anyFacility", { city: watch.city_name || "" }).trim();
  if (facilities.length === 1) return facilities[0];
  return t("search.facilityCount", { count: facilities.length, city: watch.city_name || "" });
}

export function doctorLabel(watch) {
  const doctors = watch.doctor_names || [];
  if (!doctors.length) return t("search.anyDoctor");
  if (doctors.length === 1) return doctors[0];
  return t("search.doctorCount", { count: doctors.length });
}

export function priceRule(watch) {
  if (watch.package_only) return t("search.packageOnly");
  return t("search.maxPrice", { amount: money(watch.max_price) || watch.max_price });
}

export function criteriaLine(watch) {
  return [dateRange(watch.date_from, watch.date_to), windowsLabel(watch.time_windows)].filter(Boolean).join(" · ");
}

/** Plain-language summary used by the editor and screen readers. */
export function sentence(draft) {
  const parts = [];
  parts.push(draft.service_name || t("editor.summary.noService"));
  parts.push(isRemote(draft.mode) ? modeLabel(draft.mode).toLocaleLowerCase("pl") : placeLabel(draft));
  if (draft.date_from && draft.date_to) parts.push(dateRange(draft.date_from, draft.date_to));
  if (draft.time_windows?.length) parts.push(windowsLabel(draft.time_windows));
  return parts.filter(Boolean).join(" · ");
}

export function suggestedName(draft) {
  const service = String(draft.service_name || "").replace(/\s*\((DEMO)\)\s*$/i, "").trim();
  const windows = draft.time_windows?.length === 1 ? windowLabel(draft.time_windows[0]) : "";
  const name = [service, windows].filter(Boolean).join(" · ");
  return name.slice(0, 100) || t("editor.defaultName");
}

/** Check rhythm: position between the last check and the next one, 0…1, or null. */
export function checkProgress(watch, now = Date.now()) {
  if (watch.status !== "active" || !watch.last_checked_at || !watch.next_check_at) return null;
  const start = new Date(watch.last_checked_at).getTime();
  const end = new Date(watch.next_check_at).getTime();
  if (!(end > start)) return null;
  return Math.min(1, Math.max(0, (now - start) / (end - start)));
}

export function defaultDraft({ today = localDay(), canBook = true, minPoll = 120, defaultPoll = 300 } = {}) {
  return {
    id: null, name: "", nameTouched: false,
    mode: "in_person", service_id: "", service_name: "", city_id: "", city_name: "",
    facility_ids: [], facility_names: [], doctor_ids: [], doctor_names: [],
    date_from: today, date_to: addDays(today, 13),
    time_windows: [{ days: [0, 1, 2, 3, 4], start: "16:00", end: "20:00" }],
    excluded_dates: [],
    auto_book: Boolean(canBook), package_only: true, max_price: "",
    min_notice_minutes: 120,
    poll_interval_seconds: Math.max(minPoll, defaultPoll),
  };
}

export function draftFromWatch(watch) {
  return {
    ...defaultDraft(),
    ...structuredClone({
      id: watch.id, name: watch.name, mode: watch.mode, service_id: String(watch.service_id), service_name: watch.service_name,
      city_id: String(watch.city_id), city_name: watch.city_name,
      facility_ids: (watch.facility_ids || []).map(String), facility_names: watch.facility_names || [],
      doctor_ids: (watch.doctor_ids || []).map(String), doctor_names: watch.doctor_names || [],
      date_from: watch.date_from, date_to: watch.date_to, time_windows: watch.time_windows || [],
      excluded_dates: watch.excluded_dates || [], auto_book: Boolean(watch.auto_book), package_only: Boolean(watch.package_only),
      max_price: watch.package_only ? "" : String(watch.max_price ?? ""), min_notice_minutes: watch.min_notice_minutes,
      poll_interval_seconds: watch.poll_interval_seconds,
    }),
    nameTouched: true,
  };
}

const TIME = /^(?:[01]\d|2[0-3]):[0-5]\d$|^24:00$/;

/** Field-keyed messages; empty object when the draft can be sent. Mirrors server rules. */
export function validateDraft(draft, { today = localDay(), minPoll = 120 } = {}) {
  const errors = {};
  if (!draft.service_id) errors.service = t("editor.errors.service");
  if (!draft.city_id) errors.city = t("editor.errors.city");
  if (!draft.date_from || !draft.date_to) errors.dates = t("editor.errors.dates");
  else if (draft.date_to < draft.date_from) errors.dates = t("editor.errors.dateOrder");
  else if (draft.date_to > addDays(today, 89) || daysBetween(draft.date_from, draft.date_to) > 89) errors.dates = t("editor.errors.dateLimit");
  else if (draft.date_to < today) errors.dates = t("editor.errors.datePast");
  if (!draft.time_windows.length) errors.windows = t("editor.errors.noWindow");
  else if (draft.time_windows.some((window) => !window.days.length)) errors.windows = t("editor.errors.windowDays");
  else if (draft.time_windows.some((window) => !TIME.test(window.start) || !TIME.test(window.end) || window.start >= window.end)) errors.windows = t("editor.errors.windowTime");
  if (!draft.package_only) {
    const price = Number(String(draft.max_price).replace(",", "."));
    if (!Number.isFinite(price) || price <= 0 || price > 10000) errors.price = t("editor.errors.price");
  }
  const notice = Number(draft.min_notice_minutes);
  if (!Number.isInteger(notice) || notice < 15 || notice > 43200) errors.notice = t("editor.errors.notice");
  const poll = Number(draft.poll_interval_seconds);
  if (!Number.isInteger(poll) || poll < minPoll || poll > 86400) errors.poll = t("editor.errors.poll", { seconds: minPoll });
  const name = (draft.nameTouched ? draft.name : "").trim();
  if (draft.nameTouched && name && name.length < 2) errors.name = t("editor.errors.name");
  return errors;
}

export function buildPayload(draft) {
  const remote = isRemote(draft.mode);
  const name = (draft.nameTouched && draft.name.trim()) || suggestedName(draft);
  const inRange = (day) => day >= draft.date_from && day <= draft.date_to;
  return {
    name: name.slice(0, 100),
    service_id: String(draft.service_id), service_name: draft.service_name,
    city_id: String(draft.city_id), city_name: draft.city_name,
    facility_ids: remote ? [] : draft.facility_ids.map(String), facility_names: remote ? [] : draft.facility_names,
    doctor_ids: draft.doctor_ids.map(String), doctor_names: draft.doctor_names,
    mode: draft.mode,
    date_from: draft.date_from, date_to: draft.date_to,
    time_windows: draft.time_windows.map((window) => ({ days: [...new Set(window.days)].sort((a, b) => a - b), start: window.start, end: window.end })),
    excluded_dates: [...new Set(draft.excluded_dates)].filter(inRange).sort(),
    auto_book: Boolean(draft.auto_book),
    package_only: Boolean(draft.package_only),
    max_price: draft.package_only ? "0.00" : Number(String(draft.max_price).replace(",", ".")).toFixed(2),
    min_notice_minutes: Number(draft.min_notice_minutes),
    poll_interval_seconds: Number(draft.poll_interval_seconds),
  };
}

/** Days drawn by the coverage calendar: whole weeks from the Monday before date_from. */
export function coverage(draft, today = localDay()) {
  if (!draft.date_from || !draft.date_to || draft.date_to < draft.date_from) return [];
  const active = new Set(draft.time_windows.flatMap((window) => window.days));
  const excluded = new Set(draft.excluded_dates);
  const first = addDays(draft.date_from, -weekdayIndex(draft.date_from));
  const span = daysBetween(first, draft.date_to);
  const total = Math.min(98, Math.ceil((span + 1) / 7) * 7);
  const days = [];
  for (let offset = 0; offset < total; offset += 1) {
    const day = addDays(first, offset);
    const inRange = day >= draft.date_from && day <= draft.date_to;
    const weekday = weekdayIndex(day);
    days.push({
      day, weekday, inRange, past: day < today,
      searched: inRange && active.has(weekday) && !excluded.has(day),
      excluded: inRange && excluded.has(day),
      idle: inRange && !active.has(weekday),
    });
  }
  return days;
}

export function searchedDayCount(draft, today = localDay()) {
  return coverage(draft, today).filter((day) => day.searched && !day.past).length;
}

export const NOTICE_PRESETS = [60, 120, 240, 720, 1440, 2880];
export const POLL_PRESETS = [120, 300, 600, 900, 1800, 3600];

export function noticeLabel(minutes) {
  return durationMinutes(minutes);
}
