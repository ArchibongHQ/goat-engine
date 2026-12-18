import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  CATEGORIES, classifyCategory, periodKeys, validateSubmission, settleSlip,
  buildLeaderboard, createChallengeStore, MAX_SUBMISSIONS_PER_DAY,
  PRIZE_MULTIPLIERS, prizeMultiplier,
} from './index.js';

// 2026-12-15 is a Tuesday. 10:00 WAT = 09:00Z.
const T0 = new Date('2026-12-15T09:00:00Z');
const kickoff = (mins) => new Date(T0.getTime() + mins * 60000).toISOString();
const leg = (eventId, odds, mins = 120) =>
  ({ eventId, selection: 'Home win', odds, kickoffAt: kickoff(mins) });
const slip5 = () => [leg('e1', 2.5), leg('e2', 2)]; // total 5.00

function storeAt(start = T0) {
  let clock = start;
  return { store: createChallengeStore({ now: () => clock }),
    setNow: (d) => { clock = d; } };
}

test('categories: bands, top by odds or 40 legs, below floor is null', () => {
  assert.deepEqual(CATEGORIES.map((c) => c.id),
    ['odds-5', 'odds-100', 'odds-1000', 'odds-10000', 'odds-50000']);
  assert.equal(classifyCategory(4.99, 3), null);
  assert.equal(classifyCategory(5, 2), 'odds-5');
  assert.equal(classifyCategory(99.99, 4), 'odds-5');
  assert.equal(classifyCategory(100, 4), 'odds-100');
  assert.equal(classifyCategory(1000, 6), 'odds-1000');
  assert.equal(classifyCategory(10000, 8), 'odds-10000');
  assert.equal(classifyCategory(49999, 10), 'odds-10000');
  assert.equal(classifyCategory(50000, 10), 'odds-50000');
  assert.equal(classifyCategory(8, 40), 'odds-50000'); // 40 legs qualifies alone
  assert.equal(classifyCategory(8, 39), 'odds-5');
});

test('periodKeys use WAT day, Monday week and calendar month', () => {
  assert.deepEqual(periodKeys(T0), { day: '2026-12-15', week: '2026-12-14', month: '2026-12' });
  // 23:30Z is already 00:30 WAT next day.
  assert.equal(periodKeys('2026-12-15T23:30:00Z').day, '2026-12-16');
  // Sunday 2026-12-20 WAT belongs to the week starting Monday 2026-12-14.
  assert.equal(periodKeys('2026-12-20T12:00:00Z').week, '2026-12-14');
  assert.equal(periodKeys('2026-12-21T12:00:00Z').week, '2026-12-21');
});

test('validation: 30-minute lock, exactly 30 minutes passes', () => {
  const inside = validateSubmission(
    { tier: 'jjc', userId: 'u1', legs: [leg('e1', 5, 29)] }, { submittedAt: T0 });
  assert.equal(inside.ok, false);
  assert.ok(inside.errors.some((e) => e.code === 'lock_window'));
  const exact = validateSubmission(
    { tier: 'jjc', userId: 'u1', legs: [leg('e1', 5, 30)] }, { submittedAt: T0 });
  assert.equal(exact.ok, true);
  assert.equal(exact.category, 'odds-5');
  assert.equal(exact.totalOdds, 5);
});

test('validation: shape, odds, duplicates, floor and daily limit', () => {
  const codes = (input, opts = {}) =>
    validateSubmission(input, { submittedAt: T0, ...opts }).errors.map((e) => e.code);
  assert.ok(codes(null).includes('invalid_submission'));
  assert.ok(codes({ tier: 'jjc', userId: '', legs: slip5() }).includes('invalid_user'));
  assert.ok(codes({ tier: 'jjc', userId: 'u1', legs: [] }).includes('no_legs'));
  assert.ok(codes({ tier: 'jjc', userId: 'u1', legs: [leg('e1', 1)] }).includes('invalid_odds'));
  assert.ok(codes({ tier: 'jjc', userId: 'u1', legs: [leg('e1', 2.5), leg('e1', 2)] }).includes('duplicate_event'));
  assert.ok(codes({ tier: 'jjc', userId: 'u1', legs: [leg('e1', 4.9)] }).includes('below_minimum'));
  assert.ok(codes({ tier: 'jjc', userId: 'u1', legs: slip5() }, { submissionsToday: 5 }).includes('daily_limit'));
  assert.ok(codes({ tier: 'jjc', userId: 'u1', legs: slip5() }, { categoriesToday: ['odds-5'] }).includes('category_limit'));
  const many = Array.from({ length: 51 }, (_, i) => leg(`e${i}`, 1.1));
  assert.ok(codes({ tier: 'jjc', userId: 'u1', legs: many }).includes('too_many_legs'));
});

