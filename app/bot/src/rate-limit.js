// Minimal per-user sliding-window rate limiter (in-memory stub;
// production moves to Upstash per stack decision).
export function createRateLimiter({ max = 20, windowMs = 60000 } = {}) {
  const hits = new Map();
  return {
    allow(userId, now = Date.now()) {
      const list = (hits.get(userId) || []).filter((t) => now - t < windowMs);
      if (list.length >= max) { hits.set(userId, list); return false; }
      list.push(now);
      hits.set(userId, list);
      return true;
    },
  };
}
