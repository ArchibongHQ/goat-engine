// Live-proof integration points for the Section B public app core.
// Same client code path runs against local fake-vendor HTTP stubs in
// tests and against real vendor hosts at deploy. Only the base URL and
// the secret values change, and both come from env, never from code.
// Fail closed rules:
// - production env must carry every required slot, live-shaped, https,
//   no loopback base URLs, no simulate flag (validateEnv).
// - a non-loopback vendor call is refused unless GOAT_ALLOW_LIVE_VENDORS=1
//   is set on purpose at deploy, so tests can never reach a real vendor.
// - entitlement is granted only by a signature-verified webhook whose
//   amount, currency and reference match a known checkout, once only.
// No real keys, calls or money anywhere in this folder.
import { createHash, createHmac, randomBytes, timingSafeEqual } from 'node:crypto';
import { stripPersonalData } from '../public-app/vendors.mjs';
import { geminiChatGenerationConfig, geminiChatThinkingLevel,
  resolveGeminiChatModel } from '../llm-adapters/src/gemini-models.js';

export const REQUIRED_PROD_SLOTS = Object.freeze([
  'CLERK_SECRET_KEY', 'NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY', 'CLERK_WEBHOOK_SECRET',
  'DATABASE_URL',
  'PAYSTACK_SECRET_KEY', 'NEXT_PUBLIC_PAYSTACK_PUBLIC_KEY',
  'BACHS_API_KEY', 'BACHS_API_URL', 'BACHS_WEBHOOK_SECRET',
  'GEMINI_API_KEY', 'TELEGRAM_BOT_TOKEN', 'TELEGRAM_WEBHOOK_SECRET',
]);
const BASE_URL_SLOTS = ['CLERK_API_URL', 'PAYSTACK_API_URL', 'BACHS_API_URL', 'NEON_SQL_URL', 'GEMINI_API_URL', 'DEEPSEEK_API_URL', 'TELEGRAM_API_URL'];
// Known vendors: the base URL may only ever name the real host, so a
// poisoned or mistyped env cannot post a bearer secret to a collector.
// Bachs and Neon hosts are account-specific, so they get the generic
// https and non-public-host checks instead of an exact allowlist.
const VENDOR_HOSTS = Object.freeze({
  CLERK_API_URL: 'api.clerk.com',
  PAYSTACK_API_URL: 'api.paystack.co',
  GEMINI_API_URL: 'generativelanguage.googleapis.com',
  DEEPSEEK_API_URL: 'api.deepseek.com',
  TELEGRAM_API_URL: 'api.telegram.org',
});
const FAKE_MARKERS = /(fake|placeholder|example|dummy|sample|mock|stub|changeme|not[-_]a[-_]|your[-_]|local[-_]|test[-_]local|(?:^|[-_])test(?:[-_]|$)|x{4,}|123456|password|letmein|default|admin123|secret123|undefined|null|none|n\/a)/i;

const normFlag = (v) => (typeof v === 'string' ? v.trim().toLowerCase() : v);
// A simulate or local-db switch is on unless it is explicitly off.
// Any other spelling fails closed instead of being read as off.
const flagOn = (v) => {
  const n = normFlag(v);
  if (n === undefined || n === null || n === false) return false;
  return !['', '0', 'false', 'no', 'off', 'disabled'].includes(n);
};
const isProduction = (env) => ['NODE_ENV', 'GOAT_ENV', 'APP_ENV', 'ENVIRONMENT']
  .some((slot) => ['production', 'prod'].includes(normFlag(env[slot])));
// Staging is the first public deploy (test payments only), not a
// local mode. Placeholder secrets and simulate grants that are fine
// on localhost must never answer on a public staging URL.
const isStaging = (env) => ['NODE_ENV', 'GOAT_ENV', 'APP_ENV', 'ENVIRONMENT']
  .some((slot) => ['staging', 'stage', 'preview'].includes(normFlag(env[slot])));
export const LOCAL_ONLY_SLOTS = Object.freeze([
  'GOAT_LOCAL_WEBHOOK_SECRET', 'GOAT_LOCAL_CONFIRM_SECRET',
  'GOAT_TEST_EMAIL', 'GOAT_TEST_CLERK_SESSION_ID', 'PAYSTACK_HELPER_PATH',
  'CHROME', 'CHROME_PATH', 'LEDGER_KEY', 'PROMISES_CONFIRM_SECRET',
  'GOAT_TEST_USERS', 'GOAT_REPORT_RUN_DIR', 'GOAT_REPORT_DATE',
]);

