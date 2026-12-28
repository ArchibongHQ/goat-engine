// Paystack webhook fixture proof, lane 4485 slice B from lane 4461.
//
// Fixtures follow the real provider shapes: charge.success carries a
// numeric id, domain, paid_at ISO string and nested authorization and
// customer objects. Refund and dispute events nest the original
// transaction under data.transaction. Every value here is synthetic:
// no real secret, customer, card or reference appears in this file,
// no network call is made and no money moves. Live proof count
// stays 0 until a real test mode delivery lands.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createHmac } from 'node:crypto';
import { createPayments } from '../payments/payments.mjs';

const T0 = Date.UTC(2026, 11, 28, 3, 0, 0); // 04:00 WAT
const SECRET = 'synthetic-fixture-webhook-secret';
const sign = (raw, secret = SECRET) => createHmac('sha512', secret).update(raw).digest('hex');

function setup() {
  const pay = createPayments({
    now: () => T0,
    webhookSecret: SECRET,
    confirmSecret: 'synthetic-fixture-confirm-secret',
    fetchImpl: async () => { throw new Error('offline fixture proof: network is forbidden'); },
  });
  return pay;
}

async function checkout(pay, { userId = 'u1', tier = 'jjc', days = 1 } = {}) {
  const co = await pay.startCheckout({
    userId, tier, days, provider: 'paystack', email: 'fixture@example.invalid',
  });
  assert.equal(co.ok, true, JSON.stringify(co));
  assert.equal(co.mode, 'mock');
  return co.checkout;
}

// Real charge.success shape, pretty printed so the raw bytes differ
// from any re-serialized form. The unicode customer name proves the
// signature is checked over the exact bytes received.
function chargeSuccessRaw(checkoutRow, overrides = {}) {
  const body = {
    event: 'charge.success',
    data: {
      id: 4099260516,
      domain: 'test',
      status: 'success',
      reference: checkoutRow.reference,
      amount: checkoutRow.amountMinor,
      message: null,
      gateway_response: 'Successful',
      paid_at: '2026-12-28T03:00:00.000Z',
      created_at: '2026-12-28T02:59:00.000Z',
      channel: 'card',
      currency: 'NGN',
      ip_address: '192.0.2.1',
      metadata: { tier: checkoutRow.tier },
      fees: 300,
      authorization: {
        authorization_code: 'AUTH_synthetic_fixture',
        bin: '408408',
        last4: '4081',
        exp_month: '12',
        exp_year: '2030',
        channel: 'card',
        card_type: 'visa',
        bank: 'Synthetic Bank',
        country_code: 'NG',
        brand: 'visa',
        reusable: true,
        signature: 'SIG_synthetic_fixture',
        account_name: null,
      },
      customer: {
        id: 84312,
        first_name: 'Fixture',
        last_name: 'Ọbọñg',
        email: 'fixture@example.invalid',
        customer_code: 'CUS_synthetic_fixture',
        phone: null,
        metadata: null,
        risk_action: 'default',
      },
      ...overrides,
    },
  };
  return JSON.stringify(body, null, 2);
}

test('real charge.success fixture grants once over exact raw bytes', async () => {
  const pay = setup();
  const c = await checkout(pay);
  const raw = chargeSuccessRaw(c);
  const r = pay.handleWebhook(Buffer.from(raw, 'utf8'), sign(raw), { provider: 'paystack' });
  assert.equal(r.entitlementGranted, true, JSON.stringify(r));
  assert.equal(pay.snapshot('u1').tier, 'jjc');
  const expiry = pay.snapshot('u1').expiresAtMs;
  // Replay of the same delivery dedupes and never extends the pass.
  const replay = pay.handleWebhook(raw, sign(raw), { provider: 'paystack' });
  assert.equal(replay.deduped, true);
  assert.equal(pay.snapshot('u1').expiresAtMs, expiry);
  // Nothing from the nested authorization or customer objects is
  // stored in the audit trail or the data export.
  const surfaces = JSON.stringify([pay.billingAudit('u1'), pay.exportFor('u1')]);
  assert.equal(surfaces.includes('AUTH_synthetic_fixture'), false);
  assert.equal(surfaces.includes('CUS_synthetic_fixture'), false);
  assert.equal(surfaces.includes(SECRET), false);
});

test('re-serialized body and tampered amount fail the signature', async () => {
  const pay = setup();
  const c = await checkout(pay);
  const raw = chargeSuccessRaw(c);
  const signature = sign(raw);
  // Same JSON, different bytes: parsing then re-serializing must not
  // verify, because the provider signed the bytes it sent.
  const reserialized = JSON.stringify(JSON.parse(raw));
  assert.notEqual(reserialized, raw);
  assert.equal(
    pay.handleWebhook(reserialized, signature, { provider: 'paystack' }).reason,
    'bad_signature',
  );
  const tampered = raw.replace('"amount": 20000', '"amount": 20001');
  assert.notEqual(tampered, raw);
  assert.equal(
    pay.handleWebhook(tampered, signature, { provider: 'paystack' }).reason,
    'bad_signature',
  );
  assert.equal(pay.handleWebhook(raw, sign(raw, 'wrong-synthetic-secret'), { provider: 'paystack' }).reason, 'bad_signature');
  assert.equal(pay.handleWebhook(raw, '', { provider: 'paystack' }).reason, 'bad_signature');
  assert.equal(pay.snapshot('u1').tier, 'free-trial');
  // A refused signature does not burn the event: the genuine
  // delivery still grants afterwards.
  assert.equal(pay.handleWebhook(raw, signature, { provider: 'paystack' }).entitlementGranted, true);
});

