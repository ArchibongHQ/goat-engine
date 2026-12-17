// Conversion service (local framework stub).
//
// Rules encoded (Peter, 13 Dec 2026 + approved plan):
// - Quota is charged on ANY attempt, including failed/partial.
//   The charge happens before the attempt; only a quota-exhausted
//   refusal (no attempt made) is uncharged. Idempotency key stops
//   a retry of the same attempt double-charging.
// - Equivalent markets only, always flagged; non-equivalent legs
//   fail honestly, never silently substituted.
// - Logged-out only; credentialled requests are rejected before
//   any quota movement.
// - Human pace: legs processed sequentially (maxConcurrent 1) with
//   a minimum delay between legs, via injected sleeper.
// - No live bookmaker calls in this phase; local stub adapters
//   never fabricate a booking code (code is always null here).

import { lookupMapping } from './mapping.js';

export function createQuotaLedger(initial = {}) {
  const balances = new Map(Object.entries(initial));
  const chargedAttempts = new Set();
  return {
    balance(userId) { return balances.get(userId) ?? 0; },
    // Returns 'charged' | 'replay' | 'exhausted'.
    chargeAttempt(userId, idempotencyKey) {
      const attemptKey = `${userId}:${idempotencyKey}`;
      if (chargedAttempts.has(attemptKey)) return 'replay';
      const bal = balances.get(userId) ?? 0;
      if (bal < 1) return 'exhausted';
      balances.set(userId, bal - 1);
      chargedAttempts.add(attemptKey);
      return 'charged';
    },
  };
}

// Q63 kill switches. Global switch stops every adapter; per-adapter
// switch stops one bookmaker. Checked before any quota movement, so a
// killed attempt is never charged. State is explicit, never inferred.
export function createKillSwitches() {
  let globalOff = false;
  const off = new Set();
  return {
    setGlobal(v) { globalOff = Boolean(v); },
    setAdapter(name, v) { v ? off.add(name) : off.delete(name); },
    isOff(name) { return globalOff || off.has(name); },
    snapshot() { return { globalOff, adaptersOff: [...off].sort() }; },
  };
}