// Hostname from a parsed URL: lowercase, no IPv6 brackets, no root dot.
const hostOf = (u) => u.hostname.toLowerCase().replace(/^\[|\]$/g, '').replace(/\.$/, '');

function ipv4Parts(host) {
  const m = /^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$/.exec(host);
  if (!m) return null;
  const parts = m.slice(1).map(Number);
  return parts.every((n) => n <= 255) ? parts : null;
}

// True loopback only: 127.0.0.0/8, localhost and its subdomains, ::1,
// and IPv4-mapped IPv6 loopback (URL parsing renders the mapped form
// in hex, for example ::ffff:7f00:1 for 127.0.0.1).
function isLoopback(host) {
  const h = String(host || '').toLowerCase().replace(/^\[|\]$/g, '').replace(/\.$/, '');
  if (h === 'localhost' || h.endsWith('.localhost') || h === '::1') return true;
  const v4 = ipv4Parts(h);
  if (v4) return v4[0] === 127;
  const mapped = /^::ffff:([0-9a-f]{1,4}):([0-9a-f]{1,4})$/.exec(h);
  if (mapped) return (parseInt(mapped[1], 16) >> 8) === 127;
  const mappedDotted = /^::ffff:(\d+\.\d+\.\d+\.\d+)$/.exec(h);
  if (mappedDotted) { const p = ipv4Parts(mappedDotted[1]); return Boolean(p) && p[0] === 127; }
  return false;
}

// Hosts that must never be a production vendor or database target:
// loopback, unspecified, private, link-local and local-name forms.
function isNonPublicHost(host) {
  const h = String(host || '').toLowerCase().replace(/^\[|\]$/g, '').replace(/\.$/, '');
  if (!h || isLoopback(h)) return true;
  if (h === '::' || h.endsWith('.local') || h.endsWith('.localhost')) return true;
  const v4 = ipv4Parts(h);
  if (v4) {
    const [a, b] = v4;
    return a === 0 || a === 10 || (a === 172 && b >= 16 && b <= 31)
      || (a === 192 && b === 168) || (a === 169 && b === 254) || a >= 240;
  }
  if (/^f[cd][0-9a-f]{2}:/.test(h) || /^fe[89ab][0-9a-f]:/.test(h)) return true;
  const mapped = /^::ffff:([0-9a-f]{1,4}):/.exec(h);
  if (mapped) return isNonPublicHost(`${parseInt(mapped[1], 16) >> 8}.0.0.0`);
  return false;
}

const LIVE_KEY_SHAPES = Object.freeze({
  CLERK_SECRET_KEY: /^sk_live_[A-Za-z0-9_-]{6,}$/,
  NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY: /^pk_live_[A-Za-z0-9_-]{6,}$/,
  PAYSTACK_SECRET_KEY: /^sk_live_[A-Za-z0-9_-]{6,}$/,
  NEXT_PUBLIC_PAYSTACK_PUBLIC_KEY: /^pk_live_[A-Za-z0-9_-]{6,}$/,
  CLERK_WEBHOOK_SECRET: /^whsec_[A-Za-z0-9+/=_-]{4,}$/,
  TELEGRAM_BOT_TOKEN: /^\d+:[A-Za-z0-9_-]{3,}$/,
});

