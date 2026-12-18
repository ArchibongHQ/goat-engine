// CP-02: free guest conversion, one a day, no sign up. Localhost
// proof only, stays BUILT. Stub adapters mint no code, so the result
// is a per-leg conversion report with code null, never a fake code.
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, writeFileSync, readFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createApp } from '../server.mjs';

const dir = mkdtempSync(join(tmpdir(), 'goat-guest-'));
writeFileSync(join(dir, 'codes.json'), JSON.stringify({ date: '2026-12-17', codes: {}, slips: [] }));
writeFileSync(join(dir, 'verdicts.json'), JSON.stringify({ date: '2026-12-17', verdicts: [] }));
const dbPath = join(dir, 'local-db.json');

// 22:30 WAT on 17 Dec 2026. The cap day is the Lagos day.
let clock = Date.parse('2026-12-17T21:30:00Z');
let server, base;
before(async () => {
  server = createApp({ env: {}, boardDir: dir, dbPath, now: () => new Date(clock) });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  base = `http://127.0.0.1:${server.address().port}`;
});
after(() => server.close());

const call = async (path, { method = 'GET', ua = 'guest-a', body } = {}) => {
  const r = await fetch(base + path, { method,
    headers: { 'content-type': 'application/json', 'user-agent': ua },
    ...(body ? { body: JSON.stringify(body) } : {}) });
  return { status: r.status, body: await r.json().catch(() => ({})) };
};
const legs = [{ fixtureId: 'f1', market: '1x2', selection: 'home' }];

test('guest sees the cap with no account', async () => {
  const r = await call('/api/convert/guest');
  assert.equal(r.status, 200);
  assert.equal(r.body.guest, true);
  assert.equal(r.body.accountRequired, false);
  assert.deepEqual(
    { cap: r.body.cap.dailyCap, used: r.body.cap.used, left: r.body.cap.remaining },
    { cap: 1, used: 0, left: 1 });
  assert.equal(r.body.cap.day, '2026-12-17');
  assert.equal(r.body.cap.resetsAt, '2026-12-17T23:00:00.000Z');
  assert.match(r.body.label, /1 free guest conversion a day/);
  assert.match(r.body.label, /SportyBet is the source/);
  assert.match(r.body.label, /0 live routes are proven/);
});

test('bad input and refused target never burn the cap', async () => {
  const bad = await call('/api/convert/guest', { method: 'POST', ua: 'guest-b',
    body: { idempotencyKey: 'b1', targetBookmaker: 'Bet9ja', legs: [] } });
  assert.equal(bad.status, 422);
  assert.equal(bad.body.reason, 'legs_required');
  assert.equal(bad.body.cap.remaining, 1);
  const link = await call('/api/convert/guest', { method: 'POST', ua: 'guest-b',
    body: { idempotencyKey: 'b2', targetBookmaker: 'Betway', legs } });
  assert.equal(link.status, 422);
  assert.equal(link.body.reason, 'target_refused');
  assert.equal(link.body.cap.remaining, 1);
  const smuggled = await call('/api/convert/guest', { method: 'POST', ua: 'guest-b',
    body: { idempotencyKey: 'b3', targetBookmaker: 'Bet9ja', legs, tier: 'odogwu' } });
  assert.equal(smuggled.status, 422);
  assert.equal(smuggled.body.error, 'unknown_fields');
});

test('one conversion, replay free, second refused, other guest unaffected', async () => {
  const first = await call('/api/convert/guest', { method: 'POST',
    body: { idempotencyKey: 'a1', targetBookmaker: 'Bet9ja', legs } });
  assert.equal(first.status, 200, JSON.stringify(first.body));
  assert.equal(first.body.guest, true);
  assert.equal(first.body.code, null);
  assert.equal(first.body.direction.targetBookmaker, 'Bet9ja');
  assert.equal(first.body.direction.code, null);
  assert.equal(first.body.cap.used, 1);
  assert.equal(first.body.cap.remaining, 0);
  assert.match(first.body.label, new RegExp(`status ${first.body.status}`));

  const replay = await call('/api/convert/guest', { method: 'POST',
    body: { idempotencyKey: 'a1', targetBookmaker: 'Bet9ja', legs } });
  assert.equal(replay.status, 200);
  assert.equal(replay.body.idempotentReplay, true);
  assert.equal(replay.body.cap.used, 1);

  const second = await call('/api/convert/guest', { method: 'POST',
    body: { idempotencyKey: 'a2', targetBookmaker: 'BetKing', legs } });
  assert.equal(second.status, 429);
  assert.equal(second.body.reason, 'guest_daily_cap_reached');
  assert.equal(second.body.cap.remaining, 0);
  assert.match(second.body.label, /Sign up/);

  const other = await call('/api/convert/guest', { ua: 'guest-c' });
  assert.equal(other.body.cap.remaining, 1);
});

test('parallel calls from one guest cannot beat the cap', async () => {
  const [a, b] = await Promise.all([
    call('/api/convert/guest', { method: 'POST', ua: 'guest-d',
      body: { idempotencyKey: 'd1', targetBookmaker: 'Bet9ja', legs } }),
    call('/api/convert/guest', { method: 'POST', ua: 'guest-d',
      body: { idempotencyKey: 'd2', targetBookmaker: 'BetKing', legs } }),
  ]);
  assert.deepEqual([a.status, b.status].sort(), [200, 429]);
  const status = await call('/api/convert/guest', { ua: 'guest-d' });
  assert.equal(status.body.cap.used, 1);
});

test('cap survives restart, raw visitor identity is never stored, Lagos midnight resets', async () => {
  const stored = readFileSync(dbPath, 'utf8');
  assert.ok(!stored.includes('guest-a'), 'user agent stored raw');
  assert.ok(!stored.includes('127.0.0.1'), 'address stored raw');
  await new Promise((r) => server.close(r));
  server = createApp({ env: {}, boardDir: dir, dbPath, now: () => new Date(clock) });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  base = `http://127.0.0.1:${server.address().port}`;
  const sameDay = await call('/api/convert/guest');
  assert.equal(sameDay.body.cap.remaining, 0);
  await new Promise((r) => server.close(r));
  clock = Date.parse('2026-12-17T23:30:00Z'); // 00:30 WAT, 18 Dec
  server = createApp({ env: {}, boardDir: dir, dbPath, now: () => new Date(clock) });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  base = `http://127.0.0.1:${server.address().port}`;
  const next = await call('/api/convert/guest');
  assert.equal(next.body.cap.day, '2026-12-18');
  assert.equal(next.body.cap.remaining, 1);
});
