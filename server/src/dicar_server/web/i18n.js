import ru from "./ru.js";

const storageKey = "dicar-language";
const catalogs = { en: {}, ru };
const messages = new Map();
const browserStorage = {
  getItem: (key) => localStorage.getItem(key),
  setItem: (key, value) => localStorage.setItem(key, value),
};
let language = "en";

export function locale() { return language; }

export function t(source, values) {
  const catalog = catalogs[language];
  const template = Object.hasOwn(catalog, source) ? catalog[source] : source;
  if (!values) return template;
  return template.replace(/\{(\w+)\}/g, (match, name) => {
    const value = values[name];
    return typeof value === "function" ? value() : value ?? match;
  });
}

export function setMessage(element, source, values) {
  messages.set(element, { source, values });
  element.textContent = t(source, values);
}

function supportedLanguage(language) {
  return Object.hasOwn(catalogs, language);
}

function savedPreference(storage) {
  try {
    const saved = storage.getItem(storageKey);
    return supportedLanguage(saved) ? saved : "system";
  } catch {
    return "system";
  }
}

function storePreference(storage, preference) {
  try { storage.setItem(storageKey, preference); }
  catch { /* The language still changes when storage is disabled. */ }
}

function systemLanguage(languages) {
  return languages.map((tag) => tag.toLowerCase().split("-")[0]).find(supportedLanguage) || "en";
}

function localizedAttributes(document) {
  return Array.from(document.querySelectorAll("[data-i18n-attrs]")).flatMap((element) =>
    element.dataset.i18nAttrs.split(" ").map((attribute) => ({
      element, attribute, source: element.getAttribute(attribute),
    })));
}

export function initializeLocalization(onChange, {
  document = globalThis.document,
  storage = browserStorage,
  languages = navigator.languages,
} = {}) {
  const preferences = document.querySelectorAll("[data-language-select]");
  const attributes = localizedAttributes(document);
  const preference = savedPreference(storage);
  const automatic = systemLanguage(languages);

  for (const element of document.querySelectorAll("[data-i18n]")) {
    setMessage(element, element.textContent.trim());
  }

  function apply(preference) {
    language = preference === "system" ? automatic : preference;
    document.documentElement.lang = language;
    for (const select of preferences) select.value = preference;
    for (const [element, { source, values }] of messages) element.textContent = t(source, values);
    for (const { element, attribute, source } of attributes) element.setAttribute(attribute, t(source));
  }

  apply(preference);
  for (const select of preferences) {
    select.addEventListener("change", () => {
      const preference = select.value;
      if (preference !== "system" && !supportedLanguage(preference)) return;
      storePreference(storage, preference);
      apply(preference);
      onChange();
    });
  }
}
