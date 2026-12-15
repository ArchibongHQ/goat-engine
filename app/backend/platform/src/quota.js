// Conversion quota. Synchronous check-and-charge, so one attempt can
// never slip through twice. The conversion service charges before it
// validates: any attempt that starts consumes one unit, success or
// failure. An exhausted quota starts no attempt and charges nothing.
export function createQuota({ limit } = {}) {
  if (!Number.isInteger(limit) || limit < 0) throw new TypeError('quota limit must be a non-negative integer');
  const used = new Map();
  return {
    tryCharge(userId) {
      const n = used.get(userId) ?? 0;
      if (n >= limit) return { ok: false, reason: 'quota_exhausted', charged: false, used: n, remaining: 0 };
      used.set(userId, n + 1);
      return { ok: true, charged: true, used: n + 1, remaining: limit - n - 1 };
    },
    usage(userId) {
      const n = used.get(userId) ?? 0;
      return { used: n, limit, remaining: Math.max(0, limit - n) };
    },
    reset(userId) { used.delete(userId); },
  };
}
