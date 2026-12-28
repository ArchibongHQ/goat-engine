// Bachs readiness definition tests. Offline only, no provider call.
import test from 'node:test';
import assert from 'node:assert/strict';
import { bachsReadiness, createPayments } from '../payments/payments.mjs';

const full = {
  BACHS_STAGED_ENABLED: '1',
  BACHS_API_KEY: 'sk_test_example',
  BACHS_API_URL: 'https://bachs.example.test',
  BACHS_WEBHOOK_SECRET: 'test-webhook-secret',
};

test('staged flag off wins even with every slot set', () => {
  const r = bachsReadiness({ ...full, BACHS_STAGED_ENABLED: '0' });
  assert.equal(r.state, 'staged-off');
  assert.equal(r.configured, false);
  assert.equal(r.reason, 'bachs_staged_gated');
});

test('key plus URL without webhook secret is misconfigured, never configured', () => {
  const env = { ...full };
  delete env.BACHS_WEBHOOK_SECRET;
  const r = bachsReadiness(env);
  assert.equal(r.state, 'misconfigured');
  assert.deepEqual(r.missing, ['BACHS_WEBHOOK_SECRET']);
});

test('live shaped key is live gated and values never leave', () => {
  const r = bachsReadiness({ ...full, BACHS_API_KEY: 'sk_live_example' });
  assert.equal(r.state, 'live-gated');
  assert.equal(r.reason, 'live_money_gated');
  assert.equal(JSON.stringify(r).includes('sk_live_example'), false);
});

test('non-https URL is misconfigured', () => {
  const r = bachsReadiness({ ...full, BACHS_API_URL: 'http://bachs.example.test' });
  assert.equal(r.state, 'misconfigured');
  assert.deepEqual(r.malformed, ['BACHS_API_URL']);
});

test('flag on, every slot present, https, non-live reads configured', () => {
  const r = bachsReadiness(full);
  assert.equal(r.state, 'configured');
  assert.equal(r.configured, true);
  assert.deepEqual(r.missing, []);
});

test('enabled checkout with no key refuses, never a mock URL, zero network', async () => {
  let calls = 0;
  const payments = createPayments({
    env: { BACHS_WEBHOOK_SECRET: 'test-webhook-secret' },
    bachs: { enabled: true, apiUrl: 'https://bachs.example.test' },
    fetchImpl: async () => { calls += 1; throw new Error('network must not run'); },
  });
  const r = await payments.startCheckout({
    userId: 'u1', tier: 'odogwu', days: 1, provider: 'bachs',
    email: 'a@example.test', fx: { rate: 1500, quotedAtMs: Date.now() },
  });
  assert.equal(r.ok, false);
  assert.equal(r.reason, 'bachs_misconfigured');
  assert.deepEqual(r.missing, ['BACHS_API_KEY']);
  assert.equal(calls, 0);
});

test('staged off checkout refuses before FX and network', async () => {
  let calls = 0;
  const payments = createPayments({
    env: { ...full },
    bachs: { enabled: false, apiUrl: 'https://bachs.example.test' },
    fetchImpl: async () => { calls += 1; throw new Error('network must not run'); },
  });
  const r = await payments.startCheckout({
    userId: 'u1', tier: 'odogwu', days: 1, provider: 'bachs', email: 'a@example.test',
  });
  assert.equal(r.ok, false);
  assert.equal(r.reason, 'bachs_staged_gated');
  assert.equal(calls, 0);
});
