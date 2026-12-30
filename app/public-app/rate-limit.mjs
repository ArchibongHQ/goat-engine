// CP-39 rate limits, local slice. Fixed windows per caller on the
// abuse-prone write routes, counted in memory on localhost. The
// deployed app swaps this counter for the edge or Upstash counter
// behind the same policy table; the policies and the 429 shape stay.
//
// Identity is hashed before storage, so no raw address, account id
// or key is ever kept. Forwarded headers are never trusted here:
// the caller address is the socket address, and only a trusted edge
// may replace that seam at deploy. A limiter that cannot count, or
// a policy it cannot read, denies instead of waving traffic through.
import { createHash } from 'node:crypto';

export const RATE_LIMIT_POLICIES = Object.freeze({
  // Login and signup guessing. Generous enough for a shared carrier
  // address, tight enough to slow a password spray.
  auth: Object.freeze({ limit: 30, windowMs: 60_000 }),
  // No-account work: guest conversion, share card, trial preview.
  guest: Object.freeze({ limit: 30, windowMs: 60_000 }),
  // Chat quota by tier is the product cap (250 a day at the top).
  // This is only a burst brake, so it sits above a full day of
  // quota spent in one minute and never contradicts the quota.
  chat: Object.freeze({ limit: 600, windowMs: 60_000 }),
  support: Object.freeze({ limit: 20, windowMs: 60_000 }),
  money: Object.freeze({ limit: 30, windowMs: 60_000 }),
  // CP-35 public API: reads and writes both count, per address,
  // account and key, so catalogs cannot be scraped without limit.
  api: Object.freeze({ limit: 120, windowMs: 60_000 }),
  // Every other API write.
  write: Object.freeze({ limit: 180, windowMs: 60_000 }),
});

const WRITE_METHODS = new Set(['POST', 'PUT', 'PATCH', 'DELETE']);

// Which policy guards a request, or null for no limit. Provider
// webhooks are signature checked in their handlers and a counter
// must never drop a payment event, so they stay out. Reads stay
// open; the board and tiers are the public shop window.
export function policyFor(method, path) {
  if (path.startsWith('/api/v1/')) return { name: 'api', ...RATE_LIMIT_POLICIES.api };
  if (!WRITE_METHODS.has(method) || !path.startsWith('/api/')) return null;
  if (path.includes('/webhook')) return null;
  let name = 'write';
  if (['/api/auth/login', '/api/auth/register', '/api/auth/telegram/redeem', '/api/auth/clerk-session', '/api/auth/recovery/request'].includes(path)) name = 'auth';
  else if (['/api/convert/guest', '/api/share-card', '/api/slip/view',
    '/api/slip/compare-odds', '/api/slip/best-price', '/api/slip/merge', '/api/slip/split',
    '/api/slip/photo-text', '/api/slip/fan-out', '/api/research/margin',
    '/api/slip/popular',
    '/api/trial/preview/opt-in',
    '/api/trial/preview/confirm', '/api/trial/conversion-preview'].includes(path)) name = 'guest';
  else if (path === '/api/chat' || path === '/api/board-chat') name = 'chat';
  else if (path.startsWith('/api/support/')) name = 'support';
  else if (['/api/payments/checkout', '/api/payments/verify-reference',
    '/api/billing/checkout', '/api/billing/cancel', '/api/billing/credit-claim',
    '/api/premium/freeze', '/api/premium/merch/claim',
    '/api/admin/premium/merch/fulfil'].includes(path)) name = 'money';
  return { name, ...RATE_LIMIT_POLICIES[name] };
}

const validPolicy = (p) => p && Number.isSafeInteger(p.limit) && p.limit > 0
  && Number.isSafeInteger(p.windowMs) && p.windowMs > 0;

export function createRateLimiter({ now = () => Date.now(), maxEntries = 10_000 } = {}) {
  const buckets = new Map(); // "policy:sha256(identity)" -> {count, resetAt}
  const keyFor = (name, identity) =>
    `${name}:${createHash('sha256').update(String(identity)).digest('hex')}`;

  const prune = (t) => {
    for (const [k, b] of buckets) if (t >= b.resetAt) buckets.delete(k);
  };

  // Check every identity dimension (address, account, key) as one
  // step: a denied request spends nothing in any bucket, so a
  // caller stopped on one dimension does not burn the others.
  function checkAll(name, identities, policy) {
    const t = now();
    if (!validPolicy(policy) || !identities?.length) {
      return { allowed: false, limit: 0, remaining: 0, retryAfterSec: 60, resetAt: t + 60_000 };
    }
    const keys = [...new Set(identities.map((id) => keyFor(name, id)))];
    let tightest = null;
    for (const k of keys) {
      const b = buckets.get(k);
      if (b && t < b.resetAt && b.count >= policy.limit) {
        const retryAfterSec = Math.max(1, Math.ceil((b.resetAt - t) / 1000));
        if (!tightest || retryAfterSec > tightest.retryAfterSec) {
          tightest = { allowed: false, limit: policy.limit, remaining: 0,
            retryAfterSec, resetAt: b.resetAt };
        }
      }
    }
    if (tightest) return tightest;
    // Bounded memory: expired buckets go first. A map still full of
    // live buckets denies new callers rather than growing without
    // limit or forgetting a count it owes.
    if (buckets.size + keys.length > maxEntries) prune(t);
    if (buckets.size + keys.length > maxEntries
      && keys.some((k) => !buckets.has(k))) {
      return { allowed: false, limit: policy.limit, remaining: 0,
        retryAfterSec: Math.ceil(policy.windowMs / 1000), resetAt: t + policy.windowMs };
    }
    let remaining = policy.limit;
    let resetAt = t + policy.windowMs;
    for (const k of keys) {
      let b = buckets.get(k);
      if (!b || t >= b.resetAt) { b = { count: 0, resetAt: t + policy.windowMs }; buckets.set(k, b); }
      b.count += 1;
      remaining = Math.min(remaining, policy.limit - b.count);
      resetAt = Math.min(resetAt, b.resetAt);
    }
    return { allowed: true, limit: policy.limit, remaining,
      retryAfterSec: 0, resetAt };
  }

  return {
    check: (name, identity, policy) => checkAll(name, [identity], policy),
    checkAll,
    // Hashed bucket keys, for tests and ops proof that no raw
    // identity is stored. Never the identities themselves.
    keys: () => [...buckets.keys()],
  };
}
