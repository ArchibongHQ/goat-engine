// Account email transport, lane 4676: the deploy plug for the admin
// support_reply and self_exclusion_confirmed seams. Mock fetch only,
// no email is sent. Fail closed never fakes queued.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createAccountEmailTransport } from '../src/transport.js';

const MSG = { to: 'user@example.com', subject: 'Defter support: a reply is waiting in the app',
  text: 'Support replied in the app.', idempotencyKey: 'support_reply:SUP-20261228-0001:1' };
const ENV = { RESEND_API_KEY: 're_test_fixture', RESEND_FROM: 'Defter <hello@mail.verified-domain.co>' };

test('missing key or sender fails closed, no fetch, never queued', async () => {
  let calls = 0;
  const fetchImpl = async () => { calls += 1; throw new Error('must not fetch'); };
  for (const env of [{}, { RESEND_API_KEY: 're_x' }, { RESEND_FROM: ENV.RESEND_FROM },
    { RESEND_API_KEY: 're_x', RESEND_FROM: 'Defter <hello@example.invalid>' },
    { RESEND_API_KEY: '  ', RESEND_FROM: ENV.RESEND_FROM }]) {
    const send = createAccountEmailTransport({ env, fetchImpl });
    const out = await send(MSG);
    assert.equal(out.status, 'unavailable');
    assert.ok(out.reason);
  }
  assert.equal(calls, 0);
});

test('placeholder sender shapes fail closed, no fetch, never queued', async () => {
  let calls = 0;
  const fetchImpl = async () => { calls += 1; throw new Error('must not fetch'); };
  for (const from of ['hello@example.com', 'hello@sub.example.org', 'hello@oddxg.example',
    'hello@domain.local', 'hello@domain.test', 'hello@localhost']) {
    const send = createAccountEmailTransport({
      env: { RESEND_API_KEY: 're_test_fixture', RESEND_FROM: from }, fetchImpl });
    assert.equal((await send(MSG)).status, 'unavailable', from);
  }
  assert.equal(calls, 0);
});

test('invalid message fails closed, no fetch', async () => {
  let calls = 0;
  const send = createAccountEmailTransport({ env: ENV,
    fetchImpl: async () => { calls += 1; } });
  for (const bad of [{ ...MSG, to: 'nope' }, { ...MSG, subject: '' },
    { ...MSG, text: '' }, { ...MSG, idempotencyKey: '' }, {}]) {
    assert.equal((await send(bad)).status, 'invalid');
  }
  assert.equal(calls, 0);
});

test('configured path posts once with stable idempotency key', async () => {
  let seen;
  const send = createAccountEmailTransport({ env: ENV, fetchImpl: async (url, opts) => {
    seen = { url, opts };
    return { ok: true, status: 200, json: async () => ({ id: 'msg_1' }) };
  } });
  const out = await send(MSG);
  assert.deepEqual(out, { status: 'queued', id: 'msg_1' });
  assert.equal(seen.url, 'https://api.resend.com/emails');
  assert.equal(seen.opts.method, 'POST');
  assert.equal(seen.opts.headers.authorization, 'Bearer re_test_fixture');
  assert.equal(seen.opts.headers['Idempotency-Key'], MSG.idempotencyKey);
  assert.deepEqual(JSON.parse(seen.opts.body),
    { from: ENV.RESEND_FROM, to: MSG.to, subject: MSG.subject, text: MSG.text });
});

test('provider refusal throws named error, no body or key echoed', async () => {
  const send = createAccountEmailTransport({ env: ENV, fetchImpl: async () => ({
    ok: false, status: 422, json: async () => ({ message: 'secret body detail' }) }) });
  await assert.rejects(() => send(MSG), (e) => {
    assert.match(e.message, /email_transport_refused:422/);
    assert.doesNotMatch(e.message, /secret body|re_test_fixture/);
    return true;
  });
});
