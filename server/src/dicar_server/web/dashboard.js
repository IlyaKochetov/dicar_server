import { closures, doorPositions, number, radarPositions, radarStatus, wheelPositions } from "./model.js";

const $ = (id) => document.getElementById(id);
const text = (id, value) => { $(id).textContent = value; };

const sources = { byd_auto: "BYD Auto", di_plus: "Di+", mock: "Sample source" };
const charges = { charging: "Charging", complete: "Charge complete", not_charging: "Not charging" };
const workModes = { ev: "EV", hev: "HEV", forced_ev: "Forced EV" };
const driveModes = { eco: "Eco", normal: "Normal", sport: "Sport" };
const airflow = { face: "Face", face_feet: "Face and feet", feet: "Feet", feet_defrost: "Feet and defrost", defrost: "Defrost" };
const circulation = { inner: "Recirculation", outer: "Fresh air" };

export function sourceLabel(source) {
  return sources[source] || "Source unknown";
}

export function telemetryValue(value, unit, digits = 1, signed = false) {
  if (value == null) return "—";
  const formatted = number(value, digits);
  if (formatted === "—") return formatted;
  return [signed && value > 0 ? "+" + formatted : formatted, unit].filter(Boolean).join(" ");
}

function binary(value, yes, no) {
  return value == null ? "—" : value ? yes : no;
}

function element(tag, value, className) {
  const node = document.createElement(tag);
  if (value != null) node.textContent = value;
  if (className) node.className = className;
  return node;
}

export function rows(id, values) {
  const items = values.map(([label, value, quality, alert]) => {
    const labelNode = element("dt", label);
    const valueNode = element("dd", value, alert ? "alert-text" : null);
    if (quality) valueNode.append(element("small", quality));
    const row = element("div");
    row.append(labelNode, valueNode);
    return row;
  });
  $(id).replaceChildren(...items);
}

function measurements(data, definitions) {
  return definitions.map(([key, label, unitOrFormat, digits, signed]) => {
    const value = typeof unitOrFormat === "function"
      ? unitOrFormat(data[key]) : telemetryValue(data[key], unitOrFormat, digits, signed);
    return [label, value, value === "—" ? null : data.quality?.[key]];
  });
}

function reading(prefix, value, unit, digits = 0, signed = false) {
  text(prefix + "-value", telemetryValue(value, null, digits, signed));
  text(prefix + "-unit", value == null ? "" : unit);
}

export function gearBadge(id, gear) {
  text(id, gear ?? "—");
  $(id).setAttribute("aria-label", gear == null ? "Gear unknown" : "Gear " + gear);
}

function bar(label, value, className) {
  const block = element("div", null, "bar " + (className || ""));
  const heading = element("div");
  heading.append(element("span", label), element("strong", telemetryValue(value, "%")));
  const meter = element("meter");
  meter.max = 100;
  meter.value = value ?? 0;
  meter.setAttribute("aria-label", label);
  meter.hidden = value == null;
  const emptyTrack = element("div", null, "empty-track");
  emptyTrack.hidden = value != null;
  block.append(heading, meter, emptyTrack);
  return block;
}

function energyBars(id, data, hybrid) {
  const bars = [bar("Battery", data.soc_percent, "battery-bar")];
  if (hybrid) bars.push(bar("Fuel", data.fuel_percent, "fuel-bar"));
  $(id).replaceChildren(...bars);
}

const motorRpm = (data) => data.motor_rpm_front ?? data.motor_rpm_rear;

export function powertrainStatus(data) {
  if (data.engine_rpm != null) return data.engine_rpm > 300 ? "Engine running" : "Engine stopped";
  const motor = motorRpm(data);
  if (motor != null) return Math.abs(motor) > 50 ? "Motor driving" : "Motor idle";
  return "Powertrain unknown";
}

