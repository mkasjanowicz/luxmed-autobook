/* Search detail: state and check rhythm, results, criteria, related visits and history. */
import { html } from "../core/html.js";
import { t } from "../core/i18n.js";
import { api } from "../core/api.js";
import { dateRange, dateTime, dayLabel, dayMonth, durationSeconds, localDay, priceLabel, time } from "../core/format.js";
import { findWatch, state } from "../core/store.js";
import { href } from "../core/router.js";
import { on, refresh, rerender } from "../core/app.js";
import { icon } from "../ui/icons.js";
import { button, empty, iconButton, kv, notice, pageHead, sectionHead, status } from "../ui/components.js";
import { confirmSheet, toast } from "../ui/overlays.js";
import { daysLabel, doctorLabel, isRemote, LOCKED_STATUSES, modeLabel, noticeLabel, priceRule, watchStatus } from "../domain/watch.js";
import { bookingRow, checkText, eventRow, rhythm } from "./parts.js";

const SLOT_MAX_AGE = 15 * 60 * 1000;

export async function loadSlots(id, { force = false } = {}) {
  const watch = findWatch(id);
  const entry = state.slots[id];
  if (!watch) return;
  if (!force && entry && (entry.status === "loading" || entry.checkedAt === watch.last_checked_at)) return;
  state.slots[id] = { ...(entry || {}), status: entry?.items ? "refreshing" : "loading", checkedAt: watch.last_checked_at };
  try {
    const items = await api(`/watches/${encodeURIComponent(id)}/slots`, { quiet: true });
    state.slots[id] = { status: "ready", items, checkedAt: watch.last_checked_at };
  } catch (error) {
    state.slots[id] = { status: "error", items: entry?.items || null, error: error.message, checkedAt: null };
  }
  if (state.route.name === "search" && state.route.params.id === id) rerender({ soft: true });
}

function canBookManually(watch, slot) {
  return !watch.auto_book && slot.available && ["active", "paused"].includes(watch.status) && !watch.account_mismatch
    && state.connection.status === "connected" && state.connection.can_book !== false
    && Date.now() - new Date(slot.last_seen_at).getTime() < SLOT_MAX_AGE;
}

function stateBlock(watch) {
  const meta = watchStatus(watch.status);
  const [primary, secondary] = checkText(watch);
  const booking = state.bookings.find((item) => item.watch_id === watch.id && ["uncertain", "pending"].includes(item.status));
  const notes = [];
  if (watch.status === "verification_required" && booking) {
    notes.push(notice({ tone: "warning", title: t("search.verifyTitle"), text: t("search.verifyText"), actions: button(t("search.verifyAction"), { href: href("booking", { id: booking.id }), size: "sm" }) }));
  }
  if (watch.status === "booked") {
    const done = state.bookings.find((item) => item.watch_id === watch.id && item.status === "confirmed");
    notes.push(notice({ tone: "success", title: t("search.bookedTitle"), text: done ? t("search.bookedText", { when: `${dayLabel(done.starts_at)}, ${time(done.starts_at)}` }) : "", actions: done ? button(t("search.openVisit"), { href: href("booking", { id: done.id }), size: "sm" }) : null }));
  }
  if (watch.account_mismatch && !LOCKED_STATUSES.has(watch.status)) notes.push(notice({ tone: "warning", title: t("search.mismatchTitle"), text: t("search.mismatchText") }));
  if (watch.last_error && watch.status !== "booked") notes.push(notice({ tone: watch.status === "error" ? "danger" : "warning", title: t("search.lastError"), text: watch.last_error }));
  if (watch.status === "needs_auth") notes.push(notice({ tone: "warning", title: t("search.needsAuthTitle"), text: t("search.needsAuthText"), actions: button(t("attention.needsAuth.action"), { href: "#settings/account", size: "sm" }) }));
  if (watch.status === "expired") notes.push(notice({ tone: "info", title: t("search.expiredTitle"), text: t("search.expiredText"), actions: button(t("search.changeDates"), { href: href("editSearch", { id: watch.id }), size: "sm" }) }));
  return html`<section class="section" aria-labelledby="state-title">
    <h2 class="sr-only" id="state-title">${t("search.state")}</h2>
    <div class="list state-panel">
      <div class="state-line">
        ${status(meta.tone, meta.label, { live: watch.status === "active" })}
        <span class="row-meta">${watch.auto_book ? t("search.autoBookLong") : t("search.monitorLong")}</span>
      </div>
      ${watch.status === "active" ? html`<div class="state-rhythm">
        <div class="rhythm-labels"><span>${secondary}</span><span>${primary}</span></div>
        ${rhythm(watch)}
      </div>` : html`<p class="row-meta">${primary}<span class="dot-sep"></span>${secondary}</p>`}
      <p class="row-meta state-facts">${t("search.matching", { count: watch.match_count || 0 })}<span class="dot-sep"></span>${Number(watch.poll_interval_seconds) === 3600 ? t("search.everyHour") : t("search.every", { interval: durationSeconds(watch.poll_interval_seconds) })}</p>
    </div>
    ${notes.length ? html`<div class="attention-list">${notes}</div>` : ""}
  </section>`;
}

