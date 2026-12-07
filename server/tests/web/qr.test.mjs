import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { decodePixels, decodeImageFile } from "../../src/dicar_server/web/qr.js";

const require = createRequire(import.meta.url);
globalThis.jsQR = require("../../src/dicar_server/web/vendor/jsqr.js");
const fixture = JSON.parse(readFileSync(new URL("./fixtures/pairing-qr.json", import.meta.url)));

function pixels(inverted = false) {
  const scale = 5;
  const width = (fixture.matrix.length + 8) * scale;
  const data = new Uint8ClampedArray(width * width * 4).fill(255);
  for (let y = 0; y < width; y++) {
    for (let x = 0; x < width; x++) {
      const row = Math.floor(y / scale) - 4;
      const col = Math.floor(x / scale) - 4;
      const dark = fixture.matrix[row]?.[col] === "1";
      const value = dark !== inverted ? 0 : 255;
      data.set([value, value, value, 255], (y * width + x) * 4);
    }
  }
  return { data, width, height: width };
}

test("decodes a real pairing QR without native BarcodeDetector", () => {
  assert.equal(decodePixels(pixels()), fixture.payload);
  assert.equal(decodePixels(pixels(true)), fixture.payload);
});

test("an image without a QR returns no pairing data", () => {
  assert.equal(decodePixels({ data: new Uint8ClampedArray(100 * 100 * 4).fill(255), width: 100, height: 100 }), null);
});

test("file decoding rejects non-images and oversized input before loading pixels", async () => {
  await assert.rejects(decodeImageFile(new Blob(["text"], { type: "text/plain" })), /image/i);
  await assert.rejects(decodeImageFile({ type: "image/png", size: 12 * 1024 * 1024 + 1 }), /12 MB/);
  for (const size of [1024, 12 * 1024 * 1024]) {
    const invalidImage = new Blob([new Uint8Array(size)], { type: "image/png" });
    await assert.rejects(decodeImageFile(invalidImage), /could not be opened/);
  }
});
