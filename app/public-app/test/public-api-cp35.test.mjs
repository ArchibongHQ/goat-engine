// CP-35: public API design. Versioned REST under /api/v1, key auth
// on the backend only, idempotency keys, error envelope with a
// request id, OpenAPI, capabilities and bookmakers catalogs, rate
// limit headers. Offline localhost proof only, stays BUILT. Keys
// live in local memory hashed at rest until durable storage lands
// at deploy, so no count moves on the strict ledger.
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.mjs';
import { createApiKeyStore } from '../public-api.mjs';

test('key store keeps only a hash, shows the secret once, revokes', () => {
  const store = createApiKeyStore({ now: () => 1_000 });
  const minted = store.mint('user-1', 'my script');
  assert.match(minted.key, /^gk_live_[A-Za-z0-9_-]{32,}$/);
  assert.equal(minted.record.prefix, minted.key.slice(0, 12));
  const stored = JSON.stringify(store.records());
  assert.ok(!stored.includes(minted.key), 'raw key must not be stored');
  assert.equal(store.verify(minted.key).userId, 'user-1');
  assert.equal(store.verify('gk_live_wrong'), null);
  assert.equal(store.verify(''), null);
  assert.equal(store.verify(null), null);
  // Another user cannot revoke it, the owner can, then it is dead.
  assert.equal(store.revoke('user-2', minted.record.id), false);
  assert.equal(store.revoke('user-1', minted.record.id), true);
  assert.equal(store.verify(minted.key), null);
  assert.equal(store.list('user-1').length, 1);
  assert.equal(store.list('user-1')[0].revokedAt !== null, true);
});

test('key store caps live keys per user', () => {
  const store = createApiKeyStore({ now: () => 0, maxPerUser: 2 });
  assert.ok(store.mint('u', 'a').key);
  assert.ok(store.mint('u', 'b').key);
  assert.equal(store.mint('u', 'c').ok, false);
  assert.ok(store.mint('v', 'c').key);
});

let server; let base; let session; let apiKey;
before(async () => {
  server = createApp({ env: {} });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  base = `http://127.0.0.1:${server.address().port}`;
  const reg = await fetch(base + '/api/auth/register', { method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ email: 'dev@example.com', password: 'long-enough-password', ageDeclared18: true, legalVersion: '2026-12-draft' }) });
  assert.equal(reg.status, 201);
  session = (await reg.json()).token;
  assert.ok(session);
  // Convert is a paid capability. Local simulate-success stands in
  // for the signed provider webhook, the same way other tests pay.
  const co = await fetch(base + '/api/payments/checkout', { method: 'POST',
    headers: { 'content-type': 'application/json', authorization: `Bearer ${session}` },
    body: JSON.stringify({ tier: 'odogwu', days: 30, provider: 'paystack' }) });
  const coBody = await co.json();
  const sim = await fetch(base + '/api/payments/simulate-success', { method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ reference: coBody.checkout.reference }) });
  assert.equal(sim.status, 200);
  await sim.text();
});
after(() => server.close());

const call = (path, { method = 'GET', body, headers = {} } = {}) =>
  fetch(base + path, { method,
    headers: { 'content-type': 'application/json', ...headers },
    body: body === undefined ? undefined : JSON.stringify(body) });

test('minting a key needs a session and returns the secret once', async () => {
  const anon = await call('/api/v1/keys', { method: 'POST', body: { label: 'x' } });
  assert.equal(anon.status, 401);
  const anonBody = await anon.json();
  assert.equal(anonBody.error.code, 'auth_required');
  assert.ok(anonBody.error.requestId);
  assert.equal(anon.headers.get('x-request-id'), anonBody.error.requestId);

  const minted = await call('/api/v1/keys', { method: 'POST',
    headers: { authorization: `Bearer ${session}` }, body: { label: 'my script' } });
  assert.equal(minted.status, 201);
  const body = await minted.json();
  apiKey = body.key;
  assert.match(apiKey, /^gk_live_/);
  assert.ok(body.note.includes('shown once'));
  assert.ok(minted.headers.get('ratelimit-limit'));

  const list = await call('/api/v1/keys', { headers: { authorization: `Bearer ${session}` } });
  const listed = await list.json();
  assert.equal(listed.keys.length, 1);
  assert.ok(!JSON.stringify(listed).includes(apiKey));
});

