/* Offline-First Service Worker: caches app shell, CSS, JS & school campus photo */
const CACHE_NAME = "vs-fees-shell-v1";
const ASSETS = [
  "/",
  "/manifest.json",
  "/css/styles.css",
  "/css/print.css",
  "/js/utils.js",
  "/js/api.js",
  "/js/print_templates.js",
  "/js/admin.js",
  "/js/editor.js",
  "/js/accountant.js",
  "/js/app.js",
  "/assets/school-campus.jpg",
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => cache.addAll(ASSETS)).then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k)))
    ).then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const url = new URL(event.request.url);
  // Never intercept API calls — those always hit the local Python SQLite server directly
  if (url.pathname.startsWith("/api/")) return;
  event.respondWith(
    fetch(event.request)
      .then((resp) => {
        if (resp && resp.status === 200 && event.request.method === "GET") {
          const clone = resp.clone();
          caches.open(CACHE_NAME).then((c) => c.put(event.request, clone));
        }
        return resp;
      })
      .catch(() => caches.match(event.request).then((m) => m || caches.match("/")))
  );
});
