// Lane 4611: Paystack reversal wiring. The billing createPayments
// call in createApp forwards onPaymentRevoked to
// product.reverseReferralFor, so a signed refund webhook through
// the real HTTP route claws back the give 3 get 3 referral days
// lane 4599 built. Mock checkout and signed webhooks on localhost
// only: no live key, no network, no real money anywhere here.
import test, { before, after } from 'node:test';
import assert from 'node:assert/strict';
import { createHmac } from 'node:crypto';
import { createApp } from '../public-app/server.mjs';

let server; let base;
const users = {};

async function register(name) {
  const r = await (await fetch(`${base}/api/auth/register`, {
    method: 'POST', headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ email: `${name}@example.invalid`, password: 'password123', ageDeclared18: true, legalVersion: '2026-12-draft' }),
  })).json();
  assert.ok(r.token, JSON.stringify(r));
  users[name] = r.token;
  return r.token;
}
const auth = (name) => ({ 'content-type': 'application/json', authorization: `Bearer ${users[name]}` });
const get = async (name, path) => (await fetch(`${base}${path}`, { headers: auth(name) })).json();
const post = async (name, path, body) => (await fetch(`${base}${path}`, {
  method: 'POST', headers: auth(name), body: JSON.stringify(body),
})).json();
const hook = async (payload) => {
  const raw = JSON.stringify(payload);
  const sig = createHmac('sha512', 'local-placeholder-webhook-secret').update(raw).digest('hex');
  return (await fetch(`${base}/api/billing/webhook/paystack`, {
    method: 'POST', headers: { 'content-type': 'application/json', 'x-paystack-signature': sig }, body: raw,
  })).json();
};

async function paidCheckout(name, tag) {
  const co = await post(name, '/api/billing/checkout', { tier: 'jjc', days: 1, provider: 'paystack' });
  assert.equal(co.ok, true, JSON.stringify(co));
  const reference = co.checkout.reference;
  const paid = await hook({ id: `evt_pay_${tag}`, event: 'charge.success',
    data: { reference, amount: co.checkout.amountMinor, currency: 'NGN', status: 'success' } });
  assert.equal(paid.entitlementGranted, true, JSON.stringify(paid));
  return reference;
}

before(async () => {
  server = createApp({ env: {} });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  base = `http://127.0.0.1:${server.address().port}`;
  await register('referrer');
  await register('friend');
  await register('solo');
});
after(() => server.close());

test('signed refund webhook reverses the referral days end to end', async () => {
  const view = await get('referrer', '/api/referral');
  assert.ok(view.code, JSON.stringify(view));
  const claim = await post('friend', '/api/referral/claim', { code: view.code });
  assert.equal(claim.ok, true, JSON.stringify(claim));
  assert.equal((await get('referrer', '/api/referral')).daysEarned, 3);

  const reference = await paidCheckout('friend', 'friend');
  const refund = await hook({ id: 'evt_refund_wire_1', event: 'refund.processed', data: { reference } });
  assert.equal(refund.ok, true, JSON.stringify(refund));
  assert.equal(refund.revoked, true);
  assert.equal(refund.referralReversal?.ok, true, JSON.stringify(refund));
  assert.equal(refund.referralReversal.reversedDays, 3);

  const afterView = await get('referrer', '/api/referral');
  assert.equal(afterView.joined, 1);
  assert.equal(afterView.reversed, 1);
  assert.equal(afterView.daysEarned, 0);

  // A second refund event under a new id changes nothing again.
  const again = await hook({ id: 'evt_refund_wire_2', event: 'refund.processed', data: { reference } });
  assert.equal(again.referralReversal, null);
  assert.equal((await get('referrer', '/api/referral')).reversed, 1);
});

test('paid user with no referral row refunds cleanly, named', async () => {
  const reference = await paidCheckout('solo', 'solo');
  const refund = await hook({ id: 'evt_refund_solo', event: 'refund.processed', data: { reference } });
  assert.equal(refund.ok, true, JSON.stringify(refund));
  assert.equal(refund.revoked, true);
  assert.deepEqual(
    { ok: refund.referralReversal?.ok, reason: refund.referralReversal?.reason },
    { ok: false, reason: 'referral_not_found' });
});
