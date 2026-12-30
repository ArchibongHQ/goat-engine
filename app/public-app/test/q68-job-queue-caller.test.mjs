// Q68 first real caller: lifecycle reminder dispatch runs through the
// infra-obs job queue, with priority lanes and a starvation cap.
// In-memory contract only. Postgres backing and a deployed worker are
// the DONE gate, not claimed here.
import test from 'node:test';
import assert from 'node:assert/strict';
import { JobQueue, QUEUE_CONFIG, drain } from '../../qqueue/infra-obs/src/queue.mjs';
import { createLifecycleAlerts } from '../lifecycle-alerts.mjs';

const DAY = 24 * 60 * 60 * 1000;

test('Q68 lanes: critical claims before normal before bulk, bad lane refused', () => {
  const q = new JobQueue({ now: () => 1000 });
  q.enqueue('bulk-job', {}, { lane: 'bulk' });
  q.enqueue('normal-job', {}, { lane: 'normal' });
  q.enqueue('critical-job', {}, { lane: 'critical' });
  assert.equal(q.claim().type, 'critical-job');
  assert.equal(q.claim().type, 'normal-job');
  assert.equal(q.claim().type, 'bulk-job');
  assert.throws(() => q.enqueue('x', {}, { lane: 'urgent' }), /lane/);
  assert.deepEqual(QUEUE_CONFIG.lanes, ['critical', 'normal', 'bulk']);
  assert.ok(Number.isInteger(QUEUE_CONFIG.starvationCap) && QUEUE_CONFIG.starvationCap >= 1);
});

test('Q68 starvation cap: a due bulk job drains after the cap, not last', () => {
  const q = new JobQueue({ now: () => 1000, starvationCap: 2 });
  q.enqueue('bulk-job', {}, { lane: 'bulk' });
  for (let i = 0; i < 5; i++) q.enqueue('critical-job', { i }, { lane: 'critical' });
  const order = [];
  let job;
  while ((job = q.claim())) { order.push(job.type); q.complete(job.id); }
  assert.deepEqual(order.slice(0, 3), ['critical-job', 'critical-job', 'bulk-job']);
  assert.equal(order.length, 6);
});

test('Q68 duplicate key runs once and failure dead-letters after last attempt', async () => {
  let clock = 1000;
  const q = new JobQueue({ now: () => clock, maxAttempts: 2, baseBackoffMs: 10 });
  let runs = 0;
  const a = q.enqueue('notify', {}, { idempotencyKey: 'n1', lane: 'normal' });
  const b = q.enqueue('notify', {}, { idempotencyKey: 'n1', lane: 'normal' });
  assert.equal(b.duplicate, true);
  assert.equal(a.job.id, b.job.id);
  await drain(q, { notify: () => { runs += 1; } });
  assert.equal(runs, 1);

  q.enqueue('notify', {}, { idempotencyKey: 'n2', lane: 'bulk' });
  await drain(q, { notify: () => { throw new Error('send failed'); } });
  clock += 100;
  await drain(q, { notify: () => { throw new Error('send failed'); } });
  assert.equal(q.deadLetters().length, 1);
  assert.equal(q.deadLetters()[0].idempotencyKey, 'n2');
  assert.equal(q.stats().dead, 1);
});

test('Q68 caller: consent queues reminder jobs, duplicate consent runs once', () => {
  let clock = Date.UTC(2026, 11, 19, 12, 0, 0);
  const expiry = clock + 3 * DAY;
  const alerts = createLifecycleAlerts({ now: () => clock, expiryFor: () => expiry });
  const first = alerts.consent('user-1', { channel: 'email', consent: true });
  assert.equal(first.status, 'scheduled');
  assert.equal(first.queue.pending, 3);
  const again = alerts.consent('user-1', { channel: 'email', consent: true });
  assert.equal(again.queue.pending, 3, 'duplicate consent must not queue duplicates');

  clock = expiry + DAY; // expiry-minus-24h and expiry reminders are due
  const s1 = alerts.status('user-1');
  assert.equal(s1.outbox.length, 2);
  assert.equal(s1.queue.done, 2);
  assert.equal(s1.queue.pending, 1, 'win-back job stays queued until due');
  const s2 = alerts.status('user-1');
  assert.equal(s2.outbox.length, 2, 'second read must not resend');
  assert.equal(s2.queue.done, 2);
  // Payload hygiene: no contact detail rides in the queued job or outbox.
  assert.ok(!JSON.stringify(s2).includes('@'));
});

