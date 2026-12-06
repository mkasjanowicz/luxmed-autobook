/* Luxmed AutoBook — entry point. Native ES modules, no build step, same-origin only.
   No credentials, tokens or patient data are written to browser storage. */
import { html } from "./core/html.js";
import { t } from "./core/i18n.js";
import { api, onUnauthorized, setCsrf } from "./core/api.js";
import { resetSession, state } from "./core/store.js";
import { parse } from "./core/router.js";
import { handlerFor, setHooks } from "./core/app.js";
import { apply as applyTheme } from "./core/theme.js";
import { applyUpdate, registerServiceWorker, setBadge } from "./core/pwa.js";
import { dialogOpen, closeMenu, toast } from "./ui/overlays.js";
import { button, empty, pageHead } from "./ui/components.js";
import { actionableCount } from "./domain/booking.js";
import { attention, renderChromeInto, renderTopbar, shellMarkup } from "./views/shell.js";
import { authMarkup, fatalMarkup } from "./views/auth.js";
import { overviewView } from "./views/overview.js";
import { searchesView } from "./views/searches.js";
import { searchView } from "./views/search.js";
import { editorView } from "./views/editor.js";
import { bookingsView, bookingView } from "./views/bookings.js";
import { activityView } from "./views/activity.js";
import { badgeEnabled, settingsView } from "./views/settings.js";
import "./views/actions.js";

const REFRESH_MS = 15000;
const app = document.getElementById("app");
const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
const phone = window.matchMedia("(max-width: 767px)");

const notFoundView = {
  title: () => t("notFound.title"),
  live: false,
  render: () => html`${pageHead({ title: t("notFound.title") })}<div class="list">${empty({ title: t("notFound.title"), text: t("notFound.text"), action: button(t("nav.overview"), { href: "#overview", variant: "primary", size: "sm" }) })}</div>`,
};

const VIEWS = {
  overview: overviewView, searches: searchesView, search: searchView, editor: editorView,
  bookings: bookingsView, booking: bookingView, activity: activityView, settings: settingsView, notFound: notFoundView,
};

let currentView = null;
let currentKey = "";
let refreshing = null;
let pendingRender = false;
let titleObserver = null;
const scrollPositions = new Map();

/* ---------- helpers ---------- */

const routeKey = (route) => `${route.name}:${JSON.stringify(route.params)}`;

function announce(message) {
  const region = document.querySelector("[data-live-region]");
  if (!region) return;
  region.textContent = "";
  requestAnimationFrame(() => { region.textContent = message; });
}

function focusSelector(element) {
  if (!element || element === document.body || !app.contains(element)) return null;
  if (element.id) return `#${CSS.escape(element.id)}`;
  const { action, id, value } = element.dataset;
  if (action) return `[data-action="${action}"]${id ? `[data-id="${CSS.escape(id)}"]` : ""}${value ? `[data-value="${CSS.escape(value)}"]` : ""}`;
  if (element.matches("a[href]")) return `a[href="${CSS.escape(element.getAttribute("href"))}"]`;
  return null;
}

function userBusy() {
  const active = document.activeElement;
  if (dialogOpen()) return true;
  if (active && app.contains(active) && active.matches("input, textarea, select, [contenteditable]")) return true;
  const selection = window.getSelection();
  return Boolean(selection && !selection.isCollapsed && app.contains(selection.anchorNode));
}

function hydrate(root) {
  for (const track of root.querySelectorAll("[data-progress]")) track.style.setProperty("--p", track.dataset.progress);
}

function observeTitle(main) {
  titleObserver?.disconnect();
  const topbar = app.querySelector("[data-topbar]");
  const title = main.querySelector("[data-page-title]");
  if (!topbar) return;
  topbar.classList.remove("is-scrolled");
  if (!title || !("IntersectionObserver" in window)) return;
  titleObserver = new IntersectionObserver(([entry]) => topbar.classList.toggle("is-scrolled", !entry.isIntersecting), { rootMargin: "-56px 0px 0px 0px" });
  titleObserver.observe(title);
}

