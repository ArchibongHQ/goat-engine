// Board feed: daily bundle into the dashboard, local beta.
// Reads the delivered run folder (codes.json + verdicts.json) from
// GOAT_BOARD_DIR, or the newest daily-runs date with a final-* run.
// Honest states only: missing or withheld board returns empty with a
// reason, never invented picks, codes or wins. Feeling Lucky is
// WhatsApp only and is never served in app, dashboard or chat.
import { existsSync, readFileSync, readdirSync, statSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { CATEGORY_DEFS } from '../board-product/src/index.js';

// Approved 13 user categories only. Shadow and retired rows are stripped
// and reported without a code. Overnight is an early Odogwu row only.
const SHADOW_DEFS = [['xg_10', 'xG 10'], ['nonsenior', 'NONSENIOR']];
const RETIRED_DEFS = [['three_odds', '3 odds'], ['hundred_odds', '100 odds'],
  ['thousand_odds', '1000 odds'], ['twenty_thousand_odds', '20,000 odds'],
  ['defensible_10', 'Defensible 10'], ['match_result_10', 'Match result 10'],
  ['top_5', 'Top 5']];
const ALL_DEFS = [
  ...CATEGORY_DEFS.map((c) => [c.category, c.name, 'user']),
  ...SHADOW_DEFS.map(([a, b]) => [a, b, 'shadow']),
  ['overnight', 'Overnight', 'early'],
  ...RETIRED_DEFS.map(([a, b]) => [a, b, 'retired']),
];
const norm = (v) => String(v ?? '').toLowerCase().replace(/[^a-z0-9]/g, '');
function resolveDef(entry) {
  if (!entry || typeof entry !== 'object') return null;
  return ALL_DEFS.find(([id]) => entry.category && norm(entry.category) === norm(id))
    ?? ALL_DEFS.find(([, name]) => {
      const label = entry.display_name ?? entry.name;
      return label && norm(label) === norm(name);
    }) ?? null;
}
const strippedRow = ([category, name, kind]) => ({ category, name, code: null,
  status: `${kind}-stripped`,
  label: 'Stripped and reported here. Never counted, never shown with a code.' });

const clean = (v) => typeof v === 'string' ? v.replace(/[\u2014\u2013]/g, '-') : v;

// CP-08: named risk bands. The band names the slip shape and its
// target odds, nothing more. Specialist slips have no fixed odds
// band and say so. No band is safe and none is a promise.
const RISK_BANDS = {
  steady_2: ['lower', 'Lower risk band', 'about 2 odds'],
  steady_5: ['lower', 'Lower risk band', 'about 5 odds'],
  banker_treble: ['lower', 'Lower risk band', 'short treble, no fixed odds band'],
  bold_10: ['mid', 'Mid risk band', 'about 10 odds'],
  bold_20: ['mid', 'Mid risk band', 'about 20 odds'],
  long_50: ['high', 'High risk band', 'about 50 odds'],
  long_100: ['high', 'High risk band', 'about 100 odds or more'],
  goal_rush: ['specialist', 'Specialist risk band', 'specialist market, no fixed odds band'],
  corners_10: ['specialist', 'Specialist risk band', 'specialist market, no fixed odds band'],
  halves_10: ['specialist', 'Specialist risk band', 'specialist market, no fixed odds band'],
  value_picks: ['specialist', 'Specialist risk band', 'specialist market, no fixed odds band'],
  clean_sheet: ['specialist', 'Specialist risk band', 'specialist market, no fixed odds band'],
  lottery_ticket: ['lottery', 'Lottery risk band', 'long slip, honest hit rate is low'],
  overnight: ['early', 'Early risk band', 'early board, no fixed odds band'],
};
export function riskBandFor(category) {
  const band = RISK_BANDS[category];
  return band ? { riskLevel: band[0], riskLabel: band[1], oddsBand: band[2] } : null;
}
export const RISK_NOTE = 'Risk bands name the slip shape and target odds only. '
  + 'Every slip can lose, lower bands included. A band is not a promise.';

// Promise 4: pick explanation from bundle fields only. Probability is the
// bundle confidence, value is the bundle lower-bound EV, story is the
// bundle rationale. Absent fields stay null and are named, never filled.
export function explainPick(f) {
  const probabilityPct = num(f?.confidencePct);
  const lowerBoundEv = num(f?.lbEv);
  const story = clean(f?.rationale || null);
  const alternative = clean(f?.runnerUp || null);
  const missing = [
    ...(probabilityPct === null ? ['probability'] : []),
    ...(lowerBoundEv === null ? ['lowerBoundEv'] : []),
    ...(story ? [] : ['story']),
  ];
  return {
    probabilityPct, lowerBoundEv, story, alternative,
    odds: num(f?.odds), missing,
    note: missing.length
      ? `Not publicly available in today's bundle: ${missing.join(', ')}. Nothing is estimated to fill the gap.`
      : 'Probability, value and story come from today bundle fields only.',
  };
}
const num = (v) => typeof v === 'number' && Number.isFinite(v) ? v : null;

export function findBoardDir(env = process.env) {
  if (env.GOAT_BOARD_DIR) return env.GOAT_BOARD_DIR;
  const runs = join(dirname(fileURLToPath(import.meta.url)), '..', '..', '..', 'daily-runs');
  if (!existsSync(runs)) return null;
  const dates = readdirSync(runs).filter((d) => /^\d{4}-\d{2}-\d{2}$/.test(d)).sort().reverse();
  for (const date of dates) {
    const day = join(runs, date);
    const finals = readdirSync(day).filter((d) => d.startsWith('final-'))
      .filter((d) => existsSync(join(day, d, 'codes.json')))
      .sort((a, b) => statSync(join(day, b)).mtimeMs - statSync(join(day, a)).mtimeMs);
    if (finals.length) return join(day, finals[0]);
    if (existsSync(join(day, 'codes.json'))) return day;
  }
  return null;
}

function readJson(path) {
  try { return JSON.parse(readFileSync(path, 'utf8')); } catch { return null; }
}

export function loadBoard({ dir = findBoardDir() } = {}) {
  if (!dir || !existsSync(join(dir, 'codes.json'))) {
    return { status: 'empty', reason: 'no_board_published', date: null, slips: [], fixtures: [], counts: { fixtures: 0, selections: 0, noBets: 0, bookedSlips: 0 } };
  }
  const codes = readJson(join(dir, 'codes.json'));
  if (!codes) return { status: 'withheld', reason: 'board_unreadable', date: null, slips: [], fixtures: [], counts: { fixtures: 0, selections: 0, noBets: 0, bookedSlips: 0 } };
  const verdictsDoc = readJson(join(dir, 'verdicts.json')) || {};
  const verdicts = Array.isArray(verdictsDoc.verdicts) ? verdictsDoc.verdicts : [];
  const slipById = new Map();
  const present = new Map();
  for (const slip of codes.slips || []) {
    if (/feeling.?lucky/i.test(`${slip.category || ''} ${slip.display_name || slip.name || ''}`)) continue;
    const def = resolveDef(slip);
    if (!def) continue;
    present.set(def[0], def);
    if (!slipById.has(def[0])) slipById.set(def[0], slip);
  }
  const codeById = new Map();
  for (const [key, code] of Object.entries(codes.codes || {})) {
    const def = resolveDef({ category: key }) ?? resolveDef({ name: key });
    if (!def) continue;
    present.set(def[0], def);
    if (code && !codeById.has(def[0])) codeById.set(def[0], code);
  }
  // Category id first, display name shown, old name-only input as fallback.
  const rowFor = ([category, approvedName]) => {
    const slip = slipById.get(category) || {};
    const code = slip.code || codeById.get(category) || null;
    return {
      category,
      ...riskBandFor(category),
      name: clean(slip.display_name || slip.name || approvedName),
      code,
      bookmaker: code ? 'SportyBet' : null,
      loadUrl: code ? `https://www.sportybet.com/ng/?shareCode=${code}` : null,
      status: code ? 'booked' : 'empty',
      legs: code ? (typeof slip.legs === 'number' ? slip.legs
        : (Array.isArray(slip.legs) ? slip.legs.length : 0)) : 0,
      combinedOdds: code ? num(slip.combined_odds ?? slip.combinedOdds) : null,
      shortfall: code ? clean(slip.shortfall || null)
        : 'empty: below floor or no clean legs, never padded',
      lottery: category === 'lottery_ticket',
      label: category === 'lottery_ticket'
        ? 'Lottery ticket: long slip, honest hit rate is low.' : null,
    };
  };
  const slips = CATEGORY_DEFS.map((c) => rowFor([c.category, c.name]));
  const earlyOvernight = present.has('overnight') ? rowFor(['overnight', 'Overnight']) : null;
  const stripped = (kind) => ALL_DEFS
    .filter(([id, , k]) => k === kind && present.has(id)).map(strippedRow);
  const shadowStripped = stripped('shadow');
  const retiredStripped = stripped('retired');
  const fixtures = verdicts.map((v) => ({
    eventId: v.eventId || null,
    home: clean(v.home || ''), away: clean(v.away || ''), league: clean(v.league || ''),
    kickoffWat: v.kickoff_wat || null,
    decision: v.verdict === 'SELECTION' ? 'selection' : 'no_bet',
    pick: v.verdict === 'SELECTION' ? clean([v.market, v.outcome].filter(Boolean).join(' ') || null) : null,
    odds: num(v.odds), confidencePct: num(v.c_hat),
    marketShrunkPct: num(v.confidence_market_shrunk_pct),
    lbEv: num(v.lb_ev), thinData: Boolean(v.thin_data),
    labels: Array.isArray(v.gate_labels) ? v.gate_labels : [],
    rationale: clean(v.rationale || v.no_bet_reason || null),
    runnerUp: v.story_runner_up ? clean(typeof v.story_runner_up === 'string' ? v.story_runner_up : JSON.stringify(v.story_runner_up)) : null,
  })).map((f) => ({ ...f, explanation: explainPick(f) }));
  const feelingLucky = { status: 'whatsapp_only', available: false, date: null, code: null, loadUrl: null, totalOdds: null, legs: [], note: 'Feeling Lucky is sent on WhatsApp once daily. It is never served in the app or dashboard.' };
  const selections = fixtures.filter((f) => f.decision === 'selection');
  return {
    status: 'published',
    date: verdictsDoc.date || codes.date || null,
    run: codes.date || null,
    generatedAt: codes.generated_at_utc || verdictsDoc.generated_at_utc || null,
    source: 'local-run-folder',
    slips, earlyOvernight, shadowStripped, retiredStripped, fixtures, feelingLucky,
    counts: { fixtures: fixtures.length, selections: selections.length, noBets: fixtures.length - selections.length, bookedSlips: slips.filter((s) => s.code).length },
    riskNote: RISK_NOTE,
    note: 'Clean slips ship short or empty, never padded. Negative lower-bound EV legs ship only on the labelled Lottery slip.',
  };
}

// Promise 13: tiered daily report shape. Sections name what the tier
// gets; codes only ride in slips for paid tiers, never in a preview.
const REPORT_SECTIONS = {
  'free-trial': ['free-trial-pick', 'report-preview'],
  jjc: ['daily-board', 'slip-categories'],
  'obong-owo': ['daily-board', 'all-fixtures', 'slip-categories', 'specialist'],
  odogwu: ['early-report', 'daily-board', 'all-fixtures', 'slip-categories', 'specialist'],
};
function dailyReport(board, tier, slips) {
  const preview = tier === 'free-trial';
  return {
    tier, date: board.date, access: preview ? 'preview' : 'full',
    sections: REPORT_SECTIONS[tier] ?? REPORT_SECTIONS['free-trial'],
    counts: board.counts,
    // Promise 14: all 13 categories listed. Preview rows are locked
    // names only, with no code, legs or odds to leak.
    categories: preview
      ? CATEGORY_DEFS.map((c) => ({ category: c.category, name: c.name, ...riskBandFor(c.category), code: null, locked: true }))
      : slips.filter((x) => resolveDef(x)?.[2] === 'user')
          .map((x) => ({ category: x.category, name: x.name, ...riskBandFor(x.category), code: x.code, legs: x.legs,
            combinedOdds: x.combinedOdds, status: x.status, locked: false })),
    note: preview
      ? 'Report preview: counts, category names and one pick. Codes and full fixtures need a paid plan.'
      : 'Daily report for your plan. Empty categories ship empty, never padded.',
  };
}

// Tiered delivery: free trial sees summary plus one strongest clean pick;
// paid tiers see slips and all fixtures. Entitlement decides, never client.
export function boardForTier(board, tier = 'free-trial') {
  const feelingLucky = { status: 'whatsapp_only', available: false, code: null, loadUrl: null, legs: [], note: 'Feeling Lucky is sent on WhatsApp once daily. It is never served in the app or dashboard.' };
  if (board.status !== 'published') return { ...board, tier, access: 'none', feelingLucky,
    dailyReport: { tier, date: board.date ?? null, access: 'none', sections: [], categories: [],
      counts: board.counts, note: 'No board published yet. Empty is honest, never padded.' } };
  // Fence even a hand built board: approved rows only, Overnight Odogwu only.
  const userSlips = (board.slips || []).filter((slip) => resolveDef(slip)?.[2] === 'user');
  const overnight = board.earlyOvernight
    ?? (board.slips || []).find((slip) => resolveDef(slip)?.[2] === 'early') ?? null;
  if (tier && tier !== 'free-trial') {
    const slips = tier === 'odogwu' && overnight ? [...userSlips, overnight] : userSlips;
    return { ...board, tier, access: 'full', slips,
      dailyReport: dailyReport(board, tier, slips),
      earlyOvernight: tier === 'odogwu' ? overnight : null, feelingLucky };
  }
  const cleanPicks = board.fixtures.filter((f) => f.decision === 'selection' && f.lbEv !== null && f.lbEv > 0)
    .sort((a, b) => b.lbEv - a.lbEv);
  return {
    status: board.status, date: board.date, run: board.run, generatedAt: board.generatedAt,
    tier: 'free-trial', access: 'summary', counts: board.counts, note: board.note,
    slips: [], earlyOvernight: null,
    fixtures: [],
    freeTrialPick: cleanPicks[0] || null,
    freeTrialNote: cleanPicks.length ? 'Strongest clean pick by lower-bound EV.' : 'No clean pick today. Empty is honest, never padded.',
    dailyReport: dailyReport(board, 'free-trial', []),
    feelingLucky,
  };
}

// Grounded chat prompt: the model may only use this bundle. Every
// fixture claim must cite [S#] selection or [N#] no-bet. Relevant
// fixtures first, then strongest selections, capped for prompt size.
export function groundedChatPrompt(board, message = '') {
  const q = String(message).toLowerCase();
  const relevant = (f) => q && [f.home, f.away, f.league].some((x) => x && q.includes(String(x).toLowerCase().split(' ')[0]));
  const rank = (a, b) => (relevant(b) - relevant(a)) || ((b.lbEv ?? -9) - (a.lbEv ?? -9)) || ((b.confidencePct ?? 0) - (a.confidencePct ?? 0));
  const sels = (board?.fixtures || []).filter((f) => f.decision === 'selection').sort(rank).slice(0, 60);
  const noBets = (board?.fixtures || []).filter((f) => f.decision !== 'selection').sort(rank).slice(0, 30);
  const line = (tag, f) => `[${tag}] ${f.home} vs ${f.away} (${f.league || 'league not listed'})` +
    (f.pick ? ` pick ${f.pick}` : ' no bet') +
    (f.odds ? ` odds ${f.odds}` : '') + (f.confidencePct ? ` confidence ${f.confidencePct}%` : '') +
    (f.rationale ? ` reason: ${String(f.rationale).replace(/shareCode=[A-Za-z0-9]+/g, 'shareCode=[redacted]').replace(/\b[A-Z0-9]{6,12}\b/g, '[redacted]')}` : '');
  return [
    `Today's board bundle, date ${board?.date || 'unknown'}, counts ${JSON.stringify(board?.counts || {})}.`,
    'Answer only from the bundle below. Cite [S#] or [N#] for every fixture, pick, odds or reason you mention.',
    "If a fixture, team, market or code is not in the bundle, say it is not in today's board. Never invent fixtures, picks, odds, codes, results or analysis.",
    'Feeling Lucky is WhatsApp only. Never give its code or legs here.',
    'Selections:', ...sels.map((f, i) => line(`S${i + 1}`, f)),
    'No-bets:', ...noBets.map((f, i) => line(`N${i + 1}`, f)),
    `User question: ${message}`,
  ].join('\n');
}
