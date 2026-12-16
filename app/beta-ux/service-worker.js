// Q86 PWA: cache shell and last report. Offline shows last report with stale label in UI.
const CACHE = 'goat-beta-ux-v1';
const SHELL = ['./index.html', './tokens.css', './ux-core.mjs', './manifest.webmanifest', './icon.svg'];
self.addEventListener('install', (e) => { e.waitUntil(caches.open(CACHE).then(c => c.addAll(SHELL))); self.skipWaiting(); });
self.addEventListener('activate', (e) => {
  e.waitUntil(caches.keys().then(keys => Promise.all(keys.filter(k => k !== CACHE).map(k => caches.delete(k)))).then(() => self.clients.claim()));
});
self.addEventListener('fetch', (e) => {
  const url = new URL(e.request.url);
  if (url.pathname.endsWith('/last-report.json')) {
    e.respondWith(fetch(e.request).then(async (res) => {
      if (res.ok) {
        const cache = await caches.open(CACHE);
        await cache.put('last-report', res.clone());
      }
      return res;
    }).catch(async () => (await caches.match('last-report')) ||
      new Response('Offline: no saved report yet. Reconnect to load today board.', { status: 503, headers: { 'Content-Type': 'text/plain' } })));
    return;
  }
  e.respondWith(caches.match(e.request).then(hit => hit || fetch(e.request)));
});
