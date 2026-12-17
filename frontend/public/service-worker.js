const CACHE_NAME = 'studypilot-shell-v7';
const APP_SHELL = ['/', '/index.html'];
// Navigations try the network briefly, then fall back to the cached shell.
// On networks where DNS/connectivity hangs (observed 2026-12-15: router
// DNS black-holing these domains made the iPhone load stall on a black
// screen), an unbounded network-first fetch stalls every subresource;
// a short race keeps repeat visits instant from cache while still
// picking up new deployments whenever the network answers quickly.
const NETWORK_TIMEOUT_MS = 4000;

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

function cachePut(request, response) {
  return caches.open(CACHE_NAME).then((cache) => cache.put(request, response.clone()));
}

// Start the network fetch now, refresh the cache in the background when it
// lands (even if the caller already stopped waiting), and race a timeout.
function rawFetch(request) {
  // Never pass a navigate-mode Request object to fetch(): Safari stalls
  // or rejects such fetches inside a service worker, which wedges the
  // very navigation that would deliver recovery code (observed live on
  // iOS Safari: page stuck on the loading screen indefinitely while
  // Private Browsing, with no worker, loaded instantly). A plain URL
  // fetch has no mode restrictions and returns the same document.
  if (request.mode === 'navigate') {
    return fetch(request.url, { credentials: 'same-origin' });
  }
  try {
    return fetch(request);
  } catch {
    return fetch(request.url);
  }
}

function networkRaced(request, event) {
  const network = rawFetch(request).then((response) => {
    if (response && response.ok) cachePut(request, response).catch(() => {});
    return response;
  });
  if (event && typeof event.waitUntil === 'function') {
    event.waitUntil(network.catch(() => {}));
  }
  const timeout = new Promise((resolve) => {
    const timer = setTimeout(() => resolve(null), NETWORK_TIMEOUT_MS);
    if (timer && typeof timer.unref === 'function') timer.unref();
  });
  return Promise.race([network, timeout]).catch(() => null);
}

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

  // Hashed build assets are immutable: cache-first. Repeat visits never
  // wait on the network for JS/CSS, and a miss fetches (time-bounded, so
  // a dead network cannot stall the module load forever) + stores them.
  if (url.pathname.startsWith('/assets/')) {
    event.respondWith((async () => {
      const cached = await caches.match(event.request, { ignoreSearch: true });
      if (cached) return cached;
      const response = await networkRaced(event.request, event);
      return response || Response.error();
    })());
    return;
  }

  // Navigations and other same-origin GETs (manifest, icons): network
  // first with a short timeout, then the cached shell — never hang.
  const isNavigation = event.request.mode === 'navigate'
    || url.pathname === '/' || url.pathname === '/index.html';
  event.respondWith((async () => {
    const response = await networkRaced(event.request, event);
    if (response) return response;
    const cached = await caches.match(event.request, { ignoreSearch: true })
      || await caches.match('/index.html', { ignoreSearch: true })
      || await caches.match('/', { ignoreSearch: true });
    return cached || Response.error();
  })());
});
