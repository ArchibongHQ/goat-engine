import test from 'node:test';
import assert from 'node:assert/strict';
import { reconcileChecklist, mapOngoingNumbers } from '../src/checklist-reconcile.mjs';
import { boardWatchdog } from '../src/watchdog.mjs';
import { secretScan } from '../src/ops-security.mjs';

const FIXTURE = [
  '- DONE: first',
  '- BUILT: second',
  '- DROPPED: dropped item, not counted',
  '- BLOCKED: third',
  '- BUILT: fourth',
].join('\n');

test('checklist reconcile maps built ordinal to overall number', () => {
  const r = reconcileChecklist(FIXTURE, { DONE: 1, BUILT: 2, BLOCKED: 1, DROPPED: 1 });
  assert.equal(r.ok, true);
  assert.equal(r.total, 4);
  assert.deepEqual(mapOngoingNumbers(r.items, [1, 2]).map((x) => x.overall), [2, 4]);
  assert.throws(() => mapOngoingNumbers(r.items, [3]), /no BUILT item/);
});

test('checklist reconcile still parses old ONGOING and PENDING labels', () => {
  const old = ['- DONE: a', '- ONGOING: b', '- PENDING: c'].join('\n');
  const r = reconcileChecklist(old, { DONE: 1, ONGOING: 1, PENDING: 1 });
  assert.equal(r.ok, true);
  assert.deepEqual(r.counts, { DONE: 1, BUILT: 1, BLOCKED: 1, DROPPED: 0 });
});

test('checklist reconcile refuses count drift', () => {
  const r = reconcileChecklist(FIXTURE);
  assert.equal(r.ok, false);
  assert.ok(r.problems.length >= 3);
});

test('watchdog passes a fresh board with codes and matching ledger', () => {
  const now = new Date('2026-12-17T06:30:00+01:00');
  const snap = {
    publishedAt: '2026-12-17T06:00:00+01:00',
    codes: [{ code: 'A1' }, { code: 'B2' }, { code: 'C3' }],
    ledgerFingerprint: 'abc', bundleFingerprint: 'abc',
  };
  assert.deepEqual(boardWatchdog(snap, { now }), { ok: true, severity: 'ok', problems: [] });
});

test('watchdog sev2 on missing, stale, codeless and ledger mismatch', () => {
  const now = new Date('2026-12-17T06:30:00+01:00');
  assert.equal(boardWatchdog(null, { now }).severity, 'sev2');
  const base = { codes: [{ code: 'A1' }, { code: 'B2' }, { code: 'C3' }], ledgerFingerprint: 'a', bundleFingerprint: 'a' };
  assert.match(boardWatchdog({ ...base, publishedAt: '2026-12-15T06:00:00+01:00' }, { now }).problems.join(), /stale/);
  assert.match(boardWatchdog({ ...base, publishedAt: '2026-12-17T06:00:00+01:00', codes: [] }, { now }).problems.join(), /no loadable codes/);
  assert.match(boardWatchdog({ ...base, publishedAt: '2026-12-17T06:00:00+01:00', bundleFingerprint: 'b' }, { now }).problems.join(), /does not match/);
});

test('watchdog sev3 note on a thin board, never padded', () => {
  const now = new Date('2026-12-17T06:30:00+01:00');
  const snap = { publishedAt: '2026-12-17T06:00:00+01:00', codes: [{ code: 'A1' }], ledgerFingerprint: 'a', bundleFingerprint: 'a' };
  const r = boardWatchdog(snap, { now });
  assert.equal(r.ok, true);
  assert.equal(r.severity, 'sev3');
});

test('fake-dominant fixtures pass the secret scan, real-looking still flags', () => {
  assert.equal(secretScan("const secret = 'fake_fake_fake';").ok, true);
  assert.equal(secretScan("CLERK_SECRET_KEY: 'sk_test_fake_fake_fake'").ok, true);
  const realLooking = 'sk_' + 'live_' + '9f8e7d6c5b4a3210fedcba98';
  assert.equal(secretScan(`CLERK_SECRET_KEY: '${realLooking}'`).ok, false);
});
