import assert from "node:assert/strict";
import { test } from "node:test";
import { availability, parsePairing, temperatureStep, closures, number, fresh, radarStatus, appendHistory, usesEvView, gpsFix, openStreetMapUrl } from "../../src/dicar_server/web/model.js";

const now = Date.now();
const vehicle = () => ({
  online: true, stale: false,
  observed_at: new Date(now).toISOString(), received_at: new Date(now).toISOString(),
  capabilities: { remote_enabled: true, actions: ["climate.power"], temperature_min_c: 16,
    temperature_max_c: 30, temperature_step_c: 0.5 },
  state: { source: "byd_auto", gear: "P", speed_kmh: 0,
    quality: { gear: "measured", speed_kmh: "measured" } },
});

test("controls require a connected browser and fresh measured stationary park state", () => {
  assert.equal(availability(vehicle(), true, false, now), "");
  assert.match(availability(vehicle(), false, false, now), /connection/i);
  assert.match(availability(vehicle(), true, true, now), /waiting/i);
  assert.notEqual(availability(null, true, false, now), "");
  for (const patch of [{ online: false }, { stale: true },
    { observed_at: new Date(now - 31000).toISOString() },
    { received_at: null }, { capabilities: null }, { state: null }]) {
    assert.notEqual(availability({ ...vehicle(), ...patch }, true, false, now), "");
  }
  for (const patch of [{ gear: "D" }, { speed_kmh: 1 }, { speed_kmh: null },
    { source: "mock" }, { quality: undefined }, { quality: { gear: "derived", speed_kmh: "measured" } }]) {
    const current = vehicle();
    current.state = { ...current.state, ...patch };
    assert.notEqual(availability(current, true, false, now), "");
  }
});

test("freshness accepts its exact time boundaries and rejects missing or invalid timestamps", () => {
  assert.equal(fresh(null, now), false);
  for (const milliseconds of [-5000, 30000]) {
    const stamp = new Date(now - milliseconds).toISOString();
    assert.equal(fresh({ ...vehicle(), observed_at: stamp, received_at: stamp }, now), true);
  }
  assert.equal(fresh({ ...vehicle(), observed_at: new Date(now + 5001).toISOString() }, now), false);
  assert.equal(fresh({ ...vehicle(), observed_at: "invalid" }, now), false);
});

test("GPS freshness follows the fix time and shows last known data when offline", () => {
  const current = vehicle();
  assert.equal(gpsFix(null, true, now), null);
  assert.equal(gpsFix({ ...current, state: null }, true, now), null);
  assert.equal(gpsFix(current, true, now), null);
  current.state.gps_position = { latitude_deg: 0, longitude_deg: -10, observed_at: current.observed_at };
  assert.deepEqual(gpsFix(current, true, now), { ...current.state.gps_position, live: true });
  assert.equal(gpsFix(current, false, now).live, false);
  assert.equal(gpsFix({ ...current, online: false }, true, now).live, false);
  const position = current.state.gps_position;
  current.state.gps_position = { ...position, latitude_deg: 90, longitude_deg: -180 };
  assert.equal(gpsFix(current, true, now).latitude_deg, 90);
  current.state.gps_position = { ...position, observed_at: new Date(now - 30001).toISOString() };
  assert.equal(gpsFix(current, true, now).live, false);
  for (const invalid of [{ latitude_deg: "0" }, { latitude_deg: 91 }, { longitude_deg: -181 }, { observed_at: "invalid" }]) {
    current.state.gps_position = { ...position, ...invalid };
    assert.equal(gpsFix(current, true, now), null);
  }
  current.state.gps_position = null;
  assert.equal(gpsFix(current, true, now), null);
});

test("map URL centers on the shared fix and keeps its bounds on the map", () => {
  const url = new URL(openStreetMapUrl({ latitude_deg: 52.52, longitude_deg: -180 }));
  assert.equal(url.origin + url.pathname, "https://www.openstreetmap.org/export/embed.html");
  assert.equal(url.searchParams.get("marker"), "52.52,-180");
  assert.equal(url.searchParams.get("layer"), "mapnik");
  const [west, south, east, north] = url.searchParams.get("bbox").split(",").map(Number);
  assert.equal(west, -180);
  assert.ok(east > west && south < 52.52 && north > 52.52);
  assert.equal(openStreetMapUrl({ latitude_deg: 90, longitude_deg: 0 }), null);
});

test("temperature adjustment uses the advertised minimum and step, including an off-grid reading", () => {
  const caps = vehicle().capabilities;
  assert.equal(temperatureStep(22, 1, caps), 22.5);
  assert.equal(temperatureStep(22, -1, caps), 21.5);
  assert.equal(temperatureStep(30, 1, caps), 30);
  assert.equal(temperatureStep(16, -1, caps), 16);
  assert.equal(temperatureStep(22.2, 1, caps), 22.5);
  assert.equal(temperatureStep(null, 1, caps), 16);
  assert.equal(temperatureStep(22, 1, null), null);
  assert.equal(temperatureStep(22, 1, { ...caps, temperature_step_c: 0 }), null);
  assert.equal(temperatureStep(22, 1, { ...caps, temperature_min_c: null }), null);
  assert.equal(temperatureStep(22, 1, { ...caps, temperature_max_c: null }), null);
  assert.equal(temperatureStep(17, 1, { ...caps, temperature_min_c: 16.2, temperature_step_c: .3 }), 17.1);
});

