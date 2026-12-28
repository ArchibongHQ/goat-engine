// Payments and entitlement, beta slice 2. Test mode and mock only:
// no live key, no network, no real money anywhere in this file.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createHmac } from 'node:crypto';
import {
  PLANS, createPayments, fxGuard, watDayKey, nextWatResetMs,
} from '../payments/payments.mjs';

const T0 = Date.UTC(2026, 11, 16, 7, 0, 0); // 08:00 WAT
const DAY = 24 * 3600e3;
function setup(opts = {}) {
  let t = T0;
  // Test change reason, lane 4626 slice F: mock is no longer the default
  // since lane 4581, so fixtures opt in explicitly. A supplied env is
  // passed through exactly, so live key and test key cases stay unmocked.
  const { env = { PAYMENTS_LOCAL_MOCK: '1' }, ...rest } = opts;
  const pay = createPayments({ now: () => t, webhookSecret: 'fake_not_a_real_test_secret', confirmSecret: 'test-confirm-secret', env, ...rest });
  return { pay, set: (v) => { t = v; }, advance: (ms) => { t += ms; } };
}
const sign512 = (raw, secret = 'fake_not_a_real_test_secret') => createHmac('sha512', secret).update(raw).digest('hex');
async function paidCheckout(pay, { userId = 'u1', tier = 'obong-owo', days = 7, provider = 'paystack' } = {}) {
  const co = await pay.startCheckout({ userId, tier, days, provider, email: 'a@example.invalid' });
  assert.equal(co.ok, true, JSON.stringify(co));
  const raw = JSON.stringify({ id: `evt_${co.checkout.reference}`, event: 'charge.success', data: { reference: co.checkout.reference, amount: co.checkout.amountMinor, currency: 'NGN', status: 'success', paid_at: new Date(T0).toISOString() } });
  const r = pay.handleWebhook(raw, sign512(raw), { provider });
  assert.equal(r.ok, true, JSON.stringify(r));
  return { co, r };
}

test('plans carry exact decided prices, quotas and delays', () => {
  assert.deepEqual(PLANS.jjc, [{ days: 1, naira: 200 }]);
  assert.deepEqual(PLANS['obong-owo'], [{ days: 7, naira: 1899 }, { days: 30, naira: 5999 }]);
  assert.deepEqual(PLANS.odogwu, [{ days: 1, naira: 599 }, { days: 7, naira: 3499 }, { days: 30, naira: 9999 }]);
  assert.deepEqual(PLANS['free-trial'], [{ days: 1, naira: 0 }]);
});

test('mock checkout grants nothing until signed webhook; snapshot shows quota, delay, WAT reset', async () => {
  const { pay } = setup();
  const co = await pay.startCheckout({ userId: 'u1', tier: 'jjc', days: 1, provider: 'paystack', email: 'a@example.invalid' });
  assert.equal(co.ok, true);
  assert.equal(co.mode, 'mock');
  assert.equal(co.entitlementGranted, false);
  assert.equal(pay.snapshot('u1').tier, 'free-trial');
  assert.equal(pay.pendingPaymentScreen(co.checkout.reference).state, 'confirming');
  const raw = JSON.stringify({ id: 'evt_1', event: 'charge.success', data: { reference: co.checkout.reference, amount: 20000, currency: 'NGN', status: 'success' } });
  const r = pay.handleWebhook(raw, sign512(raw), { provider: 'paystack' });
  assert.equal(r.entitlementGranted, true);
  const snap = pay.snapshot('u1');
  assert.equal(snap.tier, 'jjc');
  assert.equal(snap.delayMs, 60000);
  assert.deepEqual(snap.quota, { queriesPerDay: 10, conversionsPerDay: 1, queriesUsed: 0, conversionsUsed: 0, queriesRemaining: 10, conversionsRemaining: 1 });
  assert.equal(snap.resetAtMs, nextWatResetMs(T0));
  assert.equal(pay.pendingPaymentScreen(co.checkout.reference).state, 'confirmed');
});