test('catalogs and OpenAPI are versioned and carry rate headers', async () => {
  const caps = await call('/api/v1/capabilities');
  assert.equal(caps.status, 200);
  assert.ok(caps.headers.get('ratelimit-limit'));
  assert.ok(caps.headers.get('x-request-id'));
  const capsBody = await caps.json();
  assert.equal(capsBody.version, 'v1');
  assert.ok(capsBody.capabilities.some((c) => c.name === 'convert'));
  assert.equal(capsBody.auth.header, 'x-api-key');
  assert.ok(capsBody.idempotency.header);

  const books = await call('/api/v1/bookmakers');
  assert.equal(books.status, 200);
  const booksBody = await books.json();
  assert.ok(Array.isArray(booksBody.bookmakers) && booksBody.bookmakers.length > 0);
  assert.ok(booksBody.label.includes('Betway'));

  const spec = await call('/api/v1/openapi.json');
  assert.equal(spec.status, 200);
  const doc = await spec.json();
  assert.equal(doc.openapi, '3.1.0');
  assert.ok(doc.paths['/api/v1/convert'].post);
  assert.ok(doc.components.securitySchemes.apiKey);
  assert.ok(doc.components.schemas.ErrorEnvelope);
});

test('convert needs a key and an idempotency key, envelope on error', async () => {
  const legs = [{ fixtureId: 'f1', market: '1x2', selection: 'Home' }];
  const noKey = await call('/api/v1/convert', { method: 'POST',
    headers: { 'idempotency-key': 'k1' }, body: { legs } });
  assert.equal(noKey.status, 401);
  assert.equal((await noKey.json()).error.code, 'api_key_required');

  const badKey = await call('/api/v1/convert', { method: 'POST',
    headers: { 'x-api-key': 'gk_live_nope', 'idempotency-key': 'k1' }, body: { legs } });
  assert.equal(badKey.status, 401);
  assert.equal((await badKey.json()).error.code, 'api_key_invalid');

  const noIdem = await call('/api/v1/convert', { method: 'POST',
    headers: { 'x-api-key': apiKey }, body: { legs } });
  assert.equal(noIdem.status, 422);
  const noIdemBody = await noIdem.json();
  assert.equal(noIdemBody.error.code, 'idempotency_key_required');
  assert.ok(noIdemBody.error.message.length > 0);
  assert.ok(noIdemBody.error.requestId);
});

test('convert replays on the same idempotency key and refuses reuse', async () => {
  const legs = [{ fixtureId: 'f1', market: '1x2', selection: 'Home' }];
  const first = await call('/api/v1/convert', { method: 'POST',
    headers: { 'x-api-key': apiKey, 'idempotency-key': 'job-1' },
    body: { legs, targetBookmakers: ['Bet9ja'] } });
  assert.equal(first.status, 200);
  assert.ok(first.headers.get('ratelimit-remaining') !== null);
  const firstBody = await first.json();
  assert.equal(firstBody.requestId, first.headers.get('x-request-id'));
  assert.ok(Array.isArray(firstBody.directions));

  const replay = await call('/api/v1/convert', { method: 'POST',
    headers: { 'x-api-key': apiKey, 'idempotency-key': 'job-1' },
    body: { legs, targetBookmakers: ['Bet9ja'] } });
  assert.equal(replay.status, 200);
  const replayBody = await replay.json();
  assert.equal(replayBody.idempotentReplay, true);
  assert.deepEqual(replayBody.directions, firstBody.directions);

  const reused = await call('/api/v1/convert', { method: 'POST',
    headers: { 'x-api-key': apiKey, 'idempotency-key': 'job-1' },
    body: { legs: [{ fixtureId: 'f2', market: '1x2', selection: 'Away' }] } });
  assert.equal(reused.status, 409);
  assert.equal((await reused.json()).error.code, 'idempotency_key_reused');
});

test('unknown v1 route and wrong method get the envelope, not HTML', async () => {
  const missing = await call('/api/v1/nope');
  assert.equal(missing.status, 404);
  assert.equal((await missing.json()).error.code, 'not_found');
  const wrong = await call('/api/v1/capabilities', { method: 'POST', body: {} });
  assert.equal(wrong.status, 405);
  assert.equal((await wrong.json()).error.code, 'method_not_allowed');
});
