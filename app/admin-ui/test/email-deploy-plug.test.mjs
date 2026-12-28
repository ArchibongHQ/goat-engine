// Deploy plug for the admin account email seams, lane 4683.
// Mock fetch only, no email is ever sent by these tests.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createAdminEmailSeams } from '../email-deploy-plug.mjs';

const ENV = { RESEND_API_KEY: 'test-key', RESEND_FROM: 'OddxG <hello@mail.oddxg.co>' };
const MSG = { to: 'user@example.com', subject: 'Support replied',
  text: 'Support replied in the app.', idempotencyKey: 'support_reply:SUP-1:1' };

test('unconfigured deploy leaves both seams null and never fetches', async () => {
  let calls = 0;
  const fetchImpl = async () => { calls += 1; throw new Error('must not fetch'); };
  for (const env of [{}, { RESEND_API_KEY: 'k' },
    { RESEND_API_KEY: 'k', RESEND_FROM: 'hello@example.invalid' },
    { RESEND_FROM: 'hello@oddxg.example' }]) {
    const seams = createAdminEmailSeams({ env, fetchImpl });
    assert.equal(seams.supportReplyEmail, null);
    assert.equal(seams.selfExclusionEmail, null);
  }
  assert.equal(calls, 0);
});

test('placeholder sender shapes stay gated, never fetch', async () => {
  let calls = 0;
  const fetchImpl = async () => { calls += 1; throw new Error('must not fetch'); };
  for (const from of ['hello@example.com', 'hello@sub.example.org', 'hello@EXAMPLE.NET',
    'Name <hello@example.com>', 'hello@oddxg.example', 'hello@domain.local',
    'hello@domain.test', 'hello@domain.invalid', 'hello@localhost',
    'hello@host.localhost', 'hello@example.com.']) {
    const seams = createAdminEmailSeams({
      env: { RESEND_API_KEY: 're_test_fixture', RESEND_FROM: from }, fetchImpl });
    assert.equal(seams.supportReplyEmail, null, from);
    assert.equal(seams.selfExclusionEmail, null, from);
  }
  assert.equal(calls, 0);
});

test('configured deploy plugs one transport behind both seams', async () => {
  const seen = [];
  const seams = createAdminEmailSeams({ env: ENV, fetchImpl: async (url, opts) => {
    seen.push({ url, key: opts.headers['Idempotency-Key'] });
    return { ok: true, status: 200, json: async () => ({ id: 'msg-1' }) };
  } });
  assert.equal(typeof seams.supportReplyEmail, 'function');
  assert.equal(typeof seams.selfExclusionEmail, 'function');
  const a = await seams.supportReplyEmail(MSG);
  const b = await seams.selfExclusionEmail({ ...MSG,
    idempotencyKey: 'self_exclusion_confirmed:user-1:2026-12-28' });
  assert.equal(a.status, 'queued');
  assert.equal(b.status, 'queued');
  assert.deepEqual(seen.map((s) => s.key),
    ['support_reply:SUP-1:1', 'self_exclusion_confirmed:user-1:2026-12-28']);
});

test('non-queued transport result throws named, never reads as queued', async () => {
  const seams = createAdminEmailSeams({ env: ENV, fetchImpl: async () => {
    throw new Error('must not fetch on invalid message');
  } });
  await assert.rejects(() => seams.supportReplyEmail({ ...MSG, to: 'not-an-address' }),
    /email_deploy_plug_not_queued:invalid/);
});

test('provider refusal propagates named with status only', async () => {
  const seams = createAdminEmailSeams({ env: ENV, fetchImpl: async () => ({
    ok: false, status: 403, json: async () => ({ message: 'secret detail' }),
  }) });
  await assert.rejects(() => seams.selfExclusionEmail(MSG),
    (err) => err.message === 'email_transport_refused:403');
});

test('deploy entry wires the plug, createApp defaults stay gated', () => {
  const server = readFileSync(new URL('../server.mjs', import.meta.url), 'utf8');
  assert.match(server, /createApp\(createAdminEmailSeams\(\{ env: process\.env \}\)\)/);
  assert.match(server, /supportReplyEmail = null, selfExclusionEmail = null/);
});
