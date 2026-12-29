/* Destinity Inspire Task Manager — service worker.
 *
 * Scope: installable app shell with ONLINE data. We deliberately never cache
 * authenticated HTML or data — pages carry per-user content and antiforgery
 * tokens, so reusing them across sessions would be both stale and unsafe.
 *
 *   • Static assets (css/js/img/fonts) → cache-first (fast, offline-capable).
 *   • Page navigations               → network-first, fall back to /offline.html.
 *   • /api/*, /hubs/*, /Account/*, /health/* → never intercepted (always network).
 *
 * Bump CACHE_VERSION on each deploy that changes the precached shell so old
 * caches are purged on activate.
 */
const CACHE_VERSION = 'v2';
const STATIC_CACHE  = `tt-static-${CACHE_VERSION}`;

// Minimal shell that should be available offline. Versioned assets (app.css via
// asp-append-version) are added to the cache on first fetch by cacheFirst().
const PRECACHE = [
  '/offline.html',
  '/css/brand.css',
  '/js/tasks.js',
  '/js/tt-select.js',
  '/assets/img/destinity-inspire.svg',
  '/assets/img/pwa/icon-192.png',
];

const STATIC_RE = /\.(?:css|js|mjs|svg|png|jpg|jpeg|webp|gif|ico|woff2?|ttf|otf)$/i;

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(STATIC_CACHE)
      // Don't let one missing asset abort the whole install.
      .then((cache) => Promise.allSettled(PRECACHE.map((u) => cache.add(u))))
  );
  // Note: no skipWaiting() here — a new SW stays "waiting" so the page can show
  // an update toast and activate it on the user's "Refresh" (see _Layout).
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== STATIC_CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

// Let the page tell a waiting SW to take over immediately (see registration script).
self.addEventListener('message', (event) => {
  if (event.data === 'SKIP_WAITING') self.skipWaiting();
});

self.addEventListener('fetch', (event) => {
  const req = event.request;

  // Only same-origin GET is ever cached. POSTs, CDN scripts, etc. pass straight through.
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;

  // Authenticated data + realtime + auth flow: must always hit the network untouched.
  const p = url.pathname;
  if (p.startsWith('/api/') || p.startsWith('/hubs/') ||
      p.startsWith('/Account/') || p.startsWith('/health/')) {
    return;
  }

  // Static assets → cache-first.
  if (STATIC_RE.test(p) || p.startsWith('/assets/') || p.startsWith('/css/') ||
      p.startsWith('/js/') || p.startsWith('/lib/')) {
    event.respondWith(cacheFirst(req));
    return;
  }

  // HTML page loads → network-first, offline fallback. Never cached (per-user + CSRF).
  if (req.mode === 'navigate') {
    event.respondWith(
      fetch(req).catch(() => caches.match('/offline.html', { ignoreSearch: true }))
    );
    return;
  }
});

async function cacheFirst(req) {
  const cached = await caches.match(req, { ignoreVary: true });
  if (cached) return cached;
  try {
    const res = await fetch(req);
    if (res && res.ok && res.type === 'basic') {
      const cache = await caches.open(STATIC_CACHE);
      cache.put(req, res.clone());
    }
    return res;
  } catch (err) {
    return cached || Response.error();
  }
}
