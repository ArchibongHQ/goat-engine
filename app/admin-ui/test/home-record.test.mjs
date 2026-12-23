import assert from 'node:assert/strict';
import { mkdtempSync, mkdirSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';
import { buildHomeRecord } from '../home-record.mjs';
import { buildOperations } from '../god-mode.mjs';
import { createApp } from '../server.mjs';

const NOW = Date.parse('2026-12-23T15:00:00+01:00');

function fixtureRun(root, name = '2026-12-23-fresh') {
  const dir = join(root, name);
  mkdirSync(dir, { recursive: true });
  const write = (file, value) => writeFileSync(join(dir, file), JSON.stringify(value));
  write('verdicts.json', { verdicts: [
    { eventId: 'e1', home: 'Alpha', away: 'Beta', league: 'League A',
      kickoff_wat: '2026-12-23 18:00:00+01:00', verdict: 'SELECTION',
      market: 'SECRET MARKET', outcome: 'SECRET PICK', odds: 1.5,
      family: 'goals', slip_eligible: true },
    { eventId: 'e2', home: 'Gamma', away: 'Delta', league: 'League B',
      kickoff_wat: '2026-12-23 18:30:00+01:00', verdict: 'NO_BET',
      no_bet_reason: 'Thin data.', family: 'goals', slip_eligible: false },
    { eventId: 'e3', home: 'Epsilon', away: 'Zeta', league: 'League A',
      kickoff_wat: '2026-12-23 20:00:00+01:00', verdict: 'SELECTION',
      market: 'SECRET MARKET', outcome: 'SECRET PICK', odds: 2.1,
      family: 'result', slip_eligible: true },
  ] });
  write('slips.json', { slips: [
    { name: '3 odds', category: 'three_odds', legs: [{ eventId: 'e1' }, { eventId: 'e3' }],
      combined_odds: 3.15, empty_reason: null },
    { name: 'Long 50', category: 'long_50', legs: [{ eventId: 'e1' }],
      combined_odds: 1.31, empty_reason: null },
    { name: 'Corners 10', category: 'corners', legs: [],
      combined_odds: null, empty_reason: 'No qualified corners leg.' },
  ] });
  write('codes.json', {
    codes: { '3 odds': 'SECRETCODE', 'Long 50': 'SECRETCODE2' },
    slips: [
      { name: '3 odds', code: 'SECRETCODE', legs: 2, achieved_odds: 3.15 },
      { name: 'Long 50', code: 'SECRETCODE2', legs: 1, achieved_odds: 1.31 },
    ],
    drops: [{ eventId: 'e3', match: 'Epsilon v Zeta', reason: 'kickoff_too_close', slip: '3 odds' }],
  });
  write('arbiter_record.json', { summary: { fixtures: 3, chosen: 2,
    chosen_goat: 1, chosen_oracle: 1, disagreements: 1, reject_both: 0,
    producer_faults: 0, factcheck_failed: 0 },
  final_picks: [{ chosen_engine: 'goat' }, { chosen_engine: 'oracle' }],
  engine_picks: [] });
  return dir;
}

test('home record joins ring, grid, hours and origin without codes or picks', () => {
  const root = mkdtempSync(join(tmpdir(), 'home-record-'));
  fixtureRun(root);
  const operations = buildOperations({ dailyRunsDir: root, now: NOW });
  const home = buildHomeRecord({ dailyRunsDir: root, operations, now: NOW,
    role: 'operator', permissions: ['operations:view'] });
  assert.equal(home.runId, '2026-12-23-fresh');
  assert.equal(home.fixtureRing.centre.analysed, 3);
  assert.equal(home.fixtureRing.centre.selections, 2);
  assert.equal(home.fixtureRing.centre.noBets, 1);
  const states = Object.fromEntries(home.fixtureRing.windows.map((w) => [w.id, w.state]));
  assert.deepEqual(states, { e1: 'lit', e2: 'dim', e3: 'warning' });
  assert.equal(home.kickoffHours.find((h) => h.hour === 18).fixtures, 2);
  assert.equal(home.kickoffHours.find((h) => h.hour === 18).selections, 1);
  const grid = Object.fromEntries(home.slipGrid.categories.map((c) => [c.name, c.state]));
  // 3 odds lost a leg at booking, so its door warns even though it coded.
  assert.deepEqual(grid, { '3 odds': 'warning', 'Long 50': 'warning', 'Corners 10': 'dim' });
  assert.equal(home.originShares.chosenGoat, 1);
  assert.equal(home.originShares.chosenOracle, 1);
  assert.equal(home.originShares.sampleSize, 2);
  assert.equal(home.money.state, 'not_permitted');
  const text = JSON.stringify(home);
  assert.equal(text.includes('SECRET'), false);
  assert.equal(text.includes('SECRET PICK'), false);
  for (const panel of [home.headline, home.fixtureRing, home.slipGrid,
    home.originShares, home.calendar, home.eventFeed]) {
    assert.ok(panel.source, 'panel names its source');
    assert.ok(panel.freshness?.state, 'panel names freshness');
  }
});

test('money panel joins only with payments permission or owner', () => {
  const root = mkdtempSync(join(tmpdir(), 'home-record-'));
  fixtureRun(root);
  const operations = buildOperations({ dailyRunsDir: root, now: NOW,
    injected: { paymentsOps: { state: 'joined', total: 4, paid: 3,
      mismatches: 1, refunds: null, disputes: null } } });
  const permitted = buildHomeRecord({ dailyRunsDir: root, operations, now: NOW,
    role: 'admin', permissions: ['operations:view', 'payments:view'] });
  assert.equal(permitted.money.state, 'joined');
  assert.equal(permitted.money.payments.paid, 3);
  assert.equal(permitted.money.tokenPass.state, 'not_purchased');
  assert.equal(permitted.money.tokenPass.remaining, null);
  const owner = buildHomeRecord({ dailyRunsDir: root, operations, now: NOW,
    role: 'owner', permissions: [] });
  assert.equal(owner.money.state, 'joined');
});

test('missing records read unknown, never green, and headline says so', () => {
  const root = mkdtempSync(join(tmpdir(), 'home-record-'));
  const operations = buildOperations({ dailyRunsDir: root, now: NOW });
  const home = buildHomeRecord({ dailyRunsDir: root, operations, now: NOW,
    role: 'operator', permissions: ['operations:view'] });
  assert.equal(home.runId, null);
  assert.equal(home.headline.state, 'unknown');
  assert.match(home.headline.sentence, /unknown/i);
  assert.equal(home.fixtureRing.state, 'unknown');
  assert.equal(home.fixtureRing.windows.length, 0);
  assert.equal(home.slipGrid.state, 'unknown');
  assert.equal(home.originShares.state, 'unknown');
  assert.equal(home.calendar.days.length, 30);
  assert.ok(home.calendar.days.every((d) => d.state === 'unknown'));
});

test('injected withheld board turns headline and feed to warning', () => {
  const root = mkdtempSync(join(tmpdir(), 'home-record-'));
  const dir = fixtureRun(root);
  writeFileSync(join(dir, 'withheld_2026-12-23.json'), JSON.stringify({
    fixed: false, failing_checks: [{ id: 'postbook_quality' }] }));
  writeFileSync(join(dir, 'release_gate.json'), JSON.stringify({
    passed: false, withheld: true, checks: {} }));
  const operations = buildOperations({ dailyRunsDir: root, now: NOW });
  const home = buildHomeRecord({ dailyRunsDir: root, operations, now: NOW,
    role: 'operator', permissions: ['operations:view'] });
  assert.equal(home.headline.state, 'failed');
  assert.match(home.headline.sentence, /withheld/i);
  assert.ok(home.eventFeed.events.some((e) => e.kind === 'withheld'));
  assert.equal(home.calendar.days.at(-1).state, 'withheld');
  assert.equal(home.quickActions.openIncidents, 1);
});

test('home route refuses anonymous, filters money, audits the view', async () => {
  const root = mkdtempSync(join(tmpdir(), 'home-route-'));
  fixtureRun(root);
  const server = createApp({ env: {
    ADMIN_UI_LOCAL_PASSWORD: 'local-admin-placeholder',
    GOAT_DAILY_RUNS_DIR: root,
  } });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  const base = `http://127.0.0.1:${server.address().port}`;
  const call = async (path, { method = 'GET', token, body } = {}) => {
    const res = await fetch(base + path, { method,
      headers: { 'content-type': 'application/json',
        ...(token ? { authorization: `Bearer ${token}` } : {}) },
      body: body === undefined ? undefined : JSON.stringify(body) });
    return { status: res.status, body: await res.json().catch(() => ({})) };
  };
  try {
    assert.equal((await call('/api/home')).status, 401);
    const login = async (role) => {
      const r = await call('/api/auth/login', { method: 'POST',
        body: { username: role, password: 'local-admin-placeholder' } });
      assert.equal(r.status, 200, JSON.stringify(r.body));
      return r.body.token;
    };
    const viewer = await login('viewer');
    const home = await call('/api/home', { token: viewer });
    assert.equal(home.status, 200, JSON.stringify(home.body));
    assert.equal(home.body.fixtureRing.centre.analysed, 3);
    assert.equal(home.body.money.state, 'not_permitted');
    assert.equal(JSON.stringify(home.body).includes('SECRET'), false);
    const owner = await login('owner');
    const ownerHome = await call('/api/home', { token: owner });
    assert.equal(ownerHome.status, 200);
    assert.notEqual(ownerHome.body.money.state, 'not_permitted');
    const audit = await call('/api/audit', { token: owner });
    assert.equal(audit.status, 200);
    assert.ok(JSON.stringify(audit.body).includes('home.view'));
  } finally {
    server.close();
  }
});