test('store: all five categories daily, one per category, resets next day', () => {
  assert.equal(MAX_SUBMISSIONS_PER_DAY, 5);
  const { store, setNow } = storeAt();
  const bands = [5, 100, 1000, 10000, 50000];
  for (const odds of bands)
    assert.equal(store.submit({ tier: 'jjc', userId: 'u1', legs: [leg(`e${odds}`, odds)] }).ok, true);
  const sixth = store.submit({ tier: 'jjc', userId: 'u1', legs: [leg('extra', 6)] });
  assert.equal(sixth.ok, false);
  assert.ok(sixth.errors.some((e) => e.code === 'daily_limit' || e.code === 'category_limit'));
  assert.equal(store.submit({ tier: 'jjc', userId: 'u2', legs: slip5() }).ok, true);
  const dup = store.submit({ tier: 'jjc', userId: 'u2', legs: [leg('dup', 6)] });
  assert.equal(dup.ok, false);
  assert.ok(dup.errors.some((e) => e.code === 'category_limit'));
  setNow(new Date('2026-12-16T09:00:00Z'));
  const fresh = [leg('e1', 2.5, 60 * 26), leg('e2', 2, 60 * 26)];
  assert.equal(store.submit({ tier: 'jjc', userId: 'u1', legs: fresh }).ok, true);
});

test('prize multipliers double literally per category', () => {
  assert.deepEqual(PRIZE_MULTIPLIERS, {
    'odds-5': 1, 'odds-100': 2, 'odds-1000': 4,
    'odds-10000': 8, 'odds-50000': 16,
  });
  assert.equal(prizeMultiplier('odds-50000'), 16);
  assert.throws(() => prizeMultiplier('odds-7'), TypeError);
});

test('settlement: win, loss, push, void and pending', () => {
  const legs = slip5();
  assert.deepEqual(settleSlip(legs, { e1: 'win', e2: 'win' }),
    { status: 'win', effectiveOdds: 5, points: 5,
      legResults: [{ eventId: 'e1', result: 'win' }, { eventId: 'e2', result: 'win' }] });
  assert.equal(settleSlip(legs, { e1: 'win', e2: 'loss' }).status, 'loss');
  // A known loss settles at once even while another leg is pending.
  assert.equal(settleSlip(legs, { e2: 'loss' }).status, 'loss');
  assert.equal(settleSlip(legs, { e1: 'win' }).status, 'pending');
  // Push/void legs drop out at 1.0: win pays only the winning leg.
  const reduced = settleSlip(legs, { e1: 'win', e2: 'push' });
  assert.equal(reduced.status, 'win');
  assert.equal(reduced.effectiveOdds, 2.5);
  assert.equal(settleSlip(legs, { e1: 'void', e2: 'win' }).effectiveOdds, 2);
  assert.equal(settleSlip(legs, { e1: 'push', e2: 'void' }).status, 'push');
  assert.equal(settleSlip(legs, { e1: 'void', e2: 'void' }).status, 'void');
  assert.throws(() => settleSlip(legs, { e1: 'won' }), TypeError);
});

test('store settle: unknown, double settle, partial then final', () => {
  const { store } = storeAt();
  const { entry } = store.submit({ tier: 'jjc', userId: 'u1', legs: slip5() });
  assert.equal(store.settle('nope', {}).ok, false);
  assert.equal(store.settle(entry.id, { e1: 'bogus' }).ok, false);
  assert.equal(store.settle(entry.id, { e1: 'win' }).entry.status, 'pending');
  const done = store.settle(entry.id, { e1: 'win', e2: 'win' });
  assert.equal(done.entry.status, 'win');
  assert.equal(done.entry.points, 5);
  assert.ok(done.entry.settledAt);
  const again = store.settle(entry.id, { e1: 'loss', e2: 'loss' });
  assert.equal(again.ok, false);
  assert.ok(again.errors.some((e) => e.code === 'already_settled'));
  // Returned entries are copies: mutating one cannot corrupt the store.
  done.entry.status = 'loss';
  assert.equal(store.get(entry.id).status, 'win');
});

