import { locale, setMessage, t } from "./i18n.js";
import { api, errorMessage } from "./api.js";
import { drawRoute, gpsDateWindows, projectRoute, todayForDateInput } from "./gps-route.js";
import { openStreetMapUrl } from "./model.js";

const $ = (id) => document.getElementById(id);
const show = (id, visible) => { $(id).hidden = !visible; };
const message = (id, source, values) => setMessage($(id), source, values);
const text = (id, value) => { $(id).textContent = value; };
let vehicle;
let connected;
let points = [];
let route;
let selected = 0;
let timer;
let generation = 0;
let saving = false;

export function renderGpsHistory(current, visible, online) {
  const supported = visible && typeof current?.gps_history_enabled === "boolean";
  if (vehicle?.id !== (supported ? current.id : undefined)) {
    closeReplay();
    resetReplayDates();
    $("gps-history-dialog").close();
  }
  vehicle = supported ? current : undefined;
  connected = online;
  show("location-sidebar", supported);
  if (!supported) return;
  if (!vehicle.gps_history_enabled && !$("gps-replay").hidden) closeReplay();
  renderActions();
}

function renderActions() {
  const enabled = vehicle.gps_history_enabled;
  const hasConsent = Object.hasOwn(vehicle.state || {}, "gps_position");
  const action = $("gps-history-toggle");
  action.setAttribute("aria-label", t(enabled ? "Disable and delete history" : "Enable GPS history"));
  action.classList.toggle("gps-history-delete", enabled);
  action.disabled = saving || !connected || (!enabled && !hasConsent);
  show("gps-history-enable-label", !enabled);
  $("gps-history-delete-icon").toggleAttribute("hidden", !enabled);
  show("gps-replay-form", enabled);
}

function confirmSetting() {
  const enable = !vehicle.gps_history_enabled;
  const dialog = $("gps-history-dialog");
  dialog.dataset.enable = String(enable);
  message("gps-history-dialog-title", enable ? "Enable GPS history?" : "Delete GPS history?");
  message("gps-history-dialog-copy", enable
    ? "The selected server will keep shared GPS positions until the archive is cleared. You and the server operator can access them."
    : "This stops recording and permanently deletes this vehicle’s saved GPS positions.");
  message("gps-history-apply", enable ? "Enable history" : "Disable and delete");
  $("gps-history-apply").className = "btn " + (enable ? "btn-primary" : "btn-danger");
  message("gps-history-dialog-status", "");
  dialog.showModal();
}

async function saveSetting() {
  const dialog = $("gps-history-dialog");
  const id = vehicle.id;
  const enabled = dialog.dataset.enable === "true";
  saving = $("gps-history-apply").disabled = true;
  renderActions();
  try {
    const result = await api(`/v1/vehicles/${id}/gps-history`, { method: "PUT", body: JSON.stringify({ enabled }) });
    if (vehicle?.id !== id) return;
    vehicle.gps_history_enabled = result.enabled;
    if (!result.enabled) closeReplay();
    dialog.close();
  } catch (error) {
    if (vehicle?.id === id) message("gps-history-dialog-status", error.code === "gps_sharing_required"
      ? "Enable GPS sharing on the head unit first." : errorMessage(error));
  } finally {
    saving = $("gps-history-apply").disabled = false;
    if (vehicle) renderActions();
  }
}

function closeReplay() {
  generation++;
  resetTrace();
  show("gps-replay", false);
}

function resetTrace() {
  stopPlayback();
  points = [];
  route = undefined;
  show("gps-replay-readings", false);
  const canvas = $("gps-replay-track");
  canvas.getContext("2d").clearRect(0, 0, canvas.width, canvas.height);
  $("gps-replay-map").removeAttribute("href");
  text("gps-replay-point", "");
  $("gps-replay-time").removeAttribute("datetime");
  text("gps-replay-time", "");
  $("gps-replay-position").removeAttribute("aria-valuetext");
}

function resetReplayDates() {
  const today = todayForDateInput();
  for (const id of ["gps-replay-start", "gps-replay-end"]) {
    const input = $(id);
    input.max = input.value = today;
  }
}

async function loadReplay() {
  const request = ++generation;
  resetTrace();
  const start = $("gps-replay-start").value;
  const end = $("gps-replay-end").value;
  show("gps-replay", true);
  message("gps-replay-status", "Loading saved positions…");
  try {
    const saved = [];
    for (const bounds of gpsDateWindows(start, end)) {
      const range = new URLSearchParams(bounds);
      const response = await api(`/v1/vehicles/${vehicle.id}/gps-history?${range}`);
      if (request !== generation) return;
      if (!response.enabled) {
        vehicle.gps_history_enabled = false;
        closeReplay();
        renderActions();
        return;
      }
      saved.push(...response.points);
    }
    points = saved;
    message("gps-replay-status", saved.length ? (saved.length === 1 ? "{count} saved position." : "{count} saved positions.")
      : "No saved positions for these dates.", { count: saved.length });
    if (!points.length) return;
    route = projectRoute(points);
    $("gps-replay-position").max = points.length - 1;
    $("gps-replay-play").disabled = points.length < 2;
    show("gps-replay-readings", true);
    seek(0);
  } catch (error) {
    if (request === generation) message("gps-replay-status", errorMessage(error));
  }
}

function seek(index) {
  selected = index;
  const fix = points[index];
  const time = new Date(fix.observed_at).toLocaleString(locale());
  $("gps-replay-time").dateTime = fix.observed_at;
  text("gps-replay-time", time);
  text("gps-replay-point", `${fix.latitude_deg.toFixed(5)}, ${fix.longitude_deg.toFixed(5)}`);
  $("gps-replay-position").value = index;
  $("gps-replay-position").setAttribute("aria-valuetext", time);
  const url = openStreetMapUrl(fix);
  if (url) $("gps-replay-map").href = url;
  else $("gps-replay-map").removeAttribute("href");
  show("gps-replay-map", Boolean(url));
  paintTrace();
}

export function localizeGpsReplay() {
  if (points.length) seek(selected);
}

function paintTrace() {
  if (route) drawRoute($("gps-replay-track"), route, selected);
}

function stopPlayback() {
  clearInterval(timer);
  timer = undefined;
  message("gps-replay-play", "Play");
}

function togglePlayback() {
  if (timer) { stopPlayback(); return; }
  if (selected === points.length - 1) seek(0);
  message("gps-replay-play", "Pause");
  timer = setInterval(() => {
    seek(selected + 1);
    if (selected === points.length - 1) stopPlayback();
  }, 250);
}

export function initializeGpsHistory() {
  $("gps-history-toggle").addEventListener("click", confirmSetting);
  $("gps-history-apply").addEventListener("click", saveSetting);
  $("gps-replay-close").addEventListener("click", () => {
    closeReplay();
    $("gps-replay-form").querySelector("button").focus();
  });
  $("gps-replay-play").addEventListener("click", togglePlayback);
  $("gps-replay-position").addEventListener("input", (event) => {
    stopPlayback();
    seek(Number(event.target.value));
  });
  $("gps-replay-form").addEventListener("submit", (event) => { event.preventDefault(); loadReplay(); });
  new ResizeObserver(paintTrace).observe($("gps-replay-track"));
  new MutationObserver(paintTrace).observe(document.documentElement, {
    attributes: true, attributeFilter: ["data-bs-theme"],
  });
}
