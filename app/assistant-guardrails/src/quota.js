// FENCE: this legacy foundations table is not wired to any user path.
// No user path imports this quota module. Chat quota enforcement and the
// public numbers come from app/backend/chat-tiers/index.js. The numbers
// below are not a public promise and must never be quoted in copy.
//
// Quota enforcement in code, checked before any model call.
// No "unlimited" anywhere (plan rule): every tier has hard daily caps.
// Conversion quota is charged on ANY attempt (Peter, 13 Dec 2026) and
// is never refunded. Day window is Africa/Lagos (WAT), Peter's timezone.
// Tier/kind/userId are strict strings — type confusion fails closed.

export const TIER_QUOTAS = Object.freeze({
  free_trial: Object.freeze({ messagesPerDay: 5,   toolCallsPerDay: 0,   conversionsPerDay: 0 }),
  jjc:        Object.freeze({ messagesPerDay: 20,  toolCallsPerDay: 20,  conversionsPerDay: 0 }),
  obong_owo:  Object.freeze({ messagesPerDay: 100, toolCallsPerDay: 100, conversionsPerDay: 0 }),
  odogwu:     Object.freeze({ messagesPerDay: 300, toolCallsPerDay: 300, conversionsPerDay: 50 }),
});

const KIND_TO_CAP = new Map([
  ['messages', 'messagesPerDay'], ['toolCalls', 'toolCallsPerDay'], ['conversions', 'conversionsPerDay'],
]);

const FORMATTER = new Intl.DateTimeFormat('en-CA',
  { timeZone: 'Africa/Lagos', year: 'numeric', month: '2-digit', day: '2-digit' });

const validId = (v) => typeof v === 'string' && v.length > 0 && v.length <= 200;

export function createQuotaStore({ now = () => new Date() } = {}) {
  const usage = new Map();
  const cap = (tier, kind) =>
    (typeof tier === 'string' && Object.hasOwn(TIER_QUOTAS, tier))
      ? TIER_QUOTAS[tier][KIND_TO_CAP.get(kind)] : 0;
  // One timestamp read per operation: no midnight-race double charge.
  const keyFor = (userId, kind) => `${FORMATTER.format(now())}|${userId}|${kind}`;
  return {
    consume(userId, tier, kind) {
      if (typeof kind !== 'string' || !KIND_TO_CAP.has(kind))
        return { ok: false, reason: 'unknown_quota_kind' };
      if (!validId(userId)) return { ok: false, reason: 'invalid_user' };
      const limit = cap(tier, kind);
      const k = keyFor(userId, kind);
      const used = usage.get(k) || 0;
      if (used >= limit) return { ok: false, reason: 'quota_exceeded', limit, used };
      usage.set(k, used + 1);
      return { ok: true, limit, used: used + 1, remaining: limit - used - 1 };
    },
    remaining(userId, tier, kind) {
      if (typeof kind !== 'string' || !KIND_TO_CAP.has(kind) || !validId(userId)) return 0;
      return Math.max(0, cap(tier, kind) - (usage.get(keyFor(userId, kind)) || 0));
    },
    refund(userId, tier, kind) {
      if (typeof kind !== 'string' || !KIND_TO_CAP.has(kind))
        return { ok: false, reason: 'unknown_quota_kind' };
      if (kind === 'conversions')
        return { ok: false, reason: 'conversion_charged_on_any_attempt' };
      if (!validId(userId)) return { ok: false, reason: 'invalid_user' };
      const k = keyFor(userId, kind);
      usage.set(k, Math.max(0, (usage.get(k) || 0) - 1));
      return { ok: true };
    },
  };
}
