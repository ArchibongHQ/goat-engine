import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createApp } from '../server.mjs';
import { loadBoard, boardForTier } from '../board-feed.mjs';

const dir = mkdtempSync(join(tmpdir(), 'goat-board-'));
writeFileSync(join(dir, 'codes.json'), JSON.stringify({
  date: 'final-1710', generated_at_utc: '2026-12-15T16:37:31Z',
  codes: { '3 odds': '', '1000 odds': 'RETNXD' },
  slips: [{ category: 'thousand_odds', display_name: '1000 odds', code: 'RETNXD', status: 'booked', legs: 13, combined_odds: 1176.36, shortfall: null }],
}));
writeFileSync(join(dir, 'verdicts.json'), JSON.stringify({
  date: '2026-12-15',
  verdicts: [
    { eventId: 'sr:match:1', home: 'A', away: 'B', league: 'L', kickoff_wat: '2026-12-15 20:00:00+01:00', verdict: 'SELECTION', market: 'Over 1.5', outcome: 'Yes', odds: 1.8, c_hat: 70, lb_ev: 0.05, rationale: 'data backed' },
    { eventId: 'sr:match:2', home: 'C', away: 'D', league: 'L', verdict: 'NO_BET', no_bet_reason: 'thin data' },
  ],
}));

let server, base, token;
before(async () => {
  server = createApp({ env: {}, boardDir: dir });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  base = `http://127.0.0.1:${server.address().port}`;
});
after(() => server.close());
const post = async (path, body, headers = {}) => {
  const r = await fetch(base + path, { method: 'POST', headers: { 'content-type': 'application/json', ...headers }, body: JSON.stringify(body) });
  return { status: r.status, body: await r.json() };
};

// Test-change-reason: owner order 16 Dec 2026 wires Feeling Lucky in app, tier-fenced.
test('loadBoard reads delivered run, empty slips disclosed', () => {
  const b = loadBoard({ dir });
  assert.equal(b.status, 'published');
  assert.deepEqual(b.counts, { fixtures: 2, selections: 1, noBets: 1, bookedSlips: 1 });
  assert.equal(b.slips.find((s) => s.name === '3 odds').code, null);
  assert.equal(b.feelingLucky.available, false);
});

test('missing board is honest empty, never invented', () => {
  const b = loadBoard({ dir: join(dir, 'nope') });
  assert.equal(b.status, 'empty'); assert.equal(b.slips.length, 0);
});

test('free trial gets summary and clean pick, codes gated', async () => {
  const b = await (await fetch(base + '/api/board')).json();
  assert.equal(b.access, 'summary');
  assert.equal(b.freeTrialPick.home, 'A');
  assert.equal(b.slips[0].code, null);
  assert.equal(b.fixtures.length, 0);
});

test('entitled paid tier gets full board with SportyBet load link', async () => {
  const reg = await post('/api/auth/register', { email: 'board@example.com', password: 'password123', ageDeclared18: true });
  token = reg.body.token;
  const co = await post('/api/payments/checkout', { tier: 'odogwu', days: 1, provider: 'paystack' }, { authorization: `Bearer ${token}` });
  await post('/api/payments/simulate-success', { reference: co.body.checkout.reference });
  const b = await (await fetch(base + '/api/board', { headers: { authorization: `Bearer ${token}` } })).json();
  assert.equal(b.access, 'full');
  assert.equal(b.slips[0].code, 'RETNXD');
  assert.equal(b.slips[0].loadUrl, 'https://www.sportybet.com/ng/?shareCode=RETNXD');
  assert.equal(b.fixtures.length, 2);
  const slips = await (await fetch(base + '/api/board/slips', { headers: { authorization: `Bearer ${token}` } })).json();
  assert.equal(slips.slips.length, 2);
});

test('board page section served', async () => {
  const html = await (await fetch(base + '/board')).text();
  assert.ok(html.includes('Daily Board'));
  assert.ok(html.includes('loadDailyBoard'));
});
