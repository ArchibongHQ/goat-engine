// Refill slice 2, 17 Dec 2026. Wires seven BUILT items into the
// localhost app (8788). Localhost proof only, stays BUILT under the
// strict DONE rule: refs 76, 77, 97, 124, 134, 163, 184.
// No spend, no secrets, no vendor call, no invented proof.
import { renderSafeMarkdown } from '../qqueue/ai-security/src/render.mjs';

// Q56 ref 134. No unsafe-inline: the page script and style live in
// same-origin /app.js and /app.css, buttons use data-action with one
// delegated listener, and no style attributes remain. Everything is
// locked to this origin, so no external script, image, frame, object
// or form target can be injected.
const CSP_DIRECTIVES = [
  "default-src 'self'",
  "script-src 'self'",
  "style-src 'self'",
  "img-src 'self' data:",
  "connect-src 'self'",
  "font-src 'self'",
  "object-src 'none'",
  "base-uri 'self'",
  "form-action 'self'",
  "frame-ancestors 'none'",
  "worker-src 'self'",
  "manifest-src 'self'",
];
export const CSP = CSP_DIRECTIVES.join('; ');

// Clerk page wiring: only when Clerk is configured does the policy
// widen, and only to the exact Clerk frontend API host decoded from
// the publishable key, plus Clerk avatar images and the bot-check
// host Clerk sign-up may call. No wildcard, no unsafe-inline: the
// sign-in UI is our own headless buttons, not Clerk components, so
// no inline style allowance is needed. Unconfigured stays locked.
export function cspWithClerkHost(host) {
  if (!host || !/^[a-z0-9.-]+$/i.test(host)) return CSP;
  const api = `https://${host}`;
  const swap = {
    'script-src': `script-src 'self' ${api} https://challenges.cloudflare.com`,
    'img-src': "img-src 'self' data: https://img.clerk.com",
    'connect-src': `connect-src 'self' ${api} https://challenges.cloudflare.com`,
    'worker-src': "worker-src 'self' blob:",
  };
  const out = CSP_DIRECTIVES.map((d) => swap[d.split(' ')[0]] || d);
  out.push(`frame-src ${api} https://challenges.cloudflare.com`);
  return out.join('; ');
}

// Q17 ref 97. Same words as docs/never-list.md. Status stays
// unsigned draft until the owner signs; the page says so plainly.
export const NEVER_LIST = Object.freeze({
  status: 'draft-unsigned',
  note: 'Ready to land, unsigned. Signing this wording is the owner step that closes Q17.',
  revenue: 'Revenue comes from subscriptions and passes only.',
  never: [
    'Bookmaker affiliate or referral income, in any form, including commission, revenue share, cost per acquisition, or paid placement.',
    'Bet placement on behalf of a user.',
    'Holding user funds, stakes, or bookmaker balances.',
    'Odds comparison as the primary feature.',
    'A tipster marketplace, or selling another person picks.',
    'Custody of bookmaker credentials. Users load their own codes with their own accounts.',
    'Guaranteed-win, profit, or risk-free claims. Public numbers follow the claims policy.',
    'Selling personal data.',
    'Auto-renewing a pass without the user choosing to pay again.',
    'Padded slips, invented users, or unlabelled example testimonials.',
  ],
  merchantDescription: 'A subscription service that analyses football fixtures and builds checked slips. Slip code conversion targets are in local testing only, with 0 live routes proven. It does not place bets, hold user funds, or earn bookmaker affiliate income.',
});

// Promise 20 ref 77. Read-only announcements first. No posting, no
// replies, no invented winners or user counts. Items are service
// facts a reader can check, dated, newest first.
export const ANNOUNCEMENTS = Object.freeze([
  { id: 'ann-2026-12-17-local-beta', date: '2026-12-17', title: 'Local beta build',
    body: 'The subscriber app is being built and tested on localhost first. Nothing here is a live launch, and no payment is taken on this build.' },
  { id: 'ann-2026-12-17-honest-board', date: '2026-12-17', title: 'Empty slips stay empty',
    body: 'Thin slips ship short and are never padded to a quota. A withheld board is fixed at its cause, never shipped by weakening a gate.' },
  { id: 'ann-2026-12-17-responsible', date: '2026-12-17', title: 'Pause and self-exclude any time',
    body: 'Pause and self-exclude live in account settings and sign you out everywhere at once. 18+ only. Stake only money you can afford to lose.' },
]);

