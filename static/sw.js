const CACHE = "shanklife-shell-2.1.17";
const PUBLIC_ASSETS = [
  "/static/trackman-round-shots.js?v=2.1.17",
  "/static/trackman-round-shots.css?v=2.1.17",
  "/static/trackman-shot-map.js?v=2.1.17",
  "/static/vendor/leaflet-1.9.4/leaflet-src.esm.js?v=2.1.17",
  "/static/vendor/leaflet-1.9.4/leaflet.css?v=2.1.17",
  "/static/trackman-swing.css?v=2.1.17",
  "/static/trackman-swing.js?v=2.1.17",
  "/static/trackman-swing-math.js?v=2.1.17",
  "/static/starttider.css?v=2.1.5",
  "/static/starttider.js?v=2.1.5",
  "/static/sports.css?v=2.0.0-r5",
  "/static/sports.js?v=2.0.0-r4",
  "/static/sports-icons.svg",
  "/static/style.css?v=2.0.0",
  "/static/trackman.js?v=2.0.0",
  "/static/shanklife-favicon.png",
  "/static/shanklife-icon-192.png",
  "/static/shanklife-icon-512.png",
  "/static/balletour-icon-192.png",
  "/static/balletour-icon-512.png"
];

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(CACHE).then((cache) => cache.addAll(PUBLIC_ASSETS)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (event) => {
  event.waitUntil(caches.keys().then((keys) => Promise.all(keys.filter((key) => key !== CACHE).map((key) => caches.delete(key)))).then(() => self.clients.claim()));
});

self.addEventListener("fetch", (event) => {
  const url = new URL(event.request.url);
  if (event.request.method !== "GET" || url.origin !== self.location.origin || !url.pathname.startsWith("/static/")) return;
  event.respondWith(caches.match(event.request).then((cached) => cached || fetch(event.request)));
});