const VISIBLE_DAYS = 4;
const expandedSlots = new Set();

function slotRow(watch, slot) {
  const bookable = canBookManually(watch, slot);
  const place = isRemote(slot.mode) ? modeLabel(slot.mode) : slot.facility_name || modeLabel(slot.mode);
  return html`<li class="slot${slot.available ? "" : " is-gone"}">
    <span class="slot-time num">${time(slot.starts_at)}</span>
    <div class="slot-main">
      <p class="row-title">${slot.doctor_name || slot.service_name || watch.service_name}</p>
      <p class="row-meta">${place}<span class="dot-sep"></span>${priceLabel(slot)}</p>
      ${slot.rejection_reason ? html`<p class="row-meta subtle">${slot.rejection_reason}</p>` : ""}
    </div>
    <div class="slot-trail">${bookable
      ? button(t("search.bookSlot"), { action: "book-slot", size: "sm", data: { watch: watch.id, slot: slot.id }, attrs: html`aria-label="${t("search.bookSlotLabel", { time: `${dayMonth(slot.starts_at)} ${time(slot.starts_at)}` })}"` })
      : html`<span class="row-meta subtle">${slot.available ? t("search.seen", { when: time(slot.last_seen_at) }) : t("search.gone")}</span>`}</div>
  </li>`;
}

function groupByDay(slots) {
  const groups = new Map();
  for (const slot of slots) {
    const day = localDay(slot.starts_at);
    if (!groups.has(day)) groups.set(day, []);
    groups.get(day).push(slot);
  }
  return [...groups.entries()];
}