export function createConversionService({ mappingTable, registry, quotaLedger, sleeper, minDelayMs = 800, killSwitches = createKillSwitches() }) {
  if (!mappingTable || !registry || !quotaLedger) throw new Error('mappingTable, registry, quotaLedger required');
  const sleep = sleeper ?? ((ms) => new Promise((r) => setTimeout(r, ms)));
  if (!Number.isFinite(minDelayMs) || minDelayMs < 0) throw new Error('minDelayMs must be >= 0');

  const validate = (request) => {
    const { userId, idempotencyKey, authMode, legs } = request ?? {};
    if (authMode !== 'logged-out') throw new Error('conversion is logged-out only');
    if ('credentials' in (request ?? {}) || 'password' in (request ?? {}) || 'session' in (request ?? {})) {
      throw new Error('conversion requests must never carry credentials');
    }
    if (!userId || !idempotencyKey) throw new Error('userId and idempotencyKey required');
    if (!Array.isArray(legs) || legs.length === 0) throw new Error('at least one leg required');
  };

  // One direction, no quota movement. Callers charge once per attempt,
  // whether the attempt fans out to one bookmaker or many.
  async function attempt({ sourceBookmaker, targetBookmaker, legs }) {
    if (killSwitches.isOff(targetBookmaker)) {
      return { targetBookmaker, status: 'adapter-killed', code: null,
        legs: legs.map((l) => ({ ...l, ok: false, flags: ['adapter-killed'] })),
        flags: ['adapter-killed'], killSwitches: killSwitches.snapshot() };
    }
    const adapter = registry.get(targetBookmaker);
    if (!adapter) {
      return { targetBookmaker, status: 'failed', code: null,
        legs: legs.map((l) => ({ ...l, ok: false, flags: ['adapter-not-available'] })),
        flags: ['adapter-not-available'] };
    }
    const results = [];
    for (let i = 0; i < legs.length; i++) {
      if (i > 0 && minDelayMs > 0) await sleep(minDelayMs); // human pace, sequential
      const leg = legs[i];
      const mapping = lookupMapping(mappingTable, sourceBookmaker, targetBookmaker, leg.market);
      if (!mapping.ok) {
        results.push({ ...leg, ok: false, targetMarket: null, flags: mapping.flags });
        continue;
      }
      const converted = await adapter.convertLeg({ fixtureId: leg.fixtureId, targetMarket: mapping.targetMarket, selection: leg.selection });
      results.push({ ...leg, ok: converted.ok, targetMarket: mapping.targetMarket,
        flags: [...new Set([...mapping.flags, ...converted.flags])] });
    }
    const okCount = results.filter((l) => l.ok).length;
    const status = okCount === results.length ? 'complete' : okCount > 0 ? 'partial' : 'failed';
    return { targetBookmaker, status,
      code: null, // local stub: a real code only comes from a live, gated adapter phase
      legs: results,
      flags: [...new Set(['odds-may-differ', ...(status !== 'complete' ? ['conversion-incomplete'] : [])])] };
  }

  return {
    killSwitches,
    // For the fan-out job: caller charges once for the whole attempt,
    // then attempts each direction. No quota moves inside attempt().
    attemptDirection: attempt,
    chargeAttempt: (userId, idempotencyKey) => quotaLedger.chargeAttempt(userId, idempotencyKey),
    // Promise 24 wall, read from the real mapping table, registry and
    // kill switches. Health stays unknown until a canary actually runs;
    // a registered local stub is never dressed up as live health.
    bookmakerWall(canary = {}) {
      const seen = new Map();
      for (const e of mappingTable.index.values()) {
        const direction = `${e.sourceBookmaker}->${e.targetBookmaker}`;
        if (!seen.has(direction)) seen.set(direction, {
          direction, sourceBookmaker: e.sourceBookmaker, targetBookmaker: e.targetBookmaker,
          markets: 0, adapterRegistered: Boolean(registry.get(e.targetBookmaker)),
          killSwitchOff: killSwitches.isOff(e.targetBookmaker),
          health: canary[direction] ?? 'unknown, canary not run',
        });
        seen.get(direction).markets += 1;
      }
      const directions = [...seen.values()];
      return { directionCount: directions.length, directions,
        label: 'Local mapping and adapter state only. No live bookmaker call was made.' };
    },
    async convert(request) {
      validate(request);
      const { userId, idempotencyKey, sourceBookmaker, targetBookmaker, legs } = request;
      if (killSwitches.isOff(targetBookmaker)) {
        const killed = await attempt({ sourceBookmaker, targetBookmaker, legs });
        return { ...killed, quotaCharged: 0 };
      }
      const charge = quotaLedger.chargeAttempt(userId, idempotencyKey);
      if (charge === 'exhausted') {
        return { status: 'quota-exhausted', quotaCharged: 0, code: null, legs: [], flags: ['quota-exhausted'] };
      }
      const out = await attempt({ sourceBookmaker, targetBookmaker, legs });
      return { ...out, quotaCharged: charge === 'charged' ? 1 : 0, idempotentReplay: charge === 'replay' };
    },
    // Promise 18: one request, many target bookmakers. Sequential fan-out
    // at human pace, duplicates collapsed, one quota charge for the whole
    // attempt. A direction that fails never hides the ones that worked.
    async convertMulti(request) {
      validate(request);
      const { userId, idempotencyKey, sourceBookmaker, targetBookmakers, legs } = request;
      if (!Array.isArray(targetBookmakers) || targetBookmakers.length === 0
        || targetBookmakers.some((t) => typeof t !== 'string' || !t.trim())) {
        throw new Error('targetBookmakers must be a non-empty array of bookmaker names');
      }
      const targets = [...new Set(targetBookmakers)];
      if (targets.every((t) => killSwitches.isOff(t))) {
        const directions = [];
        for (const targetBookmaker of targets) directions.push(await attempt({ sourceBookmaker, targetBookmaker, legs }));
        return { status: 'adapter-killed', quotaCharged: 0, code: null, directions, flags: ['adapter-killed'] };
      }
      const charge = quotaLedger.chargeAttempt(userId, idempotencyKey);
      if (charge === 'exhausted') {
        return { status: 'quota-exhausted', quotaCharged: 0, code: null, directions: [], flags: ['quota-exhausted'] };
      }
      const directions = [];
      for (const targetBookmaker of targets) directions.push(await attempt({ sourceBookmaker, targetBookmaker, legs }));
      const complete = directions.filter((d) => d.status === 'complete').length;
      const anyOk = directions.some((d) => d.legs.some((l) => l.ok));
      return {
        status: complete === directions.length ? 'complete' : anyOk ? 'partial' : 'failed',
        quotaCharged: charge === 'charged' ? 1 : 0, idempotentReplay: charge === 'replay',
        code: null, directions,
        flags: [...new Set(directions.flatMap((d) => d.flags))],
      };
    },
  };
}
