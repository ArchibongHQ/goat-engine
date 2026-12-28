// Lane 4599, Paystack slice D: referral reversal on refund and
// dispute. Give 3 get 3 unchanged. Test mode shapes only: no live
// key, no network, no real money anywhere in this file.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createHmac } from 'node:crypto';
import { createPayments } from '../payments/payments.mjs';
import { createProduct, REFERRAL_DAYS } from '../public-app/product.mjs';

const T0 = Date.UTC(2026, 11, 28, 4, 0, 0); // 05:00 WAT
const DAY = 24 * 3600e3;
const SECRET = 'fake_not_a_real_test_secret';
const sign512 = (raw) => createHmac('sha512', SECRET).update(raw).digest('hex');

function productSetup() {
  let t = T0;
  const audits = [];
  const db = {
    data: { entitlements: [] },
    save() {},
    audit(action, detail, at) { audits.push({ action, detail, at }); },
  };
  const product = createProduct({ db, prices: {}, now: () => t });
  return { product, db, audits, set: (v) => { t = v; } };
}

function claimedPair() {
  const s = productSetup();
  const code = s.product.referral('referrer').code;
  const claim = s.product.claimReferral('friend', code);
  assert.equal(claim.ok, true, JSON.stringify(claim));
  assert.equal(claim.giveDays, 3);
  assert.equal(claim.getDays, 3);
  return s;
}

const expiryOf = (db, userId) => db.data.entitlements.find((e) => e.userId === userId)?.expiresAt;

test('reversal claws back 3 days from both sides and names it', () => {
  const { product, db, audits } = claimedPair();
  assert.equal(expiryOf(db, 'friend'), T0 + REFERRAL_DAYS * DAY);
  assert.equal(expiryOf(db, 'referrer'), T0 + REFERRAL_DAYS * DAY);
  const r = product.reverseReferralFor('friend', { reference: 'ref_1', reason: 'payment.refunded' });
  assert.equal(r.ok, true, JSON.stringify(r));
  assert.equal(r.reversedDays, REFERRAL_DAYS);
  assert.equal(r.referrerId, 'referrer');
  assert.equal(expiryOf(db, 'friend'), T0);
  assert.equal(expiryOf(db, 'referrer'), T0);
  const view = product.referral('referrer');
  assert.equal(view.joined, 1);
  assert.equal(view.reversed, 1);
  assert.equal(view.daysEarned, 0);
  assert.ok(audits.some((a) => a.action === 'referral.reversed'
    && a.detail.reference === 'ref_1' && a.detail.reason === 'payment.refunded'));
});

test('second reversal is deduped and changes nothing', () => {
  const { product, db } = claimedPair();
  product.reverseReferralFor('friend', { reference: 'ref_1', reason: 'payment.refunded' });
  const again = product.reverseReferralFor('friend', { reference: 'ref_2', reason: 'payment.disputed' });
  assert.equal(again.ok, true);
  assert.equal(again.deduped, true);
  assert.equal(expiryOf(db, 'friend'), T0);
  assert.equal(expiryOf(db, 'referrer'), T0);
  assert.equal(product.referral('referrer').reversed, 1);
});

test('unknown friend is refused and nothing changes', () => {
  const { product, db } = claimedPair();
  const r = product.reverseReferralFor('stranger', { reference: 'ref_x', reason: 'payment.refunded' });
  assert.equal(r.ok, false);
  assert.equal(r.reason, 'referral_not_found');
  assert.equal(expiryOf(db, 'friend'), T0 + REFERRAL_DAYS * DAY);
  assert.equal(product.referral('referrer').daysEarned, REFERRAL_DAYS);
});

test('cap slot and claimed code stay spent after reversal', () => {
  const { product } = claimedPair();
  product.reverseReferralFor('friend', { reference: 'ref_1', reason: 'payment.refunded' });
  const code = product.referral('referrer').code;
  assert.equal(product.claimReferral('friend', code).reason, 'referral_already_claimed');
  assert.equal(product.referral('referrer').joined, 1);
});

test('late reversal never extends a pass', () => {
  const { product, db, set } = claimedPair();
  set(T0 + 10 * DAY);
  const r = product.reverseReferralFor('friend', { reference: 'ref_late', reason: 'payment.disputed' });
  assert.equal(r.ok, true);
  assert.equal(expiryOf(db, 'friend'), T0);
  assert.equal(expiryOf(db, 'referrer'), T0);
});

