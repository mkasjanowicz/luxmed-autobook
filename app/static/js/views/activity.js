/* History grouped by day with a small filter. */
import { html } from "../core/html.js";
import { t } from "../core/i18n.js";
import { dayLabel, localDay } from "../core/format.js";
import { state } from "../core/store.js";
import { busy, on, refresh, rerender } from "../core/app.js";
import { button, empty, pageHead, segmented, skeletonRows } from "../ui/components.js";
import { eventMatches } from "../domain/booking.js";
import { eventRow } from "./parts.js";

export const activityView = {
  title: () => t("nav.activity"),
  live: true,
  topbar: () => ({ back: { href: "#overview", label: t("nav.overview") } }),
  render() {
    if (!state.loaded) return html`${pageHead({ title: t("nav.activity") })}${skeletonRows(5, { lead: false })}`;
    const filter = state.filters.activity;
    const events = state.events.filter((event) => eventMatches(event, filter));
    const days = new Map();
    for (const event of events) {
      const day = localDay(event.created_at);
      if (!days.has(day)) days.set(day, []);
      days.get(day).push(event);
    }
    const options = [["all", t("activity.filter.all")], ["bookings", t("activity.filter.bookings")], ["problems", t("activity.filter.problems")]];
    return html`${pageHead({ title: t("nav.activity"), sub: t("activity.sub"), actions: button(t("common.refresh"), { action: "refresh-activity", iconName: "refresh" }) })}
      <div class="toolbar">${segmented("activity", options, filter, { label: t("activity.filter.label"), action: "filter-activity" })}</div>
      <div class="page-stack narrow">
        ${events.length
          ? [...days.entries()].map(([day, items]) => html`<section class="section" aria-label="${dayLabel(day)}">
              <h2 class="group-label">${dayLabel(day)}</h2>
              <ol class="list events">${items.map((event) => eventRow(event))}</ol>
            </section>`)
          : html`<div class="list">${empty({ title: filter === "all" ? t("activity.empty.title") : t("activity.emptyFilter"), text: filter === "all" ? t("activity.empty.text") : "" })}</div>`}
        ${state.events.length >= 200 ? html`<p class="footnote">${t("activity.limit")}</p>` : ""}
      </div>`;
  },
};

on({
  "filter-activity": (target) => {
    state.filters.activity = target.dataset.value;
    rerender({ keepFocus: `[data-action="filter-activity"][data-value="${target.dataset.value}"]` });
  },
  "refresh-activity": (target) => busy(target, () => refresh({ announce: true })),
});
