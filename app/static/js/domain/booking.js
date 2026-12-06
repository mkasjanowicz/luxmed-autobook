/* Pure booking helpers and the attention model shared by the overview, the badge and tests. */
import { t } from "../core/i18n.js";
import { time as clock } from "../core/format.js";
import { isRemote, modeLabel } from "./watch.js";

export const BOOKING_STATUS = {
  confirmed: { tone: "success", key: "status.booking.confirmed" },
  uncertain: { tone: "warning", key: "status.booking.uncertain" },
  pending: { tone: "accent", key: "status.booking.pending" },
  failed: { tone: "danger", key: "status.booking.failed" },
  not_booked: { tone: "neutral", key: "status.booking.not_booked" },
};

export function bookingStatus(status) {
  const meta = BOOKING_STATUS[status] || { tone: "neutral", key: "" };
  return { tone: meta.tone, label: meta.key ? t(meta.key) : String(status || "") };
}

export function bookingPlace(booking) {
  return isRemote(booking.mode) ? modeLabel(booking.mode) : booking.facility_name || t("booking.facilityUnknown");
}

export function isUpcoming(booking, now = Date.now()) {
  return booking.status === "confirmed" && booking.starts_at && new Date(booking.starts_at).getTime() > now;
}

export function groupBookings(bookings, now = Date.now()) {
  const groups = { attention: [], upcoming: [], past: [], other: [] };
  for (const booking of bookings) {
    if (booking.status === "uncertain" || booking.status === "pending") groups.attention.push(booking);
    else if (booking.status === "confirmed") (isUpcoming(booking, now) ? groups.upcoming : groups.past).push(booking);
    else groups.other.push(booking);
  }
  const by = (direction) => (a, b) => direction * (new Date(a.starts_at) - new Date(b.starts_at));
  groups.upcoming.sort(by(1));
  groups.past.sort(by(-1));
  groups.attention.sort(by(1));
  groups.other.sort((a, b) => new Date(b.created_at) - new Date(a.created_at));
  return groups;
}

/** Only booking-related events, failures and warnings count as "problems" in history filters. */
export const BOOKING_EVENT_KINDS = new Set(["booked", "booking_failed", "booking_uncertain", "manual_resolution", "candidate_skipped", "recovery"]);

export function eventMatches(event, filter) {
  if (filter === "bookings") return BOOKING_EVENT_KINDS.has(event.kind);
  if (filter === "problems") return event.level === "warning" || event.level === "error";
  return true;
}

/**
 * Things the owner must act on, most severe first. Each item:
 * { id, tone, title, text, action: { label, href? , action? , id? } }.
 */
export function attentionItems({ connection = {}, watches = [], bookings = [], dashboard = null, setupComplete = true } = {}, now = Date.now()) {
  const items = [];
  const status = connection.status || "disconnected";
  if (status === "needs_auth") {
    items.push({ id: "connection", tone: "warning", title: t("attention.needsAuth.title"), text: connection.last_error || t("attention.needsAuth.text"), action: { label: t("attention.needsAuth.action"), href: "#settings/account" } });
  } else if (status === "error") {
    items.push({ id: "connection", tone: "danger", title: t("attention.connectionError.title"), text: connection.last_error || t("attention.connectionError.text"), action: { label: t("attention.connectionError.action"), href: "#settings/account" } });
  } else if (status === "disconnected" && setupComplete && watches.some((watch) => watch.status === "needs_auth")) {
    items.push({ id: "connection", tone: "warning", title: t("attention.disconnected.title"), text: t("attention.disconnected.text"), action: { label: t("attention.disconnected.action"), href: "#settings/account" } });
  }
  for (const booking of bookings.filter((item) => item.status === "uncertain")) {
    items.push({
      id: `booking-${booking.id}`, tone: "warning", title: t("attention.uncertain.title"),
      text: t("attention.uncertain.text", { service: booking.service_name || booking.watch_name || "", time: booking.starts_at ? clock(booking.starts_at) : "" }),
      action: { label: t("attention.uncertain.action"), href: `#bookings/${encodeURIComponent(booking.id)}` },
    });
  }
  if (status === "connected" && connection.can_book === false && watches.some((watch) => watch.status === "active" && watch.auto_book)) {
    items.push({ id: "can-book", tone: "warning", title: t("attention.canBook.title"), text: t("attention.canBook.text"), action: { label: t("attention.canBook.action"), href: "#settings/account" } });
  }
  for (const watch of watches.filter((item) => item.status === "error")) {
    items.push({ id: `watch-${watch.id}`, tone: "danger", title: t("attention.watchError.title", { name: watch.name }), text: watch.last_error || t("attention.watchError.text"), action: { label: t("attention.watchError.action"), href: `#searches/${encodeURIComponent(watch.id)}` } });
  }
  for (const watch of watches.filter((item) => item.account_mismatch && item.status !== "archived" && !["booked", "expired"].includes(item.status))) {
    if (items.some((item) => item.id === `watch-${watch.id}`)) continue;
    items.push({ id: `mismatch-${watch.id}`, tone: "warning", title: t("attention.mismatch.title", { name: watch.name }), text: t("attention.mismatch.text"), action: { label: t("attention.mismatch.action"), href: `#searches/${encodeURIComponent(watch.id)}` } });
  }
  const worker = dashboard?.worker;
  if (worker?.cooldown_until && new Date(worker.cooldown_until).getTime() > now) {
    items.push({ id: "cooldown", tone: "info", title: t("attention.cooldown.title"), text: t("attention.cooldown.text", { time: clock(worker.cooldown_until) }) });
  }
  if (dashboard && worker && !worker.running && status === "connected") {
    items.push({ id: "worker", tone: "warning", title: t("attention.worker.title"), text: t("attention.worker.text") });
  }
  return items;
}

/** Count for the app badge and tab dot: only items that need a decision, not informational ones. */
export function actionableCount(items) {
  return items.filter((item) => item.tone !== "info").length;
}
