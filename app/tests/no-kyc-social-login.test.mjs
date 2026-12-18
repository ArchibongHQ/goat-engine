// Decision: no KYC at all, at any amount. Sign-in is through Clerk
// with Google, Apple, Facebook, X, phone or username; password and
// email codes are off. This file proves both halves.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { PLANS, createPayments } from '../payments/payments.mjs';

const T0 = Date.UTC(2026, 11, 17, 7, 0, 0);

test('no KYC gate at any amount on any rail', async () => {
  const pay = createPayments({
    now: () => T0,
    webhookSecret: 'fake_not_a_real_test_secret',
    confirmSecret: 'test-confirm-secret',
    bachs: { enabled: true },
  });
  let n = 0;
  for (const [tier, plans] of Object.entries(PLANS)) {
    for (const plan of plans) {
      if (plan.naira === 0) continue;
      for (const provider of ['paystack', 'bachs']) {
        if (tier === 'jjc' && provider === 'bachs') continue; // local rails only, by design
        n += 1;
        const r = await pay.startCheckout({
          userId: `u${n}`, tier, days: plan.days, provider,
          email: 'a@example.invalid',
          fx: { rate: 1500, quotedAtMs: T0 },
          // No KYC field of any kind is supplied.
        });
        assert.equal(r.ok, true, `${tier} ${plan.days}d NGN ${plan.naira} via ${provider}: ${JSON.stringify(r)}`);
        assert.notEqual(r.reason, 'kyc_required');
      }
    }
  }
  assert.ok(n >= 10, `expected every paid plan on both rails, got ${n}`);
});

test('payments code carries no KYC hook and server passes none', () => {
  const payments = readFileSync(new URL('../payments/payments.mjs', import.meta.url), 'utf8');
  const server = readFileSync(new URL('../public-app/server.mjs', import.meta.url), 'utf8');
  assert.doesNotMatch(payments, /kyc/i);
  assert.doesNotMatch(server, /kycLevel|kycThreshold/);
});

test('password auth still refused in production, Clerk routes named', () => {
  const server = readFileSync(new URL('../public-app/server.mjs', import.meta.url), 'utf8');
  const hits = server.match(/social_login_required/g) || [];
  assert.equal(hits.length, 2, 'register and login both refuse password auth in production');
  assert.match(server, /Password sign-in is off\. Sign in through Clerk with Google, Apple, Facebook, X, phone or username\. No KYC at all\./);
});
