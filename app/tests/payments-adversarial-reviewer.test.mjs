// Independent reviewer adversarial tests for PR 434 payments.
// Localhost only, mock or test-mode adapters, no money, no secrets.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createHmac } from 'node:crypto';
import { mkdtempSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createPayments, nextWatResetMs } from '../payments/payments.mjs';
import { createFileStore } from '../payments/store.mjs';

const T0 = Date.UTC(2026, 11, 16, 7, 0, 0); // 08:00 WAT
const DAY = 24 * 3600e3;
const sign512 = (raw) => createHmac('sha512', 'adv-webhook-secret').update(raw).digest('hex');
const sign256 = (raw) => createHmac('sha256', 'adv-webhook-secret').update(raw).digest('hex');
const tmpStore = () => join(mkdtempSync(join(tmpdir(), 'goat-pay-adv-')), 'payments.json');
function boot(store, clock, opts = {}) {
  return createPayments({
    now: () => clock.t, webhookSecret: 'adv-webhook-secret',
    confirmSecret: 'adv-confirm-secret', store, ...opts,
  });
}
const evt = (id, reference, amount, extra = {}) => JSON.stringify({
  id, event: 'charge.success',
  data: { reference, amount, currency: 'NGN', status: 'success', ...extra },
});
async function checkout(pay, { userId = 'u1', tier = 'obong-owo', days = 7, provider = 'paystack', ...rest } = {}) {
  const co = await pay.startCheckout({ userId, tier, days, provider, email: 'a@example.invalid', ...rest });
  assert.equal(co.ok, true, JSON.stringify(co));
  return co.checkout;
}
async function paid(pay, opts = {}) {
  const c = await checkout(pay, opts);
  const raw = evt(`evt_${c.reference}`, c.reference, c.amountMinor);
  const sign = c.provider === 'bachs' ? sign256 : sign512;
  assert.equal(pay.handleWebhook(raw, sign(raw), { provider: c.provider }).entitlementGranted, true);
  return { c, raw };
}

test('adv: webhook replay across restart dedupes, cross-provider refund is refused', async () => {
  const path = tmpStore();
  const clock = { t: T0 };
  const a = boot(createFileStore(path), clock);
  const { c, raw } = await paid(a);
  const expiry = a.snapshot('u1').expiresAtMs;
  const b = boot(createFileStore(path), clock);
  assert.equal(b.handleWebhook(raw, sign512(raw)).deduped, true);
  assert.equal(b.snapshot('u1').expiresAtMs, expiry);
  // A Bachs-signed refund must not revoke a Paystack checkout, and the
  // refused delivery must not burn the event id for the real rail.
  const refund = JSON.stringify({ id: 'evt_xrail', event: 'refund.processed', data: { reference: c.reference, currency: 'NGN' } });
  assert.equal(b.handleWebhook(refund, sign256(refund), { provider: 'bachs' }).reason, 'provider_mismatch');
  assert.equal(b.snapshot('u1').tier, 'obong-owo');
  assert.equal(b.handleWebhook(refund, sign512(refund), { provider: 'paystack' }).revoked, true);
  assert.equal(boot(createFileStore(path), clock).snapshot('u1').tier, 'free-trial');
});

test('adv: string timestamp cannot bypass the webhook window', async () => {
  const clock = { t: T0 };
  const pay = boot(null, clock);
  const c = await checkout(pay, { tier: 'jjc', days: 1 });
  const raw = JSON.stringify({
    id: 'evt_strts', event: 'charge.success', timestamp: String(T0 - 3600e3),
    data: { reference: c.reference, amount: c.amountMinor, currency: 'NGN', status: 'success' },
  });
  assert.equal(pay.handleWebhook(raw, sign512(raw)).entitlementGranted, false);
  assert.equal(pay.snapshot('u1').tier, 'free-trial');
});

test('adv: webhook landing during poller verify persists once, poller dedupes', async () => {
  const path = tmpStore();
  const clock = { t: T0 };
  let releaseVerify;
  const gate = new Promise((r) => { releaseVerify = r; });
  const fetchImpl = async (url) => {
    if (url.includes('/initialize')) {
      return { ok: true, json: async () => ({ data: { authorization_url: 'https://checkout.example.invalid/x' } }) };
    }
    await gate;
    return { ok: true, json: async () => ({ data: { status: 'success', amount: 59900, currency: 'NGN' } }) };
  };
  const pay = boot(createFileStore(path), clock, { env: { PAYSTACK_SECRET_KEY: 'sk_test_example' }, fetchImpl });
  const c = await checkout(pay, { tier: 'odogwu', days: 1 });
  clock.t = T0 + 11 * 60e3;
  const polling = pay.pollPending();
  // Webhook grants while the poller awaits the provider, on the same
  // instance the HTTP server would share.
  const raw = evt('evt_during_poll', c.reference, c.amountMinor);
  assert.equal(pay.handleWebhook(raw, sign512(raw)).entitlementGranted, true);
  const expiry = pay.snapshot('u1').expiresAtMs;
  clock.t += 3600e3; // poller commits an hour later, must not re-grant
  releaseVerify();
  const r = await polling;
  assert.equal(r.granted, 0);
  assert.equal(pay.snapshot('u1').expiresAtMs, expiry);
  assert.equal(boot(createFileStore(path), clock).snapshot('u1').expiresAtMs, expiry);
});