function updateBadge() {
  if (!state.user) return setBadge(0);
  setBadge(badgeEnabled() ? actionableCount(attention()) : 0);
}

/* ---------- rendering ---------- */

function renderAuth() {
  currentView?.unmount?.();
  currentView = null;
  currentKey = "";
  titleObserver?.disconnect();
  document.documentElement.classList.remove("flow-open");
  document.title = `${state.status.setup ? t("auth.setupTitle") : t("auth.title")} — Luxmed AutoBook`;
  app.innerHTML = authMarkup(state.status).toString();
  app.querySelector("#auth-username")?.focus();
}

function ensureShell() {
  if (!app.querySelector(".shell")) app.innerHTML = shellMarkup().toString();
}

function chrome() {
  if (!state.user || !app.querySelector(".shell")) return;
  renderChromeInto(app);
  updateBadge();
}

/** Render the current route. `soft` keeps scroll and focus (data refresh); otherwise it is a navigation. */
function render({ soft = false, force = false, keepFocus = null, direction = null } = {}) {
  if (!state.user) {
    renderAuth();
    return;
  }
  ensureShell();
  const route = parse(location.hash);
  const key = routeKey(route);
  const navigation = key !== currentKey || force;
  const previousDepth = state.route.depth ?? 0;
  const view = VIEWS[route.name] || notFoundView;
  const main = app.querySelector("#main");

  if (soft && !navigation && userBusy() && !keepFocus) {
    pendingRender = true;
    chrome();
    return;
  }
  pendingRender = false;

  const paint = () => {
    const focus = keepFocus || (navigation ? null : focusSelector(document.activeElement));
    const scroll = window.scrollY;
    if (navigation) currentView?.unmount?.();
    state.route = route;
    currentView = view;
    currentKey = key;
    document.documentElement.classList.toggle("flow-open", Boolean(view.flow));
    document.title = `${view.title()} — Luxmed AutoBook`;
    main.innerHTML = view.render().toString();
    hydrate(main);
    const bar = view.topbar?.() || {};
    renderTopbar(app, { title: view.title(), back: bar.back || null, actions: bar.actions || null, alwaysTitle: Boolean(bar.alwaysTitle) });
    chrome();
    view.mount?.(main);
    observeTitle(main);
    if (navigation) {
      const saved = direction === "back" ? scrollPositions.get(location.hash) : null;
      window.scrollTo({ top: saved || 0, behavior: "instant" });
      const results = route.name === "search" && location.hash.endsWith("#results") ? main.querySelector("#results") : null;
      if (results) {
        results.scrollIntoView({ block: "start" });
        results.focus({ preventScroll: true });
      } else if (!keepFocus) (main.querySelector("[data-page-title]") || main).focus({ preventScroll: true });
    } else window.scrollTo({ top: scroll, behavior: "instant" });
    if (focus) (main.querySelector(focus) || app.querySelector(focus))?.focus({ preventScroll: true });
  };

  const animate = navigation && !soft && phone.matches && !reducedMotion.matches && document.startViewTransition && currentView;
  if (animate) {
    const depth = route.depth ?? 0;
    const dir = direction || (depth > previousDepth ? "forward" : depth < previousDepth ? "back" : "none");
    if (dir === "none") { paint(); return; }
    document.documentElement.dataset.nav = view.flow ? "up" : currentView?.flow ? "down" : dir;
    const transition = document.startViewTransition(paint);
    transition.finished.finally(() => { delete document.documentElement.dataset.nav; });
  } else paint();
}

/* ---------- data ---------- */

