// Vendor wiring for GOAT AI beta. Accounts exist; keys arrive through
// env / Secure Vault at deploy, never in code, chat or logs. Every
// adapter has the same shape in both modes: configured calls the vendor
// API, unconfigured records a local placeholder and makes no network
// call. Tests inject fetchImpl, so no test touches the network.
// Decisions honoured: Gemini free Nigeria primary, DeepSeek fallback
// with no personal data, Paystack hosted checkout, Bachs stablecoin,
// Clerk auth, Neon database, Resend, Upstash, Sentry, R2, Umami.
import { vendorStatus } from './local-services.mjs';

export function stripPersonalData(text = '') {
  return String(text)
    .replace(/[^\s@]+@[^\s@]+\.[^\s@]+/g, '[redacted]')
    .replace(/(\+?234|0)[789][01]\d{8}/g, '[redacted]');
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

  return {
    outbox,
    status: () => vendorStatus(env),

    auth: {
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
