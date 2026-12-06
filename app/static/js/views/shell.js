/* Persistent chrome: sidebar (≥768px), top bar and tab bar (phones), banners. */
import { html } from "../core/html.js";
import { t } from "../core/i18n.js";
import { state } from "../core/store.js";
import { relativePast, relativeFuture, time } from "../core/format.js";
import { icon } from "../ui/icons.js";
import { actionableCount, attentionItems } from "../domain/booking.js";

const NAV = [
  { id: "overview", href: "#overview", icon: "overview" },
  { id: "searches", href: "#searches", icon: "search" },
  { id: "bookings", href: "#bookings", icon: "calendarCheck" },
  { id: "activity", href: "#activity", icon: "history", sidebarOnly: true },
  { id: "settings", href: "#settings", icon: "settings" },
];

export function attention() {
  return attentionItems({ connection: state.connection, watches: state.watches, bookings: state.bookings, dashboard: state.dashboard });
}

export function shellMarkup() {
  return html`<div class="shell">
    <aside class="sidebar" aria-label="${t("nav.label")}">
      <a class="brand" href="#overview" aria-label="${t("app.homeLabel")}"><img class="brand-mark" src="/static/icons/mark.svg" alt="" width="30" height="30"><span class="brand-name"><strong>AutoBook</strong><span>Luxmed</span></span></a>
      <a class="btn btn-primary btn-block" href="#searches/new" data-new-search>${icon("plus")}<span>${t("searches.new")}</span><span class="kbd" aria-hidden="true">N</span></a>
      <nav aria-label="${t("nav.main")}"><ul class="nav-list" data-nav-list></ul></nav>
      <div class="sidebar-foot" data-sidebar-foot></div>
    </aside>
    <div class="main-col">
      <div data-banners></div>
      <header class="topbar" data-topbar>
        <div class="topbar-start" data-topbar-start></div>
        <p class="topbar-title" data-topbar-title aria-hidden="true"></p>
        <div class="topbar-end" data-topbar-end></div>
      </header>
      <main id="main" class="page" tabindex="-1"></main>
    </div>
    <nav class="tabbar" aria-label="${t("nav.main")}" data-tabbar></nav>
  </div>`;
}

function navItems() {
  const items = attention();
  const urgent = actionableCount(items);
  const running = state.watches.filter((watch) => watch.status === "active").length;
  return NAV.map((item) => ({
    ...item,
    label: t(`nav.${item.id}`),
    short: t(`nav.short.${item.id}`),
    current: state.route.tab === item.id,
    count: item.id === "searches" && running ? running : null,
    dot: item.id === "overview" && urgent > 0,
  }));
}

function monitorStatus() {
  const connection = state.connection || {};
  const worker = state.dashboard?.worker;
  if (connection.status !== "connected") {
    return { tone: connection.status === "disconnected" ? "neutral" : "warning", label: t(`connection.${connection.status || "disconnected"}`), detail: t("monitor.connectHint") };
  }
  if (worker && !worker.running) return { tone: "warning", label: t("monitor.stopped"), detail: t("monitor.stoppedHint") };
  if (worker?.cooldown_until && new Date(worker.cooldown_until) > new Date()) {
    return { tone: "warning", label: t("monitor.cooldown"), detail: t("monitor.resumesAt", { time: time(worker.cooldown_until) }) };
  }
  const active = state.watches.filter((watch) => watch.status === "active");
  if (!active.length) return { tone: "neutral", label: t("monitor.idle"), detail: t("monitor.idleHint") };
  const last = active.map((watch) => watch.last_checked_at).filter(Boolean).sort().at(-1);
  const next = active.map((watch) => watch.next_check_at).filter(Boolean).sort()[0];
  const detail = [last ? t("monitor.lastCheck", { when: relativePast(last) }) : t("monitor.waitingFirst"), next ? t("monitor.nextCheck", { when: relativeFuture(next) }) : ""].filter(Boolean).join(" · ");
  return { tone: "accent", label: t("monitor.running", { count: active.length }), detail, live: true };
}

export function renderChromeInto(root) {
  const navList = root.querySelector("[data-nav-list]");
  if (!navList) return;
  const items = navItems();
  navList.innerHTML = html`${items.map((item) => html`<li><a class="nav-link" href="${item.href}" ${item.current ? html`aria-current="page"` : ""}>${icon(item.icon)}<span>${item.label}</span>${item.count ? html`<span class="nav-count" aria-label="${t("nav.activeCount", { count: item.count })}">${item.count}</span>` : ""}${item.dot ? html`<span class="nav-dot" role="img" aria-label="${t("nav.needsAttention")}"></span>` : ""}</a></li>`)}`.toString();
  root.querySelector("[data-tabbar]").innerHTML = html`${items.filter((item) => !item.sidebarOnly).map((item) => html`<a class="tab" href="${item.href}" ${item.current ? html`aria-current="page"` : ""}>${icon(item.icon)}<span>${item.short}</span>${item.dot ? html`<span class="tab-dot" role="img" aria-label="${t("nav.needsAttention")}"></span>` : ""}</a>`)}`.toString();
  const monitor = monitorStatus();
  root.querySelector("[data-sidebar-foot]").innerHTML = html`
    <a class="monitor" href="${state.connection.status === "connected" ? "#activity" : "#settings/account"}">
      <span class="status tone-${monitor.tone}${monitor.live ? " is-live" : ""}">${monitor.label}</span>
      <span>${monitor.detail}</span>
    </a>
    <div class="account-line">${icon("user", "icon-sm")}<span class="who" title="${state.user?.username || ""}">${state.user?.username || ""}</span><button type="button" class="icon-btn compact" data-action="logout" aria-label="${t("auth.logout")}" title="${t("auth.logout")}">${icon("logout")}</button></div>`.toString();
  const banners = [];
  if (state.status.demo) banners.push(html`<div class="banner banner-demo" role="note">${icon("info")}<span>${t("app.demoBanner")}</span></div>`);
  if (!state.online) banners.push(html`<div class="banner banner-offline" role="status">${icon("offline")}<span>${t("app.offlineBanner")}</span></div>`);
  root.querySelector("[data-banners]").innerHTML = html`${banners}`.toString();
}

/** Top bar contents for phones: back link or brand, compact title, trailing actions. */
export function renderTopbar(root, { title, back = null, actions = null, alwaysTitle = false }) {
  const bar = root.querySelector("[data-topbar]");
  if (!bar) return;
  bar.classList.toggle("always-title", alwaysTitle);
  root.querySelector("[data-topbar-title]").textContent = title || "";
  root.querySelector("[data-topbar-start]").innerHTML = (back
    ? html`<a class="back-link" href="${back.href}" data-back>${icon("chevronLeft")}<span>${back.label}</span></a>`
    : html`<a class="brand topbar-brand" href="#overview" aria-label="${t("app.homeLabel")}"><img class="brand-mark" src="/static/icons/mark.svg" alt="" width="26" height="26"></a>`).toString();
  root.querySelector("[data-topbar-end]").innerHTML = actions ? actions.toString() : "";
}
