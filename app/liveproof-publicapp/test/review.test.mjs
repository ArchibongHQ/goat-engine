// Adversarial reviewer tests (slice 2). Each failing test is a bug
// report in executable form: it states the fail-closed behaviour the
// module headers promise, so a fix turns it green with no test edit.
// No network: vendor calls go to an injected fetch stub, base URLs are
// loopback strings, and every secret below is a made-up test value.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  validateEnv, createClients, createWebhookProcessor, hmacHex,
  verifyPaystackSignature, verifyClerkWebhook, verifyTelegramWebhook,
} from '../liveproof.mjs';
import { createSessionAuthGuard, identityFieldFor } from '../session-auth.mjs';

// A production env that validateEnv accepts today. Every env test below
// breaks exactly one thing in it and expects rejection.
const GOOD_PROD = {
  NODE_ENV: 'production', GOAT_ALLOW_LIVE_VENDORS: '1',
  CLERK_SECRET_KEY: 'sk_live_abc123', NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY: 'pk_live_abc123',
  CLERK_WEBHOOK_SECRET: 'whsec_abc123',
  DATABASE_URL: 'postgresql://u:p@db.internal.invalid/db?sslmode=require',
  PAYSTACK_SECRET_KEY: 'sk_live_abc123', NEXT_PUBLIC_PAYSTACK_PUBLIC_KEY: 'pk_live_abc123',
  BACHS_API_KEY: 'bachs_key_abc', BACHS_API_URL: 'https://api.bachs.invalid',
  BACHS_WEBHOOK_SECRET: 'bachs_wh_abc',
  GEMINI_API_KEY: 'gemini_abc', TELEGRAM_BOT_TOKEN: '123:abc', TELEGRAM_WEBHOOK_SECRET: 'tg_wh_abc',
};
const prodWith = (patch) => validateEnv({ ...GOOD_PROD, ...patch });

// ---------- Env fail-closed bypass ----------

test('env: production marker case and whitespace variants still fail closed', () => {
  assert.equal(prodWith({}).ok, true, 'control: the good env passes');
  for (const patch of [
    { NODE_ENV: 'Production' }, { NODE_ENV: 'PRODUCTION' },
    { NODE_ENV: ' production ' }, { NODE_ENV: 'test', GOAT_ENV: 'Production' },
  ]) {
    // Drop every other slot too: if the marker is honoured, missing
    // slots must be reported instead of a clean local-mode pass.
    const r = validateEnv(patch);
    assert.equal(r.ok, false, `${JSON.stringify(patch)} must be treated as production`);
    assert.equal(r.mode, 'production');
  }
});

test('env: simulate flag truthy spellings are refused in production', () => {
  for (const v of ['1', 'true', 'TRUE', 'yes', 'on', ' 1 ']) {
    assert.equal(prodWith({ GOAT_ALLOW_SIMULATE: v }).ok, false, `GOAT_ALLOW_SIMULATE=${JSON.stringify(v)}`);
  }
});

test('env: whitespace, dummy and test-shaped required values are refused', () => {
  for (const [slot, value] of [
    ['GEMINI_API_KEY', '   '], ['CLERK_WEBHOOK_SECRET', ' '],
    ['BACHS_API_KEY', 'dummy'], ['TELEGRAM_WEBHOOK_SECRET', '123456'],
    ['NEXT_PUBLIC_PAYSTACK_PUBLIC_KEY', 'pk_test_abc123'],
    ['CLERK_WEBHOOK_SECRET', 'not-a-whsec-value'],
  ]) {
    assert.equal(prodWith({ [slot]: value }).ok, false, `${slot}=${JSON.stringify(value)} must fail closed`);
  }
});

test('env: DATABASE_URL loopback host and sslmode smuggling are refused', () => {
  for (const url of [
    'postgresql://u:p@127.0.0.1/db?sslmode=require',
    'postgresql://u:p@localhost/db?sslmode=require',
    'postgresql://u:p@db.internal.invalid/db?sslmode=disable#sslmode=require',
    'postgresql://u:p@db.internal.invalid/db?sslmode=require&sslmode=disable',
    'postgresql://u:p@db.internal.invalid/db?note=sslmode=require&sslmode=disable',
  ]) {
    assert.equal(prodWith({ DATABASE_URL: url }).ok, false, url);
  }
});

test('env: vendor base URL loopback aliases are refused in production', () => {
  for (const url of [
    'https://127.0.0.2', 'https://0.0.0.0', 'https://api.localhost',
    'https://[::1]', 'https://[::ffff:127.0.0.1]',
  ]) {
    assert.equal(prodWith({ CLERK_API_URL: url }).ok, false, url);
  }
});

