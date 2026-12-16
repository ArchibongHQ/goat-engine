// GOAT AI local backend. Localhost only, no hosting, no money, no subscriber data.
// Run: node server.mjs  (PORT env, default 8787)
import { createServer } from 'node:http';
import { TIERS, getTierPolicy, enforceDelay } from './chat-tiers/index.js';
import { CATEGORIES } from './challenge/index.js';
import { STREAK_LADDER, REDEEM_CATALOGUE } from './loyalty/src/loyalty.js';

const json = (res, code, body) => {
  res.writeHead(code, { 'content-type': 'application/json' });
  res.end(JSON.stringify(body, null, 2));
};

export function createApp({ env = process.env } = {}) {
  // Data routes have no sign-in yet, so a production start would expose
  // them unauthenticated. Fail closed until real auth is wired; local
  // development is unchanged.
  if (env.NODE_ENV === 'production') throw new Error('backend: auth is not wired, refusing to start in production');
  const buildId = String(env.GOAT_BUILD_ID || env.GIT_SHA || '').trim() || 'local-unversioned';
  return createServer((req, res) => {
  const url = new URL(req.url, 'http://localhost');
  if (url.pathname === '/health') return json(res, 200, { ok: true, mode: 'local-only', money: false, subscriberData: false, app: 'backend', buildId });
  if (url.pathname === '/api/tiers') return json(res, 200, { tiers: Object.keys(TIERS).map((t) => getTierPolicy(t)) });
  if (url.pathname === '/api/chat-delay') {
    const tier = url.searchParams.get('tier') || 'jjc';
    const now = Date.now();
    return json(res, 200, enforceDelay({ tier, action: 'chat', enqueuedAtMs: now, nowMs: now }));
  }
  if (url.pathname === '/api/challenge/categories') return json(res, 200, { categories: CATEGORIES });
  if (url.pathname === '/api/loyalty') return json(res, 200, { streakLadder: STREAK_LADDER, redeem: REDEEM_CATALOGUE });
  if (url.pathname === '/') {
    res.writeHead(200, { 'content-type': 'text/html' });
    return res.end(`<!doctype html><title>GOAT AI local backend</title>
<body style="font-family:system-ui;background:#060a07;color:#e8f5e9;padding:2rem">
<h1>GOAT AI local backend</h1>
<p>Localhost only. No hosting, no money, no subscriber data.</p>
<ul>
<li>Chat tiers: Free Trial no chat, JJC 60s, Obong Owo 10s, Odogwu instant</li>
<li>Challenge: submissions, pooling, settlement, leaderboards</li>
<li>Code Hub: compulsory bookmaker, recency, today-only expiry, moderation</li>
<li>Loyalty: hash-chained ledger, streak ladder, repair</li>
<li>Platform: auth/billing/quota/conversion stubs, webhook-only entitlement</li>
</ul>
<p>API: /health /api/tiers /api/chat-delay?tier=jjc /api/challenge/categories /api/loyalty</p>
</body>`);
  }
  return json(res, 404, { error: 'not_found' });
  });
}

export const server = createApp();

if (import.meta.url === `file://${process.argv[1]}`) {
  const port = Number(process.env.PORT || 8787);
  server.listen(port, '127.0.0.1', () => console.log(`GOAT AI local backend http://127.0.0.1:${port}`));
}
