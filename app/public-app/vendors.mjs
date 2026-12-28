// Vendor wiring for GOAT AI beta. Accounts exist; keys arrive through
// env / Secure Vault at deploy, never in code, chat or logs. Every
// adapter has the same shape in both modes: configured calls the vendor
// API, unconfigured records a local placeholder and makes no network
// call. Tests inject fetchImpl, so no test touches the network.
// Decisions honoured: Gemini free Nigeria primary, DeepSeek fallback
// with no personal data, Paystack hosted checkout, Bachs stablecoin,
// Clerk auth, Neon database, Resend, Upstash, Sentry, R2, Umami.
import { execFile } from 'node:child_process';
import { createHash, createHmac } from 'node:crypto';
import { vendorStatus, validateVendorEnv, isProductionEnv } from './local-services.mjs';

export { validateVendorEnv };
import { createClerkSessionVerifier } from '../auth/src/clerk-session.js';
import {
  geminiChatGenerationConfig,
  geminiChatThinkingLevel, geminiFallbackEligible, geminiReceipt,
  normalizeGeminiUsage, resolveGeminiChatModel, resolveGeminiFallbackModel,
} from '../llm-adapters/src/gemini-models.js';

// User-chat model (Peter, 19 Dec 2026): Helium at medium thinking,
// resolved in llm-adapters/src/gemini-models.js. GEMINI_CHAT_MODEL
// overrides chat only. GEMINI_MODEL belongs to live scores and must
// never move chat. Flash-Lite answers only as a labelled fallback
// on 429, 503 or timeout, and the receipt names the actual model.

// Secure Vault helper route (local testing): GEMINI_HELPER_PATH points
// at a helper script that holds no key itself. The credential stays in
// the vault and reaches the vendor host through the connector
// surrogate, so this process never sees a raw key. Contract: the
// helper is run as `python3 <helper> chat <model> <prompt>` (prompt is
// user text, not a secret) and prints one JSON line,
// {status, model, text, error}, exiting non-zero on a non-200 status.
function runHelper(helperPath, args, timeoutMs) {
  return new Promise((resolve) => {
    execFile('python3', [helperPath, ...args],
      { timeout: timeoutMs, maxBuffer: 1024 * 1024 },
      (err, stdout) => {
        let data = null;
        try { data = JSON.parse(String(stdout).trim().split('\n').at(-1)); } catch { /* handled below */ }
        if (data && typeof data.status === 'number') return resolve(data);
        resolve({ status: null, text: '', error: err?.code === 'ENOENT' ? 'helper_not_found' : 'helper_unavailable' });
      });
  });
}

const helperErrorText = (error) => {
  const message = typeof error === 'string' ? error : error?.message;
  // Vendor error text only: keep it readable (for example "API key
  // not valid") while removing anything key-shaped, just in case.
  return String(message || 'gemini vendor error')
    .replace(/\bAIza[A-Za-z0-9_-]{10,}/g, '[redacted]')
    .replace(/\bBearer\s+[A-Za-z0-9._~+/-]+=*/g, '[redacted]')
    .slice(0, 300);
};

// Personal data must never reach the DeepSeek fallback. Structured
// identifiers (emails in plain or obfuscated form, phone, national
// id, bank and card numbers, credential shapes) are redacted in
// place. Free-text personal data (a name given in an introduction, a
// birth date, a home address, a stated password) cannot be stripped
// reliably word by word, so if any residual risk pattern survives
// the targeted pass the whole text fails closed to '[redacted]'
// rather than leaking the parts a regex did not recognise.
const RESIDUAL_RISK = new RegExp([
  String.raw`\b(password|passcode|passwd|pwd|api[ -]?key|access token|auth token)\b`,
  String.raw`\b(my name is|call me|i am|i'm|this is)\s+[A-Z][a-z]+`,
  String.raw`\b(name|email|phone|address|dob|date of birth)\s*(is|:|=)`,
  String.raw`\b(born|date of birth|dob|birthday)\b`,
  String.raw`\b(live at|lives at|live in|lives in|based in|located in|reside|resides|home address|my address|i am from|i'm from)\b`,
  String.raw`\b\d{1,5}\s+[A-Z][A-Za-z]+(?:\s+[A-Z][A-Za-z]+)*\s+(street|avenue|road|close|crescent|lane|drive|boulevard|way|st|ave|rd)\b`,
  String.raw`\b(mr|mrs|miss|ms|dr)\.?\s+[A-Z][a-z]+\s+[A-Z][a-z]+`,
  String.raw`\b(passport|nin|bvn|national id|driver'?s licen[cs]e|account number|bank account|card number|cvv|sort code)\b[^.]{0,24}[A-Za-z0-9]{3,}`,
].join('|'), 'i');