test('pooling: by period and category, with counts', () => {
  const { store } = storeAt();
  store.submit({ tier: 'jjc', userId: 'u1', legs: slip5() });
  store.submit({ tier: 'jjc', userId: 'u2', legs: [leg('e9', 120)] });
  const day = store.pool({ period: 'day', at: T0 });
  assert.equal(day.periodKey, '2026-12-15');
  assert.equal(day.entryCount, 2);
  assert.equal(day.entrantCount, 2);
  assert.equal(day.byCategory['odds-5'], 1);
  assert.equal(day.byCategory['odds-100'], 1);
  assert.equal(day.byStatus.pending, 2);
  const top = store.pool({ period: 'week', at: T0, category: 'odds-100' });
  assert.equal(top.periodKey, '2026-12-14');
  assert.equal(top.entryCount, 1);
  assert.equal(store.pools({ period: 'month', at: T0 }).length, 5);
  assert.throws(() => store.pool({ period: 'year' }), TypeError);
  assert.throws(() => store.pool({ category: 'odds-7' }), TypeError);
});

test('leaderboards: daily/weekly/monthly windows and category filter', () => {
  const { store, setNow } = storeAt();
  const win = (userId, odds) => {
    const { entry } = store.submit({ tier:'jjc', userId, legs: [leg(`e-${userId}-${odds}`, odds, 60 * 24 * 30)] });
    store.settle(entry.id, { [entry.legs[0].eventId]: 'win' });
  };
  win('u1', 10); win('u2', 20);
  setNow(new Date('2026-12-16T09:00:00Z')); // next day, same week/month
  win('u1', 6);
  const daily = store.leaderboard({ period: 'day', at: T0 });
  assert.deepEqual(daily.rows.map((r) => [r.userId, r.points]), [['u2', 20], ['u1', 10]]);
  const weekly = store.leaderboard({ period: 'week', at: T0 });
  assert.deepEqual(weekly.rows.map((r) => [r.userId, r.points, r.wins]),
    [['u2', 20, 1], ['u1', 16, 2]]);
  assert.equal(store.leaderboard({ period: 'month', at: T0 }).rows.length, 2);
  assert.equal(store.leaderboard({ period: 'month', at: '2027-01-05T09:00:00Z' }).rows.length, 0);
  // Category filter: u2's 20 is odds-5 band, a 120 win is odds-100 band.
  setNow(T0);
  const { entry } = store.submit({ tier: 'jjc', userId: 'u3', legs: [leg('big', 120, 60 * 24 * 30)] });
  store.settle(entry.id, { big: 'win' });
  const band = store.leaderboard({ period: 'day', at: T0, category: 'odds-100' });
  assert.deepEqual(band.rows.map((r) => r.userId), ['u3']);
  assert.equal(store.leaderboard({ period: 'day', at: T0, limit: 1 }).rows.length, 1);
});

test('tie-break: points, wins, win rate, best slip, losses, first win, userId', () => {
  const mk = (userId, status, points, submittedAt) => ({
    userId, status, points, effectiveOdds: status === 'win' ? points : null, submittedAt });
  const rows = buildLeaderboard([
    mk('b-user', 'win', 10, '2026-12-15T10:00:00Z'),
    mk('a-user', 'win', 10, '2026-12-15T09:00:00Z'), // same points, earlier win
    mk('c-user', 'win', 5, '2026-12-15T08:00:00Z'),
    mk('c-user', 'win', 5, '2026-12-15T08:30:00Z'), // same points, more wins
    mk('d-user', 'win', 10, '2026-12-15T07:00:00Z'),
    mk('d-user', 'loss', 0, '2026-12-15T07:30:00Z'), // same points, worse win rate
    mk('e-user', 'loss', 0, '2026-12-15T07:00:00Z'),
  ]);
  assert.deepEqual(rows.map((r) => r.userId),
    ['c-user', 'a-user', 'b-user', 'd-user', 'e-user']);
  assert.deepEqual(rows.map((r) => r.rank), [1, 2, 3, 4, 5]);
  assert.equal(rows[3].winRate, 0.5);
});

