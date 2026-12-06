/* Overview: what needs a decision, the next visit, what is being searched, what happened. */
import { html } from "../core/html.js";
import { t } from "../core/i18n.js";
import { dayLabel, relativeFuture, time } from "../core/format.js";
import { state } from "../core/store.js";
import { href } from "../core/router.js";
import { icon } from "../ui/icons.js";
import { button, empty, iconButton, leaf, notice, pageHead, sectionHead, skeletonRows } from "../ui/components.js";
import { RUNNING_STATUSES } from "../domain/watch.js";
import { bookingPlace, groupBookings } from "../domain/booking.js";
import { attention } from "./shell.js";
import { bookingRow, eventRow, scanCounts, searchRow } from "./parts.js";

function greeting() {
  const hour = Number(new Intl.DateTimeFormat("en-GB", { timeZone: "Europe/Warsaw", hour: "numeric", hourCycle: "h23" }).format(new Date()));
  if (hour < 5) return t("overview.greeting.night");
  if (hour < 12) return t("overview.greeting.morning");
  if (hour < 18) return t("overview.greeting.day");
  return t("overview.greeting.evening");
}

function summary(running, upcoming, urgent) {
  const parts = [];
  if (urgent) parts.push(t("overview.summary.attention", { count: urgent }));
  if (running) parts.push(t("overview.summary.running", { count: running }));
  if (upcoming) parts.push(t("overview.summary.next", { when: `${dayLabel(upcoming.starts_at).toLocaleLowerCase("pl")} ${t("common.at")} ${time(upcoming.starts_at)}` }));
  if (!parts.length) return t("overview.summary.quiet");
  return parts.join(" · ");
}

function onboarding() {
  const connected = state.connection.status === "connected";
  const hasWatch = state.watches.some((watch) => watch.status !== "archived");
  const steps = [
    { done: connected, title: t("onboarding.connect.title"), text: t("onboarding.connect.text"), action: button(t("onboarding.connect.action"), { href: "#settings/account", variant: "primary", size: "sm" }) },
    { done: hasWatch, title: t("onboarding.search.title"), text: t("onboarding.search.text"), action: button(t("onboarding.search.action"), { href: "#searches/new", variant: connected ? "primary" : "", size: "sm" }) },
    { done: Boolean(state.calendarSettings?.enabled), optional: true, title: t("onboarding.calendar.title"), text: t("onboarding.calendar.text"), action: button(t("onboarding.calendar.action"), { href: "#settings/calendar", size: "sm" }) },
  ];
  const current = steps.findIndex((step) => !step.done);
  return html`<section class="section" aria-labelledby="onboarding-title">
    ${sectionHead(t("onboarding.title"), { id: "onboarding-title" })}
    <ol class="list steps">${steps.map((step, index) => html`<li class="step${step.done ? " is-done" : ""}${index === current ? " is-current" : ""}">
      <span class="step-mark" aria-hidden="true">${step.done ? icon("check") : index + 1}</span>
      <div class="step-body"><p class="row-title">${step.title}${step.optional ? html` <span class="optional">${t("common.optional")}</span>` : ""}${step.done ? html`<span class="sr-only">, ${t("onboarding.done")}</span>` : ""}</p><p class="row-meta">${step.text}</p></div>
      ${index === current ? html`<div class="step-action">${step.action}</div>` : ""}
    </li>`)}</ol>
  </section>`;
}

function nextVisit(upcoming) {
  if (!upcoming.length) return "";
  const [first, ...rest] = upcoming;
  return html`<section class="section" aria-labelledby="next-title">
    ${sectionHead(t("overview.nextVisit"), { id: "next-title", link: { href: "#bookings", label: t("overview.allVisits") } })}
    <div class="list">
      <a class="row next-visit" href="${href("booking", { id: first.id })}">
        ${leaf(first.starts_at, { large: true, tone: "success" })}
        <span class="row-main">
          <span class="next-when">${dayLabel(first.starts_at)}, <span class="num">${time(first.starts_at)}</span></span>
          <span class="row-title">${first.service_name || first.watch_name}</span>
          <span class="row-meta">${first.doctor_name || t("booking.doctorUnknown")}<span class="dot-sep"></span>${bookingPlace(first)}</span>
        </span>
        <span class="row-trail"><span class="row-meta subtle next-in">${relativeFuture(first.starts_at)}</span>${icon("chevronRight")}</span>
      </a>
      ${rest.slice(0, 2).map((booking) => bookingRow(booking, { showStatus: false }))}
    </div>
  </section>`;
}

