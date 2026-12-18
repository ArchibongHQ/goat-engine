// Conversion ops: short-life cache (CP-37) and pair telemetry with a
// route-break alert (CP-38). In memory only. The cache never stores a
// failed result, so a broken route is retried, not replayed. Telemetry
// holds counts and reason flags only, never user ids, codes or legs.

// Key carries code, source, target, the market set and every leg
// identity (CP-37): fixture, market, specifier and selection or
// outcome. A reused code with different legs is a different slip, so
// it must never replay the first result. JSON encoding keeps field
// boundaries exact, so delimiter text in a field cannot collide.
export function cacheKeyFor({ code, sourceBookmaker, targetBookmaker, legs } = {}) {
  if (!Array.isArray(legs)) throw new Error('cache key needs a legs array');
  const legIds = legs.map((l) => JSON.stringify([
    l?.fixtureId ?? null, l?.market ?? null, l?.specifier ?? null,
    l?.selection ?? null, l?.outcome ?? null,
  ])).sort();
  const markets = [...new Set(legs.map((l) => l?.market ?? null))]
    .sort((a, b) => String(a).localeCompare(String(b)));
  return JSON.stringify([
    code ?? null, sourceBookmaker ?? null, targetBookmaker ?? null,
    markets, legIds,
  ]);
}

export function createConversionCache({ ttlMs = 30 * 60 * 1000, now = Date.now, maxEntries = 1000 } = {}) {
  if (!Number.isFinite(ttlMs) || ttlMs <= 0) {
    throw new Error('cache ttlMs must be a positive number');
  }
  if (!Number.isInteger(maxEntries) || maxEntries < 1) {
    throw new Error('cache maxEntries must be a positive integer');
  }
  if (typeof now !== 'function') throw new Error('cache now must be a function');
  const entries = new Map();
  let hits = 0;
  let misses = 0;
  return {
    get(key) {
      const entry = entries.get(key);
      const ageMs = entry ? now() - entry.storedAt : null;
      if (!entry || !Number.isFinite(ageMs) || ageMs < 0 || ageMs > ttlMs) {
        if (entry) entries.delete(key);
        misses += 1;
        return null;
      }
      hits += 1;
      return { value: entry.value, oddsAgeMs: ageMs };
    },
    set(key, value) {
      // Only a complete result may be replayed. A failed or partial
      // result is retried for real, never served from cache.
      const storedAt = now();
      if (!value || value.status !== 'complete'
        || !Number.isFinite(storedAt)) return false;
      entries.delete(key);
      entries.set(key, { value, storedAt });
      while (entries.size > maxEntries) entries.delete(entries.keys().next().value);
      return true;
    },
    stats() { return { hits, misses, size: entries.size }; },
  };
}

export function createPairTelemetry({ now = Date.now, alertThreshold = 3, onAlert = null, maxEvents = 1000 } = {}) {
  const events = [];
  const pairs = new Map();
  const blank = (pair) => ({
    pair, attempts: 0, complete: 0, partial: 0, failed: 0, cachedHits: 0,
    latencyTotalMs: 0, lastFailureClass: null, consecutiveFailures: 0, alerted: false,
  });
  return {
    record(event) {
      const row = { at: new Date(now()).toISOString(), ...event };
      events.push(row);
      if (events.length > maxEvents) events.shift();
      const p = pairs.get(row.pair) ?? blank(row.pair);
      pairs.set(row.pair, p);
      if (row.cached) { p.cachedHits += 1; return row; }
      p.attempts += 1;
      p.latencyTotalMs += row.latencyMs ?? 0;
      if (row.status === 'complete') p.complete += 1;
      else if (row.status === 'partial') p.partial += 1;
      else p.failed += 1;
      if (row.status === 'failed' || row.status === 'adapter-killed') {
        p.consecutiveFailures += 1;
        p.lastFailureClass = row.failureClass;
        if (p.consecutiveFailures >= alertThreshold && !p.alerted) {
          p.alerted = true;
          // Alert sink is the caller's; a throwing sink must not break
          // the conversion that noticed the break.
          try { onAlert?.({ pair: p.pair, consecutiveFailures: p.consecutiveFailures, failureClass: row.failureClass, at: row.at }); } catch { /* sink fault, conversion stands */ }
        }
      } else {
        p.consecutiveFailures = 0;
        p.alerted = false;
      }
      return row;
    },
    events() { return [...events]; },
    summary() {
      return [...pairs.values()].map((p) => ({
        pair: p.pair,
        attempts: p.attempts,
        complete: p.complete,
        partial: p.partial,
        failed: p.failed,
        cachedHits: p.cachedHits,
        successRate: p.attempts ? (p.complete + p.partial) / p.attempts : null,
        avgLatencyMs: p.attempts ? Math.round(p.latencyTotalMs / p.attempts) : null,
        lastFailureClass: p.lastFailureClass,
        consecutiveFailures: p.consecutiveFailures,
      })).sort((a, b) => a.pair.localeCompare(b.pair));
    },
  };
}