// Returns slot names and reasons only. Values never leave this function.
export function validateEnv(env = {}) {
  const problems = [];
  if (!isProduction(env)) {
    if (!isStaging(env)) return { ok: true, mode: 'local', problems };
    // Staging contract: test mode only, no local stand-ins. Vendor
    // slots stay optional at boot, but a slot that is set must not
    // be a live key or a placeholder, and local-only names refuse
    // the boot instead of silently arming a public placeholder.
    if (flagOn(env.GOAT_ALLOW_SIMULATE)) problems.push('GOAT_ALLOW_SIMULATE:simulate_enabled_in_staging');
    for (const slot of LOCAL_ONLY_SLOTS) {
      if (typeof env[slot] === 'string' && env[slot].trim() !== '') problems.push(`${slot}:local_only_in_staging`);
    }
    for (const [slot, live] of [
      ['PAYSTACK_SECRET_KEY', /^sk_live_/], ['NEXT_PUBLIC_PAYSTACK_PUBLIC_KEY', /^pk_live_/],
      ['CLERK_SECRET_KEY', /^sk_live_/], ['NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY', /^pk_live_/],
      ['FLUTTERWAVE_SECRET_KEY', /^FLWSECK-(?!TEST-)/],
    ]) {
      if (typeof env[slot] === 'string' && live.test(env[slot])) problems.push(`${slot}:live_key_in_staging`);
    }
    for (const slot of ['CLERK_WEBHOOK_SECRET', 'BACHS_WEBHOOK_SECRET',
      'TELEGRAM_WEBHOOK_SECRET', 'GOAT_TELEGRAM_WEBHOOK_SECRET',
      'GOAT_TELEGRAM_PARITY_SECRET', 'FLUTTERWAVE_WEBHOOK_HASH']) {
      const v = env[slot];
      if (typeof v === 'string' && v.trim() !== '' && FAKE_MARKERS.test(v)) {
        problems.push(`${slot}:placeholder_value`);
      }
    }
    return { ok: problems.length === 0, mode: 'staging', problems };
  }
  for (const slot of REQUIRED_PROD_SLOTS) {
    const v = env[slot];
    if (typeof v !== 'string' || v.trim() === '') { problems.push(`${slot}:missing`); continue; }
    if (v !== v.trim() || /\s/.test(v)) problems.push(`${slot}:whitespace_in_value`);
    if (FAKE_MARKERS.test(v)) problems.push(`${slot}:placeholder_value`);
    const shape = LIVE_KEY_SHAPES[slot];
    if (shape && !shape.test(v)) problems.push(`${slot}:not_live_key`);
    // Generic secret slots still need a plausible secret shape: not a
    // short word, not all digits, not a repeated character.
    if (!shape && slot !== 'DATABASE_URL' && slot !== 'BACHS_API_URL'
      && (v.length < 8 || /^\d+$/.test(v) || /^(.)\1+$/.test(v))) {
      problems.push(`${slot}:weak_secret_shape`);
    }
  }
  if (typeof env.DATABASE_URL === 'string' && env.DATABASE_URL.trim() !== '') {
    let u = null;
    try { u = new URL(env.DATABASE_URL); } catch { problems.push('DATABASE_URL:invalid_url'); }
    if (u) {
      if (!['postgres:', 'postgresql:'].includes(u.protocol)) problems.push('DATABASE_URL:not_postgres');
      if (!u.username || !u.password) problems.push('DATABASE_URL:missing_credentials');
      if (!u.pathname || u.pathname === '/') problems.push('DATABASE_URL:missing_database');
      if (isLoopback(hostOf(u)) || hostOf(u) === '::' || hostOf(u) === '0.0.0.0') {
        problems.push('DATABASE_URL:loopback_in_production');
      }
      // Parse sslmode as a query parameter, never as a substring: it
      // must appear exactly once with a TLS-verifying value, and no
      // other parameter may override host, credentials or TLS.
      const sslmodes = u.searchParams.getAll('sslmode');
      if (sslmodes.length !== 1 || !['require', 'verify-ca', 'verify-full'].includes(sslmodes[0])) {
        problems.push('DATABASE_URL:sslmode_require_missing');
      }
      for (const key of ['host', 'hostaddr', 'port', 'user', 'password', 'dbname', 'ssl']) {
        if (u.searchParams.has(key)) problems.push(`DATABASE_URL:override_param_${key}`);
      }
    }
  }
  for (const slot of BASE_URL_SLOTS) {
    const v = env[slot];
    if (v === undefined || v === null || v === '') continue;
    if (typeof v !== 'string' || v !== v.trim()) { problems.push(`${slot}:invalid_url`); continue; }
    let u; try { u = new URL(v); } catch { problems.push(`${slot}:invalid_url`); continue; }
    if (u.protocol !== 'https:') problems.push(`${slot}:not_https`);
    if (u.username || u.password) problems.push(`${slot}:userinfo_in_base_url`);
    if (u.search || u.hash) problems.push(`${slot}:query_in_base_url`);
    if (u.port && u.port !== '443') problems.push(`${slot}:nonstandard_port`);
    const host = hostOf(u);
    if (isLoopback(host)) problems.push(`${slot}:loopback_in_production`);
    else if (isNonPublicHost(host)) problems.push(`${slot}:non_public_host`);
    const allowed = VENDOR_HOSTS[slot];
    if (allowed) {
      if (host !== allowed) problems.push(`${slot}:host_not_allowlisted`);
      if (u.pathname !== '/' && u.pathname !== '') problems.push(`${slot}:path_in_base_url`);
    }
  }
  if (flagOn(env.GOAT_ALLOW_SIMULATE) || flagOn(env.GOAT_LOCAL_DB)) {
    problems.push('simulate_or_local_db_enabled_in_production');
  }
  if (env.GOAT_ALLOW_LIVE_VENDORS !== '1') problems.push('GOAT_ALLOW_LIVE_VENDORS:not_set');
  return { ok: problems.length === 0, mode: 'production', problems };
}

