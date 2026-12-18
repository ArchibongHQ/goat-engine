// CP-09 and CP-10, 18 Dec 2026: merge supplied slips with
// duplicates removed and conflicts listed, split by equal count
// and by target odds. Localhost proof only, strict counts unchanged.
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.mjs';
import { mergeSlips, splitSlip } from '../slip-tools.mjs';

const leg = (game, selection, odds, market = '1x2') => ({ game, market, selection, odds });
const A = leg('Arsenal v Chelsea', 'Home', 2.1);
const B = leg('Liverpool v Everton', 'Home', 1.8);
const C = leg('Real Madrid v Girona', 'Away', 2.5);
const D = leg('Inter v Roma', 'Draw', 3.2);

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

test('merge: 3 slips, duplicate appears once, conflict and skip listed', () => {
  const r = mergeSlips({ slips: [
    { code: 'TEST01', legs: [A, B] },
    { code: 'TEST02', legs: [A, leg('Arsenal v Chelsea', 'Away', 3.4), C] },
    { legs: [D, leg('Liverpool v Everton', 'Home', 1.9)] },
  ] });
  assert.equal(r.ok, true);
  assert.equal(r.code, null);
  assert.deepEqual(r.sourceCodes, ['TEST01', 'TEST02', null]);
  assert.deepEqual(r.legs.map((l) => l.game),
    ['Arsenal v Chelsea', 'Liverpool v Everton', 'Real Madrid v Girona', 'Inter v Roma']);
  assert.equal(r.legCount, 4);
  assert.equal(r.totalOdds, Math.round(2.1 * 1.8 * 2.5 * 3.2 * 100) / 100);
  assert.equal(r.duplicatesRemoved, 2);
  assert.deepEqual(r.skipped.map((s) => s.reason), ['duplicate', 'conflict', 'duplicate']);
  assert.match(r.skipped[2].note, /first price is kept/i);
  assert.match(r.label, /not verified/i);
  assert.match(r.label, /no booking code is minted/i);
});

test('merge: refuses one slip, too many, unknown fields and bad legs', () => {
  assert.equal(mergeSlips({ slips: [{ legs: [A] }] }).reason, 'two_slips_required');
  assert.equal(mergeSlips({ slips: Array(6).fill({ legs: [A] }) }).reason, 'too_many_slips');
  assert.equal(mergeSlips({ slips: [{ legs: [A], userId: 'x' }, { legs: [B] }] }).reason,
    'unknown_slip_fields');
  const bad = mergeSlips({ slips: [{ legs: [A] }, { legs: [leg('X v Y', 'Home', 1)] }] });
  assert.equal(bad.ok, false);
  assert.equal(bad.slipIndex, 1);
});

test('split by count: balanced parts in order, no code minted', () => {
  const r = splitSlip({ code: 'TEST01', legs: [A, B, C, D, leg('Porto v Braga', 'Home', 2)],
    mode: 'count', parts: 2 });
  assert.equal(r.ok, true);
  assert.equal(r.code, null);
  assert.equal(r.sourceCode, 'TEST01');
  assert.deepEqual(r.parts.map((p) => p.legCount), [3, 2]);
  assert.deepEqual(r.parts.flatMap((p) => p.legs.map((l) => l.game)),
    ['Arsenal v Chelsea', 'Liverpool v Everton', 'Real Madrid v Girona', 'Inter v Roma', 'Porto v Braga']);
  assert.ok(r.parts.every((p) => p.code === null && p.totalOdds > 1));
  assert.equal(splitSlip({ legs: [A, B], mode: 'count', parts: 3 }).reason, 'parts_invalid');
  assert.equal(splitSlip({ legs: [A, B], mode: 'count', parts: 1 }).reason, 'parts_invalid');
});

test('split by target odds: each full part meets target, tail is honest', () => {
  const r = splitSlip({ legs: [A, B, C, D], mode: 'target-odds', targetOdds: 3 });
  assert.equal(r.ok, true);
  assert.deepEqual(r.parts.map((p) => p.legCount), [2, 2]);
  assert.ok(r.parts.every((p) => p.targetMet && p.totalOdds >= 3));
  const tail = splitSlip({ legs: [A, leg('Porto v Braga', 'Home', 1.2)],
    mode: 'target-odds', targetOdds: 5 });
  assert.equal(tail.partCount, 1);
  assert.equal(tail.parts[0].targetMet, false);
  assert.equal(splitSlip({ legs: [A], mode: 'target-odds', targetOdds: 1 }).reason,
    'target_odds_invalid');
  assert.equal(splitSlip({ legs: [A], mode: 'sideways' }).reason, 'mode_invalid');
});

test('routes: merge and split over HTTP, unknown fields refused', async () => {
  const merged = await post('/api/slip/merge', { slips: [{ legs: [A, B] }, { legs: [B, C] }] });
  assert.equal(merged.status, 200);
  assert.equal(merged.body.legCount, 3);
  assert.equal(merged.body.duplicatesRemoved, 1);
  const split = await post('/api/slip/split', { legs: [A, B, C], mode: 'count', parts: 3 });
  assert.equal(split.status, 200);
  assert.deepEqual(split.body.parts.map((p) => p.legCount), [1, 1, 1]);
  const extra = await post('/api/slip/merge', { slips: [{ legs: [A] }, { legs: [B] }], userId: 'x' });
  assert.equal(extra.status, 422);
  assert.equal(extra.body.error, 'unknown_fields');
  const refused = await post('/api/slip/split', { legs: [A], mode: 'count', parts: 2 });
  assert.equal(refused.status, 422);
  assert.equal(refused.body.reason, 'parts_invalid');
});

test('home page carries the merge and split card, no banned dash', async () => {
  // Test-change-reason: the CSP split (B26) moved page script from
  // index.html to /app.js, so read both served surfaces. Same assertions.
  const page = await (await fetch(base + '/')).text()
    + await (await fetch(base + '/app.js')).text();
  assert.match(page, /Merge or split a slip/);
  // Routes live in the external script since the CSP split.
  const script = await (await fetch(base + '/app.js')).text();
  assert.match(script, /\/api\/slip\/merge/);
  assert.match(script, /\/api\/slip\/split/);
  assert.ok(!page.includes('\u2014'));
  assert.ok(!page.includes('\u2013'));
});
