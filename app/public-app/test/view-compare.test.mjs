// CP-03 and CP-06, 18 Dec 2026: view a supplied slip as readable
// text with kick off and status, and compare source and target odds
// side by side. Localhost proof only, strict counts unchanged.
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.mjs';
import { viewSlip, compareOdds } from '../slip-tools.mjs';
import { policyFor } from '../rate-limit.mjs';

const leg = (game, selection, odds, extra = {}) =>
  ({ game, market: '1x2', selection, odds, ...extra });
const A = leg('Arsenal v Chelsea', 'Home', 2.1,
  { kickoff: '2026-12-18T18:00:00Z', status: 'scheduled' });
const B = leg('Liverpool v Everton', 'Home', 1.8);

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

test('view: readable slip with kick off in WAT, status and total odds', () => {
  const r = viewSlip({ code: 'TEST01', bookmaker: 'SportyBet', legs: [A, B] });
  assert.equal(r.ok, true);
  assert.equal(r.code, 'TEST01');
  assert.equal(r.legCount, 2);
  assert.equal(r.totalOdds, 3.78);
  assert.equal(r.legs[0].kickoff, '2026-12-18T18:00:00.000Z');
  assert.equal(r.legs[0].status, 'scheduled');
  assert.equal(r.legs[1].kickoff, null);
  assert.equal(r.legs[1].status, 'not supplied');
  const text = r.lines.join('\n');
  assert.match(text, /SportyBet code TEST01/);
  assert.match(text, /1\. Arsenal v Chelsea/);
  assert.match(text, /1x2: Home @ 2\.10/);
  assert.match(text, /Kick off 18 Dec 2026, 19:00 WAT\. Status: scheduled\./);
  assert.match(text, /Kick off not supplied\. Status: not supplied\./);
  assert.match(text, /Total odds 3\.78/);
  assert.match(r.label, /not verified/i);
});

test('view: refuses bad kick off, bad status and unknown fields', () => {
  assert.equal(viewSlip({ legs: [leg('A v B', 'Home', 2, { kickoff: 'soon' })] }).reason,
    'kickoff_invalid');
  assert.equal(viewSlip({ legs: [leg('A v B', 'Home', 2, { status: 'won' })] }).reason,
    'status_invalid');
  assert.equal(viewSlip({ legs: [{ ...B, userId: 'x' }] }).reason, 'unknown_leg_fields');
  assert.equal(viewSlip({ legs: [B], userId: 'x' }).reason, 'unknown_slip_fields');
  assert.equal(viewSlip({ legs: [] }).reason, 'legs_required');
});

test('compare: per leg and total difference, better side named', () => {
  const r = compareOdds({
    source: { code: 'TEST01', bookmaker: 'SportyBet', legs: [A, B] },
    target: { code: 'TEST02', bookmaker: 'Bet9ja', legs: [
      leg('Arsenal v Chelsea', 'Home', 2.2),
      leg('Liverpool v Everton', 'Home', 1.75),
    ] },
  });
  assert.equal(r.ok, true);
  assert.equal(r.matchedCount, 2);
  assert.deepEqual(r.rows.map((x) => [x.sourceOdds, x.targetOdds, x.difference, x.better]),
    [[2.1, 2.2, 0.1, 'target'], [1.8, 1.75, -0.05, 'source']]);
  assert.equal(r.sourceTotalOdds, 3.78);
  assert.equal(r.targetTotalOdds, 3.85);
  assert.equal(r.totalDifference, 0.07);
  assert.equal(r.betterTotal, 'target');
  assert.equal(r.returnPer1000.source, 3780);
  assert.equal(r.returnPer1000.target, 3850);
  assert.equal(r.returnPer1000.difference, 70);
  assert.match(r.lines.join('\n'), /Arsenal v Chelsea.*2\.10.*2\.20.*\+0\.10/s);
  assert.match(r.label, /not verified/i);
  assert.match(r.label, /no booking code is minted/i);
});

test('compare: unmatched legs are named, never dropped in silence', () => {
  const r = compareOdds({
    source: { legs: [A, B] },
    target: { legs: [leg('Arsenal v Chelsea', 'Home', 2.2),
      leg('Inter v Roma', 'Draw', 3.2)] },
  });
  assert.equal(r.ok, true);
  assert.equal(r.matchedCount, 1);
  assert.deepEqual(r.sourceOnly.map((l) => l.game), ['Liverpool v Everton']);
  assert.deepEqual(r.targetOnly.map((l) => l.game), ['Inter v Roma']);
  // Totals cover matched legs only, so the comparison stays fair.
  assert.equal(r.sourceTotalOdds, 2.1);
  assert.equal(r.targetTotalOdds, 2.2);
  assert.match(r.lines.join('\n'), /Only on the source slip: Liverpool v Everton/);
  assert.match(r.lines.join('\n'), /Only on the target slip: Inter v Roma/);
});

test('compare: refuses duplicates, no match and unknown fields', () => {
  assert.equal(compareOdds({ source: { legs: [A, A] },
    target: { legs: [leg('Arsenal v Chelsea', 'Home', 2.2)] } }).reason, 'duplicate_leg');
  assert.equal(compareOdds({ source: { legs: [A] },
    target: { legs: [leg('Inter v Roma', 'Draw', 3.2)] } }).reason, 'no_matching_legs');
  assert.equal(compareOdds({ source: { legs: [A] } }).reason, 'target_required');
  assert.equal(compareOdds({ source: { legs: [A], userId: 'x' },
    target: { legs: [A] } }).reason, 'unknown_slip_fields');
});

test('routes: view and compare over HTTP, unknown fields refused', async () => {
  const viewed = await post('/api/slip/view', { code: 'TEST01', legs: [A, B] });
  assert.equal(viewed.status, 200);
  assert.equal(viewed.body.legCount, 2);
  const compared = await post('/api/slip/compare-odds', {
    source: { legs: [A] },
    target: { legs: [leg('Arsenal v Chelsea', 'Home', 2.2)] },
  });
  assert.equal(compared.status, 200);
  assert.equal(compared.body.betterTotal, 'target');
  const extra = await post('/api/slip/view', { legs: [B], userId: 'x' });
  assert.equal(extra.status, 422);
  assert.equal(extra.body.error, 'unknown_fields');
  const refused = await post('/api/slip/compare-odds',
    { source: { legs: [A] }, target: { legs: [B] } });
  assert.equal(refused.status, 422);
  assert.equal(refused.body.reason, 'no_matching_legs');
});

test('no-account slip tools sit in the guest rate bucket', () => {
  for (const path of ['/api/slip/view', '/api/slip/compare-odds',
    '/api/slip/merge', '/api/slip/split']) {
    assert.equal(policyFor('POST', path).name, 'guest', path);
  }
});

test('home page carries the view and compare card, no banned dash', async () => {
  // Test-change-reason: the CSP split (B26) moved page script from
  // index.html to /app.js, so read both served surfaces. Same assertions.
  const page = await (await fetch(base + '/')).text()
    + await (await fetch(base + '/app.js')).text();
  assert.match(page, /View a slip or compare odds/);
  // Routes live in the external script since the CSP split, so the
  // route check reads app.js instead of the page shell.
  const script = await (await fetch(base + '/app.js')).text();
  assert.match(script, /\/api\/slip\/view/);
  assert.match(script, /\/api\/slip\/compare-odds/);
  assert.ok(!page.includes('\u2014'));
  assert.ok(!page.includes('\u2013'));
});
