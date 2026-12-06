/* Date, time and money formatting. All appointment times are shown in Europe/Warsaw. */
import { intlLocale, t } from "./i18n.js";

export const TIME_ZONE = "Europe/Warsaw";

const cache = new Map();
function formatter(options) {
  const key = JSON.stringify(options) + intlLocale();
  if (!cache.has(key)) cache.set(key, new Intl.DateTimeFormat(intlLocale(), { timeZone: TIME_ZONE, ...options }));
  return cache.get(key);
}

export function toDate(value) {
  if (!value) return null;
  if (value instanceof Date) return value;
  const date = new Date(/^\d{4}-\d{2}-\d{2}$/.test(value) ? `${value}T12:00:00Z` : value);
  return Number.isNaN(date.getTime()) ? null : date;
}

/** Calendar date (YYYY-MM-DD) in Warsaw for an instant or a plain date. */
export function localDay(value = new Date()) {
  const date = toDate(value);
  if (!date) return "";
  const parts = formatter({ year: "numeric", month: "2-digit", day: "2-digit" }).formatToParts(date);
  const get = (type) => parts.find((part) => part.type === type).value;
  return `${get("year")}-${get("month")}-${get("day")}`;
}

export function addDays(day, offset) {
  const date = new Date(`${day}T12:00:00Z`);
  date.setUTCDate(date.getUTCDate() + offset);
  return date.toISOString().slice(0, 10);
}

export function daysBetween(from, to) {
  return Math.round((new Date(`${to}T12:00:00Z`) - new Date(`${from}T12:00:00Z`)) / 86400000);
}

/** Monday = 0 … Sunday = 6, matching the backend's time window days. */
export function weekdayIndex(day) {
  return (new Date(`${day}T12:00:00Z`).getUTCDay() + 6) % 7;
}

export function time(value) {
  const date = toDate(value);
  return date ? formatter({ hour: "2-digit", minute: "2-digit" }).format(date) : "—";
}

export function dayMonth(value) {
  const date = toDate(value);
  return date ? formatter({ day: "numeric", month: "short" }).format(date).replace(/\.$/, "") : "—";
}

export function longDate(value) {
  const date = toDate(value);
  return date ? formatter({ weekday: "long", day: "numeric", month: "long" }).format(date) : "—";
}

export function longDateYear(value) {
  const date = toDate(value);
  return date ? formatter({ weekday: "long", day: "numeric", month: "long", year: "numeric" }).format(date) : "—";
}

export function dateTime(value) {
  const date = toDate(value);
  return date ? formatter({ day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }).format(date) : "—";
}

export function weekdayShort(value) {
  const date = toDate(value);
  return date ? formatter({ weekday: "short" }).format(date).replace(/\.$/, "") : "";
}

export function monthShort(value) {
  const date = toDate(value);
  return date ? formatter({ month: "short" }).format(date).replace(/\.$/, "") : "";
}

export function monthLong(value) {
  const date = toDate(value);
  return date ? formatter({ month: "long", year: "numeric" }).format(date) : "";
}

export function dayNumber(value) {
  const date = toDate(value);
  return date ? formatter({ day: "numeric" }).format(date) : "";
}

/** "6–20 gru" or "28 gru – 15 sty". */
export function dateRange(from, to) {
  const start = toDate(from);
  const end = toDate(to);
  if (!start || !end) return "—";
  if (localDay(start) === localDay(end)) return dayMonth(start);
  if (monthShort(start) === monthShort(end)) return `${dayNumber(start)}–${dayMonth(end)}`;
  return `${dayMonth(start)} – ${dayMonth(end)}`;
}

/** Relative day label for agenda groups: Dziś, Jutro, Wczoraj or a long date. */
export function dayLabel(value, now = new Date()) {
  const day = localDay(value);
  const today = localDay(now);
  const diff = daysBetween(today, day);
  if (diff === 0) return t("time.today");
  if (diff === 1) return t("time.tomorrow");
  if (diff === -1) return t("time.yesterday");
  return longDate(value);
}

export function relativePast(value, now = Date.now()) {
  const date = toDate(value);
  if (!date) return t("time.never");
  const seconds = Math.max(0, Math.floor((now - date.getTime()) / 1000));
  if (seconds < 60) return t("time.justNow");
  if (seconds < 3600) return t("time.minutesAgo", { count: Math.floor(seconds / 60) });
  if (seconds < 86400) return t("time.hoursAgo", { count: Math.floor(seconds / 3600) });
  return dateTime(date);
}

/** "za 4 min", "za 2 godz.", or a date — for future instants. */
export function relativeFuture(value, now = Date.now()) {
  const date = toDate(value);
  if (!date) return "";
  const seconds = Math.floor((date.getTime() - now) / 1000);
  if (seconds <= 30) return t("time.now");
  if (seconds < 3600) return t("time.inMinutes", { count: Math.max(1, Math.round(seconds / 60)) });
  if (seconds < 86400) return t("time.inHours", { count: Math.round(seconds / 3600) });
  const days = daysBetween(localDay(new Date(now)), localDay(date));
  return t("time.inDays", { count: days });
}

export function money(amount, currency = "PLN") {
  if (amount === null || amount === undefined || amount === "") return null;
  const value = Number(amount);
  if (!Number.isFinite(value)) return null;
  return new Intl.NumberFormat(intlLocale(), { style: "currency", currency: currency || "PLN", minimumFractionDigits: 2 }).format(value);
}

export function priceLabel(item) {
  if (item.price === null || item.price === undefined) return t("price.unknown");
  if (Number(item.price) === 0) return t("price.included");
  return money(item.price, item.currency);
}

export function durationMinutes(minutes) {
  const value = Number(minutes);
  if (value % 1440 === 0) return t("duration.days", { count: value / 1440 });
  if (value % 60 === 0) return t("duration.hours", { count: value / 60 });
  return t("duration.minutes", { count: value });
}

export function durationSeconds(seconds) {
  const value = Number(seconds);
  if (value % 3600 === 0) return t("duration.hours", { count: value / 3600 });
  if (value % 60 === 0) return t("duration.minutes", { count: value / 60 });
  return t("duration.seconds", { count: value });
}