// Promise 19 ref 76. Priority queue view for a chat job: lane from
// the tier delay, position among queued jobs in that lane, ETA from
// the release time, and a starvation cap. The cap is the promise
// that no queued job waits past its tier delay plus five minutes
// without the status saying so; processDue releases on time, so a
// breach here means paused, cancelled or a defect, named in status.
export const STARVATION_CAP_MS = 5 * 60 * 1000;
export function queueView(job, jobs, nowMs) {
  const lane = job.tier === 'odogwu' ? 'instant' : job.tier === 'obong-owo' ? 'fast' : 'standard';
  const queued = jobs.filter((j) => j.status === 'queued')
    .sort((a, b) => a.releaseAt - b.releaseAt || a.enqueuedAt - b.enqueuedAt);
  const position = job.status === 'queued' ? queued.findIndex((j) => j.id === job.id) + 1 : 0;
  const etaMs = Math.max(0, job.releaseAt - nowMs);
  return {
    lane, position, queuedTotal: queued.length, etaMs,
    starvationCapMs: STARVATION_CAP_MS,
    starved: job.status === 'queued' && nowMs > job.releaseAt + STARVATION_CAP_MS,
  };
}

// Q86 ref 163. Installable PWA shell. The service worker caches
// only the shell and public pages. API, auth, payment, chat and
// dashboard traffic is network only, so no private or money data
// is ever stored by the worker. Offline last report stays the
// saved shell with an honest offline note; device proof is gated.
export const MANIFEST = Object.freeze({
  name: 'Defter', short_name: 'Defter', start_url: '/', scope: '/',
  display: 'standalone', background_color: '#060a07', theme_color: '#060a07',
  description: 'Football analysis, honest slips, 18+ only.',
  icons: [{ src: '/icon.svg', sizes: 'any', type: 'image/svg+xml', purpose: 'any' }],
});
export const ICON_SVG = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><rect width="100" height="100" rx="20" fill="#060a07"/><text x="50" y="68" font-size="58" text-anchor="middle" fill="#ffffff" font-family="system-ui">D</text><circle cx="74" cy="26" r="8" fill="#2E96FF"/></svg>';
export const SERVICE_WORKER = `
const CACHE = 'defter-shell-v2';
const SHELL = ['/', '/app.js', '/app.css', '/pricing', '/community', '/never', '/manifest.webmanifest', '/icon.svg'];
self.addEventListener('install', (e) => { e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting())); });
self.addEventListener('activate', (e) => { e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== CACHE).map((k) => caches.delete(k)))).then(() => self.clients.claim())); });
self.addEventListener('fetch', (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== 'GET' || url.pathname.startsWith('/api/')) return; // network only: private and money data never cached
  e.respondWith(fetch(e.request).then((r) => {
    if (r.ok && SHELL.includes(url.pathname)) { const copy = r.clone(); caches.open(CACHE).then((c) => c.put(url.pathname, copy)); }
    return r;
  }).catch(() => caches.match(url.pathname).then((hit) => hit || caches.match('/'))));
});
// Q86 push wiring shape. No sender exists until VAPID keys and an
// HTTPS origin land at deploy; the handler only shows what a
// future sender sends, and only same-origin paths open.
self.addEventListener('push', (e) => {
  let data = {};
  try { data = e.data ? e.data.json() : {}; } catch { data = {}; }
  const url = typeof data.url === 'string' && data.url.startsWith('/') ? data.url : '/#board';
  e.waitUntil(self.registration.showNotification(data.title || 'Defter', {
    body: data.body || 'Today board is ready.', icon: '/icon.svg', data: { url },
  }));
});
self.addEventListener('notificationclick', (e) => {
  e.notification.close();
  const url = (e.notification.data && e.notification.data.url) || '/#board';
  e.waitUntil(clients.matchAll({ type: 'window' }).then((list) => {
    for (const c of list) if ('focus' in c) { c.navigate(url); return c.focus(); }
    return clients.openWindow(url);
  }));
});
`.trim();

