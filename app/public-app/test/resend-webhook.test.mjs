// Lane 4525: Resend delivery webhook suppression. Synthetic payloads only.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createHmac } from 'node:crypto';
import { createResendWebhookHandler, createSuppressionStore } from '../resend-webhook.mjs';

const SECRET = 'whsec_' + Buffer.from('lane4525-synthetic-signing-key').toString('base64');
const NOW = Date.parse('2026-12-28T04:30:00.000Z');

function signed(event, { id = 'msg_1', ts = Math.floor(NOW / 1000), secret = SECRET } = {}) {
  const payload = JSON.stringify(event);
  const key = Buffer.from(secret.slice(6), 'base64');
  const sig = createHmac('sha256', key).update(`${id}.${ts}.${payload}`).digest('base64');
  return { payload, headers: { 'svix-id': id, 'svix-timestamp': String(ts), 'svix-signature': `v1,${sig}` } };
}
const bounce = (type) => ({ type: 'email.bounced', created_at: '2026-12-28T04:29:00.000Z',
  data: { email_id: 'em_1', to: ['User@Example.com'], subject: 'never stored', bounce: { type, subtype: 'General' } } });

test('permanent bounce suppresses normalised recipient, no subject kept', async () => {
  const store = createSuppressionStore();
  const handle = createResendWebhookHandler({ secret: SECRET, store, now: () => NOW });
  const r = await handle(signed(bounce('Permanent')));
  assert.equal(r.status, 200);
  assert.deepEqual(r.suppressed, [{ email: 'user@example.com', reason: 'hard_bounce', eventType: 'email.bounced', emailId: 'em_1' }]);
  assert.equal(store.has('USER@example.com'), true);
  assert.equal(JSON.stringify(r).includes('never stored'), false);
});

test('transient bounce and delivered record only, complaint suppresses', async () => {
  const store = createSuppressionStore();
  const handle = createResendWebhookHandler({ secret: SECRET, store, now: () => NOW });
  assert.deepEqual((await handle(signed(bounce('Transient'), { id: 'msg_2' }))).suppressed, []);
  assert.equal(store.has('user@example.com'), false);
  const delivered = { type: 'email.delivered', data: { email_id: 'em_2', to: ['a@example.com'] } };
  assert.deepEqual((await handle(signed(delivered, { id: 'msg_3' }))).suppressed, []);
  const complaint = { type: 'email.complained', data: { email_id: 'em_3', to: ['b@example.com'] } };
  const r = await handle(signed(complaint, { id: 'msg_4' }));
  assert.equal(r.suppressed[0].reason, 'complaint');
  assert.equal(store.has('b@example.com'), true);
});

test('bad signature, stale timestamp and replay refuse or dedupe', async () => {
  const store = createSuppressionStore();
  const handle = createResendWebhookHandler({ secret: SECRET, store, now: () => NOW });
  const good = signed(bounce('Permanent'), { id: 'msg_5' });
  assert.equal((await handle({ payload: good.payload + ' ', headers: good.headers })).status, 401);
  assert.equal(store.has('user@example.com'), false);
  const stale = signed(bounce('Permanent'), { id: 'msg_6', ts: Math.floor(NOW / 1000) - 3600 });
  assert.equal((await handle(stale)).status, 401);
  assert.equal((await handle(good)).status, 200);
  const replay = await handle(good);
  assert.equal(replay.deduped, true);
  assert.deepEqual(replay.suppressed, []);
});

test('unknown event ignored, malformed payload and missing secret fail closed', async () => {
  const handle = createResendWebhookHandler({ secret: SECRET, now: () => NOW });
  const unknown = signed({ type: 'email.opened', data: { to: ['a@example.com'] } }, { id: 'msg_7' });
  assert.equal((await handle(unknown)).ignored, 'email.opened');
  const bad = signed({ type: 'email.bounced', data: { to: 'not-an-array' } }, { id: 'msg_8' });
  assert.equal((await handle(bad)).status, 400);
  const noSecret = createResendWebhookHandler({ secret: '', now: () => NOW });
  assert.equal((await noSecret(signed(bounce('Permanent'), { id: 'msg_9' }))).status, 401);
});
