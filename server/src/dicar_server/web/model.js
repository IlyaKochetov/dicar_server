import { locale, t } from "./i18n.js";

export function number(value, digits = 0) {
  if (typeof value !== "number" || !Number.isFinite(value)) return "—";
  return new Intl.NumberFormat(locale(), { maximumFractionDigits: digits }).format(value);
}

export function fresh(vehicle, now = Date.now()) {
  if (!vehicle?.online || vehicle.stale) return false;
  return [vehicle.observed_at, vehicle.received_at].every((stamp) => recentObservation(stamp, now));
}

function recentObservation(stamp, now) {
  const age = now - Date.parse(stamp);
  return age >= -5000 && age <= 30000;
}

export function gpsFix(vehicle, connected, now = Date.now()) {
  const position = vehicle?.state?.gps_position;
  if (!position || !validCoordinate(position.latitude_deg, 90) ||
      !validCoordinate(position.longitude_deg, 180) || !Number.isFinite(Date.parse(position.observed_at))) return null;
  return { ...position, live: connected && fresh(vehicle, now) && recentObservation(position.observed_at, now) };
}

function validCoordinate(value, limit) {
  return Number.isFinite(value) && Math.abs(value) <= limit;
}

export function openStreetMapUrl({ latitude_deg: latitude, longitude_deg: longitude }) {
  const latitudeLimit = 85.05112878;
  if (Math.abs(latitude) > latitudeLimit) return null;
  const latitudePadding = 0.003;
  const longitudePadding = latitudePadding / Math.cos(latitude * Math.PI / 180);
  const bounds = [Math.max(-180, longitude - longitudePadding),
    Math.max(-latitudeLimit, latitude - latitudePadding),
    Math.min(180, longitude + longitudePadding), Math.min(latitudeLimit, latitude + latitudePadding)];
  const params = new URLSearchParams({ bbox: bounds.join(","), layer: "mapnik", marker: `${latitude},${longitude}` });
  return `https://www.openstreetmap.org/export/embed.html?${params}`;
}

export function availability(vehicle, connected, pending, now = Date.now()) {
  if (!connected) return "Restore your server connection to use controls.";
  if (pending) return "Waiting for the head unit’s result…";
  return vehicleAvailability(vehicle, now);
}

function vehicleAvailability(vehicle, now) {
  if (!vehicle?.online) return "Your head unit needs to be awake and online.";
  if (!vehicle.state || !fresh(vehicle, now)) return "Waiting for fresh vehicle telemetry.";
  const state = vehicle.state;
  if (!stationary(state)) {
    return "Climate controls are available when the car is stationary in Park.";
  }
  if (!measuredSafety(state)) {
    return "Waiting for measured park and speed readings from the car.";
  }
  if (!vehicle.capabilities?.remote_enabled) return "Enable remote climate on your head unit.";
  return "";
}

function stationary(state) {
  return state.gear === "P" && typeof state.speed_kmh === "number" && state.speed_kmh < 1;
}

function measuredSafety(state) {
  return ["byd_auto", "di_plus"].includes(state.source) &&
    ["gear", "speed_kmh"].every((key) => state.quality?.[key] === "measured");
}

export function temperatureStep(current, direction, caps) {
  if (!caps || !(caps.temperature_step_c > 0) || caps.temperature_min_c == null ||
      caps.temperature_max_c == null) return null;
  const lower = caps.temperature_min_c;
  const step = caps.temperature_step_c;
  if (current == null) return lower;
  const index = (current - lower) / step;
  const next = direction > 0 ? Math.floor(index + 1e-8) + 1 : Math.ceil(index - 1e-8) - 1;
  const maxIndex = Math.floor((caps.temperature_max_c - lower) / step + 1e-8);
  return Number((lower + Math.max(0, Math.min(maxIndex, next)) * step).toFixed(8));
}

export function parsePairing(value, origin) {
  let link;
  try { link = new URL(value.trim()); } catch { throw new Error("Paste a complete DiCar pairing link."); }
  if (link.protocol !== "dicar:" || link.hostname !== "pair") {
    throw new Error("Use the dicar://pair link displayed by your head unit.");
  }
  const server = link.searchParams.get("server");
  if (server !== origin && server !== origin + "/") {
    throw new Error("This code belongs to a different server. Open DiCar on that server first.");
  }
  const id = link.searchParams.get("pairing_id");
  const secret = link.searchParams.get("qr_secret");
  if (!validPairingCredentials(id, secret)) {
    throw new Error("The pairing link is incomplete. Get a fresh code from your head unit.");
  }
  return { id, secret };
}

