// @goat-ai/observability — local Sentry/PostHog stubs. No live accounts, no
// network by default: events go to an injected transport or nowhere.
// shortcut: real SDKs join when accounts are provisioned; transport seam stays.
export const PACKAGE_NAME = '@goat-ai/observability';
const SECRET_KEY = /(pass|secret|token|key|auth|cookie|dsn|card|cvv|pin)/i;
const PII_KEY = /(email|phone|name|address|ip$|user_?id|chat_?id)/i;
const EMAIL = /[\w.+-]+@[\w-]+\.[\w.]+/g;
const LONG_DIGITS = /\b\d{13,19}\b/g;
export function redact(value, depth = 0) {
  if (depth > 6) return '[truncated]';
  if (typeof value === 'string') return value.replace(EMAIL, '[email]').replace(LONG_DIGITS, '[digits]');
  if (Array.isArray(value)) return value.map((v) => redact(v, depth + 1));
  if (value && typeof value === 'object') {
    const out = {};
    for (const [k, v] of Object.entries(value))
      out[k] = SECRET_KEY.test(k) || PII_KEY.test(k) ? '[redacted]' : redact(v, depth + 1);
    return out;
  }
  return value;
}
export function createObservability({ env = {}, transport = null, consent = false } = {}) {
  const sentryOn = Boolean(env.SENTRY_DSN);
  const posthogOn = Boolean(env.NEXT_PUBLIC_POSTHOG_KEY) && consent === true;
  const send = (kind, payload) => { const clean = redact(payload); if (transport) transport(kind, clean); return clean; };
  return {
    enabled: { sentry: sentryOn, posthog: posthogOn },
    captureError(error, context = {}) {
      if (!sentryOn) return null;
      return send('sentry', { message: String(error?.message ?? error), name: error?.name ?? 'Error', context });
    },
    captureEvent(event, properties = {}) {
      if (!posthogOn) return null;
      if (!/^[a-z][a-z0-9_]{0,63}$/.test(event)) throw new TypeError(`bad event name: ${event}`);
      return send('posthog', { event, properties });
    },
  };
}
