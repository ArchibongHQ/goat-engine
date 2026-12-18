// CP-25, 18 Dec 2026: most loaded codes of the day, converted.
// The morning list is built from supplied popular slips only.
// Nothing is fetched from a bookmaker list, load counts are as
// supplied and not verified, and every slip is labelled as
// another player's slip, never a Defter pick. Localhost proof
// only, strict counts unchanged.
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.mjs';
import { popularCodes } from '../slip-tools.mjs';
import { policyFor } from '../rate-limit.mjs';

const LEGS = [
  { game: 'Arsenal v Chelsea', market: '1x2', selection: 'Home', odds: 2.10 },
  { game: 'Liverpool v City', market: '1x2', selection: 'Draw', odds: 3.30 },
];
const INPUT = { date: '2026-12-18', slips: [
  { bookmaker: 'Bet9ja', code: 'B9-111', loads: 4200, legs: LEGS },
  { bookmaker: 'SportyBet', code: 'SB-222', loads: 9800, legs: [
    { game: 'Real v Barca', market: '1x2', selection: 'Home', odds: 2.50 } ] },
  { bookmaker: 'SportyBet', code: 'SB-333', loads: 4200, legs: LEGS },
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

test('popular: slips rank by loads, labelled other players slips', () => {
  const r = popularCodes(INPUT);
  assert.equal(r.ok, true);
  assert.equal(r.date, '2026-12-18');
  assert.equal(r.slipCount, 3);
  assert.deepEqual(r.slips.map((s) => s.sourceCode),
    ['SB-222', 'B9-111', 'SB-333']);
  assert.deepEqual(r.slips.map((s) => s.rank), [1, 2, 3]);
  for (const s of r.slips) {
    assert.match(s.label, /other player/i);
    assert.match(s.label, /not a Defter pick/i);
    assert.equal(s.loadsVerified, false);
    assert.ok(s.legCount >= 1);
    assert.ok(s.totalOdds > 1);
    // Conversion pack: source code only on its own bookmaker,
    // every other entry code null, Betway refused, no link offered.
    for (const e of s.conversions) {
      assert.equal(e.codeMinted, false);
      if (e.bookmaker === s.sourceBookmaker) assert.equal(e.code, s.sourceCode);
      else assert.equal(e.code, null);
    }
    const betway = s.conversions.find((e) => e.bookmaker === 'Betway');
    assert.equal(betway.status, 'refused');
  }
  assert.match(r.label, /not verified/i);
  assert.match(r.label, /popularity is not/i);
  assert.match(r.source, /as supplied/i);
  assert.match(r.lines.join('\n'), /Most loaded codes/);
  assert.match(r.lines.join('\n'), /9,800 loads as supplied/);
  assert.doesNotMatch(r.lines.join('\n'), /safe|guaranteed/i);
});

test('popular: bad inputs refuse whole, nothing drops in silence', () => {
  assert.equal(popularCodes({}).reason, 'slips_required');
  assert.equal(popularCodes({ ...INPUT, extra: 1 }).reason, 'unknown_fields');
  assert.equal(popularCodes({ ...INPUT, date: '18-12-2026' }).reason,
    'date_invalid');
  const noLoads = structuredClone(INPUT);
  delete noLoads.slips[0].loads;
  assert.equal(popularCodes(noLoads).reason, 'loads_invalid');
  const zeroLoads = structuredClone(INPUT);
  zeroLoads.slips[0].loads = 0;
  assert.equal(popularCodes(zeroLoads).reason, 'loads_invalid');
  const noCode = structuredClone(INPUT);
  delete noCode.slips[0].code;
  assert.equal(popularCodes(noCode).ok, false);
  const unknown = structuredClone(INPUT);
  unknown.slips[0].bookmaker = 'NoSuchBook';
  assert.equal(popularCodes(unknown).reason, 'unknown_bookmaker');
  const dup = structuredClone(INPUT);
  dup.slips[1] = { ...dup.slips[0] };
  assert.equal(popularCodes(dup).reason, 'duplicate_code');
  const smuggled = structuredClone(INPUT);
  smuggled.slips[0].account = 'someone';
  assert.equal(popularCodes(smuggled).reason, 'unknown_slip_fields');
  const tooMany = { slips: Array.from({ length: 21 }, (_, i) => ({
    bookmaker: 'SportyBet', code: `SB-${i}`, loads: 1, legs: LEGS })) };
  assert.equal(popularCodes(tooMany).reason, 'too_many_slips');
});

test('popular: route serves the list and sits in the guest bucket', async () => {
  const r = await post('/api/slip/popular', INPUT);
  assert.equal(r.status, 200);
  assert.equal(r.body.ok, true);
  assert.equal(r.body.slips[0].sourceCode, 'SB-222');
  const bad = await post('/api/slip/popular', { ...INPUT, extra: 1 });
  assert.equal(bad.status, 422);
  assert.equal(policyFor('POST', '/api/slip/popular').name, 'guest');
});
