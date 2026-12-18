// CP-21 best price and CP-22 convert to all, 18 Dec 2026: one run
// ranks supplied quotes for the same legs across every eligible
// bookmaker. Failures and unquoted bookmakers are named, never
// dropped in silence, and no code is minted. Localhost proof only,
// strict counts unchanged.
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.mjs';
import { bestPriceConvertAll } from '../slip-tools.mjs';
import { policyFor } from '../rate-limit.mjs';

const A = { game: 'Arsenal v Chelsea', market: '1x2', selection: 'Home', odds: 2.1 };
const B = { game: 'Liverpool v Everton', market: '1x2', selection: 'Away', odds: 3.4 };
const at = (oddsA, oddsB) => [{ ...A, odds: oddsA }, { ...B, odds: oddsB }];

const INPUT = {
  code: 'TEST21', bookmaker: 'SportyBet', legs: [A, B],
  quotes: [
    { bookmaker: 'Bet9ja', legs: at(2.0, 3.2) },
    { bookmaker: 'BetKing', legs: at(2.2, 3.5) },
    { bookmaker: 'MSport', legs: at(2.2, 3.5) },
    { bookmaker: 'Betway', legs: at(9.9, 9.9) },
    { bookmaker: 'Betano', legs: [{ ...A, odds: 2.3 }] },
    { bookmaker: 'NopeBet', legs: at(5, 5) },
    { bookmaker: 'BetKing', legs: at(2.9, 3.9) },
  ],
};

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

test('best price: quotes ranked, best named, return per 1000 shown', () => {
  const r = bestPriceConvertAll(INPUT);
  assert.equal(r.ok, true);
  assert.equal(r.code, null);
  assert.equal(r.sourceTotalOdds, 7.14);
  assert.deepEqual(r.ranked.map((q) => q.bookmaker),
    ['BetKing', 'MSport', 'Bet9ja']);
  assert.equal(r.best.bookmaker, 'BetKing');
  assert.equal(r.best.totalOdds, 7.7);
  assert.equal(r.best.returnPer1000, 7700);
  assert.equal(r.best.code, null);
  assert.ok(r.best.differenceVsSource > 0);
  assert.match(r.lines.join('\n'), /Best price: BetKing/);
  assert.match(r.label, /No booking code is minted/);
});

test('convert to all: every eligible bookmaker accounted for', () => {
  const r = bestPriceConvertAll(INPUT);
  const failed = Object.fromEntries(r.failed.map((f) => [f.bookmaker, f.reason]));
  assert.equal(failed.Betway, 'target_link_only');
  assert.equal(failed.Betano, 'missing_legs');
  assert.equal(failed.NopeBet, 'unknown_bookmaker');
  assert.equal(r.failed.filter((f) => f.reason === 'duplicate_bookmaker').length, 1);
  const betano = r.failed.find((f) => f.bookmaker === 'Betano');
  assert.deepEqual(betano.missingLegs.map((l) => l.game), ['Liverpool v Everton']);
  assert.deepEqual(r.notQuoted, ['1xBet', 'Premier Bet']);
  const accounted = [...r.ranked.map((q) => q.bookmaker),
    ...r.failed.map((f) => f.bookmaker), ...r.notQuoted];
  for (const name of r.eligibleTargets) assert.ok(accounted.includes(name), name);
});

test('best price: extra legs, source quote and bad input refused or named', () => {
  const extra = bestPriceConvertAll({ legs: [A], quotes: [
    { bookmaker: 'Bet9ja', legs: [A, B] },
    { bookmaker: 'SportyBet', legs: [A] },
  ] });
  assert.equal(extra.ok, false);
  assert.equal(extra.reason, 'no_eligible_quotes');
  assert.deepEqual(extra.failed.map((f) => f.reason),
    ['extra_legs', 'target_is_source']);
  assert.equal(bestPriceConvertAll({ legs: [A], quotes: [] }).reason,
    'quotes_required');
  assert.equal(bestPriceConvertAll({ legs: [A], userId: 'x', quotes: [
    { bookmaker: 'Bet9ja', legs: [A] }] }).reason, 'unknown_fields');
  assert.equal(bestPriceConvertAll({ legs: [], quotes: [
    { bookmaker: 'Bet9ja', legs: [A] }] }).ok, false);
});

test('route: POST /api/slip/best-price ranks, guest bucket guards it', async () => {
  const ok = await post('/api/slip/best-price', INPUT);
  assert.equal(ok.status, 200);
  assert.equal(ok.body.best.bookmaker, 'BetKing');
  const bad = await post('/api/slip/best-price', { ...INPUT, extra: 1 });
  assert.equal(bad.status, 422);
  assert.equal(bad.body.error, 'unknown_fields');
  assert.equal(policyFor('POST', '/api/slip/best-price').name, 'guest');
});
