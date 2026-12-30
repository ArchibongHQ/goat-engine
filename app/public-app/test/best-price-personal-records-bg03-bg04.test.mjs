// BG-03 best price before booking and BG-04 personal records,
// 18 Dec 2026. BG-03 prices come only from bundle or conversion
// data handed to the tool. No price is fetched or invented, the
// best price per leg is flagged, and old prices are labelled
// stale. BG-04 reads the subscriber own ledger history only,
// with an honest empty state. Localhost proof only.
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.mjs';
import { bestPriceTable, bestPriceLegsFromSlip } from '../best-price.mjs';
import { buildSlip } from '../strategy-builder.mjs';
import { personalRecords } from '../subscriber-ledger.mjs';
import { policyFor } from '../rate-limit.mjs';
import { readFileSync } from 'node:fs';

let server, base;
before(async () => {
  server = createApp({ env: {} });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  base = `http://127.0.0.1:${server.address().port}`;
});
after(() => server.close());

const call = async (path, { method = 'GET', token, body } = {}) => {
  const r = await fetch(base + path, { method,
    headers: { 'content-type': 'application/json',
      ...(token ? { authorization: `Bearer ${token}` } : {}) },
    ...(body ? { body: JSON.stringify(body) } : {}) });
  return { status: r.status, body: await r.json().catch(() => ({})) };
};
let seq = 0;
const register = async () => {
  seq += 1;
  const r = await call('/api/auth/register', { method: 'POST',
    body: { email: `records${seq}@example.com`, password: 'password123',
      ageDeclared18: true, legalVersion: '2026-12-draft' } });
  assert.equal(r.status, 201, JSON.stringify(r.body));
  return r.body.token;
};

const NOW = Date.parse('2026-12-18T12:00:00.000Z');
const fresh = '2026-12-18T11:55:00.000Z';
const old = '2026-12-18T10:00:00.000Z';

test('BG-03: per book table, best flagged, break even move, stale labelled', () => {
  const r = bestPriceTable({ sourceBookmaker: 'Book A', legs: [
    { game: 'Team One v Team Two', market: 'Match result',
      selection: 'Team One', prices: [
        { bookmaker: 'Book A', odds: 2.0, source: 'bundle', capturedAt: fresh },
        { bookmaker: 'Book B', odds: 2.2, source: 'conversion', capturedAt: fresh },
        { bookmaker: 'Book C', odds: 2.1, source: 'bundle', capturedAt: old },
      ] },
    { game: 'Team Three v Team Four', market: 'Total goals',
      selection: 'Over 2.5', prices: [
        { bookmaker: 'Book A', odds: 1.8, source: 'bundle', capturedAt: fresh },
      ] },
  ] }, NOW);
  assert.equal(r.ok, true, JSON.stringify(r));
  const leg = r.rows[0];
  assert.deepEqual(leg.prices.map((p) => p.bookmaker),
    ['Book B', 'Book C', 'Book A']);
  assert.equal(leg.prices[0].best, true);
  assert.equal(leg.prices[1].best, false);
  assert.equal(leg.bestOdds, 2.2);
  assert.deepEqual(leg.bestBookmakers, ['Book B']);
  assert.equal(leg.sourceOdds, 2.0);
  // Break even: 50 percent at 2.00, 45.45 at 2.20, move 4.55 points.
  assert.equal(leg.sourceBreakEvenWinRatePct, 50);
  assert.equal(leg.bestBreakEvenWinRatePct, 45.45);
  assert.equal(leg.breakEvenMovePp, 4.55);
  assert.equal(leg.prices[1].stale, true);
  assert.equal(leg.prices[0].stale, false);
  assert.equal(r.anyStale, true);
  assert.equal(r.staleCount, 1);
  assert.equal(r.bestTotalOdds, 3.96);
  assert.equal(r.sourceTotalOdds, 3.6);
  assert.match(r.lines.join('\n'), /best price/i);
  assert.match(r.lines.join('\n'), /stale/i);
  assert.match(r.label, /not verified here/i);
});