test('forged signature, tampered raw body and stale timestamp grant nothing', async () => {
  const { pay } = setup();
  const co = await pay.startCheckout({ userId: 'u1', tier: 'odogwu', days: 1, provider: 'paystack', email: 'a@example.invalid' });
  const raw = JSON.stringify({ id: 'evt_f', event: 'charge.success', data: { reference: co.checkout.reference, amount: 59900, currency: 'NGN', status: 'success' } });
  assert.equal(pay.handleWebhook(raw, sign512(raw, 'wrong-secret'), { provider: 'paystack' }).reason, 'bad_signature');
  assert.equal(pay.handleWebhook(raw.replace('59900', '59901'), sign512(raw), { provider: 'paystack' }).reason, 'bad_signature');
  const stale = JSON.stringify({ id: 'evt_s', event: 'charge.success', timestamp: T0 - 10 * 60e3, data: { reference: co.checkout.reference, amount: 59900, currency: 'NGN', status: 'success' } });
  assert.equal(pay.handleWebhook(stale, sign512(stale), { provider: 'paystack' }).reason, 'stale_timestamp');
  assert.equal(pay.snapshot('u1').tier, 'free-trial');
});

test('amount and reference mismatch go to mismatch queue, no grant', async () => {
  const { pay } = setup();
  const co = await pay.startCheckout({ userId: 'u1', tier: 'odogwu', days: 7, provider: 'paystack', email: 'a@example.invalid' });
  const bad = JSON.stringify({ id: 'evt_m', event: 'charge.success', data: { reference: co.checkout.reference, amount: 100, currency: 'NGN', status: 'success' } });
  assert.equal(pay.handleWebhook(bad, sign512(bad), { provider: 'paystack' }).reason, 'amount_or_currency_mismatch');
  const unknown = JSON.stringify({ id: 'evt_u', event: 'charge.success', data: { reference: 'nope', amount: 349900, currency: 'NGN', status: 'success' } });
  assert.equal(pay.handleWebhook(unknown, sign512(unknown), { provider: 'paystack' }).reason, 'unknown_reference');
  assert.equal(pay.mismatchQueue().length, 2);
  assert.equal(pay.snapshot('u1').tier, 'free-trial');
});

test('replay and second event for same reference never double grant', async () => {
  const { pay, advance } = setup();
  const { co } = await paidCheckout(pay);
  const before = pay.snapshot('u1').expiresAtMs;
  advance(3600e3);
  const raw = JSON.stringify({ id: `evt_${co.checkout.reference}`, event: 'charge.success', data: { reference: co.checkout.reference, amount: co.checkout.amountMinor, currency: 'NGN', status: 'success' } });
  assert.equal(pay.handleWebhook(raw, sign512(raw), { provider: 'paystack' }).deduped, true);
  const raw2 = JSON.stringify({ id: 'evt_other', event: 'charge.success', data: { reference: co.checkout.reference, amount: co.checkout.amountMinor, currency: 'NGN', status: 'success' } });
  assert.equal(pay.handleWebhook(raw2, sign512(raw2), { provider: 'paystack' }).deduped, true);
  assert.equal(pay.snapshot('u1').expiresAtMs, before);
});

test('JJC local rails only and once per 7 days', async () => {
  const { pay, advance } = setup({ bachs: { enabled: true } });
  assert.equal((await pay.startCheckout({ userId: 'u1', tier: 'jjc', days: 1, provider: 'bachs', email: 'a@example.invalid', fx: { rate: 1500, quotedAtMs: T0 } })).reason, 'jjc_local_rails_only');
  await paidCheckout(pay, { tier: 'jjc', days: 1 });
  advance(2 * DAY);
  assert.equal((await pay.startCheckout({ userId: 'u1', tier: 'jjc', days: 1, provider: 'paystack', email: 'a@example.invalid' })).reason, 'jjc_once_per_7_days');
  advance(5 * DAY + 1);
  assert.equal((await pay.startCheckout({ userId: 'u1', tier: 'jjc', days: 1, provider: 'paystack', email: 'a@example.invalid' })).ok, true);
});

