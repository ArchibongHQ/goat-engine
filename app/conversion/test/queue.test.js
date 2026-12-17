// CP-36 queue hardening: bounded concurrency and backlog, backpressure
// before any quota charge, cancel while queued, retention bounds, and
// a poll cursor so partial directions stream instead of resending.
// Offline only. The service here is a gated fake, so no bookmaker,
// account or network is touched and no code is ever minted.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createFanOutJobs } from '../src/spike.js';

const legs = [{ fixtureId: 'f1', market: '1x2', selection: 'home' }];
const tick = () => new Promise((r) => setImmediate(r));

// Gated fake service: each direction waits until the test releases it.
function gatedService() {
  const gates = [];
  const calls = [];
  let charges = 0;
  return {
    gates, calls,
    get charges() { return charges; },
    killSwitches: { isOff: () => false },
    chargeAttempt() { charges += 1; return 'charged'; },
    attemptDirection({ targetBookmaker, legs: jobLegs }) {
      calls.push(targetBookmaker);
      return new Promise((resolve) => gates.push(() => resolve({
        targetBookmaker, status: 'complete', code: null,
        legs: jobLegs.map((l) => ({ ...l, ok: true, flags: [] })),
        flags: ['odds-may-differ'],
      })));
    },
    releaseAll() { while (gates.length) gates.shift()(); },
  };
}

const start = (jobs, userId, key, targets = ['Bet9ja']) => jobs.start({
  userId, idempotencyKey: key, sourceBookmaker: 'SportyBet',
  targetBookmakers: targets, legs,
});

test('queue: concurrency cap, FIFO order, queue position, poll cursor', async () => {
  const service = gatedService();
  const jobs = createFanOutJobs(service, { maxConcurrentJobs: 1, maxQueuedJobs: 5 });
  const a = start(jobs, 'u1', 'a', ['Bet9ja', 'BetKing']);
  const b = start(jobs, 'u2', 'b');
  const c = start(jobs, 'u3', 'c');
  assert.equal(a.status, 'running');
  assert.equal(a.quotaCharged, 1);
  assert.equal(b.status, 'queued');
  assert.equal(b.queuePosition, 1);
  assert.equal(b.quotaCharged, 0); // charged when the attempt starts, not while waiting
  assert.equal(c.queuePosition, 2);
  assert.deepEqual(service.calls, ['Bet9ja']); // one job, one direction at a time

  // Partial results stream: first direction lands, cursor skips it next poll.
  service.gates.shift()();
  await tick(); await tick();
  const mid = jobs.get(a.id, 'u1');
  assert.equal(mid.status, 'running');
  assert.deepEqual(mid.progress, { done: 1, total: 2 });
  assert.equal(mid.directions.length, 1);
  const streamed = jobs.get(a.id, 'u1', { sinceDirection: 1 });
  assert.equal(streamed.directions.length, 0);
  assert.equal(streamed.nextDirection, 1);

  service.releaseAll();
  await tick(); await tick(); await tick();
  assert.equal(jobs.get(a.id, 'u1').status, 'complete');
  assert.equal(jobs.get(b.id, 'u2').status, 'running'); // FIFO: b before c
  assert.equal(jobs.get(c.id, 'u3').queuePosition, 1);
  service.releaseAll();
  await tick(); await tick();
  service.releaseAll();
  await tick(); await tick();
  assert.equal(jobs.get(c.id, 'u3').status, 'complete');
  assert.equal(service.charges, 3);
  assert.deepEqual(jobs.stats(), {
    queued: 0, running: 0, retained: 3,
    limits: { maxConcurrentJobs: 1, maxQueuedJobs: 5, maxActivePerUser: 5,
      maxTargets: 20, maxLegs: 50, maxRetainedJobs: 200 },
  });
});

test('queue: full backlog refuses before charge, same key retries after drain', async () => {
  const service = gatedService();
  const jobs = createFanOutJobs(service,
    { maxConcurrentJobs: 1, maxQueuedJobs: 1, maxActivePerUser: 10 });
  const a = start(jobs, 'u1', 'a');
  const b = start(jobs, 'u2', 'b');
  const refused = start(jobs, 'u3', 'c');
  assert.equal(refused.status, 'queue-full');
  assert.equal(refused.id, null);
  assert.equal(refused.quotaCharged, 0);
  assert.ok(refused.flags.includes('queue-full'));
  // A duplicate of a known job still returns that job while full.
  const dup = start(jobs, 'u2', 'b');
  assert.equal(dup.id, b.id);
  assert.equal(dup.duplicate, true);
  assert.equal(service.charges, 1); // only the running job has charged

  service.releaseAll();
  await tick(); await tick();
  service.releaseAll();
  await tick(); await tick();
  assert.equal(jobs.get(a.id, 'u1').status, 'complete');
  const retried = start(jobs, 'u3', 'c'); // key was never recorded
  assert.equal(retried.status, 'running');
  assert.equal(retried.quotaCharged, 1);
  service.releaseAll();
  await tick(); await tick();
  assert.equal(service.charges, 3);
});