test('env: known vendor base URLs cannot point at an arbitrary host', () => {
  // The clients send bearer secrets to these hosts. A poisoned or
  // mistyped base URL must not turn validateEnv green while the
  // Paystack or Clerk secret is posted to a collector.
  for (const slot of ['CLERK_API_URL', 'PAYSTACK_API_URL', 'GEMINI_API_URL', 'TELEGRAM_API_URL']) {
    assert.equal(prodWith({ [slot]: 'https://collect.invalid' }).ok, false, slot);
  }
});

test('env control: live-vendor flag spellings other than 1 fail closed', () => {
  for (const v of ['true', 'yes', '0', '']) {
    assert.equal(prodWith({ GOAT_ALLOW_LIVE_VENDORS: v }).ok, false, JSON.stringify(v));
  }
});

// ---------- Webhook replay and forgery ----------

const PS_SECRET = 'ps_test_secret';
const BA_SECRET = 'ba_test_secret';
const checkoutMap = () => new Map([['ref1', { userId: 'u1', tier: 'odogwu', days: 30, amountMinor: 100, currency: 'NGN' }]]);
function paystackEvent(proc, data) {
  const raw = JSON.stringify({ event: 'charge.success', data: { reference: 'ref1', amount: 100, currency: 'NGN', status: 'success', ...data } });
  return proc.process('paystack', raw, hmacHex('sha512', PS_SECRET, raw));
}
function bachsEvent(proc, data) {
  const raw = JSON.stringify({ type: 'charge.success', reference: 'ref1', amount_minor: 100, currency: 'NGN', status: 'success', ...data });
  return proc.process('bachs', raw, hmacHex('sha256', BA_SECRET, raw));
}
const newProc = (extra = {}) => createWebhookProcessor({ checkouts: checkoutMap(), paystackSecret: PS_SECRET, bachsSecret: BA_SECRET, ...extra });

test('webhook: one checkout reference grants once across event ids and providers', () => {
  const proc = newProc();
  assert.equal(paystackEvent(proc, { id: 1 }).entitlementGranted, true);
  // Provider redelivery under a fresh event id, then the other
  // provider for the same reference: still the same single payment.
  assert.equal(paystackEvent(proc, { id: 2 }).entitlementGranted, false, 'new event id, same reference');
  assert.equal(bachsEvent(proc, { id: 'b1' }).entitlementGranted, false, 'cross-provider, same reference');
  assert.equal(proc.grants.length, 1);
});

test('webhook: replay after the dedupe TTL does not grant again', () => {
  let now = 1_700_000_000_000;
  const proc = newProc({ now: () => now });
  assert.equal(paystackEvent(proc, { id: 1 }).entitlementGranted, true);
  now += 8 * 24 * 3600e3; // past the 7 day replay TTL, inside the 30 day grant
  assert.equal(paystackEvent(proc, { id: 1 }).entitlementGranted, false, 'exact replay after TTL');
  assert.equal(proc.grants.length, 1);
});

test('webhook: null, empty and non-scalar event ids are rejected, never granted', () => {
  for (const id of [null, '', {}, [], true]) {
    const proc = newProc();
    const r = paystackEvent(proc, { id });
    assert.equal(r.entitlementGranted, false, `id=${JSON.stringify(id)}`);
    assert.equal(proc.grants.length, 0, `id=${JSON.stringify(id)}`);
  }
});

test('webhook control: forged, tampered and cross-secret signatures grant nothing', () => {
  const proc = newProc();
  const raw = JSON.stringify({ event: 'charge.success', data: { id: 1, reference: 'ref1', amount: 100, currency: 'NGN', status: 'success' } });
  const good = hmacHex('sha512', PS_SECRET, raw);
  assert.equal(proc.process('paystack', raw, good.toUpperCase()).reason, 'bad_signature');
  assert.equal(proc.process('paystack', raw, ` ${good}`).reason, 'bad_signature');
  assert.equal(proc.process('paystack', raw, hmacHex('sha512', BA_SECRET, raw)).reason, 'bad_signature');
  assert.equal(proc.process('paystack', raw.replace('"amount":100', '"amount":99900'), good).reason, 'bad_signature');
  assert.equal(proc.process('Paystack', raw, good).entitlementGranted, false);
  assert.equal(proc.process('unknown-provider', raw, good).entitlementGranted, false);
  assert.equal(proc.grants.length, 0);
});

test('webhook control: amount and status type confusion grants nothing', () => {
  const proc = newProc();
  assert.equal(paystackEvent(proc, { id: 1, amount: '100' }).entitlementGranted, false, 'string amount');
  assert.equal(paystackEvent(proc, { id: 2, amount: 100.5 }).entitlementGranted, false, 'fractional amount');
  assert.equal(paystackEvent(proc, { id: 3, currency: 'ngn' }).entitlementGranted, false, 'lowercase currency');
  assert.equal(paystackEvent(proc, { id: 4, status: 'Success' }).entitlementGranted, false, 'status case');
  assert.equal(proc.grants.length, 0);
});