export function stripPersonalData(text = '') {
  const stripped = String(text)
    // Credential assignments and bearer tokens.
    .replace(/\b(password|passcode|passwd|pwd|pin|otp|secret|api[ -]?key|token)\b\s*(?:is|:|=)\s*\S+/gi, '[redacted]')
    .replace(/\bBearer\s+[A-Za-z0-9._~+/-]+=*/g, '[redacted]')
    // Known key shapes.
    .replace(/\b(?:sk|pk)_(?:live|test)_[A-Za-z0-9_-]+/g, '[redacted]')
    .replace(/\bwhsec_[A-Za-z0-9+/=_-]+/g, '[redacted]')
    .replace(/\bAIza[A-Za-z0-9_-]{10,}/g, '[redacted]')
    // Obfuscated then plain email addresses.
    .replace(/[A-Za-z0-9._%+-]+\s*(?:@|\[at\]|\(at\)|\{at\}|\bat\b)\s*[A-Za-z0-9-]+(?:\s*(?:\.|\[dot\]|\(dot\)|\bdot\b)\s*[A-Za-z]{2,})+/gi, '[redacted]')
    .replace(/[^\s@]+@[^\s@]+/g, '[redacted]')
    // IBAN and crypto wallet shapes.
    .replace(/\b[A-Z]{2}\d{2}(?:\s?[A-Z0-9]{4}){3,7}(?:\s?[A-Z0-9]{1,4})?\b/g, '[redacted]')
    .replace(/\b0x[0-9a-fA-F]{40}\b/g, '[redacted]')
    .replace(/\bbc1[ac-hj-np-z02-9]{25,60}\b/gi, '[redacted]')
    // Passport-style alphanumeric ids.
    .replace(/\b[A-Z]{1,2}\d{7,9}\b/g, '[redacted]')
    // Dotted digit groups (card or phone written with dots). Decimal
    // odds such as 1.85 have short groups and survive.
    .replace(/\b\d{3,}(?:\.\d{3,})+\b/g, (m) => (m.replace(/\D/g, '').length >= 9 ? '[redacted]' : m))
    // Any long digit run, however grouped with spaces, dashes or
    // parentheses: Nigerian and international phones, NIN, BVN,
    // bank account and card numbers. Short runs (scores, odds
    // counts, years, fixture dates) survive.
    .replace(/\+?\d(?:[\s().-]*\d)+/g, (m) => (m.replace(/\D/g, '').length >= 9 ? '[redacted]' : m))
    .replace(/\b\d{9,}\b/g, '[redacted]')
    .replace(/^\s*[A-Z][a-z]+(?:\s+[A-Z][a-z]+)+\s+here\b,?/gm, '[redacted]');
  return RESIDUAL_RISK.test(stripped) ? '[redacted]' : stripped;
}

// The database client is injected by a composition root outside
// public-app (created in app/db). The web layer imports no db module
// and owns no database adapter; without an injected client the
// database stays a local placeholder and makes no network call, even
// when DATABASE_URL is set.
// Every vendor call is time bounded. A hung vendor must fail
// closed in seconds, never hold a request, a checkout or the
// graceful drain open. Budgets: 10s default, 5s for the rate
// limiter and error capture on the request path, 15s for object
// storage, 60s for model generation (the helper route allows
// 70s). vendorTimeoutMs replaces every budget; it is the test
// seam, production passes nothing.
const VENDOR_TIMEOUT_MS = { default: 10000, cache: 5000, errors: 5000, storage: 15000, ai: 60000 };

