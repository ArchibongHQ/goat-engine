// FK bookmaker canary runner. Fake adapter only in this slice:
// no live login, no stake, no browser, no booking code or secret
// is ever stored. A fake run must never dress the wall up as
// healthy. Stays BUILT until a real canary runs on the deployed
// subscriber surface and the phone check passes.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { createFakeCanaryAdapter, runBookmakerCanary } from '../canary-runner.mjs';
import { createLocalDb } from '../local-services.mjs';
import { createProduct } from '../product.mjs';

const NOW = Date.parse('2026-12-19T12:00:00Z');
const memDb = (canaryRecords = []) => ({
  data: { entitlements: [], canaryRecords }, saves: 0,
  save() { this.saves += 1; }, audit() {},
});
const productWith = (db, now = () => NOW) => createProduct({
  db, prices: {}, now, getBoard: () => ({ slips: [] }),
});

test('fake run writes direction, status, time and source only', async () => {
  const db = memDb();
  const adapter = createFakeCanaryAdapter({
    'SportyBet->Bet9ja': { status: 'complete', code: 'SECRET-CODE', token: 'x' },
    'SportyBet->BetKing': 'partial',
  });
  const r = await runBookmakerCanary({
    db, adapter, now: () => NOW,
    directions: ['SportyBet->Bet9ja', 'SportyBet->BetKing', 'SportyBet->Bet9ja'],
  });
  assert.equal(r.ok, true);
  assert.equal(r.persisted, true);
  assert.equal(r.live, false);
  assert.deepEqual(r.counts, { checked: 2, complete: 1, partial: 1, failed: 0 });
  assert.deepEqual(db.data.canaryRecords, [
    { direction: 'SportyBet->Bet9ja', status: 'complete',
      at: '2026-12-19T12:00:00.000Z', source: 'fake' },
    { direction: 'SportyBet->BetKing', status: 'partial',
      at: '2026-12-19T12:00:00.000Z', source: 'fake' },
  ]);
  assert.ok(!JSON.stringify(db.data).includes('SECRET-CODE'));
  assert.equal(db.saves, 1);
});

test('failure, bad status, throw and timeout all record failed, never healthy', async () => {
  const db = memDb();
  const adapter = createFakeCanaryAdapter({
    'A->B': 'failed', 'A->C': 'healthy', 'A->D': new Error('boom SECRET'),
    'A->E': () => new Promise(() => {}),
  });
  const r = await runBookmakerCanary({
    db, adapter, now: () => NOW, timeoutMs: 20,
    directions: ['A->B', 'A->C', 'A->D', 'A->E'],
  });
  assert.deepEqual(r.counts, { checked: 4, complete: 0, partial: 0, failed: 4 });
  assert.ok(db.data.canaryRecords.every((x) => x.status === 'failed'));
  assert.ok(!JSON.stringify(db.data).includes('SECRET'));
});

test('persisted store fails closed: wrong shape refuses before any check', async () => {
  let calls = 0;
  const adapter = createFakeCanaryAdapter(() => { calls += 1; return 'complete'; });
  const db = memDb('not-an-array');
  await assert.rejects(
    runBookmakerCanary({ db, adapter, now: () => NOW, directions: ['A->B'] }),
    /canary_store_not_array/);
  assert.equal(calls, 0);
  assert.equal(db.data.canaryRecords, 'not-an-array');
});

test('persist failure rolls back and claims nothing stored', async () => {
  const before = [{ direction: 'A->B', status: 'complete',
    at: '2026-12-18T12:00:00.000Z', source: 'live' }];
  const db = memDb([...before]);
  db.save = () => { throw new Error('disk full'); };
  const r = await runBookmakerCanary({
    db, adapter: createFakeCanaryAdapter({ 'A->B': 'complete' }),
    now: () => NOW, directions: ['A->B'],
  });
  assert.equal(r.ok, false);
  assert.equal(r.persisted, false);
  assert.equal(r.reason, 'canary_persist_failed');
  assert.deepEqual(db.data.canaryRecords, before);
});

test('records survive a reload through the persisted local store', async () => {
  const dir = mkdtempSync(join(process.env.TMPDIR || '/tmp', 'fk-canary-'));
  const path = join(dir, 'db.json');
  const db = createLocalDb({ path });
  db.data.canaryRecords = db.data.canaryRecords || [];
  await runBookmakerCanary({
    db, adapter: createFakeCanaryAdapter({ 'A->B': 'partial' }),
    now: () => NOW, directions: ['A->B'],
  });
  const reloaded = createLocalDb({ path });
  assert.deepEqual(reloaded.data.canaryRecords, [
    { direction: 'A->B', status: 'partial',
      at: '2026-12-19T12:00:00.000Z', source: 'fake' }]);
  assert.deepEqual(Object.keys(reloaded.data.canaryRecords[0]).sort(),
    ['at', 'direction', 'source', 'status']);
  assert.ok(readFileSync(path, 'utf8').includes('canaryRecords'));
});

test('product run covers wall directions, fake never reads healthy', async () => {
  const db = memDb();
  const product = productWith(db);
  const r = await product.runBookmakerCanary(
    createFakeCanaryAdapter(() => 'complete'));
  assert.ok(r.counts.checked > 0);
  assert.equal(r.counts.checked, product.bookmakerWall().directions.length);
  const wall = product.bookmakerWall();
  assert.equal(wall.counts.checked, 0);
  assert.ok(wall.directions.every((d) => d.health !== 'healthy'));
  assert.ok(wall.directions.every((d) => d.healthLabel === 'not checked yet'));
});

test('a live-marked adapter drives healthy, degraded, down, then stale', async () => {
  // Test double only: it marks itself live to prove the wall path a
  // future gated real adapter will use. No live call happens here.
  const db = memDb();
  let clock = NOW;
  const product = productWith(db, () => clock);
  const outcomes = { 'SportyBet->Bet9ja': 'complete',
    'SportyBet->BetKing': 'partial', 'SportyBet->MSport': 'failed' };
  const adapter = async (direction) => ({ status: outcomes[direction] || 'failed' });
  adapter.live = true;
  await product.runBookmakerCanary(adapter);
  const by = Object.fromEntries(
    product.bookmakerWall().directions.map((d) => [d.direction, d]));
  assert.equal(by['SportyBet->Bet9ja'].health, 'healthy');
  assert.equal(by['SportyBet->BetKing'].health, 'degraded');
  assert.equal(by['SportyBet->MSport'].health, 'down');
  clock = NOW + 25 * 3600e3;
  const later = Object.fromEntries(
    product.bookmakerWall().directions.map((d) => [d.direction, d]));
  assert.equal(later['SportyBet->Bet9ja'].health, 'stale');
});
