// CP-09 merge and CP-10 split, as leg tools. A booking code cannot
// be resolved or minted here yet, so the user supplies the legs and
// the result says so plainly. Nothing is stored and no bookmaker is
// called. Leg cleaning and validation reuse the share card
// allowlist, so account data cannot ride inside free text.
import { normalizeShareCard } from './share-card.mjs';
import { BOOKMAKER_WALL } from '../board-product/src/index.js';
import { stateCopy, codeFreshness } from '../qqueue/ux-eng-legal/src/states.mjs';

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
const STATUSES = ['scheduled', 'live', 'finished', 'postponed', 'cancelled', 'void'];
const VIEW_LEG_FIELDS = ['game', 'market', 'selection', 'odds', 'kickoff',
  'status', 'confidencePct'];
const round2 = (n) => Math.round(n * 100) / 100;

// BG-02 slip trimmer. The full slip win chance is the product of
// the confidence values already on the legs, the same confidencePct
// field the board and strategy builder carry. A leg with no
// confidence means no number is shown. Nothing is guessed from the
// odds. The label stays interim until calibration is fitted on
// scored days. A trim is suggested only on a long slip whose full
// chance is low, and the trimmed version keeps the strongest half.
export const TRIM_MIN_LEGS = 5;
export const TRIM_MAX_CHANCE_PCT = 25;
const CHANCE_LABEL = 'Interim chance from leg confidence, not fitted '
  + 'calibration yet. Every leg must land for the slip to win.';
const chancePct = (legs) => Math.round(
  legs.reduce((p, l) => p * (l.confidencePct / 100), 1) * 100 * 10000) / 10000;
const fmtPct = (n) => (n < 0.01 ? '<0.01' : String(round2(n)));

// Shared trimmer for every shipped slip shape: supplied legs carry
// game, board and strategy legs carry home, away and pick. One maths
// path, same thresholds. A leg with no valid confidence or odds
// means no number and no warning, never a guess from the odds.
export function slipTrimmer(legsIn) {
  const legs = Array.isArray(legsIn) ? legsIn : [];
  const usable = legs.length > 0 && legs.every((l) => l
    && typeof l.confidencePct === 'number'
    && Number.isFinite(l.confidencePct)
    && l.confidencePct > 0 && l.confidencePct <= 100
    && typeof l.odds === 'number' && Number.isFinite(l.odds) && l.odds > 1);
  const name = (l) => String(l.game
    || [l.home, l.away].filter(Boolean).join(' v ') || 'Leg')
    .replace(/[\u2014\u2013]/g, '-');
  const fullSlipWinChancePct = usable ? chancePct(legs) : null;
  const weakestLegs = usable
    ? [...legs].sort((a, b) => a.confidencePct - b.confidencePct)
      .slice(0, 3)
      .map((l) => ({ game: name(l), market: l.market ?? l.pick ?? null,
        selection: l.selection ?? l.outcome ?? null, odds: l.odds,
        confidencePct: l.confidencePct }))
    : [];
  const suggested = usable && legs.length >= TRIM_MIN_LEGS
    && fullSlipWinChancePct < TRIM_MAX_CHANCE_PCT;
  let trimmed = null;
  if (suggested) {
    const keep = Math.ceil(legs.length / 2);
    const strongest = new Set([...legs]
      .sort((a, b) => b.confidencePct - a.confidencePct).slice(0, keep));
    const kept = legs.filter((l) => strongest.has(l));
    trimmed = { legs: kept, legCount: kept.length,
      totalOdds: totalOdds(kept),
      fullSlipWinChancePct: chancePct(kept) };
  }
  const note = suggested
    ? 'Trimmed version keeps the strongest half of the legs. '
      + 'It is a shorter slip, not a safe slip. No code is minted here.'
    : 'No trim suggested for this slip.';
  const warning = suggested
    ? `Warning: this slip is long and fragile. ${legs.length} legs `
      + `at ${fmtPct(fullSlipWinChancePct)}% full slip win chance means `
      + 'one miss cuts the whole slip. Weakest legs: '
      + weakestLegs.map((l) =>
        `${l.game} (${fmtPct(l.confidencePct)}% confidence)`).join(', ')
      + `. Trimmed slip: ${trimmed.legCount} legs, full slip win chance `
      + `${fmtPct(trimmed.fullSlipWinChancePct)}% beside the original `
      + `${fmtPct(fullSlipWinChancePct)}%, total odds `
      + `${trimmed.totalOdds.toFixed(2)}. ${note} ${CHANCE_LABEL}`
    : null;
  return { suggested, fullSlipWinChancePct, weakestLegs, trimmed,
    note, warning, chanceLabel: CHANCE_LABEL };
}