test('adv: concurrent pollers on two instances grant exactly once', async () => {
  const path = tmpStore();
  const clock = { t: T0 };
  const a = boot(createFileStore(path), clock);
  await checkout(a, { tier: 'odogwu', days: 1 });
  clock.t = T0 + 11 * 60e3;
  const b = boot(createFileStore(path), clock);
  const [r1, r2] = await Promise.all([a.pollPending(), b.pollPending()]);
  assert.equal(r1.granted + r2.granted, 1);
  assert.equal(boot(createFileStore(path), clock).snapshot('u1').expiresAtMs, T0 + 11 * 60e3 + DAY);
});

test('adv: parallel JJC checkouts cannot bypass once per 7 days', async () => {
  const path = tmpStore();
  const clock = { t: T0 };
  let releaseInit;
  const gate = new Promise((r) => { releaseInit = r; });
  const fetchImpl = async () => {
    await gate;
    return { ok: true, json: async () => ({ data: { authorization_url: 'https://checkout.example.invalid/x' } }) };
  };
  const pay = boot(createFileStore(path), clock, { env: { PAYSTACK_SECRET_KEY: 'sk_test_example' }, fetchImpl });
  const p1 = pay.startCheckout({ userId: 'u1', tier: 'jjc', days: 1, provider: 'paystack', email: 'a@example.invalid' });
  const p2 = pay.startCheckout({ userId: 'u1', tier: 'jjc', days: 1, provider: 'paystack', email: 'a@example.invalid' });
  releaseInit();
  const results = await Promise.all([p1, p2]);
  assert.deepEqual(results.map((r) => r.ok).sort(), [false, true]);
  assert.equal(results.find((r) => !r.ok).reason, 'jjc_once_per_7_days');
});

test('adv: refunding the main pass promotes the queued paid pass, success never resurrects', async () => {
  const path = tmpStore();
  const clock = { t: T0 };
  const pay = boot(createFileStore(path), clock);
  const main = await paid(pay, { tier: 'odogwu', days: 7 });
  await paid(pay, { tier: 'jjc', days: 1 }); // queued after Odogwu
  assert.equal(pay.snapshot('u1').tier, 'odogwu');
  clock.t = T0 + DAY;
  const refund = JSON.stringify({ id: 'evt_ref_main', event: 'refund.processed', data: { reference: main.c.reference, currency: 'NGN' } });
  assert.equal(pay.handleWebhook(refund, sign512(refund)).ok, true);
  const snap = pay.snapshot('u1');
  assert.equal(snap.tier, 'jjc', 'queued paid pass must not die with the refunded main pass');
  assert.equal(snap.expiresAtMs, T0 + DAY + DAY, 'queued duration is preserved from promotion');
  const resurrect = evt('evt_resurrect2', main.c.reference, main.c.amountMinor);
  assert.equal(pay.handleWebhook(resurrect, sign512(resurrect)).entitlementGranted, false);
  assert.equal(boot(createFileStore(path), clock).snapshot('u1').tier, 'jjc');
});

test('adv: refund of a stacked earlier pass claws back only its days', async () => {
  const clock = { t: T0 };
  const pay = boot(null, clock);
  const first = await paid(pay, { tier: 'obong-owo', days: 7 });
  await paid(pay, { tier: 'obong-owo', days: 7 });
  assert.equal(pay.snapshot('u1').expiresAtMs, T0 + 14 * DAY);
  const refund = JSON.stringify({ id: 'evt_ref_stack', event: 'refund.processed', data: { reference: first.c.reference, currency: 'NGN' } });
  const r = pay.handleWebhook(refund, sign512(refund));
  assert.equal(r.ok, true);
  assert.equal(pay.snapshot('u1').tier, 'obong-owo');
  assert.equal(pay.snapshot('u1').expiresAtMs, T0 + 7 * DAY);
  assert.deepEqual(pay.reconciliationReport().orphanPayments, []);
});

