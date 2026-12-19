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
