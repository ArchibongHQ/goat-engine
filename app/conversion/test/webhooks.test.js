import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  WEBHOOK_EVENT_TYPES, signWebhook, verifyWebhookEvent,
  createReplayGuard, createWebhookDispatcher,
} from '../src/webhooks.js';

// Test-only signing secret in the whsec_ form the auth webhook verifier
// already uses. Not a real credential.
const SECRET = 'whsec_' + Buffer.from('cp40-test-signing-key-0123456789').toString('base64');
const URL_OK = 'https://example.com/hooks/defter?token=do-not-echo';

function dispatcher({ send, sleeps = [], now = () => 1_700_000_000_000, ...rest } = {}) {
  return createWebhookDispatcher({
    secret: SECRET,
    send,
    now,
    sleep: async (ms) => { sleeps.push(ms); },
    random: () => 0,
    baseDelayMs: 1000,
    maxDelayMs: 60_000,
    ...rest,
  });
}

// AT-CP-40: track and settlement events delivered with signature.
test('event types are track and settlement only', () => {
  assert.deepEqual([...WEBHOOK_EVENT_TYPES].sort(),
    ['settlement.completed', 'track.updated']);
});

test('delivered track event carries a verifiable signature and envelope', async () => {
  const calls = [];
  const d = dispatcher({ send: async (req) => { calls.push(req); return { status: 200 }; } });
  const out = await d.deliver({
    url: URL_OK, type: 'track.updated',
    data: { slipId: 'slip-1', state: 'live', legsWon: 2, legsTotal: 5 },
  });
  assert.equal(out.status, 'delivered');
  assert.equal(out.attempts, 1);
  assert.equal(calls.length, 1);
  const [call] = calls;
  assert.equal(call.method, 'POST');
  assert.equal(call.headers['content-type'], 'application/json');
  assert.equal(call.headers['webhook-id'], out.id);
  const body = JSON.parse(call.body);
  assert.equal(body.id, out.id);
  assert.equal(body.type, 'track.updated');
  assert.equal(body.data.slipId, 'slip-1');
  assert.ok(body.createdAt);
  const verdict = verifyWebhookEvent({
    secret: SECRET, payload: call.body, headers: call.headers,
    now: 1_700_000_000_000,
  });
  assert.deepEqual(verdict, { ok: true, id: out.id });
});

test('settlement event delivers; unknown event type is refused before sending', async () => {
  let calls = 0;
  const d = dispatcher({ send: async () => { calls += 1; return { status: 204 }; } });
  const ok = await d.deliver({
    url: URL_OK, type: 'settlement.completed',
    data: { slipId: 'slip-1', outcome: 'won' },
  });
  assert.equal(ok.status, 'delivered');
  await assert.rejects(
    d.deliver({ url: URL_OK, type: 'user.deleted', data: {} }),
    /unknown webhook event type/);
  assert.equal(calls, 1);
});

// Replay protection: tamper, wrong secret, stale clock, duplicate id.
test('verify rejects tampered payload and wrong secret', () => {
  const payload = JSON.stringify({ id: 'evt_1', type: 'track.updated', data: {} });
  const ts = 1_700_000_000;
  const headers = {
    'webhook-id': 'evt_1',
    'webhook-timestamp': String(ts),
    'webhook-signature': signWebhook({ secret: SECRET, id: 'evt_1', timestamp: ts, payload }),
  };
  const now = ts * 1000;
  assert.equal(verifyWebhookEvent({ secret: SECRET, payload, headers, now }).ok, true);
  assert.equal(
    verifyWebhookEvent({ secret: SECRET, payload: payload + ' ', headers, now }).reason,
    'bad_signature');
  const other = 'whsec_' + Buffer.from('another-signing-key-0123456789ab').toString('base64');
  assert.equal(
    verifyWebhookEvent({ secret: other, payload, headers, now }).reason,
    'bad_signature');
  assert.equal(
    verifyWebhookEvent({ secret: SECRET, payload, headers: {}, now }).reason,
    'malformed');
});

