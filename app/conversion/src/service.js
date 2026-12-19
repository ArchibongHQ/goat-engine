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

import { randomUUID } from 'node:crypto';
import { lookupMapping } from './mapping.js';
import { cacheKeyFor, createConversionCache, createPairTelemetry } from './ops.js';

// EU price capture prep. A converted leg may carry one price per
// book: the adapter returns price { odds, capturedAt } and the
// service stamps bookmaker (the target book) and source
// 'conversion' by construction, so an adapter cannot claim a
// bundle price. No capturedAt means no price. The capture time
// is never filled with now, and a capture older than the stale
// window (the same 15 minutes the best price table uses) is
// labelled stale. Legs carry prices[] in the exact shape the
// best price table reads, so a conversion result on screen can
// feed it without pasted JSON once a real capture exists.
export const CONVERSION_PRICE_STALE_AFTER_MS = 15 * 60 * 1000;

const noCapture = (bookmaker) => ({ bookmaker, source: 'conversion',
  capturedAt: null, stale: false, ageSeconds: null,
  label: 'No price captured for this leg, so no price is shown.' });

function cleanCapture(price, bookmaker, nowMs) {
  if (price === undefined || price === null) {
    return { prices: [], capture: noCapture(bookmaker), flags: [] };
  }
  const capturedMs = price && typeof price === 'object'
    && !Array.isArray(price)
    && Object.keys(price).every((k) => ['odds', 'capturedAt'].includes(k))
    && typeof price.odds === 'number' && Number.isFinite(price.odds)
    && price.odds > 1 && price.odds <= 1000
    && typeof price.capturedAt === 'string'
    ? Date.parse(price.capturedAt) : NaN;
  // A capture time in the future cannot be trusted as fresh.
  if (!Number.isFinite(capturedMs) || capturedMs > nowMs + 5 * 60 * 1000) {
    return { prices: [], capture: noCapture(bookmaker),
      flags: ['price-capture-incomplete'] };
  }
  const capturedAt = new Date(capturedMs).toISOString();
  const ageMs = Math.max(0, nowMs - capturedMs);
  const stale = ageMs > CONVERSION_PRICE_STALE_AFTER_MS;
  return {
    prices: [{ bookmaker, odds: price.odds, source: 'conversion',
      capturedAt }],
    capture: { bookmaker, source: 'conversion', capturedAt, stale,
      ageSeconds: Math.round(ageMs / 1000),
      label: stale
        ? `Stale price, captured at ${capturedAt}. Check the price `
          + 'at the book before you book.'
        : `Price captured at ${capturedAt}. Check the price at `
          + 'the book before you book.' },
    flags: stale ? ['price-stale'] : [],
  };
}

// Per book summary for one direction. The oldest capture governs,
// so one fresh leg cannot dress up a stale slip as current.
function captureSummary(bookmaker, legs) {
  const priced = legs.filter((l) => l.priceCapture?.capturedAt);
  if (!priced.length) {
    return { ...noCapture(bookmaker), pricedLegs: 0,
      label: 'No price captured for this book, so no price is shown.' };
  }
  const oldest = priced.reduce((a, b) => (a.priceCapture.capturedAt
    <= b.priceCapture.capturedAt ? a : b)).priceCapture;
  return { bookmaker, source: 'conversion',
    capturedAt: oldest.capturedAt, stale: oldest.stale,
    ageSeconds: oldest.ageSeconds, pricedLegs: priced.length,
    label: oldest.label };
}

// Cached results age in the cache, so the stale label is worked
// out again from capturedAt at read time, never carried frozen.
function refreshCaptureStale(out, nowMs) {
  if (!Array.isArray(out.legs)) return out;
  const legs = out.legs.map((leg) => {
    if (!leg.priceCapture?.capturedAt || !leg.prices?.length) return leg;
    const { capture, flags } = cleanCapture(
      { odds: leg.prices[0].odds,
        capturedAt: leg.priceCapture.capturedAt },
      leg.priceCapture.bookmaker, nowMs);
    return { ...leg, priceCapture: capture,
      flags: [...new Set([...leg.flags.filter(
        (f) => f !== 'price-stale'), ...flags])] };
  });
  return { ...out, legs,
    priceCapture: captureSummary(out.targetBookmaker, legs) };
}

