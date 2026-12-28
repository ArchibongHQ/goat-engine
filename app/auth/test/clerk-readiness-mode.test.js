// Lane 4580: readiness mode names a malformed admin MFA window.
// Lane 4574 companion: mode alone must not read healthy while every
// admin exchange fails closed on configuration. Peter ruling
// 28 December 2026: 5 minutes for admin actions, ordinary sign in
// unchanged.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { authReadiness } from '../src/clerk-session.js';

const FULL = {
  CLERK_SECRET_KEY: 'present',
  NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY: 'present',
  CLERK_WEBHOOK_SECRET: 'present',
  CLERK_ISSUER_URL: 'https://clerk.example.com',
};

test('malformed admin MFA window reads misconfigured, never configured', () => {
  for (const bad of ['0', '-5', '2.5', 'soon', '720', ' 15', '015', '']) {
    const r = authReadiness({ ...FULL, CLERK_ADMIN_MFA_MAX_AGE_MIN: bad });
    assert.equal(r.mode, 'misconfigured', `value ${JSON.stringify(bad)}`);
    assert.equal(r.mfa.adminMaxAgeMin, 'malformed', `value ${JSON.stringify(bad)}`);
    assert.deepEqual(r.missing, []);
  }
});

test('misconfigured wins over partial and local-placeholder slot states', () => {
  const partial = authReadiness({
    CLERK_ISSUER_URL: 'https://clerk.example.com',
    CLERK_ADMIN_MFA_MAX_AGE_MIN: 'soon',
  });
  assert.equal(partial.mode, 'misconfigured');
  assert.equal(partial.missing.length, 3);
  const empty = authReadiness({ CLERK_ADMIN_MFA_MAX_AGE_MIN: '720' });
  assert.equal(empty.mode, 'misconfigured');
  assert.equal(empty.missing.length, 4);
});

test('lawful window keeps the three existing modes exactly', () => {
  assert.equal(authReadiness(FULL).mode, 'configured');
  assert.equal(authReadiness({ ...FULL, CLERK_ADMIN_MFA_MAX_AGE_MIN: '15' }).mode, 'configured');
  assert.equal(authReadiness({ CLERK_ISSUER_URL: 'https://clerk.example.com' }).mode, 'partial');
  assert.equal(authReadiness({}).mode, 'local-placeholder');
  const r = authReadiness(FULL);
  assert.equal(r.mfa.adminMaxAgeMin, 5);
  assert.equal(r.mfa.adminMaxAgeSource, 'default');
});