async function refresh({ quiet = false, announce: say = false } = {}) {
  if (!state.user) return;
  if (refreshing) return refreshing;
  refreshing = (async () => {
    const firstLoad = !state.loaded;
    try {
      const [dashboard, watches, bookings, events] = await Promise.all([
        api("/dashboard"), api("/watches?include_archived=true"), api("/bookings"), api("/events?limit=200"),
      ]);
      Object.assign(state, { dashboard, connection: dashboard.connection || state.connection, watches, bookings, events, loaded: true, online: true, stale: false });
      if (say) announce(t("common.refreshed"));
    } catch (error) {
      if (error.status === 401) return;
      if (error.offline) {
        state.online = false;
        state.stale = true;
      } else if (!quiet) toast(error.message, { type: "error" });
    } finally {
      refreshing = null;
    }
    if (!state.user) return;
    if (currentView?.live || firstLoad || pendingRender) render({ soft: !firstLoad });
    else chrome();
  })();
  return refreshing;
}

setHooks({ render, refresh, chrome });

/* ---------- session ---------- */

function applyStatus(status) {
  Object.assign(state.status, {
    setup: Boolean(status.setup_required), demo: Boolean(status.demo), version: status.version || "",
    passwordLogin: status.password_login !== false, oidcEnabled: Boolean(status.oidc_enabled),
    oidcLabel: status.oidc_label || "", headerAuth: Boolean(status.header_auth),
  });
}

function startSession(auth, method) {
  state.user = auth.user;
  setCsrf(auth.csrf_token);
  state.authMethod = auth.auth_method || method;
  if (auth.demo !== undefined) state.status.demo = Boolean(auth.demo);
  state.status.setup = false;
  render({ force: true });
  refresh({ quiet: true });
}

onUnauthorized(() => {
  if (!state.user) return;
  resetSession();
  setCsrf("");
  document.querySelectorAll("dialog").forEach((dialog) => dialog.remove());
  renderAuth();
  toast(t("auth.expired"), { type: "error" });
});

const SSO_ERRORS = ["invalid", "denied", "not_linked", "disabled", "group", "login_required"];
function consumeAuthQuery() {
  const params = new URLSearchParams(location.search);
  const error = params.get("sso_error");
  const ok = params.get("sso");
  if (!error && !ok) return;
  history.replaceState(null, "", location.pathname + location.hash);
  if (error) toast(SSO_ERRORS.includes(error) ? t(`auth.ssoErrors.${error}`) : t("auth.ssoErrors.generic"), { type: "error" });
  if (ok === "linked") toast(t("auth.ssoLinked"));
}

async function init() {
  bootFailed = false;
  try {
    consumeAuthQuery();
    const status = await api("/auth/status", { quiet: true });
    applyStatus(status);
    if (status.user && status.csrf_token) {
      startSession(status, "header");
      return;
    }
    try {
      const me = await api("/auth/me", { quiet: true });
      startSession(me, "password");
    } catch (error) {
      if (error.status !== 401) throw error;
      renderAuth();
    }
  } catch (error) {
    bootFailed = true;
    app.innerHTML = fatalMarkup(error.message, { offline: Boolean(error.offline) }).toString();
    app.querySelector("[data-page-title]")?.focus();
  }
}

let bootFailed = false;

/* ---------- events ---------- */

document.addEventListener("click", (event) => {
  const target = event.target.closest("[data-action]");
  if (!target || target.getAttribute("aria-disabled") === "true" && target.dataset.action !== "toggle-day") return;
  const action = target.dataset.action;
  if (action === "retry-init") { init(); return; }
  if (action === "logout") { logout(); return; }
  const handler = handlerFor(action);
  if (!handler) return;
  if (target.tagName === "A") event.preventDefault();
  if (target.dataset.action !== "watch-menu") closeMenu();
  Promise.resolve(handler(target, event)).catch((error) => toast(error.message || String(error), { type: "error" }));
});

