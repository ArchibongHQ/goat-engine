// B39 challenge queue, 18 Dec 2026 WAT. A real Challenge entry
// submitted on the public app survives a restart through the shared
// local store and reaches the admin moderation queue with detail and
// decision history, not as a placeholder. A decision writes history
// and audit, a second decision is 409, and a rejected entry leaves
// the public leaderboard.
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createApp as createAdmin } from '../server.mjs';
import { createApp as createPublic } from '../../public-app/server.mjs';

const PASSWORD = 'local-admin-placeholder';
const dir = mkdtempSync(join(tmpdir(), 'challenge-queue-b39-'));
const dbPath = join(dir, 'local-db.json');
const listen = async (s) => {
  await new Promise((r) => s.listen(0, '127.0.0.1', r));
  return `http://127.0.0.1:${s.address().port}`;
};
let pub, adm, pubBase, admBase;
before(async () => {
  pub = createPublic({ env: {}, dbPath });
  pubBase = await listen(pub);
  adm = createAdmin({ env: { ADMIN_UI_LOCAL_PASSWORD: PASSWORD, GOAT_LOCAL_DB: dbPath } });
  admBase = await listen(adm);
});
after(() => { pub.close(); adm.close(); });

const call = (base) => async (path, { method = 'GET', token, body } = {}) => {
  const r = await fetch(base() + path, {
    method,
    headers: { 'content-type': 'application/json',
      ...(token ? { authorization: `Bearer ${token}` } : {}) },
    ...(body ? { body: JSON.stringify(body) } : {}),
  });
  return { status: r.status, body: await r.json().catch(() => ({})) };
};
const pubCall = call(() => pubBase);
const admCall = call(() => admBase);

test('challenge entry joins admin queue for real, second decision 409', async () => {
  const reg = await pubCall('/api/auth/register', { method: 'POST',
    body: { email: 'b39@example.com', password: 'password123',
      ageDeclared18: true, legalVersion: '2026-12-draft' } });
  assert.equal(reg.status, 201, JSON.stringify(reg.body));
  // Test-change-reason: SEC-013 derives Challenge tier from server
  // entitlement; an unpaid entry is practice and stays out of the
  // prize queue, so the entrant buys JJC for real.
  const co = await pubCall('/api/payments/checkout', { method: 'POST',
    token: reg.body.token, body: { tier: 'jjc', days: 1, provider: 'paystack' } });
  assert.equal(co.status, 201, JSON.stringify(co.body));
  const sim = await pubCall('/api/payments/simulate-success', { method: 'POST',
    body: { reference: co.body.checkout.reference } });
  assert.equal(sim.body.entitlementGranted, true, JSON.stringify(sim.body));
  const kickoffAt = new Date(Date.now() + 3 * 3600e3).toISOString();
  const sub = await pubCall('/api/challenge/submit', { method: 'POST', token: reg.body.token,
    body: { tier: 'jjc', legs: [
      { eventId: 'b39-e1', selection: 'Home win', odds: 2.5, kickoffAt },
      { eventId: 'b39-e2', selection: 'Over 1.5', odds: 2.4, kickoffAt },
    ] } });
  assert.equal(sub.status, 201, JSON.stringify(sub.body));
  const entryId = sub.body.entry.id;
  assert.equal(sub.body.entry.category, 'odds-5');

  // Restart the public app on the same store: the entry and the
  // one-per-category rule must survive, so it is not in memory only.
  await new Promise((r) => pub.close(r));
  pub = createPublic({ env: {}, dbPath });
  pubBase = await listen(pub);
  const dup = await pubCall('/api/challenge/submit', { method: 'POST', token: reg.body.token,
    body: { tier: 'jjc', legs: [{ eventId: 'b39-e3', selection: 'Away win', odds: 6, kickoffAt }] } });
  assert.equal(dup.status, 422, 'category rule survives restart');

  const login = await admCall('/api/auth/login', { method: 'POST',
    body: { username: 'operator', password: PASSWORD } });
  const operator = login.body.token;
  const queue = await admCall('/api/challenge', { token: operator });
  assert.equal(queue.body.joined, true);
  const item = queue.body.queue.find((q) => q.id === entryId);
  assert.ok(item, 'real entry in admin challenge queue');
  assert.equal(item.placeholder, undefined);
  assert.equal(item.source, 'challenge_entry');
  assert.equal(item.status, 'pending');
  assert.equal(item.detail.category, 'odds-5');
  assert.equal(item.detail.tier, 'jjc');
  assert.equal(item.detail.totalOdds, 6);
  assert.equal(item.detail.legs.length, 2);
  assert.equal(item.detail.legs[0].selection, 'Home win');
  assert.deepEqual(item.detail.moderationHistory, []);

  const overview = await admCall('/api/overview', { token: operator });
  assert.equal(overview.body.counts.challengePending, 1);

  const rejected = await admCall(`/api/challenge/moderation/${entryId}`, {
    method: 'POST', token: operator,
    body: { decision: 'reject', reason: 'legs checked by hand, entry gamed' } });
  assert.equal(rejected.status, 200, JSON.stringify(rejected.body));
  assert.equal(rejected.body.item.status, 'rejected');
  assert.equal(rejected.body.item.detail.moderationHistory.length, 1);
  assert.equal(rejected.body.item.detail.moderationHistory[0].decision, 'reject');
  assert.equal(rejected.body.item.detail.moderationHistory[0].reason,
    'legs checked by hand, entry gamed');
  assert.ok(rejected.body.auditId);

  const again = await admCall(`/api/challenge/moderation/${entryId}`, {
    method: 'POST', token: operator,
    body: { decision: 'approve', reason: 'second decision must fail' } });
  assert.equal(again.status, 409);
  assert.equal(again.body.error, 'already_decided');

  // History persists in the queue and the count drops.
  const after2 = await admCall('/api/challenge', { token: operator });
  const decided = after2.body.queue.find((q) => q.id === entryId);
  assert.equal(decided.status, 'rejected');
  assert.equal(decided.detail.moderationHistory.length, 1);
  const overview2 = await admCall('/api/overview', { token: operator });
  assert.equal(overview2.body.counts.challengePending, 0);

  // Audit carries the decision.
  const adminLogin = await admCall('/api/auth/login', { method: 'POST',
    body: { username: 'admin', password: PASSWORD } });
  const audit = await admCall('/api/audit?action=challenge.moderation',
    { token: adminLogin.body.token });
  assert.equal(audit.body.entries.length, 1);
  assert.equal(audit.body.entries[0].target, entryId);

  // Rejected entry no longer counts on the public leaderboard.
  const board = await pubCall('/api/challenge/leaderboard?period=day');
  assert.equal(board.body.rows.find((r) => r.entries > 0), undefined);
});
