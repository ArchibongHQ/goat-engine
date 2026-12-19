import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  BOOKS, compareShadowPrices, diffSnapshots, evaluateProofGate,
} from '../best-price-shadow.mjs';

const NOW = Date.parse('2026-12-19T12:00:00Z');
const fixture = { eventId: 'sr:match:123', home: 'Arsenal', away: 'Chelsea',
  league: 'Premier League', kickoffAt: '2026-12-19T17:30:00Z' };
const market = { name: 'Over/Under', specifier: 'total=2.5', outcome: 'Over' };
const quote = (book, odds, extra = {}) => ({
  book, fixture, market, odds,
  capturedAt: '2026-12-19T11:58:00Z', status: 'open', ...extra,
});
const run = (quotes, extra = {}) => compareShadowPrices(
  { legs: [{ fixture, market, pickOdds: 1.90, quotes }] },
  { nowMs: NOW, ...extra });

test('all eight books in scope, Betway link only, others unproven', () => {
  assert.deepEqual(BOOKS.map((b) => b.id), ['sportybet', 'betking',
    'bet9ja', 'msport', 'football.com', 'bangbet', 'betway', 'betpawa']);
  assert.equal(BOOKS.find((b) => b.id === 'betway').route, 'link-only');
  assert.equal(BOOKS.filter((b) => b.routeProof === 'unproven').length, 6);
});

test('best eligible price wins, shadow tagged, zero pick changes', () => {
  const out = run([quote('sportybet', 1.90), quote('betking', 1.98),
    quote('bet9ja', 1.95)]);
  assert.equal(out.ok, true);
  assert.equal(out.shadow, true);
  assert.equal(out.pickChanges, 0);
  assert.equal(out.affectsSelection, false);
  assert.equal(out.claimAllowed, false);
  assert.deepEqual(out.rows[0].bestBooks, ['betking']);
  assert.equal(out.rows[0].gainVsPickPct, 4.21);
  assert.equal(out.rows[0].coverage.quoted, 3);
  assert.equal(out.rows[0].coverage.missingBooks.length, 5);
});

test('market id alone is never identity', () => {
  const out = run([quote('msport', 2.10,
    { market: { marketId: '18' } })]);
  assert.equal(out.rows[0].prices.length, 0);
  assert.equal(out.rows[0].rejected[0].reason, 'market_identity_invalid');
  assert.equal(out.rows[0].bestOdds, null);
});

test('specifier or outcome mismatch is refused, not substituted', () => {
  const out = run([
    quote('bangbet', 2.20, { market: { ...market, specifier: 'total=3.5' } }),
    quote('betpawa', 2.20, { market: { ...market, outcome: 'Under' } }),
    quote('sportybet', 1.90),
  ]);
  assert.deepEqual(out.rows[0].rejected.map((r) => r.reason),
    ['market_mismatch', 'market_mismatch']);
  assert.deepEqual(out.rows[0].bestBooks, ['sportybet']);
});

test('fixture mismatch and missing event id are refused', () => {
  const out = run([
    quote('betking', 2.0, { fixture: { ...fixture, away: 'Liverpool' } }),
    quote('bet9ja', 2.0, { fixture: { home: 'Arsenal', away: 'Chelsea',
      kickoffAt: fixture.kickoffAt } }),
    quote('msport', 2.0, { fixture: { ...fixture,
      kickoffAt: '2026-12-19T20:00:00Z' } }),
  ]);
  assert.deepEqual(out.rows[0].rejected.map((r) => r.reason),
    ['fixture_mismatch', 'fixture_mismatch', 'fixture_mismatch']);
});

test('stale, suspended and future prices never win', () => {
  const out = run([
    quote('betking', 2.50, { capturedAt: '2026-12-19T11:30:00Z' }),
    quote('bet9ja', 2.40, { status: 'suspended' }),
    quote('msport', 2.30, { capturedAt: '2026-12-19T12:20:00Z' }),
    quote('sportybet', 1.90),
  ]);
  assert.deepEqual(out.rows[0].bestBooks, ['sportybet']);
  const stale = out.rows[0].prices.find((p) => p.book === 'betking');
  assert.equal(stale.stale, true);
  assert.equal(stale.ineligibleReason, 'stale');
  assert.equal(out.rows[0].rejected[0].reason, 'captured_at_invalid');
});

