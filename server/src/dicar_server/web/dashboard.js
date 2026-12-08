import { t } from "./i18n.js";
import { doorPositions, number, radarPositions, radarStatus, wheelPositions } from "./model.js";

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
  return [signed && value > 0 ? "+" + formatted : formatted, unit && t(unit)].filter(Boolean).join(" ");
}

function binary(value, yes, no) {
  return value == null ? "—" : t(value ? yes : no);
}

function element(tag, value, className) {
  const node = document.createElement(tag);
  if (value != null) node.textContent = value;
  if (className) node.className = className;
  return node;
}

function rows(id, values) {
  const items = values.map(([label, value, quality, alert]) => {
    const labelNode = element("dt", t(label), "text-body-secondary fw-normal");
    const valueNode = element("dd", value, "mb-0 text-end fw-semibold" + (alert ? " text-danger-emphasis" : ""));
    if (quality) valueNode.append(element("small", t(quality), "d-block text-body-secondary fw-normal text-capitalize"));
    const row = element("div", null, "list-group-item px-0 d-flex justify-content-between gap-3");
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

function observedRows(id, values) {
  const observed = values.filter(([, value]) => value !== "—" && value !== "Unavailable");
  rows(id, observed);
  return observed.length > 0;
}

function bar(label, value, color = "text-primary") {
  const block = element("div", null, "mb-3");
  const heading = element("div", null, "d-flex justify-content-between gap-2 small mb-1");
  heading.append(element("span", t(label), "text-body-secondary"), element("strong", telemetryValue(value, "%")));
  block.append(heading);
  if (value != null) {
    const meter = element("meter", null, "w-100 " + color);
    meter.max = 100;
    meter.value = value;
    meter.setAttribute("aria-label", label);
    block.append(meter);
  }
  return block;
}

function renderEnergy(data, evOnly) {
  text("battery-level", telemetryValue(data.soc_percent, "%", 0));
  text("range-value", telemetryValue(data.electric_range_km, "km", 0));
  const meter = $("overview-charge-meter");
  meter.hidden = data.soc_percent == null;
  meter.value = data.soc_percent ?? 0;
  const fuels = [["fuel_range_km", "Fuel range", "km", 0], ["fuel_percent", "Fuel level", "%", 0]];
  observedRows("energy-details", measurements(data, [
    ["charging_status", "Charging status", (value) => t(charges[value] ?? "—")],
    ["charge_connector_connected", "Charge connector", (value) => binary(value, "Connected", "Unplugged")],
    ["battery_power_kw", "Battery power", "kW", 1, true],
    ...(evOnly ? [] : fuels),
  ]));
}

function tyreStatus(pressures) {
  const reported = wheelPositions.map(([key]) => pressures?.[key]).filter((value) => value != null);
  if (reported.some((value) => value < 190 || value > 300)) return ["Pressure alert", true];
  if (reported.length === wheelPositions.length) return ["Pressure normal", false];
  return [reported.length ? "Partial data" : "Unavailable", false];
}

function renderSummaries(data) {
  const climate = binary(data.climate_on, data.climate_auto ? "Auto" : "On", "Off");
  const doors = doorPositions.filter(([key]) => data.doors?.[key] === true).length;
  const [tyres, tyreAlert] = tyreStatus(data.tire_pressure_kpa);
  const [radar, radarAlert] = radarStatus(data.radar);
  const alerts = [["Tyres", t(tyres), null, tyreAlert], ["Doors", t("{count} open", { count: doors }), null, doors > 0],
    ["Parking radar", radar, null, radarAlert]].filter(([, , , alert]) => alert);
  const observed = observedRows("summaries", [["Climate", climate], ...measurements(data, [
    ["inside_temp_c", "Cabin", "°C"], ["outside_temp_c", "Outside", "°C"],
    ["power_kw", "Drive power", "kW", 1, true], ["odometer_km", "Odometer", "km", 0],
  ]), ...alerts]);
  $("summaries-empty").hidden = observed;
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

function trend(history, key, label, unit, color) {
  const column = element("div", null, "col");
  const figure = element("figure", null, "trend h-100 rounded border bg-body-tertiary p-3 mb-0 " + color);
  column.append(figure);
  const values = history.map((sample) => [sample.time, sample[key]]);
  const available = values.flatMap(([, value]) => value == null ? [] : [value]);
  const headline = element("figcaption", null, "d-flex justify-content-between flex-wrap gap-2 text-body-secondary small mb-2");
  headline.append(element("span", t(label)), element("strong", telemetryValue(values.at(-1)?.[1], unit, 1, key === "power_kw"), "text-body"));
  figure.append(headline);
  if (available.length < 2) {
    figure.append(element("p", t("Waiting for more observations"), "text-body-secondary small mb-0"));
    return column;
  }
  const includeZero = key === "power_kw";
  const min = Math.min(...available, includeZero ? 0 : Infinity);
  const max = Math.max(...available, includeZero ? 0 : -Infinity);
  const lower = min === max ? min - 1 : min;
  figure.append(plot(values, lower, max, history[0].time, history.at(-1).time));
  if (min !== max) {
    const bounds = element("p", t("{min} to {max}", { min: telemetryValue(min, unit), max: telemetryValue(max, unit) }),
      "small text-body-secondary mt-2 mb-0");
    figure.append(bounds);
  }
  return column;
}

function renderTrends(history, evOnly) {
  const series = [
    ["soc_percent", "Battery level", "%", "text-success-emphasis"],
    ["electric_range_km", "Electric range", "km", "text-info-emphasis"],
    ["power_kw", "Drive power", "kW", "text-primary-emphasis"],
  ];
  if (!evOnly) {
    const rpm = history.some((sample) => sample.engine_rpm != null)
      ? ["engine_rpm", "Engine RPM"] : ["motor_rpm", "Motor RPM"];
    if (history.some((sample) => sample[rpm[0]] != null)) series[0] = [...rpm, "rpm", "text-primary-emphasis"];
  }
  const charts = series.filter(([key]) => history.some((sample) => sample[key] != null));
  $("trends").replaceChildren(...charts.map((chart) => trend(history, ...chart)));
  $("trends-empty").hidden = charts.length > 0;
}

export function renderOverview(data, history, evOnly) {
  renderEnergy(data, evOnly);
  renderTrends(history, evOnly);
  renderSummaries(data);
}

function heroes(id, items) {
  const blocks = items.map(([label, value, unit, digits, signed]) => {
    const block = element("div");
    block.append(element("dt", t(label), "small text-body-secondary fw-normal"),
      element("dd", telemetryValue(value, unit, digits, signed), "fs-3 fw-semibold mb-0"));
    return block;
  });
  const group = $(id);
  group.replaceChildren(...blocks);
  group.hidden = blocks.length === 0;
}

function renderPowertrain(data, evOnly) {
  const headline = [["Total power", data.power_kw, "kW", 1, true], ["Speed", data.speed_kmh, "km/h", 0]];
  heroes("powertrain-heroes", headline.filter(([, value]) => value != null));
  const pedals = [["Accelerator", data.accelerator_percent], ["Brake", data.brake_percent]];
  $("pedal-bars").replaceChildren(...pedals.filter(([, value]) => value != null).map(([label, value]) => bar(label, value)));
  const engine = [
    ["work_mode", "Work mode", (value) => t(workModes[value] ?? "—")],
    ["motor_rpm_front", "Front motor RPM", "rpm", 0], ["motor_rpm_rear", "Rear motor RPM", "rpm", 0],
    ["engine_rpm", "Engine RPM", "rpm", 0], ["engine_power_kw", "Engine power", "kW", 1, true],
  ];
  const metrics = measurements(data, [
    ["drive_mode", "Drive mode", (value) => t(driveModes[value] ?? "—")],
    ["motor_power_kw", "Motor power", "kW", 1, true], ...(evOnly ? [] : engine),
  ]);
  const power = data.power_kw;
  const flow = power == null ? "—" : t(power < 0 ? "Regeneration" : power > 0 ? "Drive" : "No drive power");
  const observed = observedRows("powertrain-metrics", [["Gear", data.gear ?? "—"], ["Energy flow", flow], ...metrics]);
  $("powertrain-empty").hidden = observed || data.speed_kmh != null;
}

function renderBattery(data, evOnly) {
  const ranges = [["Electric range", data.electric_range_km, "km", 0]];
  if (!evOnly && data.fuel_range_km != null) ranges.push(["Fuel range", data.fuel_range_km, "km", 0]);
  heroes("battery-heroes", ranges);
  const bars = [bar("Battery level", data.soc_percent, "text-success")];
  if (!evOnly && data.fuel_percent != null) bars.push(bar("Fuel level", data.fuel_percent, "text-warning"));
  $("battery-bars").replaceChildren(...bars);
  const fuel = [["instant_fuel_l_per_100km", "Fuel consumption", "L/100 km"],
    ["trip_fuel_l_per_100km", "Trip fuel consumption", "L/100 km"]];
  observedRows("battery-metrics", measurements(data, [
    ["charging_status", "Charging", (value) => t(charges[value] ?? "—")],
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
  observedRows("climate-metrics", measurements(data, [
    ["inside_temp_c", "Cabin", "°C"], ["outside_temp_c", "Outside", "°C"], ["passenger_target_c", "Passenger target", "°C"],
    ["driver_target_c", "Driver target", "°C"],
    ["climate_on", "Climate", (value) => binary(value, "On", "Off")],
    ["climate_auto", "Automatic climate", (value) => binary(value, "On", "Off")],
    ["fan_level", "Fan level", null, 0],
    ["wind_mode", "Airflow", (value) => t(airflow[value] ?? "—")],
    ["cycle_mode", "Circulation", (value) => t(circulation[value] ?? "—")],
    ["driver_heat_level", "Driver seat heating", null, 0], ["passenger_heat_level", "Passenger seat heating", null, 0],
    ["driver_vent_level", "Driver seat ventilation", null, 0], ["passenger_vent_level", "Passenger seat ventilation", null, 0],
  ]));
}

function renderTyres(data) {
  const reported = wheelPositions.filter(([key]) => data.tire_pressure_kpa?.[key] != null || data.tire_temp_c?.[key] != null);
  const wheels = reported.map(([key, label]) => {
    const column = element("div", null, "col");
    const block = element("div", null, "d-flex flex-column gap-1 bg-body-tertiary border rounded p-2");
    block.append(element("span", t(label), "small text-body-secondary"), element("strong", telemetryValue(data.tire_pressure_kpa?.[key], "kPa", 0)),
      element("span", telemetryValue(data.tire_temp_c?.[key], "°C"), "small text-body-secondary"));
    column.append(block);
    return column;
  });
  $("tyre-grid").replaceChildren(...wheels);
  $("tyre-grid").hidden = wheels.length === 0;
  return wheels.length > 0;
}

function renderBody(data) {
  const hasTyres = renderTyres(data);
  const doors = doorPositions.map(([key, label]) => [
    ["hood", "trunk"].includes(key) ? label : label + " door",
    binary(data.doors?.[key], "Open", "Closed"), null, data.doors?.[key] === true,
  ]);
  const windows = wheelPositions.map(([key, label]) => [
    label + " window", telemetryValue(data.windows_percent?.[key], "%"),
  ]);
  const hasBody = observedRows("body-metrics", [...doors, ...windows, ...measurements(data, [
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
    return [name, level === 14 ? t("Clear") : telemetryValue(level, null, 0), null, level != null && level <= 2];
  });
  const hasRadar = observedRows("radar-metrics", [["Parking radar", summary === "Unavailable" ? summary : t(summary), null, alert], ...radar]);
  $("radar-details").hidden = !hasRadar;
  $("body-panel").hidden = !(hasBody || hasTyres || hasRadar);
}

export function renderCards(data, evOnly) {
  renderPowertrain(data, evOnly);
  renderBattery(data, evOnly);
  renderClimateReadings(data);
  renderBody(data);
  const other = observedRows("other-metrics", measurements(data, [
    ["odometer_km", "Odometer", "km", 0], ["trip_distance_km", "Trip distance", "km"],
    ["altitude_m", "Altitude", "m"], ["slope_deg", "Slope", "°"], ["pm25_ug_m3", "PM2.5", "µg/m³"],
  ]));
  $("other-panel").hidden = !other;
}
