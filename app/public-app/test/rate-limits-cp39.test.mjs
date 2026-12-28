// CP-39: rate limits per IP, account and key on the abuse-prone
// write routes. Offline localhost proof only, stays BUILT. The
// counter is local memory until the deployed edge or Upstash
// counter replaces it, so no count moves on the strict ledger.
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.mjs';
import { createRateLimiter, RATE_LIMIT_POLICIES, policyFor } from '../rate-limit.mjs';

test('limiter allows up to the limit, then denies with a retry time', () => {
  let t = 1_000_000;
  const limiter = createRateLimiter({ now: () => t });
  const policy = { limit: 3, windowMs: 60_000 };
  for (let i = 0; i < 3; i++) {
    const r = limiter.check('auth', 'ip:1.2.3.4', policy);
    assert.equal(r.allowed, true);
    assert.equal(r.remaining, 2 - i);
  }
  const denied = limiter.check('auth', 'ip:1.2.3.4', policy);
  assert.equal(denied.allowed, false);
  assert.equal(denied.remaining, 0);
  assert.ok(denied.retryAfterSec >= 1 && denied.retryAfterSec <= 60);
  // A different caller is unaffected, and the window resets.
  assert.equal(limiter.check('auth', 'ip:5.6.7.8', policy).allowed, true);
  t += 60_001;
  assert.equal(limiter.check('auth', 'ip:1.2.3.4', policy).allowed, true);
});

test('limiter never stores a raw address, account or key', () => {
  const limiter = createRateLimiter({ now: () => 0 });
  limiter.check('auth', 'ip:1.2.3.4', { limit: 5, windowMs: 1000 });
  limiter.check('chat', 'account:user-42', { limit: 5, windowMs: 1000 });
  const keys = limiter.keys();
  assert.equal(keys.length, 2);
  for (const k of keys) {
    assert.ok(!k.includes('1.2.3.4') && !k.includes('user-42'), k);
    assert.match(k, /^[a-z-]+:[0-9a-f]{64}$/);
  }
});

test('limiter fails closed on a bad policy instead of waving traffic through', () => {
  const limiter = createRateLimiter({ now: () => 0 });
  for (const policy of [{ limit: 0, windowMs: 1000 }, { limit: 5, windowMs: 0 },
    { limit: 2.5, windowMs: 1000 }, null, undefined]) {
    assert.equal(limiter.check('auth', 'ip:x', policy).allowed, false);
  }
});

test('policies cover the abuse-prone writes and spare webhooks and reads', () => {
  assert.equal(policyFor('POST', '/api/auth/login').name, 'auth');
  assert.equal(policyFor('POST', '/api/auth/register').name, 'auth');
  assert.equal(policyFor('POST', '/api/convert/guest').name, 'guest');
  assert.equal(policyFor('POST', '/api/share-card').name, 'guest');
  assert.equal(policyFor('POST', '/api/chat').name, 'chat');
  assert.equal(policyFor('POST', '/api/support/report-problem').name, 'support');
  assert.equal(policyFor('POST', '/api/payments/checkout').name, 'money');
  // Provider webhooks are signature checked and must not be dropped
  // by a counter; plain reads stay open.
  assert.equal(policyFor('POST', '/api/payments/webhook'), null);
  assert.equal(policyFor('POST', '/api/billing/webhook/paystack'), null);
  assert.equal(policyFor('GET', '/api/board'), null);
  assert.equal(policyFor('GET', '/'), null);
  for (const p of Object.values(RATE_LIMIT_POLICIES)) {
    assert.ok(Number.isSafeInteger(p.limit) && p.limit > 0);
    assert.ok(Number.isSafeInteger(p.windowMs) && p.windowMs > 0);
  }
});

test('a request denied on one dimension spends nothing on the others', () => {
  const limiter = createRateLimiter({ now: () => 0 });
  const policy = { limit: 1, windowMs: 60_000 };
  assert.equal(limiter.checkAll('chat', ['ip:a', 'account:u1'], policy).allowed, true);
  // Same address, new account: denied by address, account untouched.
  assert.equal(limiter.checkAll('chat', ['ip:a', 'account:u2'], policy).allowed, false);
  assert.equal(limiter.checkAll('chat', ['ip:b', 'account:u2'], policy).allowed, true);
  // Same account from a third address: denied by account alone.
  assert.equal(limiter.checkAll('chat', ['ip:c', 'account:u1'], policy).allowed, false);
});