export function createQuotaLedger(initial = {}) {
  const balances = new Map(Object.entries(initial));
  const chargedAttempts = new Set();
  return {
    balance(userId) { return balances.get(userId) ?? 0; },
    hasCharged(userId, idempotencyKey) { return chargedAttempts.has(`${userId}:${idempotencyKey}`); },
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

export function createConversionService({ mappingTable, registry, quotaLedger, sleeper, minDelayMs = 800, killSwitches = createKillSwitches(), creditLedger = null, now = Date.now, onAlert = null, cache = createConversionCache({ now }), telemetry = createPairTelemetry({ now, onAlert }) }) {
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

  // CP-34: optional credit metering beside tier quota. Reserve one
  // credit per target in listed order before any attempt; settle
  // after, so a failed target is refunded and costs nothing. Every
  // result carries the receipt with charge, refund and balance.
  const noChargeReceipt = (userId, flag) => creditLedger ? {
    status: 'not-charged', charged: 0, refunded: 0,
    balance: creditLedger.balance(userId), lines: [], flags: [flag] } : null;
  const withCredits = (out, receipt) => receipt ? { ...out, credits: receipt } : out;

  // One direction, no quota movement. Callers charge once per attempt,
  // whether the attempt fans out to one bookmaker or many.
  // CP-38: one telemetry row per direction attempt, counts and reason
  // flags only. Failure class names the layer that stopped the leg.
  function recordAttempt(requestId, sourceBookmaker, out, startedAt) {
    const failedLegs = out.legs.filter((l) => !l.ok);
    const reasons = [...new Set(failedLegs.flatMap((l) => l.flags))];
    const failureClass = out.status === 'complete' ? 'none'
      : out.status === 'adapter-killed' ? 'adapter-killed'
      : reasons.includes('adapter-not-available') ? 'adapter-not-available'
      : reasons.some((r) => r.includes('equivalent') || r.includes('mapping') || r.includes('market')) ? 'mapping'
      : 'adapter';
    telemetry.record({
      requestId, pair: `${sourceBookmaker}->${out.targetBookmaker}`, status: out.status,
      legsTotal: out.legs.length, legsOk: out.legs.length - failedLegs.length,
      skippedReasons: reasons, latencyMs: Math.max(0, now() - startedAt), failureClass,
    });
    return { ...out, requestId };
  }

  async function attempt({ sourceBookmaker, targetBookmaker, legs }) {
    const requestId = randomUUID();
    const startedAt = now();
    const bareLegs = (flags) => legs.map((l) => ({ ...l, ok: false,
      prices: [], priceCapture: noCapture(targetBookmaker), flags }));
    if (killSwitches.isOff(targetBookmaker)) {
      const killedLegs = bareLegs(['adapter-killed']);
      return recordAttempt(requestId, sourceBookmaker, { targetBookmaker, status: 'adapter-killed', code: null,
        legs: killedLegs,
        priceCapture: captureSummary(targetBookmaker, killedLegs),
        flags: ['adapter-killed'], killSwitches: killSwitches.snapshot() }, startedAt);
    }
    const adapter = registry.get(targetBookmaker);
    if (!adapter) {
      const failedLegs = bareLegs(['adapter-not-available']);
      return recordAttempt(requestId, sourceBookmaker, { targetBookmaker, status: 'failed', code: null,
        legs: failedLegs,
        priceCapture: captureSummary(targetBookmaker, failedLegs),
        flags: ['adapter-not-available'] }, startedAt);
    }
    const results = [];
    for (let i = 0; i < legs.length; i++) {
      if (i > 0 && minDelayMs > 0) await sleep(minDelayMs); // human pace, sequential
      const leg = legs[i];
      const mapping = lookupMapping(mappingTable, sourceBookmaker, targetBookmaker, leg.market);
      if (!mapping.ok) {
        results.push({ ...leg, ok: false, targetMarket: null,
          prices: [], priceCapture: noCapture(targetBookmaker),
          flags: mapping.flags });
        continue;
      }
      const converted = await adapter.convertLeg({ fixtureId: leg.fixtureId, targetMarket: mapping.targetMarket, selection: leg.selection });
      const { prices, capture, flags: priceFlags } = converted.ok
        ? cleanCapture(converted.price, targetBookmaker, now())
        : { prices: [], capture: noCapture(targetBookmaker), flags: [] };
      results.push({ ...leg, ok: converted.ok, targetMarket: mapping.targetMarket,
        prices, priceCapture: capture,
        flags: [...new Set([...mapping.flags, ...converted.flags, ...priceFlags])] });
    }
    const okCount = results.filter((l) => l.ok).length;
    const status = okCount === results.length ? 'complete' : okCount > 0 ? 'partial' : 'failed';
    return recordAttempt(requestId, sourceBookmaker, { targetBookmaker, status,
      code: null, // local stub: a real code only comes from a live, gated adapter phase
      legs: results,
      priceCapture: captureSummary(targetBookmaker, results),
      flags: [...new Set(['odds-may-differ', ...(status !== 'complete' ? ['conversion-incomplete'] : [])])] }, startedAt);
  }

  return {
    killSwitches,
    cache,
    telemetry,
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
        return withCredits({ ...killed, quotaCharged: 0 }, noChargeReceipt(userId, 'adapter-killed'));
      }
      // CP-37: a hit inside 30 minutes books nothing and charges
      // nothing, because no attempt is made. Odds age rides along so
      // the user sees how old the prices are.
      const key = cacheKeyFor({ code: request.code, sourceBookmaker, targetBookmaker, legs });
      const hit = cache.get(key);
      if (hit) {
        telemetry.record({ requestId: randomUUID(), pair: `${sourceBookmaker}->${targetBookmaker}`,
          status: hit.value.status, legsTotal: legs.length, legsOk: legs.length,
          skippedReasons: [], latencyMs: 0, failureClass: 'none', cached: true });
        return withCredits({ ...refreshCaptureStale(hit.value, now()),
          cached: true, oddsAgeMs: hit.oddsAgeMs, quotaCharged: 0,
          idempotentReplay: quotaLedger.hasCharged?.(userId, idempotencyKey) ?? false,
          flags: [...new Set([...hit.value.flags, 'served-from-cache'])] },
          noChargeReceipt(userId, 'served-from-cache'));
      }
      const reservation = creditLedger?.reserve({ userId, idempotencyKey,
        targets: [{ targetBookmaker, cost: 1 }] });
      if (reservation?.status === 'insufficient-credits') {
        return { status: 'insufficient-credits', quotaCharged: 0, code: null,
          legs: [], flags: ['insufficient-credits'], credits: reservation };
      }
      const charge = quotaLedger.chargeAttempt(userId, idempotencyKey);
      if (charge === 'exhausted') {
        const receipt = reservation && creditLedger.settle(reservation.reservationId,
          [{ targetBookmaker, status: 'failed' }]);
        return withCredits({ status: 'quota-exhausted', quotaCharged: 0, code: null,
          legs: [], flags: ['quota-exhausted'] }, receipt);
      }
      const out = await attempt({ sourceBookmaker, targetBookmaker, legs });
      if (out.status === 'complete') cache.set(key, out);
      const receipt = reservation && creditLedger.settle(reservation.reservationId,
        [{ targetBookmaker, status: out.status }]);
      return withCredits({ ...out, quotaCharged: charge === 'charged' ? 1 : 0,
        idempotentReplay: charge === 'replay' }, receipt);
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
        return withCredits({ status: 'adapter-killed', quotaCharged: 0, code: null, directions, flags: ['adapter-killed'] }, noChargeReceipt(userId, 'adapter-killed'));
      }
      const reservation = creditLedger?.reserve({ userId, idempotencyKey,
        targets: targets.map((targetBookmaker) => ({ targetBookmaker, cost: 1 })) });
      if (reservation?.status === 'insufficient-credits') {
        return { status: 'insufficient-credits', quotaCharged: 0, code: null,
          directions: [], flags: ['insufficient-credits'], credits: reservation };
      }
      const charge = quotaLedger.chargeAttempt(userId, idempotencyKey);
      if (charge === 'exhausted') {
        const receipt = reservation && creditLedger.settle(reservation.reservationId,
          targets.map((targetBookmaker) => ({ targetBookmaker, status: 'failed' })));
        return withCredits({ status: 'quota-exhausted', quotaCharged: 0, code: null,
          directions: [], flags: ['quota-exhausted'] }, receipt);
      }
      const directions = [];
      for (const targetBookmaker of targets) directions.push(await attempt({ sourceBookmaker, targetBookmaker, legs }));
      const complete = directions.filter((d) => d.status === 'complete').length;
      const anyOk = directions.some((d) => d.legs.some((l) => l.ok));
      const receipt = reservation && creditLedger.settle(reservation.reservationId,
        directions.map((d) => ({ targetBookmaker: d.targetBookmaker, status: d.status })));
      return withCredits({
        status: complete === directions.length ? 'complete' : anyOk ? 'partial' : 'failed',
        quotaCharged: charge === 'charged' ? 1 : 0, idempotentReplay: charge === 'replay',
        code: null, directions,
        flags: [...new Set(directions.flatMap((d) => d.flags))],
      }, receipt);
    },
  };
}
