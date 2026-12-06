/* Installable PWA plumbing: service worker lifecycle, update prompt, install prompt,
   app badge. The worker caches only the static shell; see /sw.js. */

let installEvent = null;
let waitingWorker = null;
const listeners = new Set();

function emit() {
  for (const listener of listeners) listener();
}

export function onPwaChange(listener) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export const isStandalone = () => window.matchMedia("(display-mode: standalone)").matches || window.navigator.standalone === true;

export function platform() {
  const ua = navigator.userAgent;
  const iPadOS = navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1;
  if (/iPhone|iPod/.test(ua)) return "ios";
  if (/iPad/.test(ua) || iPadOS) return "ipados";
  if (/Android/.test(ua)) return "android";
  return "desktop";
}

export function isAppleMobile() {
  const name = platform();
  return name === "ios" || name === "ipados";
}

export const canPromptInstall = () => Boolean(installEvent);

export async function promptInstall() {
  if (!installEvent) return false;
  const event = installEvent;
  installEvent = null;
  event.prompt();
  const choice = await event.userChoice.catch(() => ({ outcome: "dismissed" }));
  emit();
  return choice.outcome === "accepted";
}

export const updateReady = () => Boolean(waitingWorker);

export function applyUpdate() {
  if (!waitingWorker) {
    location.reload();
    return;
  }
  waitingWorker.postMessage({ type: "SKIP_WAITING" });
}

export const badgeSupported = () => "setAppBadge" in navigator;

export function setBadge(count) {
  if (!badgeSupported()) return;
  const action = count > 0 ? navigator.setAppBadge(count) : navigator.clearAppBadge();
  action?.catch?.(() => {});
}

export function registerServiceWorker({ onUpdate } = {}) {
  window.addEventListener("beforeinstallprompt", (event) => {
    event.preventDefault();
    installEvent = event;
    emit();
  });
  window.addEventListener("appinstalled", () => {
    installEvent = null;
    emit();
  });
  if (!("serviceWorker" in navigator) || !window.isSecureContext) return;
  let reloading = false;
  navigator.serviceWorker.addEventListener("controllerchange", () => {
    if (reloading) return;
    reloading = true;
    location.reload();
  });
  window.addEventListener("load", async () => {
    try {
      const registration = await navigator.serviceWorker.register("/sw.js", { scope: "/", updateViaCache: "none" });
      const track = (worker) => {
        if (!worker) return;
        worker.addEventListener("statechange", () => {
          if (worker.state === "installed" && navigator.serviceWorker.controller) {
            waitingWorker = worker;
            emit();
            onUpdate?.();
          }
        });
      };
      if (registration.waiting && navigator.serviceWorker.controller) {
        waitingWorker = registration.waiting;
        emit();
        onUpdate?.();
      }
      track(registration.installing);
      registration.addEventListener("updatefound", () => track(registration.installing));
      document.addEventListener("visibilitychange", () => {
        if (!document.hidden) registration.update().catch(() => {});
      });
    } catch {
      /* The panel works without the worker; only offline launch is lost. */
    }
  });
}
