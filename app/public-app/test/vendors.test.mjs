import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createVendorClients, stripPersonalData } from '../vendors.mjs';

const mockFetch = (calls, body = { ok: true }) => async (url, opts = {}) => {
  calls.push({ url, opts });
  return { ok: true, status: 200, json: async () => body, text: async () => JSON.stringify(body) };
};

test('unconfigured vendors are local placeholders, no network', async () => {
  const calls = [];
  const v = createVendorClients({ env: {}, fetchImpl: mockFetch(calls) });
  assert.equal((await v.email.send({ to: 'a@b.ng', subject: 'Hi', text: 'x' })).mode, 'local-placeholder');
  assert.equal((await v.ai.chat({ prompt: 'hello' })).mode, 'local-placeholder');
  assert.equal((await v.payments.paystackInitialize({ email: 'a@b.ng', amountMinor: 20000, reference: 'r1' })).mode, 'local-placeholder');
  assert.equal(calls.length, 0);
  assert.equal(v.outbox.emails.length, 1);
});

test('configured Resend, Upstash, Paystack call vendor APIs with auth header', async () => {
  const calls = [];
  const v = createVendorClients({
    env: { RESEND_API_KEY: 're_test', RESEND_FROM: 'GOAT AI <hello@usegoatai.com>', UPSTASH_REDIS_REST_URL: 'https://up.example', UPSTASH_REDIS_REST_TOKEN: 'tok', PAYSTACK_SECRET_KEY: 'sk_test_x' },
    fetchImpl: async (url, opts = {}) => { calls.push({ url, opts });
      const body = url.includes('/pipeline') ? [{ result: 1 }, { result: 1 }]
        : { id: '1', data: { authorization_url: 'https://pay.example' } };
      return { ok: true, status: 200, json: async () => body, text: async () => JSON.stringify(body) }; },
  });
  await v.email.send({ to: 'a@b.ng', subject: 'Hi', text: 'x' });
  assert.match(calls[0].url, /api\.resend\.com\/emails/);
  assert.equal(calls[0].opts.headers.authorization, 'Bearer re_test');
  const rl = await v.cache.rateLimit({ key: 'chat:u1', limit: 10, windowSec: 60 });
  assert.equal(rl.allowed, true);
  const pay = await v.payments.paystackInitialize({ email: 'a@b.ng', amountMinor: 20000, reference: 'r1' });
  assert.equal(pay.mode, 'vendor');
  assert.match(calls.at(-1).url, /api\.paystack\.co\/transaction\/initialize/);
});

test('Gemini primary, DeepSeek fallback strips personal data', async () => {
  assert.equal(stripPersonalData('mail me a@b.ng or 08031234567'), 'mail me [redacted] or [redacted]');
  const calls = [];
  let n = 0;
  const failingThenOk = async (url, opts) => {
    calls.push({ url, opts }); n += 1;
    if (n <= 2) return { ok: false, status: 503, json: async () => ({}), text: async () => 'err' };
    return { ok: true, status: 200, json: async () => ({ choices: [{ message: { content: 'answer' } }] }), text: async () => '' };
  };
  const v = createVendorClients({ env: { GEMINI_API_KEY: 'g', DEEPSEEK_API_KEY: 'd' }, fetchImpl: failingThenOk });
  const r = await v.ai.chat({ prompt: 'hi a@b.ng' });
  assert.equal(r.provider, 'deepseek');
  assert.equal(r.reply, 'answer');
  // Helium 503, then Flash-Lite, then DeepSeek stripped.
  assert.match(calls[1].url, /gemini-3\.5-flash-lite/);
  assert.doesNotMatch(calls[2].opts.body, /a@b\.ng/);
});

test('Clerk configured shape, secrets never in status', async () => {
  const calls = [];
  const v = createVendorClients({
    env: { CLERK_SECRET_KEY: 'sk_clerk', DATABASE_URL: 'postgres://u:p@ep-test.aws.neon.tech/db' },
    fetchImpl: mockFetch(calls, { id: 'sess_1', rows: [{ one: 1 }] }),
  });
  assert.equal((await v.auth.clerkVerifySession('sess_1')).mode, 'vendor');
  assert.match(calls[0].url, /api\.clerk\.com\/v1\/sessions\/sess_1/);
  assert.doesNotMatch(JSON.stringify(v.status()), /sk_clerk|:p@/);
});

