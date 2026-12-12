const CACHE_NAME = 'studypilot-shell-v3';
const APP_SHELL = ['/', '/index.html'];

self.addEventListener('install', (event) => {
  event.waitUntil(caches.open(CACHE_NAME).then((cache) => cache.addAll(APP_SHELL)));
  self.skipWaiting();
});

self.addEventListener('activate', (event) => {
  event.waitUntil((async () => {
    const keys = await caches.keys();
    await Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k)));
    await self.clients.claim();
  })());
});

self.addEventListener('fetch', (event) => {
  const url = new URL(event.request.url);
  // Never cache API or non-GET requests (protects private/authenticated data).
  if (event.request.method !== 'GET' || url.pathname.startsWith('/api/')) {
    return;
  }
  // Cross-origin requests (fonts, etc.) use default browser handling.
  if (url.origin !== self.location.origin) {
    return;
  }
  // Network-first for every same-origin GET (navigations and assets):
  // the app must never serve a stale shell or stale JS/CSS when online.
  // The cache is only an offline fallback.
  event.respondWith((async () => {
    try {
      const response = await fetch(event.request);
      if (response.ok) {
        const cache = await caches.open(CACHE_NAME);
        cache.put(event.request, response.clone());
      }
      return response;
    } catch {
      const cached = await caches.match(event.request, { ignoreSearch: true });
      return cached || (await caches.match('/index.html')) || Response.error();
    }
  })());
});
