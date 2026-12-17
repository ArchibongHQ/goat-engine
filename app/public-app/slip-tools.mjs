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

// CP-03 view and CP-06 odds comparison, on the same supplied-leg
// footing as merge and split. A code cannot be resolved here yet,
// so the user supplies the legs and the result says so plainly.
const STATUSES = ['scheduled', 'live', 'finished', 'postponed', 'cancelled'];
const VIEW_LEG_FIELDS = ['game', 'market', 'selection', 'odds', 'kickoff', 'status'];
const round2 = (n) => Math.round(n * 100) / 100;

// One supplied slip with optional kick off and status per leg. The
// share card allowlist still cleans game, market, selection and
// odds; kick off must parse as a date and status must be a known
// word, so free text cannot ride in through either field. A leg
// with no kick off or status says not supplied, never a guess.
function cleanViewSlip(slip) {
  if (!slip || typeof slip !== 'object' || Array.isArray(slip)) {
    return { ok: false, reason: 'slip_required' };
  }
  if (Object.keys(slip).some((k) => !['code', 'bookmaker', 'legs'].includes(k))) {
    return { ok: false, reason: 'unknown_slip_fields' };
  }
  const legsIn = Array.isArray(slip.legs) ? slip.legs : [];
  const extras = [];
  for (const leg of legsIn) {
    if (!leg || typeof leg !== 'object' || Array.isArray(leg)) {
      return { ok: false, reason: 'legs_required' };
    }
    if (Object.keys(leg).some((k) => !VIEW_LEG_FIELDS.includes(k))) {
      return { ok: false, reason: 'unknown_leg_fields' };
    }
    let kickoff = null;
    if (leg.kickoff !== undefined && leg.kickoff !== null && leg.kickoff !== '') {
      const when = new Date(leg.kickoff);
      if (typeof leg.kickoff !== 'string' || Number.isNaN(when.getTime())) {
        return { ok: false, reason: 'kickoff_invalid' };
      }
      kickoff = when.toISOString();
    }
    let status = 'not supplied';
    if (leg.status !== undefined && leg.status !== null && leg.status !== '') {
      if (!STATUSES.includes(leg.status)) return { ok: false, reason: 'status_invalid' };
      status = leg.status;
    }
    extras.push({ kickoff, status });
  }
  const r = normalizeShareCard({ code: slip.code, bookmaker: slip.bookmaker,
    legs: legsIn.map(({ game, market, selection, odds }) =>
      ({ game, market, selection, odds })) });
  if (!r.ok) return r;
  const legs = r.card.legs.map((leg, i) => ({ ...leg, ...extras[i] }));
  return { ok: true, code: r.card.code, bookmaker: r.card.bookmaker, legs };
}

const kickoffLine = (leg) => {
  if (!leg.kickoff) return `Kick off not supplied. Status: ${leg.status}.`;
  const when = new Intl.DateTimeFormat('en-GB', { timeZone: 'Africa/Lagos',
    day: '2-digit', month: 'short', year: 'numeric',
    hour: '2-digit', minute: '2-digit', hour12: false }).format(new Date(leg.kickoff));
  // en-GB gives "18 Dec 2026, 19:00" already; name the zone so a
  // reader outside Nigeria is not misled.
  return `Kick off ${when} WAT. Status: ${leg.status}.`;
};

export function viewSlip(input = {}) {
  const slip = cleanViewSlip(input);
  if (!slip.ok) return slip;
  const total = totalOdds(slip.legs);
  const codeLine = slip.code
    ? `${slip.bookmaker ? `${slip.bookmaker} code` : 'Booking code'} ${slip.code}`
    : 'No booking code supplied';
  const lines = [codeLine,
    ...slip.legs.flatMap((l, i) => [`${i + 1}. ${l.game}`,
      `${l.market}: ${l.selection} @ ${l.odds.toFixed(2)}`, kickoffLine(l)]),
    `Total odds ${total.toFixed(2)}`];
  return { ok: true, code: slip.code, bookmaker: slip.bookmaker,
    legs: slip.legs, legCount: slip.legs.length, totalOdds: total,
    lines, label: LABEL };
}

// CP-06: source and target odds side by side. Legs match on game,
// market and selection. Totals cover matched legs only, so a leg
// missing on one side cannot bend the comparison; unmatched legs
// are named on their own side instead of dropped in silence.
export function compareOdds(input = {}) {
  if (!input.source) return { ok: false, reason: 'source_required' };
  if (!input.target) return { ok: false, reason: 'target_required' };
  const source = cleanViewSlip(input.source);
  if (!source.ok) return source;
  const target = cleanViewSlip(input.target);
  if (!target.ok) return target;
  const index = (legs) => {
    const map = new Map();
    for (const leg of legs) {
      if (map.has(key(leg))) return null;
      map.set(key(leg), leg);
    }
    return map;
  };
  const sourceByKey = index(source.legs);
  const targetByKey = index(target.legs);
  if (!sourceByKey || !targetByKey) return { ok: false, reason: 'duplicate_leg' };
  const rows = [];
  const sourceOnly = [];
  for (const leg of source.legs) {
    const other = targetByKey.get(key(leg));
    if (!other) { sourceOnly.push(leg); continue; }
    const difference = round2(other.odds - leg.odds);
    rows.push({ game: leg.game, market: leg.market, selection: leg.selection,
      sourceOdds: leg.odds, targetOdds: other.odds, difference,
      better: difference > 0 ? 'target' : difference < 0 ? 'source' : 'equal' });
  }
  const targetOnly = target.legs.filter((leg) => !sourceByKey.has(key(leg)));
  if (!rows.length) return { ok: false, reason: 'no_matching_legs',
    sourceOnly, targetOnly };
  const sourceTotal = totalOdds(rows.map((r) => ({ odds: r.sourceOdds })));
  const targetTotal = totalOdds(rows.map((r) => ({ odds: r.targetOdds })));
  const totalDifference = round2(targetTotal - sourceTotal);
  const signed = (n) => `${n > 0 ? '+' : ''}${n.toFixed(2)}`;
  const lines = [
    ...rows.map((r, i) => `${i + 1}. ${r.game} - ${r.market}: ${r.selection} `
      + `source ${r.sourceOdds.toFixed(2)}, target ${r.targetOdds.toFixed(2)} `
      + `(${signed(r.difference)}, better on the ${r.better === 'equal' ? 'same price both sides' : `${r.better} slip`})`),
    `Total odds on matched legs: source ${sourceTotal.toFixed(2)}, `
      + `target ${targetTotal.toFixed(2)} (${signed(totalDifference)}).`,
    ...sourceOnly.map((l) => `Only on the source slip: ${l.game} - ${l.market}: ${l.selection} @ ${l.odds.toFixed(2)}`),
    ...targetOnly.map((l) => `Only on the target slip: ${l.game} - ${l.market}: ${l.selection} @ ${l.odds.toFixed(2)}`),
  ];
  return { ok: true, code: null,
    source: { code: source.code, bookmaker: source.bookmaker },
    target: { code: target.code, bookmaker: target.bookmaker },
    rows, matchedCount: rows.length, sourceOnly, targetOnly,
    sourceTotalOdds: sourceTotal, targetTotalOdds: targetTotal,
    totalDifference,
    betterTotal: totalDifference > 0 ? 'target' : totalDifference < 0 ? 'source' : 'equal',
    returnPer1000: { source: round2(sourceTotal * 1000),
      target: round2(targetTotal * 1000),
      difference: round2((targetTotal - sourceTotal) * 1000) },
    lines, label: LABEL };
}
