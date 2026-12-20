import test from 'node:test';
import assert from 'node:assert/strict';
import {
  createDashboardStore, tierMeters, nextLagosMidnight, splitSlip, reshapeSlip,
  editSwapMarket, parseTypedPicks, reportsForTier, scorePerformance, searchStrategies,
} from '../dashboard-core.mjs';
import { createApp } from '../server.mjs';

// 15 Dec 2026, 21:15 WAT = 20:15 UTC.
const T0 = Date.UTC(2026, 11, 15, 20, 15, 0);
const legs = [
  { fixture: 'A vs B', market: 'Over 2.5 goals', selection: 'Over', odds: 2.0, confidence: 70 },
  { fixture: 'C vs D', market: 'Both teams to score', selection: 'Yes', odds: 1.8, confidence: 65 },
  { fixture: 'E vs F', market: 'Home win', selection: 'Home', odds: 1.5, confidence: 80 },
  { fixture: 'G vs H', market: 'Over 1.5 goals', selection: 'Over', odds: 1.25, confidence: 90 },
];

test('tier meters carry quotas, usage and Lagos reset time', () => {
  const m = tierMeters({ tierId: 'obong-owo', usage: { queries: 5, conversions: 2 }, nowMs: T0 });
  assert.equal(m.queries.limit, 50);
  assert.equal(m.queries.remaining, 45);
  assert.equal(m.conversions.limit, 10);
  assert.equal(m.chatDelayMs, 10000);
  assert.equal(m.queueRank, 2);
  // Next Lagos midnight after 21:15 WAT is 16 Dec 00:00 WAT = 15 Dec 23:00 UTC.
  assert.equal(nextLagosMidnight(T0), Date.UTC(2026, 11, 15, 23, 0, 0));
  assert.match(m.queries.resetAtWAT, /16 Dec 2026, 00:00 WAT/);
  const free = tierMeters({ tierId: 'free-trial', usage: {}, nowMs: T0 });
  assert.equal(free.queries.limit, 0);
  assert.equal(free.chatDelayMs, null);
  assert.equal(tierMeters({ tierId: 'nope', nowMs: T0 }), null);
});

test('reports by tier: early and corners top tier only, no board no codes', () => {
  const jjc = reportsForTier('jjc');
  assert.equal(jjc.find((r) => r.id === 'daily-board').included, true);
  assert.equal(jjc.find((r) => r.id === 'early-report').included, false);
  assert.equal(jjc.find((r) => r.id === 'feeling-lucky').included, false);
  const top = reportsForTier('odogwu');
  assert.equal(top.find((r) => r.id === 'early-report').included, true);
  assert.equal(top.find((r) => r.id === 'corners').status, 'included-awaiting-board');
  assert.equal(top.find((r) => r.id === 'feeling-lucky').status, 'whatsapp-only');
  assert.ok(top.every((r) => r.slipCode === null), 'no invented codes');
  const free = reportsForTier('free-trial');
  assert.deepEqual(free.filter((r) => r.included).map((r) => r.id), ['odds-3']); // Test-change-reason: Peter's correction of 20 Dec 2026.
});

test('split maths: balanced parts, even stake, honest null codes', () => {
  const r = splitSlip({ legs, parts: 2, stakeNaira: 1000 });
  assert.equal(r.ok, true);
  assert.equal(r.originalCombinedOdds, 6.75);
  assert.equal(r.originalPotentialReturnNaira, 6750);
  assert.equal(r.slips.length, 2);
  assert.equal(r.slips.reduce((a, s) => a + s.legCount, 0), 4);
  assert.equal(r.totalStakeNaira, 1000);
  for (const slip of r.slips) {
    assert.equal(slip.stakeNaira, 500);
    assert.equal(slip.potentialReturnNaira, Math.round(500 * slip.combinedOdds * 100) / 100);
    assert.equal(slip.slipCode, null);
  }
  // Balanced: neither part carries all the weight.
  const odds = r.slips.map((s) => s.combinedOdds).sort((a, b) => a - b);
  assert.ok(odds[1] / odds[0] < 2, `parts balanced, got ${odds}`);
  assert.equal(splitSlip({ legs, parts: 5 }).ok, false);
  assert.equal(splitSlip({ legs: [legs[0]], parts: 2 }).ok, false);
  assert.equal(splitSlip({ legs, parts: 2, stakeNaira: -1 }).ok, false);
  assert.equal(splitSlip({ legs: [{ fixture: 'A', market: 'M', odds: 1 }], parts: 1 }).ok, false);
});