function results(watch) {
  const entry = state.slots[watch.id];
  const items = entry?.items || [];
  const available = items.filter((slot) => slot.available);
  const gone = items.filter((slot) => !slot.available);
  let body;
  if (!entry || entry.status === "loading") body = html`<div class="list"><div class="loading-line" role="status"><span class="spinner"></span>${t("search.loadingSlots")}</div></div>`;
  else if (entry.status === "error" && !items.length) body = html`<div class="list">${empty({ title: t("search.slotsError"), text: entry.error, action: button(t("common.retry"), { action: "reload-slots", data: { id: watch.id }, size: "sm" }) })}</div>`;
  else if (!available.length) {
    const text = watch.status === "active" ? t("search.noSlots.active") : t("search.noSlots.idle");
    body = html`<div class="list">${empty({ title: t("search.noSlots.title"), text })}</div>`;
  } else {
    const days = groupByDay(available);
    const shown = expandedSlots.has(watch.id) ? days : days.slice(0, VISIBLE_DAYS);
    const hidden = days.slice(shown.length);
    const hiddenCount = hidden.reduce((sum, [, slots]) => sum + slots.length, 0);
    body = html`<div class="slot-days">${shown.map(([day, slots]) => html`<div class="slot-day">
      <h3 class="slot-day-title">${dayLabel(day)}<span class="row-meta subtle">${t("search.slotCount", { count: slots.length })}</span></h3>
      <ul class="list slots">${slots.map((slot) => slotRow(watch, slot))}</ul>
    </div>`)}</div>
    ${hidden.length ? html`<p class="more-line">${button(t("search.moreDays", { count: hidden.length, slots: hiddenCount }), { action: "expand-slots", data: { id: watch.id }, size: "sm", iconName: "chevronDown" })}</p>` : ""}`;
  }
  const hint = available.length && !LOCKED_STATUSES.has(watch.status)
    ? (watch.auto_book ? t("search.autoHint") : state.connection.can_book === false ? t("search.cannotBookHint") : t("search.manualHint"))
    : "";
  return html`<section class="section" id="results" aria-labelledby="results-title" tabindex="-1">
    ${sectionHead(t("search.results"), { id: "results-title", note: entry?.status === "refreshing" ? t("common.refreshing") : "" })}
    ${hint ? html`<p class="section-hint">${hint}</p>` : ""}
    ${body}
    ${gone.length ? html`<details class="disclosure gone-slots"><summary>${icon("chevronRight")}<span>${t("search.goneSlots", { count: gone.length })}</span></summary><ul class="list slots">${gone.slice(0, 40).map((slot) => html`${slotRow(watch, slot)}`)}</ul></details>` : ""}
  </section>`;
}

function criteria(watch) {
  const remote = isRemote(watch.mode);
  const facilities = watch.facility_names || [];
  const doctors = watch.doctor_names || [];
  const list = (items) => html`<ul class="plain-list">${items.map((item) => html`<li>${item}</li>`)}</ul>`;
  return html`<section class="section" aria-labelledby="criteria-title">
    ${sectionHead(t("search.criteria"), { id: "criteria-title" })}
    <div class="list list-pad">${kv([
      [t("criteria.service"), watch.service_name],
      [t("criteria.mode"), modeLabel(watch.mode)],
      [t("criteria.city"), watch.city_name],
      !remote && [t("criteria.facilities"), facilities.length ? list(facilities) : t("search.anyFacilityShort")],
      [t("criteria.doctors"), doctors.length > 1 ? list(doctors) : doctorLabel(watch)],
      [t("criteria.dates"), dateRange(watch.date_from, watch.date_to)],
      [t("criteria.hours"), list((watch.time_windows || []).map((window) => `${daysLabel(window.days)}, ${window.start}–${window.end}`))],
      watch.excluded_dates?.length && [t("criteria.excluded"), watch.excluded_dates.map(dayMonth).join(", ")],
      [t("criteria.notice"), t("criteria.noticeValue", { duration: noticeLabel(watch.min_notice_minutes) })],
      [t("criteria.price"), priceRule(watch)],
      [t("criteria.booking"), watch.auto_book ? t("search.autoBookShort") : t("search.monitorShort")],
      [t("criteria.created"), dateTime(watch.created_at)],
    ])}</div>
  </section>`;
}

function related(watch) {
  const bookings = state.bookings.filter((item) => item.watch_id === watch.id);
  const events = state.events.filter((event) => event.watch_id === watch.id).slice(0, 6);
  return html`${bookings.length ? html`<section class="section" aria-labelledby="visits-title">
      ${sectionHead(t("search.visits"), { id: "visits-title" })}
      <div class="list">${bookings.map((booking) => bookingRow(booking))}</div>
    </section>` : ""}
    <section class="section" aria-labelledby="history-title">
      ${sectionHead(t("search.history"), { id: "history-title", link: { href: "#activity", label: t("overview.fullHistory") } })}
      ${events.length ? html`<ol class="list events">${events.map((event) => eventRow(event, { withDay: true, showWatch: false }))}</ol>` : html`<div class="list">${empty({ title: t("search.noHistory") })}</div>`}
    </section>`;
}

