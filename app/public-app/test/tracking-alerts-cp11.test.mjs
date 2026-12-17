// CP-11, 18 Dec 2026: live tracking alerts. Kick-off, goal, cut,
// stale and full-time alerts fire once per sourced change, a score
// never settles a leg, and no channel claims delivery without a
// sender. Localhost proof only, strict counts unchanged.
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { createTrackingAlerts, diffLegAlerts, legCutState }
  from '../tracking-alerts.mjs';
import { normalizeAiSearchScores } from '../product.mjs';
import { createApp } from '../server.mjs';

const T = Date.parse('2026-12-18T12:00:00Z'); // 13:00 WAT
const score = (homeGoals, awayGoals, extra = {}) => ({
  home: 'Arsenal', away: 'Chelsea', homeGoals, awayGoals, minute: 10,
  sourceUrl: 'https://example.com/m1', observedAt: '2026-12-18T12:00:00Z',
  stale: false, finished: false, ...extra });
const LEGS = [{ fixtureId: 'f1', home: 'Arsenal', away: 'Chelsea',
  market: 'Under 2.5', selection: 'Under 2.5' }];

function harness({ sender = null } = {}) {
  const db = { data: {}, audit() {}, save() {} };
  let rows = [];
  const svc = createTrackingAlerts({ db, now: () => T,
    provider: async () => rows, sender });
  return { db, svc, setRows: (r) => { rows = r; } };
}

test('watch validates legs and channels, dedupes, caps, stays private', () => {
  const { svc } = harness();
  assert.equal(svc.watch('u1', { legs: [] }).reason, 'legs_required');
  assert.equal(svc.watch('u1', { legs: [{ home: 'A' }] }).reason, 'legs_required');
  assert.equal(svc.watch('u1', { legs: LEGS, channels: ['sms'] }).reason,
    'unknown_channel');
  const first = svc.watch('u1', { legs: LEGS, code: 'ABC123' });
  assert.equal(first.ok, true);
  assert.match(first.watch.label, /not resolved to legs/);
  const again = svc.watch('u1', { legs: LEGS, code: 'ABC123' });
  assert.equal(again.deduped, true);
  assert.equal(again.watch.id, first.watch.id);
  assert.equal(svc.list('u2').watches.length, 0);
  assert.equal(svc.unwatch('u2', first.watch.id).reason, 'watch_not_found');
  for (let i = 0; i < 9; i += 1) {
    svc.watch('u1', { legs: [{ home: `H${i}`, away: `A${i}` }] });
  }
  assert.equal(svc.watch('u1', { legs: [{ home: 'X', away: 'Y' }] }).reason,
    'watch_cap_reached');
  assert.equal(svc.unwatch('u1', first.watch.id).watch.status, 'stopped');
});

test('poll raises kick-off, goal, cut and full time once each', async () => {
  const { svc, setRows } = harness();
  svc.watch('u1', { legs: LEGS });
  setRows([score(0, 0)]);
  let r = await svc.poll('u1');
  assert.deepEqual(r.alerts.map((a) => a.kind), ['kickoff']);
  assert.equal(r.alerts[0].delivery.telegram.sent, false);
  assert.equal(r.alerts[0].delivery.telegram.reason, 'no_sender_wired');
  assert.equal(r.alerts[0].delivery.whatsapp.reason, 'no_sender_wired');
  // Same sourced score again: nothing new.
  r = await svc.poll('u1');
  assert.deepEqual(r.alerts, []);
  setRows([score(2, 1, { minute: 70, observedAt: '2026-12-18T13:00:00Z' })]);
  r = await svc.poll('u1');
  assert.deepEqual(r.alerts.map((a) => a.kind), ['goal', 'cut']);
  assert.match(r.alerts[1].text, /can no longer land/);
  assert.match(r.alerts[1].text, /not settled here/);
  setRows([score(2, 1, { minute: 90, finished: true,
    observedAt: '2026-12-18T13:30:00Z' })]);
  r = await svc.poll('u1');
  assert.deepEqual(r.alerts.map((a) => a.kind), ['full_time']);
  assert.equal(r.watches[0].status, 'finished');
  r = await svc.poll('u1');
  assert.deepEqual(r.alerts, []);
});

test('corrections, stale data and old scores never invent or rewind', async () => {
  const { svc, setRows } = harness();
  svc.watch('u1', { legs: [{ home: 'Arsenal', away: 'Chelsea',
    market: '1x2', selection: 'Home' }] });
  setRows([score(1, 0, { minute: 30 })]);
  let r = await svc.poll('u1');
  assert.deepEqual(r.alerts.map((a) => a.kind), ['first_score']);
  setRows([score(0, 0, { minute: 32, observedAt: '2026-12-18T12:05:00Z' })]);
  r = await svc.poll('u1');
  assert.deepEqual(r.alerts.map((a) => a.kind), ['score_corrected']);
  // An older score arriving late is ignored.
  setRows([score(3, 0, { minute: 80, observedAt: '2026-12-18T11:00:00Z' })]);
  r = await svc.poll('u1');
  assert.deepEqual(r.alerts, []);
  assert.equal(r.watches[0].legs[0].score.homeGoals, 0);
  setRows([score(0, 0, { minute: 40, stale: true,
    observedAt: '2026-12-18T12:20:00Z' })]);
  r = await svc.poll('u1');
  assert.deepEqual(r.alerts.map((a) => a.kind), ['stale']);
});