test('reshape keeps subset closest to target, edit-swap reprices', () => {
  const r = reshapeSlip({ legs, targetOdds: 3 });
  assert.equal(r.ok, true);
  assert.ok(Math.abs(r.combinedOdds - 3) <= 0.6, `closest to 3, got ${r.combinedOdds}`);
  assert.equal(r.keptCount + r.removedCount, 4);
  assert.equal(r.slipCode, null);
  assert.equal(reshapeSlip({ legs, targetOdds: 1 }).ok, false);
  const swapped = editSwapMarket({ legs, index: 0, market: 'Both teams to score', selection: 'Yes', odds: 1.7 });
  assert.equal(swapped.ok, true);
  assert.equal(swapped.combinedOddsBefore, 6.75);
  assert.equal(swapped.combinedOddsAfter, 5.74);
  assert.equal(editSwapMarket({ legs, index: 9, market: 'X', odds: 2 }).ok, false);
  assert.equal(editSwapMarket({ legs, index: 0, market: '', odds: 2 }).ok, false);
});

test('typed picks parse and report per-line errors', () => {
  const ok = parseTypedPicks('A vs B | Over 2.5 goals | Over | 1.85\nC vs D | Home win | 1.60');
  assert.equal(ok.ok, true);
  assert.equal(ok.legCount, 2);
  assert.equal(ok.combinedOdds, 2.96);
  const bad = parseTypedPicks('A vs B | Over 2.5 goals | Over | 0.90\nnonsense');
  assert.equal(bad.ok, false);
  assert.equal(bad.errors.length, 2);
  assert.equal(parseTypedPicks('').ok, false);
});

test('responsible controls: pause blocks, cannot shorten, limits cool down', () => {
  let t = T0;
  const store = createDashboardStore({ now: () => t });
  assert.equal(store.pause({ days: 0 }).ok, false);
  assert.equal(store.pause({ days: 91 }).ok, false);
  const paused = store.pause({ days: 7 });
  assert.equal(paused.ok, true);
  assert.equal(store.accessBlock(), 'paused');
  assert.equal(store.saveSlip({ bookmaker: 'SportyBet', code: 'ABC123' }).ok, false);
  assert.equal(store.pause({ days: 1 }).reason, 'pause_cannot_be_shortened');
  // Export still works while paused.
  assert.equal(store.exportData().ok, true);
  t += 8 * 24 * 3600e3;
  assert.equal(store.accessBlock(), null);

  assert.equal(store.setLimits({ dailyNaira: 5000, weeklyNaira: 1000 }).reason, 'weekly_limit_below_daily');
  assert.equal(store.setLimits({ dailyNaira: 2000, weeklyNaira: 5000, monthlyNaira: 10000 }).applied, true);
  assert.equal(store.checkSpend(3000).allowed, false);
  assert.equal(store.checkSpend(1500).allowed, true);
  const raise = store.setLimits({ dailyNaira: 4000 });
  assert.equal(raise.applied, false, 'raise waits 24 hours');
  assert.equal(store.state.responsible.limits.dailyNaira, 2000);
  t += 25 * 3600e3;
  assert.equal(store.applyPendingLimitRaise().applied, true);
  assert.equal(store.state.responsible.limits.dailyNaira, 4000);
  const lower = store.setLimits({ dailyNaira: 1000 });
  assert.equal(lower.applied, true, 'lowering is immediate');
});