// Test-change-reason: blocker 2 boundary fix. The web layer must not
// import a db module or own the Neon adapter, so the database client
// is injected from outside public-app. Neon shape assertions moved to
// app/db/tests/neon-client.test.mjs unchanged in substance.
test('database client is injected; uninjected stays placeholder, zero network', async () => {
  const calls = [];
  const injected = { neonQuery: async () => ({ ok: true, mode: 'vendor', rows: [{ one: 1 }] }),
    neonRlsQuery: async () => ({ ok: true, mode: 'vendor', rows: [] }) };
  const v = createVendorClients({ env: {}, fetchImpl: mockFetch(calls), database: injected });
  assert.equal((await v.database.neonQuery('select 1 as one')).rows[0].one, 1);
  assert.equal(calls.length, 0);
  // Even with DATABASE_URL set, no injected client means no direct
  // database access from the web layer.
  const bare = createVendorClients({
    env: { DATABASE_URL: 'postgres://u:p@ep-test.aws.neon.tech/db' },
    fetchImpl: mockFetch(calls),
  });
  const bareQuery = await bare.database.neonQuery('select 1 as one');
  assert.equal(bareQuery.ok, false);
  assert.equal(bareQuery.reason, 'partial_configuration');
  assert.deepEqual(bareQuery.missing, ['DATABASE_URL_DIRECT']);
  assert.equal((await bare.database.neonRlsQuery({ userId: '11111111-1111-4111-8111-111111111111',
    role: 'user', statements: [{ sql: 'SELECT 1', params: [] }] })).ok, false);
  assert.equal(calls.length, 0);
});

import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

// Mock Secure Vault helper: same contract as the real one. It takes
// chat, model and prompt as args, prints one JSON line, exits 1 on a
// non-200 status. No key exists anywhere in this route.
const mockHelper = () => {
  const path = join(mkdtempSync(join(tmpdir(), 'gemini-helper-')), 'helper.py');
  writeFileSync(path, [
    'import json, sys',
    'cmd, model, prompt = sys.argv[1], sys.argv[2], sys.argv[3]',
    'if "FAIL400" in prompt:',
    '    print(json.dumps({"status": 400, "model": model, "text": "", "error": {"code": 400, "message": "API key not valid. Please pass a valid API key.", "status": "INVALID_ARGUMENT"}}))',
    '    sys.exit(1)',
    'if "FAIL503" in prompt:',
    '    print(json.dumps({"status": 503, "model": model, "text": "", "error": {"code": 503, "message": "unavailable"}}))',
    '    sys.exit(1)',
    'print(json.dumps({"status": 200, "model": model, "text": "helper reply via " + model, "error": None}))',
  ].join('\n'));
  return path;
};

test('Gemini helper route returns vendor reply, no key, no fetch', async () => {
  const calls = [];
  const v = createVendorClients({
    env: { GEMINI_HELPER_PATH: mockHelper(), GEMINI_CHAT_MODEL: 'gemini-test-model' },
    fetchImpl: mockFetch(calls),
  });
  const r = await v.ai.chat({ prompt: 'who wins tonight?' });
  assert.equal(r.ok, true);
  assert.equal(r.mode, 'vendor');
  assert.equal(r.provider, 'gemini');
  assert.equal(r.reply, 'helper reply via gemini-test-model');
  assert.equal(calls.length, 0);
  // Status names the slot, never the helper path value.
  const status = v.status();
  assert.equal(status.ai.mode, 'vendor');
  assert.ok(status.ai.slots.includes('GEMINI_HELPER_PATH'));
  assert.doesNotMatch(JSON.stringify(status), /gemini-helper-/);
});

test('Gemini helper 400 surfaces as vendor-error, never placeholder or masked fallback', async () => {
  const calls = [];
  const v = createVendorClients({
    env: { GEMINI_HELPER_PATH: mockHelper(), DEEPSEEK_API_KEY: 'd' },
    fetchImpl: mockFetch(calls, { choices: [{ message: { content: 'masked' } }] }),
  });
  const r = await v.ai.chat({ prompt: 'FAIL400 please' });
  assert.equal(r.ok, false);
  assert.equal(r.mode, 'vendor-error');
  assert.equal(r.provider, 'gemini');
  assert.equal(r.status, 400);
  assert.equal(r.reply, null);
  assert.match(r.error, /API key not valid/);
  assert.equal(calls.length, 0);
});

test('Gemini helper failure falls through Flash-Lite to DeepSeek stripped', async () => {
  const calls = [];
  const v = createVendorClients({
    env: { GEMINI_HELPER_PATH: mockHelper(), DEEPSEEK_API_KEY: 'd' },
    fetchImpl: mockFetch(calls, { choices: [{ message: { content: 'fallback answer' } }] }),
  });
  const r = await v.ai.chat({ prompt: 'FAIL503 mail a@b.ng' });
  assert.equal(r.provider, 'deepseek');
  assert.equal(r.reply, 'fallback answer');
  assert.doesNotMatch(calls[0].opts.body, /a@b\.ng/);
});

test('missing helper file is an honest vendor-error, not a placeholder', async () => {
  const v = createVendorClients({ env: { GEMINI_HELPER_PATH: '/nonexistent/helper.py' }, fetchImpl: mockFetch([]) });
  const r = await v.ai.chat({ prompt: 'hello' });
  assert.equal(r.ok, false);
  assert.equal(r.mode, 'vendor-error');
  assert.equal(r.provider, 'gemini');
  assert.equal(r.reply, null);
});

test('placeholder only when neither helper nor key configured, and labelled', async () => {
  const v = createVendorClients({ env: {}, fetchImpl: mockFetch([]) });
  const r = await v.ai.chat({ prompt: 'hello' });
  assert.equal(r.mode, 'local-placeholder');
  assert.equal(r.reply, null);
  assert.match(r.note, /placeholder/i);
});