test('BG-03: no price in the data stays empty, nothing invented', () => {
  const r = bestPriceTable({ legs: [
    { game: 'Team One v Team Two', market: 'Match result',
      selection: 'Draw', prices: [] },
  ] }, NOW);
  assert.equal(r.ok, true);
  assert.equal(r.rows[0].bestOdds, null);
  assert.deepEqual(r.rows[0].prices, []);
  assert.equal(r.bestTotalOdds, null);
  assert.match(r.lines.join('\n'), /no price/i);
});

test('BG-03: prices outside bundle or conversion data are refused', () => {
  const leg = (prices) => ({ legs: [{ game: 'A v B', market: 'Result',
    selection: 'A', prices }] });
  assert.equal(bestPriceTable(leg([
    { bookmaker: 'Book A', odds: 2, source: 'guessed', capturedAt: fresh },
  ]), NOW).reason, 'price_source_invalid');
  assert.equal(bestPriceTable(leg([
    { bookmaker: 'Book A', odds: 1, source: 'bundle', capturedAt: fresh },
  ]), NOW).reason, 'price_odds_invalid');
  assert.equal(bestPriceTable(leg([
    { bookmaker: 'Book A', odds: 2, source: 'bundle', capturedAt: 'soon' },
  ]), NOW).reason, 'price_time_invalid');
  assert.equal(bestPriceTable(leg([
    { bookmaker: 'Book A', odds: 2, source: 'bundle', capturedAt: fresh },
    { bookmaker: 'book a', odds: 2.1, source: 'bundle', capturedAt: fresh },
  ]), NOW).reason, 'duplicate_bookmaker');
  assert.equal(bestPriceTable({ legs: [] }, NOW).reason, 'legs_required');
});

test('BG-03 route: signed in only, table over HTTP, unknown fields refused', async () => {
  const at = new Date().toISOString();
  const token = await register();
  const anon = await call('/api/slip/best-price', { method: 'POST', body: {
    legs: [{ game: 'A v B', market: 'Result', selection: 'A', prices: [
      { bookmaker: 'Book A', odds: 2, source: 'bundle', capturedAt: at },
    ] }] } });
  assert.equal(anon.status, 401, JSON.stringify(anon.body));
  const r = await call('/api/slip/best-price', { method: 'POST', token, body: {
    legs: [{ game: 'A v B', market: 'Result', selection: 'A', prices: [
      { bookmaker: 'Book A', odds: 2, source: 'bundle', capturedAt: at },
      { bookmaker: 'Book B', odds: 2.5, source: 'conversion', capturedAt: at },
    ] }] } });
  assert.equal(r.status, 200, JSON.stringify(r.body));
  assert.deepEqual(r.body.rows[0].bestBookmakers, ['Book B']);
  const extra = await call('/api/slip/best-price', { method: 'POST', token,
    body: { legs: [], invented: true } });
  assert.equal(extra.status, 422);
  assert.equal(policyFor('POST', '/api/slip/best-price').name, 'guest');
});

const entry = (over) => ({ status: 'won', stakeNaira: 1000,
  returnedNaira: 2000, combinedOdds: 2, market: 'Match result',
  closingOdds: null, settledAt: '2026-12-10T12:00:00.000Z', ...over });

test('BG-04: records from settled history, markets and closing line', () => {
  const r = personalRecords([
    entry({}),
    entry({ status: 'lost', returnedNaira: 0, market: 'Total goals',
      combinedOdds: 1.9, closingOdds: 2.0,
      settledAt: '2026-12-11T12:00:00.000Z' }),
    entry({ status: 'open', returnedNaira: null, settledAt: null }),
    entry({ market: null, closingOdds: 1.8,
      settledAt: '2026-11-01T12:00:00.000Z' }),
  ], { from: '2026-12-01', to: '2026-12-31' });
  assert.equal(r.ok, true, JSON.stringify(r));
  assert.equal(r.sampleSize, 2);
  assert.equal(r.profitNaira, 0);
  assert.equal(r.roiPct, 0);
  assert.equal(r.bestMarket.market, 'Match result');
  assert.equal(r.worstMarket.market, 'Total goals');
  // One entry carries closing odds: 1.9 taken, 2.0 close, CLV -5 percent.
  assert.equal(r.closingLine.count, 1);
  assert.equal(r.closingLine.avgClvPct, -5);
  assert.equal(r.empty, false);
});