// Q109 ref 184. OpenAPI 3.1 generated from one route table, served
// behind auth. The test pins every listed path to a route string in
// server.mjs, so the catalogue cannot drift into fiction.
export const ROUTES = Object.freeze([
  ['GET', '/health', 'public', 'Localhost health'],
  ['GET', '/api/tiers', 'public', 'Tiers and prices, one source'],
  ['GET', '/api/help', 'public', 'Help articles and tags'],
  ['GET', '/api/community/announcements', 'public', 'Read-only announcements'],
  ['GET', '/api/never-list', 'public', 'Never list, unsigned draft'],
  ['GET', '/api/openapi.json', 'user', 'This catalogue, auth required'],
  ['POST', '/api/auth/register', 'public', 'Local register, Clerk sign-in in production'],
  ['POST', '/api/auth/login', 'public', 'Local login, Clerk sign-in in production'],
  ['GET', '/api/auth/me', 'user', 'Account, entitlement, trial, founding, referral'],
  ['GET', '/api/board', 'optional', 'Daily board, tier fenced'],
  ['POST', '/api/chat', 'user', 'Chat, billing and quota before AI'],
  ['GET', '/api/chat/status', 'user', 'Chat job status with queue lane, position and ETA'],
  ['POST', '/api/payments/checkout', 'user', 'Start checkout, legal gate first'],
  ['GET', '/api/billing/how-it-works', 'public', 'How billing works, no auto-renew'],
  ['GET', '/api/dashboard/export', 'user', 'Export account data'],
  ['DELETE', '/api/dashboard/account', 'user', 'Delete account'],
  ['POST', '/api/support/report-problem', 'user', 'Report a problem with a tag'],
]);
export function openApi() {
  const paths = {};
  for (const [method, path, auth, summary] of ROUTES) {
    paths[path] = paths[path] || {};
    paths[path][method.toLowerCase()] = {
      summary, 'x-auth': auth,
      responses: { 200: { description: 'OK' }, 401: { description: 'Auth required where x-auth is user' } },
    };
  }
  return {
    openapi: '3.1.0',
    info: { title: 'Defter subscriber app, localhost', version: '0.1.0',
      description: 'Generated from the route table in app/public-app/refill2.mjs. Localhost proof only.' },
    paths,
  };
}

const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => (
  { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
// Q46: announcement bodies are operator text, so they render
// through the one safe markdown rule. External images and links
// lose their target, own domain and own site links stay live,
// raw HTML is escaped. Title and date stay plain escaped text.
const OWN_HOSTS = ['usedefter.app'];
export function communityPage(list = ANNOUNCEMENTS) {
  const items = list.length ? list.map((a) =>
    `<article><h2>${esc(a.title)}</h2><p><small>${esc(a.date)}</small></p>${renderSafeMarkdown(a.body, { allowedHosts: OWN_HOSTS })}</article>`).join('')
    : '<p>No announcements right now.</p>';
  return `<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Community announcements</title></head><body><main><h1>Announcements</h1><p>Read only. There is no posting here yet, by design: announcements first, discussion later if it earns its place.</p>${items}<p><a href="/">Back to the app</a></p></main></body></html>`;
}
export function neverPage() {
  const items = NEVER_LIST.never.map((n) => `<li>${esc(n)}</li>`).join('');
  return `<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Never list</title></head><body><main><h1>Never list</h1><p>${esc(NEVER_LIST.note)}</p><p>${esc(NEVER_LIST.revenue)}</p><ol>${items}</ol><p>${esc(NEVER_LIST.merchantDescription)}</p><p><a href="/">Back to the app</a></p></main></body></html>`;
}