export function assertEnv(env = {}) {
  const r = validateEnv(env);
  if (!r.ok) throw new Error(`env_fail_closed:${r.problems.join(',')}`);
  return r;
}

// Constant-time compare of two strings. Wrong types are rejected,
// never coerced: an array header must not join into the secret.
const eq = (a, b) => {
  if (typeof a !== 'string' || typeof b !== 'string' || a === '' || b === '') return false;
  const x = Buffer.from(a); const y = Buffer.from(b);
  return x.length === y.length && timingSafeEqual(x, y);
};
export const hmacHex = (algo, secret, raw) => createHmac(algo, secret).update(raw).digest('hex');
const rawOk = (raw) => typeof raw === 'string' || Buffer.isBuffer(raw);

// Paystack: x-paystack-signature is HMAC SHA512 hex of the raw body,
// keyed with the secret key. Bachs shape is not yet confirmed from the
// account docs, so HMAC SHA256 hex in x-bachs-signature is the assumed
// contract and Bachs stays gated until that is confirmed (see README).
export const verifyPaystackSignature = (raw, sig, secret) =>
  rawOk(raw) && typeof secret === 'string' && secret !== '' && eq(sig, hmacHex('sha512', secret, raw));
export const verifyBachsSignature = (raw, sig, secret) =>
  rawOk(raw) && typeof secret === 'string' && secret !== '' && eq(sig, hmacHex('sha256', secret, raw));

// Clerk webhooks arrive through Svix: HMAC SHA256, base64, over
// `${id}.${timestamp}.${rawBody}`, secret is whsec_ plus base64 key.
// Timestamp tolerance is the replay window.
export function verifyClerkWebhook(raw, headers = {}, secret, nowMs = Date.now()) {
  if (!headers || typeof headers !== 'object') return false;
  if (!rawOk(raw) || typeof secret !== 'string' || !secret.startsWith('whsec_')) return false;
  const id = headers['svix-id'];
  const tsHeader = headers['svix-timestamp'];
  const sigHeader = headers['svix-signature'];
  if (typeof id !== 'string' || id === '' || typeof sigHeader !== 'string' || sigHeader === '') return false;
  if (typeof tsHeader !== 'string' || !/^\d+$/.test(tsHeader)) return false;
  const ts = Number(tsHeader) * 1000;
  if (!Number.isFinite(ts) || Math.abs(nowMs - ts) > 5 * 60e3) return false;
  const key = Buffer.from(secret.slice('whsec_'.length), 'base64');
  if (key.length === 0) return false;
  const expected = createHmac('sha256', key).update(`${id}.${tsHeader}.`).update(raw).digest('base64');
  return sigHeader.split(' ').some((part) => part.startsWith('v1,') && eq(part.slice(3), expected));
}

// Telegram webhook: secret token echoed in x-telegram-bot-api-secret-token.
export const verifyTelegramWebhook = (headers = {}, secret) =>
  Boolean(headers) && typeof headers === 'object'
  && typeof secret === 'string' && secret !== '' && eq(headers['x-telegram-bot-api-secret-token'], secret);

