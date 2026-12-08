import { setMessage, t } from "./i18n.js";
import { api } from "./api.js";

const $ = (id) => document.getElementById(id);
const MAP_ZOOM = 15;
const REFRESH_MS = 5 * 60 * 1000;
const schedule = { id: null, request: 0, refreshAt: Infinity };
let map;
let carMarker;
let hotspotLayer;
let position;
let hotspots = [];
let historyEnabled = false;
let longitudeAnchor;

function coordinates(fix) {
  const longitude = longitudeAnchor + (fix.longitude_deg - longitudeAnchor + 540) % 360 - 180;
  return [fix.latitude_deg, longitude];
}

function canMap(fix) {
  return fix && Math.abs(fix.latitude_deg) <= 85.05112878;
}

function createMap(center) {
  const L = window.L;
  longitudeAnchor = center.longitude_deg;
  map = L.map($("location-map"), { preferCanvas: true, scrollWheelZoom: false });
  setMessage($("location-map-error"), "Map tiles are unavailable.");
  map.setView(coordinates(center), MAP_ZOOM);
  map.attributionControl.setPrefix(false);
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a>',
    maxZoom: 19, referrerPolicy: "origin", keepBuffer: 0,
  }).on("tileerror", () => { $("location-map-error").hidden = false; })
    .on("tileload", () => { $("location-map-error").hidden = true; }).addTo(map);
  hotspotLayer = L.featureGroup().addTo(map);
  carMarker = L.circleMarker(coordinates(center), {
    radius: 8, color: "white", weight: 2, fillColor: "#1764df", fillOpacity: 1,
  }).bindTooltip(t("Vehicle"));
  localizeZoomControls();
}

function drawMap() {
  const center = position || hotspots[0];
  $("location-map").hidden = !center;
  $("location-center").hidden = !position;
  if (!center) { clearMap(); return; }
  if (!map) createMap(center);
  if (position) {
    const updated = coordinates(position);
    if (!carMarker.getLatLng().equals(updated)) carMarker.setLatLng(updated);
    if (!map.hasLayer(carMarker)) carMarker.addTo(map);
  } else carMarker.remove();
}

function clearMap() {
  map?.remove();
  map = undefined;
  carMarker = undefined;
  hotspotLayer = undefined;
  $("location-map-error").hidden = true;
}

function durationLabel(seconds) {
  const minutes = Math.floor(seconds / 60);
  const hours = Math.floor(minutes / 60);
  return hours ? t("{hours}h {minutes}m", { hours, minutes: minutes % 60 })
    : t("{minutes}m", { minutes });
}

function showHotspots(points, fit = false) {
  hotspots = points.filter(canMap);
  drawMap();
  hotspotLayer?.clearLayers();
  const buttons = hotspots.map((point) => {
    const duration = durationLabel(point.seconds);
    const marker = window.L.circleMarker(coordinates(point), {
      radius: 9 + 12 * Math.sqrt(point.seconds / hotspots[0].seconds), color: "#a84b11",
      weight: 2, fillColor: "#fb923c", fillOpacity: 0.6,
    }).bindTooltip(duration).addTo(hotspotLayer);
    const button = document.createElement("button");
    button.type = "button";
    button.className = "location-hotspot";
    const coordinate = document.createElement("span");
    coordinate.className = "location-hotspot-coordinate font-monospace";
    coordinate.textContent = `${point.latitude_deg.toFixed(5)}, ${point.longitude_deg.toFixed(5)}`;
    const time = document.createElement("strong");
    time.className = "location-hotspot-duration";
    time.textContent = duration;
    button.append(coordinate, time);
    button.addEventListener("click", () => {
      map.setView(marker.getLatLng(), MAP_ZOOM);
      marker.openTooltip();
    });
    return button;
  });
  $("location-hotspots-list").replaceChildren(...buttons);
  if (fit && hotspots.length) {
    const bounds = hotspotLayer.getBounds();
    if (position) bounds.extend(coordinates(position));
    map.fitBounds(bounds, { padding: [28, 28], maxZoom: MAP_ZOOM, animate: false });
  }
  if (position) carMarker.bringToFront();
}

async function loadHotspots(fit) {
  const request = ++schedule.request;
  const days = $("location-hotspots-days").value;
  const status = $("location-hotspots-status");
  schedule.refreshAt = Date.now() + REFRESH_MS;
  setMessage(status, "Loading hot spots…");
  try {
    const result = await api(`/v1/vehicles/${schedule.id}/gps-hotspots?days=${days}`);
    if (request !== schedule.request) return;
    showHotspots(result, fit);
    setMessage(status, hotspots.length ? "Estimated from recorded GPS fixes."
      : "No stops recorded for this period.");
  } catch {
    if (request === schedule.request) setMessage(status, "Hot spots are unavailable.");
  }
}

export function renderVehicleMap(vehicle, fix, visible, connected) {
  const id = visible ? vehicle?.id ?? null : null;
  const enabled = Boolean(id && vehicle.gps_history_enabled);
  position = id && canMap(fix) ? fix : null;
  if (schedule.id !== id || historyEnabled !== enabled) {
    if (schedule.id !== id) clearMap();
    schedule.id = id;
    schedule.request++;
    schedule.refreshAt = enabled ? 0 : Infinity;
    historyEnabled = enabled;
    showHotspots([]);
  }
  $("location-hotspots").hidden = !enabled;
  drawMap();
  if (id && fix && !map) {
    setMessage($("location-map-error"), "This latitude is outside the map’s coverage.");
    $("location-map-error").hidden = false;
  }
  if (enabled && connected && Date.now() >= schedule.refreshAt) {
    loadHotspots(!hotspots.length);
  }
}

function localizeZoomControls() {
  const container = $("location-map");
  for (const [direction, source] of [["in", "Zoom in"], ["out", "Zoom out"]]) {
    const button = container.querySelector(`.leaflet-control-zoom-${direction}`);
    button.title = t(source);
    button.setAttribute("aria-label", button.title);
  }
}

export function localizeVehicleMap() {
  if (!map) return;
  localizeZoomControls();
  carMarker.setTooltipContent(t("Vehicle"));
  if (hotspots.length) showHotspots(hotspots);
}

export function initializeVehicleMap() {
  $("location-center").addEventListener("click", () => map.setView(coordinates(position), MAP_ZOOM));
  $("location-hotspots-days").addEventListener("change", () => {
    showHotspots([]);
    loadHotspots(true);
  });
  new ResizeObserver(() => map?.invalidateSize({ pan: false })).observe($("location-map"));
}
