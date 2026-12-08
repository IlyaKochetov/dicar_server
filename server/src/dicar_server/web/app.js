import { initializeLocalization, locale, setMessage, t } from "./i18n.js";
import { api, clearSession, errorMessage, hasSession, signIn } from "./api.js";
import { appendHistory, availability, demoVehicle, fresh, gpsFix, parsePairing, temperatureStep, usesEvView, vehicleDisplayName } from "./model.js";
import { renderCards, renderOverview, sourceLabel, telemetryValue } from "./dashboard.js";
import { initializeGpsHistory, localizeGpsReplay, renderGpsHistory } from "./gps-history.js";
import { initializeVehicleMap, localizeVehicleMap, renderVehicleMap } from "./location-map.js";
import { decodeImageFile, decodeSource } from "./qr.js";
import { openVehicleProfile, renderVehicleIdentity, renderVehicleImage, renderVehicleProfile, vehicleProfileSubmission } from "./vehicle-profile.js";

const $ = (id) => document.getElementById(id);
const text = (id, value) => { $(id).textContent = value; };
const message = (id, source, values) => setMessage($(id), source, values);
const show = (id, visible) => { $(id).hidden = !visible; };
const state = { demo: false, vehicle: null, vehicles: [], selected: null, tab: "overview",
  connected: navigator.onLine, pending: false, target: null, dirty: false, epoch: 0, history: [], serverBusy: false };
let pollTimer;
let refreshTask;
let toastTimer;
let installPrompt;
let camera;
let cameraGeneration = 0;
let scanTimer;
let pairDeadline = 0;
let pairGeneration = 0;
const headings = { overview: "Overview", cards: "Telemetry", server: "Manage vehicle" };
const displayPreferences = new Map();
const displayKey = (vehicle) => "dicar-telemetry-view-" + vehicle.id;
let serverAction;

function toast(source, values) {
  message("toast", source, values);
  show("toast", true);
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => show("toast", false), 6000);
}

function switchTab(tab) {
  state.tab = tab;
  message("page-title", headings[tab]);
  document.querySelectorAll("[data-tab]").forEach((button) => {
    const active = button.dataset.tab === tab;
    button.classList.toggle("active", active);
    if (active) button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
  });
  renderView();
  renderLocation();
}

function renderView() {
  for (const section of document.querySelectorAll("[data-view]")) {
    section.hidden = section.dataset.view !== state.tab;
  }
  const telemetryTab = state.tab !== "server";
  const data = state.vehicle?.state;
  const evOnly = renderDisplay(state.vehicle, telemetryTab);
  show("empty-state", telemetryTab && !state.vehicle && state.connected);
  show("telemetry-waiting", telemetryTab && Boolean(state.vehicle) && !data);
  if (!telemetryTab) return;
  show(state.tab + "-view", Boolean(data));
  if (!data) return;
  if (state.tab === "overview") renderOverview(data, state.history, evOnly);
  else renderCards(data, evOnly);
}

function renderDisplay(vehicle, telemetryTab) {
  const display = vehicleDisplay(vehicle);
  const evOnly = usesEvView(vehicle, display);
  $("telemetry-view").value = display;
  show("ev-view-badge", Boolean(vehicle) && telemetryTab && evOnly);
  return evOnly;
}

function vehicleDisplay(vehicle) {
  if (!vehicle) return "auto";
  const key = displayKey(vehicle);
  if (displayPreferences.has(key)) return displayPreferences.get(key);
  let saved;
  try { saved = localStorage.getItem(key); }
  catch { /* Display settings still work for this session. */ }
  const display = saved === "ev" || saved === "full" ? saved : "auto";
  displayPreferences.set(key, display);
  return display;
}

function changeVehicleDisplay(event) {
  if (!state.vehicle) return;
  const key = displayKey(state.vehicle);
  const display = event.target.value;
  displayPreferences.set(key, display);
  try { localStorage.setItem(key, display); }
  catch { /* Display settings still work for this session. */ }
  renderView();
}

function reset() {
  state.epoch += 1;
  clearTimeout(pollTimer);
  stopCamera();
  pairDeadline = 0;
  document.querySelectorAll("dialog[open]").forEach((dialog) => dialog.close());
  Object.assign(state, { vehicle: null, vehicles: [], selected: null, pending: false,
    target: null, dirty: false, demo: false, connected: navigator.onLine, history: [], serverBusy: false });
  renderLocation();
  message("command-status", "");
  text("account-email", "—");
  renderVehicles();
}

function showLogin() {
  reset();
  document.querySelector(".skip-link").href = "#auth-main";
  show("auth-view", true);
  show("app-view", false);
  $("password").value = "";
  history.replaceState(null, "", "/");
}

