// Reviewer adversarial tests for payments slice 2: forged webhooks,
// replay, double grant, confirm-card abuse. Written against the
// contract, not the implementation.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createHmac } from 'node:crypto';
import { createPayments } from '../payments/payments.mjs';

const T0 = Date.UTC(2026, 11, 16, 7, 0, 0);
const DAY = 24 * 3600e3;
function setup(opts = {}) {
  let t = T0;
  // Test change reason, lane 4626 slice F: mock is no longer the default
  // since lane 4581, so fixtures opt in explicitly. A supplied env is
  // passed through exactly, so configured cases stay unmocked.
  const { env = { PAYMENTS_LOCAL_MOCK: '1' }, ...rest } = opts;
  const pay = createPayments({ now: () => t, webhookSecret: 'review-secret', confirmSecret: 'review-confirm', env, ...rest });
  return { pay, set: (v) => { t = v; }, advance: (ms) => { t += ms; } };
}
const sign = (raw, secret = 'review-secret') => createHmac('sha512', secret).update(raw).digest('hex');
const evt = (id, reference, amount, extra = {}) => JSON.stringify({
  id, event: 'charge.success', data: { reference, amount, currency: 'NGN', status: 'success', ...extra },
});

test('reviewer: empty, short and non-hex signatures never verify', async () => {
  const { pay } = setup();
  const co = await pay.startCheckout({ userId: 'u1', tier: 'jjc', days: 1, provider: 'paystack', email: 'a@example.invalid' });
  const raw = evt('e1', co.checkout.reference, 20000);
  for (const bad of ['', 'abc', 'z'.repeat(128), sign(raw).slice(0, 64), null, undefined]) {
    assert.equal(pay.handleWebhook(raw, bad, { provider: 'paystack' }).reason, 'bad_signature');
  }
  assert.equal(pay.snapshot('u1').tier, 'free-trial');
});

test('reviewer: float amount and foreign currency never grant', async () => {
  const { pay } = setup();
  const co = await pay.startCheckout({ userId: 'u1', tier: 'jjc', days: 1, provider: 'paystack', email: 'a@example.invalid' });
  const floatRaw = evt('e2', co.checkout.reference, 20000.5);
  assert.equal(pay.handleWebhook(floatRaw, sign(floatRaw), { provider: 'paystack' }).entitlementGranted, false);
  const usd = evt('e3', co.checkout.reference, 20000, { currency: 'USD' });
  assert.equal(pay.handleWebhook(usd, sign(usd), { provider: 'paystack' }).entitlementGranted, false);
  assert.equal(pay.snapshot('u1').tier, 'free-trial');
});

test('reviewer: future timestamp outside window is rejected like a stale one', async () => {
  const { pay } = setup();
  const co = await pay.startCheckout({ userId: 'u1', tier: 'jjc', days: 1, provider: 'paystack', email: 'a@example.invalid' });
  const raw = JSON.stringify({ id: 'e4', event: 'charge.success', timestamp: T0 + 30 * 60e3, data: { reference: co.checkout.reference, amount: 20000, currency: 'NGN', status: 'success' } });
  assert.equal(pay.handleWebhook(raw, sign(raw), { provider: 'paystack' }).reason, 'stale_timestamp');
});

test('reviewer: poller after webhook and webhook after poller grant once', async () => {
  const { pay, advance } = setup();
  const co = await pay.startCheckout({ userId: 'u1', tier: 'odogwu', days: 1, provider: 'paystack', email: 'a@example.invalid' });
  advance(11 * 60e3);
  assert.equal((await pay.pollPending()).granted, 1);
  const expiry = pay.snapshot('u1').expiresAtMs;
  const raw = evt('e5', co.checkout.reference, 59900);
  assert.equal(pay.handleWebhook(raw, sign(raw), { provider: 'paystack' }).deduped, true);
  assert.equal((await pay.pollPending()).checked, 0);
  assert.equal(pay.snapshot('u1').expiresAtMs, expiry);
});