test('a full bucket map denies new callers instead of forgetting counts', () => {
  const limiter = createRateLimiter({ now: () => 0, maxEntries: 2 });
  const policy = { limit: 5, windowMs: 60_000 };
  assert.equal(limiter.check('auth', 'ip:a', policy).allowed, true);
  assert.equal(limiter.check('auth', 'ip:b', policy).allowed, true);
  assert.equal(limiter.check('auth', 'ip:c', policy).allowed, false);
  assert.equal(limiter.check('auth', 'ip:a', policy).allowed, true);
});

// HTTP wiring with tight test limits injected through createApp.
let server; let base;
before(async () => {
  server = createApp({ env: {}, rateLimits: { guest: { limit: 2, windowMs: 60_000 },
    auth: { limit: 2, windowMs: 60_000 } } });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  base = `http://127.0.0.1:${server.address().port}`;
});
after(() => server.close());

const post = (path, body, headers = {}) => fetch(base + path, { method: 'POST',
  headers: { 'content-type': 'application/json', ...headers },
  body: JSON.stringify(body) });

test('share card route returns 429 with headers once the limit is hit', async () => {
  const body = { legs: [{ game: 'A v B', market: '1x2', selection: 'Home', odds: 1.5 }] };
  const first = await post('/api/share-card', body);
  assert.equal(first.status, 200);
  assert.equal(first.headers.get('ratelimit-limit'), '2');
  assert.equal(first.headers.get('ratelimit-remaining'), '1');
  await first.arrayBuffer();
  const second = await post('/api/share-card', body);
  assert.equal(second.status, 200);
  await second.arrayBuffer();
  const third = await post('/api/share-card', body);
  assert.equal(third.status, 429);
  assert.ok(Number(third.headers.get('retry-after')) >= 1);
  const payload = await third.json();
  assert.equal(payload.error, 'rate_limited');
  assert.ok(payload.retryAfterSec >= 1);
});

test('a forged forwarded header does not mint a fresh identity', async () => {
  // The guest bucket is already spent by the share card calls above
  // from this address. Claiming another address must not reset it.
  const r = await post('/api/share-card',
    { legs: [{ game: 'A v B', market: '1x2', selection: 'Home', odds: 1.5 }] },
    { 'x-forwarded-for': '9.9.9.9' });
  assert.equal(r.status, 429);
  await r.text();
});

test('auth route is limited per address too', async () => {
  const body = { email: 'nobody@example.com', password: 'wrong-password' };
  for (let i = 0; i < 2; i++) {
    const r = await post('/api/auth/login', body);
    assert.notEqual(r.status, 429);
    await r.text();
  }
  const third = await post('/api/auth/login', body);
  assert.equal(third.status, 429);
  await third.text();
});

test('reads stay open while write buckets are spent', async () => {
  const r = await fetch(base + '/api/tiers');
  assert.equal(r.status, 200);
  await r.text();
});

// Lane 4571, from lane 4554 slice B: configured cache counts in
// the vendor store shared across instances, local mode stays
// local, vendor error denies. Fake fetch only, no live call.
const startApp = async (options) => {
  const app = createApp(options);
  await new Promise((r) => app.listen(0, '127.0.0.1', r));
  return { app, url: `http://127.0.0.1:${app.address().port}` };
};
const shareBody = JSON.stringify({ legs: [{ game: 'A v B', market: '1x2', selection: 'Home', odds: 1.5 }] });
const postShare = (url) => fetch(url + '/api/share-card', { method: 'POST',
  headers: { 'content-type': 'application/json' }, body: shareBody });

