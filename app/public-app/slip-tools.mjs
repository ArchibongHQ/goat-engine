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

// CP-13 plain words slip editing, on the same supplied-leg footing.
// The words are parsed by fixed rules, never by a model guessing: an
// instruction the rules do not know refuses the whole edit, so
// nothing is half applied. A leg switched to a new market does not
// keep its old price. Its odds go null and it is marked as needing
// a fresh price from the bookmaker, because copying the win price
// onto a double chance leg would be an invented price.
export const EDIT_INSTRUCTIONS = Object.freeze([
  'remove the risky games',
  'remove games above 2.5 odds',
  'switch wins to double chance',
  'remove leg 2',
  'keep only the first 3 legs',
  'chain steps with "and", for example: remove the risky games and switch wins to double chance',
]);
const EDIT_MAX_INSTRUCTION = 200;
const RISKY_ODDS = 2;
const WIN_MARKETS = ['1x2', '1 x 2', 'match winner', 'match result',
  'full time result', 'winner'];

function parseEditClause(clause) {
  if (/^(remove|drop|take out) (the )?risky( games| legs| picks)?$/.test(clause)) {
    return { type: 'remove_risky', threshold: RISKY_ODDS, strict: false };
  }
  let m = clause.match(/^remove (games|legs|picks) (above|over) (\d+(?:\.\d+)?)( odds)?$/);
  if (m) {
    const threshold = Number(m[3]);
    if (!(threshold > 1 && threshold <= 1000)) return { error: 'threshold_invalid' };
    return { type: 'remove_risky', threshold, strict: true };
  }
  if (/^(switch|change|turn) (the )?win( legs| picks| games)? to double chance$/.test(clause)
    || /^(switch|change|turn) (the )?wins to double chance$/.test(clause)) {
    return { type: 'switch_double_chance' };
  }
  m = clause.match(/^remove leg (\d+)$/);
  if (m) return { type: 'remove_leg', legNumber: Number(m[1]) };
  m = clause.match(/^keep( only)? the first (\d+) legs?$/)
    || clause.match(/^keep( only)? first (\d+) legs?$/);
  if (m) {
    const count = Number(m[2]);
    if (!Number.isInteger(count) || count < 1) return { error: 'keep_count_invalid' };
    return { type: 'keep_first', count };
  }
  return null;
}

// The double chance selection for a win leg, or null when the leg is
// not a plain win pick. Home and away get their 1X and X2 names; a
// named team keeps its name. Draws and goals picks are not wins.
function doubleChanceSelection(leg) {
  if (!WIN_MARKETS.includes(leg.market.toLowerCase().replace(/\s+/g, ' '))) return null;
  const sel = leg.selection.trim();
  const lower = sel.toLowerCase();
  if (lower === 'home' || sel === '1') return 'Home or Draw (1X)';
  if (lower === 'away' || sel === '2') return 'Draw or Away (X2)';
  if (['draw', 'x', 'yes', 'no'].includes(lower)) return null;
  if (/^(over|under|btts|both teams)/i.test(sel)) return null;
  const named = sel.match(/^(.+?) (win|wins|to win)$/i);
  return `${named ? named[1] : sel} or draw`;
}

