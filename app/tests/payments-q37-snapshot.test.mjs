// Q37 pass edge cases: one entitlement snapshot carries the whole
// pass chain (active plus queued), stack, upgrade conversion and
// queue rules against the single 00:00 WAT reset clock. Restacked
// snapshot only under Decision 7: the money-data label assertion
// from the original pull request 831 is removed here and owned by
// pull request 839, which renumbers every label in one place.
// Time travel only, mock provider, fake money, no live key, no
// network beyond a loopback route check, no real money.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createHmac } from 'node:crypto';
import { createPayments, nextWatResetMs } from '../payments/payments.mjs';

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
// No pass entry may ever carry an undefined field, whatever route
// granted the pass: billing chain, adopted local Premium, frozen
// or grace.
function assertPassesWellFormed(snap) {
  assert.ok(Array.isArray(snap.passes), 'snapshot carries a passes list');
  for (const pass of snap.passes) {
    assert.equal(typeof pass.tier, 'string');
    assert.ok(['active', 'queued', 'frozen', 'grace'].includes(pass.state), pass.state);
    assert.ok(Number.isFinite(pass.startsAtMs), 'startsAtMs is a real time');
    assert.ok(Number.isFinite(pass.expiresAtMs), 'expiresAtMs is a real time');
    assert.ok(pass.expiresAtMs > pass.startsAtMs);
  }
}

test('Q37 snapshot: stack extends one active pass, reset is next 00:00 WAT', async () => {
  const { pay } = setup();
  assert.deepEqual(pay.snapshot('u1').passes, []);
  await paid(pay, { tier: 'obong-owo', days: 7 });
  await paid(pay, { tier: 'obong-owo', days: 7 });
  const snap = pay.snapshot('u1');
  assertPassesWellFormed(snap);
  assert.equal(snap.resetAtMs, Date.UTC(2026, 11, 16, 23, 0, 0)); // 17 Dec 00:00 WAT
  assert.equal(snap.resetAtMs, nextWatResetMs(T0));
  assert.deepEqual(snap.passes, [
    { tier: 'obong-owo', state: 'active', startsAtMs: T0, expiresAtMs: T0 + 14 * DAY },
  ]);
  assert.equal(snap.tier, snap.passes[0].tier);
  assert.equal(snap.expiresAtMs, snap.passes[0].expiresAtMs);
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
  assertPassesWellFormed(snap);
  assert.equal(snap.tier, 'odogwu');
  assert.equal(snap.passes.length, 1);
  assert.equal(snap.passes[0].state, 'active');
  assert.equal(snap.passes[0].startsAtMs, T0);
  assert.ok(snap.passes[0].expiresAtMs > T0 + 7 * DAY, 'converted Obong value adds Odogwu time');
  assert.equal(snap.passes[0].expiresAtMs, snap.expiresAtMs);
});

test('Q37 snapshot: frozen pass chain is named frozen, never active', async () => {
  const { pay } = setup();
  await paid(pay, { tier: 'odogwu', days: 7 });
  await paid(pay, { tier: 'jjc', days: 1 });
  assert.equal(pay.premiumBenefits.freeze({ userId: 'u1', days: 2 }).ok, true);
  const snap = pay.snapshot('u1');
  assertPassesWellFormed(snap);
  // Tier serves nothing while frozen, and the pass list agrees:
  // the head is frozen with its clock paused, the queued pass
  // shifts with it, and no entry claims to be active.
  assert.equal(snap.tier, 'free-trial');
  assert.equal(snap.expiresAtMs, null);
  assert.deepEqual(snap.passes, [
    { tier: 'odogwu', state: 'frozen', startsAtMs: T0, expiresAtMs: T0 + 9 * DAY },
    { tier: 'jjc', state: 'queued', startsAtMs: T0 + 9 * DAY, expiresAtMs: T0 + 10 * DAY },
  ]);
});

