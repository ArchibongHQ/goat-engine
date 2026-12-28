// Placeholder payments honesty: no provider key must never read as a
// working checkout or a paid verify. Mock runs only behind the
// explicit PAYMENTS_LOCAL_MOCK=1 opt-in outside production.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createPayments } from '../../payments/payments.mjs';

const noNetwork = async () => { throw new Error('network must not be called'); };
const make = (env, extra = {}) => createPayments({
  env, fetchImpl: noNetwork, pendingPollAfterMs: -1, ...extra,
});
const buy = (p, provider = 'paystack') => p.startCheckout({
  userId: 'u1', tier: 'odogwu', days: 1, provider, email: 'u1@example.test',
});

test('unconfigured paystack checkout fails closed by name', async () => {
  const r = await buy(make({}));
  assert.equal(r.ok, false);
  assert.equal(r.reason, 'payments_not_configured');
  assert.equal(r.hostedCheckoutUrl, null);
});

test('unconfigured bachs checkout fails closed by name', async () => {
  const p = make({}, { bachs: { enabled: true } });
  const r = await p.startCheckout({
    userId: 'u1', tier: 'odogwu', days: 1, provider: 'bachs',
    email: 'u1@example.test', fx: { rate: 1500, quotedAtMs: Date.now() },
  });
  assert.equal(r.ok, false);
  assert.equal(r.reason, 'payments_not_configured');
  assert.equal(r.hostedCheckoutUrl, null);
});

test('verify without the opt-in grants nothing', async () => {
  const env = { PAYMENTS_LOCAL_MOCK: '1' };
  const p = make(env);
  const started = await buy(p);
  assert.equal(started.ok, true);
  delete env.PAYMENTS_LOCAL_MOCK;
  const poll = await p.pollPending();
  assert.equal(poll.granted, 0);
  assert.equal(p.entitlementFor('u1'), null);
});

test('second rail without verify never falls through to mock success', async () => {
  const p = make({}, {
    secondRail: {
      configured: true,
      initialize: async (checkout) => ({
        ok: true, mode: 'test', hostedCheckoutUrl: `/pay/second?reference=${checkout.reference}`,
      }),
    },
  });
  const started = await buy(p, 'second-ngn');
  assert.equal(started.ok, true);
  const poll = await p.pollPending();
  assert.equal(poll.granted, 0);
  assert.equal(p.entitlementFor('u1'), null);
});

test('explicit local mock outside production still completes locally', async () => {
  const p = make({ PAYMENTS_LOCAL_MOCK: '1' });
  const started = await buy(p);
  assert.equal(started.ok, true);
  assert.equal(started.mode, 'mock');
  const poll = await p.pollPending();
  assert.equal(poll.granted, 1);
});

test('production naming wins over the local mock opt-in', async () => {
  const r = await buy(make({ PAYMENTS_LOCAL_MOCK: '1', NODE_ENV: 'production' }));
  assert.equal(r.ok, false);
  assert.equal(r.reason, 'payments_not_configured');
});
