// The temporary source-mounted setup serves every request from the network.
self.addEventListener("install", (event) => {
  event.waitUntil(self.skipWaiting());
});

self.addEventListener("activate", (event) => {
  event.waitUntil(caches.keys().then((keys) => Promise.all(
    keys.filter((key) => key.startsWith("dicar-shell-"))
      .map((key) => caches.delete(key)),
  )).then(() => self.clients.claim()));
});