test('kicked off leg has no best price', () => {
  const out = compareShadowPrices({ legs: [{ fixture, market,
    quotes: [quote('sportybet', 1.9)] }] },
  { nowMs: Date.parse('2026-12-19T17:31:00Z') });
  assert.equal(out.rows[0].bestOdds, null);
  assert.equal(out.rows[0].prices[0].ineligibleReason, 'kicked_off');
});

test('reprice is flagged with direction, snapshot diff needs reconfirm', () => {
  const before = run([quote('betking', 1.98), quote('bet9ja', 1.95)]);
  const after = run([quote('betking', 1.92, { previousOdds: 1.98 })]);
  assert.equal(after.rows[0].prices[0].repriced, true);
  assert.equal(after.rows[0].prices[0].repriceDirection, 'down');
  const diff = diffSnapshots(before.rows[0], after.rows[0]);
  assert.equal(diff.needsReconfirm, true);
  assert.deepEqual(diff.changes.map((c) => c.change).sort(),
    ['dropped', 'repriced']);
});

test('bonus boost stays apart from headline best price', () => {
  const out = run([
    quote('betking', 1.90, { bonus: { type: 'acca-boost', boostPct: 20,
      termsRef: 'terms-v1', minLegs: 3 } }),
    quote('sportybet', 1.95),
  ]);
  assert.deepEqual(out.rows[0].bestBooks, ['sportybet']);
  assert.equal(out.rows[0].bestEffectiveBook, 'betking');
  assert.equal(out.rows[0].bestEffectiveOdds, 2.08);
  const king = out.rows[0].prices.find((p) => p.book === 'betking');
  assert.equal(king.bonusDependent, true);
});

test('bonus valuer hook is isolated when it throws', () => {
  const out = run([quote('betking', 1.90)],
    { bonusValuer: () => { throw new Error('down'); } });
  assert.equal(out.ok, true);
  assert.match(out.rows[0].prices[0].bonusNote, /unavailable/);
});

test('unknown fields, duplicate book and out of scope book refused', () => {
  const bad = compareShadowPrices({ legs: [], evil: 1 }, { nowMs: NOW });
  assert.equal(bad.ok, false);
  const out = run([quote('betking', 1.9), quote('betking', 2.0),
    quote('unknownbook', 3.0)]);
  assert.deepEqual(out.rows[0].rejected.map((r) => r.reason),
    ['duplicate_book', 'book_not_in_scope']);
});

test('coverage sample counts every book across legs', () => {
  const legs = Array.from({ length: 20 }, () => ({ fixture, market,
    quotes: BOOKS.map((b) => quote(b.id, 1.9)) }));
  const out = compareShadowPrices({ legs }, { nowMs: NOW });
  assert.equal(out.coverage.sampleLegs, 20);
  assert.equal(out.coverage.legsWithTwoOrMoreEligible, 20);
  for (const b of BOOKS) assert.equal(out.coverage.bookCoveragePct[b.id], 100);
});

test('claim gate stays shut until 20 of 20 everywhere plus coverage', () => {
  const full = Object.fromEntries(BOOKS.map((b) => [b.id,
    { legsProven: 20, legsTotal: 20, bothDirections: true }]));
  const coverage = { sampleLegs: 20,
    bookLegsQuoted: Object.fromEntries(BOOKS.map((b) => [b.id, 5])) };
  assert.equal(evaluateProofGate({ adapterProof: full, coverage })
    .claimAllowed, true);
  const short = { ...full, betpawa: { legsProven: 19, legsTotal: 20,
    bothDirections: true } };
  assert.equal(evaluateProofGate({ adapterProof: short, coverage })
    .claimAllowed, false);
  assert.equal(evaluateProofGate({ adapterProof: full, coverage: null })
    .claimAllowed, false);
  assert.equal(evaluateProofGate({}).claimAllowed, false);
});

test('input pick is not mutated', () => {
  const input = { legs: [{ fixture, market, pickOdds: 1.9,
    quotes: [quote('betking', 2.0)] }] };
  const before = JSON.stringify(input);
  compareShadowPrices(input, { nowMs: NOW });
  assert.equal(JSON.stringify(input), before);
});
