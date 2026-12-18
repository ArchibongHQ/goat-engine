// B53 lifecycle alerts (Q32 reminders, Q86 push gate): consent,
// unsubscribe, mock outbox only, second account isolation.
// Real server, no vendor, nothing sent anywhere.
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.mjs';

let server, base, clock;
const T0 = Date.parse('2026-12-18T09:00:00Z');
before(async () => {
  clock = T0;
  server = createApp({ now: () => new Date(clock), env: {} });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  base = `http://127.0.0.1:${server.address().port}`;
});
after(() => server.close());

async function register(email) {
  const r = await fetch(base + '/api/auth/register', {
    method: 'POST', headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ email, password: 'password123', ageDeclared18: true, legalVersion: '2026-12-draft' }),
  });
  const body = await r.json();
  assert.ok(body.token, JSON.stringify(body));
  return body.token;
}
async function login(email) {
  const r = await fetch(base + '/api/auth/login', {
    method: 'POST', headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ email, password: 'password123' }),
  });
  const body = await r.json();
  assert.ok(body.token, JSON.stringify(body));
  return body.token;
}
const call = async (method, path, token, body) => {
  const r = await fetch(base + path, {
    method,
    headers: { 'content-type': 'application/json', ...(token ? { authorization: `Bearer ${token}` } : {}) },
    ...(body === undefined ? {} : { body: JSON.stringify(body) }),
  });
  return { status: r.status, body: await r.json().catch(() => null) };
};

test('B53: no consent, no schedule; unknown fields and channel refused', async () => {
  const token = await register('b53-a@example.com');
  await call('POST', '/api/trial/start', token, {});
  const noConsent = await call('POST', '/api/lifecycle-alerts/consent', token, { channel: 'email' });
  assert.equal(noConsent.status, 422);
  assert.equal(noConsent.body.status, 'consent-required');
  const badChannel = await call('POST', '/api/lifecycle-alerts/consent', token, { channel: 'sms', consent: true });
  assert.equal(badChannel.status, 422);
  assert.equal(badChannel.body.status, 'unknown-channel');
  const smuggled = await call('POST', '/api/lifecycle-alerts/consent', token,
    { channel: 'email', consent: true, userId: 'someone-else', expiresAt: '2030-01-01T00:00:00Z' });
  assert.equal(smuggled.status, 422);
  assert.equal(smuggled.body.error, 'unknown_fields');
  const anon = await call('GET', '/api/lifecycle-alerts', null);
  assert.equal(anon.status, 401);
  const mine = await call('GET', '/api/lifecycle-alerts', token);
  assert.equal(mine.body.consent, null);
  assert.deepEqual(mine.body.pending, []);
  assert.deepEqual(mine.body.outbox, []);
});

test('B53: consented push schedule is mock outbox only, push gate named', async () => {
  const token = await register('b53-b@example.com');
  await call('POST', '/api/trial/start', token, {});
  const r = await call('POST', '/api/lifecycle-alerts/consent', token, { channel: 'push', consent: true });
  assert.equal(r.status, 200, JSON.stringify(r.body));
  assert.equal(r.body.status, 'scheduled');
  assert.equal(r.body.delivery, 'mock-outbox-only');
  assert.equal(r.body.push.configured, false);
  assert.match(r.body.push.gated, /VAPID/);
  assert.match(r.body.liveSending, /gated/);
  // Trial expiry is server known (start plus 1 day), never client set.
  const kinds = r.body.reminders.map((x) => x.kind);
  assert.deepEqual(kinds, ['expiry-minus-24h', 'expiry', 'win-back-day-7']);
  assert.equal(r.body.reminders[1].scheduledFor, new Date(T0 + 24 * 3600e3).toISOString());
  // Idempotent re-consent on same channel: no duplicates.
  const again = await call('POST', '/api/lifecycle-alerts/consent', token, { channel: 'push', consent: true });
  assert.equal(again.body.reminders.length, 3);
  const mine = await call('GET', '/api/lifecycle-alerts', token);
  assert.equal(mine.body.consent.channel, 'push');
  assert.equal(mine.body.pending.length, 2); // minus-24h was due at once, mock outbox
});

test('B53: due reminder lands in own mock outbox once; second account sees nothing', async () => {
  let token = await register('b53-c@example.com');
  let other = await register('b53-d@example.com');
  await call('POST', '/api/trial/start', token, {});
  await call('POST', '/api/lifecycle-alerts/consent', token, { channel: 'email', consent: true });
  clock = T0 + 25 * 3600e3; // past trial expiry, before win-back
  token = await login('b53-c@example.com'); // session idle TTL passed
  other = await login('b53-d@example.com');
  const mine = await call('GET', '/api/lifecycle-alerts', token);
  assert.equal(mine.body.outbox.length, 2);
  assert.deepEqual(mine.body.outbox.map((m) => m.kind), ['expiry-minus-24h', 'expiry']);
  assert.equal(mine.body.outbox[0].channel, 'email');
  assert.equal(mine.body.pending.length, 1);
  const reread = await call('GET', '/api/lifecycle-alerts', token);
  assert.equal(reread.body.outbox.length, 2); // dispatch once
  const theirs = await call('GET', '/api/lifecycle-alerts', other);
  assert.equal(theirs.body.consent, null);
  assert.deepEqual(theirs.body.pending, []);
  assert.deepEqual(theirs.body.outbox, []);
  // Second account unsubscribing cannot touch the first account.
  await call('POST', '/api/lifecycle-alerts/unsubscribe', other, {});
  const still = await call('GET', '/api/lifecycle-alerts', token);
  assert.equal(still.body.pending.length, 1);
  clock = T0;
});

test('B53: unsubscribe cancels pending, blocks nothing else, re-consent works', async () => {
  const token = await register('b53-e@example.com');
  await call('POST', '/api/trial/start', token, {});
  await call('POST', '/api/lifecycle-alerts/consent', token, { channel: 'telegram', consent: true });
  const un = await call('POST', '/api/lifecycle-alerts/unsubscribe', token, {});
  assert.equal(un.status, 200);
  assert.equal(un.body.status, 'unsubscribed');
  const mine = await call('GET', '/api/lifecycle-alerts', token);
  assert.equal(mine.body.consent, null);
  assert.deepEqual(mine.body.pending, []);
  const re = await call('POST', '/api/lifecycle-alerts/consent', token, { channel: 'whatsapp', consent: true });
  assert.equal(re.status, 200, JSON.stringify(re.body));
  assert.equal(re.body.status, 'scheduled');
  assert.ok(re.body.reminders.every((x) => x.channel === 'whatsapp'));
});

test('B53: no pass and no trial means no expiry known, nothing invented', async () => {
  const token = await register('b53-f@example.com');
  const r = await call('POST', '/api/lifecycle-alerts/consent', token, { channel: 'email', consent: true });
  assert.equal(r.status, 422);
  assert.equal(r.body.status, 'no-expiry-known');
  assert.deepEqual(r.body.reminders, []);
});
