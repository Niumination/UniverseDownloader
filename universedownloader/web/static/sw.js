/* Service worker shell UniverseDownloader: cache aset statis, API selalu jaringan. */
"use strict";

const CACHE = "uvd-shell-v1";
const SHELL = [
  "/",
  "/static/style.css",
  "/static/app.js",
  "/favicon.svg",
  "/manifest.webmanifest",
];

self.addEventListener("install", (ev) => {
  ev.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (ev) => {
  ev.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (ev) => {
  const url = new URL(ev.request.url);
  if (ev.request.method !== "GET" || url.pathname.startsWith("/api/")) return; // API: jaringan
  ev.respondWith(
    caches.match(ev.request).then((hit) =>
      hit || fetch(ev.request).then((res) => {
        const copy = res.clone();
        caches.open(CACHE).then((c) => c.put(ev.request, copy)).catch(() => {});
        return res;
      })
    )
  );
});