function running(watches) {
  if (!state.watches.some((watch) => watch.status !== "archived")) return "";
  const order = { error: 0, needs_auth: 1, verification_required: 2, active: 3, paused: 4 };
  const list = watches.sort((a, b) => (order[a.status] ?? 9) - (order[b.status] ?? 9) || String(a.next_check_at || "").localeCompare(String(b.next_check_at || "")));
  return html`<section class="section" aria-labelledby="running-title">
    ${sectionHead(t("overview.searching"), { id: "running-title", link: { href: "#searches", label: t("overview.allSearches") } })}
    ${list.length
      ? html`<div class="list search-list">${list.slice(0, 5).map((watch) => searchRow(watch, { compact: true }))}</div>${list.length > 5 ? html`<p class="more-line"><a class="text-link" href="#searches">${t("overview.moreSearches", { count: list.length - 5 })}</a></p>` : ""}`
      : html`<div class="list">${empty({ title: t("overview.noRunning.title"), text: t("overview.noRunning.text"), action: button(t("searches.new"), { href: "#searches/new", size: "sm", iconName: "plus" }) })}</div>`}
  </section>`;
}

/** Routine scans are carried by each search's rhythm line; keep only the latest per search, and only when it found something new. */
export function recentEvents(events, limit = 6) {
  const seen = new Set();
  return events.filter((event) => {
    const counts = scanCounts(event);
    if (!counts) return true;
    if (!counts.fresh || seen.has(event.watch_id)) return false;
    seen.add(event.watch_id);
    return true;
  }).slice(0, limit);
}

function recent() {
  const events = recentEvents(state.events);
  return html`<section class="section" aria-labelledby="recent-title">
    ${sectionHead(t("overview.recent"), { id: "recent-title", link: { href: "#activity", label: t("overview.fullHistory") } })}
    ${events.length ? html`<ol class="list events">${events.map((event) => eventRow(event, { withDay: true }))}</ol>` : html`<div class="list">${empty({ title: t("activity.empty.title"), text: t("activity.empty.text") })}</div>`}
  </section>`;
}

function attentionBlock(items) {
  if (!items.length) return "";
  return html`<section class="section" aria-labelledby="attention-title">
    ${sectionHead(t("overview.attention"), { id: "attention-title" })}
    <div class="attention-list">${items.map((item) => notice({
      tone: item.tone, title: item.title, text: item.text,
      actions: item.action ? button(item.action.label, { href: item.action.href, size: "sm", variant: item.tone === "danger" ? "primary" : "" }) : null,
    }))}</div>
  </section>`;
}

export const overviewView = {
  title: () => t("nav.overview"),
  live: true,
  topbar: () => ({ actions: iconButton("plus", t("searches.new"), { action: "new-search", className: "accent" }) }),
  render() {
    if (!state.loaded) {
      return html`${pageHead({ title: greeting(), sub: t("common.loading") })}<div class="page-stack">${skeletonRows(2)}${skeletonRows(3)}</div>`;
    }
    const items = attention();
    const urgent = items.filter((item) => item.tone !== "info").length;
    const { upcoming } = groupBookings(state.bookings);
    const runningWatches = state.watches.filter((watch) => RUNNING_STATUSES.has(watch.status));
    const activeCount = runningWatches.filter((watch) => watch.status === "active").length;
    const needsSetup = state.connection.status !== "connected" || !state.watches.some((watch) => watch.status !== "archived");
    const primary = html`${nextVisit(upcoming)}${running(runningWatches)}`;
    return html`${pageHead({ title: greeting(), sub: summary(activeCount, upcoming[0], urgent) })}
      <div class="page-stack">
        ${attentionBlock(items)}
        ${needsSetup && !state.bookings.length ? onboarding() : ""}
        ${String(primary).trim()
          ? html`<div class="columns"><div class="column">${primary}</div><div class="column">${recent()}</div></div>`
          : recent()}
      </div>`;
  },
};
