// CP-26, 18 Dec 2026: research and margin transparency. Supplied
// prices for one market at listed bookmakers come back ranked by
// what the margin costs per 1,000 naira, with the method and the
// source stated. Prices are as supplied, never fetched or verified.
// Localhost proof only, strict counts unchanged.
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.mjs';
import { marginTransparency } from '../slip-tools.mjs';
import { policyFor } from '../rate-limit.mjs';

const INPUT = { game: 'Arsenal v Chelsea', market: '1x2', quotes: [
  { bookmaker: 'SportyBet', outcomes: [
    { selection: 'Home', odds: 2.10 }, { selection: 'Draw', odds: 3.30 },
    { selection: 'Away', odds: 3.40 } ] },
  { bookmaker: 'Bet9ja', outcomes: [
    { selection: 'Home', odds: 2.20 }, { selection: 'Draw', odds: 3.40 },
    { selection: 'Away', odds: 3.60 } ] },
] };

let server, base;
before(async () => {
  server = createApp({ env: {} });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  base = `http://127.0.0.1:${server.address().port}`;
});
after(() => server.close());

const post = async (path, body) => {
  const r = await fetch(base + path, { method: 'POST',
    headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) });
  return { status: r.status, body: await r.json() };
};

test('margin: quotes rank cheapest first with cost per 1,000 naira', () => {
  const r = marginTransparency(INPUT);
  assert.equal(r.ok, true);
  assert.equal(r.quoteCount, 2);
  // Bet9ja prices are longer on every outcome, so its margin is lower.
  assert.equal(r.quotes[0].bookmaker, 'Bet9ja');
  assert.equal(r.quotes[1].bookmaker, 'SportyBet');
  assert.equal(r.cheapest, 'Bet9ja');
  for (const q of r.quotes) {
    const overround = q.outcomes.reduce((s, o) => s + 1 / o.odds, 0);
    assert.ok(Math.abs(q.overround - overround) < 0.0001);
    assert.ok(Math.abs(q.costPer1000 - 1000 * (1 - 1 / overround)) < 0.02);
    assert.ok(Math.abs(q.returnPer1000 + q.costPer1000 - 1000) < 0.02);
    const fairSum = q.outcomes.reduce((s, o) => s + o.fairProbability, 0);
    assert.ok(Math.abs(fairSum - 1) < 0.001);
    for (const o of q.outcomes) {
      // No-vig fair odds are longer than the book price.
      assert.ok(o.fairOdds > o.odds);
    }
  }
  assert.equal(r.quotes[0].extraCostPer1000, 0);
  assert.ok(r.quotes[1].extraCostPer1000 > 0);
  assert.match(r.method, /overround/i);
  assert.match(r.source, /as supplied/i);
  assert.match(r.label, /not verified/i);
  assert.match(r.lines.join('\n'), /per ₦1,000/);
  assert.match(r.lines.join('\n'), /Bet9ja/);
});

test('margin: a two way market works and one quote is enough', () => {
  const r = marginTransparency({ game: 'Arsenal v Chelsea',
    market: 'Over/Under 2.5', quotes: [
      { bookmaker: 'SportyBet', outcomes: [
        { selection: 'Over 2.5', odds: 1.91 },
        { selection: 'Under 2.5', odds: 1.91 } ] } ] });
  assert.equal(r.ok, true);
  assert.equal(r.quotes[0].overround, 1.0471);
  assert.equal(r.quotes[0].costPer1000, 45);
  assert.equal(r.quotes[0].outcomes[0].fairOdds, 2);
});

test('margin: bad inputs refuse whole, nothing drops in silence', () => {
  assert.equal(marginTransparency({}).reason, 'quotes_required');
  assert.equal(marginTransparency({ ...INPUT, extra: 1 }).reason,
    'unknown_fields');
  const unknown = structuredClone(INPUT);
  unknown.quotes[0].bookmaker = 'NoSuchBook';
  assert.equal(marginTransparency(unknown).reason, 'unknown_bookmaker');
  const dupBook = structuredClone(INPUT);
  dupBook.quotes[1].bookmaker = 'SportyBet';
  assert.equal(marginTransparency(dupBook).reason, 'duplicate_bookmaker');
  const oneOutcome = structuredClone(INPUT);
  oneOutcome.quotes[0].outcomes = oneOutcome.quotes[0].outcomes.slice(0, 1);
  assert.equal(marginTransparency(oneOutcome).reason, 'outcomes_required');
  const mismatch = structuredClone(INPUT);
  mismatch.quotes[1].outcomes[2].selection = 'Away win';
  assert.equal(marginTransparency(mismatch).reason, 'selections_mismatch');
  const badOdds = structuredClone(INPUT);
  badOdds.quotes[0].outcomes[0].odds = 1;
  assert.equal(marginTransparency(badOdds).ok, false);
  const dupSelection = structuredClone(INPUT);
  dupSelection.quotes[0].outcomes[1].selection = 'Home';
  assert.equal(marginTransparency(dupSelection).reason, 'duplicate_selection');
});

test('margin: route serves the pack and sits in the guest bucket', async () => {
  const r = await post('/api/research/margin', INPUT);
  assert.equal(r.status, 200);
  assert.equal(r.body.ok, true);
  assert.equal(r.body.cheapest, 'Bet9ja');
  const bad = await post('/api/research/margin', { ...INPUT, extra: 1 });
  assert.equal(bad.status, 422);
  assert.equal(policyFor('POST', '/api/research/margin').name, 'guest');
});

test('margin: prices under a full book say so, no negative cost', () => {
  const r = marginTransparency({ game: 'Arsenal v Chelsea',
    market: 'Home or Away', quotes: [
      { bookmaker: 'SportyBet', outcomes: [
        { selection: 'Home', odds: 2.2 },
        { selection: 'Away', odds: 2.2 } ] } ] });
  assert.equal(r.ok, true);
  assert.ok(r.quotes[0].costPer1000 < 0);
  assert.match(r.lines.join('\n'), /check the prices you supplied/);
  assert.doesNotMatch(r.lines.join('\n'), /costs ₦-/);
});