test('Q37 snapshot: adopted local Premium pass carries real start and expiry', () => {
  const { pay } = setup();
  const adopted = pay.premiumBenefits.adoptLocalPremium({
    userId: 'u1', reference: 'local-premium-1', grantedAt: T0, expiresAt: T0 + 30 * DAY,
  });
  assert.equal(adopted.ok, true);
  const snap = pay.snapshot('u1');
  assertPassesWellFormed(snap);
  assert.equal(snap.tier, 'odogwu');
  assert.equal(snap.expiresAtMs, T0 + 30 * DAY);
  assert.deepEqual(snap.passes, [
    { tier: 'odogwu', state: 'active', startsAtMs: T0, expiresAtMs: T0 + 30 * DAY },
  ]);
});

test('Q37 snapshot: grace pass is named grace and agrees with tier', async () => {
  const { pay, set } = setup();
  await paid(pay, { tier: 'odogwu', days: 1 });
  set(T0 + 2 * DAY); // expired one day ago, inside the 2 day grace
  const snap = pay.snapshot('u1');
  assertPassesWellFormed(snap);
  assert.equal(snap.tier, 'odogwu');
  assert.equal(snap.expiresAtMs, T0 + DAY);
  assert.deepEqual(snap.passes, [
    { tier: 'odogwu', state: 'grace', startsAtMs: T0, expiresAtMs: T0 + DAY },
  ]);
  set(T0 + 3 * DAY); // grace over, half-open end
  assert.equal(pay.snapshot('u1').tier, 'free-trial');
  assert.deepEqual(pay.snapshot('u1').passes, []);
});

test('Q37 snapshot: adopted pass hides billing head expired beyond grace', async () => {
  const { pay, set } = setup();
  await paid(pay, { tier: 'odogwu', days: 1 });
  set(T0 + 4 * DAY); // billing pass expired beyond its 2 day grace
  const adopted = pay.premiumBenefits.adoptLocalPremium({
    userId: 'u1', reference: 'local-premium-2',
    grantedAt: T0 + 4 * DAY, expiresAt: T0 + 34 * DAY,
  });
  assert.equal(adopted.ok, true);
  const snap = pay.snapshot('u1');
  assertPassesWellFormed(snap);
  assert.equal(snap.tier, 'odogwu');
  assert.deepEqual(snap.passes, [
    { tier: 'odogwu', state: 'active', startsAtMs: T0 + 4 * DAY, expiresAtMs: T0 + 34 * DAY },
  ]);
});

test('Q37 snapshot route: billing snapshot route serves the pass chain', async () => {
  const { createApp } = await import('../public-app/server.mjs');
  const { LEGAL_VERSION } = await import('../public-app/local-services.mjs');
  const server = createApp({ now: () => new Date(T0), env: {} });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  try {
    const reg = server.goat.auth.register({ email: 'q37@example.invalid',
      password: 'test-password-123', ageDeclared18: true, legalVersion: LEGAL_VERSION });
    const payload = { action: 'admin.grant', userId: reg.user.id,
      tier: 'odogwu', days: 7, actor: 'test-admin' };
    const card = server.goat.billing.issueConfirmCard(payload);
    const granted = server.goat.billing.adminGrant({ userId: reg.user.id,
      tier: 'odogwu', days: 7, actor: 'test-admin', confirmToken: card.token });
    assert.equal(granted.ok, true);
    const res = await fetch(`http://127.0.0.1:${server.address().port}/api/billing/snapshot`,
      { headers: { authorization: `Bearer ${reg.token}` } });
    assert.equal(res.status, 200);
    const snap = await res.json();
    assertPassesWellFormed(snap);
    assert.equal(snap.tier, 'odogwu');
    assert.deepEqual(snap.passes, [
      { tier: 'odogwu', state: 'active', startsAtMs: T0, expiresAtMs: T0 + 7 * DAY },
    ]);
  } finally {
    await new Promise((r) => server.close(r));
  }
});