test('adv: queued passes chain and shift when the main pass stacks', async () => {
  const clock = { t: T0 };
  const pay = boot(null, clock);
  await paid(pay, { tier: 'odogwu', days: 1 });
  await paid(pay, { tier: 'jjc', days: 1 }); // queued day 2
  await paid(pay, { tier: 'obong-owo', days: 7 }); // must queue behind JJC, not replace it
  await paid(pay, { tier: 'odogwu', days: 1 }); // stacks main to day 2, queue shifts
  clock.t = T0 + DAY;
  assert.equal(pay.snapshot('u1').tier, 'odogwu');
  clock.t = T0 + 2 * DAY;
  assert.equal(pay.snapshot('u1').tier, 'jjc');
  clock.t = T0 + 3 * DAY;
  assert.equal(pay.snapshot('u1').tier, 'obong-owo');
  assert.equal(pay.snapshot('u1').expiresAtMs, T0 + 10 * DAY);
});

test('adv: refund before success is terminal for webhook and poller', async () => {
  const clock = { t: T0 };
  const pay = boot(null, clock);
  const c = await checkout(pay, { tier: 'odogwu', days: 1 });
  const refund = JSON.stringify({ id: 'evt_ref_early', event: 'refund.processed', data: { reference: c.reference, currency: 'NGN' } });
  pay.handleWebhook(refund, sign512(refund));
  const raw = evt('evt_late_success', c.reference, c.amountMinor);
  assert.equal(pay.handleWebhook(raw, sign512(raw)).entitlementGranted, false);
  clock.t = T0 + 11 * 60e3;
  assert.equal((await pay.pollPending()).granted, 0);
  assert.equal(pay.snapshot('u1').tier, 'free-trial');
});

test('adv: semantically corrupt saved state fails closed at boot', async () => {
  const tampers = [
    (s) => { s.entitlements[0][1].tier = 'super-admin'; },
    (s) => { s.entitlements[0][1].expiresAtMs = '99999999999999'; },
    (s) => { s.entitlements[0][1].expiresAtMs = T0 + 3650 * DAY; s.entitlements[0][1].days = -1; },
    (s) => { s.usage = [['u1|2026-12-16', { query: -100, conversion: 0 }]]; },
    (s) => { s.checkouts[0][1].amountMinor = 1; s.checkouts[0][1].status = 'paid'; s.checkouts[0][1].tier = 'odogwu'; },
    (s) => { s.entitlements.push(s.entitlements[0]); },
  ];
  for (const tamper of tampers) {
    const path = tmpStore();
    const clock = { t: T0 };
    const pay = boot(createFileStore(path), clock);
    await paid(pay, { tier: 'jjc', days: 1 });
    const saved = JSON.parse(readFileSync(path, 'utf8'));
    tamper(saved);
    writeFileSync(path, JSON.stringify(saved));
    assert.throws(() => boot(createFileStore(path), clock), /payments_store_corrupt/);
  }
  const path = tmpStore();
  writeFileSync(path, '{"version":1,"checkouts":[');
  assert.throws(() => boot(createFileStore(path), { t: T0 }), /payments_store_corrupt/);
});

test('adv: confirm card reuse across restart and second instance is refused', async () => {
  const path = tmpStore();
  const clock = { t: T0 };
  const a = boot(createFileStore(path), clock);
  const card = a.issueConfirmCard({ action: 'admin.grant', userId: 'u5', tier: 'jjc', days: 1, actor: 'admin1' });
  const b = boot(createFileStore(path), clock);
  assert.equal(b.adminGrant({ userId: 'u5', tier: 'jjc', days: 1, actor: 'admin1', confirmToken: card.token }).ok, true);
  const c = boot(createFileStore(path), clock);
  assert.equal(c.adminGrant({ userId: 'u5', tier: 'jjc', days: 1, actor: 'admin1', confirmToken: card.token }).reason, 'confirm_used');
  assert.equal(c.adminGrant({ userId: 'u5', tier: 'jjc', days: 1, actor: 'admin1', confirmToken: `${card.token}.extra` }).ok, false);
  const card3 = c.issueConfirmCard({ action: 'admin.grant', userId: 'u7', tier: 'jjc', days: 1, actor: 'admin1' });
  assert.equal(c.adminGrant({ userId: 'u7', tier: 'jjc', days: 1, actor: 'admin1', confirmToken: `${card3.token}.extra` }).ok, false);
  assert.equal(c.adminGrant({ userId: 'u7', tier: 'jjc', days: 1, actor: 'admin1', confirmToken: card3.token }).ok, true);
  // A card bound to an unlisted plan length grants nothing.
  const card2 = c.issueConfirmCard({ action: 'admin.grant', userId: 'u6', tier: 'free-trial', days: 30, actor: 'admin1' });
  assert.equal(c.adminGrant({ userId: 'u6', tier: 'free-trial', days: 30, actor: 'admin1', confirmToken: card2.token }).reason, 'plan_not_found');
  assert.equal(c.snapshot('u6').expiresAtMs, null);
});

