// One Clerk readiness definition: clerkReadiness in clerk-page.mjs
// owns the page rule and the vendor rule, and clerkPageConfig plus
// vendorStatus both read it. Names and booleans only, never values.
// Fixture publishable key encodes clerk.example.com, no real key.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { clerkPageConfig, clerkReadiness } from '../clerk-page.mjs';
import { vendorStatus } from '../local-services.mjs';

const PK = 'pk_test_' + Buffer.from('clerk.example.com$').toString('base64');
const pageEnv = { NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY: PK,
  CLERK_AUTHORIZED_PARTIES: 'https://example.com' };
const vendorEnv = { CLERK_SECRET_KEY: 'fixture', NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY: PK,
  CLERK_WEBHOOK_SECRET: 'fixture' };
const fullEnv = { ...pageEnv, ...vendorEnv };

test('empty env: nothing configured, every missing name listed once', () => {
  const r = clerkReadiness({});
  assert.equal(r.configured, false);
  assert.equal(r.pageConfigured, false);
  assert.equal(r.vendorConfigured, false);
  assert.deepEqual(r.missingPage,
    ['NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY', 'CLERK_AUTHORIZED_PARTIES']);
  assert.deepEqual(r.missingVendor,
    ['CLERK_SECRET_KEY', 'NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY', 'CLERK_WEBHOOK_SECRET']);
  assert.deepEqual(r.missing,
    ['NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY', 'CLERK_AUTHORIZED_PARTIES',
      'CLERK_SECRET_KEY', 'CLERK_WEBHOOK_SECRET']);
});

test('page only: page reads configured, vendor and overall do not', () => {
  const r = clerkReadiness(pageEnv);
  assert.equal(r.pageConfigured, true);
  assert.equal(r.vendorConfigured, false);
  assert.equal(r.configured, false);
  assert.deepEqual(r.missing, ['CLERK_SECRET_KEY', 'CLERK_WEBHOOK_SECRET']);
  assert.equal(clerkPageConfig(pageEnv).configured, true);
  assert.equal(vendorStatus(pageEnv).auth.configured, false);
  assert.equal(vendorStatus(pageEnv).auth.mode, 'vendor-misconfigured');
});

test('vendor only: vendor reads configured, page and overall do not', () => {
  const r = clerkReadiness(vendorEnv);
  assert.equal(r.vendorConfigured, true);
  assert.equal(r.pageConfigured, false);
  assert.equal(r.configured, false);
  assert.deepEqual(r.missing, ['CLERK_AUTHORIZED_PARTIES']);
  assert.equal(vendorStatus(vendorEnv).auth.mode, 'vendor');
  assert.equal(clerkPageConfig(vendorEnv).configured, false);
  assert.equal(clerkPageConfig(vendorEnv).publishableKey, null);
});

test('full env: all three states configured, no missing names', () => {
  const r = clerkReadiness(fullEnv);
  assert.equal(r.configured, true);
  assert.deepEqual(r.missing, []);
  assert.equal(r.frontendApi, 'clerk.example.com');
  assert.equal(clerkPageConfig(fullEnv).publishableKey, PK);
  assert.equal(vendorStatus(fullEnv).auth.mode, 'vendor');
});

test('malformed publishable key: page refuses, name carries the reason', () => {
  const env = { ...fullEnv, NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY: 'sk_test_fixture' };
  const r = clerkReadiness(env);
  assert.equal(r.pageConfigured, false);
  assert.equal(r.configured, false);
  assert.deepEqual(r.missingPage, ['NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY (malformed)']);
  assert.equal(clerkPageConfig(env).publishableKey, null);
  assert.ok(!JSON.stringify(r).includes('sk_test_fixture'));
});

test('readiness summary on page config carries names and booleans only', () => {
  const body = clerkPageConfig(pageEnv);
  assert.deepEqual(body.readiness, { configured: false, pageConfigured: true,
    vendorConfigured: false, missing: ['CLERK_SECRET_KEY', 'CLERK_WEBHOOK_SECRET'] });
  assert.ok(!JSON.stringify(body.readiness).includes(PK));
});
