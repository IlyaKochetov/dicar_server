import { setMessage, t } from "./i18n.js";
import { api, errorMessage } from "./api.js";
import { vehicleDisplayName } from "./model.js";

const $ = (id) => document.getElementById(id);
const dialog = $("vehicle-profile-dialog");
const modelSelect = $("vehicle-model");
const colorInput = $("vehicle-color");
const colorPicker = $("vehicle-color-picker");
const paintSelect = $("vehicle-paint");
const groups = { dynasty: "BYD Dynasty", ocean: "BYD Ocean", other: "Other BYD models" };
const hexColor = /^#[0-9a-f]{6}$/i;
const customPaint = "custom";

let draft;
let catalog;

function modelLabel(model) {
  const localNames = [model.name_zh, ...model.aliases].filter(Boolean).join(", ");
  return localNames ? `${model.name} (${localNames})` : model.name;
}

function paintsFor(model) {
  return model?.paints ?? [];
}

function vehiclePaint({ model, paint_id: paintId, color }) {
  const paints = paintsFor(model);
  if (paintId) return paints.find((paint) => paint.id === paintId);
  const matches = paints.filter((paint) => paint.hex === color?.toLowerCase());
  return matches.length === 1 ? matches[0] : undefined;
}

export function renderVehicleImage(img, vehicle) {
  const image = vehicle && (vehiclePaint(vehicle)?.image ??
    paintsFor(vehicle.model).find((paint) => paint.image)?.image);
  if (!image) {
    img.hidden = true;
    img.removeAttribute("src");
    return;
  }
  if (img.getAttribute("src") === image) return;
  img.onerror = () => { img.hidden = true; };
  img.src = image;
  img.hidden = false;
}

export function renderVehicleProfile(vehicle) {
  $("vehicle-profile-panel").hidden = !vehicle;
  renderVehicleImage($("paired-vehicle-image"), vehicle);
  if (!vehicle) return;
  const { model, color, model_year: year } = vehicle;
  $("paired-name").textContent = vehicleDisplayName(vehicle);
  $("paired-model").textContent = model ? `${model.brand} ${modelLabel(model)}` : t("Unassigned");
  $("paired-year").textContent = year ?? t("Unassigned");
  $("paired-color").textContent = vehiclePaint(vehicle)?.name ?? color ?? t("Unassigned");
  renderSwatch($("paired-color-swatch"), color);
}

export function renderVehicleIdentity({ model, color, model_year: year } = {}) {
  const name = model ? `${model.brand} ${model.name}` : "";
  const strip = $("vehicle-model-label");
  strip.textContent = [name, year].filter(Boolean).join(" ");
  strip.hidden = !strip.textContent;
  renderSwatch($("vehicle-color-swatch"), color);
}

function renderSwatch(swatch, color) {
  swatch.hidden = !hexColor.test(color ?? "");
  swatch.style.backgroundColor = swatch.hidden ? "" : color;
}

function setModelOptions(models, vehicle) {
  const options = [new Option(t("Unassigned"), "")];
  for (const [series, label] of Object.entries(groups)) {
    const group = document.createElement("optgroup");
    group.label = t(label);
    for (const model of models.filter((entry) => entry.series === series)) {
      group.append(new Option(modelLabel(model), model.id));
    }
    if (group.children.length) options.push(group);
  }
  if (vehicle.model_id && !models.some((model) => model.id === vehicle.model_id)) {
    const model = vehicle.model ? modelLabel(vehicle.model) : vehicle.model_id;
    options.push(new Option(model, vehicle.model_id));
  }
  modelSelect.replaceChildren(...options);
  modelSelect.value = vehicle.model_id ?? "";
}

function setModelStatus(message) {
  const status = $("vehicle-model-status");
  setMessage(status, message);
  status.hidden = !message;
}

function setCustomColor(color) {
  colorInput.value = color ?? "";
  colorPicker.value = hexColor.test(color ?? "") ? color : "#64748b";
}

function setPaintOptions(model, paintId) {
  const paints = paintsFor(model);
  paintSelect.replaceChildren(
    new Option(t("Unassigned"), ""),
    ...paints.map((paint) => new Option(paint.name, paint.id)),
    new Option(t("Custom color"), customPaint),
  );
  paintSelect.disabled = paints.length === 0;
  $("vehicle-paint-controls").hidden = paintSelect.disabled;
  paintSelect.value = paints.some((paint) => paint.id === paintId)
    ? paintId : colorInput.value ? customPaint : "";
  renderPaintPreview(model);
}

function paintFields(model) {
  const choice = paintSelect.disabled ? customPaint : paintSelect.value;
  const paint = paintsFor(model).find((entry) => entry.id === choice);
  const customColor = choice === customPaint ? colorInput.value.toLowerCase() : "";
  return { paint_id: paint?.id ?? null, color: paint?.hex ?? (customColor || null) };
}

function renderPaintPreview(model) {
  const paint = paintFields(model);
  const custom = paintSelect.disabled || paintSelect.value === customPaint;
  $("vehicle-custom-color").hidden = colorInput.disabled = colorPicker.disabled = !custom;
  renderSwatch($("vehicle-paint-swatch"), paint.color);
  renderVehicleImage($("vehicle-profile-preview"), { model, ...paint });
}

function readFields(model) {
  const year = $("vehicle-year");
  return {
    display_name: $("vehicle-name").value.trim(),
    model_id: modelSelect.value || null,
    model_year: year.value ? year.valueAsNumber : null,
    ...paintFields(model),
  };
}

export function openVehicleProfile(vehicle) {
  $("vehicle-name").value = vehicle.display_name;
  $("vehicle-year").value = vehicle.model_year ?? "";
  setCustomColor(vehicle.color);
  setMessage($("vehicle-profile-status"), "");
  $("vehicle-profile-save").disabled = false;
  setModelOptions(catalog ?? [], vehicle);
  modelSelect.disabled = !catalog;
  setModelStatus(catalog ? "" : "Loading models…");
  setPaintOptions(vehicle.model, vehicle.paint_id);

  const editing = { id: vehicle.id, model: vehicle.model, fields: readFields(vehicle.model) };
  draft = editing;
  dialog.showModal();
  if (!catalog) loadModelOptions(vehicle, editing);
}

async function loadModelOptions(vehicle, editing) {
  try {
    catalog = await api("/v1/vehicle-models");
    if (draft !== editing || !dialog.open) return;
    setModelOptions(catalog, vehicle);
    modelSelect.disabled = false;
    setModelStatus("");
  } catch (error) {
    if (draft === editing && dialog.open) setModelStatus(errorMessage(error));
  }
}

export function vehicleProfileSubmission() {
  const fields = readFields(draft.model);
  const changes = Object.fromEntries(
    Object.entries(fields).filter(([field, value]) => value !== draft.fields[field]),
  );
  if ("model_id" in changes && fields.paint_id) changes.paint_id = fields.paint_id;
  return { id: draft.id, changes };
}

modelSelect.addEventListener("change", () => {
  setCustomColor(paintFields(draft.model).color);
  draft.model = catalog.find((model) => model.id === modelSelect.value);
  setPaintOptions(draft.model, null);
});
paintSelect.addEventListener("change", () => renderPaintPreview(draft.model));
colorPicker.addEventListener("input", () => {
  colorInput.value = colorPicker.value;
  renderPaintPreview(draft.model);
});
colorInput.addEventListener("input", () => {
  if (hexColor.test(colorInput.value)) colorPicker.value = colorInput.value;
  renderPaintPreview(draft.model);
});
