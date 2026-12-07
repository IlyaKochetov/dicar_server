const CACHE = "dicar-shell-v4";
const SHELL = ["/", "/app-assets/v4/app.css", "/app-assets/v4/app.js", "/app-assets/v4/model.js",
  "/app-assets/v4/api.js", "/app-assets/v4/dashboard.js", "/app-assets/v4/qr.js", "/app-assets/v4/vendor/jsqr.js",
  "/app-assets/car.png", "/app-assets/v4/icons.svg",
  "/app-assets/icons/icon-192.png", "/app-assets/icons/icon-512.png", "/manifest.webmanifest"];

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(CACHE).then((cache) => cache.addAll(SHELL)));
});

self.addEventListener("activate", (event) => {
  event.waitUntil(caches.keys().then((keys) => Promise.all(
    keys.filter((key) => key.startsWith("dicar-shell-") && key !== CACHE)
      .map((key) => caches.delete(key)),
  )).then(() => self.clients.claim()));
});

self.addEventListener("fetch", (event) => {
  const url = new URL(event.request.url);
  // Only public application files enter the offline cache. Never intercept API calls.
  if (event.request.method !== "GET" || url.origin !== self.location.origin) return;
  if (event.request.mode === "navigate" && url.pathname === "/") {
    event.respondWith(fetch(event.request).catch(() => caches.match("/")));
    return;
  }
  if (!SHELL.includes(url.pathname) || url.pathname === "/") return;
  event.respondWith(caches.match(url.pathname).then((cached) => cached || fetch(event.request)));
});