async function openDashboard(demo = false) {
  reset();
  document.querySelector(".skip-link").href = "#main";
  state.demo = demo;
  show("auth-view", false);
  show("app-view", true);
  show("demo-banner", demo);
  show("connection-pill", !demo);
  show("refresh-button", !demo);
  show("freshness-label", !demo);
  message("trends-period", demo ? "Sample history" : "Current session");
  show("network-banner", false);
  message("network-banner", "Connection lost. Showing the last received state.");
  text("server-origin", location.origin);
  message("server-transport", location.protocol === "https:" ? "Same-origin HTTPS" : "Local development (HTTP)");
  if (demo) {
    state.vehicle = demoVehicle();
    state.vehicles = [state.vehicle];
    state.selected = "demo";
    state.history = demoHistory(state.vehicle);
    state.target = state.vehicle.state.driver_target_c;
    renderVehicles();
    text("account-email", t("Demo (sample data)"));
    message("logout-button", "Exit demo");
  } else {
    message("logout-button", "Sign out");
    loadAccount(state.epoch);
  }
  switchTab("overview");
  renderVehicle();
  if (!demo) await refresh();
  schedulePoll();
}

async function loadAccount(epoch) {
  try {
    const account = await api("/v1/me");
    if (epoch !== state.epoch) return;
    text("account-email", account.email);
  } catch (error) {
    if (epoch === state.epoch) toast(errorMessage(error));
  }
}

function renderVehicles() {
  const selected = state.vehicles.find((vehicle) => vehicle.id === state.selected);
  text("vehicle-select-name", vehicleDisplayName(selected));
  renderVehicleImage($("vehicle-select-image"), selected);
  renderVehicleIdentity(selected);
  $("vehicle-select").disabled = state.pending || state.serverBusy || state.vehicles.length < 2;
}

function vehicleOption(vehicle) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "list-group-item list-group-item-action d-flex align-items-center gap-3";
  button.dataset.vehicleId = vehicle.id;
  if (vehicle.id === state.selected) button.setAttribute("aria-current", "true");

  const thumbnail = document.createElement("img");
  thumbnail.className = "vehicle-thumbnail";
  thumbnail.alt = "";
  renderVehicleImage(thumbnail, vehicle);

  const label = document.createElement("span");
  label.textContent = vehicleDisplayName(vehicle);
  if (vehicle.model) {
    const model = document.createElement("small");
    model.className = "d-block text-body-secondary";
    model.textContent = `${vehicle.model.brand} ${vehicle.model.name}`;
    label.append(model);
  }
  button.append(thumbnail, label);
  return button;
}

function renderConnection() {
  const vehicle = state.vehicle;
  const { live, online } = connectionState(vehicle);
  const pill = $("connection-pill");
  pill.classList.toggle("text-bg-success", live);
  pill.classList.toggle("text-bg-warning", Boolean(online && !live));
  pill.classList.toggle("text-bg-secondary", !online);
  message("connection-label", connectionLabel(online, live));
  text("freshness-label", freshnessLabel(vehicle?.observed_at, live));
  const source = sourceLabel(vehicle?.state?.source);
  message("source-label", source);
  show("network-banner", !state.connected && !state.demo);
  renderLocation();
}

function connectionState(vehicle) {
  if (state.demo) return { live: true, online: true };
  return { live: state.connected && fresh(vehicle), online: state.connected && vehicle?.online };
}

function connectionLabel(online, live) {
  if (state.demo) return "Sample vehicle";
  if (!state.connected) return "Disconnected";
  if (!state.vehicle) return "No vehicle paired";
  if (!online) return "Head unit offline";
  return live ? "Connected" : "Stale data";
}

function freshnessLabel(observedAt, live) {
  const stamp = Date.parse(observedAt);
  if (Number.isFinite(stamp)) {
    const seconds = Math.max(0, Math.round((Date.now() - stamp) / 1000));
    const age = seconds < 60 ? t("{seconds}s ago", { seconds })
      : t("{minutes}m ago", { minutes: Math.floor(seconds / 60) });
    return t(live ? "Updated {age}" : "Last observation {age}", { age });
  }
  return t("Waiting for telemetry");
}

