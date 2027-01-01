// Q103 money-path production caller: the entitlement invariant from
// the engineering band runs inside settleSuccess, the one path a
// verified webhook or the reconciliation poller grants through.
// Fake money only: mock provider, placeholder test secrets, no
// network, no live key. Seeded property run over the Q37 snapshot
// paths (stack, queue, upgrade) plus the billing dispute end to end.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createHmac } from 'node:crypto';
import { createPayments, PLANS } from '../payments/payments.mjs';
import { seededRandom } from '../qqueue/ux-eng-legal/src/engineering.mjs';

const T0 = Date.UTC(2026, 11, 16, 7, 0, 0); // 08:00 WAT
const SECRET = 'fake_not_a_real_test_secret';
const sign = (algo, raw) => createHmac(algo, SECRET).update(raw).digest('hex');
function setup() {
  let t = T0;
  const pay = createPayments({
    now: () => t, webhookSecret: SECRET, bachsWebhookSecret: SECRET,
    confirmSecret: 'fake_confirm_secret', bachs: { enabled: true },
  });
  return { pay, set: (v) => { t = v; } };
}
let seq = 0;
async function checkout(pay, { tier, days, provider = 'paystack' }) {
  const co = await pay.startCheckout({
    userId: 'u1', tier, days, provider, email: 'a@example.invalid',
    ...(provider === 'bachs' ? { fx: { rate: 1500, quotedAtMs: T0 } } : {}),
  });
  assert.equal(co.ok, true, JSON.stringify(co));
  return co.checkout;
}
function deliver(pay, provider, event) {
  seq += 1;
  const raw = JSON.stringify({ id: `evt_q103_${seq}`, ...event });
  return pay.handleWebhook(raw, sign(provider === 'bachs' ? 'sha256' : 'sha512', raw), { provider });
}
const success = (pay, provider, reference, amount) => deliver(pay, provider, {
  event: 'charge.success',
  data: { reference, amount, currency: 'NGN', status: 'success' },
});

test('Q103 caller: exact verified webhook grants with invariant checked and audited', async () => {
  const { pay } = setup();
  const co = await checkout(pay, { tier: 'obong-owo', days: 7 });
  const bad = pay.handleWebhook('{}', 'deadbeef', { provider: 'paystack' });
  assert.equal(bad.entitlementGranted, false);
  const r = success(pay, 'paystack', co.reference, co.amountMinor);
  assert.equal(r.entitlementGranted, true, JSON.stringify(r));
  assert.equal(r.moneyInvariant, null, 'production caller ran the Q103 invariant');
  const checks = pay.billingAudit('u1').filter((e) => e.action === 'money.invariant.checked');
  assert.equal(checks.length, 1);
  assert.equal(checks[0].detail.reference, co.reference);
  assert.equal(checks[0].detail.paidMinor, co.amountMinor);
  assert.equal(checks[0].detail.priceMinor, co.amountMinor);
  assert.equal(checks[0].detail.source, 'webhook');
  assert.equal(pay.snapshot('u1').passes.length, 1);
});

test('Q103 caller: underpaid top-up grants only at full price, invariant on the total', async () => {
  const { pay } = setup();
  const co = await checkout(pay, { tier: 'odogwu', days: 1, provider: 'bachs' });
  const half = Math.floor(co.amountMinor / 2);
  const part = success(pay, 'bachs', co.reference, half);
  assert.equal(part.entitlementGranted, false);
  assert.equal(part.reason, 'underpaid');
  assert.deepEqual(pay.snapshot('u1').passes, []);
  const rest = success(pay, 'bachs', co.reference, co.amountMinor - half);
  assert.equal(rest.entitlementGranted, true, JSON.stringify(rest));
  assert.equal(rest.moneyInvariant, null);
  const check = pay.billingAudit('u1').find((e) => e.action === 'money.invariant.checked');
  assert.equal(check.detail.paidMinor, co.amountMinor, 'invariant saw the topped-up total');
});

test('Q103 property: seeded purchases keep invariant and snapshot chain sound', async () => {
  const rand = seededRandom(20261219);
  // jjc is once per 7 days, so it sits out the repeat-buy property
  // run. The dispute case below covers it.
  const plans = Object.entries(PLANS).filter(([tier]) => tier !== 'jjc')
    .flatMap(([tier, options]) => options.filter((p) => p.naira > 0)
      .map((p) => ({ tier, days: p.days })));
  for (let run = 0; run < 60; run += 1) {
    const { pay } = setup();
    const buys = 1 + Math.floor(rand() * 5);
    for (let i = 0; i < buys; i += 1) {
      const plan = plans[Math.floor(rand() * plans.length)];
      const co = await checkout(pay, plan);
      const r = success(pay, 'paystack', co.reference, co.amountMinor);
      assert.equal(r.entitlementGranted, true, `run ${run} buy ${i}`);
      assert.equal(r.moneyInvariant, null, `run ${run} buy ${i} invariant`);
      const { passes } = pay.snapshot('u1');
      assert.ok(passes.length >= 1);
      assert.equal(passes[0].state, 'active');
      assert.equal(passes[0].startsAtMs, T0);
      for (let j = 0; j < passes.length; j += 1) {
        assert.ok(passes[j].expiresAtMs > passes[j].startsAtMs, 'positive window');
        if (j > 0) {
          assert.equal(passes[j].state, 'queued');
          assert.equal(passes[j].startsAtMs, passes[j - 1].expiresAtMs, 'chain is contiguous');
        }
      }
    }
    const checks = pay.billingAudit('u1')
      .filter((e) => e.action === 'money.invariant.checked');
    assert.equal(checks.length, buys, 'one invariant check per grant');
    for (const c of checks) assert.ok(c.detail.paidMinor >= c.detail.priceMinor);
  }
});

test('Q103 dispute end to end: grant, dispute revokes, later success stays terminal', async () => {
  const { pay } = setup();
  const co = await checkout(pay, { tier: 'jjc', days: 1 });
  const grant = success(pay, 'paystack', co.reference, co.amountMinor);
  assert.equal(grant.entitlementGranted, true);
  assert.equal(pay.snapshot('u1').tier, 'jjc');
  const dispute = deliver(pay, 'paystack', {
    event: 'charge.dispute.create',
    data: { reference: co.reference, amount: co.amountMinor, currency: 'NGN' },
  });
  assert.equal(dispute.ok, true, JSON.stringify(dispute));
  assert.equal(dispute.frozen, true);
  assert.equal(pay.snapshot('u1').tier, 'free-trial');
  assert.deepEqual(pay.snapshot('u1').passes, []);
  assert.equal(pay.pendingPaymentScreen(co.reference).state, 'disputed');
  const late = success(pay, 'paystack', co.reference, co.amountMinor);
  assert.equal(late.entitlementGranted, false);
  assert.equal(late.reason, 'checkout_terminal');
  assert.deepEqual(pay.snapshot('u1').passes, [], 'disputed pass never resurrects');
  const report = pay.reconciliationReport();
  assert.equal(report.disputedCount, 1);
  assert.deepEqual(report.orphanEntitlements, []);
});
