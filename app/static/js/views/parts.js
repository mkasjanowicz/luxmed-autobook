/* Row builders shared by several screens. */
import { html } from "../core/html.js";
import { t } from "../core/i18n.js";
import { dayLabel, relativeFuture, relativePast, time } from "../core/format.js";
import { findWatch } from "../core/store.js";
import { href } from "../core/router.js";
import { icon } from "../ui/icons.js";
import { iconButton, leaf, status } from "../ui/components.js";
import { checkProgress, criteriaLine, modeIcon, placeLabel, watchStatus } from "../domain/watch.js";
import { bookingPlace, bookingStatus } from "../domain/booking.js";

export function rhythm(watch, { mini = false } = {}) {
  const progress = checkProgress(watch);
  if (progress === null) return "";
  return html`<div class="rhythm${mini ? " rhythm-mini" : ""}" aria-hidden="true"><div class="rhythm-track" data-progress="${progress.toFixed(3)}"><span class="rhythm-fill"></span><span class="rhythm-now"></span></div></div>`;
}

/** Human description of the check rhythm: [primary, secondary]. */
export function checkText(watch, now = Date.now()) {
  const last = watch.last_checked_at ? t("check.last", { when: relativePast(watch.last_checked_at, now) }) : t("check.never");
  if (watch.check_queued) return [t("check.queued"), last];
  if (watch.status === "active") {
    const next = watch.next_check_at ? new Date(watch.next_check_at).getTime() : null;
    if (!next || next <= now + 30000) return [t("check.dueNow"), last];
    return [t("check.next", { when: relativeFuture(watch.next_check_at, now), time: time(watch.next_check_at) }), last];
  }
  if (watch.status === "booked") return [t("check.finished"), last];
  if (watch.status === "expired") return [t("check.expired"), last];
  if (watch.status === "archived") return [t("check.archived"), last];
  return [t("check.stopped"), last];
}

export function matchesText(watch) {
  if (watch.status === "booked" || watch.status === "archived") return "";
  if (!watch.match_count) return t("search.noMatches");
  return t("search.matches", { count: watch.match_count });
}

export function searchRow(watch, { compact = false } = {}) {
  const meta = watchStatus(watch.status);
  const [primary, secondary] = checkText(watch);
  const canPause = watch.status === "active";
  const canResume = ["paused", "error", "needs_auth"].includes(watch.status);
  const matches = matchesText(watch);
  const link = href("search", { id: watch.id });
  return html`<div class="search-row${compact ? " is-compact" : ""}${watch.status === "active" ? "" : " is-idle"}" data-watch-id="${watch.id}">
    <span class="row-lead" aria-hidden="true">${icon(modeIcon(watch.mode))}</span>
    <div class="search-main">
      <a class="search-name stretched" href="${link}">${watch.name}</a>
      <p class="row-meta">${watch.service_name}<span class="dot-sep"></span>${placeLabel(watch)}</p>
      ${compact ? "" : html`<p class="row-meta subtle">${criteriaLine(watch)}</p>`}
    </div>
    <div class="search-state">
      ${status(meta.tone, meta.label, { live: watch.status === "active" })}
      <span class="row-meta subtle">${watch.auto_book ? t("search.autoBookShort") : t("search.monitorShort")}</span>
    </div>
    <div class="search-check">
      <span class="row-meta subtle">${secondary}</span>
      ${rhythm(watch, { mini: true })}
      <span class="row-meta check-next">${primary}</span>
    </div>
    <div class="search-matches">${matches ? html`<a class="matches-link${watch.match_count ? " has-matches" : ""}" href="${link}#results">${matches}</a>` : ""}</div>
    <div class="search-actions">
      ${canPause ? iconButton("pause", t("actions.pause"), { action: "pause-watch", data: { id: watch.id }, className: "compact" }) : ""}
      ${canResume && !watch.account_mismatch ? iconButton("play", t("actions.resume"), { action: "resume-watch", data: { id: watch.id }, className: "compact" }) : ""}
      ${iconButton("more", t("actions.moreFor", { name: watch.name }), { action: "watch-menu", data: { id: watch.id }, className: "compact", attrs: html`aria-haspopup="menu" aria-expanded="false"` })}
    </div>
  </div>`;
}

export function bookingRow(booking, { showStatus = true } = {}) {
  const meta = bookingStatus(booking.status);
  const confirmed = booking.status === "confirmed";
  const past = booking.starts_at && new Date(booking.starts_at) < new Date();
  return html`<a class="row" href="${href("booking", { id: booking.id })}">
    ${leaf(booking.starts_at, { tone: confirmed && !past ? "success" : booking.status === "uncertain" ? "warning" : "", muted: past || !confirmed })}
    <span class="row-main">
      <span class="row-title">${booking.service_name || booking.watch_name}</span>
      <span class="row-meta"><time datetime="${booking.starts_at || ""}">${booking.starts_at ? `${dayLabel(booking.starts_at)}, ${time(booking.starts_at)}` : "—"}</time><span class="dot-sep"></span>${booking.doctor_name || t("booking.doctorUnknown")}</span>
      <span class="row-meta subtle">${bookingPlace(booking)}</span>
    </span>
    <span class="row-trail">${showStatus && !confirmed ? status(meta.tone, meta.label) : ""}${icon("chevronRight")}</span>
  </a>`;
}

const EVENT_ICON = { success: "check", warning: "alert", error: "alert", info: "clock" };
const OUTCOME_KINDS = new Set(["booked", "connection"]);
const SCAN_COUNTS = /Pasujące: (\d+); nowe: (\d+)/;

/** Counts parsed from a scan event: { matches, fresh }, or null for other events. */
export function scanCounts(event) {
  const found = event.kind === "scan" && SCAN_COUNTS.exec(event.message || "");
  return found ? { matches: Number(found[1]), fresh: Number(found[2]) } : null;
}

function eventText(event) {
  const counts = scanCounts(event);
  if (!counts) return event.message;
  if (counts.fresh) return t("activity.scanNew", { count: counts.fresh });
  return counts.matches ? t("activity.scanSame", { count: counts.matches }) : t("activity.scanNone");
}

/** Teal stays reserved for real outcomes; routine successes read as neutral. */
function eventTone(event) {
  if (event.level === "success" && !OUTCOME_KINDS.has(event.kind)) return "info";
  return event.level;
}

export function eventRow(event, { withDay = false, showWatch = true } = {}) {
  const watch = showWatch && event.watch_id ? findWatch(event.watch_id) : null;
  const tone = eventTone(event);
  const glyph = event.kind === "scan" ? "search" : EVENT_ICON[tone] || "clock";
  return html`<li class="event tone-${tone}">
    <span class="event-icon" aria-hidden="true">${icon(glyph)}</span>
    <div class="event-body">
      <p class="event-text">${eventText(event)}</p>
      <p class="row-meta subtle"><time datetime="${event.created_at}">${withDay ? `${dayLabel(event.created_at)}, ` : ""}${time(event.created_at)}</time>${watch ? html`<span class="dot-sep"></span><a href="${href("search", { id: watch.id })}">${watch.name}</a>` : ""}</p>
    </div>
  </li>`;
}
