// CP-05 Telegram converter bot core: parse a /convert command, run
// the same local conversion shape the web guest and fan-out tools
// run, and render the reply. Local stub adapters make no live
// bookmaker call and mint no code, so the reply is a per-leg report
// with skipped reasons, never a fake code. A pasted booking code
// cannot be resolved to legs offline; that stays gated on the live,
// counsel-cleared adapters (CP-01), and the reply says so.
import { createMappingTable } from './mapping.js';
import { createAdapterRegistry, createLocalStubAdapter } from './adapter.js';
import { createConversionService, createQuotaLedger } from './service.js';

export const CONVERT_SOURCE = 'SportyBet';
// Proven wording lives in PROVEN_WORDING (spike.js): SportyBet
// source, 6 local shape targets, Betway refused, 0 live proven.
// The wall is
// SportyBet (source), these six adapter targets, and Betway
// refused. Keep in step with BOOKMAKER_WALL in board-product.
export const CONVERT_TARGETS = Object.freeze(
  ['Bet9ja', '1xBet', 'BetKing', 'MSport', 'Betano', 'Premier Bet']);
const KNOWN = [...CONVERT_TARGETS, 'Betway', CONVERT_SOURCE]
  .sort((a, b) => b.length - a.length);
const MAX_LEGS = 50;

export function convertUsage() {
  return 'Convert a SportyBet slip from Telegram. Send the target '
    + 'bookmaker, then one leg per line as fixture | market | selection:\n'
    + '/convert Bet9ja\nsr:match:101 | 1x2 | Home\nsr:match:102 | 1x2 | Away\n'
    + `Targets: ${CONVERT_TARGETS.join(', ')}. Betway conversion is refused and no Betway link is offered. `
    + 'Conversion quota is charged on any attempt, including failed '
    + 'or partial. 18+ only.';
}

// Returns { ok: true, target, legs } or { ok: false, reason }.
// Reasons are refused before any quota moves by the caller.
export function parseConvertCommand(text) {
  const body = String(text || '').trim();
  const head = body.match(/^\/convert(?:@\w+)?(?:\s+([\s\S]*))?$/i);
  if (!head || !head[1]?.trim()) return { ok: false, reason: 'usage' };
  const rest = head[1].trim();
  const target = KNOWN.find((name) => {
    const flat = name.replace(/\s+/g, '');
    return new RegExp(`^(${name.replace(/\s+/g, '\\s+')}|${flat})(\\s|$)`, 'i').test(rest);
  });
  if (!target) return { ok: false, reason: 'unknown_bookmaker' };
  if (target === 'Betway') return { ok: false, reason: 'target_refused' };
  if (target === CONVERT_SOURCE) return { ok: false, reason: 'target_is_source' };
  const after = rest.replace(
    new RegExp(`^(${target.replace(/\s+/g, '\\s+')}|${target.replace(/\s+/g, '')})\\s*`, 'i'), '');
  if (!after) return { ok: false, reason: 'usage' };
  // One bare token with no leg separator reads as a pasted code.
  if (!after.includes('|') && !/\s/.test(after)) {
    return { ok: false, reason: 'code_resolution_owed' };
  }
  const lines = after.split(/[\n;]+/).map((l) => l.trim()).filter(Boolean);
  if (!lines.length) return { ok: false, reason: 'usage' };
  if (lines.length > MAX_LEGS) return { ok: false, reason: 'too_many_legs' };
  const legs = [];
  for (const line of lines) {
    const parts = line.split('|').map((p) => p.trim());
    if (parts.length !== 3 || parts.some((p) => !p || p.length > 120)) {
      return { ok: false, reason: 'leg_format' };
    }
    legs.push({ fixtureId: parts[0], market: parts[1], selection: parts[2] });
  }
  return { ok: true, target, legs };
}

// Same mapping and registry construction as the web product shape:
// only 1x2 carries today, stub catalogues list no market, so every
// leg reports its reason. Caller charges quota once per attempt;
// attemptDirection moves no quota inside the service.
export function createLocalTelegramConverter() {
  const mappingTable = createMappingTable({ version: 1, entries: CONVERT_TARGETS
    .map((name) => ({ sourceBookmaker: CONVERT_SOURCE, targetBookmaker: name,
      sourceMarket: '1x2', targetMarket: '1x2', equivalence: 'exact', flags: [] })) });
  const registry = createAdapterRegistry();
  for (const name of CONVERT_TARGETS) {
    registry.register(createLocalStubAdapter({ bookmaker: name, availableMarkets: [] }));
  }
  const service = createConversionService({ mappingTable, registry,
    quotaLedger: createQuotaLedger({}), sleeper: async () => {}, minDelayMs: 0 });
  return ({ target, legs }) => service.attemptDirection(
    { sourceBookmaker: CONVERT_SOURCE, targetBookmaker: target, legs });
}

const REASON_TEXT = {
  'market-unavailable': 'the target does not list this market in the local catalogue',
  'no-equivalent-market': 'no equivalent market on the target',
  'not-equivalent': 'the nearest market is not equivalent, so it is not substituted',
  'adapter-not-available': 'no adapter for this target yet',
  'adapter-killed': 'this target is switched off right now',
};

export function formatConvertReply(result, { quotaLine = '' } = {}) {
  const head = `Conversion to ${result.targetBookmaker}: ${result.status}.`;
  const foot = ['No code was minted here. The local adapters make no live '
    + 'bookmaker call, and odds may differ on the target. Proven '
    + 'wording: SportyBet is the source. 6 conversion targets are built in local shape only: Bet9ja, 1xBet, BetKing, MSport, Betano and Premier Bet. Betway is listed, conversion to Betway is refused and no Betway link is offered. 0 live routes are proven.',
    ...(quotaLine ? [quotaLine] : []),
    '18+ only. Analysis is not a promise of winnings.'];
  const legLines = (result.legs || []).map((leg) => {
    if (leg.ok) return `Carries over: ${leg.fixtureId} ${leg.selection} (${leg.targetMarket}).`;
    const reasons = [...new Set(leg.flags.map((f) => REASON_TEXT[f]).filter(Boolean))];
    return `Skipped: ${leg.fixtureId} ${leg.market} ${leg.selection}`
      + (reasons.length ? `, ${reasons.join('; ')}.` : '.');
  });
  // One Telegram message holds 4096 characters. List legs while
  // they fit and summarise the rest with a count, never cut the
  // honest footer.
  const lines = [head];
  let used = head.length + foot.join('\n').length + 2;
  let listed = 0;
  for (const line of legLines) {
    if (used + line.length + 1 > 4000) break;
    lines.push(line);
    used += line.length + 1;
    listed += 1;
  }
  if (listed < legLines.length) {
    lines.push(`...and ${legLines.length - listed} more legs not listed here.`);
  }
  return [...lines, ...foot].join('\n');
}