test('unavailable provider raises nothing and keeps the snapshot', async () => {
  const db = { data: {}, audit() {}, save() {} };
  const svc = createTrackingAlerts({ db, now: () => T, provider: null });
  svc.watch('u1', { legs: LEGS });
  const r = await svc.poll('u1');
  assert.equal(r.status, 'unavailable');
  assert.deepEqual(r.alerts, []);
  assert.equal(r.watches[0].legs[0].state, 'unknown');
  assert.match(r.label, /no score was guessed/);
});

test('sender results are recorded per channel, failures kept honest', async () => {
  const sent = [];
  const { svc, setRows } = harness({ sender: async ({ channel, text }) => {
    sent.push(channel);
    if (channel === 'whatsapp') throw new Error('down');
    return text.length > 0;
  } });
  svc.watch('u1', { legs: LEGS });
  setRows([score(0, 0)]);
  const r = await svc.poll('u1');
  assert.deepEqual(sent.sort(), ['telegram', 'whatsapp']);
  assert.equal(r.alerts[0].delivery.telegram.sent, true);
  assert.equal(r.alerts[0].delivery.whatsapp.sent, false);
  assert.equal(r.alerts[0].delivery.whatsapp.reason, 'sender_failed');
});

test('cut maths only where the score settles it for good', () => {
  assert.equal(legCutState('Over 2.5', 'Over 2.5', score(2, 1)), 'landed');
  assert.equal(legCutState('Under 2.5', 'Under 2.5', score(2, 1)), 'cut');
  assert.equal(legCutState('Over 2.5', 'Over 2.5', score(1, 1)), null);
  assert.equal(legCutState('BTTS', 'Yes', score(1, 1)), 'landed');
  assert.equal(legCutState('GG', 'No', score(1, 1)), 'cut');
  assert.equal(legCutState('1x2', 'Home', score(0, 3)), null);
  assert.equal(legCutState('1x2', 'Home', null), null);
});

test('finished flag survives score normalising, junk still drops', () => {
  const { scores, dropped } = normalizeAiSearchScores([
    { home: 'Arsenal', away: 'Chelsea', homeGoals: 2, awayGoals: 1,
      minute: 90, finished: true, sourceUrl: 'https://example.com/m1',
      observedAt: '2026-12-18T11:59:00Z' },
    { home: 'X', away: 'Y', homeGoals: 1, awayGoals: 0, finished: 'yes',
      sourceUrl: 'http://example.com/m2', observedAt: '2026-12-18T11:59:00Z' },
  ], T);
  assert.equal(scores.length, 1);
  assert.equal(scores[0].finished, true);
  assert.equal(dropped, 1);
  const { alerts } = diffLegAlerts([], [{ fixtureId: 'f1', home: 'Arsenal',
    away: 'Chelsea', market: '1x2', selection: 'Home', state: 'finished',
    score: { homeGoals: 2, awayGoals: 1, minute: 90, finished: true,
      sourceUrl: 'https://example.com/m1',
      observedAt: '2026-12-18T11:59:00Z', stale: false } }]);
  assert.deepEqual(alerts.map((a) => a.kind), ['first_score', 'full_time']);
});

// Route proof: auth required, own watches only, honest poll label.
let server, base;
before(async () => {
  server = createApp({ env: {} });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  base = `http://127.0.0.1:${server.address().port}`;
});
after(() => server.close());

const call = async (path, { method = 'GET', token, body } = {}) => {
  const r = await fetch(base + path, { method,
    headers: { 'content-type': 'application/json',
      ...(token ? { authorization: `Bearer ${token}` } : {}) },
    body: body ? JSON.stringify(body) : undefined });
  return { status: r.status, body: await r.json() };
};

test('routes need auth and a poll with no provider guesses nothing', async () => {
  assert.equal((await call('/api/live-scores/watches')).status, 401);
  assert.equal((await call('/api/live-scores/watch',
    { method: 'POST', body: { legs: LEGS } })).status, 401);
  const reg = await call('/api/auth/register', { method: 'POST',
    body: { email: `cp11-${Date.now()}@example.com`,
      password: 'password123', ageDeclared18: true,
      legalVersion: '2026-12-draft' } });
  const token = reg.body.token || reg.body.session?.token;
  assert.ok(token, JSON.stringify(reg.body));
  const watched = await call('/api/live-scores/watch',
    { method: 'POST', token, body: { legs: LEGS, channels: ['telegram'] } });
  assert.equal(watched.status, 201, JSON.stringify(watched.body));
  const bad = await call('/api/live-scores/watch',
    { method: 'POST', token, body: { legs: LEGS, admin: true } });
  assert.equal(bad.status, 422);
  const list = await call('/api/live-scores/watches', { token });
  assert.equal(list.body.watches.length, 1);
  const poll = await call('/api/live-scores/poll',
    { method: 'POST', token, body: {} });
  assert.equal(poll.body.status, 'unavailable');
  assert.deepEqual(poll.body.alerts, []);
  const stopped = await call('/api/live-scores/unwatch',
    { method: 'POST', token, body: { id: watched.body.watch.id } });
  assert.equal(stopped.body.watch.status, 'stopped');
});