test('self-exclude needs phrase and blocks ticket tools', () => {
  const store = createDashboardStore({ now: () => T0 });
  assert.equal(store.selfExclude({ months: 3, confirm: 'SELF EXCLUDE' }).ok, false);
  assert.equal(store.selfExclude({ months: 6, confirm: 'yes' }).reason, 'confirm_phrase_required');
  assert.equal(store.selfExclude({ months: 6, confirm: 'SELF EXCLUDE' }).ok, true);
  assert.equal(store.accessBlock(), 'self_excluded');
  assert.equal(store.enqueue({ kind: 'chat' }).ok, false);
  assert.equal(store.exportData().ok, true, 'export stays available');
});

test('export shape is complete and carries no secrets', () => {
  const store = createDashboardStore({ now: () => T0 });
  store.updateProfile({ displayName: 'Test Person', email: 'Person@Example.com' });
  store.saveSlip({ bookmaker: 'SportyBet', code: 'XYZ789', legs });
  const r = store.exportData();
  assert.equal(r.ok, true);
  const e = r.export;
  assert.equal(e.format, 'goat-ai-user-export-v1');
  assert.equal(e.timezone, 'Africa/Lagos');
  assert.equal(e.profile.email, 'person@example.com');
  assert.equal(e.slips.length, 1);
  assert.ok(Array.isArray(e.audit) && e.audit.length >= 2);
  const raw = JSON.stringify(e).toLowerCase();
  assert.ok(!raw.includes('password') || raw.includes('never included'));
  assert.ok(!raw.includes('tokenhash'));
});

test('delete requires confirm phrase and erases state', () => {
  const store = createDashboardStore({ now: () => T0 });
  store.saveSlip({ bookmaker: 'Bet9ja', code: 'DEL123' });
  assert.equal(store.deleteAccount({}).reason, 'confirm_phrase_required');
  assert.equal(store.deleteAccount({ confirm: 'delete' }).ok, false);
  assert.equal(store.state.slips.length, 1, 'nothing erased without exact confirm');
  const r = store.deleteAccount({ confirm: 'DELETE' });
  assert.equal(r.ok, true);
  assert.equal(store.state.deleted, true);
  assert.equal(store.state.slips.length, 0);
  assert.equal(store.state.profile.email, null);
  assert.equal(store.exportData().ok, false);
  assert.equal(store.deleteAccount({ confirm: 'DELETE' }).reason, 'account_already_deleted');
});

test('slip saving needs bookmaker and a code or legs, never invents', () => {
  const store = createDashboardStore({ now: () => T0 });
  assert.equal(store.saveSlip({ code: 'ABC123' }).reason, 'bookmaker_required');
  assert.equal(store.saveSlip({ bookmaker: 'SportyBet' }).reason, 'code_or_legs_required');
  assert.equal(store.saveSlip({ bookmaker: 'SportyBet', code: 'bad code!' }).reason, 'code_format_invalid');
  const saved = store.saveSlip({ bookmaker: 'SportyBet', legs });
  assert.equal(saved.ok, true);
  assert.equal(saved.slip.code, null);
  assert.equal(saved.slip.combinedOdds, 6.75);
});

test('performance page: empty honest, then real scoring maths', () => {
  const empty = scorePerformance([]);
  assert.equal(empty.scored, 0);
  assert.equal(empty.hitRate, null);
  const scored = scorePerformance([
    { claimedConfidence: 80, won: true, odds: 1.5 },
    { claimedConfidence: 60, won: false, odds: 1.9 },
  ]);
  assert.equal(scored.hitRate, 50);
  assert.equal(scored.meanClaimedConfidence, 70);
  assert.equal(scored.calibrationGap, -20);
  assert.equal(scorePerformance([{ claimedConfidence: 120, won: true }]).ok, false);
});

