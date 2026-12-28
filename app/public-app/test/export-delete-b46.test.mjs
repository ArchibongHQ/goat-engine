// B46 export and delete completeness: history, support, Code Hub
// and every ledger reach export for the owner only, and account
// delete removes them all while a second account keeps its rows.
// Localhost proof only, stays BUILT.
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, readFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createApp } from '../server.mjs';

const dbPath = join(mkdtempSync(join(tmpdir(), 'goat-b46-')), 'db.json');
let server, base;
before(async () => {
  server = createApp({ env: {}, dbPath });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  base = `http://127.0.0.1:${server.address().port}`;
});
after(() => server.close());

const call = async (path, { method = 'GET', token, body } = {}) => {
  const r = await fetch(base + path, { method,
    headers: { 'content-type': 'application/json',
      ...(token ? { authorization: `Bearer ${token}` } : {}) },
    ...(body ? { body: JSON.stringify(body) } : {}) });
  return { status: r.status, body: await r.json().catch(() => ({})) };
};
let seq = 0;
const register = async () => {
  seq += 1;
  const r = await call('/api/auth/register', { method: 'POST',
    body: { email: `b46-${seq}@example.com`, password: 'password123',
      ageDeclared18: true, legalVersion: '2026-12-draft' } });
  assert.equal(r.status, 201, JSON.stringify(r.body));
  return r.body.token;
};

