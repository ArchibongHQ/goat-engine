// Board feed: daily bundle into the dashboard, local beta.
// Reads the delivered run folder (codes.json + verdicts.json) from
// GOAT_BOARD_DIR, or the newest daily-runs date with a final-* run.
// Honest states only: missing or withheld board returns empty with a
// reason, never invented picks, codes or wins. Feeling Lucky is
// WhatsApp only and is never served in app, dashboard or chat.
import { existsSync, readFileSync, readdirSync, statSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const clean = (v) => typeof v === 'string' ? v.replace(/[\u2014\u2013]/g, '-') : v;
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
  const slips = (codes.slips || []).map((s) => ({
    category: s.category || null,
    name: clean(s.display_name || s.name || s.category || 'Slip'),
    code: s.code || null,
    bookmaker: s.code ? 'SportyBet' : null,
    loadUrl: s.code ? `https://www.sportybet.com/ng/?shareCode=${s.code}` : null,
    status: s.code ? 'booked' : 'empty',
    legs: typeof s.legs === 'number' ? s.legs : (Array.isArray(s.legs) ? s.legs.length : 0),
    combinedOdds: num(s.combined_odds),
    shortfall: clean(s.shortfall || null),
    lottery: /lottery/i.test(s.category || s.display_name || ''),
  }));
  // Empty categories from the codes map stay visible, disclosed, no code.
  const named = new Set(slips.map((s) => s.name));
  for (const [name, code] of Object.entries(codes.codes || {})) {
    if (!code && !named.has(name)) slips.push({ category: null, name: clean(name), code: null, bookmaker: null, loadUrl: null, status: 'empty', legs: 0, combinedOdds: null, shortfall: 'empty: below floor or no clean legs, never padded', lottery: /lottery/i.test(name) });
  }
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
  }));
  const fl = readJson(join(dir, 'feeling_lucky.json'));
  const flCode = readJson(join(dir, 'feeling_lucky_code.json'));
  const feelingLucky = fl && Array.isArray(fl.legs) && fl.legs.length ? {
    status: 'published', available: true, date: fl.date || null,
    code: flCode?.code || fl.code || null,
    bookmaker: (flCode?.code || fl.code) ? 'SportyBet' : null,
    loadUrl: (flCode?.code || fl.code) ? `https://www.sportybet.com/ng/?shareCode=${flCode?.code || fl.code}` : null,
    totalOdds: num(flCode?.totalOdds) ?? num(fl.total_odds),
    legs: fl.legs.map((l) => ({ home: clean(l.home || ''), away: clean(l.away || ''), league: clean(l.league || ''),
      kickoffWat: l.kickoff_wat || null, pick: clean([l.market, l.outcome].filter(Boolean).join(' ') || null),
      odds: num(l.odds), confidencePct: num(l.confidence), rationale: clean(l.rationale || l.reason || null) })),
    note: 'Feeling Lucky follows the morning board once daily. Small curated slip, never padded.',
  } : { status: 'empty', available: false, date: null, code: null, loadUrl: null, totalOdds: null, legs: [],
    note: 'No Feeling Lucky slip today. Empty is honest, never padded.' };
  const selections = fixtures.filter((f) => f.decision === 'selection');
  return {
    status: 'published',
    date: verdictsDoc.date || codes.date || null,
    run: codes.date || null,
    generatedAt: codes.generated_at_utc || verdictsDoc.generated_at_utc || null,
    source: 'local-run-folder',
    slips, fixtures, feelingLucky,
    counts: { fixtures: fixtures.length, selections: selections.length, noBets: fixtures.length - selections.length, bookedSlips: slips.filter((s) => s.code).length },
    note: 'Clean slips ship short or empty, never padded. Negative lower-bound EV legs ship only on the labelled Lottery slip.',
  };
}

// Tiered delivery: free trial sees summary plus one strongest clean pick;
// paid tiers see slips and all fixtures. Entitlement decides, never client.
export function boardForTier(board, tier = 'free-trial') {
  if (board.status !== 'published') return { ...board, tier, access: 'none' };
  const feelingLucky = { status: 'whatsapp_only', available: false, code: null, loadUrl: null, legs: [], note: 'Feeling Lucky is sent on WhatsApp once daily. It is never served in the app or dashboard.' };
  if (tier && tier !== 'free-trial') return { ...board, tier, access: 'full', feelingLucky };
  const cleanPicks = board.fixtures.filter((f) => f.decision === 'selection' && f.lbEv !== null && f.lbEv > 0)
    .sort((a, b) => b.lbEv - a.lbEv);
  return {
    status: board.status, date: board.date, run: board.run, generatedAt: board.generatedAt,
    tier: 'free-trial', access: 'summary', counts: board.counts, note: board.note,
    slips: board.slips.map((s) => ({ name: s.name, status: s.status, legs: s.legs, combinedOdds: s.combinedOdds, lottery: s.lottery, code: null, loadUrl: null })),
    fixtures: [],
    freeTrialPick: cleanPicks[0] || null,
    freeTrialNote: cleanPicks.length ? 'Strongest clean pick by lower-bound EV.' : 'No clean pick today. Empty is honest, never padded.',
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
    (f.rationale ? ` reason: ${f.rationale}` : '');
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
