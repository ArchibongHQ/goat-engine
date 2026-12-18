// CP-15 and CP-16, 17 Dec 2026: the supported list shows what each
// bookmaker route can really do today, and which markets carry over.
// Localhost proof only, strict counts unchanged.
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.mjs';

let server, base;
before(async () => {
  server = createApp({ env: {} });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  base = `http://127.0.0.1:${server.address().port}`;
});
after(() => server.close());

test('coverage: per bookmaker flags match the wiring, count stays proven', async () => {
  const r = await fetch(base + '/api/bookmakers/coverage');
  assert.equal(r.status, 200);
  const b = await r.json();
  assert.equal(b.ok, true);
  assert.equal(b.sourceBookmaker, 'SportyBet');
  assert.match(b.label, /SportyBet is the source/);
  assert.match(b.label, /0 live routes are proven/);
  assert.equal(b.bookmakers.length, 8);
  const byName = Object.fromEntries(b.bookmakers.map((x) => [x.name, x]));
  // Source: board codes book and view here. It is not a target.
  assert.deepEqual(byName.SportyBet.flags,
    { convert: 'source', book: true, view: true, track: false });
  // Adapter targets: local conversion shape only. No code is minted,
  // so book, view and track stay false until a live route proves them.
  for (const name of ['Bet9ja', '1xBet', 'BetKing', 'MSport', 'Betano', 'Premier Bet']) {
    assert.deepEqual(byName[name].flags,
      { convert: 'local-shape', book: false, view: false, track: false }, name);
    assert.equal(byName[name].codeMinted, false, name);
  }
  assert.deepEqual(byName.Betway.flags,
    { convert: 'refused', book: false, view: false, track: false });
  assert.equal(b.counts.listed, 8);
  assert.equal(b.counts.liveProvenRoutes, 0);
});

test('coverage: only the mapped market carries, the rest stay behind', async () => {
  const b = await (await fetch(base + '/api/bookmakers/coverage')).json();
  for (const x of b.bookmakers.filter((y) => y.flags.convert === 'local-shape')) {
    assert.deepEqual(x.marketsCarry, ['1x2'], x.name);
    assert.ok(x.marketsStay.includes('over-under'), x.name);
    assert.ok(x.marketsStay.includes('btts'), x.name);
    assert.ok(x.marketsStay.includes('corners'), x.name);
    assert.match(x.note, /no live bookmaker call/i, x.name);
  }
  const betway = b.bookmakers.find((y) => y.name === 'Betway');
  assert.deepEqual(betway.marketsCarry, []);
});

test('coverage page: plain list, honest limits, no banned dash', async () => {
  const page = await (await fetch(base + '/bookmakers')).text();
  assert.match(page, /Supported bookmakers/);
  assert.match(page, /Betway conversion is refused/);
  assert.match(page, /1x2/);
  assert.ok(!page.includes('\u2014'));
  assert.ok(!page.includes('\u2013'));
});
