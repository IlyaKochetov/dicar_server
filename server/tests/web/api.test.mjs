import assert from "node:assert/strict";
import { test } from "node:test";

const values = new Map();
globalThis.sessionStorage = {
  getItem: (key) => values.get(key) ?? null,
  setItem: (key, value) => values.set(key, value),
  removeItem: (key) => values.delete(key),
};
globalThis.window = new EventTarget();
const { api, clearSession, hasSession, signIn } = await import("../../src/dicar_server/web/api.js");
const response = (body, status = 200) => new Response(JSON.stringify(body), { status });
const tokenPair = { access_token: "access-one", refresh_token: "refresh-one", expires_in: 900 };

async function login() {
  clearSession();
  globalThis.fetch = async () => response(tokenPair);
  await signIn("owner@example.org", "test-password");
}

test("sign-in stores only a session-scoped credential and sends it as a bearer header", async () => {
  await login();
  assert.equal(hasSession(), true);
  globalThis.fetch = async (path, options) => {
    assert.equal(path, "/v1/me");
    assert.equal(options.headers.Authorization, "Bearer access-one");
    assert.equal(options.cache, "no-store");
    assert.equal(options.redirect, "error");
    return response({ email: "owner@example.org" });
  };
  assert.deepEqual(await api("/v1/me"), { email: "owner@example.org" });
  clearSession();
  assert.equal(values.size, 0);
});

test("simultaneous expired reads share one rotating refresh request", async () => {
  await login();
  let refreshes = 0;
  globalThis.fetch = async (path, options) => {
    if (path === "/v1/auth/refresh") {
      refreshes += 1;
      assert.deepEqual(JSON.parse(options.body), { refresh_token: "refresh-one" });
      await new Promise((resolve) => setTimeout(resolve, 10));
      return response({ ...tokenPair, access_token: "access-two", refresh_token: "refresh-two" });
    }
    if (options.headers.Authorization === "Bearer access-one") {
      return response({ error: { code: "invalid_access_token" } }, 401);
    }
    assert.equal(options.headers.Authorization, "Bearer access-two");
    return response({ ok: true });
  };
  assert.deepEqual(await Promise.all([api("/v1/me"), api("/v1/vehicles")]), [{ ok: true }, { ok: true }]);
  assert.equal(refreshes, 1);
  assert.equal(JSON.parse(values.get("dicar-session")).refresh_token, "refresh-two");
});

test("a command with a network error is never automatically retried", async () => {
  await login();
  let requests = 0;
  globalThis.fetch = async () => { requests += 1; throw new TypeError("Network unavailable"); };
  await assert.rejects(api("/v1/vehicles/car/commands", { method: "POST", body: "{}" }), TypeError);
  assert.equal(requests, 1);
});

test("an invalid refresh clears credentials and requests a new sign-in", async () => {
  await login();
  let expired = 0;
  window.addEventListener("dicar-session-expired", () => { expired += 1; }, { once: true });
  globalThis.fetch = async () => response({ error: { code: "invalid_refresh_token" } }, 401);
  await assert.rejects(api("/v1/me"));
  assert.equal(hasSession(), false);
  assert.equal(values.size, 0);
  assert.equal(expired, 1);
});

test("clearing a session during refresh cannot restore its credentials", async () => {
  await login();
  let complete;
  let started;
  const refreshing = new Promise((resolve) => { started = resolve; });
  globalThis.fetch = async (path) => {
    if (path === "/v1/auth/refresh") {
      started();
      return new Promise((resolve) => { complete = () => resolve(response(tokenPair)); });
    }
    return response({ error: { code: "expired" } }, 401);
  };
  const result = api("/v1/me");
  await refreshing;
  clearSession();
  complete();
  await assert.rejects(result, (error) => error.code === "session_expired");
  assert.equal(hasSession(), false);
  assert.equal(values.size, 0);
});

test("error messages cover failed login, session expiry, rate limits and connection failures", async () => {
  const { errorMessage } = await import("../../src/dicar_server/web/api.js");
  assert.match(errorMessage({ code: "invalid_credentials" }), /email or password/);
  assert.match(errorMessage({ code: "session_expired" }), /sign in again/);
  assert.match(errorMessage({ status: 429 }), /Too many/);
  assert.match(errorMessage(new TypeError()), /reach your server/);
  assert.match(errorMessage({ name: "TimeoutError" }), /reach your server/);
  assert.equal(errorMessage({ message: "Custom detail" }), "Custom detail");
  assert.match(errorMessage({}), /Something went wrong/);
});

test("unauthorized calls without a session do not try to refresh", async () => {
  clearSession();
  let requests = 0;
  globalThis.fetch = async (path, options) => {
    requests += 1;
    assert.equal(options.headers.Authorization, "Bearer ");
    return response({ error: { code: "unauthorized" } }, 401);
  };
  await assert.rejects(api("/v1/me"), (error) => error.code === "session_expired");
  assert.equal(requests, 1);
});

test("API errors without an error envelope preserve their HTTP status", async () => {
  await login();
  globalThis.fetch = async () => response({}, 503);
  await assert.rejects(api("/v1/me"), (error) => error.status === 503);
});

test("a 401 after refresh ends the session; a 503 preserves it", async () => {
  for (const status of [401, 503]) {
    await login();
    let reads = 0;
    globalThis.fetch = async (path) => {
      if (path === "/v1/auth/refresh") return response(tokenPair);
      reads += 1;
      return response({ error: { code: "test_failure" } }, reads === 1 ? 401 : status);
    };
    await assert.rejects(api("/v1/me"), (error) => error.status === status);
    assert.equal(hasSession(), status === 503);
  }
});

test("reloading restores valid credentials and ignores malformed browser storage", async () => {
  for (const stored of [null, "invalid json", "false", "{}", '{"refresh_token":"only-refresh"}',
    '{"access_token":"only-access"}', JSON.stringify(tokenPair)]) {
    if (stored === null) values.delete("dicar-session");
    else values.set("dicar-session", stored);
    const restored = await import(`../../src/dicar_server/web/api.js?restore=${encodeURIComponent(stored)}`);
    assert.equal(restored.hasSession(), stored === JSON.stringify(tokenPair));
  }
  clearSession();
});
