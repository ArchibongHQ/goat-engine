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

// Promise 25: research coverage label from bundle fields only. Form,
// head-to-head and injuries each read present or not publicly
// available. A gap is named, never filled in. Only presence is
// reported, raw research text never ships in the label.
const RESEARCH_FIELDS = [
  ['form', 'form', ['form', 'recentForm', 'recent_form', 'formGuide']],
  ['h2h', 'head-to-head', ['h2h', 'headToHead', 'head_to_head']],
  ['injuries', 'injuries', ['injuries', 'injuryNews', 'absentees']],
];
const hasValue = (v) => (typeof v === 'string' && v.trim().length > 0)
  || (Array.isArray(v) && v.length > 0)
  || (typeof v === 'number' && Number.isFinite(v))
  || (v !== null && typeof v === 'object' && Object.keys(v).length > 0);
export function researchCoverage(f) {
  const sources = [f, f?.research, f?.coverage].filter(
    (s) => s && typeof s === 'object');
  const present = [];
  const gaps = [];
  const parts = [];
  for (const [key, label, aliases] of RESEARCH_FIELDS) {
    const found = sources.some((s) => aliases.some(
      (a) => s[a] === true || hasValue(s[a])));
    (found ? present : gaps).push(key);
    parts.push(`${label} ${found ? 'present' : 'not publicly available'}`);
  }
  return { present, gaps,
    label: `Research coverage: ${parts.join(', ')}. Gaps are stated, never filled in.` };
}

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
  const coverage = researchCoverage(f);
  return {
    probabilityPct, lowerBoundEv, story, alternative,
    odds: num(f?.odds), missing, coverage, coverageLabel: coverage.label,
    note: missing.length
      ? `Not publicly available in today's bundle: ${missing.join(', ')}. Nothing is estimated to fill the gap.`
      : 'Probability, value and story come from today bundle fields only.',
  };
}
const num = (v) => typeof v === 'number' && Number.isFinite(v) ? v : null;


// CP-19: every fixture offered must be accounted for exactly once,
// as a whole selection (market, odds, confidence, value, story) or a
// No bet with a reason. Without the fixture universe, coverage is
// not proven and this says so instead of claiming complete.
export function boardCoverage(fixtures = [], expectedEventIds = null) {
  // Bad shapes fail closed. A non-list fixture set judged as empty,
  // or invalid universe ids filtered away, could claim complete
  // coverage for a board nobody actually audited.
  const problems = [];
  const add = (eventId, issue) => problems.push({ eventId: eventId ?? null, issue });
  const rows = Array.isArray(fixtures) ? fixtures : [];
  if (!Array.isArray(fixtures)) add(null, 'fixtures-not-a-list');
  const universeSupplied = expectedEventIds !== null && expectedEventIds !== undefined;
  const expected = [];
  if (universeSupplied && !Array.isArray(expectedEventIds)) {
    add(null, 'universe-not-a-list');
  } else if (universeSupplied) {
    for (const id of expectedEventIds) {
      if (typeof id !== 'string' || !id.trim() || id !== id.trim()) {
        add(null, 'invalid-universe-id');
      } else {
        // Never truncate: two long ids sharing a prefix are two
        // fixtures, and an over-long id is a named problem.
        if (id.length > 64) add(id, 'event-id-too-long');
        expected.push(id);
      }
    }
  }
  const seen = new Map();
  let selections = 0; let noBets = 0;
  const text = (v) => typeof v === 'string' && v.trim().length > 0;
  for (const f of rows) {
    const id = typeof f?.eventId === 'string' && f.eventId.trim()
      && f.eventId === f.eventId.trim() ? f.eventId : null;
    if (!id) add(null, 'missing-event-id');
    else {
      if (id.length > 64) add(id, 'event-id-too-long');
      seen.set(id, (seen.get(id) ?? 0) + 1);
    }
    if (f?.decision === 'selection') {
      selections += 1;
      if (!text(f.pick)) add(id, 'selection-missing-pick');
      if (!(typeof f.odds === 'number' && Number.isFinite(f.odds) && f.odds > 1)) {
        add(id, 'selection-invalid-odds');
      }
      if (!(typeof f.confidencePct === 'number' && f.confidencePct > 0 && f.confidencePct <= 100)) {
        add(id, 'selection-invalid-confidence');
      }
      if (typeof f.lbEv !== 'number' || !Number.isFinite(f.lbEv)) add(id, 'selection-missing-value');
      if (!text(f.rationale)) add(id, 'selection-missing-story');
    } else if (f?.decision === 'no_bet') {
      noBets += 1;
      if (!text(f.rationale)) add(id, 'no-bet-missing-reason');
    } else add(id, 'unknown-decision');
  }
  // An empty universe proves nothing: a zero floor must never read
  // as complete coverage of a real board.
  if (universeSupplied && Array.isArray(expectedEventIds) && expected.length === 0) {
    add(null, 'universe-empty');
  }
  const duplicateEventIds = [...seen].filter(([, n]) => n > 1).map(([id]) => id);
  for (const id of duplicateEventIds) add(id, 'duplicate-event-id');
  const expectedSet = new Set(expected);
  if (expectedSet.size !== expected.length) add(null, 'duplicate-universe-id');
  const missingEventIds = universeSupplied ? [...expectedSet].filter((id) => !seen.has(id)) : [];
  const extraEventIds = universeSupplied ? [...seen.keys()].filter((id) => !expectedSet.has(id)) : [];
  for (const id of missingEventIds) add(id, 'missing-from-board');
  for (const id of extraEventIds) add(id, 'not-in-universe');
  const complete = universeSupplied && problems.length === 0;
  return {
    status: complete ? 'complete' : universeSupplied ? 'incomplete' : 'universe-not-supplied',
    complete, universeSupplied,
    counts: { expected: expectedSet.size, accounted: seen.size, selections, noBets,
      problems: problems.length },
    missingEventIds: missingEventIds.slice(0, 100),
    extraEventIds: extraEventIds.slice(0, 100),
    duplicateEventIds: duplicateEventIds.slice(0, 100),
    problems: problems.slice(0, 100),
    truncated: problems.length > 100 || missingEventIds.length > 100
      || extraEventIds.length > 100 || duplicateEventIds.length > 100,
    note: complete
      ? 'Every fixture in the supplied universe is accounted for once.'
      : universeSupplied
        ? 'Coverage is incomplete. Missing, extra and hollow rows are named above.'
        : 'No fixture universe supplied, so every-fixture coverage is not proven.',
  };
}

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

