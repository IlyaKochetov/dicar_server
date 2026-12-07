import { api, errorMessage } from "./api.js";

const $ = (id) => document.getElementById(id);
const dialog = $("vehicle-profile-dialog");
const modelSelect = $("vehicle-model");
const colorInput = $("vehicle-color");
const colorPicker = $("vehicle-color-picker");
const groups = { dynasty: "BYD Dynasty", ocean: "BYD Ocean", other: "Other BYD models" };
const hexColor = /^#[0-9a-f]{6}$/i;

let draft;
let catalog;

function modelLabel(model) {
  const localNames = [model.name_zh, ...model.aliases].filter(Boolean).join(", ");
  return localNames ? `${model.name} (${localNames})` : model.name;
}

export function renderVehicleProfile(vehicle) {
  $("vehicle-profile-panel").hidden = !vehicle;
  renderVehicleIdentity(vehicle ?? {});
  if (!vehicle) return;
  const { model, color, model_year: year } = vehicle;
  $("paired-name").textContent = vehicle.display_name;
  $("paired-model").textContent = model ? `${model.brand} ${modelLabel(model)}` : "Unassigned";
  $("paired-year").textContent = year ?? "Unassigned";
  $("paired-color").textContent = color ?? "Unassigned";
}

function renderVehicleIdentity({ model, color, model_year: year }) {
  const name = model ? `${model.brand} ${model.name}` : "";
  const strip = $("vehicle-model-label");
  strip.textContent = [name, year].filter(Boolean).join(" ");
  strip.hidden = !strip.textContent;
  const swatch = $("vehicle-color-swatch");
  swatch.hidden = !color;
  swatch.style.backgroundColor = color ?? "";
}

function setModelOptions(models, vehicle) {
  const options = [new Option("Unassigned", "")];
  for (const [series, label] of Object.entries(groups)) {
    const group = document.createElement("optgroup");
    group.label = label;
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
  status.textContent = message;
  status.hidden = !message;
}

function readFields() {
  const year = $("vehicle-year");
  return {
    display_name: $("vehicle-name").value.trim(),
    color: colorInput.value.toLowerCase() || null,
    model_id: modelSelect.value || null,
    model_year: year.value ? year.valueAsNumber : null,
  };
}

export function openVehicleProfile(vehicle) {
  $("vehicle-name").value = vehicle.display_name;
  $("vehicle-year").value = vehicle.model_year ?? "";
  colorInput.value = vehicle.color ?? "";
  colorPicker.value = vehicle.color ?? "#64748b";
  $("vehicle-profile-status").textContent = "";
  $("vehicle-profile-save").disabled = false;
  setModelOptions(catalog ?? [], vehicle);
  modelSelect.disabled = !catalog;
  setModelStatus(catalog ? "" : "Loading models…");

  const editing = { id: vehicle.id, fields: readFields() };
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
  const changes = Object.fromEntries(
    Object.entries(readFields()).filter(([field, value]) => value !== draft.fields[field]),
  );
  return { id: draft.id, changes };
}

colorPicker.addEventListener("input", () => { colorInput.value = colorPicker.value; });
colorInput.addEventListener("input", () => {
  if (hexColor.test(colorInput.value)) colorPicker.value = colorInput.value;
});