// One supplied slip with optional kick off and status per leg. The
// share card allowlist still cleans game, market, selection and
// odds; kick off must parse as a date and status must be a known
// word, so free text cannot ride in through either field. A leg
// with no kick off or status says not supplied, never a guess.
function cleanViewSlip(slip) {
  if (!slip || typeof slip !== 'object' || Array.isArray(slip)) {
    return { ok: false, reason: 'slip_required' };
  }
  if (Object.keys(slip).some((k) => !['code', 'bookmaker', 'legs', 'referenceId', 'codeIssuedAt'].includes(k))) {
    return { ok: false, reason: 'unknown_slip_fields' };
  }
  let referenceId = null;
  if (slip.referenceId !== undefined && slip.referenceId !== null && slip.referenceId !== '') {
    if (typeof slip.referenceId !== 'string'
      || !/^[A-Za-z0-9-]{3,32}$/.test(slip.referenceId.trim())) {
      return { ok: false, reason: 'reference_invalid' };
    }
    referenceId = slip.referenceId.trim();
  }
  let codeIssuedAt = null;
  if (slip.codeIssuedAt !== undefined && slip.codeIssuedAt !== null && slip.codeIssuedAt !== '') {
    const when = new Date(slip.codeIssuedAt);
    if (typeof slip.codeIssuedAt !== 'string' || Number.isNaN(when.getTime())) {
      return { ok: false, reason: 'code_issued_at_invalid' };
    }
    codeIssuedAt = when.toISOString();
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
    let confidencePct = null;
    if (leg.confidencePct !== undefined && leg.confidencePct !== null) {
      if (typeof leg.confidencePct !== 'number'
        || !Number.isFinite(leg.confidencePct)
        || leg.confidencePct <= 0 || leg.confidencePct > 100) {
        return { ok: false, reason: 'confidence_invalid' };
      }
      confidencePct = leg.confidencePct;
    }
    extras.push({ kickoff, status, confidencePct });
  }
  const r = normalizeShareCard({ code: slip.code, bookmaker: slip.bookmaker,
    legs: legsIn.map(({ game, market, selection, odds }) =>
      ({ game, market, selection, odds })) });
  if (!r.ok) return r;
  const legs = r.card.legs.map((leg, i) => ({ ...leg, ...extras[i] }));
  return { ok: true, code: r.card.code, bookmaker: r.card.bookmaker, legs, referenceId, codeIssuedAt };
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

// Q92: one catalogue state as subscriber copy. Unknown states fail
// closed to a plain message with the same reference slot and next
// action shape, never a blank and never a thrown page.
export function renderStateNotice(key, reference = null, extra = {}) {
  let copy;
  try {
    copy = stateCopy(key, reference);
  } catch {
    copy = { title: 'Something needs attention.',
      next: 'Refresh to see the current board. If this stays, quote your reference ID for help.',
      reference: reference ?? null, footer: reference ? `Reference: ${reference}` : '' };
  }
  return { state: key, title: copy.title, next: copy.next,
    reference: copy.reference ?? null,
    footer: copy.footer || 'Reference: not supplied yet.',
    ...extra };
}

export function viewSlip(input = {}) {
  const slip = cleanViewSlip(input);
  if (!slip.ok) return slip;
  const total = totalOdds(slip.legs);
  const codeLine = slip.code
    ? `${slip.bookmaker ? `${slip.bookmaker} code` : 'Booking code'} ${slip.code}`
    : 'No booking code supplied';
  // BG-02: chance only when every leg carries confidence.
  const hasChance = slip.legs.every((l) => l.confidencePct !== null);
  const trimmer = slipTrimmer(slip.legs);
  const { fullSlipWinChancePct, weakestLegs, suggested, trimmed } = trimmer;
  const stateNotices = slip.legs.flatMap((l) => {
    const state = l.status === 'postponed' ? 'postponed'
      : ['void', 'cancelled'].includes(l.status) ? 'void_leg' : null;
    return state ? [renderStateNotice(state, slip.referenceId, { game: l.game })] : [];
  });
  if (slip.code && slip.codeIssuedAt
    && codeFreshness(Date.parse(slip.codeIssuedAt), Date.now()).expired) {
    stateNotices.push(renderStateNotice('code_expired', slip.referenceId));
  }
  const lines = [codeLine,
    ...slip.legs.flatMap((l, i) => [`${i + 1}. ${l.game}`,
      `${l.market}: ${l.selection} @ ${l.odds.toFixed(2)}`
        + (l.confidencePct !== null
          ? ` (${fmtPct(l.confidencePct)}% confidence)` : ''),
      kickoffLine(l)]),
    ...stateNotices.map((n) => `${n.title}${n.game ? ` (${n.game})` : ''} ${n.next} ${n.footer}`),
    `Total odds ${total.toFixed(2)}`,
    hasChance
      ? `Full slip win chance: ${fmtPct(fullSlipWinChancePct)}%. ${CHANCE_LABEL}`
      : 'Full slip win chance: not shown. A leg has no confidence, '
        + 'and no chance is guessed here.',
    ...(suggested ? [
      `Warning: this slip is long and fragile. ${slip.legs.length} legs `
        + `at ${fmtPct(fullSlipWinChancePct)}% full slip win chance means `
        + 'one miss cuts the whole slip.',
      'Weakest legs: ' + weakestLegs.map((l) =>
        `${l.game} (${fmtPct(l.confidencePct)}% confidence)`).join(', ') + '.',
      `Trimmed slip: ${trimmed.legCount} legs, full slip win chance `
        + `${fmtPct(trimmed.fullSlipWinChancePct)}% beside the original `
        + `${fmtPct(fullSlipWinChancePct)}%, total odds `
        + `${trimmed.totalOdds.toFixed(2)}. ${trimmer.note}`,
    ] : [])];
  return { ok: true, code: slip.code, bookmaker: slip.bookmaker,
    legs: slip.legs, legCount: slip.legs.length, totalOdds: total,
    fullSlipWinChancePct, chanceLabel: CHANCE_LABEL, trimmer, stateNotices,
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

// CP-14 slip photo input, on the same supplied footing as the tools
// above. No image reaches this server and no OCR runs here: the user
// pastes the text their phone read from the screenshot (or types it),
// and every selection is read back for confirmation before anything
// can convert. A line that cannot be read whole is named with the
// reason, never guessed. Nothing is stored, no bookmaker is called
// and no code is minted.
export const PHOTO_TEXT_MAX_CHARS = 8000;
export const PHOTO_TEXT_MAX_LINES = 60;
const PHOTO_LABEL = 'Read from photo text as supplied, not verified '
  + 'here. Confirm every leg against your screenshot before you '
  + 'convert or place. No booking code is minted here. '
  + 'Analysis only. Picks can lose. 18+';
// Header and footer lines a screenshot carries around the legs.
const PHOTO_NOISE = /^(bet slip|betslip|my bets?|selections?|stake|potential (win|return|payout)|total stake|bonus|placed|status|date|time|sport|football|accumulator|acca|singles?|system bet)\b/i;

export function parseSlipPhotoText(input = {}) {
  if (Object.keys(input).some((k) => !['text', 'bookmaker'].includes(k))) {
    return { ok: false, reason: 'unknown_fields' };
  }
  const text = typeof input.text === 'string' ? input.text : '';
  if (!text.trim()) return { ok: false, reason: 'photo_text_required' };
  if (text.length > PHOTO_TEXT_MAX_CHARS) {
    return { ok: false, reason: 'photo_text_too_long' };
  }
  const rawLines = text.split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
  if (rawLines.length > PHOTO_TEXT_MAX_LINES) {
    return { ok: false, reason: 'too_many_lines' };
  }
  let code = null;
  let totalOddsRead = null;
  const legs = [];
  const unresolved = [];
  const seen = new Set();
  for (const line of rawLines) {
    const codeMatch = line.match(/^(?:booking code|bet code|code)\s*[:#]?\s*([A-Za-z0-9-]{3,32})$/i);
    if (codeMatch) { code = codeMatch[1]; continue; }
    const totalMatch = line.match(/^total odds\s*[:#]?\s*(\d+(?:\.\d+)?)$/i);
    if (totalMatch) { totalOddsRead = Number(totalMatch[1]); continue; }
    if (PHOTO_NOISE.test(line)) continue;
    // Game, then market and selection, then the price after @.
    // The market part is optional in the read, never invented: a leg
    // without it comes back flagged and stays out of readyLegs.
    const m = line.match(/^(.+?)\s*[-|]\s*(?:([^:@]+?)\s*:\s*)?([^@]+?)\s*@\s*(\d+(?:\.\d+)?)$/);
    if (!m) {
      unresolved.push({ line, reason: /@\s*\d/.test(line)
        ? 'selection_not_read' : 'odds_not_read',
        note: 'This line could not be read whole. Check it against '
          + 'the screenshot and add the leg by hand.' });
      continue;
    }
    const game = m[1].trim();
    const market = m[2] ? m[2].trim() : null;
    const selection = m[3].trim();
    const odds = Number(m[4]);
    if (!/\bv(s\.?|ersus)?\b/i.test(game)) {
      unresolved.push({ line, reason: 'game_not_read',
        note: 'No two teams could be read on this line. Check it '
          + 'against the screenshot and add the leg by hand.' });
      continue;
    }
    if (!(odds > 1) || odds > 1000) {
      unresolved.push({ line, reason: 'odds_not_read',
        note: 'The price on this line does not read as odds. Check '
          + 'it against the screenshot.' });
      continue;
    }
    const leg = { game, market, selection, odds,
      confidence: market ? 'high' : 'low',
      needsConfirmation: !market,
      ...(market ? {} : { note: 'Market was not read from the photo. '
        + 'Add the market before this leg can convert.' }) };
    const dupKey = key({ game, market: market || '', selection });
    if (seen.has(dupKey)) {
      unresolved.push({ line, reason: 'duplicate',
        note: 'Same game, market and selection already read above. '
          + 'The first read is kept.' });
      continue;
    }
    seen.add(dupKey);
    legs.push(leg);
  }
  if (!legs.length) {
    return { ok: false, reason: 'no_selections_read', code,
      totalOddsRead, unresolved, label: PHOTO_LABEL };
  }
  // Ready legs pass the share card allowlist, so account data in the
  // pasted text is stripped the same way as every other slip tool.
  const readyIn = legs.filter((l) => !l.needsConfirmation)
    .map(({ game, market, selection, odds }) =>
      ({ game, market, selection, odds }));
  let readyLegs = [];
  if (readyIn.length) {
    const r = normalizeShareCard({ code, bookmaker: input.bookmaker,
      legs: readyIn });
    if (!r.ok) return { ok: false, reason: r.reason, unresolved,
      label: PHOTO_LABEL };
    readyLegs = r.card.legs;
  }
  const computedTotalOdds = readyLegs.length
    ? totalOdds(readyLegs) : null;
  const totalOddsMismatch = totalOddsRead !== null
    && computedTotalOdds !== null
    && Math.abs(totalOddsRead - computedTotalOdds) > 0.02;
  const lines = [
    code ? `Booking code read: ${code}` : 'No booking code read',
    ...legs.map((l, i) => `${i + 1}. ${l.game} - `
      + `${l.market ? `${l.market}: ` : 'market not read, '}`
      + `${l.selection} @ ${l.odds.toFixed(2)}`
      + `${l.needsConfirmation ? ' (check this leg)' : ''}`),
    ...(computedTotalOdds !== null
      ? [`Total odds on ready legs ${computedTotalOdds.toFixed(2)}`] : []),
    ...(totalOddsMismatch
      ? [`Total odds read from the photo was ${totalOddsRead.toFixed(2)}, `
        + 'which does not match the ready legs. A leg may be missing '
        + 'or misread.'] : []),
    ...unresolved.map((u) => `Not read: ${u.line} (${u.reason}). ${u.note}`),
  ];
  return { ok: true, code, bookmaker: input.bookmaker || null,
    legs, readyLegs, legCount: legs.length,
    readyCount: readyLegs.length,
    needsConfirmationCount: legs.length - readyLegs.length,
    unresolved, totalOddsRead, computedTotalOdds, totalOddsMismatch,
    lines, label: PHOTO_LABEL };
}

// CP-23 bulk and tipster fan out, on the same supplied-leg footing.
// One slip in, a pack out: one share card payload per listed
// bookmaker, plus ready to paste Telegram, WhatsApp and X text.
// No code is minted for any target, so the only code in the pack
// is the source code the tipster supplied, carried on the source
// bookmaker alone. Betway conversion stays refused, with no link offered. Nothing is stored and no
// bookmaker is called. The bookmaker list is the same wall the
// coverage page reads, so the pack can never name a route the
// product does not list.
export const FANOUT_BOOKMAKERS = Object.freeze(
  BOOKMAKER_WALL.map((b) => b.name));
const FANOUT_LABEL = 'Legs and odds as supplied, not verified '
  + 'here. No booking code is minted here: only the source code '
  + 'you supplied is carried, on its own bookmaker. Every other '
  + 'bookmaker entry is a share card and text to build from, not '
  + 'a loadable code. Betway conversion is refused and no Betway link is offered. Check every leg and '
  + 'price on the bookmaker before you place or post. '
  + 'Analysis only. Picks can lose. 18+';

export function tipsterFanOut(input = {}) {
  if (!input || typeof input !== 'object' || Array.isArray(input)) {
    return { ok: false, reason: 'slip_required' };
  }
  if (Object.keys(input).some((k) => !['code', 'bookmaker', 'title',
    'legs', 'targets'].includes(k))) {
    return { ok: false, reason: 'unknown_fields' };
  }
  let targets = [...FANOUT_BOOKMAKERS];
  if (input.targets !== undefined) {
    if (!Array.isArray(input.targets) || !input.targets.length
      || input.targets.length > FANOUT_BOOKMAKERS.length) {
      return { ok: false, reason: 'targets_invalid' };
    }
    targets = [];
    for (const t of input.targets) {
      const hit = typeof t === 'string' && FANOUT_BOOKMAKERS.find(
        (name) => name.toLowerCase() === t.trim().toLowerCase());
      if (!hit) {
        return { ok: false, reason: 'unknown_bookmaker',
          bookmaker: typeof t === 'string' ? t.trim().slice(0, 40) : null,
          listed: [...FANOUT_BOOKMAKERS] };
      }
      if (!targets.includes(hit)) targets.push(hit);
    }
  }
  const r = normalizeShareCard({ title: input.title,
    bookmaker: input.bookmaker, code: input.code, legs: input.legs });
  if (!r.ok) return r;
  const { title, bookmaker: sourceBookmaker, code, legs, totalOdds: total } = r.card;
  const seen = new Set();
  for (const leg of legs) {
    if (seen.has(key(leg))) return { ok: false, reason: 'duplicate_leg' };
    seen.add(key(leg));
  }
  const isSource = (name) => Boolean(sourceBookmaker)
    && name.toLowerCase() === sourceBookmaker.toLowerCase();
  const entries = targets.map((name) => {
    const source = isSource(name);
    const refused = name === 'Betway' && !source;
    const entryCode = source ? code : null;
    const card = normalizeShareCard({ title, bookmaker: name,
      code: entryCode || undefined, legs });
    return { bookmaker: name,
      role: source ? 'source' : refused ? 'refused' : 'conversion-target',
      code: entryCode, codeMinted: false,
      status: source && code ? 'source-code-as-supplied'
        : refused ? 'refused' : 'code-not-minted',
      note: source && code
        ? 'Your supplied code, as supplied. Not verified here.'
        : refused
          ? 'Betway conversion is refused and no Betway link is offered. No conversion runs to Betway here.'
          : 'No code is minted here yet. Build this slip from the legs, or convert it when the route is proven.',
      shareCard: { title, bookmaker: name, code: entryCode, legs },
      shareCardLines: card.ok ? card.card.lines : [] };
  });
  const legLines = legs.map((l, i) => `${i + 1}. ${l.game} - `
    + `${l.market}: ${l.selection} @ ${l.odds.toFixed(2)}`);
  const entryLine = (e) => e.status === 'source-code-as-supplied'
    ? `${e.bookmaker}: code ${e.code} (as supplied, not verified)`
    : e.status === 'refused'
      ? `${e.bookmaker}: conversion refused, no link offered`
      : `${e.bookmaker}: code not minted yet, build from the legs above`;
  const body = [title, ...legLines, `Total odds ${total.toFixed(2)}`,
    ...entries.map(entryLine),
    'Odds as supplied. Check the price before you place. Picks can lose. 18+'];
  const telegramText = body.join('\n');
  const whatsappText = [`*${title}*`, ...body.slice(1)].join('\n');
  // X text stays inside one post: legs drop from the end with a
  // count named, the total and the warning never drop.
  const xTail = [`Total odds ${total.toFixed(2)}`,
    ...(code && sourceBookmaker
      ? [`${sourceBookmaker} code ${code} (as supplied)`] : []),
    'Odds as supplied, check before you place. Picks can lose. 18+'];
  let xLegs = [...legLines];
  let xText = [title, ...xLegs, ...xTail].join('\n');
  while (xText.length > 280 && xLegs.length > 1) {
    xLegs = xLegs.slice(0, -1);
    xText = [title, ...xLegs,
      `+${legLines.length - xLegs.length} more legs`, ...xTail].join('\n');
  }
  if (xText.length > 280) {
    xText = [title.slice(0, 60),
      `${legs.length} legs, total odds ${total.toFixed(2)}`,
      ...xTail.slice(1)].join('\n').slice(0, 280);
  }
  return { ok: true, title, sourceBookmaker: sourceBookmaker || null,
    sourceCode: code, legs, legCount: legs.length, totalOdds: total,
    entries, entryCount: entries.length, failures: [],
    texts: { telegram: telegramText, whatsapp: whatsappText, x: xText },
    label: FANOUT_LABEL };
}

// CP-26 research and margin transparency, on supplied prices. One
// market, priced at listed bookmakers, comes back ranked by what
// the margin costs per 1,000 naira, with the method and source
// stated so the page can be published as a data story. Prices are
// never fetched here, so every quote is labelled as supplied and
// not verified. Nothing is stored and no bookmaker is called.
// Text cleaning reuses the share card allowlist, the same as the
// slip tools above, so account data cannot ride in free text.
export const MARGIN_MAX_QUOTES = 9;
export const MARGIN_MAX_OUTCOMES = 6;
const MARGIN_LABEL = 'Prices as supplied, not verified here and '
  + 'not fetched from the bookmaker. Margin is worked out from '
  + 'the prices you gave, so a wrong price gives a wrong margin. '
  + 'Check the live price before you place. '
  + 'Analysis only. Picks can lose. 18+';
const round4 = (n) => Math.round(n * 10000) / 10000;

export function marginTransparency(input = {}) {
  if (!input || typeof input !== 'object' || Array.isArray(input)) {
    return { ok: false, reason: 'quotes_required' };
  }
  if (Object.keys(input).some((k) => !['game', 'market', 'quotes'].includes(k))) {
    return { ok: false, reason: 'unknown_fields' };
  }
  const quotesIn = Array.isArray(input.quotes) ? input.quotes : [];
  if (!quotesIn.length) return { ok: false, reason: 'quotes_required' };
  if (quotesIn.length > MARGIN_MAX_QUOTES) {
    return { ok: false, reason: 'too_many_quotes' };
  }
  const quotes = [];
  const seenBooks = new Set();
  let selectionSet = null;
  for (const quote of quotesIn) {
    if (!quote || typeof quote !== 'object' || Array.isArray(quote)) {
      return { ok: false, reason: 'quotes_required' };
    }
    if (Object.keys(quote).some((k) => !['bookmaker', 'outcomes'].includes(k))) {
      return { ok: false, reason: 'unknown_quote_fields' };
    }
    const bookmaker = typeof quote.bookmaker === 'string'
      && FANOUT_BOOKMAKERS.find(
        (name) => name.toLowerCase() === quote.bookmaker.trim().toLowerCase());
    if (!bookmaker) {
      return { ok: false, reason: 'unknown_bookmaker',
        bookmaker: typeof quote.bookmaker === 'string'
          ? quote.bookmaker.trim().slice(0, 40) : null,
        listed: [...FANOUT_BOOKMAKERS] };
    }
    if (seenBooks.has(bookmaker)) {
      return { ok: false, reason: 'duplicate_bookmaker', bookmaker };
    }
    seenBooks.add(bookmaker);
    const outcomesIn = Array.isArray(quote.outcomes) ? quote.outcomes : [];
    if (outcomesIn.length < 2) {
      return { ok: false, reason: 'outcomes_required', bookmaker };
    }
    if (outcomesIn.length > MARGIN_MAX_OUTCOMES) {
      return { ok: false, reason: 'too_many_outcomes', bookmaker };
    }
    for (const o of outcomesIn) {
      if (!o || typeof o !== 'object' || Array.isArray(o)
        || Object.keys(o).some((k) => !['selection', 'odds'].includes(k))) {
        return { ok: false, reason: 'unknown_outcome_fields', bookmaker };
      }
    }
    // Clean game, market, selection and odds through the share
    // card allowlist, one leg per outcome.
    const r = normalizeShareCard({ bookmaker, legs: outcomesIn.map((o) => ({
      game: input.game, market: input.market,
      selection: o.selection, odds: o.odds })) });
    if (!r.ok) return { ok: false, reason: r.reason, bookmaker };
    const outcomes = r.card.legs.map((leg) => ({
      selection: leg.selection, odds: leg.odds }));
    const names = outcomes.map((o) => o.selection.toLowerCase());
    if (new Set(names).size !== names.length) {
      return { ok: false, reason: 'duplicate_selection', bookmaker };
    }
    const sorted = [...names].sort().join('|');
    if (selectionSet === null) selectionSet = sorted;
    else if (sorted !== selectionSet) {
      return { ok: false, reason: 'selections_mismatch', bookmaker,
        note: 'Every bookmaker must price the same selections, '
          + 'or the margins are not like for like.' };
    }
    const overround = outcomes.reduce((s, o) => s + 1 / o.odds, 0);
    const costPer1000 = round2(1000 * (1 - 1 / overround));
    quotes.push({ bookmaker,
      game: r.card.legs[0].game, market: r.card.legs[0].market,
      overround: round4(overround),
      marginPercent: round2((overround - 1) * 100),
      costPer1000, returnPer1000: round2(1000 - costPer1000),
      outcomes: outcomes.map((o) => ({ ...o,
        impliedProbability: round4(1 / o.odds),
        fairProbability: round4((1 / o.odds) / overround),
        fairOdds: round2(o.odds * overround) })) });
  }
  quotes.sort((a, b) => a.costPer1000 - b.costPer1000);
  const cheapestCost = quotes[0].costPer1000;
  for (const q of quotes) {
    q.extraCostPer1000 = round2(q.costPer1000 - cheapestCost);
  }
  const { game, market } = quotes[0];
  const lines = [
    `${game} - ${market}: what the margin costs`,
    ...quotes.map((q, i) => `${i + 1}. ${q.bookmaker}: margin `
      + `${q.marginPercent.toFixed(2)}%, `
      + (q.costPer1000 < 0
        ? `pays back ₦${Math.abs(q.costPer1000).toFixed(2)} more than `
          + 'the stake per ₦1,000 staked across the market, so check '
          + 'the prices you supplied'
        : `costs ₦${q.costPer1000.toFixed(2)} `
          + 'per ₦1,000 staked across the market')
      + `${q.extraCostPer1000 > 0
        ? `, ₦${q.extraCostPer1000.toFixed(2)} more than ${quotes[0].bookmaker}`
        : ', the cheapest here'}.`),
    'Method: add 1 divided by the odds for every outcome. That '
      + 'total is the overround. The share kept back on a balanced '
      + 'book is 1 minus 1 divided by the overround, and that share '
      + 'of ₦1,000 is the cost above. Fair odds take the margin out.',
    'Source: prices as supplied by the reader, not fetched and '
      + 'not verified here.',
  ];
  return { ok: true, game, market, quotes, quoteCount: quotes.length,
    cheapest: quotes[0].bookmaker,
    method: 'Overround is the sum of 1 divided by the odds for '
      + 'every outcome. Cost per ₦1,000 is 1000 times 1 minus 1 '
      + 'divided by the overround. Fair probability is the implied '
      + 'probability divided by the overround, and fair odds are '
      + 'the book price times the overround.',
    source: 'Prices as supplied by the reader for one market at '
      + 'listed bookmakers. Not fetched, not verified here.',
    lines, label: MARGIN_LABEL };
}

// CP-25 most loaded codes of the day, converted, on supplied
// slips only. Nothing is fetched from a bookmaker popular list:
// the terms check for that source is still owed, so the morning
// list is built from slips and load counts a person supplies,
// ranked by loads, each one labelled as another player's slip
// and never a Defter pick. Conversion reuses the CP-23 fan out
// pack, so no code is minted and Betway conversion stays refused, with no link offered. Nothing
// is stored and no bookmaker is called.
export const POPULAR_MAX_SLIPS = 20;
export const POPULAR_MAX_LOADS = 10_000_000;
const POPULAR_LABEL = 'Codes, legs, odds and load counts as '
  + 'supplied, not verified here and not fetched from a '
  + 'bookmaker list. Popularity is not a sign a slip will win. '
  + 'These are other players slips, not Defter picks. No '
  + 'booking code is minted here. Check every leg and price on '
  + 'the bookmaker before you place. Analysis only. Picks can '
  + 'lose. 18+';
const POPULAR_SLIP_LABEL = 'Other player slip, not a Defter pick. '
  + 'Loads as supplied, not verified.';

export function popularCodes(input = {}) {
  if (!input || typeof input !== 'object' || Array.isArray(input)) {
    return { ok: false, reason: 'slips_required' };
  }
  if (Object.keys(input).some((k) => !['date', 'slips'].includes(k))) {
    return { ok: false, reason: 'unknown_fields' };
  }
  let date = null;
  if (input.date !== undefined) {
    const m = typeof input.date === 'string'
      && input.date.match(/^(\d{4})-(\d{2})-(\d{2})$/);
    const parsed = m && new Date(`${input.date}T00:00:00Z`);
    if (!m || Number.isNaN(parsed.getTime())
      || parsed.toISOString().slice(0, 10) !== input.date) {
      return { ok: false, reason: 'date_invalid' };
    }
    date = input.date;
  }
  const slipsIn = Array.isArray(input.slips) ? input.slips : [];
  if (!slipsIn.length) return { ok: false, reason: 'slips_required' };
  if (slipsIn.length > POPULAR_MAX_SLIPS) {
    return { ok: false, reason: 'too_many_slips' };
  }
  const slips = [];
  const seenCodes = new Set();
  for (let i = 0; i < slipsIn.length; i += 1) {
    const slip = slipsIn[i];
    if (!slip || typeof slip !== 'object' || Array.isArray(slip)) {
      return { ok: false, reason: 'slips_required', slipIndex: i };
    }
    if (Object.keys(slip).some((k) => !['code', 'bookmaker',
      'loads', 'legs'].includes(k))) {
      return { ok: false, reason: 'unknown_slip_fields', slipIndex: i };
    }
    if (!Number.isInteger(slip.loads) || slip.loads < 1
      || slip.loads > POPULAR_MAX_LOADS) {
      return { ok: false, reason: 'loads_invalid', slipIndex: i };
    }
    const bookmaker = typeof slip.bookmaker === 'string'
      && FANOUT_BOOKMAKERS.find(
        (name) => name.toLowerCase() === slip.bookmaker.trim().toLowerCase());
    if (!bookmaker) {
      return { ok: false, reason: 'unknown_bookmaker', slipIndex: i,
        bookmaker: typeof slip.bookmaker === 'string'
          ? slip.bookmaker.trim().slice(0, 40) : null,
        listed: [...FANOUT_BOOKMAKERS] };
    }
    if (typeof slip.code !== 'string' || !slip.code.trim()) {
      return { ok: false, reason: 'code_required', slipIndex: i };
    }
    const codeKey = `${bookmaker.toLowerCase()}|${slip.code.trim().toLowerCase()}`;
    if (seenCodes.has(codeKey)) {
      return { ok: false, reason: 'duplicate_code', slipIndex: i };
    }
    seenCodes.add(codeKey);
    const pack = tipsterFanOut({ title: 'Popular slip', bookmaker,
      code: slip.code, legs: slip.legs });
    if (!pack.ok) return { ...pack, slipIndex: i };
    slips.push({ label: POPULAR_SLIP_LABEL,
      sourceBookmaker: bookmaker, sourceCode: pack.sourceCode,
      loads: slip.loads, loadsVerified: false,
      legs: pack.legs, legCount: pack.legCount,
      totalOdds: pack.totalOdds,
      conversions: pack.entries.map(({ shareCard, shareCardLines,
        ...entry }) => entry) });
  }
  // Most loaded first. Equal loads keep the order supplied, so
  // the ranking never invents a tie break the source did not give.
  slips.sort((a, b) => b.loads - a.loads);
  slips.forEach((s, i) => { s.rank = i + 1; });
  const lines = [
    `Most loaded codes${date ? ` for ${date}` : ''}, as supplied`,
    ...slips.map((s) => `${s.rank}. ${s.sourceBookmaker} code `
      + `${s.sourceCode}: ${s.loads.toLocaleString('en-NG')} loads `
      + `as supplied, ${s.legCount} legs, total odds `
      + `${s.totalOdds.toFixed(2)}. Other player slip, not a `
      + 'Defter pick.'),
    'Load counts are as supplied, not verified and not fetched '
      + 'from a bookmaker list. Popularity is not a sign a slip '
      + 'will win.',
  ];
  return { ok: true, date, slips, slipCount: slips.length,
    source: 'Popular slips and load counts as supplied by the '
      + 'reader. Not fetched from a bookmaker list, not verified '
      + 'here. The bookmaker terms check for a fetched list is '
      + 'still owed.',
    lines, label: POPULAR_LABEL };
}
