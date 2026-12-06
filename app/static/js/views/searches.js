/* Searches list with status filters and a text filter. */
import { html } from "../core/html.js";
import { t } from "../core/i18n.js";
import { state } from "../core/store.js";
import { on, rerender } from "../core/app.js";
import { icon } from "../ui/icons.js";
import { button, empty, iconButton, pageHead, segmented, skeletonRows } from "../ui/components.js";
import { ATTENTION_STATUSES, RUNNING_STATUSES } from "../domain/watch.js";
import { searchRow } from "./parts.js";

const FILTERS = {
  running: (watch) => RUNNING_STATUSES.has(watch.status),
  attention: (watch) => ATTENTION_STATUSES.has(watch.status) || watch.account_mismatch && RUNNING_STATUSES.has(watch.status),
  finished: (watch) => watch.status === "booked" || watch.status === "expired",
  archived: (watch) => watch.status === "archived",
};

const fold = (value) => String(value || "").toLocaleLowerCase("pl").normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/ł/g, "l");

function matchesQuery(watch, query) {
  if (!query) return true;
  const haystack = fold([watch.name, watch.service_name, watch.city_name, ...(watch.facility_names || []), ...(watch.doctor_names || [])].join(" "));
  return fold(query).split(/\s+/).every((part) => haystack.includes(part));
}

function sortWatches(list) {
  const order = { error: 0, needs_auth: 1, verification_required: 2, active: 3, paused: 4, booked: 5, expired: 6, archived: 7 };
  return [...list].sort((a, b) => (order[a.status] ?? 9) - (order[b.status] ?? 9) || String(b.updated_at).localeCompare(String(a.updated_at)));
}

function listMarkup() {
  const filter = FILTERS[state.filters.searches] || FILTERS.running;
  const query = state.filters.query.trim();
  const list = sortWatches(state.watches.filter(filter).filter((watch) => matchesQuery(watch, query)));
  if (list.length) {
    return html`<div class="list search-list" role="list">${list.map((watch) => html`<div role="listitem">${searchRow(watch)}</div>`)}</div>
      <p class="list-foot" role="status">${t("searches.shown", { count: list.length })}</p>`;
  }
  if (!state.watches.length) {
    const connected = state.connection.status === "connected";
    return html`<div class="list">${empty({
      centered: true, iconName: "search",
      title: t("searches.empty.title"),
      text: connected ? t("searches.empty.text") : t("searches.empty.connectFirst"),
      action: connected ? button(t("searches.new"), { href: "#searches/new", variant: "primary", iconName: "plus" }) : button(t("onboarding.connect.action"), { href: "#settings/account", variant: "primary" }),
    })}</div>`;
  }
  if (query) return html`<div class="list">${empty({ title: t("searches.noResults.title"), text: t("searches.noResults.text"), action: button(t("searches.clearQuery"), { action: "clear-query", size: "sm" }) })}</div>`;
  return html`<div class="list">${empty({ title: t(`searches.emptyFilter.${state.filters.searches}`) })}</div>`;
}

export const searchesView = {
  title: () => t("nav.searches"),
  live: true,
  topbar: () => ({ actions: iconButton("plus", t("searches.new"), { action: "new-search", className: "accent" }) }),
  render() {
    if (!state.loaded) return html`${pageHead({ title: t("nav.searches") })}${skeletonRows(4)}`;
    const counts = Object.fromEntries(Object.entries(FILTERS).map(([key, test]) => [key, state.watches.filter(test).length]));
    const options = [["running", t("searches.filter.running"), counts.running], ["attention", t("searches.filter.attention"), counts.attention || null], ["finished", t("searches.filter.finished"), counts.finished || null], ["archived", t("searches.filter.archived"), null]];
    const actions = button(t("searches.new"), { href: "#searches/new", variant: "primary", iconName: "plus", attrs: html`data-desktop-only` });
    return html`${pageHead({ title: t("nav.searches"), sub: t("searches.sub"), actions })}
      <div class="toolbar">
        ${segmented("searches", options, state.filters.searches, { label: t("searches.filter.label"), action: "filter-searches" })}
        ${state.watches.length > 3 ? html`<div class="search-field">${icon("search")}<label class="sr-only" for="search-query">${t("searches.queryLabel")}</label><input id="search-query" class="input" type="search" value="${state.filters.query}" placeholder="${t("searches.queryPlaceholder")}" autocomplete="off" enterkeyhint="search"></div>` : ""}
      </div>
      <div data-search-results>${listMarkup()}</div>`;
  },
  mount(root) {
    const input = root.querySelector("#search-query");
    input?.addEventListener("input", () => {
      state.filters.query = input.value;
      root.querySelector("[data-search-results]").innerHTML = listMarkup().toString();
    });
  },
};

on({
  "filter-searches": (target) => {
    state.filters.searches = target.dataset.value;
    rerender({ keepFocus: `[data-action="filter-searches"][data-value="${target.dataset.value}"]` });
  },
  "clear-query": () => {
    state.filters.query = "";
    rerender({ keepFocus: "#search-query" });
  },
  "new-search": () => {
    location.hash = "#searches/new";
  },
});
