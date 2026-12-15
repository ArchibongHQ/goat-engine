import assert from 'node:assert/strict';
import test from 'node:test';

import { CATEGORIES, CodeHubError, createCodeHub, lagosDateKey } from '../src/index.js';

// 2026-12-15 12:00 Africa/Lagos is 11:00 UTC.
const NOON_LAGOS = Date.parse('2026-12-15T11:00:00.000Z');

function hubAt(startMs = NOON_LAGOS) {
  let current = startMs;
  const hub = createCodeHub({ now: () => current });
  return { hub, setNow: (ms) => { current = ms; }, advance: (ms) => { current += ms; } };
}

function valid(overrides = {}) {
  return {
    bookmaker: 'SportyBet',
    category: '3-odds',
    code: 'ABC123',
    submitterId: 'user-1',
    ...overrides,
  };
}

function assertCode(fn, code) {
  assert.throws(fn, (err) => err instanceof CodeHubError && err.code === code);
}

test('bookmaker is compulsory: missing, empty, whitespace, and non-string rejected', () => {
  const { hub } = hubAt();
  for (const bookmaker of [undefined, null, '', '   ', 42, {}]) {
    assertCode(() => hub.submit(valid({ bookmaker })), 'BOOKMAKER_REQUIRED');
  }
  assert.equal(hub.size, 0);
  const entry = hub.submit(valid({ bookmaker: '  SportyBet   Nigeria ' }));
  assert.equal(entry.bookmaker, 'SportyBet Nigeria');
});

test('category and code validation', () => {
  const { hub } = hubAt();
  assertCode(() => hub.submit(valid({ category: 'sure-banker' })), 'CATEGORY_INVALID');
  assertCode(() => hub.submit(valid({ category: '' })), 'CATEGORY_INVALID');
  assertCode(() => hub.submit(valid({ category: undefined })), 'CATEGORY_INVALID');
  for (const code of [undefined, null, '', '  ']) {
    assertCode(() => hub.submit(valid({ code })), 'CODE_REQUIRED');
  }
  for (const code of ['AB1', 'has space', 'bad!code', '-ABC12', 'A'.repeat(33)]) {
    assertCode(() => hub.submit(valid({ code })), 'CODE_INVALID');
  }
  for (const category of CATEGORIES) {
    const entry = hub.submit(valid({ category, code: `CODE-${category}`.replace(/[^A-Za-z0-9-]/g, 'X') }));
    assert.equal(entry.category, category);
  }
  const normalized = hub.submit(valid({ category: ' 2-Odds ', code: ' xyz-789 ' }));
  assert.equal(normalized.category, '2-odds');
  assert.equal(normalized.code, 'XYZ-789');
  assertCode(() => hub.submit(valid({ submitterId: ' ' })), 'ACTOR_REQUIRED');
});

test('duplicate bookmaker, category, and code on the same day is rejected', () => {
  const { hub } = hubAt();
  hub.submit(valid());
  assertCode(() => hub.submit(valid({ code: 'abc123', submitterId: 'user-2' })), 'DUPLICATE_CODE');
  // Same code under another category or bookmaker is a different listing.
  hub.submit(valid({ category: '5-odds' }));
  hub.submit(valid({ bookmaker: 'BetKing' }));
  assert.equal(hub.size, 3);
});

test('recency ranking: newest first, later submission wins ties', () => {
  const { hub, advance } = hubAt();
  const first = hub.submit(valid({ code: 'FIRST1' }));
  advance(60_000);
  const second = hub.submit(valid({ code: 'SECOND' }));
  const tied = hub.submit(valid({ code: 'TIED99' }));
  assert.deepEqual(
    hub.list().map((e) => e.id),
    [tied.id, second.id, first.id],
  );
  assert.deepEqual(hub.list({ category: '5-odds' }), []);
  assert.equal(hub.list({ bookmaker: 'sportybet' }).length, 3);
});

test('today-only expiry uses the Africa/Lagos date, not UTC', () => {
  // 2026-12-14T22:59Z is 23:59 Lagos on 14 Dec.
  const { hub, setNow } = hubAt(Date.parse('2026-12-14T22:59:00.000Z'));
  const old = hub.submit(valid({ code: 'OLD123' }));
  assert.equal(old.lagosDate, '2026-12-14');
  assert.equal(lagosDateKey(Date.parse('2026-12-14T23:01:00.000Z')), '2026-12-15');

  // 23:01 UTC is still 14 Dec in UTC but 00:01 Lagos on 15 Dec: removed.
  setNow(Date.parse('2026-12-14T23:01:00.000Z'));
  assert.deepEqual(hub.list(), []);
  assertCode(() => hub.get(old.id), 'NOT_FOUND');

  // A code submitted at 23:30 UTC on 14 Dec is a 15 Dec Lagos code and
  // stays live for the whole Lagos day.
  const fresh = hub.submit(valid({ code: 'NEW123', createdAt: '2026-12-14T23:01:00.000Z' }));
  assert.equal(fresh.lagosDate, '2026-12-15');
  setNow(Date.parse('2026-12-15T22:59:00.000Z')); // 23:59 Lagos, 15 Dec
  assert.deepEqual(hub.list().map((e) => e.id), [fresh.id]);
  setNow(Date.parse('2026-12-15T23:00:00.000Z')); // 00:00 Lagos, 16 Dec
  assert.deepEqual(hub.pruneExpired(), {
    removedCount: 1,
    removedIds: [fresh.id],
    lagosDate: '2026-12-16',
  });
  assert.equal(hub.size, 0);
});