test('BG-04: empty history is honest, no invented wins', () => {
  const r = personalRecords([], {});
  assert.equal(r.ok, true);
  assert.equal(r.empty, true);
  assert.equal(r.sampleSize, 0);
  assert.equal(r.roiPct, null);
  assert.equal(r.bestMarket, null);
  assert.equal(r.worstMarket, null);
  assert.equal(r.closingLine.avgClvPct, null);
  assert.match(r.lines.join('\n'), /no settled bets/i);
  assert.equal(personalRecords([], { from: '2026-12-31', to: '2026-12-01' }).reason,
    'invalid_period');
});

test('BG-04 route: own records only, auth gated, market stored', async () => {
  assert.equal((await call('/api/dashboard/personal-records')).status, 401);
  const token = await register();
  const other = await register();
  const empty = await call('/api/dashboard/personal-records', { token });
  assert.equal(empty.status, 200, JSON.stringify(empty.body));
  assert.equal(empty.body.empty, true);
  const add = await call('/api/dashboard/bankroll', { method: 'POST', token,
    body: { code: 'REC-ONE', bookmaker: 'Book A', stakeNaira: 1000,
      combinedOdds: 2, market: 'Match result' } });
  assert.equal(add.status, 201, JSON.stringify(add.body));
  assert.equal(add.body.entry.market, 'Match result');
  const settled = await call('/api/dashboard/bankroll/settle',
    { method: 'POST', token,
      body: { id: add.body.entry.id, result: 'won', closingOdds: 1.8 } });
  assert.equal(settled.status, 200, JSON.stringify(settled.body));
  const mine = await call('/api/dashboard/personal-records', { token });
  assert.equal(mine.body.sampleSize, 1);
  assert.equal(mine.body.profitNaira, 1000);
  assert.equal(mine.body.bestMarket.market, 'Match result');
  assert.equal(mine.body.closingLine.count, 1);
  const theirs = await call('/api/dashboard/personal-records',
    { token: other });
  assert.equal(theirs.body.empty, true);
  const bad = await call('/api/dashboard/bankroll', { method: 'POST', token,
    body: { code: 'REC-TWO', bookmaker: 'Book A', stakeNaira: 100,
      combinedOdds: 2, closingOdds: 1 } });
  assert.equal(bad.status, 422);
});

