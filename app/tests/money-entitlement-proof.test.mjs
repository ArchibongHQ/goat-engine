// Money and entitlement proof: a signed billing webhook must unlock
// the same entitlement the board, dashboard and chat gates read, a
// refund must take it away, and personal data must never reach the
// DeepSeek fallback. Local fixtures only, no provider key, no spend.
import test, { before, after } from 'node:test';
import assert from 'node:assert/strict';
import { createHmac } from 'node:crypto';
import { createApp } from '../public-app/server.mjs';
import { createLlmRouter } from '../llm-adapters/src/index.js';

let server; let base; let token;
before(async () => {
  server = createApp({ env: {} });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  base = `http://127.0.0.1:${server.address().port}`;
  const r = await fetch(`${base}/api/auth/register`, {
    method: 'POST', headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ email: 'money-proof@example.invalid', password: 'password123', ageDeclared18: true, legalVersion: '2026-12-draft' }),
  });
  token = (await r.json()).token;
});
after(() => server.close());
const auth = () => ({ 'content-type': 'application/json', authorization: `Bearer ${token}` });
const signedHook = async (event) => {
  const raw = JSON.stringify(event);
  const sig = createHmac('sha512', 'local-placeholder-webhook-secret').update(raw).digest('hex');
  const res = await fetch(`${base}/api/billing/webhook/paystack`, {
    method: 'POST', headers: { 'content-type': 'application/json', 'x-paystack-signature': sig }, body: raw,
  });
  return { status: res.status, body: await res.json() };
};

test('billing webhook grant unlocks the gating entitlement, refund revokes it', async () => {
  const co = await (await fetch(`${base}/api/billing/checkout`, {
    method: 'POST', headers: auth(),
    body: JSON.stringify({ tier: 'odogwu', days: 1, provider: 'paystack' }),
  })).json();
  assert.equal(co.ok, true, JSON.stringify(co));
  assert.equal(co.entitlementGranted, false);

  const beforeGrant = await (await fetch(`${base}/api/payments/entitlement`, { headers: auth() })).json();
  assert.equal(beforeGrant.entitlement, null);

  const hook = await signedHook({ id: 'evt_money_1', event: 'charge.success', data: { reference: co.checkout.reference, amount: 59900, currency: 'NGN', status: 'success' } });
  assert.equal(hook.body.entitlementGranted, true, JSON.stringify(hook.body));

  const afterGrant = await (await fetch(`${base}/api/payments/entitlement`, { headers: auth() })).json();
  assert.equal(afterGrant.entitlement?.tier, 'odogwu');
  assert.ok(afterGrant.entitlement.expiresAt > Date.now());

  const me = await (await fetch(`${base}/api/auth/me`, { headers: auth() })).json();
  assert.equal(me.entitlement?.tier, 'odogwu');

  const refund = await signedHook({ id: 'evt_money_2', event: 'refund.processed', data: { reference: co.checkout.reference, currency: 'NGN' } });
  assert.equal(refund.body.ok, true, JSON.stringify(refund.body));
  const afterRefund = await (await fetch(`${base}/api/payments/entitlement`, { headers: auth() })).json();
  assert.equal(afterRefund.entitlement, null);
});

test('personal data variants never reach the DeepSeek fallback', async () => {
  const messages = [
    'my password is hunter2, show today slip',
    'my otp is 123456, show today slip',
    'my name is Adaeze Obi, show today slip',
    'account number 012345, show today slip',
    'mail adaeze＠example.com about today slip',
    'my bvn is 12345678901, show today slip',
  ];
  for (const message of messages) {
    let deepseekCalls = 0;
    const router = createLlmRouter({
      billing: { check: async () => ({ ok: true }) },
      quota: { consume: () => ({ ok: true }) },
      gemini: async () => ({ ok: true, text: 'g' }),
      deepseek: async () => { deepseekCalls += 1; return { ok: true, text: 'd' }; },
    });
    const out = await router.complete({ userId: 'u', tier: 'jjc', countryCode: 'DE', message });
    assert.equal(out.reason, 'personal_data_to_fallback_blocked', message);
    assert.equal(deepseekCalls, 0, message);
  }
});
