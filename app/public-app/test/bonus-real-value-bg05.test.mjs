// BG-05 bonus real value calculator, 18 Dec 2026. AT-BG-05: a bonus
// with stated wagering rules shows its real value, the stake and odds
// needed to clear it, and the terms that cut the value. Terms are as
// supplied by the user. Nothing is fetched from a bookmaker and
// nothing is stored. Localhost proof only.
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.mjs';
import { bonusRealValue } from '../bonus-tools.mjs';

let server, base;
before(async () => {
  server = createApp({ env: {} });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  base = `http://127.0.0.1:${server.address().port}`;
});
after(() => server.close());

test('bonus only wagering: turnover, expected cost and real value', () => {
  // 10,000 bonus, wager 5x bonus = 50,000 turnover. At a supplied
  // 5 percent margin the expected cost of clearing is 2,500, so the
  // real value is about 7,500, not 10,000.
  const r = bonusRealValue({ bonusNaira: 10000, wageringMultiple: 5,
    wageringBase: 'bonus', minOdds: 1.8, marginPct: 5 });
  assert.equal(r.ok, true);
  assert.equal(r.turnoverNaira, 50000);
  assert.equal(r.expectedClearingCostNaira, 2500);
  assert.equal(r.realValueNaira, 7500);
  assert.equal(r.breakEvenWinRatePct, 55.56);
  assert.match(r.lines.join('\n'), /Real value: about 7,500 naira/);
  assert.match(r.lines.join('\n'), /estimate/i);
});

test('deposit plus bonus base and stake cap cut the value, named', () => {
  // 10,000 deposit + 10,000 bonus, wager 10x both = 200,000 turnover.
  // Margin 5 percent: expected cost 10,000. Real value about zero.
  // A 2,000 stake cap forces at least 100 bets.
  const r = bonusRealValue({ bonusNaira: 10000, depositNaira: 10000,
    wageringMultiple: 10, wageringBase: 'deposit-plus-bonus',
    minOdds: 2.0, maxStakeNaira: 2000, expiryDays: 7, marginPct: 5 });
  assert.equal(r.ok, true);
  assert.equal(r.turnoverNaira, 200000);
  assert.equal(r.realValueNaira, 0);
  assert.equal(r.minBetsAtStakeCap, 100);
  assert.equal(r.turnoverPerDayNaira, 28571.43);
  const text = r.lines.join('\n');
  assert.match(text, /deposit plus bonus/);
  assert.match(text, /stake cap/i);
  assert.match(text, /100 bets/);
  assert.match(text, /7 days/);
});

test('value can go negative and says so plainly', () => {
  const r = bonusRealValue({ bonusNaira: 5000, wageringMultiple: 20,
    wageringBase: 'bonus', minOdds: 1.5, marginPct: 8 });
  assert.equal(r.ok, true);
  assert.equal(r.realValueNaira, -3000);
  assert.match(r.lines.join('\n'), /worth less than nothing/i);
});

test('margin defaults only as a labelled assumption', () => {
  const r = bonusRealValue({ bonusNaira: 10000, wageringMultiple: 5,
    wageringBase: 'bonus', minOdds: 1.8 });
  assert.equal(r.ok, true);
  assert.equal(r.marginPct, 5);
  assert.equal(r.marginAssumed, true);
  assert.match(r.lines.join('\n'), /assumed 5 percent margin/i);
});

test('bad terms refuse, nothing guessed', () => {
  const good = { bonusNaira: 10000, wageringMultiple: 5,
    wageringBase: 'bonus', minOdds: 1.8 };
  for (const bad of [
    { ...good, bonusNaira: 0 }, { ...good, bonusNaira: '10000' },
    { ...good, wageringMultiple: 0 }, { ...good, wageringMultiple: 1000 },
    { ...good, wageringBase: 'everything' },
    { ...good, wageringBase: 'deposit-plus-bonus' },
    { ...good, minOdds: 1 }, { ...good, minOdds: 101 },
    { ...good, marginPct: 0 }, { ...good, marginPct: 60 },
    { ...good, maxStakeNaira: -1 }, { ...good, expiryDays: 0 },
    { ...good, expiryDays: 1.5 }, {},
  ]) {
    assert.equal(bonusRealValue(bad).ok, false, JSON.stringify(bad));
  }
});

test('route: calculator over HTTP, page names it, unknown fields refuse', async () => {
  const res = await fetch(base + '/api/bonus/real-value', { method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ bonusNaira: 10000, wageringMultiple: 5,
      wageringBase: 'bonus', minOdds: 1.8, marginPct: 5 }) });
  assert.equal(res.status, 200);
  const body = await res.json();
  assert.equal(body.realValueNaira, 7500);
  const bad = await fetch(base + '/api/bonus/real-value', { method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ bonusNaira: 10000, wageringMultiple: 5,
      wageringBase: 'bonus', minOdds: 1.8, accountId: 'x' }) });
  assert.equal(bad.status, 422);
  const page = await (await fetch(base + '/')).text();
  assert.match(page, /bonus real value/i);
  assert.ok(!page.includes(String.fromCharCode(0x2014)));
  assert.ok(!page.includes(String.fromCharCode(0x2013)));
});
