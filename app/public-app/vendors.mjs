// Vendor wiring for GOAT AI beta. Accounts exist; keys arrive through
// env / Secure Vault at deploy, never in code, chat or logs. Every
// adapter has the same shape in both modes: configured calls the vendor
// API, unconfigured records a local placeholder and makes no network
// call. Tests inject fetchImpl, so no test touches the network.
// Decisions honoured: Gemini free Nigeria primary, DeepSeek fallback
// with no personal data, Paystack hosted checkout, Bachs stablecoin,
// Clerk auth, Neon database, Resend, Upstash, Sentry, R2, Umami.
import { vendorStatus } from './local-services.mjs';
import { createClerkSessionVerifier } from '../auth/src/clerk-session.js';
import { buildRlsTransaction } from '../db/src/rls.mjs';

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
    .replace(/\b\d{9,}\b/g, '[redacted]');
  return RESIDUAL_RISK.test(stripped) ? '[redacted]' : stripped;
}

export function createVendorClients({ env = process.env, fetchImpl = globalThis.fetch } = {}) {
  const outbox = { emails: [], events: [], errors: [], objects: [], ai: [] };
  const call = async (url, { method = 'POST', headers = {}, body } = {}) => {
    const res = await fetchImpl(url, { method, headers: { 'content-type': 'application/json', ...headers }, body: body === undefined ? undefined : JSON.stringify(body) });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(`vendor_http_${res.status}`);
    return data;
  };
  const placeholder = (kind, detail) => ({ ok: true, mode: 'local-placeholder', kind, ...detail });
  // One verifier for the client lifetime, so its JWKS cache holds.
  // A fresh verifier per call fetched JWKS on every verification.
  const clerkVerifier = createClerkSessionVerifier({ env, fetchImpl });

  return {
    outbox,
    status: () => vendorStatus(env),

    auth: {
      // JWT path: RS256 against Clerk JWKS, roles and admin MFA gate in
      // app/auth. Unconfigured fails closed with zero network.
      async clerkVerifyJwt(token) {
        return clerkVerifier.verify(token);
      },
      async clerkVerifySession(sessionId) {
        if (!env.CLERK_SECRET_KEY) return placeholder('clerk', { sessionId, verified: false });
        const data = await call(`https://api.clerk.com/v1/sessions/${encodeURIComponent(sessionId)}`, {
          method: 'GET', headers: { authorization: `Bearer ${env.CLERK_SECRET_KEY}` },
        });
        return { ok: true, mode: 'vendor', session: data };
      },
    },

    database: {
      // Neon SQL over HTTP. Migration and RLS proof are deploy steps.
      // RLS batch: transaction-local context per statement set, so a
      // pooled Neon connection cannot leak one user into the next.
      async neonRlsQuery({ userId, role, statements } = {}) {
        const batch = buildRlsTransaction({ userId, role, statements });
        if (!env.DATABASE_URL) return placeholder('neon', { rows: [], statements: batch });
        const host = new URL(env.DATABASE_URL).host;
        const data = await call(`https://${host}/sql`, {
          headers: { 'Neon-Connection-String': env.DATABASE_URL },
          body: { queries: batch.map((st) => ({ query: st.sql, params: st.params })) },
        });
        return { ok: true, mode: 'vendor', rows: data.rows || [], results: data.results || [] };
      },
      async neonQuery(query, params = []) {
        if (!env.DATABASE_URL) return placeholder('neon', { rows: [] });
        const host = new URL(env.DATABASE_URL).host;
        const data = await call(`https://${host}/sql`, {
          headers: { 'Neon-Connection-String': env.DATABASE_URL }, body: { query, params },
        });
        return { ok: true, mode: 'vendor', rows: data.rows || [] };
      },
    },

    payments: {
      async paystackInitialize({ email, amountMinor, reference, callbackUrl } = {}) {
        if (!env.PAYSTACK_SECRET_KEY) return placeholder('paystack', { reference, authorizationUrl: `/pay/placeholder?reference=${reference}` });
        const data = await call('https://api.paystack.co/transaction/initialize', {
          headers: { authorization: `Bearer ${env.PAYSTACK_SECRET_KEY}` },
          body: { email, amount: amountMinor, reference, callback_url: callbackUrl, currency: 'NGN' },
        });
        return { ok: true, mode: 'vendor', authorizationUrl: data.data?.authorization_url, reference };
      },
      async paystackVerify(reference) {
        if (!env.PAYSTACK_SECRET_KEY) return placeholder('paystack', { reference, verified: false });
        const data = await call(`https://api.paystack.co/transaction/verify/${encodeURIComponent(reference)}`, {
          method: 'GET', headers: { authorization: `Bearer ${env.PAYSTACK_SECRET_KEY}` },
        });
        return { ok: true, mode: 'vendor', status: data.data?.status, amountMinor: data.data?.amount };
      },
      // Bachs hosted checkout shape; live endpoint confirmed at deploy
      // with the account docs, placeholder until then even if key set
      // is avoided: configured mode posts to BACHS_API_URL when given.
      async bachsCheckout({ email, amountMinor, reference } = {}) {
        if (!env.BACHS_API_KEY || !env.BACHS_API_URL) return placeholder('bachs', { reference, checkoutUrl: `/pay/placeholder?reference=${reference}` });
        const data = await call(`${env.BACHS_API_URL.replace(/\/$/, '')}/checkouts`, {
          headers: { authorization: `Bearer ${env.BACHS_API_KEY}` },
          body: { email, amount_minor: amountMinor, reference },
        });
        return { ok: true, mode: 'vendor', checkoutUrl: data.checkout_url || data.url, reference };
      },
    },

    email: {
      async send({ to, subject, text, from = env.RESEND_FROM || 'GOAT AI <hello@example.invalid>' } = {}) {
        if (!env.RESEND_API_KEY) { outbox.emails.push({ to, subject, text }); return placeholder('resend', { queued: true }); }
        const data = await call('https://api.resend.com/emails', {
          headers: { authorization: `Bearer ${env.RESEND_API_KEY}` }, body: { from, to, subject, text },
        });
        return { ok: true, mode: 'vendor', id: data.id };
      },
    },

    cache: {
      async rateLimit({ key, limit = 60, windowSec = 60 } = {}) {
        if (!env.UPSTASH_REDIS_REST_URL || !env.UPSTASH_REDIS_REST_TOKEN) return placeholder('upstash', { allowed: true, remaining: limit });
        const base = env.UPSTASH_REDIS_REST_URL.replace(/\/$/, '');
        const headers = { authorization: `Bearer ${env.UPSTASH_REDIS_REST_TOKEN}` };
        const data = await call(`${base}/pipeline`, { headers, body: [['INCR', key], ['EXPIRE', key, String(windowSec), 'NX']] });
        const count = Number(data[0]?.result || 0);
        return { ok: true, mode: 'vendor', allowed: count <= limit, remaining: Math.max(0, limit - count) };
      },
    },

    errors: {
      async capture(error, context = {}) {
        if (!env.SENTRY_DSN) { outbox.errors.push({ message: String(error?.message || error), context }); return placeholder('sentry', { captured: true }); }
        const dsn = new URL(env.SENTRY_DSN);
        const projectId = dsn.pathname.replace('/', '');
        await fetchImpl(`https://${dsn.host}/api/${projectId}/envelope/`, {
          method: 'POST',
          headers: { 'content-type': 'application/x-sentry-envelope', 'x-sentry-auth': `Sentry sentry_version=7, sentry_key=${dsn.username}` },
          body: `${JSON.stringify({ dsn: env.SENTRY_DSN })}\n${JSON.stringify({ type: 'event' })}\n${JSON.stringify({ message: String(error?.message || error), extra: context })}`,
        });
        return { ok: true, mode: 'vendor', captured: true };
      },
    },

    storage: {
      // R2 is S3-compatible; signed requests plug in at deploy. Local
      // mode records object metadata only, never file contents.
      async putObject({ key, contentType = 'application/octet-stream', bytes = 0 } = {}) {
        if (!env.R2_ACCESS_KEY_ID || !env.R2_ENDPOINT) { outbox.objects.push({ key, contentType, bytes }); return placeholder('r2', { key, stored: 'metadata-only' }); }
        return { ok: false, mode: 'vendor', reason: 'r2_signing_at_deploy', key };
      },
    },

    analytics: {
      async track({ name, data = {} } = {}) {
        if (!env.UMAMI_URL || !env.UMAMI_WEBSITE_ID) { outbox.events.push({ name, data }); return placeholder('umami', { tracked: true }); }
        await call(`${env.UMAMI_URL.replace(/\/$/, '')}/api/send`, {
          body: { type: 'event', payload: { website: env.UMAMI_WEBSITE_ID, name, data } },
        });
        return { ok: true, mode: 'vendor', tracked: true };
      },
    },

    ai: {
      // Billing is checked by the caller before this is invoked.
      async chat({ prompt, system = 'You are the GOAT AI football analysis butler. Be honest about uncertainty.' } = {}) {
        if (env.GEMINI_API_KEY) {
          try {
            const model = env.GEMINI_MODEL || 'gemini-2.5-flash';
            const data = await call(`https://generativelanguage.googleapis.com/v1beta/models/${model}:generateContent`, {
              headers: { 'x-goog-api-key': env.GEMINI_API_KEY },
              body: { systemInstruction: { parts: [{ text: system }] }, contents: [{ parts: [{ text: prompt }] }] },
            });
            const reply = data.candidates?.[0]?.content?.parts?.map((p) => p.text).join('') || null;
            if (reply) return { ok: true, mode: 'vendor', provider: 'gemini', reply };
            throw new Error('gemini_empty_reply');
          } catch (e) {
            if (!env.DEEPSEEK_API_KEY) throw e;
          }
        }
        if (env.DEEPSEEK_API_KEY) {
          const data = await call('https://api.deepseek.com/chat/completions', {
            headers: { authorization: `Bearer ${env.DEEPSEEK_API_KEY}` },
            body: { model: env.DEEPSEEK_MODEL || 'deepseek-chat', messages: [{ role: 'system', content: system }, { role: 'user', content: stripPersonalData(prompt) }] },
          });
          return { ok: true, mode: 'vendor', provider: 'deepseek', reply: data.choices?.[0]?.message?.content || null };
        }
        outbox.ai.push({ prompt: stripPersonalData(prompt) });
        return placeholder('ai', { provider: null, reply: null, note: 'Local placeholder: model answers plug in with Gemini key.' });
      },
    },
  };
}
