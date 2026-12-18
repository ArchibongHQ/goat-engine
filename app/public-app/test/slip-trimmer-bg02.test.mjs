// BG-02 slip trimmer warning, 18 Dec 2026. AT-BG-02: a long slip
// shows its full win chance as one honest number, the warning names
// the weakest legs, and the trimmed version shows its own win chance
// beside the original. Chance is the product of the leg confidence
// values already on the legs. No confidence, no number. Interim
// label until calibration is fitted. Localhost proof only.
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.mjs';
import { viewSlip } from '../slip-tools.mjs';

const leg = (game, odds, confidencePct) =>
  ({ game, market: '1x2', selection: 'Home', odds,
    ...(confidencePct === undefined ? {} : { confidencePct }) });
// Six legs at 50 to 80 percent. Product: .8*.75*.7*.65*.6*.5 = 8.19%.
const LONG = [leg('A v B', 1.4, 80), leg('C v D', 1.5, 75),
  leg('E v F', 1.6, 70), leg('G v H', 1.7, 65),
  leg('I v J', 1.8, 60), leg('K v L', 2.0, 50)];

let server, base;
before(async () => {
  server = createApp({ env: {} });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  base = `http://127.0.0.1:${server.address().port}`;
});
after(() => server.close());

test('long slip: full win chance is the product of leg confidence', () => {
  const r = viewSlip({ code: 'TEST01', legs: LONG });
  assert.equal(r.ok, true);
  assert.equal(r.fullSlipWinChancePct, 8.19);
  assert.match(r.lines.join('\n'), /Full slip win chance: 8\.19%/);
  assert.match(r.lines.join('\n'), /interim/i);
  assert.equal(r.legs[0].confidencePct, 80);
});

test('long fragile slip: warning names weakest legs, trimmed chance beside original', () => {
  const r = viewSlip({ legs: LONG });
  assert.equal(r.trimmer.suggested, true);
  assert.deepEqual(r.trimmer.weakestLegs.map((l) => l.game),
    ['K v L', 'I v J', 'G v H']);
  // Trimmed keeps the strongest half: 80, 75, 70 percent. Product 42%.
  assert.equal(r.trimmer.trimmed.legCount, 3);
  assert.equal(r.trimmer.trimmed.fullSlipWinChancePct, 42);
  assert.deepEqual(r.trimmer.trimmed.legs.map((l) => l.game),
    ['A v B', 'C v D', 'E v F']);
  const text = r.lines.join('\n');
  assert.match(text, /Warning: this slip is long and fragile/);
  assert.match(text, /Weakest legs: K v L \(50% confidence\)/);
  assert.match(text, /Trimmed slip: 3 legs, full slip win chance 42%/);
  assert.match(text, /original 8\.19%/);
});

test('short slip: chance shown, no trim warning', () => {
  const r = viewSlip({ legs: [leg('A v B', 1.5, 80), leg('C v D', 1.6, 75)] });
  assert.equal(r.fullSlipWinChancePct, 60);
  assert.equal(r.trimmer.suggested, false);
  assert.equal(r.trimmer.trimmed, null);
  assert.doesNotMatch(r.lines.join('\n'), /Warning: this slip is long/);
});

test('missing confidence: no number is invented', () => {
  const r = viewSlip({ legs: [leg('A v B', 1.5, 80), leg('C v D', 1.6)] });
  assert.equal(r.ok, true);
  assert.equal(r.fullSlipWinChancePct, null);
  assert.equal(r.trimmer.suggested, false);
  assert.match(r.lines.join('\n'),
    /Full slip win chance: not shown\. A leg has no confidence/);
});

test('bad confidence values refuse', () => {
  for (const bad of [0, -5, 101, '80', NaN]) {
    assert.equal(viewSlip({ legs: [leg('A v B', 1.5, bad)] }).reason,
      'confidence_invalid', String(bad));
  }
});

test('route: view over HTTP carries chance and trimmer, page names it', async () => {
  const res = await fetch(base + '/api/slip/view', { method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ legs: LONG }) });
  assert.equal(res.status, 200);
  const body = await res.json();
  assert.equal(body.fullSlipWinChancePct, 8.19);
  assert.equal(body.trimmer.suggested, true);
  const page = await (await fetch(base + '/')).text();
  assert.match(page, /full slip win chance/i);
  assert.match(page, /confidencePct/);
  assert.ok(!page.includes('\u2014'));
  assert.ok(!page.includes('\u2013'));
});
