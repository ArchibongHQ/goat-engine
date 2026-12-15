import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  LoyaltyLedger, LoyaltyError, STREAK_LADDER, EARN_RULES,
  REDEEM_CATALOGUE, multiplierForStreak,
} from '../src/loyalty.js';

const DAY = 86_400_000;
const T0 = Date.parse('2026-01-01T08:00:00Z'); // 09:00 Africa/Lagos

function setup(caps = {}) {
  let now = T0;
  const ledger = new LoyaltyLedger({ now: () => now, caps });
  let seq = 0;
  const key = () => `k${++seq}`;
  return {
    ledger, key,
    setNow: (ms) => { now = ms; },
    earn: (userId, action, at) => { now = at; return ledger.earn({ userId, action, at, idempotencyKey: key() }); },
    checkins: function checkins(userId, startDay, count) {
      let last;
      for (let i = 0; i < count; i += 1) {
        last = this.earn(userId, 'daily_checkin', T0 + (startDay + i) * DAY);
      }
      return last;
    },
  };
}

const throwsCode = (fn, code) => assert.throws(fn,
  (err) => err instanceof LoyaltyError && err.code === code);

test('streak ladder: exact rungs, points multiplier only', () => {
  assert.deepEqual(STREAK_LADDER, [
    [3, 1.01], [7, 1.03], [14, 1.05], [28, 1.10], [90, 1.20], [180, 1.30],
  ]);
  assert.equal(multiplierForStreak(0), 1);
  assert.equal(multiplierForStreak(2), 1);
  assert.equal(multiplierForStreak(3), 1.01);
  assert.equal(multiplierForStreak(6), 1.01);
  assert.equal(multiplierForStreak(7), 1.03);
  assert.equal(multiplierForStreak(27), 1.05);
  assert.equal(multiplierForStreak(28), 1.10);
  assert.equal(multiplierForStreak(90), 1.20);
  assert.equal(multiplierForStreak(179), 1.20);
  assert.equal(multiplierForStreak(180), 1.30);
  assert.equal(multiplierForStreak(365), 1.30);
});

test('earn: participation actions credit fixed points, streak multiplier applies', () => {
  const s = setup();
  const first = s.earn('u1', 'daily_checkin', T0);
  assert.equal(first.points, 50);
  assert.equal(first.multiplier, 1);
  s.checkins('u1', 1, 2); // streak 3 on day 3
  const day3 = s.ledger.entries().at(-1);
  assert.equal(day3.meta.streak, 3);
  assert.equal(day3.meta.multiplier, 1.01);
  assert.equal(day3.points, 51); // round(50 * 1.01)
  const lesson = s.earn('u1', 'challenge_submission', T0 + 2 * DAY + 3_600_000);
  assert.equal(lesson.points, 101); // round(100 * 1.01), points only
  assert.equal(s.ledger.balance('u1'), 50 + 50 + 51 + 101);
  assert.equal(s.ledger.getStreak('u1', T0 + 2 * DAY).days, 3);
});

test('earn: betting, stake, losses, deposits and caller-set points are refused', () => {
  const s = setup();
  for (const action of ['bet_placed', 'stake', 'loss_rebate', 'deposit_made', 'wager', 'odds_boost']) {
    throwsCode(() => s.ledger.earn({ userId: 'u1', action, at: T0, idempotencyKey: s.key() }),
      'FORBIDDEN_SOURCE');
  }
  throwsCode(() => s.ledger.earn({ userId: 'u1', action: 'mystery', at: T0, idempotencyKey: s.key() }),
    'UNKNOWN_ACTION');
  throwsCode(() => s.ledger.earn({
    userId: 'u1', action: 'daily_checkin', at: T0, idempotencyKey: s.key(), points: 9999,
  }), 'POINTS_NOT_CALLER_SET');
  throwsCode(() => s.ledger.earn({
    userId: 'u1', action: 'daily_checkin', at: T0, idempotencyKey: s.key(), meta: { stake: 500 },
  }), 'FORBIDDEN_SOURCE');
  assert.equal(s.ledger.balance('u1'), 0);
  assert.equal(s.ledger.entries().length, 0);
  // Every allowlisted rule is a participation action, by construction.
  for (const action of Object.keys(EARN_RULES)) {
    assert.doesNotMatch(action, /bet|stake|wager|loss|deposit/i);
  }
});