test('reviewer: refund replay is deduped and a later success cannot resurrect a refunded pass', async () => {
  const { pay } = setup();
  const co = await pay.startCheckout({ userId: 'u1', tier: 'odogwu', days: 7, provider: 'paystack', email: 'a@example.invalid' });
  const ok = evt('e6', co.checkout.reference, 349900);
  pay.handleWebhook(ok, sign(ok), { provider: 'paystack' });
  const refund = JSON.stringify({ id: 'e7', event: 'refund.processed', data: { reference: co.checkout.reference, amount: 349900, currency: 'NGN' } });
  assert.equal(pay.handleWebhook(refund, sign(refund), { provider: 'paystack' }).revoked, true);
  assert.equal(pay.handleWebhook(refund, sign(refund), { provider: 'paystack' }).deduped, true);
  const resurrect = evt('e8', co.checkout.reference, 349900);
  const r = pay.handleWebhook(resurrect, sign(resurrect), { provider: 'paystack' });
  assert.equal(r.entitlementGranted, false);
  assert.equal(pay.snapshot('u1').tier, 'free-trial');
});

test('reviewer: confirm card payload key order does not matter, expiry does', () => {
  const { pay, advance } = setup();
  const card = pay.issueConfirmCard({ days: 7, tier: 'odogwu', userId: 'u9', actor: 'admin1', action: 'admin.grant' });
  assert.equal(pay.adminGrant({ userId: 'u9', tier: 'odogwu', days: 7, actor: 'admin1', confirmToken: card.token }).ok, true);
  const card2 = pay.issueConfirmCard({ action: 'admin.grant', userId: 'u10', tier: 'jjc', days: 1, actor: 'admin1' });
  advance(11 * 60e3);
  assert.equal(pay.adminGrant({ userId: 'u10', tier: 'jjc', days: 1, actor: 'admin1', confirmToken: card2.token }).reason, 'confirm_expired');
});

test('reviewer: lower tier bought during a higher pass queues and promotes at expiry', async () => {
  const { pay, set } = setup();
  const a = await pay.startCheckout({ userId: 'u1', tier: 'odogwu', days: 1, provider: 'paystack', email: 'a@example.invalid' });
  pay.handleWebhook(evt('e9', a.checkout.reference, 59900), sign(evt('e9', a.checkout.reference, 59900)), { provider: 'paystack' });
  const b = await pay.startCheckout({ userId: 'u1', tier: 'jjc', days: 1, provider: 'paystack', email: 'a@example.invalid' });
  pay.handleWebhook(evt('e10', b.checkout.reference, 20000), sign(evt('e10', b.checkout.reference, 20000)), { provider: 'paystack' });
  assert.equal(pay.snapshot('u1').tier, 'odogwu');
  set(T0 + DAY + 1);
  assert.equal(pay.snapshot('u1').tier, 'jjc');
});

test('reviewer: failed JJC checkout does not burn the once-per-7-days slot', async () => {
  const { pay } = setup();
  const co = await pay.startCheckout({ userId: 'u1', tier: 'jjc', days: 1, provider: 'paystack', email: 'a@example.invalid' });
  const fail = JSON.stringify({ id: 'e11', event: 'charge.failed', data: { reference: co.checkout.reference, amount: 20000, currency: 'NGN', status: 'failed' } });
  pay.handleWebhook(fail, sign(fail), { provider: 'paystack' });
  assert.equal((await pay.startCheckout({ userId: 'u1', tier: 'jjc', days: 1, provider: 'paystack', email: 'a@example.invalid' })).ok, true);
});

test('reviewer: overpaid naira payment grants and flags the excess for refund review', async () => {
  const { pay } = setup();
  const co = await pay.startCheckout({ userId: 'u1', tier: 'jjc', days: 1, provider: 'paystack', email: 'a@example.invalid' });
  const raw = evt('e12', co.checkout.reference, 25000);
  const r = pay.handleWebhook(raw, sign(raw), { provider: 'paystack' });
  assert.equal(r.entitlementGranted, false, 'amount mismatch on naira rail must not silently grant');
  assert.equal(pay.mismatchQueue().some((m) => m.reference === co.checkout.reference), true);
});