// B30: the daily run folder itself carries the fixture universe, in
// the same shape merge_main.py writes into verdicts.json: the six
// batch assignment eventIds, then the early overnight verdict ids,
// deduplicated in order. A later writer that rewrites verdicts.json
// without the universe key must not make coverage unprovable when
// the run folder still holds the assignments. Fail honest: no batch
// files and no early file means no universe (null). A partial or
// unreadable assignment set returns a non-list marker, so the audit
// reports incomplete instead of judging against a partial universe
// and claiming complete.
export function runFolderUniverse(dir) {
  const batchPaths = [1, 2, 3, 4, 5, 6]
    .map((i) => join(dir, 'analysis_batches', `batch_${i}.json`));
  const earlyPath = join(dir, 'early_verdicts.json');
  const present = batchPaths.filter((p) => existsSync(p));
  if (!present.length && !existsSync(earlyPath)) return null;
  if (present.length !== batchPaths.length || !existsSync(earlyPath)) {
    return 'universe-incomplete-in-run-folder';
  }
  const ids = [];
  for (const p of batchPaths) {
    const doc = readJson(p);
    if (!doc || !Array.isArray(doc.eventIds)) return 'universe-unreadable-in-run-folder';
    ids.push(...doc.eventIds);
  }
  const early = readJson(earlyPath);
  if (!early || !Array.isArray(early.verdicts)) return 'universe-unreadable-in-run-folder';
  for (const v of early.verdicts) if (v?.eventId) ids.push(v.eventId);
  const universe = [...new Set(ids)];
  return universe.length ? universe : null;
}

