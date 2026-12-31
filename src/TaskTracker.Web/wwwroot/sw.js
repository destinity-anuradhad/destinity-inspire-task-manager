/* Destinity Inspire Task Manager â€” service worker.
 *
 * Scope: installable app shell with ONLINE data. We deliberately never cache
 * authenticated HTML or data â€” pages carry per-user content and antiforgery
 * tokens, so reusing them across sessions would be both stale and unsafe.
 *
 *   â€¢ Stylesheets + app JS (/css/*, /js/*)   â†’ network-first (UI changes always
 *                                               show when online; cache offline).
 *   â€¢ Other static (images/fonts/vendor libs) â†’ cache-first (fast, offline-ready).
 *   â€¢ Page navigations                        â†’ network-first, fall back to /offline.html.
 *   â€¢ /api/*, /hubs/*, /Account/*, /health/*  â†’ never intercepted (always network).
 *
 * The SW calls skipWaiting()/clients.claim() so a new version takes over on the
 * next load automatically (the page reloads once on controllerchange). No
 * "clear site data" dance needed. Bump CACHE_VERSION on each shell change.
 */
const CACHE_VERSION = 'v6-glass';
const STATIC_CACHE  = `tt-static-${CACHE_VERSION}`;

// Minimal shell for offline. NOTE: brand.css / app JS are intentionally NOT
// precached â€” they change often and are served fresh (network-first) so the UI
// is never stuck on a stale copy.
const PRECACHE = [
  '/offline.html',
  '/assets/img/destinity-glass.png',
  '/assets/img/pwa/glass-icon-192.png',
];

const STATIC_RE = /\.(?:svg|png|jpg|jpeg|webp|gif|ico|woff2?|ttf|otf)$/i;

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(STATIC_CACHE)
      // Don't let one missing asset abort the whole install.
      .then((cache) => Promise.allSettled(PRECACHE.map((u) => cache.add(u))))
      .then(() => self.skipWaiting())   // take over ASAP â€” no manual "Refresh" needed
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== STATIC_CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

// Back-compat: a page can still ask a waiting SW to activate.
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

  // Stylesheets + app JS â†’ network-first so UI/behaviour changes always show.
  if (p.endsWith('.css') || p.startsWith('/css/') || p.startsWith('/js/')) {
    event.respondWith(networkFirst(req));
    return;
  }

  // Other static assets (images, fonts, vendor libs) â†’ cache-first.
  if (STATIC_RE.test(p) || p.startsWith('/assets/') || p.startsWith('/lib/')) {
    event.respondWith(cacheFirst(req));
    return;
  }

  // HTML page loads â†’ network-first, offline fallback. Never cached (per-user + CSRF).
  if (req.mode === 'navigate') {
    event.respondWith(
      fetch(req).catch(() => caches.match('/offline.html', { ignoreSearch: true }))
    );
    return;
  }
});

async function networkFirst(req) {
  try {
    const res = await fetch(req);
    if (res && res.ok && res.type === 'basic') {
      const cache = await caches.open(STATIC_CACHE);
      cache.put(req, res.clone());
    }
    return res;
  } catch (err) {
    return (await caches.match(req, { ignoreVary: true })) || Response.error();
  }
}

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
