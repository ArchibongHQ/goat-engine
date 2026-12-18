import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createApp } from '../server.mjs';
import { buildSlip, researchCost, TIER_RESEARCH } from '../strategy-builder.mjs';

const dir = mkdtempSync(join(tmpdir(), 'goat-strategy-'));
const pick = (n, market, odds, c_hat, lb_ev) => ({
  eventId: `sr:match:${n}`, home: `Home${n}`, away: `Away${n}`, league: 'L',
  verdict: 'SELECTION', market, outcome: 'Yes', odds, c_hat, lb_ev, rationale: 'data backed',
});
writeFileSync(join(dir, 'codes.json'), JSON.stringify({ date: '2026-12-17', codes: {}, slips: [] }));
writeFileSync(join(dir, 'verdicts.json'), JSON.stringify({
  date: '2026-12-17',
  verdicts: [
    pick(1, 'Over 1.5', 1.8, 72, 0.08),
    pick(2, 'Home Win', 1.6, 68, 0.05),
    pick(3, 'GG', 1.9, 64, 0.03),
    pick(4, 'Asian Handicap -0.5', 2.1, 58, 0.01),
    pick(5, 'Over 2.5', 2.4, 52, -0.04),
    pick(6, 'Under 2.5', 1.7, 80, 0.12),
    pick(7, 'Away Win', 3.2, 44, -0.15),
    { eventId: 'sr:match:8', home: 'X', away: 'Y', league: 'L', verdict: 'NO_BET', no_bet_reason: 'thin' },
  ],
}));

async function withServer(fn, opts = {}) {
  const server = createApp({ env: {}, boardDir: dir, ...opts });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  const base = `http://127.0.0.1:${server.address().port}`;
  try { await fn(base); } finally { server.close(); }
}
const post = async (base, path, body, token) => {
  const r = await fetch(base + path, {
    method: 'POST',
    headers: { 'content-type': 'application/json', ...(token ? { authorization: `Bearer ${token}` } : {}) },
    body: JSON.stringify(body || {}),
  });
  return { status: r.status, body: await r.json() };
};
async function userOnTier(base, email, tier) {
  const reg = await post(base, '/api/auth/register', { email, password: 'password123', ageDeclared18: true, legalVersion: '2026-12-draft' });
  assert.equal(reg.status, 201);
  const token = reg.body.token;
  if (tier) {
    const co = await post(base, '/api/payments/checkout', { tier, days: tier === 'obong-owo' ? 7 : 1, provider: 'paystack' }, token);
    await post(base, '/api/payments/simulate-success', { reference: co.body.checkout.reference });
  }
  return token;
}
const build = (base, token, body) => post(base, '/api/dashboard/strategy-builder', body, token);
const dash = async (base, token) => (await fetch(base + '/api/dashboard', { headers: { authorization: `Bearer ${token}` } })).json();

test('unit: cost by risk, tier variants differ', () => {
  assert.equal(researchCost({ legs: 3, risk: 'low' }), 3);
  assert.equal(researchCost({ legs: 3, risk: 'high' }), 6);
  assert.equal(TIER_RESEARCH['free-trial'].dailyUnits, 0);
  assert.ok(TIER_RESEARCH.odogwu.dailyUnits > TIER_RESEARCH['obong-owo'].dailyUnits);
  assert.ok(TIER_RESEARCH['obong-owo'].dailyUnits > TIER_RESEARCH.jjc.dailyUnits);
  assert.ok(TIER_RESEARCH.odogwu.strategies.includes('lottery-labelled'));
  assert.ok(!TIER_RESEARCH.jjc.strategies.includes('lottery-labelled'));
});