function renderLocation() {
  const vehicle = state.vehicle?.id === state.selected ? state.vehicle : null;
  const fix = gpsFix(vehicle, state.connected);
  const visible = state.tab === "overview" && !document.hidden;
  show("location-reading", Boolean(fix));
  show("location-unavailable", !fix);
  if (fix) {
    message("location-status", state.demo ? "Sample position" : fix.live ? "Live position" : "Last known position");
    $("location-status").dataset.live = String(!state.demo && fix.live);
    const coordinates = `${fix.latitude_deg.toFixed(5)}, ${fix.longitude_deg.toFixed(5)}`;
    if ($("location-coordinates").textContent !== coordinates) text("location-coordinates", coordinates);
    const distance = telemetryValue(fix.accuracy_m, "m", 0);
    message("location-accuracy", fix.accuracy_m == null ? "" : "Accuracy ±{distance}", { distance });
    $("location-observed").dateTime = fix.observed_at;
    text("location-observed", new Date(fix.observed_at).toLocaleString(locale()));
  } else {
    message("location-unavailable", vehicle?.state?.gps_position === null
      ? "Waiting for a GPS fix from the head unit."
      : "Enable Share GPS position on the head unit and grant Android location permission.");
    message("location-status", "");
    message("location-accuracy", "");
    text("location-coordinates", "");
    text("location-observed", "");
    $("location-observed").removeAttribute("datetime");
  }
  renderVehicleMap(vehicle, fix, visible, state.connected);
  renderGpsHistory(vehicle, visible, state.connected);
}

async function copyCoordinates() {
  const coordinates = $("location-coordinates");
  try {
    await navigator.clipboard.writeText(coordinates.textContent);
    toast("Coordinates copied.");
  } catch {
    const range = document.createRange();
    range.selectNodeContents(coordinates);
    window.getSelection().removeAllRanges();
    window.getSelection().addRange(range);
    toast("Coordinates selected. Use your device’s Copy command.");
  }
}

function renderClimate(data) {
  if (!state.dirty) state.target = data.driver_target_c ?? null;
  text("target-temperature", telemetryValue(state.target, "°C"));
  const power = $("climate-power");
  power.setAttribute("aria-pressed", String(data.climate_on === true));
  power.setAttribute("aria-label", t(data.climate_on ? "Turn climate off" : "Turn climate on"));
  $("auto-button").setAttribute("aria-pressed", String(data.climate_auto === true));
  message("auto-button", data.climate_auto ? "Auto climate on" : "Auto climate");
  updateControls();
}

function controlReason() {
  if (state.demo) return state.pending ? "Previewing the control…" : "Demo controls only. No commands are sent to a vehicle.";
  if (state.vehicle?.capabilities?.remote_enabled === false) {
    return "Read-only telemetry. This head unit has remote vehicle controls disabled.";
  }
  if (state.serverBusy) return "Waiting for the server change to finish…";
  return availability(state.vehicle, state.connected, state.pending);
}

function canControl(action) {
  if (state.pending) return false;
  if (!state.demo && controlReason()) return false;
  return state.vehicle?.capabilities?.actions?.includes(action) === true;
}

function updateControls() {
  const caps = state.vehicle?.capabilities;
  const actions = caps?.remote_enabled ? (caps.actions ?? []) : [];
  const temperature = actions.includes("climate.temperature");
  show("climate-power", actions.includes("climate.power"));
  show("auto-button", actions.includes("climate.auto"));
  show("climate-target", temperature);
  show("temperature-apply", temperature);
  show("climate-actions", temperature || actions.includes("climate.auto"));
  $("climate-power").disabled = !canControl("climate.power");
  $("auto-button").disabled = !canControl("climate.auto");
  updateTemperatureControls(caps);
  message("control-reason", controlReason() ||
    (caps?.actions?.length ? "Available while parked. Your head unit checks every command." : "No remote climate capabilities reported."));
  updateServerControls();
}

function updateServerControls() {
  const canManage = canManageVehicle();
  $("vehicle-profile-edit").disabled = !canManage;
  $("sharing-button").disabled = !canManage;
  $("unpair-button").disabled = !canManage;
}

function canManageVehicle() {
  return Boolean(state.vehicle && state.connected && !state.demo && !state.serverBusy && !state.pending);
}

function updateTemperatureControls(caps) {
  const temperature = canControl("climate.temperature");
  $("temp-minus").disabled = !temperature || state.target === caps?.temperature_min_c;
  $("temp-plus").disabled = !temperature || state.target === caps?.temperature_max_c;
  $("temperature-apply").disabled = !temperature || !state.dirty || state.target == null;
}

function renderVehicle() {
  const data = state.vehicle?.state || {};
  renderConnection();
  renderView();
  renderClimate(data);
  renderServer();
}

function demoHistory(vehicle) {
  const power = [0, 4.5, 23, 18, 30, 11, -9, -18, -6.2, 0];
  const rpm = [0, 300, 2400, 2200, 2850, 1400, 1200, 750, 400, 0];
  return power.reduce((history, value, index) => {
    const observed = Date.parse(vehicle.observed_at) - (power.length - 1 - index) * 5000;
    return appendHistory(history, { observed_at: new Date(observed).toISOString(),
      state: { source: "mock", power_kw: value, motor_rpm_front: rpm[index], soc_percent: index < 3 ? 69 : 68,
        electric_range_km: 292 - Math.min(2, Math.floor(index / 3)) } });
  }, []);
}