async function paidCheckout(pay, userId = 'friend') {
  const co = await pay.startCheckout({ userId, tier: 'obong-owo', days: 7, provider: 'paystack', email: 'a@example.invalid' });
  assert.equal(co.ok, true, JSON.stringify(co));
  const raw = JSON.stringify({ id: `evt_pay_${co.checkout.reference}`, event: 'charge.success', data: { reference: co.checkout.reference, amount: co.checkout.amountMinor, currency: 'NGN', status: 'success' } });
  assert.equal(pay.handleWebhook(raw, sign512(raw), { provider: 'paystack' }).entitlementGranted, true);
  return co.checkout.reference;
}

function paymentsSetup(opts = {}) {
  return createPayments({ now: () => T0, webhookSecret: SECRET, confirmSecret: 'test-confirm-secret', ...opts });
}

const refundEvent = (reference, id) => JSON.stringify({ id, event: 'refund.processed', data: { reference } });
const disputeEvent = (reference, id) => JSON.stringify({ id, event: 'charge.dispute.create', data: { reference } });

test('paid refund webhook fires the reversal callback once', async () => {
  const calls = [];
  const pay = paymentsSetup({ onPaymentRevoked: (x) => { calls.push(x); return { ok: true, reversedDays: 3 }; } });
  const reference = await paidCheckout(pay);
  const raw = refundEvent(reference, 'evt_refund_1');
  const r = pay.handleWebhook(raw, sign512(raw), { provider: 'paystack' });
  assert.equal(r.ok, true);
  assert.equal(r.revoked, true);
  assert.deepEqual(r.referralReversal, { ok: true, reversedDays: 3 });
  assert.deepEqual(calls, [{ userId: 'friend', reference, action: 'payment.refunded' }]);
  const raw2 = refundEvent(reference, 'evt_refund_2');
  const again = pay.handleWebhook(raw2, sign512(raw2), { provider: 'paystack' });
  assert.equal(calls.length, 1);
  assert.equal(again.referralReversal, null);
});

test('paid dispute webhook fires the reversal callback', async () => {
  const calls = [];
  const pay = paymentsSetup({ onPaymentRevoked: (x) => { calls.push(x); return { ok: true }; } });
  const reference = await paidCheckout(pay);
  const raw = disputeEvent(reference, 'evt_dispute_1');
  const r = pay.handleWebhook(raw, sign512(raw), { provider: 'paystack' });
  assert.equal(r.ok, true);
  assert.equal(r.frozen, true);
  assert.deepEqual(calls, [{ userId: 'friend', reference, action: 'payment.disputed' }]);
});

test('pending checkout refund fires nothing', async () => {
  const calls = [];
  const pay = paymentsSetup({ onPaymentRevoked: (x) => { calls.push(x); return { ok: true }; } });
  const co = await pay.startCheckout({ userId: 'friend', tier: 'obong-owo', days: 7, provider: 'paystack', email: 'a@example.invalid' });
  const raw = refundEvent(co.checkout.reference, 'evt_refund_pending');
  const r = pay.handleWebhook(raw, sign512(raw), { provider: 'paystack' });
  assert.equal(r.ok, true);
  assert.equal(calls.length, 0);
  assert.equal(r.referralReversal, null);
});

test('throwing callback is named and the revocation stands', async () => {
  const pay = paymentsSetup({ onPaymentRevoked: () => { throw new Error('boom'); } });
  const reference = await paidCheckout(pay);
  const raw = refundEvent(reference, 'evt_refund_throw');
  const r = pay.handleWebhook(raw, sign512(raw), { provider: 'paystack' });
  assert.equal(r.ok, true);
  assert.equal(r.revoked, true);
  assert.deepEqual(r.referralReversal, { ok: false, reason: 'referral_reversal_failed' });
});

test('no callback configured keeps revocation working', async () => {
  const pay = paymentsSetup();
  const reference = await paidCheckout(pay);
  const raw = refundEvent(reference, 'evt_refund_plain');
  const r = pay.handleWebhook(raw, sign512(raw), { provider: 'paystack' });
  assert.equal(r.ok, true);
  assert.equal(r.revoked, true);
  assert.equal(r.referralReversal, null);
});