test('export covers history support codehub ledgers, delete purges owner only', async () => {
  const a = await register();
  const b = await register();
  const db = server.goat.db;
  const idOf = async (token) => (await call('/api/auth/me', { token })).body.user.id;
  const aId = await idOf(a); const bId = await idOf(b);

  // Seed one row per surface for both accounts through real routes
  // where a route exists, direct store rows where it does not.
  for (const [token, code] of [[a, 'TEST11'], [b, 'TEST22']]) {
    assert.equal((await call('/api/support/report-problem', { method: 'POST', token,
      body: { tag: 'account', summary: `help ${code}` } })).status, 201);
    assert.equal((await call('/api/dashboard/bankroll', { method: 'POST', token,
      body: { code: `BANK-${code}`, bookmaker: 'Bet9ja', stakeNaira: 100, combinedOdds: 2 } })).status, 201);
    const hub = await call('/api/code-hub', { method: 'POST', token,
      body: { bookmaker: 'Bet9ja', category: '3-odds', code } });
    assert.equal(hub.status, 201, JSON.stringify(hub.body));
  }
  // A reports B entry: the report is A data on B row.
  const bEntry = db.data.codeHubEntries.find((e) => e.submitterId === bId);
  assert.equal((await call('/api/code-hub/report', { method: 'POST', token: a,
    body: { id: bEntry.id, reason: 'spam' } })).status, 200);
  for (const userId of [aId, bId]) {
    db.data.historyEvents = db.data.historyEvents || [];
    db.data.historyEvents.push({ userId, kind: 'query', at: '2026-12-18T01:00:00Z', detail: { channel: 'web' } });
    db.data.researchLedger = db.data.researchLedger || [];
    db.data.researchLedger.push({ userId, units: 1, day: '2026-12-18' });
    db.data.trackingWatches = db.data.trackingWatches || [];
    db.data.trackingWatches.push({ id: `w-${userId}`, userId, code: 'TEST66', status: 'watching', legs: [], alerts: [] });
    db.data.trials = db.data.trials || [];
    db.data.trials.push({ userId, startedAt: 1, expiresAt: 2, oneTimeSlips: [] });
    db.data.founding = db.data.founding || [];
    db.data.founding.push({ userId, seq: db.data.founding.length + 1, badge: 'Founding member' });
    db.data.referrals = db.data.referrals || [];
    const ref = db.data.referrals.find((r) => r.userId === userId)
      || { userId, code: `REF-${userId}`, claimedBy: [], claimedCode: null };
    if (!db.data.referrals.includes(ref)) db.data.referrals.push(ref);
    ref.claimedBy = [userId === aId ? bId : aId];
  }
  db.save();
  assert.equal((await call('/api/rewards/earn', { method: 'POST', token: a,
    body: { action: 'daily_checkin', idempotencyKey: 'b46-a' } })).status, 201);
  assert.equal((await call('/api/rewards/earn', { method: 'POST', token: b,
    body: { action: 'daily_checkin', idempotencyKey: 'b46-b' } })).status, 201);

  const expA = (await call('/api/dashboard/export', { token: a })).body;
  assert.equal(expA.historyEvents.length, 1);
  assert.equal(expA.supportThreads.length, 1);
  assert.equal(expA.bankrollEntries.length, 1);
  assert.equal(expA.researchLedger.length, 1);
  assert.deepEqual(expA.codeHubEntries.map((e) => e.code), ['TEST11']);
  assert.equal(expA.codeHubEntries[0].reports, undefined);
  assert.deepEqual(expA.codeHubReports.map((r) => r.code), ['TEST22']);
  assert.equal(expA.trackingWatches.length, 1);
  assert.equal(expA.trials.length, 1);
  assert.equal(expA.founding.length, 1);
  assert.equal(expA.referrals.length, 1);
  assert.equal(expA.loyaltyEntries.length, 1);
  assert.ok(!JSON.stringify(expA).includes(bId), 'export leaks second account id');
  const expB = (await call('/api/dashboard/export', { token: b })).body;
  assert.deepEqual(expB.codeHubEntries.map((e) => e.code), ['TEST22']);
  assert.deepEqual(expB.codeHubReports, []);

  const del = await call('/api/dashboard/account', { method: 'DELETE', token: a });
  assert.equal(del.body.deleted, true);
  assert.equal((await call('/api/dashboard/export', { token: a })).status, 401);

  const mine = (rows, key = 'userId') => (rows || []).filter((r) => r[key] === aId).length;
  const theirs = (rows, key = 'userId') => (rows || []).filter((r) => r[key] === bId).length;
  for (const key of ['users', 'historyEvents', 'supportThreads', 'bankrollEntries',
    'researchLedger', 'trackingWatches', 'trials', 'founding', 'referrals']) {
    const ownerKey = key === 'users' ? 'id' : 'userId';
    assert.equal(mine(db.data[key], ownerKey), 0, `${key} still holds deleted account`);
    assert.equal(theirs(db.data[key], ownerKey), 1, `${key} lost second account`);
  }
  assert.equal(mine(db.data.codeHubEntries, 'submitterId'), 0);
  assert.equal(theirs(db.data.codeHubEntries, 'submitterId'), 1);
  const kept = db.data.codeHubEntries.find((e) => e.submitterId === bId);
  assert.deepEqual(kept.reports, [], 'deleted reporter stays on second account entry');
  assert.equal(kept.activeReportCount, 0);
  const keptReferral = db.data.referrals.find((row) => row.userId === bId);
  assert.equal(keptReferral.claimedBy.length, 1,
    'anonymised referral accounting must stay so deletion cannot reset caps');
  assert.ok(keptReferral.claimedBy[0].startsWith('deleted-'));
  assert.ok(!JSON.stringify(db.data.referrals).includes(aId),
    'plain deleted id stays in referral accounting');
  // Disk copy agrees: the save merge must not resurrect purged rows.
  const disk = JSON.parse(readFileSync(dbPath, 'utf8'));
  assert.equal(disk.codeHubEntries.filter((e) => e.submitterId === aId).length, 0);
  assert.equal(disk.supportThreads.filter((t) => t.userId === aId).length, 0);
  // Loyalty: A entries gone, B balance and chain intact.
  const expB2 = (await call('/api/dashboard/export', { token: b })).body;
  assert.equal(expB2.loyaltyEntries.length, 1);
  const rewards = await call('/api/rewards/account', { token: b });
  assert.equal(rewards.status, 200);
  assert.ok(rewards.body.balance > 0);
});