function validPairingCredentials(id, secret) {
  return /^[\da-f]{8}(-[\da-f]{4}){3}-[\da-f]{12}$/i.test(id || "") &&
    Boolean(secret) && secret.length >= 20 && secret.length <= 128;
}

export function closures(values, keys, closed) {
  if (!values) return "Unavailable";
  const readings = keys.map((key) => values[key]);
  if (readings.every((value) => value == null)) return "Unavailable";
  const open = readings.filter((value) => value != null && value !== closed).length;
  if (open) return `${open} open`;
  if (readings.some((value) => value == null)) return "Partial data";
  return "All closed";
}

export const wheelPositions = [["fl", "Front left"], ["fr", "Front right"], ["rl", "Rear left"], ["rr", "Rear right"]];
export const doorPositions = [...wheelPositions, ["hood", "Hood"], ["trunk", "Trunk"]];
export const radarPositions = [["front_left", "Front left"], ["front_left_mid", "Front mid-left"],
  ["front_right_mid", "Front mid-right"], ["front_right", "Front right"], ["rear_left", "Rear left"],
  ["rear_mid", "Rear center"], ["rear_right", "Rear right"], ["left", "Left"], ["right", "Right"]];

export function radarStatus(radar) {
  if (radar?.reverse_switch_on === false) return ["Off", false];
  const levels = radarPositions.map(([key]) => radar?.[key]).filter((level) => level != null);
  if (!levels.length) return ["Unavailable", false];
  const nearest = Math.min(...levels);
  if (nearest < 14) return [t("Level {level}", { level: nearest }), nearest <= 2];
  return [levels.length === radarPositions.length ? "Clear" : "Partial data", false];
}

export function usesEvView(vehicle, preference = "auto") {
  if (preference === "ev") return true;
  if (preference === "full") return false;
  const powertrains = vehicle?.model?.powertrains;
  return Boolean(powertrains?.length && powertrains.every((powertrain) => powertrain === "BEV"));
}

export function appendHistory(previous, vehicle) {
  const time = Date.parse(vehicle.observed_at);
  if (!vehicle.state || !Number.isFinite(time)) return previous;
  const last = previous.at(-1);
  if (last && time <= last.time) return previous;
  const history = last?.source === vehicle.state.source ? previous.slice(-59) : [];
  return [...history, historySample(time, vehicle.state)];
}

function historySample(time, data) {
  const { source, power_kw, engine_rpm, motor_rpm_front, motor_rpm_rear, electric_range_km, soc_percent } = data;
  return { time, source, power_kw: power_kw ?? null,
    engine_rpm: engine_rpm ?? null, motor_rpm: motor_rpm_front ?? motor_rpm_rear ?? null,
    electric_range_km: electric_range_km ?? null, soc_percent: soc_percent ?? null };
}

export function vehicleDisplayName(vehicle) {
  return vehicle?.id === "demo" ? t("Demo EV") : vehicle?.display_name ?? t("No vehicle");
}

export function demoVehicle() {
  const stamp = new Date().toISOString();
  return {
    id: "demo", vehicle_id: "demo", display_name: "Demo EV", online: true,
    model: { brand: "BYD", name: "Yuan Plus", name_zh: "元 PLUS", aliases: ["Atto 3"], powertrains: ["BEV"] },
    stale: false, observed_at: stamp, received_at: stamp,
    connection: "online_with_fresh_state", extended_sharing_enabled: false,
    capabilities: { actions: ["climate.power", "climate.auto", "climate.temperature"],
      remote_enabled: true, temperature_min_c: 16, temperature_max_c: 30, temperature_step_c: 0.5 },
    state: { source: "mock", quality: {}, soc_percent: 68, electric_range_km: 290,
      gps_position: { observed_at: stamp, latitude_deg: 48.85837, longitude_deg: 2.29448, accuracy_m: 8 },
      outside_temp_c: 14, inside_temp_c: 21.5, charging_status: "charging", motor_rpm_front: 0,
      charge_connector_connected: true, battery_power_kw: -7.2, battery_voltage_v: 398,
      battery_current_a: -18.1, battery_temp_avg_c: 27.5, voltage_12v: 13.5,
      climate_on: false, climate_auto: false, driver_target_c: 22, passenger_target_c: 22,
      gear: "P", speed_kmh: 0, power_kw: 0, drive_mode: "normal", work_mode: "ev", odometer_km: 12480,
      doors: { fl: false, fr: false, rl: false, rr: false, hood: false, trunk: false },
      windows_percent: { fl: 0, fr: 0, rl: 0, rr: 0 },
      tire_pressure_kpa: { fl: 245, fr: 245, rl: 240, rr: 240 },
      tire_temp_c: { fl: 21, fr: 21, rl: 20, rr: 20 }, radar: { reverse_switch_on: false },
    },
  };
}