test('refund nested shape revokes, even when its id equals the charge id', async () => {
  const pay = setup();
  const c = await checkout(pay, { tier: 'odogwu', days: 7 });
  const charge = chargeSuccessRaw(c);
  assert.equal(pay.handleWebhook(charge, sign(charge), { provider: 'paystack' }).entitlementGranted, true);
  assert.equal(pay.snapshot('u1').tier, 'odogwu');
  // Real refund shape: the original transaction is nested, and the
  // refund id is its own namespace. Reusing the charge id number
  // here proves the replay guard cannot swallow the refund.
  const refund = JSON.stringify({
    event: 'refund.processed',
    data: {
      id: 4099260516,
      domain: 'test',
      transaction: { id: 4099260516, reference: c.reference, amount: c.amountMinor, currency: 'NGN' },
      deducted_amount: c.amountMinor,
      fully_deducted: true,
      currency: 'NGN',
      status: 'processed',
      refunded_at: '2026-12-28T03:30:00.000Z',
      created_at: '2026-12-28T03:30:00.000Z',
    },
  }, null, 2);
  const r = pay.handleWebhook(refund, sign(refund), { provider: 'paystack' });
  assert.equal(r.revoked, true, JSON.stringify(r));
  assert.equal(pay.snapshot('u1').tier, 'free-trial');
  // The same refund delivery again dedupes.
  assert.equal(pay.handleWebhook(refund, sign(refund), { provider: 'paystack' }).deduped, true);
});

test('dispute nested shape revokes entitlement and quota', async () => {
  const pay = setup();
  const c = await checkout(pay, { tier: 'odogwu', days: 30 });
  const charge = chargeSuccessRaw(c);
  assert.equal(pay.handleWebhook(charge, sign(charge), { provider: 'paystack' }).entitlementGranted, true);
  assert.equal(pay.consume('u1', 'query').ok, true);
  const dispute = JSON.stringify({
    event: 'charge.dispute.create',
    data: {
      id: 777001,
      domain: 'test',
      refund_amount: c.amountMinor,
      currency: 'NGN',
      status: 'awaiting-merchant-feedback',
      resolution: null,
      due_at: '2026-12-30T03:00:00.000Z',
      created_at: '2026-12-28T03:40:00.000Z',
      transaction: { id: 4099260516, reference: c.reference, amount: c.amountMinor, currency: 'NGN' },
      category: 'fraudulent',
      customer: { id: 84312, email: 'fixture@example.invalid' },
    },
  }, null, 2);
  const r = pay.handleWebhook(dispute, sign(dispute), { provider: 'paystack' });
  assert.equal(r.frozen, true, JSON.stringify(r));
  assert.equal(pay.snapshot('u1').tier, 'free-trial');
  assert.equal(pay.consume('u1', 'query').ok, false);
});

test('live domain refuses by name while live money is gated, event not burned', async () => {
  const pay = setup();
  const c = await checkout(pay);
  const live = chargeSuccessRaw(c, { domain: 'live' });
  const r = pay.handleWebhook(live, sign(live), { provider: 'paystack' });
  assert.equal(r.ok, false);
  assert.equal(r.reason, 'live_money_gated');
  assert.equal(r.entitlementGranted, false);
  assert.equal(pay.snapshot('u1').tier, 'free-trial');
  // The refusal does not burn the event id: the test domain delivery
  // with the same transaction id still grants.
  const test = chargeSuccessRaw(c);
  assert.equal(pay.handleWebhook(test, sign(test), { provider: 'paystack' }).entitlementGranted, true);
});

test('missing currency and amount mismatch grant nothing', async () => {
  const pay = setup();
  const c = await checkout(pay);
  const noCurrency = chargeSuccessRaw(c, { currency: undefined });
  const r1 = pay.handleWebhook(noCurrency, sign(noCurrency), { provider: 'paystack' });
  assert.equal(r1.entitlementGranted, false);
  assert.equal(r1.reason, 'amount_or_currency_mismatch');
  const wrongAmount = chargeSuccessRaw(c, { id: 4099260517, amount: c.amountMinor - 100 });
  const r2 = pay.handleWebhook(wrongAmount, sign(wrongAmount), { provider: 'paystack' });
  assert.equal(r2.entitlementGranted, false);
  assert.equal(r2.reason, 'amount_or_currency_mismatch');
  assert.equal(pay.snapshot('u1').tier, 'free-trial');
  assert.equal(pay.mismatchQueue().length >= 2, true);
});

test('old flat fixture shape still grants, so existing callers do not break', async () => {
  const pay = setup();
  const c = await checkout(pay);
  const raw = JSON.stringify({
    id: 'evt_flat_fixture',
    event: 'charge.success',
    data: { reference: c.reference, amount: c.amountMinor, currency: 'NGN', status: 'success' },
  });
  assert.equal(pay.handleWebhook(raw, sign(raw), { provider: 'paystack' }).entitlementGranted, true);
  const refund = JSON.stringify({
    id: 'evt_flat_refund',
    event: 'refund.processed',
    data: { reference: c.reference, amount: c.amountMinor, currency: 'NGN' },
  });
  assert.equal(pay.handleWebhook(refund, sign(refund), { provider: 'paystack' }).revoked, true);
});
