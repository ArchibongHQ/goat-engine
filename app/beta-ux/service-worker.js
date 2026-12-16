// Q86 PWA: cache shell and last report. Offline shows last report with stale label in UI.
// Privacy: only same-origin GET last-report responses are cached, and never
// when the server marks them private or no-store. Cached reports are served
// with an x-goat-stale header so the UI can label them. Cache name bumps
// whenever these rules change, so activate purges older cached reports.
const CACHE = 'goat-beta-ux-v2';
const SHELL = ['./index.html', './tokens.css', './ux-core.mjs', './manifest.webmanifest', './icon.svg'];
self.addEventListener('install', (e) => { e.waitUntil(caches.open(CACHE).then(c => c.addAll(SHELL))); self.skipWaiting(); });
self.addEventListener('activate', (e) => {
  e.waitUntil(caches.keys().then(keys => Promise.all(keys.filter(k => k !== CACHE).map(k => caches.delete(k)))).then(() => self.clients.claim()));
});
const cacheable = (res) => {
  if (!res.ok) return false;
  const cc = (res.headers.get('Cache-Control') || '').toLowerCase();
  return !cc.includes('no-store') && !cc.includes('private');
};
self.addEventListener('fetch', (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== 'GET' || url.origin !== self.location.origin) return;
  if (url.pathname.endsWith('/last-report.json')) {
    e.respondWith(fetch(e.request).then(async (res) => {
      if (cacheable(res)) {
        const cache = await caches.open(CACHE);
        await cache.put('last-report', res.clone());
      }
      return res;
    }).catch(async () => {
      const hit = await caches.match('last-report');
      if (!hit) {
        return new Response('Offline: no saved report yet. Reconnect to load today board.', { status: 503, headers: { 'Content-Type': 'text/plain', 'x-goat-stale': '1' } });
      }
      const headers = {};
      hit.headers.forEach((v, k) => { headers[k] = v; });
      headers['x-goat-stale'] = '1';
      return new Response(await hit.text(), { status: hit.status, headers });
    }));
    return;
  }
  e.respondWith(caches.match(e.request).then(hit => hit || fetch(e.request)));
});