function remoteLabel(vehicle) {
  if (state.demo) return "Sample controls";
  const remote = vehicle.capabilities?.remote_enabled;
  if (remote == null) return "Unknown";
  return remote ? "Enabled by head unit" : "Read-only telemetry";
}

function renderServer() {
  const vehicle = state.vehicle;
  renderVehicleProfile(vehicle);
  show("paired-panel", Boolean(vehicle));
  message("pairing-summary", vehicle
    ? "Start pairing on a head unit to add it to this account."
    : "No vehicle paired. Start pairing on your head unit, then claim its code here.");
  $("pair-open").disabled = state.demo || state.serverBusy;
  if (!vehicle) return;
  message("remote-access", remoteLabel(vehicle));
  message("sharing-status", vehicle.extended_sharing_enabled ? "Enabled" : "Off");
  message("sharing-button", vehicle.extended_sharing_enabled ? "Disable extended sharing" : "Enable extended sharing");
}

async function saveVehicleProfile(event) {
  event.preventDefault();
  if (!canManageVehicle()) return;
  const { id, changes } = vehicleProfileSubmission();
  const dialog = $("vehicle-profile-dialog");
  if (state.vehicle.id !== id) return;
  if (!Object.keys(changes).length) {
    dialog.close();
    return;
  }

  const epoch = ++state.epoch;
  state.serverBusy = true;
  $("vehicle-profile-save").disabled = true;
  message("vehicle-profile-status", "");
  renderVehicles();
  updateControls();
  try {
    const profile = await api("/v1/vehicles/" + id, { method: "PATCH", body: JSON.stringify(changes) });
    if (epoch !== state.epoch) return;
    Object.assign(state.vehicle, profile);
    state.vehicles = state.vehicles.map((vehicle) => vehicle.id === id ? { ...vehicle, ...profile } : vehicle);
    renderServer();
    dialog.close();
    toast("Vehicle profile saved.");
  } catch (error) {
    if (epoch === state.epoch) {
      if (dialog.open) message("vehicle-profile-status", errorMessage(error));
      else toast(errorMessage(error));
    }
  } finally {
    if (epoch === state.epoch) {
      state.serverBusy = false;
      $("vehicle-profile-save").disabled = false;
      renderVehicles();
      renderServer();
      updateControls();
      schedulePoll();
    }
  }
}

function confirmServerAction(remove) {
  const vehicle = state.vehicle;
  const enable = !vehicle.extended_sharing_enabled;
  serverAction = { id: vehicle.id, remove, enable };
  message("server-confirm-title", remove ? "Remove vehicle?" : enable ? "Enable extended sharing?" : "Disable extended sharing?");
  message("server-confirm-note", remove
    ? "{name} will be disconnected. Its server credential and latest telemetry snapshot will be removed."
    : enable ? "The server can receive trip and altitude readings after you also grant consent on the head unit."
      : "The server will remove extended readings from its latest snapshot.", { name: vehicle.display_name });
  message("server-confirm-apply", remove ? "Remove vehicle" : enable ? "Enable sharing" : "Disable sharing");
  message("server-confirm-status", "");
  $("server-confirm-apply").disabled = false;
  $("server-confirm").showModal();
}

async function applyServerAction() {
  if (!serverAction || !canManageVehicle()) return;
  const { id, remove, enable } = serverAction;
  if (state.vehicle?.id !== id) return;
  const epoch = ++state.epoch;
  state.serverBusy = true;
  $("server-confirm-apply").disabled = true;
  message("server-confirm-status", "Waiting for the server…");
  renderVehicles();
  updateControls();
  try {
    const path = "/v1/vehicles/" + id;
    if (remove) await api(path, { method: "DELETE" });
    else await api(path + "/sharing", { method: "PUT", body: JSON.stringify({ extended_sharing_enabled: enable }) });
    if (epoch !== state.epoch) return;
    commitServerAction(id, remove, enable);
    renderVehicle();
    $("server-confirm").close();
    toast(remove ? "Vehicle removed." : "Extended sharing updated.");
  } catch (error) {
    if (epoch === state.epoch) {
      message("server-confirm-status", errorMessage(error));
      if (!$("server-confirm").open) toast(errorMessage(error));
    }
  } finally {
    if (epoch === state.epoch) {
      state.serverBusy = false;
      $("server-confirm-apply").disabled = false;
      renderVehicles();
      renderServer();
      updateControls();
      await refresh();
      schedulePoll();
    }
  }
}

