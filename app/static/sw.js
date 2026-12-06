/* Luxmed AutoBook service worker.
   Caches only the static application shell so the app can launch offline.
   Never touches /api/, /calendar/ or any response that may contain session or patient data.
   The server replaces __BUILD__ with a hash of the shell files, so every deploy installs a new worker. */
"use strict";

const BUILD = "__BUILD__";
const CACHE = `autobook-shell-${BUILD}`;

const SHELL = [
  "/",
  "/static/manifest.webmanifest",
  "/static/css/tokens.css",
  "/static/css/base.css",
  "/static/css/layout.css",
  "/static/css/components.css",
  "/static/css/screens.css",
  "/static/js/boot.js",
  "/static/js/main.js",
  "/static/js/core/api.js",
  "/static/js/core/app.js",
  "/static/js/core/format.js",
  "/static/js/core/html.js",
  "/static/js/core/i18n.js",
  "/static/js/core/pwa.js",
  "/static/js/core/router.js",
  "/static/js/core/store.js",
  "/static/js/core/theme.js",
  "/static/js/domain/booking.js",
  "/static/js/domain/watch.js",
  "/static/js/locales/pl.js",
  "/static/js/ui/calendar-grid.js",
  "/static/js/ui/combobox.js",
  "/static/js/ui/components.js",
  "/static/js/ui/facility-map.js",
  "/static/js/ui/icons.js",
  "/static/js/ui/overlays.js",
  "/static/js/views/actions.js",
  "/static/js/views/activity.js",
  "/static/js/views/auth.js",
  "/static/js/views/bookings.js",
  "/static/js/views/editor.js",
  "/static/js/views/overview.js",
  "/static/js/views/parts.js",
  "/static/js/views/search.js",
  "/static/js/views/searches.js",
  "/static/js/views/settings.js",
  "/static/js/views/shell.js",
  "/static/fonts/onest-latin.woff2",
  "/static/fonts/onest-latin-ext.woff2",
  "/static/icons/mark.svg",
  "/static/icons/icon-192.png",
  "/static/favicon.svg",
];

const IMMUTABLE = /^\/static\/(fonts|icons)\//;
const NEVER = /^\/(api|calendar)\//;

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(CACHE).then((cache) => cache.addAll(SHELL.map((path) => new Request(path, { cache: "reload", credentials: "same-origin" })))));
});

self.addEventListener("activate", (event) => {
  event.waitUntil((async () => {
    const keys = await caches.keys();
    await Promise.all(keys.filter((key) => key.startsWith("autobook-") && key !== CACHE).map((key) => caches.delete(key)));
    await self.clients.claim();
  })());
});

self.addEventListener("message", (event) => {
  if (event.data?.type === "SKIP_WAITING") self.skipWaiting();
});

async function networkFirst(request, fallbackPath) {
  try {
    const response = await fetch(request);
    return response;
  } catch {
    const cache = await caches.open(CACHE);
    return (await cache.match(fallbackPath || request, { ignoreSearch: true })) || Response.error();
  }
}

async function cacheFirst(request) {
  const cache = await caches.open(CACHE);
  const hit = await cache.match(request, { ignoreSearch: true });
  return hit || fetch(request);
}

self.addEventListener("fetch", (event) => {
  const { request } = event;
  if (request.method !== "GET") return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;
  if (NEVER.test(url.pathname) || url.pathname === "/sw.js") return;

  if (request.mode === "navigate") {
    if (url.pathname !== "/" && url.pathname !== "/index.html") return;
    event.respondWith(networkFirst(request, "/"));
    return;
  }
  if (!url.pathname.startsWith("/static/")) return;
  if (IMMUTABLE.test(url.pathname)) {
    event.respondWith(cacheFirst(request));
    return;
  }
  if (SHELL.includes(url.pathname)) event.respondWith(networkFirst(request));
});
