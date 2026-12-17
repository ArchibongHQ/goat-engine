// CP-09 merge and CP-10 split, as leg tools. A booking code cannot
// be resolved or minted here yet, so the user supplies the legs and
// the result says so plainly. Nothing is stored and no bookmaker is
// called. Leg cleaning and validation reuse the share card
// allowlist, so account data cannot ride inside free text.
import { normalizeShareCard } from './share-card.mjs';

export const MERGE_MAX_SLIPS = 5;
export const MERGE_MAX_LEGS = 50;
const LABEL = 'Legs and odds as supplied, not verified here. '
  + 'No booking code is minted here, so code stays null until a live '
  + 'bookmaker route is proven. Check every leg and price on the '
  + 'bookmaker before you place. Analysis only. Picks can lose. 18+';

const totalOdds = (legs) => Math.round(legs.reduce((p, l) => p * l.odds, 1) * 100) / 100;
const key = (l) => [l.game, l.market, l.selection]
  .map((v) => v.toLowerCase().replace(/\s+/g, ' ')).join('|');
const gameMarket = (l) => [l.game, l.market]
  .map((v) => v.toLowerCase().replace(/\s+/g, ' ')).join('|');

// One supplied slip, cleaned the same way a share card is. Unknown
// slip fields refuse, so nothing extra can be smuggled through.
function cleanSlip(slip) {
  if (!slip || typeof slip !== 'object' || Array.isArray(slip)) {
    return { ok: false, reason: 'slip_required' };
  }
  if (Object.keys(slip).some((k) => !['code', 'legs'].includes(k))) {
    return { ok: false, reason: 'unknown_slip_fields' };
  }
  const r = normalizeShareCard({ code: slip.code, legs: slip.legs });
  if (!r.ok) return r;
  return { ok: true, code: r.card.code, legs: r.card.legs };
}

export function mergeSlips(input = {}) {
  const slipsIn = Array.isArray(input.slips) ? input.slips : [];
  if (slipsIn.length < 2) return { ok: false, reason: 'two_slips_required' };
  if (slipsIn.length > MERGE_MAX_SLIPS) return { ok: false, reason: 'too_many_slips' };
  const legs = [];
  const skipped = [];
  const sourceCodes = [];
  const seen = new Map();
  const marketSeen = new Map();
  for (let i = 0; i < slipsIn.length; i += 1) {
    const slip = cleanSlip(slipsIn[i]);
    if (!slip.ok) return { ok: false, reason: slip.reason, slipIndex: i };
    sourceCodes.push(slip.code);
    for (const leg of slip.legs) {
      if (seen.has(key(leg))) {
        const first = seen.get(key(leg));
        skipped.push({ leg, fromSlip: i, reason: 'duplicate',
          note: first.odds === leg.odds
            ? 'Same game, market and selection already in the merged slip.'
            : `Same pick already in at ${first.odds}. The first price is kept, check the live price.` });
      } else if (marketSeen.has(gameMarket(leg))) {
        skipped.push({ leg, fromSlip: i, reason: 'conflict',
          note: `Conflicts with ${marketSeen.get(gameMarket(leg))} on the same game and market. The first pick is kept.` });
      } else if (legs.length >= MERGE_MAX_LEGS) {
        skipped.push({ leg, fromSlip: i, reason: 'over_leg_cap',
          note: `Merged slip is capped at ${MERGE_MAX_LEGS} legs.` });
      } else {
        legs.push(leg);
        seen.set(key(leg), leg);
        marketSeen.set(gameMarket(leg), leg.selection);
      }
    }
  }
  return { ok: true, code: null, sourceCodes, legs, legCount: legs.length,
    totalOdds: totalOdds(legs),
    duplicatesRemoved: skipped.filter((s) => s.reason === 'duplicate').length,
    skipped, label: LABEL };
}

export function splitSlip(input = {}) {
  const slip = cleanSlip({ code: input.code, legs: input.legs });
  if (!slip.ok) return slip;
  const legs = slip.legs;
  let groups;
  if (input.mode === 'count') {
    const parts = input.parts;
    if (!Number.isInteger(parts) || parts < 2 || parts > legs.length) {
      return { ok: false, reason: 'parts_invalid' };
    }
    // Balanced chunks in the order supplied, sizes differ by one at most.
    groups = [];
    let at = 0;
    for (let p = 0; p < parts; p += 1) {
      const size = Math.ceil((legs.length - at) / (parts - p));
      groups.push(legs.slice(at, at + size));
      at += size;
    }
  } else if (input.mode === 'target-odds') {
    const target = input.targetOdds;
    if (typeof target !== 'number' || !Number.isFinite(target) || target <= 1 || target > 100000) {
      return { ok: false, reason: 'target_odds_invalid' };
    }
    groups = [[]];
    for (const leg of legs) {
      const current = groups[groups.length - 1];
      if (current.length && totalOdds(current) >= target) groups.push([leg]);
      else current.push(leg);
    }
  } else {
    return { ok: false, reason: 'mode_invalid' };
  }
  const parts = groups.map((group) => ({ code: null, legs: group,
    legCount: group.length, totalOdds: totalOdds(group),
    ...(input.mode === 'target-odds'
      ? { targetOdds: input.targetOdds, targetMet: totalOdds(group) >= input.targetOdds }
      : {}) }));
  return { ok: true, code: null, sourceCode: slip.code, mode: input.mode,
    parts, partCount: parts.length, legCount: legs.length, label: LABEL };
}
