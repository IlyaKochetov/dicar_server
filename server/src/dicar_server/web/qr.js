import "./vendor/jsqr.js";

export function decodePixels({ data, width, height }) {
  return globalThis.jsQR(data, width, height, { inversionAttempts: "attemptBoth" })?.data ?? null;
}

export function decodeSource(source) {
  const width = source.videoWidth || source.width;
  const height = source.videoHeight || source.height;
  if (!width || !height) return null;
  const scale = Math.min(1, 1600 / Math.max(width, height));
  const canvas = document.createElement("canvas");
  canvas.width = Math.max(1, Math.round(width * scale));
  canvas.height = Math.max(1, Math.round(height * scale));
  const context = canvas.getContext("2d", { willReadFrequently: true });
  context.drawImage(source, 0, 0, canvas.width, canvas.height);
  return decodePixels(context.getImageData(0, 0, canvas.width, canvas.height));
}

export async function decodeImageFile(file) {
  if (!file.type.startsWith("image/")) throw new Error("Choose an image containing the pairing QR code.");
  if (file.size > 12 * 1024 * 1024) throw new Error("Choose a QR image smaller than 12 MB.");
  let bitmap;
  try { bitmap = await createImageBitmap(file); }
  catch { throw new Error("This image could not be opened. Try a PNG, JPEG, or WebP image."); }
  try { return decodeSource(bitmap); }
  finally { bitmap.close(); }
}