test('unit: filters hold, Under never ships, short slip disclosed', () => {
  const board = { status: 'published', date: '2026-12-17', fixtures: [
    { eventId: '1', home: 'A', away: 'B', decision: 'selection', pick: 'Over 1.5 Yes', odds: 1.8, confidencePct: 72, lbEv: 0.08 },
    { eventId: '2', home: 'C', away: 'D', decision: 'selection', pick: 'Under 2.5 Yes', odds: 1.7, confidencePct: 80, lbEv: 0.12 },
    { eventId: '3', home: 'E', away: 'F', decision: 'selection', pick: 'Home Win Yes', odds: 2.0, confidencePct: 66, lbEv: -0.02 },
  ] };
  const goals = buildSlip({ board, strategy: 'goals-rich', risk: 'low', legs: 3, targetOdds: null });
  assert.equal(goals.legs.length, 1);
  assert.equal(goals.shortfall, 2);
  const clean = buildSlip({ board, strategy: 'short-clean', risk: 'balanced', legs: 3, targetOdds: null });
  assert.deepEqual(clean.legs.map((l) => l.eventId), ['1']);
});

test('paid user builds from board picks and research balance is charged', async () => {
  await withServer(async (base) => {
    const token = await userOnTier(base, 'builder@example.com', 'jjc');
    const before = await dash(base, token);
    assert.equal(before.subscription.researchBalance.units, TIER_RESEARCH.jjc.dailyUnits);
    assert.ok(before.strategyBuilder.strategies.length >= 2);
    const r = await build(base, token, { strategy: 'story-first', risk: 'low', legs: 3, targetOdds: 4, idempotencyKey: 'build-1' });
    assert.equal(r.status, 201, JSON.stringify(r.body));
    assert.equal(r.body.ok, true);
    assert.equal(r.body.slip.legs.length, 3);
    assert.ok(r.body.slip.legs.every((l) => !/under/i.test(l.pick)));
    const product = r.body.slip.legs.reduce((a, l) => a * l.odds, 1);
    assert.ok(Math.abs(r.body.slip.combinedOdds - Math.round(product * 100) / 100) < 0.011);
    assert.equal(r.body.slip.targetMet, r.body.slip.combinedOdds >= 4);
    assert.equal(r.body.chargedUnits, 3);
    assert.equal(r.body.researchBalance.units, TIER_RESEARCH.jjc.dailyUnits - 3);
    const after = await dash(base, token);
    assert.equal(after.subscription.researchBalance.units, TIER_RESEARCH.jjc.dailyUnits - 3);
    assert.equal(after.history.strategyBuilds.length, 1);
    // Replay with the same key: same slip, no second charge.
    const replay = await build(base, token, { strategy: 'story-first', risk: 'low', legs: 3, targetOdds: 4, idempotencyKey: 'build-1' });
    assert.equal(replay.body.chargedUnits, 3);
    assert.equal(replay.body.researchBalance.units, TIER_RESEARCH.jjc.dailyUnits - 3);
    assert.equal((await dash(base, token)).history.strategyBuilds.length, 1);
  });
});

test('insufficient research balance refuses, charges nothing, builds nothing', async () => {
  await withServer(async (base) => {
    const token = await userOnTier(base, 'short@example.com', 'jjc');
    const first = await build(base, token, { strategy: 'story-first', risk: 'low', legs: 3 });
    assert.equal(first.body.ok, true);
    const refused = await build(base, token, { strategy: 'story-first', risk: 'low', legs: 3 });
    assert.equal(refused.status, 402);
    assert.equal(refused.body.ok, false);
    assert.equal(refused.body.reason, 'insufficient_research_balance');
    assert.equal(refused.body.slip, null);
    assert.equal(refused.body.chargedUnits, 0);
    assert.equal(refused.body.researchBalance.units, TIER_RESEARCH.jjc.dailyUnits - 3);
    assert.equal((await dash(base, token)).history.strategyBuilds.length, 1);
  });
});