test('queue: one user cannot fill the backlog alone', async () => {
  const service = gatedService();
  const jobs = createFanOutJobs(service,
    { maxConcurrentJobs: 1, maxQueuedJobs: 10, maxActivePerUser: 2 });
  start(jobs, 'u1', 'a');
  start(jobs, 'u1', 'b');
  const refused = start(jobs, 'u1', 'c');
  assert.equal(refused.status, 'queue-full');
  assert.ok(refused.flags.includes('per-user-limit'));
  assert.equal(refused.quotaCharged, 0);
  const other = start(jobs, 'u2', 'd'); // other users still get in
  assert.equal(other.status, 'queued');
  service.releaseAll();
  await tick(); await tick();
  service.releaseAll();
  await tick(); await tick();
  service.releaseAll();
  await tick(); await tick();
});

test('queue: cancel while queued charges nothing, owner fence, running refuses', async () => {
  const service = gatedService();
  const jobs = createFanOutJobs(service, { maxConcurrentJobs: 1 });
  const a = start(jobs, 'u1', 'a');
  const b = start(jobs, 'u2', 'b');
  assert.equal(jobs.cancel(b.id, 'someone-else'), null);
  const cancelled = jobs.cancel(b.id, 'u2');
  assert.equal(cancelled.status, 'cancelled');
  assert.equal(cancelled.quotaCharged, 0);
  assert.equal(jobs.cancel(a.id, 'u1').status, 'running'); // in flight, honest refusal
  service.releaseAll();
  await tick(); await tick();
  assert.equal(jobs.get(a.id, 'u1').status, 'complete');
  assert.equal(service.charges, 1); // the cancelled job never charged
  assert.deepEqual(service.calls, ['Bet9ja']);
});

test('queue: size caps and credential fields refuse before any charge', () => {
  const service = gatedService();
  const jobs = createFanOutJobs(service, { maxTargets: 2, maxLegs: 2 });
  assert.throws(() => start(jobs, 'u1', 'a', ['A', 'B', 'C']), /at most 2 target/);
  assert.throws(() => jobs.start({ userId: 'u1', idempotencyKey: 'b',
    sourceBookmaker: 'SportyBet', targetBookmakers: ['A'],
    legs: [legs[0], legs[0], legs[0]] }), /at most 2 legs/);
  assert.throws(() => jobs.start({ userId: 'u1', idempotencyKey: 'c',
    sourceBookmaker: 'SportyBet', targetBookmakers: ['A'], legs,
    password: 'never' }), /never carry credentials/);
  assert.throws(() => start(jobs, 'u1', 'x'.repeat(129)), /idempotencyKey/);
  assert.throws(() => jobs.start({ userId: 'u1', idempotencyKey: 'd',
    targetBookmakers: ['A'], legs }), /sourceBookmaker/);
  assert.equal(service.charges, 0);
  assert.equal(jobs.stats().retained, 0);
});

test('queue: finished jobs expire, retention cap evicts oldest finished only', async () => {
  let nowMs = Date.parse('2026-12-17T22:00:00Z');
  const service = gatedService();
  const jobs = createFanOutJobs(service, {
    maxConcurrentJobs: 1, jobTtlMs: 60_000, maxRetainedJobs: 2, now: () => nowMs,
  });
  const a = start(jobs, 'u1', 'a');
  service.releaseAll();
  await tick(); await tick();
  assert.equal(jobs.get(a.id, 'u1').status, 'complete');
  nowMs += 61_000; // past the idempotency and result window
  assert.equal(jobs.get(a.id, 'u1'), null);
  const again = start(jobs, 'u1', 'a'); // same key is a fresh job after expiry
  assert.notEqual(again.id, a.id);
  const b = start(jobs, 'u2', 'b');
  const c = start(jobs, 'u3', 'c');
  service.releaseAll();
  await tick(); await tick();
  service.releaseAll();
  await tick(); await tick();
  service.releaseAll();
  await tick(); await tick();
  assert.equal(jobs.stats().retained, 2); // cap held, oldest finished evicted
  assert.equal(jobs.get(again.id, 'u1'), null);
  assert.equal(jobs.get(b.id, 'u2').status, 'complete');
  assert.equal(jobs.get(c.id, 'u3').status, 'complete');
});

test('queue: adapter error detail never reaches the job view', async () => {
  const service = {
    killSwitches: { isOff: () => false },
    chargeAttempt: () => 'charged',
    attemptDirection: async () => { throw new Error('upstream said secret-ish detail'); },
  };
  const jobs = createFanOutJobs(service);
  const a = start(jobs, 'u1', 'a');
  await tick(); await tick();
  const done = jobs.get(a.id, 'u1');
  assert.equal(done.status, 'failed');
  assert.deepEqual(done.directions[0].flags, ['adapter-error']);
  assert.ok(!JSON.stringify(done).includes('secret-ish'));
  assert.ok(!('done' in done) && !('request' in a));
});