test('strategy search and priority queue ordering by tier', () => {
  assert.ok(searchStrategies('goals').some((s) => s.id === 'goals-rich'));
  assert.ok(searchStrategies('', 'high').every((s) => s.risk === 'high'));
  assert.equal(searchStrategies('zzzz').length, 0);
  const store = createDashboardStore({ now: () => T0 });
  store.setTier('jjc');
  const low = store.enqueue({ kind: 'chat' });
  assert.equal(low.position, 1);
  store.setTier('odogwu');
  const high = store.enqueue({ kind: 'chat' });
  assert.equal(high.position, 1, 'top tier jumps ahead of lower tier');
  assert.equal(high.queueLength, 2);
  assert.equal(store.enqueue({ kind: 'spam' }).ok, false);
});

test('telegram link flow shape: code, expiry, confirm', () => {
  let t = T0;
  const store = createDashboardStore({ now: () => t });
  const start = store.telegramLinkStart();
  assert.match(start.linkCode, /^\d{6}$/);
  assert.equal(store.telegramLinkConfirm({ code: '000000', handle: '@someone' }).ok, false);
  assert.equal(store.telegramLinkConfirm({ code: start.linkCode, handle: 'bad handle!' }).ok, false);
  const done = store.telegramLinkConfirm({ code: start.linkCode, handle: 'someone' });
  assert.equal(done.ok, true);
  assert.equal(done.telegram.handle, '@someone');
  const again = store.telegramLinkStart();
  t += 11 * 60e3;
  assert.equal(store.telegramLinkConfirm({ code: again.linkCode, handle: '@someone' }).reason, 'link_code_expired');
});

test('HTTP: dashboard, feeling lucky never invents, blocked tools, delete gate', async (t) => {
  const server = createApp({ now: () => T0, boardLoader: () => null });
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  t.after(() => server.close());
  const base = `http://127.0.0.1:${server.address().port}`;
  const get = async (path) => (await fetch(base + path)).json();
  const post = async (path, body) => {
    const r = await fetch(base + path, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) });
    return { status: r.status, body: await r.json() };
  };
  const health = await get('/health');
  assert.equal(health.app, 'user-dashboard');
  assert.equal(health.money, false);
  const dash = await get('/api/dashboard');
  assert.equal(dash.boardFeed.items.length, 0);
  assert.equal(dash.feelingLucky.code, null);
  assert.ok(dash.meters.queries.resetAtWAT.includes('WAT'));
  const lucky = await get('/api/feeling-lucky');
  assert.equal(lucky.available, false);
  assert.equal(lucky.code, null);
  const split = await post('/api/tools/split', { legs, parts: 2, stakeNaira: 500 });
  assert.equal(split.status, 200);
  assert.equal(split.body.slips[0].slipCode, null);
  const shot = await post('/api/tools/screenshot-import', { fileName: 'a.png', mimeType: 'image/png', sizeBytes: 1000 });
  assert.equal(shot.body.status, 'ocr-not-connected');
  assert.deepEqual(shot.body.legs, []);
  const x = await post('/api/tools/x-import', { url: 'https://example.com/post' });
  assert.equal(x.status, 422);
  const paused = await post('/api/responsible/pause', { days: 3 });
  assert.equal(paused.body.ok, true);
  const blockedSplit = await post('/api/tools/split', { legs, parts: 2 });
  assert.equal(blockedSplit.status, 403);
  assert.equal(blockedSplit.body.reason, 'paused');
  const exported = await post('/api/account/export', {});
  assert.equal(exported.body.export.format, 'goat-ai-user-export-v1');
  const noConfirm = await post('/api/account/delete', {});
  assert.equal(noConfirm.status, 422);
  const deleted = await post('/api/account/delete', { confirm: 'DELETE' });
  assert.equal(deleted.body.deleted, true);
  const page = await (await fetch(base + '/')).text();
  assert.match(page, /Feeling Lucky/);
  assert.match(page, /Responsible betting/);
  assert.ok(!page.includes('\u2014'), 'no em dash in page');
});

