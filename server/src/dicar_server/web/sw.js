const CACHE = "dicar-shell-v12";
const SHELL = ["/", "/app-assets/v12/app.css", "/app-assets/v12/theme.js", "/app-assets/v12/app.js", "/app-assets/v12/model.js",
  "/app-assets/v12/api.js", "/app-assets/v12/dashboard.js", "/app-assets/v12/vehicle-profile.js",
  "/app-assets/v12/qr.js", "/app-assets/v12/gps-history.js", "/app-assets/v12/gps-route.js", "/app-assets/v12/vendor/jsqr.js",
  "/app-assets/v12/vendor/bootstrap.min.css", "/app-assets/v12/vendor/tabler-icons.svg",
  "/app-assets/v12/location-map.js", "/app-assets/v12/vendor/leaflet.css", "/app-assets/v12/vendor/leaflet.js",
  "/app-assets/vendor/leaflet-empty.gif",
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