test('backdated submission from a previous Lagos day is rejected', () => {
  const { hub } = hubAt();
  assertCode(
    () => hub.submit(valid({ createdAt: '2026-12-14T10:00:00.000Z' })),
    'EXPIRED',
  );
  assertCode(
    () => hub.submit(valid({ createdAt: '2026-12-16T10:00:00.000Z' })),
    'DATE_INVALID',
  );
});

test('report and moderation state transitions', () => {
  const { hub } = hubAt();
  const entry = hub.submit(valid());
  assert.equal(entry.status, 'visible');
  assert.equal(entry.moderation, 'unreviewed');

  const first = hub.report(entry.id, { reporterId: 'user-2', reason: 'spam' });
  assert.equal(first.alreadyReported, false);
  assert.equal(first.entry.status, 'reported');
  assert.equal(first.entry.activeReportCount, 1);

  // Same reporter twice does not double count; a new reporter does.
  assert.equal(hub.report(entry.id, { reporterId: 'user-2' }).alreadyReported, true);
  assert.equal(hub.report(entry.id, { reporterId: 'user-3', reason: 'wrong-code' }).entry.reportCount, 2);
  assertCode(() => hub.report(entry.id, { reporterId: 'user-4', reason: 'nope' }), 'REPORT_REASON_INVALID');
  assertCode(() => hub.report(entry.id, { reporterId: '' }), 'ACTOR_REQUIRED');

  // Reported entries stay publicly listed, flagged by status.
  assert.equal(hub.list()[0].status, 'reported');

  const approved = hub.moderate(entry.id, { action: 'approve', moderatorId: 'mod-1' });
  assert.equal(approved.status, 'visible');
  assert.equal(approved.moderation, 'approved');
  assert.equal(approved.activeReportCount, 0);
  assert.equal(approved.reportCount, 2);

  const hidden = hub.moderate(entry.id, { action: 'hide', moderatorId: 'mod-1' });
  assert.equal(hidden.status, 'hidden');
  assert.deepEqual(hub.list(), []);
  assert.equal(hub.list({ moderator: true }).length, 1);
  assertCode(() => hub.report(entry.id, { reporterId: 'user-9' }), 'INVALID_TRANSITION');
  assertCode(() => hub.moderate(entry.id, { action: 'approve', moderatorId: 'mod-1' }), 'INVALID_TRANSITION');

  assert.equal(hub.moderate(entry.id, { action: 'restore', moderatorId: 'mod-1' }).status, 'visible');
  assert.equal(hub.moderate(entry.id, { action: 'remove', moderatorId: 'mod-1' }).status, 'removed');
  assert.deepEqual(hub.list({ moderator: true }), []);
  assert.equal(hub.list({ status: 'removed' }).length, 1);
  assertCode(() => hub.moderate(entry.id, { action: 'restore', moderatorId: 'mod-1' }), 'INVALID_TRANSITION');
  assertCode(() => hub.moderate(entry.id, { action: 'ban', moderatorId: 'mod-1' }), 'MODERATION_ACTION_INVALID');
});

test('copy, convert, and book stubs are deterministic and offline', () => {
  const { hub } = hubAt();
  const entry = hub.submit(valid());

  assert.deepEqual(hub.copyCode(entry.id), hub.copyCode(entry.id));
  assert.deepEqual(hub.copyCode(entry.id), {
    action: 'copy',
    status: 'stubbed',
    network: false,
    entryId: entry.id,
    bookmaker: 'SportyBet',
    category: '3-odds',
    code: 'ABC123',
    clipboardText: 'ABC123',
    reported: false,
  });

  const converted = hub.convertCode(entry.id, { targetBookmaker: 'BetKing' });
  assert.equal(converted.status, 'stubbed');
  assert.equal(converted.network, false);
  assert.equal(converted.convertedCode, null);
  assert.equal(hub.convertCode(entry.id, { targetBookmaker: 'sportybet' }).status, 'not-needed');
  assertCode(() => hub.convertCode(entry.id, { targetBookmaker: ' ' }), 'BOOKMAKER_REQUIRED');
  assertCode(() => hub.convertCode(entry.id, {}), 'BOOKMAKER_REQUIRED');

  const booked = hub.bookCode(entry.id);
  assert.equal(booked.status, 'stubbed');
  assert.equal(booked.network, false);
  assert.equal(booked.placed, false);
  assert.equal(booked.bookingCode, null);
  assertCode(() => hub.bookCode(entry.id, { bookmaker: 'BetKing' }), 'BOOKMAKER_MISMATCH');

  hub.moderate(entry.id, { action: 'hide', moderatorId: 'mod-1' });
  assertCode(() => hub.copyCode(entry.id), 'NOT_ACTIONABLE');
  assertCode(() => hub.bookCode('code-999999'), 'NOT_FOUND');
});

test('returned entries are copies; ids are sequential and deterministic', () => {
  const { hub } = hubAt();
  const a = hub.submit(valid({ code: 'AAAA11' }));
  const b = hub.submit(valid({ code: 'BBBB22' }));
  assert.equal(a.id, 'code-000001');
  assert.equal(b.id, 'code-000002');
  a.status = 'removed';
  a.reports.push({ reporterId: 'x' });
  assert.equal(hub.get(a.id).status, 'visible');
  assert.equal(hub.get(a.id).reports.length, 0);
});
