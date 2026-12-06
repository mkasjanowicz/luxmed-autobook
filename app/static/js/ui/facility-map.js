/* Optional facility map. Leaflet (BSD-2) is vendored and loaded only when the map opens.
   Tiles come from OpenStreetMap; the user's position never leaves the browser. */
import { escapeHtml, html } from "../core/html.js";
import { intlLocale, t } from "../core/i18n.js";
import { icon } from "./icons.js";

const LEAFLET = "/static/vendor/leaflet/leaflet";
const TILES = "https://tile.openstreetmap.org/{z}/{x}/{y}.png";
let loading = null;
let lastPosition = null;

function loadLeaflet() {
  if (window.L) return Promise.resolve(window.L);
  if (!loading) {
    loading = new Promise((resolve, reject) => {
      const css = document.createElement("link");
      css.rel = "stylesheet";
      css.href = `${LEAFLET}.css?v=1.9.4`;
      document.head.prepend(css);
      const script = document.createElement("script");
      script.src = `${LEAFLET}.js?v=1.9.4`;
      script.onload = () => resolve(window.L);
      script.onerror = () => {
        loading = null;
        script.remove();
        reject(new Error(t("map.loadError")));
      };
      document.head.append(script);
    });
  }
  return loading;
}

function distanceKm(a, b) {
  const rad = (deg) => (deg * Math.PI) / 180;
  const dLat = rad(b.latitude - a.latitude);
  const dLng = rad(b.longitude - a.longitude);
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(rad(a.latitude)) * Math.cos(rad(b.latitude)) * Math.sin(dLng / 2) ** 2;
  return 6371 * 2 * Math.asin(Math.sqrt(h));
}

function formatKm(km) {
  if (km < 1) return `${Math.max(10, Math.round(km * 100) * 10)} m`;
  return `${km.toLocaleString(intlLocale(), { maximumFractionDigits: km < 10 ? 1 : 0 })} km`;
}

export const hasCoordinates = (item) => Number.isFinite(Number(item.latitude)) && Number.isFinite(Number(item.longitude)) && item.latitude !== null && item.longitude !== null;