test('stacking extends from current end; upgrade converts remaining value; expiry is half-open', async () => {
  const { pay, set } = setup();
  await paidCheckout(pay, { tier: 'obong-owo', days: 7 });
  await paidCheckout(pay, { tier: 'obong-owo', days: 7 });
  assert.equal(pay.snapshot('u1').expiresAtMs, T0 + 14 * DAY);
  set(T0 + 14 * DAY - 1);
  assert.equal(pay.snapshot('u1').tier, 'obong-owo');
  set(T0 + 14 * DAY);
  assert.equal(pay.snapshot('u1').tier, 'free-trial');
  // Upgrade: 7 days Obong (1899) bought, upgrade same day to Odogwu 7d.
  const s2 = setup();
  await paidCheckout(s2.pay, { tier: 'obong-owo', days: 7 });
  await paidCheckout(s2.pay, { tier: 'odogwu', days: 7 });
  const snap = s2.pay.snapshot('u1');
  assert.equal(snap.tier, 'odogwu');
  assert.ok(snap.expiresAtMs > T0 + 7 * DAY, 'remaining Obong value converts to extra Odogwu time');
});

test('quota enforcement resets at 00:00 WAT, free trial has none', async () => {
  const { pay, set } = setup();
  assert.equal(pay.consume('u_free', 'query').reason, 'quota_exhausted');
  await paidCheckout(pay, { tier: 'jjc', days: 1 });
  for (let i = 0; i < 10; i += 1) assert.equal(pay.consume('u1', 'query').ok, true);
  assert.equal(pay.consume('u1', 'query').reason, 'quota_exhausted');
  assert.equal(pay.consume('u1', 'conversion').ok, true);
  assert.equal(pay.consume('u1', 'conversion').ok, false);
  set(nextWatResetMs(T0) + 1); // just past midnight WAT, pass still active (24h)
  assert.equal(watDayKey(nextWatResetMs(T0) + 1) !== watDayKey(T0), true);
  assert.equal(pay.consume('u1', 'query').ok, true);
});

test('pending over 10 minutes is polled and reconciled; fresh pending is left alone', async () => {
  const { pay, advance } = setup();
  const co = await pay.startCheckout({ userId: 'u1', tier: 'odogwu', days: 1, provider: 'paystack', email: 'a@example.invalid' });
  assert.deepEqual(await pay.pollPending(), { checked: 0, granted: 0, mismatched: 0, stillPending: 0 });
  advance(11 * 60e3);
  const r = await pay.pollPending(); // mock provider reports success at exact amount
  assert.equal(r.checked, 1);
  assert.equal(r.granted, 1);
  assert.equal(pay.snapshot('u1').tier, 'odogwu');
  assert.equal(pay.pendingPaymentScreen(co.checkout.reference).state, 'confirmed');
});

test('underpaid crypto grants nothing and records top-up; exact Bachs payment grants', async () => {
  const { pay } = setup({ bachs: { enabled: true } });
  const co = await pay.startCheckout({ userId: 'u1', tier: 'odogwu', days: 30, provider: 'bachs', email: 'a@example.invalid', fx: { rate: 1500, quotedAtMs: T0 } });
  assert.equal(co.ok, true, JSON.stringify(co));
  const sign256 = (raw) => createHmac('sha256', 'fake_not_a_real_test_secret').update(raw).digest('hex');
  const under = JSON.stringify({ id: 'evt_b1', event: 'charge.success', data: { reference: co.checkout.reference, amount: co.checkout.amountMinor - 100000, currency: 'NGN', status: 'success' } });
  const r = pay.handleWebhook(under, sign256(under), { provider: 'bachs' });
  assert.equal(r.reason, 'underpaid');
  assert.equal(r.topUpMinor, 100000);
  assert.equal(pay.snapshot('u1').tier, 'free-trial');
  const exact = JSON.stringify({ id: 'evt_b2', event: 'charge.success', data: { reference: co.checkout.reference, amount: co.checkout.amountMinor, currency: 'NGN', status: 'success' } });
  assert.equal(pay.handleWebhook(exact, sign256(exact), { provider: 'bachs' }).entitlementGranted, true);
});

