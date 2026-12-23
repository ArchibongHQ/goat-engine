// B51: Challenge settlement from scored records, 18 Dec 2026 WAT.
// Exact market, specifier and outcome settle a leg. A leg with no
// exact scored record stays pending at 0 points, on the public
// leaderboard, in own status and in the admin queue detail.
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, mkdirSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createApp as createPublic } from '../server.mjs';
import { createApp as createAdmin } from '../../admin-ui/server.mjs';

const PASSWORD = 'local-admin-placeholder';
const dir = mkdtempSync(join(tmpdir(), 'challenge-settlement-b51-'));
const dbPath = join(dir, 'local-db.json');
const runsDir = join(dir, 'daily-runs');
mkdirSync(join(runsDir, '2026-12-18'), { recursive: true });
writeFileSync(join(runsDir, '2026-12-18', 'scores.json'), JSON.stringify({
  date: '2026-12-18',
  picks: [
    { eventId: 'b51-e1', market: 'Goals Over 1.5', specifier: 'total=1.5',
      outcome: 'Yes', grade: { outcome: 'W' } },
    { eventId: 'b51-e2', market: 'Goals Over 1.5', specifier: 'total=1.5',
      outcome: 'Yes', grade: { outcome: 'W' } },
    // Same event as the pending leg, different market. No settle.
    { eventId: 'b51-e3', market: '1X2', specifier: '', outcome: 'Home',
      grade: { outcome: 'W' } },
  ],
}));

const listen = async (s) => {
  await new Promise((r) => s.listen(0, '127.0.0.1', r));
  return `http://127.0.0.1:${s.address().port}`;
};
let pub, adm, pubBase, admBase, token, entryId, pendingId;
before(async () => {
  pub = createPublic({ env: {}, dbPath, runsDir });
  pubBase = await listen(pub);
  adm = createAdmin({ env: { ADMIN_UI_LOCAL_PASSWORD: PASSWORD,
    GOAT_LOCAL_DB: dbPath } });
  admBase = await listen(adm);
});
after(() => { pub.close(); adm.close(); });

const call = (base, path, { method = 'GET', auth, body } = {}) =>
  fetch(base + path, { method,
    headers: { 'content-type': 'application/json',
      ...(auth ? { authorization: `Bearer ${auth}` } : {}) },
    ...(body ? { body: JSON.stringify(body) } : {}) })
    .then(async (r) => ({ status: r.status, body: await r.json() }));

test('leaderboard scores exact records and keeps the rest pending', async () => {
  const reg = await call(pubBase, '/api/auth/register', { method: 'POST',
    body: { email: 'b51@example.com', password: 'password123',
      ageDeclared18: true, legalVersion: '2026-12-draft' } });
  assert.equal(reg.status, 201, JSON.stringify(reg.body));
  token = reg.body.token;
  // Test-change-reason: SEC-013 derives Challenge tier from server
  // entitlement, so this entrant buys JJC for real instead of
  // claiming it in the body.
  const co = await call(pubBase, '/api/payments/checkout', { method: 'POST',
    auth: token, body: { tier: 'jjc', days: 1, provider: 'paystack' } });
  assert.equal(co.status, 201, JSON.stringify(co.body));
  const sim = await call(pubBase, '/api/payments/simulate-success',
    { method: 'POST', body: { reference: co.body.checkout.reference } });
  assert.equal(sim.body.entitlementGranted, true, JSON.stringify(sim.body));
  const kickoffAt = new Date(Date.now() + 3 * 3600e3).toISOString();
  const leg = (eventId, odds) => ({ eventId,
    selection: 'Goals Over 1.5 Yes', market: 'Goals Over 1.5',
    specifier: 'total=1.5', outcome: 'Yes', odds, kickoffAt });
  const win = await call(pubBase, '/api/challenge/submit',
    { method: 'POST', auth: token,
      body: { tier: 'jjc', legs: [leg('b51-e1', 2.5), leg('b51-e2', 2)] } });
  assert.equal(win.status, 201, JSON.stringify(win.body));
  entryId = win.body.entry.id;
  assert.equal(win.body.entry.status, 'pending');

  const board = await call(pubBase, '/api/challenge/leaderboard?period=day');
  assert.equal(board.status, 200);
  assert.equal(board.body.settlement.settled, 1);
  assert.equal(board.body.settlement.pending, 0);
  assert.equal(board.body.settlement.latestScoredDate, '2026-12-18');
  assert.equal(board.body.rows.length, 1);
  assert.equal(board.body.rows[0].wins, 1);
  assert.equal(board.body.rows[0].points, 5);

  // Second category entry has no exact record. It stays pending.
  const pending = await call(pubBase, '/api/challenge/submit',
    { method: 'POST', auth: token, body: { tier: 'jjc', legs: [
      { eventId: 'b51-e3', selection: 'Goals Over 1.5 Yes',
        market: 'Goals Over 1.5', specifier: 'total=1.5', outcome: 'Yes',
        odds: 120, kickoffAt }] } });
  assert.equal(pending.status, 201, JSON.stringify(pending.body));
  pendingId = pending.body.entry.id;
  const board2 = await call(pubBase, '/api/challenge/leaderboard?period=day');
  assert.equal(board2.body.settlement.pending, 1);
  assert.equal(board2.body.rows[0].pending, 1);
  assert.equal(board2.body.rows[0].points, 5);
  assert.match(board2.body.settlement.note, /Pending entries/);
});

test('own status needs auth and names the pending reason', async () => {
  const anon = await call(pubBase, '/api/challenge/status');
  assert.equal(anon.status, 401);
  const own = await call(pubBase, '/api/challenge/status', { auth: token });
  assert.equal(own.status, 200);
  const won = own.body.entries.find((e) => e.id === entryId);
  assert.equal(won.status, 'win');
  assert.equal(won.points, 5);
  assert.equal(won.settlement.source, 'scored_records');
  const waiting = own.body.entries.find((e) => e.id === pendingId);
  assert.equal(waiting.status, 'pending');
  assert.equal(waiting.points, 0);
  assert.deepEqual(waiting.settlement.pendingLegs,
    [{ eventId: 'b51-e3', reason: 'no_exact_scored_record' }]);
});

test('admin queue detail carries settlement status and points', async () => {
  const login = await call(admBase, '/api/auth/login', { method: 'POST',
    body: { username: 'operator', password: PASSWORD } });
  const queue = await call(admBase, '/api/challenge',
    { auth: login.body.token });
  const won = queue.body.queue.find((q) => q.id === entryId);
  assert.equal(won.detail.entryStatus, 'win');
  assert.equal(won.detail.points, 5);
  assert.equal(won.detail.settlement.source, 'scored_records');
  const waiting = queue.body.queue.find((q) => q.id === pendingId);
  assert.equal(waiting.detail.entryStatus, 'pending');
  assert.equal(waiting.detail.points, 0);
  assert.equal(waiting.detail.settlement.pendingLegs[0].reason,
    'no_exact_scored_record');
});