// One fake vendor store: the multi-key script contract in miniature.
// A denied request increments nothing, an allowed one increments
// every key once.
const fakeCacheStore = () => {
  const counts = new Map(); const calls = [];
  const fetchImpl = async (url, options) => {
    const body = JSON.parse(options.body);
    const numKeys = Number(body[2]);
    const keys = body.slice(3, 3 + numKeys);
    const limit = Number(body[3 + numKeys]);
    calls.push(keys);
    let result;
    if (keys.some((k) => (counts.get(k) || 0) >= limit)) {
      result = [0, 0, 60, 60_000];
    } else {
      let remaining = limit;
      for (const k of new Set(keys)) {
        counts.set(k, (counts.get(k) || 0) + 1);
        remaining = Math.min(remaining, limit - counts.get(k));
      }
      result = [1, remaining, 0, 60_000];
    }
    return { ok: true, status: 200, json: async () => ({ result }) };
  };
  return { counts, calls, fetchImpl };
};
const cacheEnv = { UPSTASH_REDIS_REST_URL: 'https://cache.example.invalid',
  UPSTASH_REDIS_REST_TOKEN: 'synthetic-test-token' };

test('configured cache counts across two instances sharing one store', async () => {
  const store = fakeCacheStore();
  const options = { env: cacheEnv, fetchImpl: store.fetchImpl,
    rateLimits: { guest: { limit: 2, windowMs: 60_000 } } };
  const a = await startApp(options);
  const b = await startApp(options);
  try {
    const first = await postShare(a.url);
    assert.equal(first.status, 200);
    assert.equal(first.headers.get('ratelimit-limit'), '2');
    assert.equal(first.headers.get('ratelimit-remaining'), '1');
    await first.arrayBuffer();
    const second = await postShare(a.url);
    assert.equal(second.status, 200);
    assert.equal(second.headers.get('ratelimit-remaining'), '0');
    await second.arrayBuffer();
    // The second instance has empty local memory, so only the
    // shared vendor store can deny this third request.
    const third = await postShare(b.url);
    assert.equal(third.status, 429);
    assert.ok(Number(third.headers.get('retry-after')) >= 1);
    const payload = await third.json();
    assert.equal(payload.error, 'rate_limited');
    // Denied spends nothing: every stored count is still 2.
    assert.ok([...store.counts.values()].every((c) => c === 2));
    // Keys are policy plus sha256 hex, never a raw identity.
    for (const keys of store.calls) {
      for (const k of keys) assert.match(k, /^guest:[0-9a-f]{64}$/);
    }
    const status = await fetch(b.url + '/api/vendors');
    const statusBody = await status.json();
    assert.equal(statusBody.rateLimiter.backend, 'upstash_configured_not_verified');
  } finally { a.app.close(); b.app.close(); }
});

test('vendor error denies with the normal 429 shape', async () => {
  const failing = async () => { throw new Error('vendor down'); };
  const { app, url } = await startApp({ env: cacheEnv, fetchImpl: failing,
    rateLimits: { guest: { limit: 2, windowMs: 60_000 } } });
  try {
    const r = await postShare(url);
    assert.equal(r.status, 429);
    assert.ok(Number(r.headers.get('retry-after')) >= 1);
    const payload = await r.json();
    assert.equal(payload.error, 'rate_limited');
  } finally { app.close(); }
});

test('local mode counts locally with zero vendor calls', async () => {
  let calls = 0;
  const spy = async () => { calls += 1; throw new Error('must not be called'); };
  const { app, url } = await startApp({ env: {}, fetchImpl: spy,
    rateLimits: { guest: { limit: 2, windowMs: 60_000 } } });
  try {
    const r = await postShare(url);
    assert.equal(r.status, 200);
    await r.arrayBuffer();
    const status = await fetch(url + '/api/vendors');
    const statusBody = await status.json();
    assert.equal(statusBody.rateLimiter.backend, 'local_memory');
    assert.equal(calls, 0);
  } finally { app.close(); }
});

test('webhook and read routes stay uncounted when cache is configured', async () => {
  const store = fakeCacheStore();
  const { app, url } = await startApp({ env: cacheEnv, fetchImpl: store.fetchImpl,
    rateLimits: { guest: { limit: 1, windowMs: 60_000 } } });
  try {
    const read = await fetch(url + '/api/tiers');
    assert.equal(read.status, 200);
    await read.text();
    const hook = await fetch(url + '/api/payments/webhook', { method: 'POST',
      headers: { 'content-type': 'application/json' }, body: '{}' });
    await hook.text();
    assert.equal(store.calls.length, 0);
  } finally { app.close(); }
});
