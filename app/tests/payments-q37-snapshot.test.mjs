// Q37 pass edge cases: one entitlement snapshot carries the whole
// pass chain (active plus queued), stack, upgrade conversion and
// queue rules against the single 00:00 WAT reset clock. Time travel
// only, mock provider, no live key, no network, no real money.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createHmac } from 'node:crypto';
import { createPayments, nextWatResetMs } from '../payments/payments.mjs';
import { sliceStatus } from '../qqueue/money-data/src/index.mjs';

const T0 = Date.UTC(2026, 11, 16, 7, 0, 0); // 08:00 WAT
const DAY = 24 * 3600e3;
function setup() {
  let t = T0;
  const pay = createPayments({ now: () => t, webhookSecret: 'fake_not_a_real_test_secret', confirmSecret: 'test-confirm-secret' });
  return { pay, set: (v) => { t = v; } };
}
const sign512 = (raw) => createHmac('sha512', 'fake_not_a_real_test_secret').update(raw).digest('hex');
async function paid(pay, { tier, days }) {
  const co = await pay.startCheckout({ userId: 'u1', tier, days, provider: 'paystack', email: 'a@example.invalid' });
  assert.equal(co.ok, true, JSON.stringify(co));
  const raw = JSON.stringify({ id: `evt_${co.checkout.reference}`, event: 'charge.success', data: { reference: co.checkout.reference, amount: co.checkout.amountMinor, currency: 'NGN', status: 'success' } });
  assert.equal(pay.handleWebhook(raw, sign512(raw), { provider: 'paystack' }).ok, true);
}

test('Q37 snapshot: stack extends one active pass, reset is next 00:00 WAT', async () => {
  const { pay } = setup();
  assert.deepEqual(pay.snapshot('u1').passes, []);
  await paid(pay, { tier: 'obong-owo', days: 7 });
  await paid(pay, { tier: 'obong-owo', days: 7 });
  const snap = pay.snapshot('u1');
  assert.equal(snap.resetAtMs, Date.UTC(2026, 11, 16, 23, 0, 0)); // 17 Dec 00:00 WAT
  assert.equal(snap.resetAtMs, nextWatResetMs(T0));
  assert.deepEqual(snap.passes, [
    { tier: 'obong-owo', state: 'active', startsAtMs: T0, expiresAtMs: T0 + 14 * DAY },
  ]);
});

test('Q37 snapshot: lower tier queues, time travel promotes it, end is half-open', async () => {
  const { pay, set } = setup();
  await paid(pay, { tier: 'odogwu', days: 7 });
  await paid(pay, { tier: 'jjc', days: 1 });
  assert.deepEqual(pay.snapshot('u1').passes, [
    { tier: 'odogwu', state: 'active', startsAtMs: T0, expiresAtMs: T0 + 7 * DAY },
    { tier: 'jjc', state: 'queued', startsAtMs: T0 + 7 * DAY, expiresAtMs: T0 + 8 * DAY },
  ]);
  set(T0 + 7 * DAY);
  const promoted = pay.snapshot('u1');
  assert.equal(promoted.tier, 'jjc');
  assert.deepEqual(promoted.passes, [
    { tier: 'jjc', state: 'active', startsAtMs: T0 + 7 * DAY, expiresAtMs: T0 + 8 * DAY },
  ]);
  set(T0 + 8 * DAY);
  assert.equal(pay.snapshot('u1').tier, 'free-trial');
  assert.deepEqual(pay.snapshot('u1').passes, []);
});

test('Q37 snapshot: upgrade starts now and converts remaining value', async () => {
  const { pay } = setup();
  await paid(pay, { tier: 'obong-owo', days: 7 });
  await paid(pay, { tier: 'odogwu', days: 7 });
  const snap = pay.snapshot('u1');
  assert.equal(snap.tier, 'odogwu');
  assert.equal(snap.passes.length, 1);
  assert.equal(snap.passes[0].state, 'active');
  assert.equal(snap.passes[0].startsAtMs, T0);
  assert.ok(snap.passes[0].expiresAtMs > T0 + 7 * DAY, 'converted Obong value adds Odogwu time');
  assert.equal(snap.passes[0].expiresAtMs, snap.expiresAtMs);
});

test('Q37 label: money-data status names pass edge cases Q37, backup Q40', () => {
  const { builtLocal, gated } = sliceStatus();
  assert.ok(builtLocal.includes('Q37 pass edge cases'), builtLocal.join(', '));
  assert.ok(builtLocal.includes('Q40 backup policy'), builtLocal.join(', '));
  assert.ok(!builtLocal.some((x) => x.startsWith('Q36 pass') || x.startsWith('Q37 backup')));
  assert.ok(!gated.some((x) => x.includes('(Q37)')), gated.join(', '));
});