test('anti-abuse: daily limits, once-ever, daily cap, velocity, idempotency', () => {
  const s = setup();
  s.earn('u1', 'read_board', T0);
  s.earn('u1', 'read_board', T0 + 60_000);
  s.earn('u1', 'read_board', T0 + 120_000);
  throwsCode(() => s.earn('u1', 'read_board', T0 + 180_000), 'DAILY_LIMIT');

  s.earn('u1', 'set_responsible_limits', T0 + 240_000);
  throwsCode(() => s.earn('u1', 'set_responsible_limits', T0 + DAY), 'ALREADY_EARNED');

  // Daily cap 300 truncates the credit that would cross it.
  const capped = setup();
  capped.earn('u2', 'daily_checkin', T0);          // 50
  capped.earn('u2', 'challenge_submission', T0 + 1);    // 100
  capped.earn('u2', 'challenge_submission', T0 + 2);    // 100 -> 250
  const crossing = capped.earn('u2', 'code_hub_share', T0 + 3); // 75 -> capped to 50
  assert.equal(crossing.points, 50);
  assert.equal(crossing.entry.meta.capped, true);
  throwsCode(() => capped.earn('u2', 'read_rationale', T0 + 4), 'DAILY_CAP');
  assert.equal(capped.ledger.balance('u2'), 300);

  const fast = setup({ hourlyEarnLimit: 2 });
  fast.earn('u3', 'read_board', T0);
  fast.earn('u3', 'read_rationale', T0 + 60_000);
  throwsCode(() => fast.earn('u3', 'code_hub_share', T0 + 120_000), 'VELOCITY_LIMIT');

  // Idempotency: same key + same request returns the original, no double
  // credit; same key + different request is a conflict; key is required.
  const idem = setup();
  const a = idem.ledger.earn({ userId: 'u4', action: 'daily_checkin', at: T0, idempotencyKey: 'abc' });
  const b = idem.ledger.earn({ userId: 'u4', action: 'daily_checkin', at: T0, idempotencyKey: 'abc' });
  assert.equal(b.duplicate, true);
  assert.equal(b.entry.hash, a.entry.hash);
  assert.equal(idem.ledger.balance('u4'), 50);
  throwsCode(() => idem.ledger.earn({ userId: 'u4', action: 'read_board', at: T0, idempotencyKey: 'abc' }),
    'IDEMPOTENCY_CONFLICT');
  throwsCode(() => idem.ledger.earn({ userId: 'u4', action: 'read_board', at: T0 }),
    'IDEMPOTENCY_KEY_REQUIRED');
});

test('ledger: append-only, hash-chained, tamper-evident, restorable', () => {
  const s = setup();
  s.checkins('u1', 0, 3);
  s.earn('u2', 'daily_checkin', T0 + 2 * DAY);
  const entries = s.ledger.entries();
  assert.equal(entries.length, 4);
  assert.ok(entries.every((e) => Object.isFrozen(e) && Object.isFrozen(e.meta)));
  assert.equal(s.ledger.verify().ok, true);
  assert.equal(entries[1].prevHash, entries[0].hash);
  // Per-user balances stay isolated inside one chain.
  assert.equal(s.ledger.balance('u1'), 151);
  assert.equal(s.ledger.balance('u2'), 50);

  const tampered = entries.map((e) => ({ ...e, meta: { ...e.meta } }));
  tampered[0].points = 100_000;
  assert.equal(LoyaltyLedger.verifyChain(tampered).ok, false);
  throwsCode(() => LoyaltyLedger.fromSnapshot({ entries: tampered }), 'CHAIN_INVALID');

  const reordered = [entries[1], entries[0], ...entries.slice(2)];
  assert.equal(LoyaltyLedger.verifyChain(reordered).ok, false);

  const restored = LoyaltyLedger.fromSnapshot(s.ledger.snapshot(), { now: () => T0 + 3 * DAY });
  assert.equal(restored.balance('u1'), 151);
  assert.equal(restored.getStreak('u1', T0 + 2 * DAY).days, 3);
  assert.equal(restored.verify().ok, true);
});