// Webhook processor with replay guard. checkouts: Map reference ->
// {userId, tier, days, amountMinor, currency}. Grants land in grants[].
// A mismatch does not burn the event id or the reference, so a corrected
// redelivery can still succeed. A success consumes the reference for good.
export function createWebhookProcessor({ checkouts, paystackSecret, bachsSecret, now = () => Date.now(), replayTtlMs = 7 * 24 * 3600e3 } = {}) {
  const seen = new Map();
  // A granted checkout reference is consumed for good, across event
  // ids and providers, and never expires with the replay TTL: the
  // same payment must not grant twice however it is redelivered.
  const consumedReferences = new Set();
  const grants = [];
  const prune = () => { for (const [k, t] of seen) if (now() - t > replayTtlMs) seen.delete(k); };
  const validEventId = (id) => (typeof id === 'string' && id.trim() !== '')
    || (typeof id === 'number' && Number.isInteger(id) && id > 0);
  function process(provider, raw, signature) {
    const okSig = provider === 'paystack'
      ? verifyPaystackSignature(raw, signature, paystackSecret)
      : provider === 'bachs' && verifyBachsSignature(raw, signature, bachsSecret);
    if (!okSig) return { ok: false, reason: 'bad_signature', entitlementGranted: false };
    let event; try { event = JSON.parse(raw); } catch { return { ok: false, reason: 'invalid_json', entitlementGranted: false }; }
    if (!event || typeof event !== 'object' || Array.isArray(event)) {
      return { ok: false, reason: 'invalid_json', entitlementGranted: false };
    }
    const d = provider === 'paystack' ? (event.data || {}) : event;
    if (!d || typeof d !== 'object' || Array.isArray(d)) {
      return { ok: false, reason: 'invalid_json', entitlementGranted: false };
    }
    const type = provider === 'paystack' ? event.event : event.type;
    const rawId = d.id !== undefined ? d.id : event.id;
    if (!validEventId(rawId)) return { ok: false, reason: 'missing_event_id', entitlementGranted: false };
    const eventId = `${provider}:${typeof rawId}:${rawId}`;
    prune();
    if (seen.has(eventId)) return { ok: true, deduped: true, entitlementGranted: false, grants: grants.length };
    if (type !== 'charge.success' || d.status !== 'success') return { ok: false, reason: 'not_a_successful_charge', entitlementGranted: false };
    if (typeof d.reference !== 'string' || d.reference === '') {
      return { ok: false, reason: 'unknown_reference', entitlementGranted: false };
    }
    const checkout = checkouts.get(d.reference);
    if (!checkout) return { ok: false, reason: 'unknown_reference', entitlementGranted: false };
    const amountMinor = provider === 'paystack' ? d.amount : d.amount_minor;
    if (amountMinor !== checkout.amountMinor || d.currency !== checkout.currency) {
      return { ok: false, reason: 'amount_or_currency_mismatch', entitlementGranted: false };
    }
    if (consumedReferences.has(d.reference)) {
      return { ok: true, deduped: true, entitlementGranted: false, grants: grants.length };
    }
    consumedReferences.add(d.reference);
    seen.set(eventId, now());
    const grant = { userId: checkout.userId, tier: checkout.tier, provider, reference: d.reference, grantedAt: now(), expiresAt: now() + checkout.days * 24 * 3600e3, source: 'webhook' };
    grants.push(grant);
    return { ok: true, entitlementGranted: true, entitlement: grant };
  }
  return { process, grants, entitlementFor: (userId) => grants.filter((g) => g.userId === userId && now() < g.expiresAt).at(-1) || null };
}