test('BG-03/BG-04 surface: dashboard cards call both routes, signed in', () => {
  const page = readFileSync(new URL('../index.html', import.meta.url), 'utf8');
  const js = readFileSync(new URL('../app.js', import.meta.url), 'utf8');
  assert.match(page, /Best price before booking/);
  assert.match(page, /data-action="bestPriceTool"/);
  assert.match(page, /stale/i);
  assert.match(page, /My personal records/);
  assert.match(page, /data-action="personalRecordsTool"/);
  assert.match(page, /self-reported/i);
  assert.match(js, /async function bestPriceTool/);
  assert.match(js, /api\('\/api\/slip\/best-price',\{method:'POST',headers:authHeaders\(\)/);
  assert.match(js, /async function personalRecordsTool/);
  assert.match(js, /api\('\/api\/dashboard\/personal-records'/);
  assert.match(js, /bestPriceTool,personalRecordsTool|personalRecordsTool,bestPriceTool/);
  // Rendered detail carries source, capture time and stale state,
  // and records render the self-reported label. Text only, so a
  // supplied bookmaker name cannot inject markup.
  assert.match(js, /capturedAt/);
  assert.match(js, /Self-reported/);
  assert.doesNotMatch(js, /bestPriceOut'\)\.innerHTML|recordsOut'\)\.innerHTML/);
});

test('BG-03 route: stale, source and time shown, no source refused, users isolated', async () => {
  const tokenA = await register();
  const tokenB = await register();
  const staleAt = new Date(Date.now() - 60 * 60 * 1000).toISOString();
  const freshAt = new Date().toISOString();
  const a = await call('/api/slip/best-price', { method: 'POST', token: tokenA,
    body: { sourceBookmaker: 'Book A', legs: [
      { game: 'A v B', market: 'Result', selection: 'A', prices: [
        { bookmaker: 'Book A', odds: 2, source: 'bundle', capturedAt: freshAt },
        { bookmaker: 'Book B', odds: 2.5, source: 'conversion', capturedAt: staleAt },
      ] }] } });
  assert.equal(a.status, 200, JSON.stringify(a.body));
  assert.deepEqual(a.body.rows[0].bestBookmakers, ['Book B']);
  assert.equal(a.body.rows[0].breakEvenMovePp, 10);
  const stale = a.body.rows[0].prices.find((p) => p.bookmaker === 'Book B');
  assert.equal(stale.stale, true);
  assert.equal(stale.source, 'conversion');
  assert.equal(stale.capturedAt, staleAt);
  const noSource = await call('/api/slip/best-price', { method: 'POST',
    token: tokenA, body: { legs: [
      { game: 'A v B', market: 'Result', selection: 'A', prices: [
        { bookmaker: 'Book A', odds: 2, capturedAt: freshAt },
      ] }] } });
  assert.equal(noSource.status, 422);
  const noTime = await call('/api/slip/best-price', { method: 'POST',
    token: tokenA, body: { legs: [
      { game: 'A v B', market: 'Result', selection: 'A', prices: [
        { bookmaker: 'Book A', odds: 2, source: 'bundle' },
      ] }] } });
  assert.equal(noTime.status, 422);
  const b = await call('/api/slip/best-price', { method: 'POST', token: tokenB,
    body: { legs: [
      { game: 'C v D', market: 'Result', selection: 'C', prices: [
        { bookmaker: 'Book Z', odds: 1.9, source: 'bundle', capturedAt: freshAt },
      ] }] } });
  assert.equal(b.status, 200, JSON.stringify(b.body));
  assert.doesNotMatch(JSON.stringify(b.body), /Book B/);
});

test('BG-04 route: records labelled self-reported, empty state honest', async () => {
  const token = await register();
  const r = await call('/api/dashboard/personal-records', { token });
  assert.equal(r.status, 200, JSON.stringify(r.body));
  assert.equal(r.body.empty, true);
  assert.match(r.body.note, /self-reported/i);
  assert.match(r.body.lines.join('\n'), /no settled bets/i);
});

// Lane789: shape plus Date.parse is not a calendar check. Overflow
// period bounds rolled forward, so from 2026-02-30 silently read
// from 2 March. Each paired bound sits after the rollover target,
// so only the calendar check can refuse.
test('BG-04: overflow period bounds refuse invalid_period, nothing read', () => {
  const settledMar2 = [entry({ settledAt: '2026-03-02T12:00:00.000Z' })];
  const shapes = [
    [{ from: '2026-02-30', to: '2026-03-05' }, settledMar2],
    [{ from: '2026-02-01', to: '2026-02-30' }, settledMar2],
    [{ from: '2027-02-29', to: '2027-03-05' },
      [entry({ settledAt: '2027-03-01T12:00:00.000Z' })]],
    [{ from: '2026-04-31', to: '2026-05-05' },
      [entry({ settledAt: '2026-05-01T12:00:00.000Z' })]],
    [{ from: '2026-13-01', to: '2027-01-05' }, []],
    [{ from: '2026-01-32', to: '2026-02-05' },
      [entry({ settledAt: '2026-02-01T12:00:00.000Z' })]],
    [{ from: '1900-02-29', to: '1900-03-05' },
      [entry({ settledAt: '1900-03-01T12:00:00.000Z' })]],
    [{ from: '2100-02-01', to: '2100-02-29' },
      [entry({ settledAt: '2100-03-01T12:00:00.000Z' })]],
  ];
  for (const [period, entries] of shapes) {
    assert.deepEqual(personalRecords(entries, period),
      { ok: false, reason: 'invalid_period' }, JSON.stringify(period));
  }
});

test('BG-04: leap and century leap period bounds read exact days', () => {
  for (const day of ['2028-02-29', '2000-02-29']) {
    const r = personalRecords(
      [entry({ settledAt: `${day}T12:00:00.000Z` }),
        entry({ settledAt: `${day.slice(0, 8)}28T12:00:00.000Z` })],
      { from: day, to: day });
    assert.equal(r.ok, true, day);
    assert.equal(r.sampleSize, 1, day);
    assert.deepEqual(r.period, { from: day, to: day });
  }
});

test('BG-03 slip on screen: source and capture carried, no price says so', () => {
  const slip = { legs: [
    { home: 'Team One', away: 'Team Two', market: 'Total goals',
      selection: 'Over 1.5', pick: 'Total goals Over 1.5', odds: 1.8,
      bookmaker: 'SportyBet', source: 'bundle', capturedAt: old },
    { home: 'Team Three', away: 'Team Four', market: 'Result',
      selection: 'Home', pick: 'Result Home', odds: 2.1,
      bookmaker: 'SportyBet', source: 'bundle', capturedAt: null },
    { game: 'Team Five v Team Six', market: 'Result', selection: 'Away',
      prices: [
        { bookmaker: 'Book B', odds: 2.4, source: 'conversion', capturedAt: fresh },
        { bookmaker: 'Book A', odds: 2.2, source: 'conversion', capturedAt: fresh },
      ] },
  ] };
  const legs = bestPriceLegsFromSlip(slip);
  assert.deepEqual(legs[0], { game: 'Team One v Team Two',
    market: 'Total goals', selection: 'Over 1.5', prices: [
      { bookmaker: 'SportyBet', odds: 1.8, source: 'bundle', capturedAt: old }] });
  // No capture time on the slip means no price is shown. The time
  // is never filled in with now.
  assert.deepEqual(legs[1].prices, []);
  assert.equal(legs[2].prices.length, 2);
  const r = bestPriceTable({ slip, sourceBookmaker: 'SportyBet' }, NOW);
  assert.equal(r.ok, true, JSON.stringify(r));
  assert.equal(r.rows[0].prices[0].stale, true);
  assert.equal(r.rows[0].prices[0].source, 'bundle');
  assert.equal(r.rows[1].bestOdds, null);
  assert.match(r.lines[1], /no price/i);
  assert.equal(r.rows[2].bestBookmakers[0], 'Book B');
  assert.equal(bestPriceTable({ slip: { legs: [] } }, NOW).ok, false);
  assert.equal(bestPriceTable({ slip, legs: [] }, NOW).ok, false);
});

test('BG-03 slip on screen: built slip carries bundle price facts', () => {
  const board = { status: 'published', date: '2026-12-19',
    generatedAt: old, fixtures: [
      { eventId: '1', home: 'A', away: 'B', decision: 'selection',
        market: 'Total goals', selection: 'Over 1.5',
        pick: 'Total goals Over 1.5', odds: 1.8,
        confidencePct: 72, lbEv: 0.08 }] };
  const slip = buildSlip({ board, strategy: 'story-first',
    risk: 'low', legs: 1, targetOdds: null });
  assert.equal(slip.legs[0].market, 'Total goals');
  assert.equal(slip.legs[0].selection, 'Over 1.5');
  assert.equal(slip.legs[0].bookmaker, 'SportyBet');
  assert.equal(slip.legs[0].source, 'bundle');
  assert.equal(slip.legs[0].capturedAt, old);
  const noTime = buildSlip({ board: { ...board, generatedAt: null },
    strategy: 'story-first', risk: 'low', legs: 1, targetOdds: null });
  assert.equal(noTime.legs[0].capturedAt, null);
});

test('BG-03 surface: slip on screen first, pasted JSON fallback only', () => {
  const page = readFileSync(new URL('../index.html', import.meta.url), 'utf8');
  const js = readFileSync(new URL('../app.js', import.meta.url), 'utf8');
  assert.match(js, /let lastSlip=null/);
  assert.match(js, /lastSlip=b\.slip/);
  assert.match(js, /payload=\{slip:lastSlip\}/);
  assert.match(page, /slip on screen/i);
  assert.match(page, /fallback/i);
});