test('streak: gap resets, repair fills a missed day with an earned token', () => {
  const s = setup();
  s.checkins('u1', 0, 14); // token earned at the 14-day milestone
  assert.equal(s.ledger.getStreak('u1', T0 + 13 * DAY).repairTokens, 1);
  // Miss day 15 (index 14); repair on day 16 before checking in.
  const repairAt = T0 + 15 * DAY;
  s.setNow(repairAt);
  const repaired = s.ledger.repairStreak({ userId: 'u1', at: repairAt, idempotencyKey: s.key() });
  assert.equal(repaired.streak, 15);
  assert.equal(repaired.entry.points, 0);
  const checkin = s.earn('u1', 'daily_checkin', repairAt + 3_600_000);
  assert.equal(checkin.streak, 16);
  assert.equal(s.ledger.getStreak('u1', repairAt).repairTokens, 0);

  // Without a repair the streak resets to 1 after a gap.
  const plain = setup();
  plain.checkins('u2', 0, 5);
  const reset = plain.earn('u2', 'daily_checkin', T0 + 7 * DAY);
  assert.equal(reset.streak, 1);
});

test('streak repair: earned not bought, max 2 per streak, 48h window', () => {
  const s = setup();
  assert.equal(s.ledger.buyRepairToken, undefined);
  assert.equal(s.ledger.purchaseRepair, undefined);
  s.checkins('u1', 0, 5); // no milestone token yet
  s.setNow(T0 + 6 * DAY);
  throwsCode(() => s.ledger.repairStreak({ userId: 'u1', at: T0 + 6 * DAY, idempotencyKey: s.key() }),
    'NO_REPAIR_TOKEN');

  // Window: token holder who waits past 48h after the missed day ends.
  const late = setup();
  late.checkins('u2', 0, 14);
  const tooLate = T0 + 20 * DAY;
  late.setNow(tooLate);
  throwsCode(() => late.ledger.repairStreak({ userId: 'u2', at: tooLate, idempotencyKey: late.key() }),
    'REPAIR_WINDOW_CLOSED');

  // Max 2 repairs in one streak: 28 days earns 2 tokens, repair 2 missed
  // days, then a third repair in the same streak is refused.
  const maxed = setup();
  maxed.checkins('u3', 0, 28);
  assert.equal(maxed.ledger.getStreak('u3', T0 + 27 * DAY).repairTokens, 2);
  const day31 = T0 + 30 * DAY; // missed days 29 and 30 (indexes 28, 29)
  maxed.setNow(day31);
  maxed.ledger.repairStreak({ userId: 'u3', at: day31, idempotencyKey: maxed.key() });
  maxed.ledger.repairStreak({ userId: 'u3', at: day31, idempotencyKey: maxed.key() });
  maxed.earn('u3', 'daily_checkin', day31 + 3_600_000); // streak 31
  const day33 = T0 + 32 * DAY; // missed day 32
  maxed.setNow(day33);
  throwsCode(() => maxed.ledger.repairStreak({ userId: 'u3', at: day33, idempotencyKey: maxed.key() }),
    'REPAIR_LIMIT');
});

function funded() {
  const s = setup({ dailyCapPoints: 100_000, hourlyEarnLimit: 100 });
  for (let d = 0; d < 3; d += 1) {
    const at = T0 + d * DAY;
    s.earn('u1', 'daily_checkin', at);
    s.earn('u1', 'challenge_submission', at + 1);
    s.earn('u1', 'challenge_submission', at + 2);
    s.earn('u1', 'code_hub_share', at + 3);
    s.earn('u1', 'code_hub_share', at + 4);
    s.earn('u1', 'read_board', at + 5);
    s.earn('u1', 'read_rationale', at + 6);
  }
  return s; // > 1000 points
}

