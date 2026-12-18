// Vendor call timeouts: a hung vendor must fail closed in bounded
// time, never hold a request, a checkout or a poller batch open.
// Offline only: fetchImpl never touches the network. The hanging
// fake honours the abort signal exactly as real fetch does, so a
// call site that passes no signal hangs and the race below fails.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createVendorClients } from '../vendors.mjs';
import { createPayments } from '../../payments/payments.mjs';

const hanging = (seen) => (url, opts = {}) => new Promise((_, reject) => {
  seen.push({ url, opts });
  if (opts.signal) {
    opts.signal.addEventListener('abort', () => reject(opts.signal.reason), { once: true });
  }
});

// Pre-fix a hanging call never settles; fail in 2s instead of
// stalling the whole suite.
const bounded = async (promise) => {
  const started = Date.now();
  const result = await Promise.race([
    promise,
    new Promise((_, reject) => setTimeout(() => reject(new Error('call_hung_past_2s')), 2000)),
  ]);
  assert.ok(Date.now() - started < 2000, 'call settled inside the bound');
  return result;
};

test('hung Resend and Upstash fail closed, signal passed', async () => {
  const seen = [];
  const v = createVendorClients({
    env: {
      RESEND_API_KEY: 're_test', RESEND_FROM: 'Defter <hello@usedefter.app>',
      UPSTASH_REDIS_REST_URL: 'https://up.example', UPSTASH_REDIS_REST_TOKEN: 'tok',
    },
    fetchImpl: hanging(seen),
    vendorTimeoutMs: 30,
  });
  const mail = await bounded(v.email.send({ to: 'a@b.ng', subject: 'Hi', text: 'x' }));
  assert.equal(mail.ok, false);
  assert.equal(mail.reason, 'vendor_unavailable');
  assert.equal(mail.queued, false);
  const rl = await bounded(v.cache.rateLimit({ key: 'chat:u1', limit: 10, windowSec: 60 }));
  assert.equal(rl.ok, false);
  assert.equal(rl.allowed, false, 'a limiter that cannot count denies');
  assert.ok(seen.every((c) => c.opts.signal instanceof AbortSignal));
});

test('hung Sentry and R2 fail closed, signal passed', async () => {
  const seen = [];
  const v = createVendorClients({
    env: {
      SENTRY_DSN: 'https://publickey@o0.ingest.example/1',
      R2_ENDPOINT: 'https://r2.example', R2_BUCKET: 'b',
      R2_ACCESS_KEY_ID: 'ak', R2_SECRET_ACCESS_KEY: 'sk',
    },
    fetchImpl: hanging(seen),
    vendorTimeoutMs: 30,
  });
  const captured = await bounded(v.errors.capture(new Error('boom')));
  assert.equal(captured.ok, false);
  assert.equal(captured.captured, false);
  const put = await bounded(v.storage.putObject({ key: 'board/x.json', body: '{}' }));
  assert.equal(put.ok, false);
  assert.equal(put.stored, null);
  assert.ok(seen.every((c) => c.opts.signal instanceof AbortSignal));
});

test('hung Gemini falls back to DeepSeek; no fallback settles, never hangs', async () => {
  const seen = [];
  const hangGemini = (url, opts = {}) => (String(url).includes('generativelanguage')
    ? hanging(seen)(url, opts)
    : Promise.resolve({
      ok: true, status: 200,
      json: async () => ({ choices: [{ message: { content: 'fallback answer' } }] }),
      text: async () => '',
    }));
  const withFallback = createVendorClients({
    env: { GEMINI_API_KEY: 'g', DEEPSEEK_API_KEY: 'd' },
    fetchImpl: hangGemini, vendorTimeoutMs: 30,
  });
  const r = await bounded(withFallback.ai.chat({ prompt: 'hi' }));
  assert.equal(r.provider, 'deepseek');
  assert.equal(r.reply, 'fallback answer');

  const noFallback = createVendorClients({
    env: { GEMINI_API_KEY: 'g' }, fetchImpl: hanging([]), vendorTimeoutMs: 30,
  });
  // Test-change-reason: ai.chat now settles vendor-error like every
  // other adapter instead of throwing; still bounded, never hangs.
  const settled = await bounded(noFallback.ai.chat({ prompt: 'hi' }));
  assert.equal(settled.ok, false);
  assert.equal(settled.mode, 'vendor-error');
  assert.equal(settled.reply, null);
});

test('hung Paystack initialize fails the checkout, commits nothing', async () => {
  const seen = [];
  const pay = createPayments({
    env: { PAYSTACK_SECRET_KEY: 'sk_test_x' },
    fetchImpl: hanging(seen), providerTimeoutMs: 30,
  });
  const r = await bounded(pay.startCheckout({
    userId: 'u1', tier: 'odogwu', days: 1, provider: 'paystack', email: 'a@b.ng',
  }));
  assert.equal(r.ok, false);
  assert.equal(r.reason, 'provider_initialize_failed');
  assert.equal(pay.reconciliationReport().pendingCount, 0, 'no checkout committed');
  assert.ok(seen[0].opts.signal instanceof AbortSignal);
});

test('hung Paystack verify leaves the checkout pending for the next poll', async () => {
  let mode = 'init';
  const fetchImpl = (url, opts = {}) => {
    if (mode === 'verify') return hanging([])(url, opts);
    return Promise.resolve({
      ok: true, status: 200,
      json: async () => ({ data: { authorization_url: 'https://pay.example/x' } }),
      text: async () => '',
    });
  };
  let t = Date.now();
  const pay = createPayments({
    env: { PAYSTACK_SECRET_KEY: 'sk_test_x' },
    fetchImpl, providerTimeoutMs: 30, now: () => t,
  });
  const co = await pay.startCheckout({
    userId: 'u1', tier: 'odogwu', days: 1, provider: 'paystack', email: 'a@b.ng',
  });
  assert.equal(co.ok, true);
  mode = 'verify';
  t += 11 * 60e3;
  const poll = await bounded(pay.pollPending());
  assert.equal(poll.checked, 1);
  assert.equal(poll.granted, 0);
  assert.equal(poll.stillPending, 1, 'timeout grants nothing, retry next poll');
});