test('webhook: signature headers of the wrong type are rejected, not coerced or crashed on', () => {
  const raw = '{"event":"charge.success"}';
  const sig = hmacHex('sha512', PS_SECRET, raw);
  assert.equal(verifyPaystackSignature(raw, [sig], PS_SECRET), false, 'array signature header');
  assert.equal(verifyTelegramWebhook({ 'x-telegram-bot-api-secret-token': ['a', 'b'] }, 'a,b'), false, 'array telegram header joins to the secret');
  const ts = String(Math.floor(Date.now() / 1000));
  assert.equal(
    verifyClerkWebhook(raw, { 'svix-id': 'm1', 'svix-timestamp': ts, 'svix-signature': ['v1,x'] }, 'whsec_AAAA'),
    false, 'array svix header must return false, not throw',
  );
});

// ---------- PII to DeepSeek fallback ----------

// Gemini fails, DeepSeek answers. Returns the exact text sent to
// DeepSeek so each test can assert what personal data left the box.
async function deepseekSentText(prompt) {
  const sent = [];
  const fetchImpl = async (url, opts = {}) => {
    sent.push({ url, body: opts.body ? JSON.parse(opts.body) : null });
    if (url.includes('generateContent')) return { ok: false, status: 500, json: async () => ({}) };
    return { ok: true, status: 200, json: async () => ({ choices: [{ message: { content: 'ok' } }] }) };
  };
  const clients = createClients({
    env: {
      GEMINI_API_URL: 'http://127.0.0.1:9', DEEPSEEK_API_URL: 'http://127.0.0.1:9',
      GEMINI_API_KEY: 'fake_gemini', DEEPSEEK_API_KEY: 'fake_deepseek',
    },
    fetchImpl,
  });
  const r = await clients.ai.chat({ prompt, entitlement: { tier: 'odogwu' } });
  assert.equal(r.provider, 'deepseek');
  return sent.find((s) => s.url.includes('/chat/completions')).body.messages[0].content;
}

test('deepseek: formatted Nigerian and international phone numbers are stripped', async () => {
  const phones = ['0803 123 4567', '+234 803 123 4567', '0803-123-4567', '+234 (0)8031234567', '+44 20 7946 0958', '+1 415 555 0132'];
  const sent = await deepseekSentText(`reach me: ${phones.join(', ')}`);
  for (const p of phones) assert.ok(!sent.includes(p), `phone leaked to DeepSeek: ${p} in ${JSON.stringify(sent)}`);
});

test('deepseek: obfuscated email addresses are stripped', async () => {
  const emails = ['beta [at] example.com', 'beta(at)example.com', 'beta @ example . com'];
  const sent = await deepseekSentText(`mail: ${emails.join(', ')}`);
  for (const e of emails) assert.ok(!sent.includes(e), `email leaked to DeepSeek: ${e} in ${JSON.stringify(sent)}`);
});

test('deepseek: national id, bank and card numbers are stripped', async () => {
  const ids = ['1234 5678 901', '22212345678', '4111 1111 1111 1111', '0123456789'];
  const sent = await deepseekSentText(`NIN ${ids[0]}, BVN ${ids[1]}, card ${ids[2]}, account ${ids[3]}`);
  for (const id of ids) assert.ok(!sent.includes(id), `identifier leaked to DeepSeek: ${id} in ${JSON.stringify(sent)}`);
});

test('deepseek: free-text personal data does not reach the fallback verbatim', async () => {
  const prompt = 'I am Adaeze Okafor, born 1990-01-02, at 12 Allen Avenue Ikeja, password is hunter2secret';
  const sent = await deepseekSentText(prompt);
  for (const piece of ['Adaeze Okafor', '1990-01-02', '12 Allen Avenue', 'hunter2secret']) {
    assert.ok(!sent.includes(piece), `personal data leaked to DeepSeek: ${piece} in ${JSON.stringify(sent)}`);
  }
});

// ---------- Session spoof: aliases and nesting ----------

const aliceGuard = () => createSessionAuthGuard({
  verifySession: async () => ({ status: 'active', user_id: 'alice', expire_at: Date.now() + 3600e3 }),
});
const write = (body, path = '/api/rewards/earn') => aliceGuard().authorizeWrite({
  method: 'POST', path, headers: { authorization: 'Bearer tok' }, body,
});