function headerActions(watch) {
  const locked = LOCKED_STATUSES.has(watch.status);
  const canResume = ["paused", "error", "needs_auth"].includes(watch.status) && !watch.account_mismatch;
  return html`
    ${watch.status === "active" ? button(t("actions.pause"), { action: "pause-watch", iconName: "pause", data: { id: watch.id } }) : ""}
    ${canResume ? button(t("actions.resume"), { action: "resume-watch", iconName: "play", variant: "primary", data: { id: watch.id } }) : ""}
    ${!locked ? button(t("actions.edit"), { href: href("editSearch", { id: watch.id }), iconName: "edit" }) : ""}
    ${iconButton("more", t("actions.moreFor", { name: watch.name }), { action: "watch-menu", data: { id: watch.id, context: "detail" }, attrs: html`aria-haspopup="menu" aria-expanded="false"` })}`;
}

export const searchView = {
  title: () => findWatch(state.route.params.id)?.name || t("nav.searches"),
  live: true,
  topbar: () => {
    const watch = findWatch(state.route.params.id);
    return {
      back: { href: "#searches", label: t("nav.searches") },
      actions: watch ? iconButton("more", t("actions.moreFor", { name: watch.name }), { action: "watch-menu", data: { id: watch.id, context: "detail" }, attrs: html`aria-haspopup="menu" aria-expanded="false"` }) : null,
    };
  },
  render() {
    const watch = findWatch(state.route.params.id);
    if (!state.loaded) return html`<div class="loading-line" role="status"><span class="spinner"></span>${t("common.loading")}</div>`;
    if (!watch) return html`${pageHead({ title: t("search.notFound.title") })}<div class="list">${empty({ title: t("search.notFound.title"), text: t("search.notFound.text"), action: button(t("nav.searches"), { href: "#searches", size: "sm" }) })}</div>`;
    const sub = html`${watch.service_name}<span class="dot-sep"></span>${isRemote(watch.mode) ? modeLabel(watch.mode) : watch.city_name}`;
    return html`${pageHead({ title: watch.name, sub, actions: html`<div class="desktop-actions">${headerActions(watch)}</div>` })}
      <div class="mobile-actions">${headerActions(watch)}</div>
      <div class="detail-grid">
        <div class="column">${stateBlock(watch)}${results(watch)}</div>
        <div class="column">${criteria(watch)}${related(watch)}</div>
      </div>`;
  },
  mount() {
    const id = state.route.params.id;
    if (findWatch(id)) loadSlots(id);
  },
};

on({
  "reload-slots": (target) => loadSlots(target.dataset.id, { force: true }),
  "expand-slots": (target) => {
    expandedSlots.add(target.dataset.id);
    rerender({ keepFocus: true });
  },
  "book-slot": (target) => {
    const watch = findWatch(target.dataset.watch);
    const slot = state.slots[watch?.id]?.items?.find((item) => String(item.id) === String(target.dataset.slot));
    if (!watch || !slot) return;
    const place = isRemote(slot.mode) ? modeLabel(slot.mode) : slot.facility_name || "";
    confirmSheet({
      title: t("book.title"),
      body: html`<div class="confirm-visit">
        <p class="next-when">${dayLabel(slot.starts_at)}, <span class="num">${time(slot.starts_at)}</span></p>
        <p class="row-title">${slot.service_name || watch.service_name}</p>
        <p class="row-meta">${[slot.doctor_name, place].filter(Boolean).join(" · ")}</p>
        <p class="row-meta">${priceLabel(slot)}<span class="dot-sep"></span>${priceRule(watch)}</p>
      </div>
      ${state.status.demo ? notice({ tone: "info", text: t("book.demo") }) : notice({ tone: "info", text: t("book.real") })}`,
      confirmLabel: t("book.confirm"),
      onConfirm: async () => {
        const result = await api(`/watches/${encodeURIComponent(watch.id)}/slots/${encodeURIComponent(slot.id)}/book`, { method: "POST", body: {} });
        await refresh({ quiet: true });
        if (result.status === "confirmed") toast(t("book.confirmed"), { type: "success" });
        else toast(t("book.uncertain"), { type: "warning" });
        location.hash = href("booking", { id: result.id });
      },
    });
  },
});
