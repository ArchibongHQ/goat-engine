// BG-06 tilt warning and BG-01 bankroll guardrail, 18 Dec 2026.
// AT-BG-06: a stake well above the usual unit after a settled loss
// shows the tilt warning and a pause option; normal stakes show no
// warning. AT-BG-01: bankroll and unit size set the suggested stake,
// the daily loss limit warns when hit, a losing run shows the cool
// off prompt. Both checks use supplied inputs only. Nothing is
// stored and no bookmaker is called. Localhost proof only.
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.mjs';
import { tiltCheck, bankrollGuardrail } from '../guardrail-tools.mjs';

let server, base;
before(async () => {
  server = createApp({ env: {} });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  base = `http://127.0.0.1:${server.address().port}`;
});
after(() => server.close());

test('BG06: stake jump after a loss warns and offers a pause', () => {
  const r = tiltCheck({ usualUnitNaira: 1000, plannedStakeNaira: 5000,
    recent: [{ stakeNaira: 1000, result: 'won' },
      { stakeNaira: 1000, result: 'lost' }] });
  assert.equal(r.ok, true);
  assert.equal(r.level, 'tilt-warning');
  assert.equal(r.pausePrompt, true);
  assert.equal(r.plannedMultipleOfUnit, 5);
  assert.match(r.lines.join('\n'), /pause/i);
  assert.match(r.lines.join('\n'), /5 times your usual unit/i);
});

test('BG06: normal stake shows no warning', () => {
  const r = tiltCheck({ usualUnitNaira: 1000, plannedStakeNaira: 1000,
    recent: [{ stakeNaira: 1000, result: 'lost' }] });
  assert.equal(r.ok, true);
  assert.equal(r.level, 'none');
  assert.equal(r.pausePrompt, false);
});

test('BG06: loss chase without a big unit jump still flags', () => {
  // Planned stake doubles the last losing stake, three losses in a row.
  const r = tiltCheck({ plannedStakeNaira: 2000,
    recent: [{ stakeNaira: 500, result: 'lost' },
      { stakeNaira: 800, result: 'lost' },
      { stakeNaira: 1000, result: 'lost' }] });
  assert.equal(r.ok, true);
  assert.notEqual(r.level, 'none');
  assert.equal(r.losingRun, 3);
  assert.match(r.lines.join('\n'), /chasing|losing run/i);
});

test('BG06: bad inputs refuse, nothing guessed', () => {
  for (const bad of [
    {}, { plannedStakeNaira: 0, usualUnitNaira: 1000 },
    { plannedStakeNaira: '5000', usualUnitNaira: 1000 },
    { plannedStakeNaira: 5000 },
    { plannedStakeNaira: 5000, usualUnitNaira: -1 },
    { plannedStakeNaira: 5000, usualUnitNaira: 1000, recent: 'x' },
    { plannedStakeNaira: 5000, usualUnitNaira: 1000,
      recent: [{ stakeNaira: 1000, result: 'maybe' }] },
    { plannedStakeNaira: 5000, usualUnitNaira: 1000,
      recent: [{ stakeNaira: 0, result: 'lost' }] },
    { plannedStakeNaira: 5000, usualUnitNaira: 1000,
      recent: [{ stakeNaira: 1000, result: 'lost', note: 'x' }] },
  ]) assert.equal(tiltCheck(bad).ok, false, JSON.stringify(bad));
});

test('BG01: unit, daily loss limit and suggested stake from bankroll', () => {
  const r = bankrollGuardrail({ bankrollNaira: 100000, unitPct: 2,
    dailyLossLimitPct: 10, todayLossNaira: 3000, losingRun: 1 });
  assert.equal(r.ok, true);
  assert.equal(r.unitNaira, 2000);
  assert.equal(r.dailyLossLimitNaira, 10000);
  assert.equal(r.remainingLossRoomNaira, 7000);
  assert.equal(r.limitHit, false);
  assert.equal(r.coolOffPrompt, false);
  assert.equal(r.suggestedStakeNaira, 2000);
});

test('BG01: limit hit and losing run prompt a cool off, stake paused', () => {
  const r = bankrollGuardrail({ bankrollNaira: 50000, unitPct: 1,
    dailyLossLimitPct: 5, todayLossNaira: 2500, losingRun: 3,
    plannedStakeNaira: 5000 });
  assert.equal(r.ok, true);
  assert.equal(r.limitHit, true);
  assert.equal(r.coolOffPrompt, true);
  assert.equal(r.suggestedStakeNaira, 0);
  assert.match(r.lines.join('\n'), /cool off|daily loss limit/i);
  assert.match(r.lines.join('\n'), /above your unit/i);
});

test('BG01: defaults are labelled assumed, bad inputs refuse', () => {
  const r = bankrollGuardrail({ bankrollNaira: 20000 });
  assert.equal(r.ok, true);
  assert.equal(r.unitPct, 1);
  assert.equal(r.unitAssumed, true);
  assert.match(r.lines.join('\n'), /assumed/i);
  for (const bad of [
    {}, { bankrollNaira: 0 }, { bankrollNaira: 'x' },
    { bankrollNaira: 10000, unitPct: 0 },
    { bankrollNaira: 10000, unitPct: 50 },
    { bankrollNaira: 10000, dailyLossLimitPct: 101 },
    { bankrollNaira: 10000, todayLossNaira: -5 },
    { bankrollNaira: 10000, losingRun: 1.5 },
    { bankrollNaira: 10000, plannedStakeNaira: 0 },
  ]) assert.equal(bankrollGuardrail(bad).ok, false, JSON.stringify(bad));
});

test('routes: both checks over HTTP, page names them, unknown fields refuse', async () => {
  const post = (path, body) => fetch(base + path, { method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify(body) });
  const tilt = await post('/api/guardrail/tilt-check',
    { usualUnitNaira: 1000, plannedStakeNaira: 5000,
      recent: [{ stakeNaira: 1000, result: 'lost' }] });
  assert.equal(tilt.status, 200);
  assert.equal((await tilt.json()).level, 'tilt-warning');
  const bank = await post('/api/guardrail/bankroll',
    { bankrollNaira: 100000, unitPct: 2, dailyLossLimitPct: 10 });
  assert.equal(bank.status, 200);
  assert.equal((await bank.json()).unitNaira, 2000);
  const bad = await post('/api/guardrail/tilt-check',
    { usualUnitNaira: 1000, plannedStakeNaira: 5000, accountId: 'x' });
  assert.equal(bad.status, 422);
  const bad2 = await post('/api/guardrail/bankroll',
    { bankrollNaira: 1000, accountId: 'x' });
  assert.equal(bad2.status, 422);
  const page = await (await fetch(base + '/')).text();
  assert.match(page, /tilt warning/i);
  assert.match(page, /bankroll guardrail/i);
  assert.ok(!page.includes(String.fromCharCode(0x2014)));
});