test('HTTP: board feed wired, tier fence, codes only from the bundle', async (t) => {
  const board = {
    status: 'published', date: '2026-12-20', generatedAt: '2026-12-20T05:00:00Z',
    counts: { fixtures: 2, selections: 1, noBets: 1, bookedSlips: 2 },
    slips: [
      { category: 'steady_5', name: 'Steady 5', code: 'ABC123', bookmaker: 'SportyBet', loadUrl: 'https://www.sportybet.com/ng/?shareCode=ABC123', legs: 4, combinedOdds: 2.52, status: 'booked' },
      { category: 'goal_rush', name: 'Goal Rush', code: 'DEF456', bookmaker: 'SportyBet', loadUrl: 'https://www.sportybet.com/ng/?shareCode=DEF456', legs: 7, combinedOdds: 3.82, status: 'booked' },
      { category: 'corners_10', name: 'Corners 10', code: null, legs: 0, combinedOdds: null, status: 'empty' },
      { category: 'three_odds', name: '3 odds', code: 'THREE1', bookmaker: 'SportyBet', loadUrl: 'https://www.sportybet.com/ng/?shareCode=THREE1', legs: 3, combinedOdds: 3.1, status: 'booked' },
      { category: 'three_odds_enhanced', name: '3.0 Odds Enhanced', code: 'ENH333', bookmaker: 'SportyBet', legs: 3, combinedOdds: 3.2, status: 'booked' },
    ],
    fixtures: [
      { eventId: 'sr:match:1', home: 'A', away: 'B', league: 'L', decision: 'selection', pick: 'Over 1.5', odds: 1.3, confidencePct: 80, lbEv: 2.5, rationale: 'Story supports goals.' },
      { eventId: 'sr:match:2', home: 'C', away: 'D', league: 'L', decision: 'no_bet', pick: null, odds: null, confidencePct: null, lbEv: null, rationale: 'No market strongly supported.' },
    ],
  };
  const server = createApp({ now: () => T0, boardLoader: () => board });
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  t.after(() => server.close());
  const base = `http://127.0.0.1:${server.address().port}`;
  const get = async (path) => (await fetch(base + path)).json();
  const post = async (path, body) => (await fetch(base + path, {
    method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body),
  })).json();

  // Test-change-reason: Peter's correction of 20 Dec 2026. The Free
  // Trial account sees the 3 odds code one time only, no other code,
  // and never the same code on a second read.
  const free = await get('/api/board-feed');
  assert.equal(free.status, 'published');
  assert.deepEqual(free.items.map((i) => i.code), ['THREE1']);
  assert.equal(free.freeTrialPick, null);
  assert.equal(free.freeTrialRevealState, 'revealed');
  assert.ok(!JSON.stringify(free).includes('ABC123'), 'free tier must not leak other codes');
  assert.ok(!JSON.stringify(free).includes('ENH333'), 'enhanced slip must not substitute');
  const freeAgain = await get('/api/board-feed');
  assert.deepEqual(freeAgain.items, []);
  assert.equal(freeAgain.freeTrialRevealState, 'already-revealed');
  assert.ok(!JSON.stringify(freeAgain).includes('THREE1'), 'code must not show twice');

  // Paid tier preview: board codes with copy text, empty stays empty.
  await post('/api/tier-preview', { tier: 'obong-owo' });
  const dash = await get('/api/dashboard');
  assert.equal(dash.boardFeed.status, 'published');
  assert.equal(dash.boardFeed.date, '2026-12-20');
  const steady = dash.boardFeed.items.find((i) => i.category === 'steady_5');
  assert.equal(steady.code, 'ABC123');
  assert.equal(steady.copyText, 'ABC123');
  const corners = dash.boardFeed.items.find((i) => i.category === 'corners_10');
  assert.equal(corners.code, null);
  assert.equal(corners.status, 'empty');
  const odds5 = dash.reports.find((r) => r.id === 'odds-5');
  assert.equal(odds5.status, 'available');
  assert.equal(odds5.slipCode, 'ABC123');
  const rush = dash.reports.find((r) => r.id === 'goal-rush');
  assert.equal(rush.slipCode, 'DEF456');
  const lucky = await get('/api/feeling-lucky');
  assert.equal(lucky.status, 'whatsapp_only');
  assert.equal(lucky.code, null);
  assert.equal(dash.feelingLucky.code, null);
});
