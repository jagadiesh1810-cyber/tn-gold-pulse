const CACHE_NAME = "tn-gold-pulse-v2";

self.addEventListener("install", () => {
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.map((key) => caches.delete(key)))
    )
  );
  self.clients.claim();
});

self.addEventListener("fetch", (event) => {
  // Always use network for API calls and local Vite dev modules
  if (
    event.request.url.includes("/api/") ||
    event.request.url.includes("localhost") ||
    event.request.url.includes("127.0.0.1")
  ) {
    return;
  }
  event.respondWith(
    fetch(event.request).catch(() => caches.match(event.request))
  );
});