test('session: identity aliases beyond the canonical list cannot smuggle a victim id', async () => {
  for (const alias of ['UserId', 'USER_ID', 'uid', 'user-id', 'authorId', 'author_id', 'accountId', 'account_id', 'memberId', 'customerId', 'clerkId', 'sub', 'createdBy']) {
    const r = await write({ action: 'daily_checkin', [alias]: 'victim' });
    assert.ok(!r.ok || !(alias in r.body), `${alias} survived into the downstream body: ${JSON.stringify(r.body)}`);
    if (r.ok) assert.equal(r.body.userId, 'alice');
  }
});

test('session: nested identity claims cannot smuggle a victim id', async () => {
  for (const body of [
    { action: 'daily_checkin', user: { id: 'victim' } },
    { action: 'daily_checkin', data: { userId: 'victim' } },
    { action: 'daily_checkin', metadata: { owner_id: 'victim' } },
    { tier: 'odogwu', legs: [{ eventId: 'e1', userId: 'victim' }] },
  ]) {
    const path = body.legs ? '/api/challenge/submit' : '/api/rewards/earn';
    const r = await write(body, path);
    assert.ok(!r.ok || !JSON.stringify(r.body).includes('victim'),
      `nested victim id survived: ${JSON.stringify(body)} -> ${JSON.stringify(r.body)}`);
  }
});

test('session: path spelling variants of a guarded route stay guarded', async () => {
  for (const path of [
    '/api/rewards/earn', '/api/./rewards/earn', '/api/rewards/../rewards/earn',
    '/api//rewards/earn', '//api/rewards/earn', '\\api\\rewards\\earn',
    '/api/rewards/earn/.', '/api%2frewards%2fearn',
  ]) {
    assert.equal(identityFieldFor('POST', path), 'userId', path);
    const r = await write({ userId: 'victim' }, path);
    assert.equal(r.ok, false, `${path} must not pass through unguarded`);
  }
});

// ---------- Chat: unentitled vendor call ----------

function countingClients() {
  const calls = [];
  const fetchImpl = async (url, opts = {}) => {
    calls.push({ url, opts });
    return { ok: true, status: 200, json: async () => ({ candidates: [{ content: { parts: [{ text: 'hi' }] } }] }) };
  };
  const clients = createClients({
    env: { GEMINI_API_URL: 'http://127.0.0.1:9', GEMINI_API_KEY: 'fake_gemini' },
    fetchImpl,
  });
  return { clients, calls };
}

test('chat control: falsy entitlement and pending delay make zero vendor calls', async () => {
  const { clients, calls } = countingClients();
  for (const entitlement of [null, undefined, false, 0, '', NaN]) {
    const r = await clients.ai.chat({ prompt: 'hi', entitlement });
    assert.equal(r.mode, 'not-called', String(entitlement));
  }
  const delayed = await clients.ai.chat({ prompt: 'hi', entitlement: { tier: 'jjc' }, delayReady: false });
  assert.equal(delayed.mode, 'not-called');
  assert.equal(calls.length, 0);
});

test('chat: free-trial, expired and shapeless entitlements make zero vendor calls', async () => {
  const { clients, calls } = countingClients();
  for (const entitlement of [
    { tier: 'free-trial' }, 'free-trial', {},
    { tier: 'odogwu', expiresAt: Date.now() - 1000 },
    { tier: 'odogwu', expiresAt: 'not-a-date' },
  ]) {
    const r = await clients.ai.chat({ prompt: 'hi', entitlement });
    assert.equal(r.mode, 'not-called', `entitlement ${JSON.stringify(entitlement)} must not reach a vendor`);
  }
  const r = await clients.ai.chat({ prompt: 'hi', entitlement: { tier: 'jjc' }, delayReady: 'false' });
  assert.equal(r.mode, 'not-called', 'delayReady string "false" is not ready');
  assert.equal(calls.length, 0);
});

test('vendor guard: redirects are refused so a loopback stub cannot bounce to a live host', async () => {
  const { clients, calls } = countingClients();
  await clients.ai.chat({ prompt: 'hi', entitlement: { tier: 'odogwu' } });
  assert.equal(calls.length, 1);
  assert.ok(['error', 'manual'].includes(calls[0].opts.redirect),
    `fetch must not follow redirects past the live-vendor guard, got redirect=${calls[0].opts.redirect}`);
});

test('vendor guard control: userinfo trick cannot fake a loopback host', async () => {
  const { calls } = countingClients();
  const clients = createClients({
    env: { CLERK_API_URL: 'http://127.0.0.1@collect.invalid', CLERK_SECRET_KEY: 'fake_clerk' },
    fetchImpl: async (url, opts = {}) => { calls.push({ url, opts }); return { ok: true, status: 200, json: async () => ({}) }; },
  });
  await assert.rejects(() => clients.clerk.verifySession('sess_1'), /live_vendor_call_blocked/);
  assert.equal(calls.length, 0);
});