export function loadBoard({ dir = findBoardDir() } = {}) {
  if (!dir || !existsSync(join(dir, 'codes.json'))) {
    return { status: 'empty', reason: 'no_board_published', date: null, slips: [], fixtures: [], coverage: boardCoverage([]), counts: { fixtures: 0, selections: 0, noBets: 0, bookedSlips: 0 } };
  }
  const codes = readJson(join(dir, 'codes.json'));
  if (!codes) return { status: 'withheld', reason: 'board_unreadable', date: null, slips: [], fixtures: [], coverage: boardCoverage([]), counts: { fixtures: 0, selections: 0, noBets: 0, bookedSlips: 0 } };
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
    // Promise 25: presence only, raw research text stays in the bundle.
    research: Object.fromEntries(RESEARCH_FIELDS.map(([key]) => [key,
      researchCoverage(v).present.includes(key)])),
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
    coverage: boardCoverage(fixtures,
      Array.isArray(verdictsDoc.fixture_universe_event_ids)
        ? verdictsDoc.fixture_universe_event_ids
        : Array.isArray(codes.fixture_universe_event_ids)
          ? codes.fixture_universe_event_ids
          : runFolderUniverse(dir)),
    counts: { fixtures: fixtures.length, selections: selections.length, noBets: fixtures.length - selections.length, bookedSlips: slips.filter((s) => s.code).length },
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
    counts: board.counts, coverage: board.coverage ?? boardCoverage(board.fixtures || []),
    // Promise 14: all 13 categories listed. Preview rows are locked
    // names only, with no code, legs or odds to leak.
    categories: preview
      ? CATEGORY_DEFS.map((c) => ({ category: c.category, name: c.name, code: null, locked: true }))
      : slips.filter((x) => resolveDef(x)?.[2] === 'user')
          .map((x) => ({ category: x.category, name: x.name, code: x.code, legs: x.legs,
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
  // Allowlist, never denylist: a corrupt or renamed entitlement tier
  // must fall to the free summary, not unlock the full board. The
  // old check granted full access to any non-empty unknown string.
  const knownTier = Object.hasOwn(REPORT_SECTIONS, tier) ? tier : 'free-trial';
  const safe = board && typeof board === 'object' && !Array.isArray(board) ? board : null;
  if (!safe || safe.status !== 'published') {
    const empty = safe ?? { status: 'empty', reason: 'no_board_published', date: null,
      slips: [], fixtures: [], coverage: boardCoverage([]),
      counts: { fixtures: 0, selections: 0, noBets: 0, bookedSlips: 0 } };
    return { ...empty, tier: knownTier, access: 'none', feelingLucky,
      slips: Array.isArray(empty.slips) ? empty.slips : [],
      fixtures: Array.isArray(empty.fixtures) ? empty.fixtures : [],
      dailyReport: { tier: knownTier, date: empty.date ?? null, access: 'none',
        sections: [], categories: [], counts: empty.counts,
        note: 'No board published yet. Empty is honest, never padded.' } };
  }
  const boardSlips = Array.isArray(safe.slips) ? safe.slips : [];
  const boardFixtures = Array.isArray(safe.fixtures) ? safe.fixtures : [];
  const counts = safe.counts && typeof safe.counts === 'object' ? safe.counts
    : { fixtures: boardFixtures.length, selections: 0, noBets: 0, bookedSlips: 0 };
  const view = { ...safe, slips: boardSlips, fixtures: boardFixtures, counts };
  // Fence even a hand built board: approved rows only, Overnight Odogwu only.
  const userSlips = boardSlips.filter((slip) => resolveDef(slip)?.[2] === 'user');
  const overnight = safe.earlyOvernight
    ?? boardSlips.find((slip) => resolveDef(slip)?.[2] === 'early') ?? null;
  if (knownTier !== 'free-trial') {
    const slips = knownTier === 'odogwu' && overnight ? [...userSlips, overnight] : userSlips;
    return { ...view, tier: knownTier, access: 'full', slips,
      dailyReport: dailyReport(view, knownTier, slips),
      earlyOvernight: knownTier === 'odogwu' ? overnight : null, feelingLucky };
  }
  const cleanPicks = boardFixtures.filter((f) => f?.decision === 'selection' && f.lbEv !== null && f.lbEv > 0)
    .sort((a, b) => b.lbEv - a.lbEv);
  return {
    status: view.status, date: view.date, run: view.run, generatedAt: view.generatedAt,
    tier: 'free-trial', access: 'summary', counts: view.counts, note: view.note,
    coverage: view.coverage ?? boardCoverage(boardFixtures),
    slips: [], earlyOvernight: null,
    fixtures: [],
    freeTrialPick: cleanPicks[0] || null,
    freeTrialNote: cleanPicks.length ? 'Strongest clean pick by lower-bound EV.' : 'No clean pick today. Empty is honest, never padded.',
    dailyReport: dailyReport(view, 'free-trial', []),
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
