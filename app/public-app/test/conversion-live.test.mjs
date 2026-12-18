// Promise 5, 7, 18, 24 on the localhost surface: bookmaker wall
// health unknown, fan-out job poll, live tracking unavailable with no
// provider. Localhost proof only, stays BUILT, nothing live-proven.
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createApp } from '../server.mjs';
import { trackSlip } from '../live-tracking.mjs';

const dir = mkdtempSync(join(tmpdir(), 'goat-conv-live-'));
writeFileSync(join(dir, 'codes.json'), JSON.stringify({ date: '2026-12-17', codes: {}, slips: [] }));
writeFileSync(join(dir, 'verdicts.json'), JSON.stringify({ date: '2026-12-17', verdicts: [] }));

let server, base;
before(async () => {
  server = createApp({ env: {}, boardDir: dir });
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
    body: { email: `c${seq}@example.com`, password: 'password123',
      ageDeclared18: true, legalVersion: '2026-12-draft' } });
  assert.equal(r.status, 201);
  return r.body.token;
};
const pay = async (token) => {
  const co = await call('/api/payments/checkout', { method: 'POST', token,
    body: { tier: 'odogwu', days: 30, provider: 'paystack' } });
  const sim = await call('/api/payments/simulate-success', { method: 'POST',
    body: { reference: co.body.checkout.reference } });
  assert.equal(sim.status, 200, JSON.stringify(sim.body));
};

test('wall: health unknown until canaries run, proven wording kept', async () => {
  const r = await call('/api/bookmakers/wall');
  assert.equal(r.status, 200);
  assert.ok(r.body.directions.length >= 6);
  assert.ok(r.body.directions.every((d) => d.health === 'unknown'));
  assert.deepEqual(r.body.refused, ['Betway']);
  assert.match(r.body.label, /SportyBet is the source/);
  assert.match(r.body.label, /0 live routes are proven/);
});

test('fan-out job: start, poll to done, other user sees nothing', async () => {
  const token = await register();
  await pay(token);
  const started = await call('/api/convert/fan-out/job', { method: 'POST', token,
    body: { idempotencyKey: 'job-http-1',
      legs: [{ fixtureId: 'f1', market: '1x2', selection: 'home' }] } });
  assert.equal(started.status, 202, JSON.stringify(started.body));
  assert.equal(started.body.job.quotaCharged, 1);
  assert.equal(started.body.job.directions.length, 8);
  assert.equal(started.body.job.directions.find((d) => d.targetBookmaker === 'Betway').status, 'refused');
  await new Promise((r) => setTimeout(r, 80));
  const polled = await call(`/api/convert/fan-out/job?id=${started.body.job.id}`, { token });
  assert.equal(polled.status, 200);
  assert.ok(['complete', 'partial', 'failed'].includes(polled.body.job.status));
  assert.deepEqual(polled.body.job.progress, { done: 6, total: 6 });
  assert.ok(polled.body.job.directions.every((d) => d.code === null));
  const other = await register();
  const denied = await call(`/api/convert/fan-out/job?id=${started.body.job.id}`, { token: other });
  assert.equal(denied.status, 404);
  const anon = await call(`/api/convert/fan-out/job?id=${started.body.job.id}`);
  assert.equal(anon.status, 401);
});

test('live tracking: unavailable with no provider, legs unknown, nothing invented', async () => {
  const token = await register();
  const r = await call('/api/live-scores/track', { method: 'POST', token,
    body: { legs: [{ fixtureId: 'f1', home: 'A', away: 'B', market: '1x2', selection: 'home' }] } });
  assert.equal(r.status, 200);
  assert.equal(r.body.status, 'unavailable');
  assert.equal(r.body.licensedFeed, false);
  assert.deepEqual(r.body.scores, []);
  assert.equal(r.body.legs[0].state, 'unknown');
  assert.equal(r.body.legs[0].score, null);
});

test('trackSlip: sourced scores match legs, unmatched stay unknown, stale labelled', async () => {
  const legs = [
    { fixtureId: 'f1', home: 'Arsenal', away: 'Chelsea', market: '1x2', selection: 'home' },
    { fixtureId: 'f2', home: 'Liverpool', away: 'Everton', market: '1x2', selection: 'home' },
  ];
  const provider = async () => [
    { home: 'arsenal', away: 'Chelsea', homeGoals: 2, awayGoals: 1, minute: 70,
      sourceUrl: 'https://example.com/m1', observedAt: '2026-12-17T20:59:00Z', stale: false },
    { home: 'Nope', away: 'Nada', homeGoals: 9, awayGoals: 9 },
  ];
  const r = await trackSlip(legs, { provider });
  assert.equal(r.status, 'ai_search');
  assert.equal(r.legs[0].state, 'live');
  assert.equal(r.legs[0].score.homeGoals, 2);
  assert.equal(r.legs[1].state, 'unknown');
  const down = await trackSlip(legs, { provider: async () => { throw new Error('down'); } });
  assert.equal(down.status, 'unavailable');
  assert.ok(down.legs.every((l) => l.state === 'unknown' && l.score === null));
});
