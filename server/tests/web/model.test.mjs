import assert from "node:assert/strict";
import { test } from "node:test";
import { availability, parsePairing, temperatureStep, closures, number, fresh } from "../../src/dicar_server/web/model.js";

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
  assert.equal(closures({ fl: false, fr: null }, ["fl", "fr"], false), "Partial data");
  assert.equal(closures({ fl: false, fr: false }, ["fl", "fr"], false), "All closed");
  assert.equal(closures({ fl: true, fr: null }, ["fl", "fr"], false), "1 open");
  assert.equal(closures({ fl: 0, fr: 0 }, ["fl", "fr"], 0), "All closed");
  assert.equal(number(null), "—");
  assert.equal(number(0), "0");
  assert.equal(number(1.4), "1");
  for (const invalid of [NaN, Infinity, "3", undefined]) assert.equal(number(invalid), "—");
});