// Vendor clients. Base URLs default to the real hosts; tests override
// them to the loopback stub. The guard below is the no-real-calls lock.
export function createClients({ env = {}, fetchImpl = globalThis.fetch } = {}) {
  const base = (slot, fallback) => String(env[slot] || fallback).replace(/\/+$/, '');
  const configuredHost = (slot) => {
    try { return hostOf(new URL(env[slot])); } catch { return null; }
  };
  // allowedHosts names the only non-loopback hosts this client may
  // talk to, so a poisoned base URL cannot collect a bearer secret
  // even if validateEnv was skipped. Redirects are never followed:
  // a loopback stub must not bounce a call to a live host.
  async function call(url, { method = 'POST', headers = {}, body, allowedHosts = [] } = {}) {
    const u = new URL(url);
    const host = hostOf(u);
    if (u.username || u.password) throw new Error(`live_vendor_call_blocked:${host}`);
    if (!isLoopback(host)) {
      const allowed = allowedHosts.some((h) => h && (host === h || (h.startsWith('*.') && host.endsWith(h.slice(1)))));
      if (env.GOAT_ALLOW_LIVE_VENDORS !== '1' || !allowed) {
        throw new Error(`live_vendor_call_blocked:${host}`);
      }
    }
    const res = await fetchImpl(url, { method, redirect: 'manual', headers: { 'content-type': 'application/json', ...headers }, body: body === undefined ? undefined : JSON.stringify(body) });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(`vendor_http_${res.status}`);
    return data;
  }
  const clerkHosts = [VENDOR_HOSTS.CLERK_API_URL];
  const paystackHosts = [VENDOR_HOSTS.PAYSTACK_API_URL];
  return {
    clerk: {
      verifySession: (sessionId) => call(`${base('CLERK_API_URL', 'https://api.clerk.com')}/v1/sessions/${encodeURIComponent(sessionId)}`, { method: 'GET', allowedHosts: clerkHosts, headers: { authorization: `Bearer ${env.CLERK_SECRET_KEY}` } }),
      revokeSession: (sessionId) => call(`${base('CLERK_API_URL', 'https://api.clerk.com')}/v1/sessions/${encodeURIComponent(sessionId)}/revoke`, { allowedHosts: clerkHosts, headers: { authorization: `Bearer ${env.CLERK_SECRET_KEY}` } }),
    },
    neon: {
      // SQL over HTTP, parameterised only: $1..$n placeholders must match
      // params, and stacked statements are refused before any call.
      async query(query, params = []) {
        if (/;\s*\S/.test(query.trim().replace(/;$/, ''))) throw new Error('neon_multi_statement_refused');
        const placeholders = new Set([...query.matchAll(/\$(\d+)/g)].map((m) => Number(m[1])));
        if (placeholders.size !== params.length || [...placeholders].some((n) => n < 1 || n > params.length)) throw new Error('neon_param_mismatch');
        const url = env.NEON_SQL_URL || `https://${new URL(env.DATABASE_URL).host}/sql`;
        const data = await call(url, { allowedHosts: ['*.neon.tech'], headers: { 'Neon-Connection-String': env.DATABASE_URL }, body: { query, params } });
        return data.rows || [];
      },
    },
    paystack: {
      initialize: ({ email, amountMinor, reference, callbackUrl }) => call(`${base('PAYSTACK_API_URL', 'https://api.paystack.co')}/transaction/initialize`, { allowedHosts: paystackHosts, headers: { authorization: `Bearer ${env.PAYSTACK_SECRET_KEY}` }, body: { email, amount: amountMinor, reference, callback_url: callbackUrl, currency: 'NGN' } }),
      verify: (reference) => call(`${base('PAYSTACK_API_URL', 'https://api.paystack.co')}/transaction/verify/${encodeURIComponent(reference)}`, { method: 'GET', allowedHosts: paystackHosts, headers: { authorization: `Bearer ${env.PAYSTACK_SECRET_KEY}` } }),
    },
    bachs: {
      // Bachs host is account-specific and unconfirmed, so the only
      // non-loopback host allowed is the configured one itself, which
      // validateEnv has already checked as https and public.
      checkout: ({ email, amountMinor, reference }) => call(`${base('BACHS_API_URL', '')}/checkouts`, { allowedHosts: [configuredHost('BACHS_API_URL')], headers: { authorization: `Bearer ${env.BACHS_API_KEY}` }, body: { email, amount_minor: amountMinor, reference } }),
    },
    ai: {
      // Billing before AI: only a paid-tier entitlement object that
      // has not expired, with the tier delay actually ready, may
      // reach a vendor. Anything shapeless makes zero vendor calls.
      async chat({ prompt, entitlement, delayReady = true } = {}) {
        if (!paidEntitlement(entitlement)) return { ok: false, mode: 'not-called', reason: 'billing_not_verified', reply: null };
        if (delayReady !== true) return { ok: false, mode: 'not-called', reason: 'tier_delay_pending', reply: null };
        if (typeof prompt !== 'string' || prompt.trim() === '') return { ok: false, mode: 'not-called', reason: 'invalid_prompt', reply: null };
        try {
          const model = resolveGeminiChatModel(env);
          const data = await call(`${base('GEMINI_API_URL', 'https://generativelanguage.googleapis.com')}/v1beta/models/${model}:generateContent`, { allowedHosts: [VENDOR_HOSTS.GEMINI_API_URL], headers: { 'x-goog-api-key': env.GEMINI_API_KEY }, body: { contents: [{ parts: [{ text: prompt }] }], ...(geminiChatGenerationConfig(model) ? { generationConfig: geminiChatGenerationConfig(model) } : {}) } });
          const reply = data.candidates?.[0]?.content?.parts?.map((p) => p.text).join('') || null;
          if (!reply) throw new Error('gemini_empty_reply');
          return { ok: true, mode: 'vendor', provider: 'gemini', model, thinkingLevel: geminiChatThinkingLevel(model), fallback: false, reply };
        } catch (e) {
          if (!env.DEEPSEEK_API_KEY) throw e;
          if (String(e.message || '').startsWith('live_vendor_call_blocked')) throw e;
          const data = await call(`${base('DEEPSEEK_API_URL', 'https://api.deepseek.com')}/chat/completions`, { allowedHosts: [VENDOR_HOSTS.DEEPSEEK_API_URL], headers: { authorization: `Bearer ${env.DEEPSEEK_API_KEY}` }, body: { model: env.DEEPSEEK_MODEL || 'deepseek-chat', messages: [{ role: 'user', content: stripPersonalData(prompt) }] } });
          return { ok: true, mode: 'vendor', provider: 'deepseek', reply: data.choices?.[0]?.message?.content || null };
        }
      },
    },
    telegram: {
      sendMessage: (chatId, text) => call(`${base('TELEGRAM_API_URL', 'https://api.telegram.org')}/bot${env.TELEGRAM_BOT_TOKEN}/sendMessage`, { allowedHosts: [VENDOR_HOSTS.TELEGRAM_API_URL], body: { chat_id: chatId, text } }),
      getMe: () => call(`${base('TELEGRAM_API_URL', 'https://api.telegram.org')}/bot${env.TELEGRAM_BOT_TOKEN}/getMe`, { method: 'GET', allowedHosts: [VENDOR_HOSTS.TELEGRAM_API_URL] }),
    },
  };
}

