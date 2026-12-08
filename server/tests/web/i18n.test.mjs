import assert from "node:assert/strict";
import { test } from "node:test";
import { errorMessage } from "../../src/dicar_server/web/api.js";
import { telemetryValue } from "../../src/dicar_server/web/dashboard.js";
import { initializeLocalization, locale, setMessage, t } from "../../src/dicar_server/web/i18n.js";

class Element extends EventTarget {
  constructor(textContent = "") {
    super();
    this.textContent = textContent;
    this.attributes = new Map();
  }

  getAttribute(name) { return this.attributes.get(name); }
  setAttribute(name, value) { this.attributes.set(name, value); }
}

test("browser language, saved overrides, and both language controls localize the same UI", () => {
  const login = new Element();
  const settings = new Element();
  const heading = new Element("Sign in");
  const button = new Element();
  button.dataset = { i18nAttrs: "aria-label" };
  button.setAttribute("aria-label", "Close settings");
  const document = {
    documentElement: {},
    querySelectorAll: (selector) => ({
      "[data-i18n]": [heading], "[data-i18n-attrs]": [button],
      "[data-language-select]": [login, settings],
    })[selector],
  };
  const saved = new Map([["dicar-language", "invalid"]]);
  const storage = { getItem: (key) => saved.get(key), setItem: (key, value) => saved.set(key, value) };
  let changes = 0;
  initializeLocalization(() => changes++, { document, storage, languages: ["fr", "ru-Cyrl-RU"] });
  assert.equal(heading.textContent, "Войти");
  assert.equal(button.getAttribute("aria-label"), "Закрыть настройки");
  assert.equal(document.documentElement.lang, "ru");
  assert.equal(settings.value, "system");
  assert.equal(telemetryValue(7.5, "kW"), "7,5 кВт");
  assert.equal(t(errorMessage({ code: "invalid_credentials" })),
    "Неверная электронная почта или пароль. Попробуйте ещё раз.");

  const status = new Element();
  setMessage(status, "Updated {age}", { age: "1" });
  assert.equal(status.textContent, "Обновлено: 1");
  login.value = "en";
  login.dispatchEvent(new Event("change"));
  assert.equal(changes, 1);
  assert.equal(locale(), "en");
  assert.equal(saved.get("dicar-language"), "en");
  assert.equal(settings.value, "en");
  assert.equal(heading.textContent, "Sign in");
  assert.equal(status.textContent, "Updated 1");
  assert.equal(telemetryValue(7.5, "kW"), "7.5 kW");
  settings.value = "fr";
  settings.dispatchEvent(new Event("change"));
  assert.equal(locale(), "en");
  assert.equal(saved.get("dicar-language"), "en");

  settings.value = "system";
  settings.dispatchEvent(new Event("change"));
  assert.equal(login.value, "system");
  assert.equal(heading.textContent, "Войти");
  assert.equal(status.textContent, "Обновлено: 1");
  assert.equal(t("A vehicle named {name}", { name: "<car>" }), "A vehicle named <car>");
  assert.equal(t("{count} open", { count: 0 }), "Открыто: 0");

  setMessage(status, "Updated {age}", { age: () => t("{seconds}s ago", { seconds: 2 }) });
  assert.equal(status.textContent, "Обновлено: 2 с назад");
});

test("a saved locale takes precedence and an unsupported browser locale falls back to English", () => {
  const select = new Element();
  const document = {
    documentElement: {},
    querySelectorAll: (selector) => selector === "[data-language-select]" ? [select] : [],
  };
  const storage = {
    getItem: () => "ru",
    setItem: () => { throw new Error("Storage is blocked"); },
  };
  initializeLocalization(() => {}, { document, storage, languages: ["fr"] });
  assert.equal(locale(), "ru");
  select.value = "system";
  select.dispatchEvent(new Event("change"));
  assert.equal(locale(), "en");
  assert.equal(document.documentElement.lang, "en");
});