test('Bachs is staged off by default and FX guard blocks stale or moved quotes', async () => {
  const off = setup();
  assert.equal((await off.pay.startCheckout({ userId: 'u1', tier: 'odogwu', days: 1, provider: 'bachs', email: 'a@example.invalid', fx: { rate: 1500, quotedAtMs: T0 } })).reason, 'bachs_staged_gated');
  const { pay } = setup({ bachs: { enabled: true }, fxReferenceRate: 1500 });
  assert.equal((await pay.startCheckout({ userId: 'u1', tier: 'odogwu', days: 1, provider: 'bachs', email: 'a@example.invalid', fx: { rate: 1500, quotedAtMs: T0 - 20 * 60e3 } })).reason, 'fx_quote_stale');
  assert.equal((await pay.startCheckout({ userId: 'u1', tier: 'odogwu', days: 1, provider: 'bachs', email: 'a@example.invalid', fx: { rate: 1700, quotedAtMs: T0 } })).reason, 'fx_moved_reprice');
  assert.equal(fxGuard({ rate: 1650, referenceRate: 1500 }).priceReviewDue, true);
  assert.equal(fxGuard({ rate: 1550, referenceRate: 1500 }).priceReviewDue, false);
});

test('refund and dispute revoke entitlement and quota; dunning never auto charges', async () => {
  const { pay } = setup();
  const { co } = await paidCheckout(pay, { tier: 'odogwu', days: 30 });
  assert.equal(pay.consume('u1', 'query').ok, true);
  const raw = JSON.stringify({ id: 'evt_ref', event: 'refund.processed', data: { reference: co.checkout.reference, amount: co.checkout.amountMinor, currency: 'NGN' } });
  assert.equal(pay.handleWebhook(raw, sign512(raw), { provider: 'paystack' }).revoked, true);
  assert.equal(pay.snapshot('u1').tier, 'free-trial');
  assert.equal(pay.consume('u1', 'query').ok, false);
  const s2 = setup();
  const p2 = await paidCheckout(s2.pay, { tier: 'odogwu', days: 30 });
  const disp = JSON.stringify({ id: 'evt_disp', event: 'charge.dispute.create', data: { reference: p2.co.checkout.reference, amount: p2.co.checkout.amountMinor, currency: 'NGN' } });
  assert.equal(s2.pay.handleWebhook(disp, sign512(disp), { provider: 'paystack' }).frozen, true);
  assert.equal(s2.pay.snapshot('u1').tier, 'free-trial');
  assert.deepEqual(pay.dunningPlan().map((d) => d.day), [0, 1, 3, 5, 7]);
  assert.equal(pay.dunningPlan().every((d) => d.autoCharge === false), true);
});

test('missed-board credit adds one day once per board date, with audit', async () => {
  const { pay } = setup();
  await paidCheckout(pay, { tier: 'obong-owo', days: 7 });
  const before = pay.snapshot('u1').expiresAtMs;
  assert.equal(pay.creditMissedBoard({ boardDate: '2026-12-16' }).credited, 1);
  assert.equal(pay.snapshot('u1').expiresAtMs, before + DAY);
  assert.equal(pay.creditMissedBoard({ boardDate: '2026-12-16' }).credited, 0);
  assert.equal(pay.billingAudit('u1').some((e) => e.action === 'credit.missed_board'), true);
});