function commitServerAction(id, remove, enable) {
  if (!remove) {
    state.vehicle.extended_sharing_enabled = enable;
    if (!enable && state.vehicle.state) {
      const { altitude_m, trip_distance_km, trip_electric_kwh_per_100km, trip_fuel_l_per_100km, ...basic } = state.vehicle.state;
      state.vehicle.state = basic;
    }
    return;
  }
  state.vehicle = null;
  state.vehicles = state.vehicles.filter((vehicle) => vehicle.id !== id);
  selectAvailableVehicle(state.vehicles);
  renderVehicles();
}

function restoreRefreshInterval() {
  const input = $("refresh-interval");
  const original = input.value;
  try { input.value = localStorage.getItem("dicar-refresh-interval") ?? original; }
  catch { /* Refresh settings still work for this session. */ }
  if (!input.value) input.value = original;
  input.addEventListener("change", () => {
    try { localStorage.setItem("dicar-refresh-interval", input.value); }
    catch { /* Refresh settings still work for this session. */ }
    schedulePoll();
  });
}

async function refresh({ feedback = false } = {}) {
  if (!canPoll()) return;
  if (refreshTask?.epoch === state.epoch) return;
  const task = { epoch: state.epoch };
  refreshTask = task;
  $("refresh-button").disabled = true;
  if (feedback) {
    $("refresh-button").setAttribute("aria-busy", "true");
    toast("Checking latest telemetry…");
  }
  const previousObservation = state.vehicle?.observed_at;
  try {
    const vehicles = await api("/v1/vehicles");
    if (task.epoch !== state.epoch) return;
    state.vehicles = vehicles;
    selectAvailableVehicle(vehicles);
    await refreshSelectedVehicle(task.epoch);
    if (feedback && task.epoch === state.epoch) {
      toast(state.vehicle?.observed_at === previousObservation && state.vehicle
        ? "Latest snapshot checked. No newer telemetry from the head unit yet."
        : "Vehicle status refreshed.");
    }
  } catch (error) {
    if (task.epoch !== state.epoch) return;
    handleRefreshError(error);
    if (feedback) toast(errorMessage(error));
  } finally {
    if (refreshTask === task) {
      refreshTask = null;
      $("refresh-button").disabled = false;
      $("refresh-button").removeAttribute("aria-busy");
    }
  }
}

async function refreshSelectedVehicle(epoch) {
  const selected = state.selected;
  const path = `/v1/vehicles/${selected}`;
  const [detail, snapshot] = selected ? await Promise.all([api(path), api(path + "/state")]) : [null, null];
  if (epoch !== state.epoch || selected !== state.selected) return;
  const vehicle = detail ? { ...detail, ...snapshot } : null;
  state.vehicle = vehicle;
  if (vehicle) state.history = appendHistory(state.history, vehicle);
  state.connected = true;
  renderVehicles();
  renderVehicle();
  show("network-banner", false);
  checkPairing(state.vehicles);
}

function selectAvailableVehicle(vehicles) {
  if (vehicles.some((vehicle) => vehicle.id === state.selected)) return;
  state.selected = vehicles[0]?.id || null;
  state.history = [];
  state.target = null;
  state.dirty = false;
}

function handleRefreshError(error) {
  state.connected = false;
  if (error.status === 404) state.selected = null;
  renderConnection();
  updateControls();
  renderServer();
  show("empty-state", false);
  message("network-banner", state.vehicle ? "Connection lost. Showing the last received state." : errorMessage(error));
}

function schedulePoll() {
  clearTimeout(pollTimer);
  if (!canPoll()) return;
  pollTimer = setTimeout(async () => { await refresh(); schedulePoll(); }, Number($("refresh-interval").value) * 1000);
}

function canPoll() {
  return !state.demo && !state.serverBusy && hasSession() && !document.hidden;
}

function adjustTemperature(direction) {
  if (!canControl("climate.temperature")) return;
  state.target = temperatureStep(state.target, direction, state.vehicle.capabilities);
  state.dirty = true;
  renderClimate(state.vehicle.state || {});
}

const resultLabels = {
  accepted: "Accepted by server. Waiting for the head unit…",
  delivered: "Delivered. Waiting for the head unit’s result…",
  confirmed: "Confirmed by your head unit.",
  sent_unconfirmed: "Sent, but execution was not confirmed by the head unit.",
  rejected: "Your head unit rejected the command.",
  unsupported: "Your head unit does not support this command.",
  failed: "The command failed. No automatic retry was made.",
  expired: "The command expired. No automatic retry was made.",
};

