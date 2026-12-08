import assert from "node:assert/strict";
import { test } from "node:test";
import { drawRoute, gpsDayRange, projectRoute, todayForDateInput } from "../../src/dicar_server/web/gps-route.js";

test("the date picker queries one local calendar day", () => {
  const date = new Date(2026, 11, 8, 23, 55);
  assert.equal(todayForDateInput(date), "2026-12-08");
  assert.deepEqual(gpsDayRange("2026-12-08"), {
    start: new Date(2026, 11, 8).toISOString(),
    end: new Date(2026, 11, 9).toISOString(),
  });
});

test("track crosses the dateline and shows a break after missing fixes", () => {
  const route = projectRoute([
    { latitude_deg: 0, longitude_deg: 179.99, observed_at: "2026-12-08T11:00:00Z" },
    { latitude_deg: 0.01, longitude_deg: -179.99, observed_at: "2026-12-08T11:00:20Z" },
    { latitude_deg: 0.02, longitude_deg: -179.98, observed_at: "2026-12-08T11:04:00Z" },
  ]);
  assert.equal(route.west, 0);
  assert.ok(Math.abs(route.east - 0.03) < 1e-8);
  assert.equal(route.north, -0.02);
  assert.deepEqual(route.path.map((point) => point.gap), [false, false, true]);
});

test("the route trace skips missing segments and marks the selected fix", (context) => {
  globalThis.window = { devicePixelRatio: 2 };
  globalThis.getComputedStyle = () => ({ getPropertyValue: () => "#00f" });
  context.after(() => { delete globalThis.window; delete globalThis.getComputedStyle; });
  const paths = [];
  let marker;
  const drawing = {
    scale() {}, stroke() {}, fill() {},
    beginPath() { paths.push([]); },
    moveTo() { paths.at(-1).push("move"); },
    lineTo() { paths.at(-1).push("line"); },
    arc(x, y) { marker = { x, y }; },
  };
  const canvas = { getBoundingClientRect: () => ({ width: 300, height: 200 }), getContext: () => drawing };
  const route = { path: [{x: 0, y: 0}, {x: 1, y: 0}, {x: 2, y: 0, gap: true}], west: 0, east: 2, north: 0, south: 0 };
  drawRoute(canvas, route, 1);
  assert.equal(canvas.width, 600);
  assert.deepEqual(paths.slice(0, 2), [["move", "line", "move"], ["move", "line"]]);
  assert.deepEqual(marker, { x: 150, y: 100 });
});