function setDrivingScale(hybrid, engine, rpm, power) {
  const max = engine ? 6000 : 12000;
  $("signed-scale").hidden = hybrid;
  $("rpm-meter").hidden = !hybrid;
  $("rpm-meter").max = max;
  $("rpm-meter").value = Math.abs(rpm ?? 0);
  $("regen-meter").value = Math.max(0, -(power ?? 0));
  $("drive-meter").value = Math.max(0, power ?? 0);
  const labels = hybrid ? ["0", number(max / 2), number(max)] : ["Regen", "0", "Drive"];
  [...$("drive-scale-labels").children].forEach((label, index) => { label.textContent = labels[index]; });
}

function renderDriving(data, hybrid) {
  const engine = data.engine_rpm != null;
  const rpm = data.engine_rpm ?? motorRpm(data);
  const power = data.power_kw;
  const value = hybrid ? rpm : power;
  text("driving-title", hybrid ? (engine ? "Engine RPM" : "Motor RPM") : "Drive power");
  text("drive-reading", telemetryValue(value, null, hybrid ? 0 : 1, !hybrid));
  text("drive-unit", value == null ? "" : hybrid ? "rpm" : "kW");
  setDrivingScale(hybrid, engine, rpm, power);
  rows("driving-details", measurements(data, [
    ["speed_kmh", "Speed", "km/h", 0], ["inside_temp_c", "Cabin", "°C"], ["outside_temp_c", "Outside", "°C"],
  ]));
}

function renderEnergy(data, hybrid) {
  reading("range", data.electric_range_km, "km");
  energyBars("energy-bars", data, hybrid);
  const lines = [
    ["Battery power", telemetryValue(data.battery_power_kw, "kW", 1, true)],
    ["Charging", charges[data.charging_status] ?? "—"],
    ["Charge connector", binary(data.charge_connector_connected, "Connected", "Unplugged")],
  ];
  if (hybrid) {
    const combined = data.electric_range_km == null || data.fuel_range_km == null
      ? null : data.electric_range_km + data.fuel_range_km;
    lines.unshift(["Combined range", telemetryValue(combined, "km", 0)],
      ["Drive power", telemetryValue(data.power_kw, "kW", 1, true)]);
  }
  rows("energy-details", lines);
}

function doorSummary(data) {
  return closures(data.doors, doorPositions.map(([key]) => key), false);
}

function renderDiagramRadar(radar) {
  const proximity = radarPositions.filter(([key]) => {
    const level = radar?.[key];
    return radar?.reverse_switch_on !== false && level != null && level <= 2;
  });
  for (const zone of document.querySelectorAll("[data-radar-zone]")) {
    zone.classList.toggle("on", proximity.some(([key]) => key.split("_")[0] === zone.dataset.radarZone));
  }
}

function renderVehicleDiagram(data) {
  reading("speed", data.speed_kmh, "km/h");
  gearBadge("gear-badge", data.gear);
  text("twin-mode", [workModes[data.work_mode], driveModes[data.drive_mode]].filter(Boolean).join(" / ") || "Driving mode unavailable");
  for (const [key] of doorPositions) {
    const part = document.querySelector('[data-door="' + key + '"]');
    part.classList.toggle("open", data.doors?.[key] === true);
    part.classList.toggle("closed", data.doors?.[key] === false);
  }
  $("indicator-left").classList.toggle("on", data.turn_left === true);
  $("indicator-right").classList.toggle("on", data.turn_right === true);
  renderDiagramRadar(data.radar);
  const [radar] = radarStatus(data.radar);
  $("car-diagram").setAttribute("aria-label", "Top-down vehicle diagram. Doors: " + doorSummary(data) + ". Parking radar: " + radar + ".");
}

function tyreStatus(pressures) {
  const reported = wheelPositions.map(([key]) => pressures?.[key]).filter((value) => value != null);
  if (reported.some((value) => value < 190 || value > 300)) return ["Pressure alert", true];
  if (reported.length === wheelPositions.length) return ["Pressure normal", false];
  return [reported.length ? "Partial data" : "Unavailable", false];
}