export function createFacilityMap(panel, { selected, onToggle }) {
  panel.innerHTML = html`<div class="map-canvas" role="region" aria-label="${t("map.label")}"><div class="map-loading" role="status"><span class="spinner"></span>${t("map.loading")}</div></div>
    <div class="map-side">
      <div class="map-side-head"><span class="map-count row-meta"></span><button type="button" class="btn btn-plain btn-sm map-locate">${icon("pin")}<span>${t("map.locate")}</span></button></div>
      <ul class="map-list"></ul>
      <p class="map-note hint" aria-live="polite">${t("map.note")}</p>
    </div>`.toString();
  const canvas = panel.querySelector(".map-canvas");
  const list = panel.querySelector(".map-list");
  const count = panel.querySelector(".map-count");
  const note = panel.querySelector(".map-note");
  const locate = panel.querySelector(".map-locate");
  let facilities = [];
  let rows = [];
  let map = null;
  let pins = null;
  const markers = new Map();

  const ready = loadLeaflet().then((L) => {
    if (!panel.isConnected) return null;
    canvas.innerHTML = "";
    map = L.map(canvas, { scrollWheelZoom: false, dragging: !L.Browser.mobile, tapHold: false, zoomSnap: 0.5 });
    map.attributionControl.setPrefix('<a href="https://leafletjs.com" target="_blank" rel="noopener noreferrer">Leaflet</a>');
    // The OSM tile policy requires a Referer; the page itself sends none.
    L.tileLayer(TILES, {
      maxZoom: 19, referrerPolicy: "strict-origin",
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener noreferrer">OpenStreetMap</a>',
    }).addTo(map);
    pins = L.layerGroup().addTo(map);
    map.on("focus", () => map.scrollWheelZoom.enable());
    map.on("blur", () => map.scrollWheelZoom.disable());
    return L;
  }).catch((error) => {
    canvas.innerHTML = html`<div class="map-loading">${error.message}</div>`.toString();
    return null;
  });

  function sortRows() {
    rows = facilities.map((item) => ({ ...item, km: lastPosition ? distanceKm(lastPosition, item) : null }));
    rows.sort((a, b) => (a.km !== null ? a.km - b.km : a.name.localeCompare(b.name, "pl")));
  }

  function paint() {
    const chosen = new Set(selected().map(String));
    const picked = rows.filter((row) => chosen.has(row.id)).length;
    count.textContent = picked ? t("map.countSelected", { count: picked, total: rows.length }) : t("map.count", { count: rows.length });
    list.innerHTML = html`${rows.map((row, index) => html`<li><button type="button" class="map-item${chosen.has(row.id) ? " is-selected" : ""}" data-id="${row.id}" aria-pressed="${String(chosen.has(row.id))}"><span class="map-num num">${index + 1}</span><span class="map-item-name">${row.name}</span>${row.km !== null ? html`<span class="map-km num">${formatKm(row.km)}</span>` : ""}</button></li>`)}`.toString();
    if (!map) return;
    const L = window.L;
    pins.clearLayers();
    markers.clear();
    const touch = window.matchMedia("(pointer: coarse)").matches;
    const size = touch ? { iconSize: [44, 44], iconAnchor: [22, 44] } : { iconSize: [30, 30], iconAnchor: [15, 30] };
    rows.forEach((row, index) => {
      const isChosen = chosen.has(row.id);
      const marker = L.marker([row.latitude, row.longitude], {
        icon: L.divIcon({ className: `map-pin${isChosen ? " is-selected" : ""}${touch ? " is-touch" : ""}`, html: `<span><b>${index + 1}</b></span>`, ...size, tooltipAnchor: [0, -28] }),
        title: row.name, alt: row.name, riseOnHover: true, zIndexOffset: isChosen ? 500 : 0,
      });
      marker.bindTooltip(`<strong>${escapeHtml(row.name)}</strong>${row.km !== null ? `<span>${escapeHtml(t("map.distance", { distance: formatKm(row.km) }))}</span>` : ""}`, { direction: "top", className: "map-tip" });
      marker.on("click", () => onToggle(row.id));
      marker.addTo(pins);
      markers.set(row.id, marker);
    });
    if (lastPosition) {
      L.marker([lastPosition.latitude, lastPosition.longitude], {
        icon: L.divIcon({ className: "map-me", html: "<span></span>", iconSize: [18, 18], iconAnchor: [9, 9] }),
        interactive: false, keyboard: false, zIndexOffset: 1000,
      }).addTo(pins);
    }
  }

  function fit() {
    if (!map || !rows.length) return;
    const points = rows.map((row) => [row.latitude, row.longitude]);
    if (lastPosition && rows.some((row) => row.km !== null && row.km < 60)) points.push([lastPosition.latitude, lastPosition.longitude]);
    map.invalidateSize();
    if (points.length === 1) map.setView(points[0], 15);
    else map.fitBounds(points, { padding: [32, 32], maxZoom: 15 });
  }

  list.addEventListener("click", (event) => {
    const item = event.target.closest(".map-item");
    if (item) onToggle(item.dataset.id);
  });
  list.addEventListener("mouseover", (event) => {
    const item = event.target.closest(".map-item");
    if (item) markers.get(item.dataset.id)?.openTooltip();
  });
  list.addEventListener("mouseout", (event) => {
    const item = event.target.closest(".map-item");
    if (item) markers.get(item.dataset.id)?.closeTooltip();
  });
  locate.addEventListener("click", () => {
    if (!navigator.geolocation) {
      note.textContent = t("map.noGeolocation");
      return;
    }
    locate.disabled = true;
    note.textContent = t("map.locating");
    navigator.geolocation.getCurrentPosition((position) => {
      locate.disabled = false;
      lastPosition = { latitude: position.coords.latitude, longitude: position.coords.longitude };
      note.textContent = t("map.distanceNote");
      sortRows();
      paint();
      fit();
    }, () => {
      locate.disabled = false;
      note.textContent = t("map.denied");
    }, { enableHighAccuracy: false, timeout: 10000, maximumAge: 300000 });
  });

  return {
    update(items) {
      facilities = items.filter(hasCoordinates).map((item) => ({ id: String(item.id), name: String(item.name), latitude: Number(item.latitude), longitude: Number(item.longitude) }));
      sortRows();
      paint();
      ready.then(() => { paint(); fit(); });
    },
    refresh: paint,
    destroy() {
      map?.remove();
      map = null;
    },
  };
}