document.addEventListener("submit", async (event) => {
  const form = event.target;
  if (form.id !== "auth-form") return;
  event.preventDefault();
  const data = new FormData(form);
  const box = form.querySelector("[data-form-error]");
  const submit = form.querySelector('[type="submit"]');
  box.textContent = "";
  const username = String(data.get("username") || "").trim();
  if (username.length < 3 || !data.get("password") || (state.status.setup && !data.get("setup_token"))) {
    box.textContent = t("auth.fillAll");
    (form.querySelector("input:invalid") || form.querySelector("#auth-username")).focus();
    return;
  }
  submit.dataset.busy = "true";
  submit.disabled = true;
  try {
    const payload = { username, password: data.get("password") };
    if (state.status.setup) payload.setup_token = data.get("setup_token");
    const auth = await api(state.status.setup ? "/auth/setup" : "/auth/login", { method: "POST", body: payload, quiet: true });
    form.reset();
    startSession(auth, "password");
  } catch (error) {
    box.textContent = error.message;
    form.querySelector("#auth-password")?.focus();
  } finally {
    delete submit.dataset.busy;
    submit.disabled = false;
  }
});

async function logout() {
  try {
    await api("/auth/logout", { method: "POST", body: {} });
  } catch {
    /* The session is cleared locally either way. */
  }
  resetSession();
  setCsrf("");
  setBadge(0);
  renderAuth();
}

window.addEventListener("hashchange", (event) => {
  if (!state.user) return;
  const target = location.hash;
  const previous = new URL(event.oldURL).hash;
  if (currentView?.canLeave && !currentView.canLeave()) {
    history.replaceState(null, "", previous || "#overview");
    currentView.confirmLeave(() => { location.hash = target; });
    return;
  }
  scrollPositions.set(previous, window.scrollY);
  const back = scrollPositions.has(target) && parse(target).depth < (state.route.depth ?? 0);
  render({ direction: back ? "back" : null });
});

document.addEventListener("keydown", (event) => {
  if (!state.user || event.defaultPrevented || event.metaKey || event.ctrlKey || event.altKey) return;
  const typing = event.target.closest?.("input, textarea, select, [contenteditable]");
  if (typing || dialogOpen()) return;
  if (event.key === "n" || event.key === "N") {
    if (state.route.name === "editor") return;
    event.preventDefault();
    location.hash = "#searches/new";
  } else if (event.key === "/" && state.route.name === "searches") {
    const field = document.getElementById("search-query");
    if (field) { event.preventDefault(); field.focus(); }
  }
});

document.addEventListener("focusout", () => {
  setTimeout(() => {
    if (pendingRender && !userBusy()) render({ soft: true });
  }, 0);
});

document.addEventListener("visibilitychange", () => {
  if (document.hidden) return;
  if (state.user) refresh({ quiet: true });
  else if (bootFailed) init();
});
window.addEventListener("online", () => {
  if (bootFailed && !state.user) {
    init();
    return;
  }
  state.online = true;
  chrome();
  refresh({ quiet: true });
});
window.addEventListener("offline", () => {
  state.online = false;
  chrome();
});
setInterval(() => {
  if (document.hidden) return;
  if (state.user) refresh({ quiet: true });
  else if (bootFailed) init();
}, REFRESH_MS);

/* Virtual keyboard: hide fixed bottom bars while typing on phones. */
if (window.visualViewport) {
  const root = document.documentElement;
  const check = () => {
    const open = phone.matches && window.visualViewport.height < window.innerHeight * 0.78 && document.activeElement?.matches?.("input, textarea, select");
    root.classList.toggle("keyboard-open", Boolean(open));
  };
  window.visualViewport.addEventListener("resize", check);
  document.addEventListener("focusin", check);
  document.addEventListener("focusout", () => setTimeout(check, 50));
}

phone.addEventListener("change", () => {
  if (state.user && state.route.name === "settings") render({ soft: true });
});

applyTheme();
registerServiceWorker({
  onUpdate: () => toast(t("pwa.update"), { type: "info", duration: 0, action: { label: t("pwa.reload"), run: applyUpdate } }),
});
init();