function renderSummaries(data) {
  const climate = binary(data.climate_on, data.climate_auto ? "Auto" : "On", "Off");
  const doors = doorSummary(data);
  const [tyres, tyreAlert] = tyreStatus(data.tire_pressure_kpa);
  const [radar, radarAlert] = radarStatus(data.radar);
  rows("summaries", [["Climate", climate], ["Tyres", tyres, null, tyreAlert],
    ["Doors", doors, null, doors.endsWith(" open")], ["Parking radar", radar, null, radarAlert]]);
}

const svgNS = "http://www.w3.org/2000/svg";
function svg(name, attributes) {
  const node = document.createElementNS(svgNS, name);
  for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
  return node;
}

function plot(values, min, max, start, end) {
  const width = 300;
  const height = 68;
  const y = (value) => 4 + 56 * (1 - (value - min) / (max - min));
  const baseline = y(Math.max(min, Math.min(0, max)));
  const graph = svg("svg", { viewBox: "0 0 300 68", preserveAspectRatio: "none", "aria-hidden": "true" });
  graph.append(svg("path", { class: "trend-axis", d: "M0 " + baseline + "H" + width }));
  let segment = [];
  function drawSegment() {
    if (!segment.length) return;
    if (segment.length === 1) {
      graph.append(svg("circle", { cx: segment[0][0], cy: segment[0][1], r: 2 }));
    } else {
      const curve = "M" + segment.map(([x, y]) => x + "," + y).join("L");
      const area = curve + "L" + segment.at(-1)[0] + "," + height + "H" + segment[0][0] + "Z";
      graph.append(svg("path", { class: "trend-fill", d: area }), svg("path", { class: "trend-line", d: curve }));
    }
    segment = [];
  }
  for (const [time, value] of values) {
    if (value == null) drawSegment();
    else segment.push([2 + 296 * (time - start) / (end - start), y(value)]);
  }
  drawSegment();
  return graph;
}

function trend(history, key, label, unit, className) {
  const figure = element("figure", null, "trend " + className);
  const values = history.map((sample) => [sample.time, sample[key]]);
  const available = values.flatMap(([, value]) => value == null ? [] : [value]);
  const headline = element("figcaption");
  headline.append(element("span", label), element("strong", telemetryValue(values.at(-1)?.[1], unit, 1, key === "power_kw")));
  figure.append(headline);
  if (available.length < 2) {
    figure.append(element("div", available.length ? "Waiting for more observations" : "No observations", "trend-empty"));
    return figure;
  }
  const includeZero = key === "power_kw";
  const min = Math.min(...available, includeZero ? 0 : Infinity);
  const max = Math.max(...available, includeZero ? 0 : -Infinity);
  const lower = min === max ? min - 1 : min;
  figure.append(plot(values, lower, max, history[0].time, history.at(-1).time));
  const bounds = element("span", "Session range " + telemetryValue(min, unit) + " to " + telemetryValue(max, unit), "sr-only");
  figure.append(bounds);
  return figure;
}

function renderTrends(history, hybrid) {
  const rpm = hybrid && history.some((sample) => sample.engine_rpm != null)
    ? ["engine_rpm", "Engine RPM"] : ["motor_rpm", "Motor RPM"];
  $("trends").replaceChildren(
    trend(history, "power_kw", "Drive power", "kW", "power-trend"),
    trend(history, rpm[0], rpm[1], "rpm", "rpm-trend"),
    trend(history, "electric_range_km", "Electric range", "km", "range-trend"),
  );
}

export function renderTwin(data, history, hybrid) {
  renderDriving(data, hybrid);
  renderVehicleDiagram(data);
  renderEnergy(data, hybrid);
  renderTrends(history, hybrid);
  renderSummaries(data);
}

function heroes(id, items) {
  const blocks = items.map(([label, value, unit, digits, signed]) => {
    const block = element("div");
    const reading = element("div", null, "reading");
    reading.append(element("strong", telemetryValue(value, null, digits, signed)));
    if (value != null && unit) reading.append(element("span", unit));
    block.append(element("span", label, "label"), reading);
    return block;
  });
  $(id).replaceChildren(...blocks);
}

