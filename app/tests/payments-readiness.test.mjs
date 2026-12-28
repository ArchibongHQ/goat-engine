// One Paystack readiness definition (lane 4470, slice A from lane
// 4461). paystackReadiness in the payments module governs configured,
// misconfigured and live-gated states. local-services status and env
// validation read it, and checkout initialize and verify refuse a
// malformed secret before any network call. Names and codes only,
// values never leave. No live key, no charge, no network in tests.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createPayments, paystackReadiness } from '../payments/payments.mjs';
import { vendorStatus, validateVendorEnv } from '../public-app/local-services.mjs';

test('readiness states: placeholder, partial, configured, live-gated, malformed', () => {
  const none = paystackReadiness({});
  assert.equal(none.state, 'local-placeholder');
  assert.equal(none.configured, false);
  assert.equal(none.partial, false);
  assert.deepEqual(none.missing, ['PAYSTACK_SECRET_KEY']);
  assert.equal(none.keyMode, 'absent');

  const pubOnly = paystackReadiness({ NEXT_PUBLIC_PAYSTACK_PUBLIC_KEY: 'pk_test_x' });
  assert.equal(pubOnly.state, 'misconfigured');
  assert.equal(pubOnly.configured, false);
  assert.equal(pubOnly.partial, true);
  assert.deepEqual(pubOnly.reasons, ['partial_configuration']);
  assert.deepEqual(pubOnly.missing, ['PAYSTACK_SECRET_KEY']);

  const testKey = paystackReadiness({ PAYSTACK_SECRET_KEY: 'sk_test_x' });
  assert.equal(testKey.state, 'configured');
  assert.equal(testKey.configured, true);
  assert.equal(testKey.route, 'secret-key');
  assert.equal(testKey.keyMode, 'test');
  assert.deepEqual(testKey.reasons, []);
  assert.deepEqual(testKey.missing, []);

  const helper = paystackReadiness({ PAYSTACK_HELPER_PATH: '/opt/helper' });
  assert.equal(helper.state, 'configured');
  assert.equal(helper.route, 'helper');

  const live = paystackReadiness({ PAYSTACK_SECRET_KEY: 'sk_live_x' });
  assert.equal(live.state, 'live-gated');
  assert.equal(live.configured, false);
  assert.equal(live.keyMode, 'live');
  assert.deepEqual(live.reasons, ['live_money_gated']);

  const bad = paystackReadiness({ PAYSTACK_SECRET_KEY: 'not-a-key' });
  assert.equal(bad.state, 'misconfigured');
  assert.equal(bad.configured, false);
  assert.equal(bad.keyMode, 'malformed');
  assert.deepEqual(bad.reasons, ['malformed_configuration']);
});

test('helper in production is misconfigured even beside a test secret', () => {
  const prod = { NODE_ENV: 'production', PAYSTACK_HELPER_PATH: '/opt/helper' };
  const r = paystackReadiness(prod);
  assert.equal(r.state, 'misconfigured');
  assert.equal(r.configured, false);
  assert.deepEqual(r.reasons, ['helper_route_not_production']);

  const both = paystackReadiness({ ...prod, PAYSTACK_SECRET_KEY: 'sk_test_x' });
  assert.equal(both.state, 'misconfigured');
  assert.equal(both.configured, true);
  assert.equal(both.route, 'secret-key');
  assert.deepEqual(both.reasons, ['helper_route_not_production']);
  assert.deepEqual(both.routes, { secretKey: true, helper: false });
});

test('readiness never returns values', () => {
  const r = paystackReadiness({
    PAYSTACK_SECRET_KEY: 'sk_test_should_not_appear',
    NEXT_PUBLIC_PAYSTACK_PUBLIC_KEY: 'pk_test_should_not_appear',
  });
  assert.doesNotMatch(JSON.stringify(r), /should_not_appear/);
  assert.deepEqual(r.slots,
    ['PAYSTACK_SECRET_KEY', 'PAYSTACK_HELPER_PATH', 'NEXT_PUBLIC_PAYSTACK_PUBLIC_KEY']);
});

test('vendorStatus payments entry reads the one definition', () => {
  assert.equal(vendorStatus({}).payments.mode, 'local-placeholder');
  assert.equal(vendorStatus({ PAYSTACK_SECRET_KEY: 'sk_test_x' }).payments.mode, 'vendor');
  assert.equal(vendorStatus({ PAYSTACK_SECRET_KEY: 'sk_test_x' }).payments.configured, true);
  const live = vendorStatus({ PAYSTACK_SECRET_KEY: 'sk_live_x' }).payments;
  assert.equal(live.configured, false);
  assert.equal(live.mode, 'vendor-misconfigured');
  assert.equal(live.readiness.state, 'live-gated');
  const pubOnly = vendorStatus({ NEXT_PUBLIC_PAYSTACK_PUBLIC_KEY: 'pk_test_x' }).payments;
  assert.equal(pubOnly.mode, 'vendor-misconfigured');
  assert.equal(pubOnly.partial, true);
  // Other groups keep their shape and carry no readiness field.
  assert.equal(vendorStatus({}).analytics.readiness, undefined);
});

test('validateVendorEnv payments codes come from readiness, none renamed', () => {
  const codes = (env) => validateVendorEnv(env).issues
    .filter((i) => i.vendor === 'payments').map((i) => i.code);
  assert.deepEqual(codes({ PAYSTACK_SECRET_KEY: 'sk_live_x' }), ['live_money_gated']);
  assert.deepEqual(codes({ PAYSTACK_SECRET_KEY: 'nope' }), ['malformed_configuration']);
  assert.deepEqual(codes({ NEXT_PUBLIC_PAYSTACK_PUBLIC_KEY: 'pk_test_x' }),
    ['partial_configuration']);
  assert.deepEqual(codes({ PAYSTACK_SECRET_KEY: 'sk_test_x' }), []);
  assert.deepEqual(codes({ NODE_ENV: 'production', PAYSTACK_HELPER_PATH: '/opt/helper' }),
    ['helper_route_not_production']);
  assert.ok(codes({ NODE_ENV: 'production' }).includes('vendor_not_configured'));
});

test('checkout refuses a malformed secret before any network call', async () => {
  let calls = 0;
  const fetchImpl = async () => { calls += 1; throw new Error('network must not be called'); };
  const pay = createPayments({ env: { PAYSTACK_SECRET_KEY: 'not-a-key' }, fetchImpl });
  const r = await pay.startCheckout({ userId: 'u1', tier: 'jjc', days: 1, email: 'a@b.ng' });
  assert.equal(r.ok, false);
  assert.equal(r.reason, 'malformed_configuration');
  assert.equal(calls, 0);
});

test('checkout unchanged for no key mock and live key fence', async () => {
  const mock = createPayments({ env: {}, fetchImpl: async () => { throw new Error('no network'); } });
  const ok = await mock.startCheckout({ userId: 'u1', tier: 'jjc', days: 1, email: 'a@b.ng' });
  assert.equal(ok.ok, true);
  assert.equal(ok.mode, 'mock');
  const live = createPayments({ env: { PAYSTACK_SECRET_KEY: 'sk_live_x' },
    fetchImpl: async () => { throw new Error('no network'); } });
  const gated = await live.startCheckout({ userId: 'u1', tier: 'jjc', days: 1, email: 'a@b.ng' });
  assert.equal(gated.ok, false);
  assert.equal(gated.reason, 'live_money_gated');
});