// Test-change-reason: Peter 19 Dec 2026, Helium default user chat,
// medium thinking, Flash-Lite labelled fallback only. Chat env slot
// is GEMINI_CHAT_MODEL so live scores keep GEMINI_MODEL.
test('Gemini chat default is Helium in code, chat env override still wins', async () => {
  // Helper route, chat env unset: a restart must not revert the pin.
  const helper = createVendorClients({ env: { GEMINI_HELPER_PATH: mockHelper() }, fetchImpl: mockFetch([]) });
  const viaHelper = await helper.ai.chat({ prompt: 'who wins tonight?' });
  assert.equal(viaHelper.model, 'gemini-helium');
  assert.equal(viaHelper.reply, 'helper reply via gemini-helium');
  // Direct API route, chat env unset: same default, model reported.
  const calls = [];
  const direct = createVendorClients({
    env: { GEMINI_API_KEY: 'g' },
    fetchImpl: mockFetch(calls, { candidates: [{ content: { parts: [{ text: 'direct reply' }] } }] }),
  });
  const viaDirect = await direct.ai.chat({ prompt: 'who wins tonight?' });
  assert.match(calls[0].url, /models\/gemini-helium:generateContent/);
  assert.equal(viaDirect.model, 'gemini-helium');
  // Env override wins on both routes.
  const override = createVendorClients({
    env: { GEMINI_HELPER_PATH: mockHelper(), GEMINI_CHAT_MODEL: 'gemini-override-model' },
    fetchImpl: mockFetch([]),
  });
  assert.equal((await override.ai.chat({ prompt: 'hi' })).model, 'gemini-override-model');
});

// Lane 4476, from lane 4472 slices 1 and 2: the Umami hostname is
// required configuration with no stale placeholder fallback, and
// tracked true is never returned by absence of configuration.
const umamiEnv = { UMAMI_URL: 'https://gateway.umami.is', UMAMI_WEBSITE_ID: 'site-1' };

test('Umami configured without hostname refuses by name, zero network', async () => {
  const calls = [];
  const v = createVendorClients({ env: { ...umamiEnv }, fetchImpl: mockFetch(calls) });
  const r = await v.analytics.track({ name: 'goat_test_event', consent: true });
  assert.equal(r.ok, false);
  assert.equal(r.tracked, false);
  assert.equal(r.reason, 'umami_hostname_not_configured');
  assert.equal(calls.length, 0);
});

test('Umami configured with malformed hostname refuses by name, zero network', async () => {
  for (const bad of ['not a host', '-bad.example', 'bad..example', 'example', 'https://example.com']) {
    const calls = [];
    const v = createVendorClients({ env: { ...umamiEnv, UMAMI_HOSTNAME: bad }, fetchImpl: mockFetch(calls) });
    const r = await v.analytics.track({ name: 'goat_test_event', consent: true });
    assert.equal(r.ok, false, bad);
    assert.equal(r.tracked, false, bad);
    assert.equal(r.reason, 'umami_hostname_not_configured', bad);
    assert.equal(calls.length, 0, bad);
  }
});

test('Umami configured with valid hostname sends that exact hostname', async () => {
  const calls = [];
  const v = createVendorClients({ env: { ...umamiEnv, UMAMI_HOSTNAME: 'oddxg.example' }, fetchImpl: mockFetch(calls) });
  const r = await v.analytics.track({ name: 'goat_test_event', consent: true });
  assert.equal(r.ok, true);
  assert.equal(r.tracked, true);
  assert.equal(calls.length, 1);
  assert.equal(JSON.parse(calls[0].opts.body).payload.hostname, 'oddxg.example');
});

test('Umami unconfigured without explicit local mode never reports tracked', async () => {
  const calls = [];
  const v = createVendorClients({ env: {}, fetchImpl: mockFetch(calls) });
  const r = await v.analytics.track({ name: 'goat_test_event', consent: true });
  assert.equal(r.ok, false);
  assert.equal(r.tracked, false);
  assert.equal(r.reason, 'vendor_not_configured');
  assert.equal(v.outbox.events.length, 0);
  assert.equal(calls.length, 0);
});

test('Umami unconfigured in explicit local mode records a labelled local event', async () => {
  const calls = [];
  const v = createVendorClients({ env: { GOAT_ENV: 'local' }, fetchImpl: mockFetch(calls) });
  const r = await v.analytics.track({ name: 'goat_test_event', consent: true });
  assert.equal(r.ok, true);
  assert.equal(r.mode, 'local-placeholder');
  assert.equal(r.tracked, true);
  assert.equal(v.outbox.events.length, 1);
  assert.equal(calls.length, 0);
});

test('Umami explicit local mode beside production still refuses', async () => {
  const calls = [];
  const v = createVendorClients({ env: { GOAT_ENV: 'local', NODE_ENV: 'production' }, fetchImpl: mockFetch(calls) });
  const r = await v.analytics.track({ name: 'goat_test_event', consent: true });
  assert.equal(r.ok, false);
  assert.equal(r.tracked, false);
  assert.equal(v.outbox.events.length, 0);
  assert.equal(calls.length, 0);
});