test('verify rejects stale and far-future timestamps', () => {
  const payload = '{}';
  const ts = 1_700_000_000;
  const headers = {
    'webhook-id': 'evt_2',
    'webhook-timestamp': String(ts),
    'webhook-signature': signWebhook({ secret: SECRET, id: 'evt_2', timestamp: ts, payload }),
  };
  assert.equal(
    verifyWebhookEvent({ secret: SECRET, payload, headers, now: (ts + 301) * 1000 }).reason,
    'stale_timestamp');
  assert.equal(
    verifyWebhookEvent({ secret: SECRET, payload, headers, now: (ts - 301) * 1000 }).reason,
    'stale_timestamp');
  assert.equal(
    verifyWebhookEvent({ secret: SECRET, payload, headers, now: (ts + 299) * 1000 }).ok,
    true);
});

test('replay guard: same event id verifies once, second delivery is a replay', async () => {
  const calls = [];
  const d = dispatcher({ send: async (req) => { calls.push(req); return { status: 200 }; } });
  await d.deliver({ url: URL_OK, type: 'track.updated', data: { slipId: 's1' } });
  const guard = createReplayGuard({ now: () => 1_700_000_000_000 });
  const args = {
    secret: SECRET, payload: calls[0].body, headers: calls[0].headers,
    now: 1_700_000_000_000, replayGuard: guard,
  };
  assert.equal(verifyWebhookEvent(args).ok, true);
  assert.deepEqual(verifyWebhookEvent(args), { ok: false, reason: 'replay' });
});

test('replay guard is bounded and entries expire', () => {
  let t = 0;
  const guard = createReplayGuard({ now: () => t, ttlMs: 1000, maxEntries: 2 });
  assert.equal(guard.checkAndRecord('a'), true);
  assert.equal(guard.checkAndRecord('a'), false);
  guard.checkAndRecord('b');
  guard.checkAndRecord('c'); // evicts oldest at the bound
  assert.equal(guard.checkAndRecord('a'), true);
  t = 1001;
  assert.equal(guard.checkAndRecord('c'), true); // expired, may record again
});

// Retry with backoff: stable id and body, fresh signature per attempt.
test('retry on 500s backs off, then delivers with same id and body', async () => {
  const calls = [];
  const sleeps = [];
  let t = 1_700_000_000_000;
  const statuses = [500, 503, 200];
  const d = dispatcher({
    sleeps,
    now: () => t,
    send: async (req) => { calls.push(req); return { status: statuses.shift() }; },
  });
  const out = await d.deliver({
    url: URL_OK, type: 'settlement.completed', data: { slipId: 's9', outcome: 'lost' },
  });
  assert.equal(out.status, 'delivered');
  assert.equal(out.attempts, 3);
  assert.deepEqual(sleeps, [1000, 2000]);
  assert.deepEqual(out.delaysMs, [1000, 2000]);
  assert.ok(calls.every((c) => c.headers['webhook-id'] === out.id));
  assert.ok(calls.every((c) => c.body === calls[0].body));
  t += 1; // clock moved; each attempt was signed for its own send time
  for (const c of calls) {
    assert.equal(verifyWebhookEvent({
      secret: SECRET, payload: c.body, headers: c.headers,
      now: Number(c.headers['webhook-timestamp']) * 1000,
    }).ok, true);
  }
});

test('no retry on a plain 4xx; retry-after is honoured and capped', async () => {
  const sleeps = [];
  let calls = 0;
  const d = dispatcher({
    sleeps,
    send: async () => { calls += 1; return { status: 400 }; },
  });
  const out = await d.deliver({ url: URL_OK, type: 'track.updated', data: {} });
  assert.equal(out.status, 'rejected');
  assert.equal(out.attempts, 1);
  assert.equal(out.lastStatus, 400);
  assert.deepEqual(sleeps, []);

  const sleeps2 = [];
  const statuses = [{ status: 429, headers: { 'retry-after': '3600' } }, { status: 200 }];
  const d2 = dispatcher({ sleeps: sleeps2, send: async () => statuses.shift() });
  const out2 = await d2.deliver({ url: URL_OK, type: 'track.updated', data: {} });
  assert.equal(out2.status, 'delivered');
  assert.deepEqual(sleeps2, [60_000]); // capped at maxDelayMs, not one hour
});