test('tier variants: free refused, JJC leg cap and strategy gate, top tier lottery labelled', async () => {
  await withServer(async (base) => {
    const free = await userOnTier(base, 'free@example.com', null);
    const spoof = await build(base, free, { strategy: 'story-first', risk: 'low', legs: 2, tier: 'odogwu' });
    assert.equal(spoof.body.ok, false);
    assert.equal(spoof.body.chargedUnits, 0);
    const jjc = await userOnTier(base, 'jjc@example.com', 'jjc');
    const tooMany = await build(base, jjc, { strategy: 'story-first', risk: 'low', legs: TIER_RESEARCH.jjc.maxLegs + 1 });
    assert.equal(tooMany.body.reason, 'tier_leg_limit');
    assert.equal(tooMany.body.chargedUnits, 0);
    const gated = await build(base, jjc, { strategy: 'lottery-labelled', risk: 'high', legs: 2 });
    assert.equal(gated.body.reason, 'strategy_not_in_tier');
    assert.equal(gated.body.chargedUnits, 0);
    const top = await userOnTier(base, 'top@example.com', 'odogwu');
    const lottery = await build(base, top, { strategy: 'lottery-labelled', risk: 'high', legs: 2 });
    assert.equal(lottery.body.ok, true, JSON.stringify(lottery.body));
    assert.equal(lottery.body.slip.lottery, true);
    assert.equal(lottery.body.chargedUnits, 4);
  });
});

test('auth required, bad input refused without charge, page carries the builder', async () => {
  await withServer(async (base) => {
    assert.equal((await build(base, null, { strategy: 'story-first', risk: 'low', legs: 2 })).status, 401);
    const token = await userOnTier(base, 'bad@example.com', 'jjc');
    for (const body of [
      { strategy: 'nope', risk: 'low', legs: 2 },
      { strategy: 'story-first', risk: 'wild', legs: 2 },
      { strategy: 'story-first', risk: 'low', legs: 0 },
      { strategy: 'story-first', risk: 'low', legs: 2, targetOdds: 1 },
    ]) {
      const r = await build(base, token, body);
      assert.equal(r.body.ok, false, JSON.stringify(body));
      assert.equal(r.body.chargedUnits, 0);
    }
    assert.equal((await dash(base, token)).subscription.researchBalance.units, TIER_RESEARCH.jjc.dailyUnits);
    // Test-change-reason: the CSP split (B26) moved page script from
    // index.html to /app.js, so read both served surfaces. Same assertions.
    const html = await (await fetch(base + '/dashboard')).text()
      + await (await fetch(base + '/app.js')).text();
    assert.match(html, /Strategy builder/);
    // The builder route lives in the external script since the CSP split.
    const script = await (await fetch(base + '/app.js')).text();
    assert.match(script, /strategy-builder/);
    assert.equal(html.includes('—'), false);
  });
});

test('charge persists across a localhost restart with a file db', async () => {
  const dbPath = join(mkdtempSync(join(tmpdir(), 'goat-strategy-db-')), 'db.json');
  let token;
  await withServer(async (base) => {
    token = await userOnTier(base, 'persist@example.com', 'jjc');
    const r = await build(base, token, { strategy: 'short-clean', risk: 'low', legs: 2 });
    assert.equal(r.body.ok, true);
  }, { dbPath });
  await withServer(async (base) => {
    const d = await dash(base, token);
    assert.equal(d.subscription.researchBalance.units, TIER_RESEARCH.jjc.dailyUnits - 2);
    assert.equal(d.history.strategyBuilds.length, 1);
  }, { dbPath });
});

test('target odds reached early charges only built legs, even below the full-leg estimate', async () => {
  await withServer(async (base) => {
    const token = await userOnTier(base, 'early@example.com', 'jjc');
    const spend = await build(base, token, { strategy: 'story-first', risk: 'low', legs: 3 });
    assert.equal(spend.body.researchBalance.units, 2);
    const r = await build(base, token, { strategy: 'story-first', risk: 'low', legs: 5, targetOdds: 2 });
    assert.equal(r.body.ok, true, JSON.stringify(r.body));
    assert.equal(r.body.slip.legs.length, 2);
    assert.equal(r.body.slip.targetMet, true);
    assert.equal(r.body.chargedUnits, 2);
    assert.equal(r.body.researchBalance.units, 0);
  });
});