async function awaitCommand(result, vehicleId, epoch) {
  const deadline = Date.parse(result.expires_at) + 2000;
  while (["accepted", "delivered"].includes(result.status)) {
    message("command-status", resultLabels[result.status]);
    if (Date.now() > deadline) {
      message("command-status", "Result unavailable. Check your car before sending another command.");
      return;
    }
    await new Promise((resolve) => setTimeout(resolve, 1200));
    if (epoch !== state.epoch) return;
    result = await api(`/v1/vehicles/${vehicleId}/commands/${result.command_id}`);
    if (epoch !== state.epoch) return;
  }
  message("command-status", resultLabels[result.status] || "Result unavailable.");
  if (result.status === "confirmed") state.dirty = false;
}

async function sendCommand(action, parameters) {
  if (!canControl(action)) return;
  if (state.demo) {
    previewCommand(action, parameters);
    return;
  }
  const epoch = state.epoch;
  const vehicleId = state.selected;
  state.pending = true;
  $("vehicle-select").disabled = true;
  updateControls();
  message("command-status", "Sending to your head unit…");
  try {
    const result = await api(`/v1/vehicles/${vehicleId}/commands`, {
      method: "POST", headers: { "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify({ action, parameters }),
    });
    if (epoch === state.epoch) await awaitCommand(result, vehicleId, epoch);
  } catch (error) {
    if (epoch === state.epoch) message("command-status", "{error} No command will be queued or automatically retried.", { error: () => t(errorMessage(error)) });
  } finally {
    if (epoch === state.epoch) {
      state.pending = false;
      renderVehicles();
      updateControls();
      await refresh();
    }
  }
}

function previewCommand(action, parameters) {
  const data = state.vehicle.state;
  if (action === "climate.power") data.climate_on = parameters.enabled;
  if (action === "climate.auto") data.climate_auto = parameters.enabled;
  if (action === "climate.temperature") data.driver_target_c = parameters.celsius;
  state.dirty = false;
  renderClimate(data);
  message("command-status", "Demo updated. No command was sent to a vehicle.");
}

function openPairing() {
  if (state.demo || state.serverBusy) return;
  $("pair-form").reset();
  $("pair-submit").disabled = false;
  message("pair-status", "");
  show("pair-countdown", false);
  pairDeadline = 0;
  $("pair-dialog").showModal();
}

function checkPairing(vehicles) {
  if (!pairDeadline) return;
  if (vehicles.some((vehicle) => !pairKnownIds.has(vehicle.id))) {
    pairDeadline = 0;
    $("pair-dialog").close();
    toast("Head unit paired.");
  } else if (Date.now() >= pairDeadline) {
    pairDeadline = 0;
    message("pair-status", "No new vehicle appeared yet. Check the head unit; start a new pairing if its code expired.");
    $("pair-submit").disabled = false;
    show("pair-countdown", false);
  }
}

function renderPairCountdown() {
  if (!pairDeadline) return;
  const seconds = Math.max(0, Math.ceil((pairDeadline - Date.now()) / 1000));
  if (!seconds) {
    checkPairing(state.vehicles);
    return;
  }
  show("pair-countdown", true);
  message("pair-countdown", "Waiting for approval (up to {seconds}s)", { seconds });
}

let pairKnownIds = new Set();
async function claimPairing(event) {
  event.preventDefault();
  const epoch = state.epoch;
  const generation = pairGeneration;
  $("pair-submit").disabled = true;
  message("pair-status", "");
  try {
    const { id, secret } = parsePairing($("pair-link").value, location.origin);
    pairKnownIds = new Set(state.vehicles.map((vehicle) => vehicle.id));
    await api(`/v1/pairings/${id}/claim`, { method: "POST", body: JSON.stringify({ qr_secret: secret }) });
    if (epoch !== state.epoch || generation !== pairGeneration || !$("pair-dialog").open) return;
    $("pair-link").value = "";
    stopCamera();
    message("pair-status", "Pairing claimed. Approve this account on your head unit.");
    pairDeadline = Date.now() + 120000;
    renderPairCountdown();
    schedulePoll();
  } catch (error) {
    if (epoch === state.epoch && generation === pairGeneration && $("pair-dialog").open) {
      message("pair-status", errorMessage(error));
      $("pair-submit").disabled = false;
    }
  }
}

function stopCamera() {
  cameraGeneration += 1;
  clearTimeout(scanTimer);
  camera?.getTracks().forEach((track) => track.stop());
  camera = null;
  $("scanner").srcObject = null;
  show("scanner", false);
  show("scan-stop", false);
}

function acceptQRCode(value) {
  parsePairing(value, location.origin);
  $("pair-link").value = value;
  stopCamera();
  message("pair-status", "QR code read. Tap Connect head unit to continue.");
}

async function readPairingImage(file) {
  stopCamera();
  const generation = cameraGeneration;
  message("pair-status", "Reading QR image…");
  try {
    const value = await decodeImageFile(file);
    if (generation !== cameraGeneration || !$("pair-dialog").open) return;
    if (!value) throw new Error("No QR code found. Choose a clear image with the entire code visible.");
    acceptQRCode(value);
  } catch (error) {
    if (generation === cameraGeneration) message("pair-status", errorMessage(error));
  }
}

async function pasteQRImage() {
  const generation = cameraGeneration;
  if (!navigator.clipboard?.read) {
    message("pair-status", "Paste an image into the pairing field using your browser’s Paste command, or choose Upload image.");
    $("pair-link").focus();
    return;
  }
  try {
    const items = await navigator.clipboard.read();
    if (generation !== cameraGeneration || !$("pair-dialog").open) return;
    for (const item of items) {
      const type = item.types.find((value) => value.startsWith("image/"));
      if (type) { await readPairingImage(await item.getType(type)); return; }
    }
    message("pair-status", "Your clipboard has no image. Copy the QR image or choose Upload image.");
  } catch {
    message("pair-status", "Clipboard access unavailable. Paste directly into the pairing field or choose Upload image.");
  }
}

function scanFrame() {
  if (!camera || !$("pair-dialog").open) return;
  try {
    const value = decodeSource($("scanner"));
    if (value) {
      acceptQRCode(value);
      return;
    }
    scanTimer = setTimeout(scanFrame, 350);
  } catch (error) {
    stopCamera();
    message("pair-status", errorMessage(error));
  }
}

async function startCamera() {
  stopCamera();
  const generation = cameraGeneration;
  $("scan-button").disabled = true;
  try {
    if (!navigator.mediaDevices?.getUserMedia) {
      throw new Error("Camera access needs HTTPS and a supported browser. You can upload or paste a QR image instead.");
    }
    const stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" }, audio: false });
    if (generation !== cameraGeneration || document.hidden || !$("pair-dialog").open) {
      stream.getTracks().forEach((track) => track.stop());
      return;
    }
    camera = stream;
    $("scanner").srcObject = stream;
    show("scanner", true);
    show("scan-stop", true);
    await $("scanner").play();
    scanFrame();
  } catch (error) {
    stopCamera();
    const messages = {
      NotAllowedError: "Camera permission was denied. Allow camera access, or upload/paste the QR image.",
      NotFoundError: "No camera found. Upload or paste the QR image instead.",
      NotReadableError: "The camera is busy. Close other camera apps, or upload/paste the QR image.",
    };
    message("pair-status", messages[error.name] || errorMessage(error));
  } finally {
    $("scan-button").disabled = false;
  }
}

async function install() {
  if (matchMedia("(display-mode: standalone)").matches || navigator.standalone) {
    toast("DiCar is already running as an installed app.");
    return;
  }
  if (installPrompt) {
    await installPrompt.prompt();
    installPrompt = null;
  } else $("install-dialog").showModal();
}

async function logout() {
  if (state.demo) { showLogin(); return; }
  $("logout-button").disabled = true;
  try {
    await api("/v1/auth/logout", { method: "POST" });
    clearSession();
    showLogin();
  } catch (error) {
    toast("{error} Sign-out could not be confirmed. Reconnect and try again.", { error: () => t(errorMessage(error)) });
  } finally { $("logout-button").disabled = false; }
}

$("login-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  $("login-submit").disabled = true;
  message("login-error", "");
  try {
    await signIn($("email").value.trim(), $("password").value);
    $("password").value = "";
    await openDashboard();
  } catch (error) { message("login-error", errorMessage(error)); }
  finally { $("login-submit").disabled = false; }
});