const PAID_TIERS = Object.freeze(['jjc', 'obong-owo', 'odogwu']);
function paidEntitlement(entitlement) {
  if (!entitlement || typeof entitlement !== 'object' || Array.isArray(entitlement)) return false;
  if (!PAID_TIERS.includes(entitlement.tier)) return false;
  if (entitlement.ok === false || entitlement.entitled === false) return false;
  if (entitlement.status !== undefined && entitlement.status !== 'active') return false;
  for (const field of ['expiresAt', 'expires_at', 'expire_at', 'expiry']) {
    const v = entitlement[field];
    if (v === undefined) continue;
    const ms = typeof v === 'number' ? v : typeof v === 'string' ? Date.parse(v) : NaN;
    if (!Number.isFinite(ms) || Date.now() >= ms) return false;
  }
  if (entitlement.exp !== undefined) {
    const exp = entitlement.exp;
    if (typeof exp !== 'number' || !Number.isFinite(exp) || Date.now() >= exp * 1000) return false;
  }
  return true;
}

// Telegram parity: one entitlement snapshot serves web and Telegram.
// Link tokens are single use, hashed at rest, and expire.
export function createTelegramLink({ now = () => Date.now(), ttlMs = 15 * 60e3 } = {}) {
  const tokens = new Map();
  const hash = (t) => createHash('sha256').update(t).digest('hex');
  return {
    issue(userId) {
      const token = randomBytes(24).toString('hex');
      tokens.set(hash(token), { userId, expiresAt: now() + ttlMs, used: false });
      return { token, deepLink: `https://t.me/GOAT_AI_bot?start=${token}`, expiresAt: now() + ttlMs };
    },
    redeem(token, telegramChatId) {
      const row = tokens.get(hash(token || ''));
      if (!row || row.used || now() >= row.expiresAt) return { ok: false, reason: 'link_invalid_or_expired' };
      row.used = true;
      return { ok: true, userId: row.userId, telegramChatId, linkedAt: now() };
    },
  };
}

export const paritySnapshot = ({ userId, entitlement, quotaLeft }) => ({
  userId,
  tier: entitlement ? entitlement.tier : 'free-trial',
  entitled: Boolean(entitlement),
  expiresAt: entitlement ? entitlement.expiresAt : null,
  quotaLeft,
  doors: ['web', 'telegram'],
  confirmCards: true,
});