export function createVendorClients({ env = process.env, fetchImpl = globalThis.fetch, database, vendorTimeoutMs } = {}) {
  const budget = (kind) => (Number.isFinite(vendorTimeoutMs) && vendorTimeoutMs > 0
    ? vendorTimeoutMs : VENDOR_TIMEOUT_MS[kind] ?? VENDOR_TIMEOUT_MS.default);
  const outbox = { emails: [], events: [], errors: [], objects: [], ai: [] };
  const call = async (url, { method = 'POST', headers = {}, body, timeoutKind = 'default' } = {}) => {
    const res = await fetchImpl(url, { method, headers: { 'content-type': 'application/json', ...headers }, body: body === undefined ? undefined : JSON.stringify(body), signal: AbortSignal.timeout(budget(timeoutKind)) });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(`vendor_http_${res.status}`);
    return data;
  };
  const placeholder = (kind, detail) => ({ ok: true, mode: 'local-placeholder', kind, ...detail });
  // Cache allowed true is a security decision, so an unconfigured
  // cache allows traffic only in an explicit local mode named in
  // config, GOAT_ENV set to local. Absence of config, or absence of
  // a production flag on a deployed box, must never read as success.
  const explicitLocal = env.GOAT_ENV === 'local';
  const cacheUnconfigured = (remaining) => (explicitLocal
    ? placeholder('upstash', { allowed: true, remaining })
    : { ok: false, mode: 'vendor-error', vendor: 'cache',
      reason: 'vendor_not_configured', allowed: false, remaining: 0 });
  // Lane 4543, from lane 4466 gaps 4 and 5. Increment, limit check
  // and expiry run as one Lua script, so they land atomically on
  // the server. The old pipeline ran in order but was not a
  // transaction: a failed expire left a counter with no expiry, and
  // over-limit rollback was a second call a crash could strand,
  // charging the user for a denied request. The script reply is
  // still checked whole and fails closed on any other shape.
  const RATE_LIMIT_SCRIPT = "local c = redis.call('INCR', KEYS[1]) "
    + "if c == 1 then redis.call('EXPIRE', KEYS[1], ARGV[1]) end return c";
  const CHARGE_QUOTA_SCRIPT = "local cur = tonumber(redis.call('GET', KEYS[1]) or '0') "
    + "if cur + tonumber(ARGV[1]) > tonumber(ARGV[2]) then return {0, cur} end "
    + "local c = redis.call('INCRBY', KEYS[1], ARGV[1]) "
    + "if c == tonumber(ARGV[1]) then redis.call('EXPIRE', KEYS[1], ARGV[3]) end "
    + "return {1, c}";
  const cacheScript = async (base, headers, script, keys, args) => {
    const data = await call(base, { headers, timeoutKind: 'cache',
      body: ['EVAL', script, String(keys.length), ...keys, ...args.map(String)] });
    if (!data || typeof data !== 'object' || 'error' in data || !('result' in data))
      throw new Error('upstash_bad_reply');
    return data.result;
  };
  const cacheRateCount = (result) => {
    if (!Number.isSafeInteger(result) || result < 1)
      throw new Error('upstash_bad_reply');
    return result;
  };
  const cacheCharge = (result, amount, limit) => {
    const bad = () => { throw new Error('upstash_bad_reply'); };
    if (!Array.isArray(result) || result.length !== 2) bad();
    const [allowed, count] = result;
    if ((allowed !== 0 && allowed !== 1)
      || !Number.isSafeInteger(count) || count < 0 || count > limit
      || (allowed === 1 && count < amount)
      || (allowed === 0 && count + amount <= limit)) bad();
    return { allowed: allowed === 1, count };
  };
  // Lane 4560, from lane 4554 slice A. Every identity dimension is
  // checked and spent in one Lua script: all counts and expiries
  // are read first, a denied request spends nothing on any key,
  // and an allowed request increments every key once. Expiry is
  // set only for a fresh counter or one that lost its expiry, so
  // an existing window is never extended. Calling the single-key
  // limiter once per identity would spend sibling buckets on a
  // denied request, which breaks the local limiter contract.
  const RATE_LIMIT_ALL_SCRIPT = "local limit = tonumber(ARGV[1]) "
    + "local window = tonumber(ARGV[2]) local counts = {} local ttls = {} "
    + "local retry = 0 local denied = 0 "
    + "for i = 1, #KEYS do local c = tonumber(redis.call('GET', KEYS[i]) or '0') "
    + "counts[i] = c local ttl = redis.call('PTTL', KEYS[i]) ttls[i] = ttl "
    + "if c >= limit then denied = 1 local r = ttl "
    + "if r < 0 then r = window * 1000 end "
    + "if r > retry then retry = r end end end "
    + "if denied == 1 then return {0, 0, math.ceil(retry / 1000), retry} end "
    + "local remaining = limit local reset = window * 1000 "
    + "for i = 1, #KEYS do local c = redis.call('INCR', KEYS[i]) "
    + "if c == 1 or ttls[i] == -1 then redis.call('EXPIRE', KEYS[i], window) "
    + "ttls[i] = window * 1000 end "
    + "local rem = limit - c if rem < remaining then remaining = rem end "
    + "local ttl = ttls[i] if ttl < 0 then ttl = window * 1000 end "
    + "if ttl < reset then reset = ttl end end "
    + "return {1, remaining, 0, reset}";
  // The script reply is checked whole: exact shape, safe integers,
  // and values that agree with each other. Anything else fails
  // closed as a vendor error, never allowed.
  const cacheRateAll = (result, limit, windowMs) => {
    const bad = () => { throw new Error('upstash_bad_reply'); };
    if (!Array.isArray(result) || result.length !== 4) bad();
    const [allowed, remaining, retryAfterSec, resetMs] = result;
    if ((allowed !== 0 && allowed !== 1)
      || !Number.isSafeInteger(remaining) || remaining < 0
      || !Number.isSafeInteger(retryAfterSec) || retryAfterSec < 0
      || !Number.isSafeInteger(resetMs) || resetMs < 1) bad();
    if (allowed === 1 && (remaining > limit - 1 || retryAfterSec !== 0
      || resetMs > windowMs)) bad();
    if (allowed === 0 && (remaining !== 0 || retryAfterSec < 1
      || retryAfterSec !== Math.ceil(resetMs / 1000))) bad();
    return { allowed: allowed === 1, remaining, retryAfterSec, resetMs };
  };
  const production = isProductionEnv(env);
  const validation = validateVendorEnv(env);
  // Fail closed: partial or malformed config never falls back to a
  // placeholder that looks like success, and production never runs
  // on a placeholder at all. Zero network on every gated path.
  const gate = (vendor, detail = {}, { allowPartial = false } = {}) => {
    const issue = validation.issues.find((i) => i.vendor === vendor
      && i.code !== 'vendor_not_configured' && i.code !== 'gemini_primary_missing'
      && !(allowPartial && i.code === 'partial_configuration'));
    if (issue) return { ok: false, mode: 'vendor-error', vendor, reason: issue.code,
      ...(issue.missing ? { missing: issue.missing } : {}), ...detail };
    if (production && !vendorStatus(env)[vendor]?.configured)
      return { ok: false, mode: 'vendor-error', vendor, reason: 'vendor_not_configured', ...detail };
    return null;
  };
  const invalid = (vendor, detail = {}) =>
    ({ ok: false, mode: 'vendor-error', vendor, reason: 'invalid_input', ...detail });
  // A vendor network failure is a vendor-error shape, never a throw:
  // callers branch on ok, and error text can carry key-shaped values.
  const attempt = async (vendor, detail, fn) => {
    try { return await fn(); }
    catch { return { ok: false, mode: 'vendor-error', vendor, reason: 'vendor_unavailable', ...detail }; }
  };
  // One verifier for the client lifetime, so its JWKS cache holds.
  // A fresh verifier per call fetched JWKS on every verification.
  const clerkVerifier = createClerkSessionVerifier({ env, fetchImpl });

  return {
    outbox,
    status: () => vendorStatus(env),
    validation: () => validation,

    auth: {
      // JWT path: RS256 against Clerk JWKS, roles and admin MFA gate in
      // app/auth. Unconfigured fails closed with zero network.
      async clerkVerifyJwt(token) {
        return clerkVerifier.verify(token);
      },
      async clerkVerifySession(sessionId) {
        const gated = gate('auth', { verified: false }, { allowPartial: true }); if (gated) return gated;
        if (!sessionId) return invalid('auth', { verified: false });
        if (production && !env.CLERK_SECRET_KEY)
          return { ok: false, mode: 'vendor-error', vendor: 'auth', reason: 'vendor_not_configured', verified: false };
        if (!env.CLERK_SECRET_KEY) return { ok: false, mode: 'local-placeholder', kind: 'clerk', sessionId, verified: false, reason: 'vendor_not_configured' };
        return attempt('auth', { verified: false }, async () => {
          const data = await call(`https://api.clerk.com/v1/sessions/${encodeURIComponent(sessionId)}`, {
            method: 'GET', headers: { authorization: `Bearer ${env.CLERK_SECRET_KEY}` },
          });
          return { ok: true, mode: 'vendor', session: data };
        });
      },
    },

    database: database || {
      async neonRlsQuery() { return gate('database', { rows: [] })
        || { ok: false, mode: 'local-placeholder', kind: 'neon', rows: [], reason: 'database_client_not_injected' }; },
      async neonQuery() { return gate('database', { rows: [] })
        || { ok: false, mode: 'local-placeholder', kind: 'neon', rows: [], reason: 'database_client_not_injected' }; },
    },

    payments: {
      async paystackInitialize({ email, amountMinor, reference, callbackUrl } = {}) {
        const gated = gate('payments', { reference }); if (gated) return gated;
        if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email || '')
          || !Number.isSafeInteger(amountMinor) || amountMinor <= 0 || !reference)
          return invalid('payments', { reference });
        if (env.PAYSTACK_HELPER_PATH) {
          const data = await runHelper(env.PAYSTACK_HELPER_PATH, ['init', email, String(amountMinor), reference], 60000);
          if (data.status === 200 && data.authorization_url) return { ok: true, mode: 'vendor-test', authorizationUrl: data.authorization_url, reference };
          return { ok: false, mode: 'vendor-error', status: data.status, error: data.message || data.error || 'paystack_init_failed', reference };
        }
        if (!env.PAYSTACK_SECRET_KEY) return placeholder('paystack', { reference, authorizationUrl: `/pay/placeholder?reference=${reference}` });
        if (env.PAYSTACK_SECRET_KEY.startsWith('sk_live_')) return { ok: false, mode: 'vendor', reason: 'live_money_gated', reference };
        return attempt('payments', { reference }, async () => {
          const data = await call('https://api.paystack.co/transaction/initialize', {
            headers: { authorization: `Bearer ${env.PAYSTACK_SECRET_KEY}` },
            body: { email, amount: amountMinor, reference, callback_url: callbackUrl, currency: 'NGN' },
          });
          return { ok: true, mode: 'vendor', authorizationUrl: data.data?.authorization_url, reference };
        });
      },
      async paystackVerify(reference) {
        const gated = gate('payments', { reference, verified: false }); if (gated) return gated;
        if (!reference) return invalid('payments', { verified: false });
        if (env.PAYSTACK_HELPER_PATH) {
          const data = await runHelper(env.PAYSTACK_HELPER_PATH, ['verify', reference], 60000);
          return { ok: data.status === 200 && data.data_status === 'success', mode: 'vendor-test', status: data.data_status, amountMinor: data.amount, currency: data.currency, reference: data.reference };
        }
        if (!env.PAYSTACK_SECRET_KEY) return placeholder('paystack', { reference, verified: false });
        return attempt('payments', { reference, verified: false }, async () => {
          const data = await call(`https://api.paystack.co/transaction/verify/${encodeURIComponent(reference)}`, {
            method: 'GET', headers: { authorization: `Bearer ${env.PAYSTACK_SECRET_KEY}` },
          });
          return { ok: data.data?.status === 'success', mode: 'vendor', status: data.data?.status,
            amountMinor: data.data?.amount, currency: data.data?.currency, reference: data.data?.reference };
        });
      },
      // Bachs hosted checkout shape; live endpoint confirmed at deploy
      // with the account docs, placeholder until then even if key set
      // is avoided: configured mode posts to BACHS_API_URL when given.
      async bachsCheckout({ email, amountMinor, reference } = {}) {
        const gated = gate('bachs', { reference })
          || (production && (!env.BACHS_API_KEY || !env.BACHS_API_URL)
            ? { ok: false, mode: 'vendor-error', vendor: 'bachs', reason: 'vendor_not_configured', reference } : null);
        if (gated) return gated;
        if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email || '')
          || !Number.isSafeInteger(amountMinor) || amountMinor <= 0 || !reference)
          return invalid('bachs', { reference });
        if (!env.BACHS_API_KEY || !env.BACHS_API_URL) return placeholder('bachs', { reference, reason: 'bachs_terms_and_test_key_pending', checkoutUrl: `/pay/placeholder?reference=${reference}` });
        return attempt('bachs', { reference }, async () => {
          const data = await call(`${env.BACHS_API_URL.replace(/\/$/, '')}/checkouts`, {
            headers: { authorization: `Bearer ${env.BACHS_API_KEY}` },
            body: { email, amount_minor: amountMinor, reference },
          });
          return { ok: true, mode: 'vendor', checkoutUrl: data.checkout_url || data.url, reference };
        });
      },
    },

    email: {
      async send({ to, subject, text, from = env.RESEND_FROM, idempotencyKey } = {}) {
        const gated = gate('email', { queued: false }); if (gated) return gated;
        if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(to || '') || !subject || !text)
          return invalid('email', { queued: false });
        if (!env.RESEND_API_KEY) { outbox.emails.push({ to, subject, text }); return placeholder('resend', { queued: true }); }
        if (!from || /example\.invalid/i.test(from))
          return { ok: false, mode: 'vendor-error', vendor: 'email', reason: 'partial_configuration', missing: ['RESEND_FROM'], queued: false };
        return attempt('email', { queued: false }, async () => {
          const data = await call('https://api.resend.com/emails', {
            headers: { authorization: `Bearer ${env.RESEND_API_KEY}`,
              ...(idempotencyKey ? { 'Idempotency-Key': idempotencyKey } : {}) },
            body: { from, to, subject, text },
          });
          return { ok: true, mode: 'vendor', id: data.id };
        });
      },
      // Receipt email: VAT breakdown on its face, idempotency key from
      // the receipt number so a retry never sends a second copy.
      async sendReceipt({ to, receipt } = {}) {
        if (!receipt?.ok || !receipt.number) return invalid('email', { queued: false });
        const naira = (minor) => `NGN ${(minor / 100).toFixed(2)}`;
        const text = [
          receipt.label,
          `Receipt ${receipt.number}`,
          `Plan: ${receipt.tier || '-'} (${receipt.days || '-'} days)`,
          `Reference: ${receipt.reference || '-'}`,
          `Net: ${naira(receipt.netMinor)}`,
          `VAT (${receipt.vatRatePercent}%): ${naira(receipt.vatMinor)}`,
          `Total: ${naira(receipt.grossMinor)}`,
        ].join('\n');
        return this.send({ to, subject: `Your Defter receipt ${receipt.number}`, text,
          idempotencyKey: `receipt:${receipt.number}` });
      },
    },

    cache: {
      async rateLimit({ key, limit = 60, windowSec = 60 } = {}) {
        const gated = gate('cache', { allowed: false, remaining: 0 }); if (gated) return gated;
        if (!key || !Number.isSafeInteger(limit) || limit <= 0
          || !Number.isSafeInteger(windowSec) || windowSec <= 0)
          return invalid('cache', { allowed: false, remaining: 0 });
        if (!env.UPSTASH_REDIS_REST_URL || !env.UPSTASH_REDIS_REST_TOKEN)
          return cacheUnconfigured(limit);
        const base = env.UPSTASH_REDIS_REST_URL.replace(/\/$/, '');
        const headers = { authorization: `Bearer ${env.UPSTASH_REDIS_REST_TOKEN}` };
        try {
          const count = cacheRateCount(
            await cacheScript(base, headers, RATE_LIMIT_SCRIPT, [key], [windowSec]));
          return { ok: true, mode: 'vendor', allowed: count <= limit, remaining: Math.max(0, limit - count) };
        } catch {
          // A rate limiter that cannot count must not wave traffic through.
          return { ok: false, mode: 'vendor-error', vendor: 'cache', reason: 'vendor_unavailable', allowed: false, remaining: 0 };
        }
      },
      // Multi-key rate limit for the request gate: address,
      // account and API key dimensions spent as one step, with
      // the local limiter reply shape so headers and the 429
      // body stay unchanged when slice B wires this in. Keys
      // arrive already hashed by the caller, never raw
      // identities. The window must divide into whole seconds:
      // rounding a policy window would silently change it, so a
      // non-divisible window refuses by name with zero network.
      async rateLimitAll({ keys, limit, windowMs } = {}) {
        const deniedShape = (reason, retryAfterSec, resetAt) => ({
          ok: false, mode: 'vendor-error', vendor: 'cache', reason,
          allowed: false, limit: Number.isSafeInteger(limit) && limit > 0 ? limit : 0,
          remaining: 0, retryAfterSec, resetAt });
        const gated = gate('cache', { allowed: false, remaining: 0,
          limit: Number.isSafeInteger(limit) && limit > 0 ? limit : 0,
          retryAfterSec: 60, resetAt: Date.now() + 60000 });
        if (gated) return gated;
        if (!Array.isArray(keys) || keys.length === 0 || keys.length > 16
          || keys.some((k) => typeof k !== 'string' || k.length === 0)
          || !Number.isSafeInteger(limit) || limit <= 0
          || !Number.isSafeInteger(windowMs) || windowMs <= 0)
          return deniedShape('invalid_input', 60, Date.now() + 60000);
        if (windowMs % 1000 !== 0)
          return deniedShape('window_not_whole_seconds',
            Math.ceil(windowMs / 1000), Date.now() + windowMs);
        const uniqueKeys = [...new Set(keys)];
        if (!env.UPSTASH_REDIS_REST_URL || !env.UPSTASH_REDIS_REST_TOKEN) {
          if (explicitLocal)
            return { ...placeholder('upstash', { allowed: true, limit,
              remaining: limit - 1, retryAfterSec: 0,
              resetAt: Date.now() + windowMs }) };
          return deniedShape('vendor_not_configured',
            windowMs / 1000, Date.now() + windowMs);
        }
        const base = env.UPSTASH_REDIS_REST_URL.replace(/\/$/, '');
        const headers = { authorization: `Bearer ${env.UPSTASH_REDIS_REST_TOKEN}` };
        try {
          const verdict = cacheRateAll(
            await cacheScript(base, headers, RATE_LIMIT_ALL_SCRIPT,
              uniqueKeys, [limit, windowMs / 1000]), limit, windowMs);
          return { ok: true, mode: 'vendor', allowed: verdict.allowed,
            limit, remaining: verdict.remaining,
            retryAfterSec: verdict.retryAfterSec,
            resetAt: Date.now() + verdict.resetMs };
        } catch {
          // A rate limiter that cannot count must not wave traffic through.
          return deniedShape('vendor_unavailable', 60, Date.now() + 60000);
        }
      },
      // Tier quota charge: one atomic script checks the limit,
      // charges and sets expiry together, so an over-limit charge
      // never increments and no rollback call can be stranded.
      // Same fail-closed rule as rateLimit, for query and
      // conversion quotas.
      async chargeQuota({ key, amount = 1, limit, windowSec = 86400 } = {}) {
        const gated = gate('cache', { allowed: false, remaining: 0 }); if (gated) return gated;
        if (!key || !Number.isSafeInteger(amount) || amount <= 0
          || !Number.isSafeInteger(limit) || limit <= 0
          || !Number.isSafeInteger(windowSec) || windowSec <= 0)
          return invalid('cache', { allowed: false, remaining: 0 });
        if (!env.UPSTASH_REDIS_REST_URL || !env.UPSTASH_REDIS_REST_TOKEN)
          return cacheUnconfigured(Math.max(0, limit - amount));
        const base = env.UPSTASH_REDIS_REST_URL.replace(/\/$/, '');
        const headers = { authorization: `Bearer ${env.UPSTASH_REDIS_REST_TOKEN}` };
        try {
          const { allowed, count } = cacheCharge(
            await cacheScript(base, headers, CHARGE_QUOTA_SCRIPT, [key],
              [amount, limit, windowSec]), amount, limit);
          return { ok: true, mode: 'vendor', allowed, remaining: limit - count };
        } catch {
          return { ok: false, mode: 'vendor-error', vendor: 'cache', reason: 'vendor_unavailable', allowed: false, remaining: 0 };
        }
      },
    },

    errors: {
      async capture(error, context = {}) {
        const gated = gate('errors', { captured: false }); if (gated) return gated;
        const clean = (v, depth = 0) => {
          if (depth > 4) return '[truncated]';
          if (typeof v === 'string') return stripPersonalData(v);
          if (Array.isArray(v)) return v.map((x) => clean(x, depth + 1));
          if (v && typeof v === 'object') return Object.fromEntries(Object.entries(v).map(([k, x]) =>
            [k, /(pass|secret|token|key|auth|cookie|dsn|card|cvv|email|phone)/i.test(k) ? '[redacted]' : clean(x, depth + 1)]));
          return v;
        };
        const message = stripPersonalData(String(error?.message || error));
        if (!env.SENTRY_DSN) { outbox.errors.push({ message, context: clean(context) }); return placeholder('sentry', { captured: true }); }
        const dsn = new URL(env.SENTRY_DSN);
        const projectId = dsn.pathname.replace('/', '');
        try {
          const res = await fetchImpl(`https://${dsn.host}/api/${projectId}/envelope/`, {
            method: 'POST',
            headers: { 'content-type': 'application/x-sentry-envelope', 'x-sentry-auth': `Sentry sentry_version=7, sentry_key=${dsn.username}` },
            body: `${JSON.stringify({ sent_at: new Date().toISOString() })}\n${JSON.stringify({ type: 'event' })}\n${JSON.stringify({ message, extra: clean(context) })}`,
            signal: AbortSignal.timeout(budget('errors')),
          });
          if (!res.ok) return { ok: false, mode: 'vendor-error', vendor: 'errors', reason: 'vendor_unavailable', captured: false };
        } catch {
          return { ok: false, mode: 'vendor-error', vendor: 'errors', reason: 'vendor_unavailable', captured: false };
        }
        return { ok: true, mode: 'vendor', captured: true };
      },
    },

    storage: {
      // R2 is S3-compatible: real SigV4 signed PUT and GET when
      // configured, so a put then get round trip proves the route.
      // Unconfigured records metadata only, never file contents.
      async _signed(method, key, body, contentType) {
        const host = new URL(env.R2_ENDPOINT).host;
        const path = `/${env.R2_BUCKET}/${String(key).split('/').map(encodeURIComponent).join('/')}`;
        const now = new Date();
        const amzDate = now.toISOString().replace(/[-:]|\.\d{3}/g, '');
        const date = amzDate.slice(0, 8);
        const payloadHash = createHash('sha256').update(String(body)).digest('hex');
        const canonical = [method, path, '', `host:${host}\nx-amz-content-sha256:${payloadHash}\nx-amz-date:${amzDate}\n`,
          'host;x-amz-content-sha256;x-amz-date', payloadHash].join('\n');
        const scope = `${date}/auto/s3/aws4_request`;
        const toSign = ['AWS4-HMAC-SHA256', amzDate, scope, createHash('sha256').update(canonical).digest('hex')].join('\n');
        const hmac = (k, v) => createHmac('sha256', k).update(v).digest();
        const signingKey = hmac(hmac(hmac(hmac(`AWS4${env.R2_SECRET_ACCESS_KEY}`, date), 'auto'), 's3'), 'aws4_request');
        const signature = createHmac('sha256', signingKey).update(toSign).digest('hex');
        return fetchImpl(`https://${host}${path}`, { method,
          headers: { 'content-type': contentType, 'x-amz-content-sha256': payloadHash, 'x-amz-date': amzDate,
            authorization: `AWS4-HMAC-SHA256 Credential=${env.R2_ACCESS_KEY_ID}/${scope}, SignedHeaders=host;x-amz-content-sha256;x-amz-date, Signature=${signature}` },
          body: method === 'PUT' ? String(body) : undefined,
          signal: AbortSignal.timeout(budget('storage')) });
      },
      _keyOk(key) {
        return typeof key === 'string' && key.length > 0 && !key.startsWith('/')
          && !key.split('/').includes('..') && !key.includes('\\');
      },
      // Scoped token, scoped keys: when R2_KEY_PREFIX is set the
      // adapter refuses keys outside it, zero network.
      _keyInScope(key) {
        const prefix = env.R2_KEY_PREFIX || '';
        return !prefix || (typeof key === 'string' && key.startsWith(prefix));
      },
      async putObject({ key, body = '', contentType = 'application/octet-stream', bytes } = {}) {
        const gated = gate('storage', { key, stored: null }); if (gated) return gated;
        if (!this._keyOk(key)) return invalid('storage', { key, stored: null });
        if (!this._keyInScope(key)) return { ok: false, mode: 'vendor-error', vendor: 'storage', reason: 'key_outside_scope', key, stored: null };
        const size = bytes ?? Buffer.byteLength(String(body));
        if (!env.R2_ACCESS_KEY_ID || !env.R2_SECRET_ACCESS_KEY || !env.R2_BUCKET || !env.R2_ENDPOINT) {
          outbox.objects.push({ key, contentType, bytes: size });
          return placeholder('r2', { key, stored: 'metadata-only' });
        }
        try {
          const res = await this._signed('PUT', key, body, contentType);
          if (!res.ok) return { ok: false, mode: 'vendor-error', vendor: 'storage', reason: 'vendor_unavailable', status: res.status, key, stored: null };
        } catch {
          return { ok: false, mode: 'vendor-error', vendor: 'storage', reason: 'vendor_unavailable', key, stored: null };
        }
        return { ok: true, mode: 'vendor', key, stored: 'r2', bytes: size };
      },
      async getObject({ key } = {}) {
        const gated = gate('storage', { key, body: null }); if (gated) return gated;
        if (!this._keyOk(key)) return invalid('storage', { key, body: null });
        if (!this._keyInScope(key)) return { ok: false, mode: 'vendor-error', vendor: 'storage', reason: 'key_outside_scope', key, body: null };
        if (!env.R2_ACCESS_KEY_ID || !env.R2_SECRET_ACCESS_KEY || !env.R2_BUCKET || !env.R2_ENDPOINT)
          return { ok: false, mode: 'local-placeholder', kind: 'r2', key, body: null, reason: 'vendor_not_configured' };
        try {
          const res = await this._signed('GET', key, '', 'application/octet-stream');
          if (res.status === 404) return { ok: false, mode: 'vendor', vendor: 'storage', reason: 'not_found', key, body: null };
          if (!res.ok) return { ok: false, mode: 'vendor-error', vendor: 'storage', reason: 'vendor_unavailable', status: res.status, key, body: null };
          const body = await res.text();
          return { ok: true, mode: 'vendor', key, body, bytes: Buffer.byteLength(body) };
        } catch {
          return { ok: false, mode: 'vendor-error', vendor: 'storage', reason: 'vendor_unavailable', key, body: null };
        }
      },
    },

    analytics: {
      async track({ name, data = {}, consent = false, url = '/' } = {}) {
        if (consent !== true) return placeholder('umami', { tracked: false, reason: 'consent_required' });
        const gated = gate('analytics', { tracked: false }); if (gated) return gated;
        if (!/^[A-Za-z][A-Za-z0-9_-]{0,63}$/.test(name || '')) return invalid('analytics', { tracked: false });
        // Consent is not a licence to ship personal data: scalar
        // values only, secret-shaped keys dropped, strings stripped.
        const cleanData = Object.fromEntries(Object.entries(data || {})
          .filter(([k, v]) => !/(pass|secret|token|key|auth|cookie|card|cvv|email|phone|name|address)/i.test(k)
            && ['string', 'number', 'boolean'].includes(typeof v))
          .map(([k, v]) => [k, typeof v === 'string' ? stripPersonalData(v) : v]));
        if (!env.UMAMI_URL || !env.UMAMI_WEBSITE_ID) { outbox.events.push({ name, data: cleanData }); return placeholder('umami', { tracked: true }); }
        // Umami Cloud server events post to the gateway host with
        // hostname, url and a proper browser User-Agent. Without
        // them the event can be bot filtered, still return HTTP
        // 200, and never register. A beep boop reply is that
        // filter answering, so it counts as not tracked, never
        // as success. Hostname must match the domain registered
        // for the website; UMAMI_HOSTNAME overrides the default.
        const hostname = /^[A-Za-z0-9.-]+$/.test(env.UMAMI_HOSTNAME || '')
          ? env.UMAMI_HOSTNAME : 'usedefter.app';
        const path = typeof url === 'string' && url.startsWith('/') && !url.startsWith('//')
          ? url.slice(0, 512) : '/';
        try {
          const res = await call(`${env.UMAMI_URL.replace(/\/$/, '')}/api/send`, {
            headers: { 'user-agent': 'Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Mobile Safari/537.36' },
            body: { type: 'event', payload: { website: env.UMAMI_WEBSITE_ID, hostname, url: path, name, data: cleanData } },
          });
          if (res && res.beep === 'boop')
            return { ok: false, mode: 'vendor', vendor: 'analytics', reason: 'not_registered', tracked: false };
        } catch {
          return { ok: false, mode: 'vendor-error', vendor: 'analytics', reason: 'vendor_unavailable', tracked: false };
        }
        return { ok: true, mode: 'vendor', tracked: true };
      },
    },

    ai: {
      // Billing is checked by the caller before this is invoked.
      async chat({ prompt, system = 'You are the GOAT AI football analysis butler. Be honest about uncertainty.' } = {}) {
        const gated = gate('ai', { provider: null, reply: null }); if (gated) return gated;
        if (typeof prompt !== 'string' || !prompt.trim())
          return invalid('ai', { provider: null, reply: null });
        const chatModel = resolveGeminiChatModel(env);
        const success = (model, reply, usage, fallbackFrom = null, fallbackReason = null) => {
          const receipt = geminiReceipt({ model, usage,
            fallback: Boolean(fallbackFrom), fallbackFrom, fallbackReason });
          outbox.ai.push({ provider: 'gemini', model, fallback: Boolean(fallbackFrom) });
          return { ok: true, mode: 'vendor', provider: 'gemini', model,
            thinkingLevel: geminiChatThinkingLevel(model),
            fallback: Boolean(fallbackFrom),
            ...(fallbackFrom ? { fallbackFrom, fallbackReason } : {}),
            usage, receipt, reply };
        };
        // One Gemini attempt on either route. Returns a success
        // shape or a failure shape; never throws, never falls back.
        const attemptGemini = async (model) => {
          const thinkingLevel = geminiChatThinkingLevel(model);
          if (env.GEMINI_HELPER_PATH) {
            const data = await runHelper(env.GEMINI_HELPER_PATH,
              ['chat', model, `${system}\n\n${prompt}`, thinkingLevel || ''],
              Number(env.GEMINI_HELPER_TIMEOUT_MS) || 70000);
            if (data.status === 200 && data.text)
              return success(data.model || model, data.text, normalizeGeminiUsage(data));
            return { ok: false, mode: 'vendor-error', provider: 'gemini',
              model: data.model || model, status: data.status, reply: null,
              error: data.status === 200 ? 'gemini_empty_reply' : helperErrorText(data.error) };
          }
          try {
            const generationConfig = geminiChatGenerationConfig(model);
            const data = await call(`https://generativelanguage.googleapis.com/v1beta/models/${model}:generateContent`, {
              timeoutKind: 'ai',
              headers: { 'x-goog-api-key': env.GEMINI_API_KEY },
              body: { systemInstruction: { parts: [{ text: system }] },
                contents: [{ parts: [{ text: prompt }] }],
                ...(generationConfig ? { generationConfig } : {}) },
            });
            const reply = data.candidates?.[0]?.content?.parts?.map((part) => part.text).join('') || null;
            if (reply) return success(model, reply, normalizeGeminiUsage(data));
            return { ok: false, mode: 'vendor-error', provider: 'gemini', model,
              status: 200, reply: null, error: 'gemini_empty_reply' };
          } catch (e) {
            const status = Number(String(e?.message || '').match(/vendor_http_(\d+)/)?.[1]) || null;
            return { ok: false, mode: 'vendor-error', provider: 'gemini', model,
              status, reply: null,
              error: status ? `vendor_http_${status}` : 'vendor_unavailable' };
          }
        };
        if (env.GEMINI_HELPER_PATH || env.GEMINI_API_KEY) {
          const first = await attemptGemini(chatModel);
          if (first.ok) return first;
          // A client error (400 key not valid, 401, 403) or an empty
          // reply is a fault the operator must see. It surfaces,
          // never masked. Only 429, 503 or timeout may fall back,
          // first to Flash-Lite, labelled, then to DeepSeek when
          // configured, with personal data stripped.
          if (first.error === 'gemini_empty_reply'
            || (first.status !== null && !geminiFallbackEligible(first.status)))
            return first;
          const fallbackReason = first.status
            ? `vendor_http_${first.status}` : 'vendor_unavailable';
          const fallbackModel = resolveGeminiFallbackModel(env);
          if (chatModel !== fallbackModel) {
            const second = await attemptGemini(fallbackModel);
            if (second.ok) {
              const receipt = geminiReceipt({ model: second.model,
                usage: second.usage, fallback: true,
                fallbackFrom: chatModel, fallbackReason });
              return { ...second, fallback: true, fallbackFrom: chatModel,
                fallbackReason, receipt };
            }
            if (!env.DEEPSEEK_API_KEY)
              return { ...second, fallback: true, fallbackFrom: chatModel,
                fallbackReason, fallbackGate: 'deepseek_api_key_missing' };
          } else if (!env.DEEPSEEK_API_KEY) {
            return { ...first, fallbackGate: 'deepseek_api_key_missing' };
          }
        }
        if (env.DEEPSEEK_API_KEY) {
          let data;
          try {
            data = await call('https://api.deepseek.com/chat/completions', {
              timeoutKind: 'ai',
              headers: { authorization: `Bearer ${env.DEEPSEEK_API_KEY}` },
              body: { model: env.DEEPSEEK_MODEL || 'deepseek-chat', messages: [{ role: 'system', content: stripPersonalData(system) }, { role: 'user', content: stripPersonalData(prompt) }] },
            });
          } catch (e) {
            const status = Number(String(e?.message || '').match(/vendor_http_(\d+)/)?.[1]) || null;
            return { ok: false, mode: 'vendor-error', provider: 'deepseek',
              model: env.DEEPSEEK_MODEL || 'deepseek-chat', status, reply: null, error: status ? `vendor_http_${status}` : 'vendor_unavailable' };
          }
          const reply = data.choices?.[0]?.message?.content || null;
          outbox.ai.push({ provider: 'deepseek', model: env.DEEPSEEK_MODEL || 'deepseek-chat', stripped: true });
          if (!reply) return { ok: false, mode: 'vendor-error', provider: 'deepseek', model: env.DEEPSEEK_MODEL || 'deepseek-chat', reply: null, error: 'deepseek_empty_reply' };
          return { ok: true, mode: 'vendor', provider: 'deepseek',
            model: env.DEEPSEEK_MODEL || 'deepseek-chat', fallback: true, reply };
        }
        outbox.ai.push({ prompt: stripPersonalData(prompt) });
        return placeholder('ai', { provider: null, reply: null, note: 'Local placeholder: no Gemini helper or key configured, so no model was called.' });
      },
    },
  };
}