test('adv: underpaid crypto top-up of the balance grants once, poller never invents payment', async () => {
  const clock = { t: T0 };
  const pay = boot(null, clock, { bachs: { enabled: true } });
  const c = await checkout(pay, {
    tier: 'odogwu', days: 30, provider: 'bachs', fx: { rate: 1500, quotedAtMs: T0 },
  });
  const part = c.amountMinor - 100000;
  const under = evt('evt_b_under', c.reference, part);
  const r = pay.handleWebhook(under, sign256(under), { provider: 'bachs' });
  assert.equal(r.reason, 'underpaid');
  assert.equal(r.topUpMinor, 100000);
  clock.t = T0 + 11 * 60e3;
  assert.equal((await pay.pollPending()).granted, 0, 'no Bachs verify adapter, poller must fail closed');
  assert.equal(pay.snapshot('u1').tier, 'free-trial');
  const topUp = evt('evt_b_topup', c.reference, 100000);
  assert.equal(pay.handleWebhook(topUp, sign256(topUp), { provider: 'bachs' }).entitlementGranted, true);
  const expiry = pay.snapshot('u1').expiresAtMs;
  assert.equal(pay.handleWebhook(topUp, sign256(topUp), { provider: 'bachs' }).deduped, true);
  assert.equal(pay.snapshot('u1').expiresAtMs, expiry);
  // Negative and zero amounts never move an underpaid checkout.
  const c2 = await checkout(pay, {
    userId: 'u2', tier: 'odogwu', days: 1, provider: 'bachs', fx: { rate: 1500, quotedAtMs: clock.t },
  });
  for (const [id, amount] of [['evt_b_neg', -500], ['evt_b_zero', 0]]) {
    const raw = evt(id, c2.reference, amount);
    assert.equal(pay.handleWebhook(raw, sign256(raw), { provider: 'bachs' }).entitlementGranted, false);
  }
  assert.equal(pay.pendingPaymentScreen(c2.reference).state, 'confirming');
});

test('adv: tier delay and quota per tier, upgrade mid-day, WAT reset boundary', async () => {
  const clock = { t: T0 };
  const pay = boot(null, clock);
  assert.deepEqual(
    [pay.snapshot('u_free').delayMs, pay.snapshot('u_free').quota.queriesPerDay],
    [null, 0],
  );
  await paid(pay, { userId: 'u_jjc', tier: 'jjc', days: 1 });
  await paid(pay, { userId: 'u_obong', tier: 'obong-owo', days: 7 });
  await paid(pay, { userId: 'u_odo', tier: 'odogwu', days: 1 });
  assert.deepEqual(
    ['u_jjc', 'u_obong', 'u_odo'].map((u) => [pay.snapshot(u).delayMs, pay.snapshot(u).quota.queriesPerDay, pay.snapshot(u).quota.conversionsPerDay]),
    [[60000, 10, 1], [10000, 50, 10], [0, 200, 50]],
  );
  for (let i = 0; i < 10; i += 1) assert.equal(pay.consume('u_jjc', 'query').ok, true);
  assert.equal(pay.consume('u_jjc', 'query').reason, 'quota_exhausted');
  assert.equal(pay.consume('u_jjc', 'conversion').ok, true, 'conversion quota is separate');
  // Upgrade mid-day: delay drops, used quota carries into the bigger cap.
  await paid(pay, { userId: 'u_jjc', tier: 'odogwu', days: 1 });
  const up = pay.snapshot('u_jjc');
  assert.equal(up.delayMs, 0);
  assert.equal(up.quota.queriesUsed, 10);
  assert.equal(up.quota.queriesRemaining, 190);
  // Exactly at the WAT reset instant the new day quota applies.
  clock.t = nextWatResetMs(T0);
  assert.equal(pay.snapshot('u_odo').quota.queriesUsed, 0);
  assert.equal(pay.consume('u_odo', 'query').ok, true);
  assert.equal(pay.snapshot('u_odo').quota.queriesUsed, 1);
});

test('adv: one failing provider verify does not stall the poller batch', async () => {
  const clock = { t: T0 };
  let calls = 0;
  const pay2 = boot(null, clock, {
    secondRail: {
      configured: true,
      initialize: async (co) => ({ ok: true, mode: 'test', hostedCheckoutUrl: `/pay/${co.reference}` }),
      verify: async () => {
        calls += 1;
        if (calls === 1) throw new Error('provider down');
        return { status: 'success', amountMinor: 20000, currency: 'NGN' };
      },
    },
  });
  await checkout(pay2, { userId: 'u1', tier: 'jjc', days: 1, provider: 'second-ngn' });
  await checkout(pay2, { userId: 'u2', tier: 'jjc', days: 1, provider: 'second-ngn' });
  clock.t = T0 + 11 * 60e3;
  const r = await pay2.pollPending();
  assert.deepEqual([r.checked, r.granted, r.stillPending], [2, 1, 1]);
});
