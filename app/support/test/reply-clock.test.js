import { test } from 'node:test';
import assert from 'node:assert/strict';
import { SupportQueue, WORKING_WINDOW, workingHoursElapsedMs } from '../src/support.js';

// All times below are Africa/Lagos (WAT, UTC+1). Working window is
// Monday to Friday, 09:00 to 17:00 Lagos time.
// 2026-12-18 is a Friday, 2026-12-21 is the next Monday.
const lagos = (s) => Date.parse(`${s}+01:00`);
const mk = () => new SupportQueue({ now: () => lagos('2026-12-21T09:00:00') });
const submit = (q, tier, createdAt) =>
  q.submit({ tier, body: 'Question', contactRef: 'user-1', createdAt });

test('working window is documented Lagos hours', () => {
  assert.equal(WORKING_WINDOW.timeZone, 'Africa/Lagos');
  assert.equal(WORKING_WINDOW.startHour, 9);
  assert.equal(WORKING_WINDOW.endHour, 17);
});

test('weekend does not count: Friday 16:00 to Monday 10:00 is 2 working hours', () => {
  const ms = workingHoursElapsedMs(lagos('2026-12-18T16:00:00'), lagos('2026-12-21T10:00:00'));
  assert.equal(ms, 2 * 3600e3);
});

test('after hours does not count: Monday 18:00 to Tuesday 10:00 is 1 working hour', () => {
  const ms = workingHoursElapsedMs(lagos('2026-12-21T18:00:00'), lagos('2026-12-22T10:00:00'));
  assert.equal(ms, 1 * 3600e3);
  assert.equal(workingHoursElapsedMs(lagos('2026-12-21T10:00:00'), lagos('2026-12-21T09:00:00')), 0);
});

test('answered inside the 4 working hour window across a weekend', () => {
  const q = mk();
  const t = submit(q, 'obong-owo', lagos('2026-12-18T16:00:00'));
  q.recordFirstReply(t.id, { at: lagos('2026-12-21T10:00:00'), role: 'owner' });
  const clock = q.replyClock(t.id, lagos('2026-12-22T12:00:00'));
  assert.equal(clock.status, 'answered-inside-window');
  assert.equal(clock.workingElapsedMs, 2 * 3600e3);
  assert.equal(clock.firstReplyAt, lagos('2026-12-21T10:00:00'));
});

test('answered late reads as answered-breached, never inside window', () => {
  const q = mk();
  const t = submit(q, 'obong-owo', lagos('2026-12-21T09:00:00'));
  q.recordFirstReply(t.id, { at: lagos('2026-12-21T14:00:00'), role: 'drafter' });
  const clock = q.replyClock(t.id);
  assert.equal(clock.status, 'answered-breached');
  assert.equal(clock.workingElapsedMs, 5 * 3600e3);
});

test('unanswered thread reads as waiting with age, then breached, never answered', () => {
  const q = mk();
  const t = submit(q, 'obong-owo', lagos('2026-12-21T09:00:00'));
  const waiting = q.replyClock(t.id, lagos('2026-12-21T11:00:00'));
  assert.equal(waiting.status, 'waiting');
  assert.equal(waiting.workingElapsedMs, 2 * 3600e3);
  assert.equal(waiting.firstReplyAt, null);
  const breached = q.replyClock(t.id, lagos('2026-12-22T10:00:00'));
  assert.equal(breached.status, 'breached');
  assert.equal(breached.workingElapsedMs, 9 * 3600e3);
  assert.equal(breached.firstReplyAt, null);
});

test('top tier unanswered threads surface first in the reply queue', () => {
  const q = mk();
  const a = submit(q, 'jjc', lagos('2026-12-21T09:00:00'));
  const b = submit(q, 'obong-owo', lagos('2026-12-21T09:00:00'));
  const c = submit(q, 'odogwu', lagos('2026-12-21T09:30:00'));
  const d = submit(q, 'jjc', lagos('2026-12-21T08:00:00'));
  q.recordFirstReply(b.id, { at: lagos('2026-12-21T10:00:00'), role: 'owner' });
  const queue = q.replyQueue(lagos('2026-12-21T11:00:00'));
  // Answered thread leaves the queue; odogwu first despite arriving later.
  assert.deepEqual(queue.map((r) => r.ticketId), [c.id, d.id, a.id]);
  assert.equal(queue[0].status, 'breached'); // instant tier, 90 working minutes, no reply
  assert.equal(queue[1].status, 'waiting');
});

test('instant tier answered at once is inside window', () => {
  const q = mk();
  const at = lagos('2026-12-21T09:00:00');
  const t = submit(q, 'odogwu', at);
  q.recordFirstReply(t.id, { at, role: 'owner' });
  assert.equal(q.replyClock(t.id).status, 'answered-inside-window');
});

test('first reply is recorded once, by staff, not before creation', () => {
  const q = mk();
  const t = submit(q, 'jjc', lagos('2026-12-21T09:00:00'));
  assert.throws(
    () => q.recordFirstReply(t.id, { at: lagos('2026-12-21T08:00:00'), role: 'owner' }),
    /before/i,
  );
  assert.throws(
    () => q.recordFirstReply(t.id, { at: lagos('2026-12-21T10:00:00'), role: 'subscriber' }),
    /staff|role/i,
  );
  q.recordFirstReply(t.id, { at: lagos('2026-12-21T10:00:00'), role: 'owner' });
  assert.throws(
    () => q.recordFirstReply(t.id, { at: lagos('2026-12-21T11:00:00'), role: 'owner' }),
    /already/i,
  );
  assert.equal(q.get(t.id).firstReplyAt, lagos('2026-12-21T10:00:00'));
});

test('answered thread no longer lists as breached', () => {
  const q = mk();
  const t = submit(q, 'obong-owo', lagos('2026-12-21T09:00:00'));
  q.recordFirstReply(t.id, { at: lagos('2026-12-21T10:00:00'), role: 'owner' });
  assert.deepEqual(q.breached(lagos('2026-12-22T10:00:00')).map((x) => x.id), []);
});
