import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createHmac } from 'node:crypto';
import { principalFromClaims, hasTier, hasRole, createStubVerifier,
  verifyWebhook, createWebhookHandler } from '../src/index.js';

test('claims map to principal with tier and roles', () => {
  const p = principalFromClaims({ sub: 'user_1', publicMetadata: { tier: 'odogwu', role: 'admin' } });
  assert.deepEqual(p, { id: 'user_1', tier: 'odogwu', roles: ['admin'] });
});
test('fail closed: no subject, unknown tier/role dropped', () => {
  assert.equal(principalFromClaims({}), null);
  assert.equal(principalFromClaims(null), null);
  const p = principalFromClaims({ sub: 'u', publicMetadata: { tier: 'platinum', role: 'root' } });
  assert.equal(p.tier, null); assert.deepEqual(p.roles, []);
});
test('unsafeMetadata never grants tier or role', () => {
  const p = principalFromClaims({ sub: 'u', unsafeMetadata: { tier: 'odogwu', role: 'admin' } });
  assert.equal(p.tier, null); assert.deepEqual(p.roles, []);
});
test('tier and role ranking', () => {
  const p = { tier: 'obong_owo', roles: ['operator'] };
  assert.ok(hasTier(p, 'jjc')); assert.ok(!hasTier(p, 'odogwu'));
  assert.ok(hasRole(p, 'viewer')); assert.ok(!hasRole(p, 'admin'));
  assert.ok(!hasTier(null, 'free_trial')); assert.ok(!hasRole(null, 'viewer'));
});
test('stub verifier matches admin verify interface', async () => {
  const verify = createStubVerifier({ tok: { sub: 'u1', publicMetadata: { role: 'viewer' } } });
  assert.equal((await verify('tok')).id, 'u1');
  assert.equal(await verify('nope'), null);
});

const secret = 'whsec_' + Buffer.from('test-signing-key').toString('base64');
const sign = (payload, id = 'msg_1', ts = Math.floor(Date.now() / 1000)) => {
  const sig = createHmac('sha256', Buffer.from('test-signing-key'))
    .update(`${id}.${ts}.${payload}`).digest('base64');
  return { 'svix-id': id, 'svix-timestamp': String(ts), 'svix-signature': `v1,${sig}` };
};
test('webhook signature verifies; tamper and stale timestamp rejected', () => {
  const payload = '{"type":"user.created","data":{"id":"u1"}}';
  assert.ok(verifyWebhook({ secret, payload, headers: sign(payload) }));
  assert.ok(!verifyWebhook({ secret, payload: payload + ' ', headers: sign(payload) }));
  const old = sign(payload, 'msg_2', Math.floor(Date.now() / 1000) - 3600);
  assert.ok(!verifyWebhook({ secret, payload, headers: old }));
  assert.ok(!verifyWebhook({ secret: 'nope', payload, headers: sign(payload) }));
});
test('webhook handler upserts, dedupes, deletes, ignores unknown', async () => {
  const rows = new Map();
  const store = { upsert: r => rows.set(r.id, r), remove: id => rows.delete(id) };
  const handle = createWebhookHandler({ secret, store });
  const created = JSON.stringify({ type: 'user.created',
    data: { id: 'u1', public_metadata: { tier: 'jjc' } } });
  assert.equal((await handle({ payload: created, headers: sign(created) })).applied, 'user.created');
  assert.equal(rows.get('u1').tier, 'jjc');
  assert.ok((await handle({ payload: created, headers: sign(created) })).deduped);
  const bad = JSON.stringify({ type: 'user.deleted', data: { id: 'u1' } });
  assert.equal((await handle({ payload: bad, headers: sign(created, 'msg_9') })).status, 401);
  assert.ok(rows.has('u1'));
  assert.equal((await handle({ payload: bad, headers: sign(bad, 'msg_3') })).applied, 'user.deleted');
  assert.ok(!rows.has('u1'));
  const other = JSON.stringify({ type: 'session.created', data: {} });
  assert.equal((await handle({ payload: other, headers: sign(other, 'msg_4') })).ignored, 'session.created');
});