test('redeem: catalogue is non-cash, debits once, limits enforced', () => {
  for (const item of REDEEM_CATALOGUE) {
    assert.doesNotMatch(`${item.id} ${item.name} ${item.kind}`,
      /cash|bet|stake|wager|odds|free.?bet/i);
    assert.ok(item.points > 0);
  }
  const s = funded();
  const before = s.ledger.balance('u1');
  assert.ok(before >= 1000);
  const at = T0 + 3 * DAY;
  s.setNow(at);
  const redeemed = s.ledger.redeem({ userId: 'u1', itemId: 'chat_priority_pass', at, idempotencyKey: 'r1' });
  assert.equal(redeemed.balanceAfter, before - 1000);
  assert.match(redeemed.fulfilmentCode, /^LOY-[0-9A-F]{12}$/);
  const again = s.ledger.redeem({ userId: 'u1', itemId: 'chat_priority_pass', at, idempotencyKey: 'r1' });
  assert.equal(again.duplicate, true);
  assert.equal(s.ledger.balance('u1'), before - 1000);
  throwsCode(() => s.ledger.redeem({ userId: 'u1', itemId: 'chat_priority_pass', at, idempotencyKey: 'r2' }),
    'REDEEM_LIMIT');
  throwsCode(() => s.ledger.redeem({ userId: 'u1', itemId: 'free_bet', at, idempotencyKey: 'r3' }),
    'FORBIDDEN_REDEMPTION');
  throwsCode(() => s.ledger.redeem({ userId: 'u1', itemId: 'cash_out', at, idempotencyKey: 'r4' }),
    'FORBIDDEN_REDEMPTION');
  throwsCode(() => s.ledger.redeem({ userId: 'u1', itemId: 'merch', at, idempotencyKey: 'r5' }),
    'INSUFFICIENT_POINTS');
  assert.equal(s.ledger.verify().ok, true);
});

test('expiry: 12 months unpaid, sweep is idempotent, expired points unspendable', () => {
  const s = setup();
  s.earn('u1', 'challenge_submission', T0); // 100 points
  const justBefore = Date.parse('2026-12-31T08:00:00Z');
  assert.equal(s.ledger.availableBalance('u1', justBefore), 100);
  const after = Date.parse('2027-01-02T08:00:00Z');
  assert.equal(s.ledger.availableBalance('u1', after), 0);
  s.setNow(after);
  assert.deepEqual(
    (({ expired, paused }) => ({ expired, paused }))(s.ledger.expire({ userId: 'u1', at: after })),
    { expired: 100, paused: false },
  );
  assert.equal(s.ledger.balance('u1'), 0);
  assert.equal(s.ledger.expire({ userId: 'u1', at: after }).expired, 0);
  throwsCode(() => s.ledger.redeem({ userId: 'u1', itemId: 'chat_priority_pass', at: after, idempotencyKey: 'x1' }),
    'INSUFFICIENT_POINTS');
});

test('expiry: clock pauses while paid, resumes after', () => {
  const s = setup();
  s.earn('u1', 'challenge_submission', T0); // 100 points, 2026-01-01
  const paidStart = Date.parse('2026-01-02T08:00:00Z');
  s.setNow(paidStart);
  assert.equal(s.ledger.setPaidStatus({ userId: 'u1', paid: true, at: paidStart }).changed, true);
  assert.equal(s.ledger.setPaidStatus({ userId: 'u1', paid: true, at: paidStart }).changed, false);

  const thirteenMonths = Date.parse('2027-02-01T08:00:00Z');
  s.setNow(thirteenMonths);
  assert.deepEqual(s.ledger.expire({ userId: 'u1', at: thirteenMonths }),
    { expired: 0, paused: true });
  assert.equal(s.ledger.availableBalance('u1', thirteenMonths), 100);

  // Paid ends after ~6 months; expiry shifts by the paid duration.
  // Verified end to end on a second ledger in wall-clock order.
  const paidEnd = Date.parse('2026-07-02T08:00:00Z');
  const t = setup();
  t.earn('u2', 'challenge_submission', T0);
  t.setNow(paidStart);
  t.ledger.setPaidStatus({ userId: 'u2', paid: true, at: paidStart });
  t.setNow(paidEnd);
  t.ledger.setPaidStatus({ userId: 'u2', paid: false, at: paidEnd });
  const seventeenMonths = Date.parse('2027-06-01T08:00:00Z'); // 11 unpaid months
  t.setNow(seventeenMonths);
  assert.equal(t.ledger.availableBalance('u2', seventeenMonths), 100);
  assert.equal(t.ledger.expire({ userId: 'u2', at: seventeenMonths }).expired, 0);
  const nineteenMonths = Date.parse('2027-08-01T08:00:00Z'); // 13 unpaid months
  t.setNow(nineteenMonths);
  assert.equal(t.ledger.availableBalance('u2', nineteenMonths), 0);
  assert.equal(t.ledger.expire({ userId: 'u2', at: nineteenMonths }).expired, 100);
  assert.equal(t.ledger.verify().ok, true);
});