function renderPowertrain(data, evOnly) {
  heroes("powertrain-heroes", [["Speed", data.speed_kmh, "km/h", 0],
    ["Total power", data.power_kw, "kW", 1, true], ["Gear", null, null]]);
  const gear = $("powertrain-heroes").lastElementChild.querySelector(".reading");
  gear.replaceChildren(element("span", data.gear ?? "—", "gear-badge"));
  $("pedal-bars").replaceChildren(bar("Accelerator", data.accelerator_percent), bar("Brake", data.brake_percent));
  const engine = [["engine_rpm", "Engine RPM", "rpm", 0], ["engine_power_kw", "Engine power", "kW", 1, true]];
  const metrics = measurements(data, [
    ["work_mode", "Work mode", (value) => workModes[value] ?? "—"],
    ["drive_mode", "Drive mode", (value) => driveModes[value] ?? "—"],
    ["motor_rpm_front", "Front motor RPM", "rpm", 0], ["motor_rpm_rear", "Rear motor RPM", "rpm", 0],
    ["motor_power_kw", "Motor power", "kW", 1, true], ...(evOnly ? [] : engine),
  ]);
  const power = data.power_kw;
  const flow = power == null ? "—" : power < 0 ? "Regeneration" : power > 0 ? "Drive" : "No drive power";
  rows("powertrain-metrics", [...metrics.slice(0, 2), ["Energy flow", flow], ...metrics.slice(2)]);
}

function renderBattery(data, evOnly) {
  const ranges = [["Electric range", data.electric_range_km, "km", 0]];
  if (!evOnly) ranges.push(["Fuel range", data.fuel_range_km, "km", 0]);
  heroes("battery-heroes", ranges);
  energyBars("battery-bars", data, !evOnly);
  const fuel = [["instant_fuel_l_per_100km", "Fuel consumption", "L/100 km"],
    ["trip_fuel_l_per_100km", "Trip fuel consumption", "L/100 km"]];
  rows("battery-metrics", measurements(data, [
    ["charging_status", "Charging", (value) => charges[value] ?? "—"],
    ["charge_connector_connected", "Charge connector", (value) => binary(value, "Connected", "Unplugged")],
    ["battery_power_kw", "Battery power", "kW", 1, true], ["battery_current_a", "Battery current", "A", 1, true],
    ["battery_voltage_v", "Pack voltage", "V"], ["voltage_12v", "12 V battery", "V"],
    ["cell_voltage_min_v", "Lowest cell voltage", "V", 3], ["cell_voltage_max_v", "Highest cell voltage", "V", 3],
    ["battery_temp_avg_c", "Average pack temperature", "°C"], ["battery_temp_min_c", "Lowest pack temperature", "°C"],
    ["battery_temp_max_c", "Highest pack temperature", "°C"], ["instant_electric_kwh_per_100km", "Electric consumption", "kWh/100 km"],
    ["trip_electric_kwh_per_100km", "Trip electric consumption", "kWh/100 km"], ...(evOnly ? [] : fuel),
  ]));
}

function renderClimateReadings(data) {
  rows("climate-metrics", measurements(data, [
    ["inside_temp_c", "Cabin", "°C"], ["outside_temp_c", "Outside", "°C"], ["passenger_target_c", "Passenger target", "°C"],
    ["climate_on", "Climate", (value) => binary(value, "On", "Off")],
    ["climate_auto", "Automatic climate", (value) => binary(value, "On", "Off")],
    ["fan_level", "Fan level", null, 0],
    ["wind_mode", "Airflow", (value) => airflow[value] ?? "—"],
    ["cycle_mode", "Circulation", (value) => circulation[value] ?? "—"],
    ["driver_heat_level", "Driver seat heating", null, 0], ["passenger_heat_level", "Passenger seat heating", null, 0],
    ["driver_vent_level", "Driver seat ventilation", null, 0], ["passenger_vent_level", "Passenger seat ventilation", null, 0],
  ]));
}