test('signed confirm cards are hash-bound and single-use; admin grant and credit need one', async () => {
  const { pay } = setup();
  const card = pay.issueConfirmCard({ action: 'admin.grant', userId: 'u9', tier: 'odogwu', days: 7, actor: 'admin1' });
  assert.equal(pay.adminGrant({ userId: 'u9', tier: 'odogwu', days: 7, actor: 'admin1' }).reason, 'confirm_required');
  assert.equal(pay.adminGrant({ userId: 'u8', tier: 'odogwu', days: 7, actor: 'admin1', confirmToken: card.token }).reason, 'confirm_mismatch');
  assert.equal(pay.adminGrant({ userId: 'u9', tier: 'odogwu', days: 7, actor: 'admin1', confirmToken: card.token }).ok, true);
  assert.equal(pay.snapshot('u9').tier, 'odogwu');
  assert.equal(pay.adminGrant({ userId: 'u9', tier: 'odogwu', days: 7, actor: 'admin1', confirmToken: card.token }).reason, 'confirm_used');
  const card2 = pay.issueConfirmCard({ action: 'admin.refund', userId: 'u9', actor: 'admin1', days: 7 });
  const expiryBefore = pay.snapshot('u9').expiresAtMs;
  const credit = pay.adminRefund({ userId: 'u9', actor: 'admin1', confirmToken: card2.token, days: 7 });
  assert.equal(credit.ok, true);
  assert.equal(credit.refunded, false);
  assert.equal(credit.credited, true);
  assert.equal(pay.snapshot('u9').tier, 'odogwu');
  assert.equal(pay.snapshot('u9').expiresAtMs, expiryBefore + 7 * DAY);
});

test('live keys fail closed; test-mode adapter uses injected fetch only', async () => {
  const live = setup({ env: { PAYSTACK_SECRET_KEY: 'sk_live_example' } });
  assert.equal((await live.pay.startCheckout({ userId: 'u1', tier: 'jjc', days: 1, provider: 'paystack', email: 'a@example.invalid' })).reason, 'live_money_gated');
  const calls = [];
  const fetchImpl = async (url, opts) => { calls.push({ url, opts }); return { ok: true, json: async () => ({ data: { authorization_url: 'https://checkout.example.invalid/x' } }) }; };
  const testMode = setup({ env: { PAYSTACK_SECRET_KEY: 'sk_test_example' }, fetchImpl });
  const co = await testMode.pay.startCheckout({ userId: 'u1', tier: 'jjc', days: 1, provider: 'paystack', email: 'a@example.invalid' });
  assert.equal(co.mode, 'test');
  assert.equal(co.hostedCheckoutUrl, 'https://checkout.example.invalid/x');
  assert.equal(calls.length, 1);
  assert.equal(JSON.parse(calls[0].opts.body).amount, 20000);
});

test('second rail interface fails closed until configured; no KYC gate on crypto at any amount', async () => {
  const { pay } = setup({ bachs: { enabled: true } });
  assert.equal((await pay.startCheckout({ userId: 'u1', tier: 'odogwu', days: 1, provider: 'second-ngn', email: 'a@example.invalid' })).reason, 'second_rail_not_configured');
  assert.equal((await pay.startCheckout({ userId: 'u1', tier: 'odogwu', days: 30, provider: 'bachs', email: 'a@example.invalid', fx: { rate: 1500, quotedAtMs: T0 } })).ok, true);
  assert.equal((await pay.startCheckout({ userId: 'u1', tier: 'odogwu', days: 30, provider: 'bachs', email: 'a@example.invalid', fx: { rate: 1500, quotedAtMs: T0 } })).ok, true);
});

test('reconciliation report ties payments to entitlements; billing screens state no auto-renew', async () => {
  const { pay } = setup();
  await paidCheckout(pay, { tier: 'obong-owo', days: 7 });
  await pay.startCheckout({ userId: 'u2', tier: 'jjc', days: 1, provider: 'paystack', email: 'b@example.invalid' });
  const report = pay.reconciliationReport();
  assert.equal(report.paidMinor, 189900);
  assert.equal(report.pendingCount, 1);
  assert.deepEqual(report.orphanPayments, []);
  assert.deepEqual(report.orphanEntitlements, []);
  const screen = pay.subscriptionScreen('u1');
  assert.equal(screen.current.tier, 'obong-owo');
  assert.equal(screen.plans.length, 4);
  const how = pay.howBillingWorks();
  assert.match(how.autoRenew, /No auto-renew/);
  assert.equal(how.entitlementSource, 'signed provider webhook only');
});