test('monthly no-loss: needs 12 settled, zero losses, at least one win', () => {
  const { store, setNow } = storeAt(new Date('2026-12-01T09:00:00Z'));
  let n = 0;
  const play = (userId, result) => {
    const day = 1 + Math.floor(n / 1); // one odds-5 entry per category per day
    setNow(new Date(Date.UTC(2026, 11, day, 9)));
    const eventId = `ev${n++}`;
    const { entry, ok } = store.submit(
      { tier: 'jjc', userId, legs: [leg(eventId, 6, 60 * 24 * 40)] });
    assert.equal(ok, true);
    store.settle(entry.id, { [eventId]: result });
  };
  // u1: 11 wins + 1 push = 12 settled, no loss -> qualifies.
  for (let i = 0; i < 11; i++) play('u1', 'win');
  play('u1', 'push');
  // u2: 11 wins only -> below the minimum. (Separate day counter via n is
  // fine: each user is limited per day, and days only move forward.)
  for (let i = 0; i < 11; i++) play('u2', 'win');
  // u3: 12 settled but one loss -> excluded.
  for (let i = 0; i < 11; i++) play('u3', 'win');
  play('u3', 'loss');

  const board = store.monthlyNoLoss({ at: new Date('2026-12-20T09:00:00Z') });
  assert.equal(board.periodKey, '2026-12');
  assert.equal(board.minSettled, 12);
  assert.deepEqual(board.rows.map((r) => r.userId), ['u1']);
  assert.equal(board.rows[0].settled, 12);
  assert.equal(board.rows[0].pushes, 1);
  // A different month is empty.
  assert.equal(store.monthlyNoLoss({ at: '2027-01-10T09:00:00Z' }).rows.length, 0);
});

test('B51 scored records: exact identity settles, eventId alone stays pending', () => {
  const { store } = storeAt();
  const exact = store.submit({ tier: 'jjc', userId: 'u1', legs: [
    { eventId: 'e1', selection: 'Goals Over 1.5 Yes', market: 'Goals Over 1.5',
      specifier: 'total=1.5', outcome: 'Yes', odds: 2.5, kickoffAt: kickoff(120) },
    { eventId: 'e2', selection: 'Handicap Away (+2.5)', odds: 2, kickoffAt: kickoff(120) },
  ] });
  assert.equal(exact.ok, true, JSON.stringify(exact));
  assert.equal(exact.entry.legs[0].market, 'Goals Over 1.5');
  const run = store.settleFromScoredRecords([
    { eventId: 'e1', market: 'Goals Over 1.5', specifier: 'total=1.5', outcome: 'Yes', grade: 'W' },
    // Same event, different market: must not settle the e2 leg.
    { eventId: 'e2', market: '1X2', specifier: '', outcome: 'Home', grade: 'W' },
  ]);
  assert.deepEqual(run, { settled: 0, stillPending: 1, matchedLegs: 1, pendingLegs: 1 });
  const pending = store.get(exact.entry.id);
  assert.equal(pending.status, 'pending');
  assert.equal(pending.points, 0);
  assert.deepEqual(pending.settlement.pendingLegs,
    [{ eventId: 'e2', reason: 'no_exact_scored_record' }]);
  const board = store.leaderboard({ period: 'day', at: T0 });
  assert.equal(board.settlement.pending, 1);
  assert.equal(board.rows[0].points, 0);
  // Exact legacy selection text settles on the next run, once.
  const done = store.settleFromScoredRecords([
    { eventId: 'e1', market: 'Goals Over 1.5', specifier: 'total=1.5', outcome: 'Yes', grade: 'W' },
    { eventId: 'e2', market: 'Handicap', specifier: 'hcp=2.5', outcome: 'Away (+2.5)', grade: 'W' },
  ]);
  assert.equal(done.settled, 1);
  assert.equal(store.get(exact.entry.id).status, 'win');
  assert.equal(store.get(exact.entry.id).points, 5);
  assert.deepEqual(store.settleFromScoredRecords([]),
    { settled: 0, stillPending: 0, matchedLegs: 0, pendingLegs: 0 });
});

test('B51 scored records: ungraded and conflicting records stay pending', () => {
  const { store } = storeAt();
  const a = store.submit({ tier: 'jjc', userId: 'u1', legs: [leg('e1', 6)] }).entry;
  store.settleFromScoredRecords([
    { eventId: 'e1', market: 'Home', specifier: '', outcome: 'win', grade: 'no_result' }]);
  assert.equal(store.get(a.id).status, 'pending');
  assert.equal(store.get(a.id).settlement.pendingLegs[0].reason, 'scored_record_ungraded');
  store.settleFromScoredRecords([
    { eventId: 'e1', market: 'Home', specifier: '', outcome: 'win', grade: 'W' },
    { eventId: 'e1', market: 'Home', specifier: '', outcome: 'win', grade: 'L' }]);
  assert.equal(store.get(a.id).status, 'pending');
  assert.equal(store.get(a.id).settlement.pendingLegs[0].reason, 'scored_record_conflict');
  const bad = validateSubmission({ tier: 'jjc', userId: 'u2', legs: [
    { ...leg('e9', 6), market: 42 }] }, { submittedAt: T0 });
  assert.ok(bad.errors.some((e) => e.code === 'invalid_leg_identity'));
});