test("pairing validates the exact server origin, UUID and one-time secret", () => {
  const id = "d834b9f7-cba5-4b69-a526-e652619c5f15";
  const secret = "a".repeat(32);
  const link = `dicar://pair?server=${encodeURIComponent("https://car.test")}&pairing_id=${id}&qr_secret=${secret}`;
  assert.deepEqual(parsePairing(link, "https://car.test"), { id, secret });
  assert.deepEqual(parsePairing(link.replace("car.test", "car.test%2F"), "https://car.test"), { id, secret });
  for (const length of [20, 128]) {
    assert.equal(parsePairing(link.replace(secret, "b".repeat(length)), "https://car.test").secret.length, length);
  }
  assert.throws(() => parsePairing("not a url", "https://car.test"));
  assert.throws(() => parsePairing(link.replace(secret, "b".repeat(129)), "https://car.test"));
  assert.throws(() => parsePairing(link, "https://other.test"), /server/i);
  assert.throws(() => parsePairing(link.replace("dicar://pair", "https://pair"), "https://car.test"));
  assert.throws(() => parsePairing(link.replace(id, "bad"), "https://car.test"));
  assert.throws(() => parsePairing(link.replace(secret, "short"), "https://car.test"));
});

test("missing closure observations never imply a closed vehicle", () => {
  assert.equal(closures(null, ["fl", "fr"], false), "Unavailable");
  assert.equal(closures({ fl: null, fr: null }, ["fl", "fr"], false), "Unavailable");
  assert.equal(closures({ fl: false, fr: null }, ["fl", "fr"], false), "Partial data");
  assert.equal(closures({ fl: false, fr: false }, ["fl", "fr"], false), "All closed");
  assert.equal(closures({ fl: true, fr: null }, ["fl", "fr"], false), "1 open");
  assert.equal(closures({ fl: 0, fr: 0 }, ["fl", "fr"], 0), "All closed");
  assert.equal(number(null), "—");
  assert.equal(number(0), "0");
  assert.equal(number(1.4), "1");
  for (const invalid of [NaN, Infinity, "3", undefined]) assert.equal(number(invalid), "—");
});

test("EV view uses the assigned model, with a manual override for each vehicle", () => {
  const bev = { model: { powertrains: ["BEV"] } };
  const hybrid = { model: { powertrains: ["BEV", "PHEV"] }, state: { work_mode: "ev" } };
  assert.equal(usesEvView(bev), true);
  assert.equal(usesEvView(bev, "full"), false);
  assert.equal(usesEvView(hybrid), false);
  assert.equal(usesEvView(hybrid, "ev"), true);
  assert.equal(usesEvView({ state: { work_mode: "forced_ev" } }), false);
  assert.equal(usesEvView({ model: { powertrains: [] } }), false);
  assert.equal(usesEvView(null), false);
});

test("parking radar reports levels, partial coverage and disabled state separately", () => {
  assert.deepEqual(radarStatus({ reverse_switch_on: false, rear_mid: 1 }), ["Off", false]);
  assert.deepEqual(radarStatus({ reverse_switch_on: true, rear_mid: 14 }), ["Partial data", false]);
  assert.deepEqual(radarStatus({ reverse_switch_on: true, rear_mid: 0 }), ["Level 0", true]);
  assert.deepEqual(radarStatus({ rear_mid: 2 }), ["Level 2", true]);
  assert.deepEqual(radarStatus({ rear_mid: 3 }), ["Level 3", false]);
  assert.deepEqual(radarStatus(null), ["Unavailable", false]);
});

test("session trends keep ordered, bounded observations and preserve unavailable samples", () => {
  const observed = (seconds, state = {}) => ({ observed_at: new Date(now + seconds * 1000).toISOString(), state });
  const first = appendHistory([], observed(1, { power_kw: 0, engine_rpm: 0, electric_range_km: 0, soc_percent: 0 }));
  assert.equal(first[0].power_kw, 0);
  assert.equal(first[0].engine_rpm, 0);
  assert.equal(first[0].electric_range_km, 0);
  assert.equal(first[0].soc_percent, 0);
  assert.equal(appendHistory(first, observed(1, { power_kw: 3 })), first);
  assert.equal(appendHistory(first, observed(0)), first);
  assert.equal(appendHistory(first, { state: {} }), first);
  const second = appendHistory(first, observed(2, { electric_range_km: 270, battery_power_kw: -7.2 }));
  assert.equal(second[1].power_kw, null);
  assert.equal(second[1].electric_range_km, 270);
  assert.equal(appendHistory(second, observed(1.5, { power_kw: 3 })), second);
  let history = second;
  for (let seconds = 3; seconds <= 63; seconds++) history = appendHistory(history, observed(seconds));
  assert.equal(history.length, 60);
  assert.equal(history[0].time, now + 4000);
  assert.equal(appendHistory(history, observed(64, { source: "di_plus" })).length, 1);
});