test('exhausted retries fail closed, notify once, and leak no secret or url token', async () => {
  const failures = [];
  const d = dispatcher({
    maxAttempts: 3,
    onFailure: (f) => failures.push(f),
    send: async () => { throw new Error('connect ECONNREFUSED secret-ish detail'); },
  });
  const out = await d.deliver({
    url: URL_OK, type: 'track.updated', data: { slipId: 's2' },
  });
  assert.equal(out.status, 'failed');
  assert.equal(out.attempts, 3);
  assert.equal(out.lastStatus, null);
  assert.equal(out.failureClass, 'transport');
  assert.equal(failures.length, 1);
  assert.equal(failures[0].id, out.id);
  const printed = JSON.stringify({ out, failures });
  assert.ok(!printed.includes(SECRET));
  assert.ok(!printed.includes('do-not-echo'));
  assert.ok(!printed.includes('ECONNREFUSED'));
});

// Trust boundary validation, before any send.
test('validation: https only, no url credentials, plain object data, size cap', async () => {
  let calls = 0;
  const d = dispatcher({ send: async () => { calls += 1; return { status: 200 }; } });
  await assert.rejects(
    d.deliver({ url: 'http://example.com/hook', type: 'track.updated', data: {} }),
    /https/);
  await assert.rejects(
    d.deliver({ url: 'https://user:pass@example.com/hook', type: 'track.updated', data: {} }),
    /credentials/);
  await assert.rejects(
    d.deliver({ url: 'not a url', type: 'track.updated', data: {} }),
    /valid https url/);
  await assert.rejects(
    d.deliver({ url: URL_OK, type: 'track.updated', data: [1, 2] }),
    /plain object/);
  await assert.rejects(
    d.deliver({ url: URL_OK, type: 'track.updated', data: { blob: 'x'.repeat(70_000) } }),
    /too large/);
  assert.equal(calls, 0);
});

test('dispatcher refuses a weak or malformed secret and a missing transport', () => {
  assert.throws(
    () => createWebhookDispatcher({ secret: 'plain', send: async () => ({ status: 200 }) }),
    /whsec_/);
  assert.throws(
    () => createWebhookDispatcher({
      secret: 'whsec_' + Buffer.from('short').toString('base64'),
      send: async () => ({ status: 200 }),
    }),
    /too short/);
  assert.throws(() => createWebhookDispatcher({ secret: SECRET }), /send transport/);
});

// Reviewer pass: hostile caller input and broken transport shapes.
test('caller event id cannot inject headers', async () => {
  let calls = 0;
  const d = dispatcher({ send: async () => { calls += 1; return { status: 200 }; } });
  await assert.rejects(
    d.deliver({ url: URL_OK, type: 'track.updated', data: {}, id: 'evt_1\r\nx-evil: 1' }),
    /event id/);
  assert.equal(calls, 0);
});

test('circular data is a validation error, not a raw throw', async () => {
  const d = dispatcher({ send: async () => ({ status: 200 }) });
  const data = { slipId: 's1' };
  data.self = data;
  await assert.rejects(
    d.deliver({ url: URL_OK, type: 'track.updated', data }),
    /plain object|serialisable/);
});

test('transport reply with no status is retried as a transport failure', async () => {
  const replies = [{}, { status: 200 }];
  const d = dispatcher({ send: async () => replies.shift() });
  const out = await d.deliver({ url: URL_OK, type: 'track.updated', data: {} });
  assert.equal(out.status, 'delivered');
  assert.equal(out.attempts, 2);
});

test('jitter never pushes the delay past the cap', async () => {
  const sleeps = [];
  const d = dispatcher({
    sleeps, maxAttempts: 2, baseDelayMs: 60_000, random: () => 1,
    send: async () => ({ status: 500 }),
  });
  const out = await d.deliver({ url: URL_OK, type: 'track.updated', data: {} });
  assert.equal(out.status, 'failed');
  assert.deepEqual(sleeps, [60_000]);
});
