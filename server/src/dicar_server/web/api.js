const STORAGE_KEY = "dicar-session";
let tokens = readSession();
let refreshFlight = null;
let generation = 0;

function readSession() {
  try {
    const stored = JSON.parse(sessionStorage.getItem(STORAGE_KEY));
    if (typeof stored.access_token !== "string" || typeof stored.refresh_token !== "string") return null;
    return stored;
  }
  catch { return null; }
}

export function hasSession() { return Boolean(tokens?.refresh_token); }

function saveSession(value) {
  tokens = value;
  try {
    if (value) sessionStorage.setItem(STORAGE_KEY, JSON.stringify(value));
    else sessionStorage.removeItem(STORAGE_KEY);
  } catch { /* Memory-only sign-in still works when browser storage is disabled. */ }
}

export function clearSession() {
  generation += 1;
  saveSession(null);
}

export function errorMessage(error) {
  const messages = {
    invalid_credentials: "That email or password doesn’t match. Please try again.",
    invalid_request: "Check the information you entered and try again.",
    offline_stale_or_unsafe: "The car must be online, freshly reporting, and stationary in Park.",
    unsupported_or_disabled: "This control is unavailable or disabled on your head unit.",
    command_in_progress: "Another command is still waiting for a result.",
    temperature_out_of_range_or_step: "Choose a temperature supported by your head unit.",
    pairing_unavailable: "That pairing code has expired or was used. Start pairing again in the car.",
    rate_limited: "Too many requests. Wait a minute before trying again.",
    vehicle_not_found: "This vehicle is no longer paired with your account.",
  };
  if (error.code === "session_expired") return "Your session has ended. Please sign in again.";
  if (messages[error.code]) return messages[error.code];
  if (error.status === 429) return messages.rate_limited;
  if (error instanceof TypeError || error.name === "TimeoutError") {
    return "Can’t reach your server. Check your connection and try again.";
  }
  return error.message || "Something went wrong. Please try again.";
}

async function request(path, options = {}) {
  const response = await fetch(path, { ...options, cache: "no-store", credentials: "omit",
    redirect: "error", signal: AbortSignal.timeout(12000),
    headers: { "Content-Type": "application/json", ...options.headers } });
  if (response.status === 204) return null;
  const body = await response.json();
  if (!response.ok) {
    const error = new Error("The server could not complete this request.");
    error.status = response.status;
    error.code = body.error?.code;
    throw error;
  }
  return body;
}

export async function signIn(email, password) {
  const current = ++generation;
  const result = await request("/v1/auth/login", {
    method: "POST", body: JSON.stringify({ email, password }),
  });
  if (current === generation) saveSession(result);
}

async function renew() {
  const current = generation;
  try {
    const next = await request("/v1/auth/refresh", {
      method: "POST", body: JSON.stringify({ refresh_token: tokens.refresh_token }),
    });
    if (current === generation) saveSession(next);
  } catch (error) {
    if (error.status === 401) expireSession();
    throw error;
  }
}

function expireSession() {
  clearSession();
  window.dispatchEvent(new Event("dicar-session-expired"));
}

export async function api(path, options = {}) {
  const current = generation;
  try {
    return await authorizedRequest(path, options);
  } catch (error) {
    if (error.status !== 401) throw error;
    if (!tokens?.refresh_token || current !== generation) {
      throw Object.assign(new Error("Session ended."), { code: "session_expired" });
    }
    if (!refreshFlight) refreshFlight = renew().finally(() => { refreshFlight = null; });
    await refreshFlight;
    if (current !== generation) throw Object.assign(new Error("Session ended."), { code: "session_expired" });
    return await retryAuthorizedRequest(path, options);
  }
}

function authorizedRequest(path, options) {
  return request(path, { ...options,
    headers: { ...options.headers, Authorization: `Bearer ${tokens?.access_token || ""}` } });
}

async function retryAuthorizedRequest(path, options) {
  try { return await authorizedRequest(path, options); }
  catch (error) {
    if (error.status === 401) expireSession();
    throw error;
  }
}