function renderTyres(data) {
  const wheels = wheelPositions.map(([key, label]) => {
    const block = element("div");
    block.append(element("span", label, "label"), element("strong", telemetryValue(data.tire_pressure_kpa?.[key], "kPa", 0)),
      element("span", telemetryValue(data.tire_temp_c?.[key], "°C"), "label"));
    return block;
  });
  $("tyre-grid").replaceChildren(...wheels);
}

function renderBody(data) {
  renderTyres(data);
  const doors = doorPositions.map(([key, label]) => [
    ["hood", "trunk"].includes(key) ? label : label + " door",
    binary(data.doors?.[key], "Open", "Closed"), null, data.doors?.[key] === true,
  ]);
  const windows = wheelPositions.map(([key, label]) => [
    label + " window", telemetryValue(data.windows_percent?.[key], "%"),
  ]);
  rows("body-metrics", [...doors, ...windows, ...measurements(data, [
    ["sunroof_percent", "Sunroof", "%"], ["sunshade_percent", "Sunshade", "%"],
    ["window_anti_pinch", "Window anti-pinch", (value) => binary(value, "Active", "Inactive")],
    ["steering_angle_deg", "Steering angle", "°"],
    ["driver_belt_fastened", "Driver belt", (value) => binary(value, "Fastened", "Unfastened")],
    ["passenger_belt_fastened", "Passenger belt", (value) => binary(value, "Fastened", "Unfastened")],
    ["passenger_present", "Passenger seat", (value) => binary(value, "Occupied", "Empty")],
    ["turn_left", "Left indicator", (value) => binary(value, "On", "Off")],
    ["turn_right", "Right indicator", (value) => binary(value, "On", "Off")],
  ])]);
  const [summary, alert] = radarStatus(data.radar);
  const radar = radarPositions.map(([key, name]) => {
    const level = data.radar?.[key];
    return [name, level === 14 ? "Clear" : telemetryValue(level, null, 0), null, level != null && level <= 2];
  });
  rows("radar-metrics", [["Parking radar", summary, null, alert], ...radar]);
}

export function renderCards(data, evOnly) {
  renderPowertrain(data, evOnly);
  renderBattery(data, evOnly);
  renderClimateReadings(data);
  renderBody(data);
  rows("other-metrics", measurements(data, [
    ["odometer_km", "Odometer", "km", 0], ["trip_distance_km", "Trip distance", "km"],
    ["altitude_m", "Altitude", "m"], ["slope_deg", "Slope", "°"], ["pm25_ug_m3", "PM2.5", "µg/m³"],
  ]));
}

const hardware = {
  "CPU": ["CPU usage", "Core activity", "CPU frequency", "Uptime"],
  "Memory": ["Total memory", "Memory usage", "Available memory", "App heap"],
  "Graphics": ["GPU load", "Graphics frequency"],
  "Thermal": ["Highest temperature", "Thermal zones", "Thermal status"],
  "Device battery": ["Device battery level", "Battery temperature", "Charging status"],
};

export function renderHardware(query = "") {
  const search = query.trim().toLowerCase();
  const sections = Object.entries(hardware).flatMap(([title, readings]) => {
    const matches = readings.filter((label) => (title + " " + label).toLowerCase().includes(search));
    if (!matches.length) return [];
    const panel = element("section", null, "panel");
    const heading = element("div", null, "panel-heading");
    heading.append(element("h2", title), element("span", matches.length + " readings", "label"));
    const list = element("dl", null, "metric-list");
    for (const label of matches) {
      const row = element("div");
      row.append(element("dt", label), element("dd", "Unavailable"));
      list.append(row);
    }
    panel.append(heading, list);
    return [panel];
  });
  $("hardware-sections").replaceChildren(...sections);
  $("hardware-empty").hidden = sections.length > 0;
}

export const overlayReadings = {
  speed_kmh: ["Speed", "km/h"], soc_percent: ["Battery", "%"], electric_range_km: ["Electric range", "km"],
};
