// One real test event per vendor, only when its env names are set.
// Missing keys report the gate by name and make zero network calls.
// No faked calls, no live money: a live Paystack key is refused.
// Run after keys land in Secure Vault and the runtime injects env:
//   node app/public-app/vendor-test-events.mjs
import { createVendorClients } from './vendors.mjs';

const NEEDS = {
  paystack: ['PAYSTACK_SECRET_KEY'],
  bachs: ['BACHS_API_KEY', 'BACHS_API_URL'],
  resend: ['RESEND_API_KEY', 'RESEND_FROM', 'GOAT_TEST_EMAIL'],
  upstash: ['UPSTASH_REDIS_REST_URL', 'UPSTASH_REDIS_REST_TOKEN'],
  sentry: ['SENTRY_DSN'],
  r2: ['R2_ACCESS_KEY_ID', 'R2_SECRET_ACCESS_KEY', 'R2_BUCKET', 'R2_ENDPOINT'],
  umami: ['UMAMI_URL', 'UMAMI_WEBSITE_ID'],
};

export async function vendorTestEvents({ env = process.env, fetchImpl = globalThis.fetch } = {}) {
  const v = createVendorClients({ env, fetchImpl });
  const gated = (name) => {
    const missing = NEEDS[name].filter((n) => !env[n]);
    return missing.length ? { status: 'gated', missing } : null;
  };
  const run = async (name, fn) => {
    const g = gated(name);
    if (g) return g;
    try { return { status: 'sent', result: await fn() }; }
    catch (e) { return { status: 'failed', reason: String(e.message || e) }; }
  };
  return {
    paystack: await run('paystack', async () => {
      if (env.PAYSTACK_SECRET_KEY.startsWith('sk_live_')) return { ok: false, reason: 'live_money_gated' };
      return v.payments.paystackInitialize({ email: env.GOAT_TEST_EMAIL || 'test@example.com', amountMinor: 20000, reference: `test_${Date.now()}` });
    }),
    bachs: await run('bachs', () => v.payments.bachsCheckout({ email: env.GOAT_TEST_EMAIL || 'test@example.com', amountMinor: 20000, reference: `test_${Date.now()}` })),
    resend: await run('resend', () => v.email.send({ to: env.GOAT_TEST_EMAIL, subject: 'GOAT AI test event', text: 'Test event from local wiring. No action needed.' })),
    upstash: await run('upstash', () => v.cache.rateLimit({ key: 'goat:test-event', limit: 1000, windowSec: 60 })),
    sentry: await run('sentry', () => v.errors.capture(new Error('goat_test_event'), { route: 'vendor-test-events' })),
    r2: await run('r2', () => v.storage.putObject({ key: 'test-events/local-wiring.json', body: JSON.stringify({ test: true, at: new Date().toISOString() }), contentType: 'application/json' })),
    umami: await run('umami', () => v.analytics.track({ name: 'goat_test_event', consent: true })),
  };
}

if (import.meta.url === `file://${process.argv[1]}`) {
  console.log(JSON.stringify(await vendorTestEvents(), null, 2));
}