$("demo-enter").addEventListener("click", () => openDashboard(true));
$("demo-exit").addEventListener("click", showLogin);
$("logout-button").addEventListener("click", logout);
$("settings-button").addEventListener("click", () => $("settings-dialog").showModal());
$("vehicle-profile-edit").addEventListener("click", () => openVehicleProfile(state.vehicle));
$("vehicle-profile-form").addEventListener("submit", saveVehicleProfile);
$("sharing-button").addEventListener("click", () => confirmServerAction(false));
$("unpair-button").addEventListener("click", () => confirmServerAction(true));
$("server-confirm-apply").addEventListener("click", applyServerAction);
$("refresh-button").addEventListener("click", async () => {
  if (state.demo) { toast("Demo preview. Sign in to receive live readings."); return; }
  await refresh({ feedback: true });
  schedulePoll();
});
$("location-copy").addEventListener("click", copyCoordinates);
$("vehicle-select").addEventListener("click", () => {
  $("vehicle-select-options").replaceChildren(...state.vehicles.map(vehicleOption));
  $("vehicle-select-dialog").showModal();
  $("vehicle-select-options").querySelector('[aria-current="true"]')?.focus();
});
$("vehicle-select-options").addEventListener("click", async (event) => {
  const id = event.target.closest("[data-vehicle-id]")?.dataset.vehicleId;
  if (!id) return;
  $("vehicle-select-dialog").close();
  if (id === state.selected || !state.vehicles.some((vehicle) => vehicle.id === id)) return;
  state.selected = id;
  state.vehicle = null;
  state.history = [];
  state.target = null;
  state.dirty = false;
  state.epoch += 1;
  message("command-status", "");
  renderVehicles();
  renderVehicle();
  await refresh();
  schedulePoll();
});
document.querySelectorAll("[data-tab]").forEach((button) => {
  button.addEventListener("click", () => {
    switchTab(button.dataset.tab);
    $("page-title").focus({ preventScroll: true });
    window.scrollTo({ top: 0 });
  });
});
$("telemetry-view").addEventListener("change", changeVehicleDisplay);
$("climate-power").addEventListener("click", () => sendCommand("climate.power", { enabled: state.vehicle.state?.climate_on !== true }));
$("auto-button").addEventListener("click", () => sendCommand("climate.auto", { enabled: state.vehicle.state?.climate_auto !== true }));
$("temp-minus").addEventListener("click", () => adjustTemperature(-1));
$("temp-plus").addEventListener("click", () => adjustTemperature(1));
$("temperature-apply").addEventListener("click", () => sendCommand("climate.temperature", { zone: "driver", celsius: state.target }));
for (const id of ["pair-open", "empty-pair"]) $(id).addEventListener("click", openPairing);
$("pair-form").addEventListener("submit", claimPairing);
$("scan-button").addEventListener("click", startCamera);
$("scan-stop").addEventListener("click", stopCamera);
$("qr-upload-button").addEventListener("click", () => $("qr-image").click());
$("qr-image").addEventListener("change", (event) => {
  const file = event.target.files[0];
  event.target.value = "";
  if (file) readPairingImage(file);
});
$("qr-paste-button").addEventListener("click", pasteQRImage);
$("pair-dialog").addEventListener("paste", (event) => {
  const file = [...(event.clipboardData?.files || [])].find((item) => item.type.startsWith("image/"));
  if (!file) return;
  event.preventDefault();
  readPairingImage(file);
});
$("pair-dialog").addEventListener("close", () => {
  pairGeneration += 1;
  stopCamera();
  pairDeadline = 0;
  $("pair-link").value = "";
});
document.querySelectorAll(".dialog-close").forEach((button) => button.addEventListener("click", () => button.closest("dialog").close()));
document.querySelectorAll(".install-trigger").forEach((button) => button.addEventListener("click", install));
window.addEventListener("beforeinstallprompt", (event) => { event.preventDefault(); installPrompt = event; });
window.addEventListener("appinstalled", () => { installPrompt = null; toast("DiCar is now on your home screen."); });
window.addEventListener("dicar-session-expired", () => { showLogin(); message("login-error", "Your session has ended. Please sign in again."); });
window.addEventListener("offline", () => {
  state.connected = false;
  clearTimeout(pollTimer);
  if (!$("app-view").hidden) {
    message("network-banner", "Connection lost. Showing the last received state.");
    renderConnection();
    updateControls();
    renderServer();
  }
});
window.addEventListener("online", async () => { await refresh(); schedulePoll(); });
document.addEventListener("visibilitychange", async () => {
  clearTimeout(pollTimer);
  if (document.hidden) { stopCamera(); renderLocation(); }
  else { renderConnection(); updateControls(); await refresh(); schedulePoll(); }
});
setInterval(() => {
  if (!$("app-view").hidden && !document.hidden) {
    renderConnection();
    updateControls();
    renderPairCountdown();
  }
}, 1000);

if ("serviceWorker" in navigator && window.isSecureContext) {
  navigator.serviceWorker.register("/sw.js", { scope: "/", updateViaCache: "none" })
    .catch(() => toast("Offline setup is unavailable. DiCar still works while connected."));
}
restoreRefreshInterval();
initializeGpsHistory();
initializeVehicleMap();
initializeLocalization(() => {
  if ($("app-view").hidden) return;
  if (state.demo) text("account-email", t("Demo (sample data)"));
  renderVehicles();
  renderVehicle();
  localizeVehicleMap();
  localizeGpsReplay();
});
if (new URLSearchParams(location.search).get("demo") === "1") openDashboard(true);
else if (hasSession()) openDashboard();