test('Q68 caller: unsubscribe leaves queued jobs harmless, re-consent requeues', () => {
  let clock = Date.UTC(2026, 11, 19, 12, 0, 0);
  const expiry = clock + 3 * DAY;
  const alerts = createLifecycleAlerts({ now: () => clock, expiryFor: () => expiry });
  alerts.consent('user-2', { channel: 'push', consent: true });
  alerts.unsubscribe('user-2');
  clock = expiry + DAY;
  assert.equal(alerts.status('user-2').outbox.length, 0);
  alerts.consent('user-2', { channel: 'push', consent: true });
  clock = expiry + 8 * DAY; // win-back reminder comes due
  const s = alerts.status('user-2');
  assert.equal(s.outbox.length, 1, 're-consent after unsubscribe must dispatch again');
});

test('Q68 starvation cap: normal lane progresses under replenished critical and bulk', () => {
  const q = new JobQueue({ now: () => 1000, starvationCap: 2 });
  q.enqueue('normal-job', {}, { lane: 'normal' });
  const order = [];
  for (let round = 0; round < 6; round++) {
    q.enqueue('critical-job', { round }, { lane: 'critical' });
    q.enqueue('bulk-job', { round }, { lane: 'bulk' });
    const job = q.claim();
    order.push(job.type);
    q.complete(job.id);
  }
  assert.ok(order.includes('normal-job'),
    `normal lane must claim within the cap window, got ${order.join(',')}`);
});

test('Q68 caller: one account status read never drains another account', () => {
  let clock = Date.UTC(2026, 11, 19, 12, 0, 0);
  const expiry = clock + 3 * DAY;
  const alerts = createLifecycleAlerts({ now: () => clock, expiryFor: () => expiry });
  alerts.consent('user-a', { channel: 'email', consent: true });
  alerts.consent('user-b', { channel: 'email', consent: true });
  clock = expiry + DAY;
  const sa = alerts.status('user-a');
  assert.equal(sa.outbox.length, 2);
  assert.equal(sa.queue.done, 2, 'only user-a jobs may drain on user-a read');
  const sb = alerts.status('user-b');
  assert.equal(sb.outbox.length, 2);
});

test('Q68 caller: failing reminder retries alone, sibling still dispatches', () => {
  let clock = Date.UTC(2026, 11, 19, 12, 0, 0);
  const expiry = clock + 3 * DAY;
  let failFirst = true;
  const alerts = createLifecycleAlerts({
    now: () => clock, expiryFor: () => expiry,
    sendReminder: (rem) => {
      if (failFirst && rem.kind === 'expiry-minus-24h') throw new Error('send failed');
    },
  });
  alerts.consent('user-c', { channel: 'email', consent: true });
  clock = expiry + DAY;
  const s1 = alerts.status('user-c');
  assert.equal(s1.outbox.length, 1, 'sibling reminder dispatches despite the failure');
  assert.equal(s1.outbox[0].kind, 'expiry');
  failFirst = false;
  clock += 60 * 1000; // past retry backoff
  const s2 = alerts.status('user-c');
  assert.equal(s2.outbox.length, 2, 'failed reminder retries on its own job');
});

test('Q68 caller: unsubscribed job never reaches the send hook', () => {
  let clock = Date.UTC(2026, 11, 19, 12, 0, 0);
  const expiry = clock + 3 * DAY;
  const sent = [];
  const alerts = createLifecycleAlerts({
    now: () => clock, expiryFor: () => expiry,
    sendReminder: (rem) => sent.push(rem.kind),
  });
  alerts.consent('user-d', { channel: 'email', consent: true });
  alerts.unsubscribe('user-d');
  clock = expiry + DAY;
  const s = alerts.status('user-d');
  assert.equal(s.outbox.length, 0);
  assert.deepEqual(sent, [], 'cancelled reminder must not be sent');
});

test('Q68 filtered claims never move the shared starvation streak', () => {
  const q = new JobQueue({ now: () => 1000, starvationCap: 2 });
  q.enqueue('bulk-job', {}, { lane: 'bulk' });
  q.enqueue('critical-job', {}, { lane: 'critical' });
  q.enqueue('critical-job', {}, { lane: 'critical' });
  q.enqueue('mine', {}, { lane: 'bulk' });
  // Two unfiltered critical claims reach the cap.
  assert.equal(q.claim().type, 'critical-job');
  assert.equal(q.claim().type, 'critical-job');
  // A filtered claim for one caller must not reset the streak that
  // protects the unfiltered queue.
  assert.equal(q.claim((j) => j.type === 'mine').type, 'mine');
  q.enqueue('critical-job', {}, { lane: 'critical' });
  assert.equal(q.claim().type, 'bulk-job',
    'bulk must claim at the cap despite an intervening filtered claim');
});