export function editSlip(input = {}) {
  if (!input || typeof input !== 'object' || Array.isArray(input)) {
    return { ok: false, reason: 'slip_required' };
  }
  if (Object.keys(input).some((k) => !['code', 'legs', 'instruction'].includes(k))) {
    return { ok: false, reason: 'unknown_slip_fields' };
  }
  if (typeof input.instruction !== 'string' || !input.instruction.trim()) {
    return { ok: false, reason: 'instruction_required', supported: EDIT_INSTRUCTIONS };
  }
  if (input.instruction.length > EDIT_MAX_INSTRUCTION) {
    return { ok: false, reason: 'instruction_too_long', supported: EDIT_INSTRUCTIONS };
  }
  const slip = cleanSlip({ code: input.code, legs: input.legs });
  if (!slip.ok) return slip;
  const clauses = input.instruction.toLowerCase().trim().replace(/\.$/, '')
    .split(/\s*;\s*|\s+(?:and then|then|and)\s+/).map((c) => c.trim()).filter(Boolean);
  const operations = [];
  for (const clause of clauses) {
    const op = parseEditClause(clause);
    if (!op) {
      return { ok: false, reason: 'instruction_not_understood',
        clause, supported: EDIT_INSTRUCTIONS };
    }
    if (op.error) return { ok: false, reason: op.error, supported: EDIT_INSTRUCTIONS };
    operations.push(op);
  }
  if (!operations.length) {
    return { ok: false, reason: 'instruction_required', supported: EDIT_INSTRUCTIONS };
  }
  let legs = slip.legs.map((leg) => ({ ...leg }));
  const removed = [];
  const changes = [];
  for (const op of operations) {
    if (op.type === 'remove_risky') {
      const kept = [];
      for (const leg of legs) {
        const risky = leg.odds !== null
          && (op.strict ? leg.odds > op.threshold : leg.odds >= op.threshold);
        if (risky) {
          removed.push({ leg, reason: 'risky_odds',
            note: `Odds ${leg.odds.toFixed(2)} are at or above the risky line ${op.threshold.toFixed(2)}.` });
          changes.push(`Removed ${leg.game} (${leg.market}: ${leg.selection} @ ${leg.odds.toFixed(2)}), risky odds.`);
        } else kept.push(leg);
      }
      if (kept.length === legs.length) {
        changes.push(`No legs at or above ${op.threshold.toFixed(2)} odds, nothing removed.`);
      }
      legs = kept;
    } else if (op.type === 'switch_double_chance') {
      let switched = 0;
      legs = legs.map((leg) => {
        const selection = leg.odds === null ? null : doubleChanceSelection(leg);
        if (!selection) return leg;
        switched += 1;
        changes.push(`Switched ${leg.game} from ${leg.market}: ${leg.selection} to Double Chance: ${selection}. It needs a fresh price.`);
        return { ...leg, market: 'Double Chance', selection,
          odds: null, needsReprice: true };
      });
      if (!switched) changes.push('No win legs to switch, slip unchanged.');
    } else if (op.type === 'remove_leg') {
      if (!Number.isInteger(op.legNumber) || op.legNumber < 1
        || op.legNumber > legs.length) {
        return { ok: false, reason: 'leg_number_invalid', supported: EDIT_INSTRUCTIONS };
      }
      const [leg] = legs.splice(op.legNumber - 1, 1);
      removed.push({ leg, reason: 'removed_by_number',
        note: `Leg ${op.legNumber} removed as asked.` });
      changes.push(`Removed leg ${op.legNumber}: ${leg.game} (${leg.market}: ${leg.selection}).`);
    } else if (op.type === 'keep_first') {
      if (op.count >= legs.length) {
        changes.push(`Kept all ${legs.length} legs, nothing removed.`);
      } else {
        for (const leg of legs.slice(op.count)) {
          removed.push({ leg, reason: 'beyond_keep_count',
            note: `Only the first ${op.count} legs were kept.` });
          changes.push(`Removed ${leg.game} (${leg.market}: ${leg.selection}), beyond the first ${op.count} legs.`);
        }
        legs = legs.slice(0, op.count);
      }
    }
  }
  if (!legs.length) {
    return { ok: false, reason: 'no_legs_left', removed, changes,
      supported: EDIT_INSTRUCTIONS };
  }
  const needsRepriceCount = legs.filter((l) => l.odds === null).length;
  const total = needsRepriceCount ? null : totalOdds(legs);
  const lines = [
    ...legs.map((l, i) => `${i + 1}. ${l.game} - ${l.market}: ${l.selection} `
      + (l.odds === null ? '(needs a fresh price from the bookmaker)'
        : `@ ${l.odds.toFixed(2)}`)),
    total === null
      ? 'Total odds cannot be shown until every leg has a fresh price.'
      : `Total odds ${total.toFixed(2)}`,
  ];
  return { ok: true, code: null, sourceCode: slip.code,
    instruction: input.instruction.trim(), operations, legs,
    legCount: legs.length, totalOdds: total, needsRepriceCount,
    removed, changes, lines, label: LABEL };
}
