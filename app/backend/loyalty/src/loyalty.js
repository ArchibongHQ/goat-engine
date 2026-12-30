// Loyalty points: participation only, never betting.
//
// Hard rules enforced here (not left to callers):
// - Points are earned ONLY for allowlisted participation actions. There is no
//   earn path for betting, staking, wagering, deposits, purchases or losses,
//   and caller-supplied point amounts are rejected.
// - The streak multiplier applies to points only. It never touches money,
//   odds, payouts or subscription price directly.
// - The redeem catalogue contains no cash, no betting credit and no odds
//   boost. Points cannot be bought, sold or transferred (no such API).
// - Streak repair tokens are earned (14-day streak milestones), never sold.
// - The ledger is append-only and hash-chained: entries are frozen, there is
//   no update/delete API, and any tampering breaks verifyChain().

import { createHash } from 'node:crypto';

export class LoyaltyError extends Error {
  constructor(code, message) {
    super(message);
    this.name = 'LoyaltyError';
    this.code = code;
  }
}

// Streak ladder: [minimum streak days, points multiplier].
export const STREAK_LADDER = Object.freeze([
  [3, 1.01], [7, 1.03], [14, 1.05], [28, 1.10], [90, 1.20], [180, 1.30],
].map((rung) => Object.freeze(rung)));

export function multiplierForStreak(streakDays) {
  let multiplier = 1;
  for (const [days, value] of STREAK_LADDER) {
    if (streakDays >= days) multiplier = value;
  }
  return multiplier;
}

// Participation-only earn rules. basePoints are fixed by rule; dailyLimit is
// per Africa/Lagos calendar day. `once: true` means once ever per user.
export const EARN_RULES = Object.freeze({
  daily_checkin: Object.freeze({ basePoints: 50, dailyLimit: 1 }),
  read_board: Object.freeze({ basePoints: 20, dailyLimit: 3 }),
  read_rationale: Object.freeze({ basePoints: 50, dailyLimit: 3 }),
  challenge_submission: Object.freeze({ basePoints: 100, dailyLimit: 2 }),
  code_hub_share: Object.freeze({ basePoints: 75, dailyLimit: 2 }),
  chat_analyse: Object.freeze({ basePoints: 10, dailyLimit: 5 }),
  chat_convert: Object.freeze({ basePoints: 10, dailyLimit: 5 }),
  chat_book: Object.freeze({ basePoints: 10, dailyLimit: 5 }),
  referral: Object.freeze({ basePoints: 200, dailyLimit: 3 }),
  on_time_renewal: Object.freeze({ basePoints: 150, dailyLimit: 1 }),
  set_responsible_limits: Object.freeze({ basePoints: 100, dailyLimit: 1, once: true }),
});

// Redeem catalogue: non-cash perks only. No betting credit, no free bets,
// no cash-out, no odds boosts. limitWindowDays null = lifetime limit.
export const REDEEM_CATALOGUE = Object.freeze([
  Object.freeze({ id: 'chat_priority_pass', name: 'Chat priority pass', points: 1000, kind: 'feature', maxRedemptions: 1, limitWindowDays: 30 }),
  Object.freeze({ id: 'extra_challenge_entry', name: 'Extra challenge entry slot', points: 1500, kind: 'feature', maxRedemptions: 4, limitWindowDays: 30 }),
  Object.freeze({ id: 'jjc_day', name: 'One JJC day', points: 2000, kind: 'subscription_time', maxRedemptions: 4, limitWindowDays: 30 }),
  Object.freeze({ id: 'obong_owo_day', name: 'One Obong Owo day', points: 4000, kind: 'subscription_time', maxRedemptions: 4, limitWindowDays: 30 }),
  Object.freeze({ id: 'odogwu_day', name: 'One Odogwu day', points: 6000, kind: 'subscription_time', maxRedemptions: 2, limitWindowDays: 30 }),
  Object.freeze({ id: 'renewal_discount', name: 'Renewal discount', points: 5000, kind: 'discount', maxRedemptions: 1, limitWindowDays: 30 }),
  Object.freeze({ id: 'merch', name: 'Branded merch', points: 20000, kind: 'merch', maxRedemptions: 1, limitWindowDays: 90 }),
  Object.freeze({ id: 'founder_meeting_draw', name: 'Founder meeting draw entry', points: 3000, kind: 'draw', maxRedemptions: 2, limitWindowDays: 30 }),
]);

export const DEFAULT_CAPS = Object.freeze({
  dailyCapPoints: 300,        // max points credited per user per Lagos day
  hourlyEarnLimit: 10,        // max earn events per user per rolling hour
  maxRepairsPerStreak: 2,     // streak repairs allowed within one streak
  repairWindowHours: 48,      // after the missed day ends (Lagos)
  repairTokenCap: 2,          // max repair tokens held at once
  repairTokenMilestoneDays: 14, // a token is earned at each multiple of this
  expiryMonths: 12,           // points expire after 12 months unpaid time
  maxBackfillDays: 7,         // earn events older than this are rejected
});

const FORBIDDEN_SOURCE = /bet|stake|wager|loss|lose|deposit|purchase|spend|odds|payout|win|cash|withdraw/i;
const FORBIDDEN_META_KEYS = new Set([
  'stake', 'wager', 'bet', 'bets', 'loss', 'losses', 'deposit', 'odds',
  'payout', 'amount', 'price', 'payment', 'card',
]);
const GENESIS_HASH = '0'.repeat(64);
const DAY_MS = 86_400_000;

function canonical(value) {
  if (value === null || typeof value !== 'object') return JSON.stringify(value);
  if (Array.isArray(value)) return `[${value.map(canonical).join(',')}]`;
  const keys = Object.keys(value).sort();
  return `{${keys.map((k) => `${JSON.stringify(k)}:${canonical(value[k])}`).join(',')}}`;
}

function hashEntry(entryWithoutHash) {
  return createHash('sha256').update(canonical(entryWithoutHash)).digest('hex');
}

// Africa/Lagos calendar-day ordinal (Lagos is UTC+1, no DST).
const lagosDay = new Intl.DateTimeFormat('en-CA', {
  timeZone: 'Africa/Lagos', year: 'numeric', month: '2-digit', day: '2-digit',
});
export function lagosDayOrdinal(ms) {
  const [y, m, d] = lagosDay.format(new Date(ms)).split('-').map(Number);
  return Date.UTC(y, m - 1, d) / DAY_MS;
}
function lagosDayStartMs(ordinal) {
  return ordinal * DAY_MS - 3_600_000; // Lagos midnight = 23:00 UTC prior day
}

function addMonths(ms, months) {
  const date = new Date(ms);
  date.setUTCMonth(date.getUTCMonth() + months);
  return date.getTime();
}

function requireUserId(userId) {
  if (typeof userId !== 'string' || userId.trim() === '') {
    throw new LoyaltyError('INVALID_USER', 'userId must be a non-empty string');
  }
  return userId;
}

function rejectForbiddenMeta(meta) {
  if (!meta || typeof meta !== 'object') return;
  for (const [key, value] of Object.entries(meta)) {
    if (FORBIDDEN_META_KEYS.has(key.toLowerCase())) {
      throw new LoyaltyError('FORBIDDEN_SOURCE',
        `metadata key "${key}" is not allowed: points are never tied to betting, stakes or money`);
    }
    if (value && typeof value === 'object') rejectForbiddenMeta(value);
  }
}

export class LoyaltyLedger {
  #entries = [];
  #now;
  #caps;

  constructor({ now = () => Date.now(), caps = {}, entries = [] } = {}) {
    this.#now = now;
    this.#caps = { ...DEFAULT_CAPS, ...caps };
    if (entries.length > 0) {
      const check = LoyaltyLedger.verifyChain(entries);
      if (!check.ok) {
        throw new LoyaltyError('CHAIN_INVALID', `ledger chain invalid: ${check.reason}`);
      }
      this.#entries = entries.map((e) => Object.freeze({ ...e, meta: Object.freeze({ ...e.meta }) }));
    }
  }

  static fromSnapshot(snapshot, options = {}) {
    if (!snapshot || !Array.isArray(snapshot.entries)) {
      throw new LoyaltyError('INVALID_SNAPSHOT', 'snapshot must be { entries: [...] }');
    }
    return new LoyaltyLedger({ ...options, entries: snapshot.entries });
  }

  // Recompute every hash, the prev-hash links, sequence numbers and each
  // user's running balance. Also re-checks policy on replayed entries, so a
  // forged-but-rehashed chain still cannot smuggle in a betting earn.
  static verifyChain(entries) {
    const balances = new Map();
    let prevHash = GENESIS_HASH;
    for (let i = 0; i < entries.length; i += 1) {
      const entry = entries[i];
      const fail = (reason) => ({ ok: false, reason, atSeq: entry?.seq ?? i + 1 });
      if (entry.seq !== i + 1) return fail('sequence gap or reordering');
      if (entry.prevHash !== prevHash) return fail('prevHash link broken');
      const { hash, ...unsigned } = entry;
      if (hashEntry(unsigned) !== hash) return fail('hash mismatch (entry tampered)');
      if (entry.type === 'EARN' && !(entry.source in EARN_RULES)) {
        return fail(`non-participation earn source: ${entry.source}`);
      }
      if (entry.type === 'REDEEM' && !REDEEM_CATALOGUE.some((item) => item.id === entry.source)) {
        return fail(`unknown redeem item: ${entry.source}`);
      }
      if (['EARN'].includes(entry.type) && !(entry.points > 0)) return fail('EARN must credit points');
      if (['REDEEM', 'EXPIRE'].includes(entry.type) && !(entry.points < 0)) return fail(`${entry.type} must debit points`);
      if (['STREAK_REPAIR', 'PAID_STATUS'].includes(entry.type) && entry.points !== 0) {
        return fail(`${entry.type} must not move points`);
      }
      const balance = (balances.get(entry.userId) ?? 0) + entry.points;
      if (balance < 0) return fail('balance went negative');
      if (entry.balanceAfter !== balance) return fail('balanceAfter mismatch');
      balances.set(entry.userId, balance);
      prevHash = hash;
    }
    return { ok: true, entries: entries.length };
  }

  verify() {
    return LoyaltyLedger.verifyChain(this.#entries);
  }

  entries() {
    return [...this.#entries]; // entries themselves are frozen
  }

  // Account delete (B46): own entries go. Remaining entries keep
  // their points and balances; sequence and hash links are rebuilt
  // over what is left so verifyChain still proves the rest.
  eraseUser(userId) {
    const kept = this.#entries.filter((e) => e.userId !== userId);
    const removed = this.#entries.length - kept.length;
    if (!removed) return 0;
    let prevHash = GENESIS_HASH;
    this.#entries = kept.map((entry, i) => {
      const { hash, ...rest } = entry;
      const unsigned = { ...rest, seq: i + 1, prevHash };
      const next = Object.freeze({ ...unsigned, hash: hashEntry(unsigned),
        meta: Object.freeze({ ...entry.meta }) });
      prevHash = next.hash;
      return next;
    });
    return removed;
  }

  snapshot() {
    return { entries: this.entries() };
  }

  #parseAt(at, { allowBackfill = false, allowFuture = false } = {}) {
    const ms = at === undefined ? this.#now()
      : at instanceof Date ? at.getTime()
        : typeof at === 'string' ? Date.parse(at) : at;
    if (!Number.isFinite(ms)) throw new LoyaltyError('INVALID_TIME', 'at must be a valid timestamp');
    const now = this.#now();
    if (!allowFuture && ms > now + 5 * 60_000) throw new LoyaltyError('FUTURE_EVENT', 'event timestamp is in the future');
    if (!allowBackfill && ms < now - this.#caps.maxBackfillDays * DAY_MS) {
      throw new LoyaltyError('STALE_EVENT', `event is older than ${this.#caps.maxBackfillDays} days`);
    }
    return ms;
  }

  #idempotent(userId, key, request) {
    if (typeof key !== 'string' || key.trim() === '') {
      throw new LoyaltyError('IDEMPOTENCY_KEY_REQUIRED', 'idempotencyKey is required');
    }
    const existing = this.#entries.find(
      (e) => e.userId === userId && e.idempotencyKey === key,
    );
    if (!existing) return null;
    if (canonical(existing.meta.request) !== canonical(request)) {
      throw new LoyaltyError('IDEMPOTENCY_CONFLICT',
        'idempotencyKey was already used for a different request');
    }
    return existing;
  }

  // Derive one user's state by replaying their entries. The ledger is the
  // only source of truth; there is no separate mutable balance to drift.
  #state(userId) {
    const state = {
      balance: 0, lots: [], streak: 0, lastDay: null,
      repairTokens: 0, repairsUsed: 0, paidIntervals: [], paidSince: null,
    };
    const consumeFifo = (amount) => {
      let left = amount;
      for (const lot of state.lots) {
        if (left <= 0) break;
        const take = Math.min(lot.remaining, left);
        lot.remaining -= take;
        left -= take;
      }
    };
    for (const entry of this.#entries) {
      if (entry.userId !== userId) continue;
      const atMs = Date.parse(entry.at);
      state.balance += entry.points;
      if (entry.type === 'EARN') {
        state.lots.push({ remaining: entry.points, earnedAt: atMs });
        state.repairTokens += entry.meta.repairTokensGranted ?? 0;
        if (entry.source === 'daily_checkin') {
          state.streak = entry.meta.streakAfter;
          state.lastDay = entry.meta.dayOrdinal;
          if (entry.meta.streakAfter === 1) state.repairsUsed = 0;
        }
      } else if (entry.type === 'REDEEM' || entry.type === 'EXPIRE') {
        consumeFifo(-entry.points);
      } else if (entry.type === 'STREAK_REPAIR') {
        state.streak = entry.meta.streakAfter;
        state.lastDay = entry.meta.dayOrdinal;
        state.repairTokens -= 1;
        state.repairsUsed += 1;
      } else if (entry.type === 'PAID_STATUS') {
        if (entry.meta.paid && state.paidSince === null) state.paidSince = atMs;
        if (!entry.meta.paid && state.paidSince !== null) {
          state.paidIntervals.push([state.paidSince, atMs]);
          state.paidSince = null;
        }
      }
    }
    return state;
  }

  #append({ userId, type, points, source, atMs, idempotencyKey, meta }) {
    const prev = this.#entries[this.#entries.length - 1];
    const unsigned = {
      seq: this.#entries.length + 1,
      userId,
      type,
      points,
      balanceAfter: this.#state(userId).balance + points,
      source,
      at: new Date(atMs).toISOString(),
      idempotencyKey: idempotencyKey ?? null,
      meta,
      prevHash: prev ? prev.hash : GENESIS_HASH,
    };
    const entry = Object.freeze({ ...unsigned, meta: Object.freeze(meta), hash: hashEntry(unsigned) });
    this.#entries.push(entry);
    return entry;
  }

  earn({ userId, action, at, idempotencyKey, meta = {}, ...rest } = {}) {
    requireUserId(userId);
    if ('points' in rest || 'basePoints' in rest || 'amount' in rest) {
      throw new LoyaltyError('POINTS_NOT_CALLER_SET', 'points are fixed by the earn rule, never caller-supplied');
    }
    const rule = EARN_RULES[action];
    if (!rule) {
      const forbidden = typeof action === 'string' && FORBIDDEN_SOURCE.test(action);
      throw new LoyaltyError(forbidden ? 'FORBIDDEN_SOURCE' : 'UNKNOWN_ACTION',
        forbidden
          ? 'points are earned for participation only, never for betting, stakes or losses'
          : `unknown participation action: ${action}`);
    }
    rejectForbiddenMeta(meta);
    const request = { type: 'EARN', action };
    const duplicate = this.#idempotent(userId, idempotencyKey, request);
    if (duplicate) return { entry: duplicate, duplicate: true };

    const atMs = this.#parseAt(at);
    const today = lagosDayOrdinal(atMs);
    const mine = this.#entries.filter((e) => e.userId === userId && e.type === 'EARN');

    // Anti-abuse: per-action daily limit (and once-ever), hourly velocity,
    // and a daily credited-points cap.
    const sameAction = mine.filter((e) => e.source === action);
    if (rule.once && sameAction.length > 0) {
      throw new LoyaltyError('ALREADY_EARNED', `${action} can be earned once only`);
    }
    if (sameAction.filter((e) => lagosDayOrdinal(Date.parse(e.at)) === today).length >= rule.dailyLimit) {
      throw new LoyaltyError('DAILY_LIMIT', `${action} daily limit reached`);
    }
    if (mine.filter((e) => Date.parse(e.at) > atMs - 3_600_000 && Date.parse(e.at) <= atMs).length
        >= this.#caps.hourlyEarnLimit) {
      throw new LoyaltyError('VELOCITY_LIMIT', 'too many earn events in the last hour');
    }
    const creditedToday = mine
      .filter((e) => lagosDayOrdinal(Date.parse(e.at)) === today)
      .reduce((sum, e) => sum + e.points, 0);
    const capLeft = this.#caps.dailyCapPoints - creditedToday;
    if (capLeft <= 0) throw new LoyaltyError('DAILY_CAP', 'daily points cap reached');

    const state = this.#state(userId);
    let streakAfter = null;
    let effectiveStreak;
    if (action === 'daily_checkin') {
      const gap = state.lastDay === null ? null : today - state.lastDay;
      streakAfter = gap === 1 ? state.streak + 1 : 1;
      effectiveStreak = streakAfter;
    } else {
      const gap = state.lastDay === null ? null : today - state.lastDay;
      effectiveStreak = gap !== null && gap <= 1 ? state.streak : 0;
    }
    const multiplier = multiplierForStreak(effectiveStreak);
    const points = Math.min(Math.round(rule.basePoints * multiplier), capLeft);

    // Repair tokens are earned at streak milestones, capped while held.
    const milestone = action === 'daily_checkin'
      && streakAfter % this.#caps.repairTokenMilestoneDays === 0;
    const repairTokensGranted = milestone && state.repairTokens < this.#caps.repairTokenCap ? 1 : 0;

    const entry = this.#append({
      userId, type: 'EARN', points, source: action, atMs, idempotencyKey,
      meta: {
        request, basePoints: rule.basePoints, multiplier,
        streak: effectiveStreak, capped: points < Math.round(rule.basePoints * multiplier),
        repairTokensGranted,
        ...(action === 'daily_checkin' ? { streakAfter, dayOrdinal: today } : {}),
        ...meta,
      },
    });
    return { entry, duplicate: false, points, multiplier, streak: effectiveStreak };
  }

  getStreak(userId, at) {
    requireUserId(userId);
    const atMs = this.#parseAt(at, { allowBackfill: true, allowFuture: true });
    const state = this.#state(userId);
    if (state.lastDay === null) return { days: 0, status: 'none', repairTokens: state.repairTokens };
    const gap = lagosDayOrdinal(atMs) - state.lastDay;
    const status = gap <= 1 ? 'active' : 'broken';
    return {
      days: state.streak,
      status,
      multiplier: multiplierForStreak(status === 'active' ? state.streak : 0),
      repairTokens: state.repairTokens,
      repairsUsed: state.repairsUsed,
      repairsLeft: Math.max(0, this.#caps.maxRepairsPerStreak - state.repairsUsed),
    };
  }

  // Fill one missed day with an earned repair token. Max 2 repairs per
  // streak, each within 48h after that missed day ends (Lagos). Tokens
  // cannot be bought: there is deliberately no purchase/grant API.
  repairStreak({ userId, at, idempotencyKey } = {}) {
    requireUserId(userId);
    const request = { type: 'STREAK_REPAIR' };
    const duplicate = this.#idempotent(userId, idempotencyKey, request);
    if (duplicate) return { entry: duplicate, duplicate: true };

    const atMs = this.#parseAt(at);
    const state = this.#state(userId);
    const today = lagosDayOrdinal(atMs);
    if (state.lastDay === null || today - state.lastDay < 2) {
      throw new LoyaltyError('STREAK_NOT_BROKEN', 'no missed day to repair');
    }
    if (state.repairsUsed >= this.#caps.maxRepairsPerStreak) {
      throw new LoyaltyError('REPAIR_LIMIT', `max ${this.#caps.maxRepairsPerStreak} repairs per streak`);
    }
    if (state.repairTokens < 1) {
      throw new LoyaltyError('NO_REPAIR_TOKEN',
        'repair tokens are earned at 14-day streak milestones and cannot be bought');
    }
    const missedDay = state.lastDay + 1;
    const deadline = lagosDayStartMs(missedDay) + DAY_MS
      + this.#caps.repairWindowHours * 3_600_000;
    if (atMs > deadline) {
      throw new LoyaltyError('REPAIR_WINDOW_CLOSED',
        `repair window closed ${this.#caps.repairWindowHours}h after the missed day ended`);
    }
    const entry = this.#append({
      userId, type: 'STREAK_REPAIR', points: 0, source: 'earned_repair_token',
      atMs, idempotencyKey,
      meta: { request, streakAfter: state.streak + 1, dayOrdinal: missedDay },
    });
    return { entry, duplicate: false, streak: state.streak + 1 };
  }

  // Record paid-subscriber status. The 12-month expiry clock pauses while
  // paid: only unpaid time ages a points lot.
  setPaidStatus({ userId, paid, at, idempotencyKey } = {}) {
    requireUserId(userId);
    if (typeof paid !== 'boolean') throw new LoyaltyError('INVALID_PAID', 'paid must be a boolean');
    const atMs = this.#parseAt(at, { allowBackfill: true });
    const state = this.#state(userId);
    if ((state.paidSince !== null) === paid) return { changed: false, paid };
    const entry = this.#append({
      userId, type: 'PAID_STATUS', points: 0, source: paid ? 'paid_started' : 'paid_ended',
      atMs, idempotencyKey: idempotencyKey ?? `paid:${userId}:${atMs}:${paid}`,
      meta: { request: { type: 'PAID_STATUS', paid }, paid },
    });
    return { changed: true, paid, entry };
  }

  #expiredPoints(state, atMs) {
    if (state.paidSince !== null) return 0; // expiry paused while paid
    let expired = 0;
    for (const lot of state.lots) {
      if (lot.remaining <= 0) continue;
      const lifetimeMs = addMonths(lot.earnedAt, this.#caps.expiryMonths) - lot.earnedAt;
      let paidOverlap = 0;
      for (const [start, end] of state.paidIntervals) {
        paidOverlap += Math.max(0, Math.min(end, atMs) - Math.max(start, lot.earnedAt));
      }
      const unpaidAgeMs = (atMs - lot.earnedAt) - paidOverlap;
      if (unpaidAgeMs >= lifetimeMs) expired += lot.remaining;
    }
    return expired;
  }

  // Sweep expired points into an EXPIRE entry. No-op while paid, and
  // idempotent: a second sweep finds nothing left to expire.
  expire({ userId, at } = {}) {
    requireUserId(userId);
    const atMs = this.#parseAt(at, { allowBackfill: true });
    const state = this.#state(userId);
    if (state.paidSince !== null) return { expired: 0, paused: true };
    const expired = this.#expiredPoints(state, atMs);
    if (expired <= 0) return { expired: 0, paused: false };
    const entry = this.#append({
      userId, type: 'EXPIRE', points: -expired, source: 'expiry_12_months',
      atMs, idempotencyKey: `expire:${userId}:${atMs}:${expired}`,
      meta: { request: { type: 'EXPIRE' }, expiryMonths: this.#caps.expiryMonths },
    });
    return { expired, paused: false, entry };
  }

  redeem({ userId, itemId, at, idempotencyKey, ...rest } = {}) {
    requireUserId(userId);
    if ('points' in rest || 'amount' in rest) {
      throw new LoyaltyError('POINTS_NOT_CALLER_SET', 'redeem cost is fixed by the catalogue');
    }
    const item = REDEEM_CATALOGUE.find((i) => i.id === itemId);
    if (!item) {
      const forbidden = typeof itemId === 'string' && FORBIDDEN_SOURCE.test(itemId);
      throw new LoyaltyError(forbidden ? 'FORBIDDEN_REDEMPTION' : 'UNKNOWN_ITEM',
        forbidden
          ? 'points can never be redeemed for cash, betting credit or odds boosts'
          : `unknown catalogue item: ${itemId}`);
    }
    const request = { type: 'REDEEM', itemId };
    const duplicate = this.#idempotent(userId, idempotencyKey, request);
    if (duplicate) return { entry: duplicate, duplicate: true, item };

    const atMs = this.#parseAt(at);
    this.expire({ userId, at: atMs }); // expired points cannot be spent

    const prior = this.#entries.filter(
      (e) => e.userId === userId && e.type === 'REDEEM' && e.source === itemId,
    );
    const inWindow = item.limitWindowDays === null ? prior
      : prior.filter((e) => Date.parse(e.at) > atMs - item.limitWindowDays * DAY_MS);
    if (inWindow.length >= item.maxRedemptions) {
      throw new LoyaltyError('REDEEM_LIMIT', `${itemId} redemption limit reached`);
    }
    const balance = this.#state(userId).balance;
    if (balance < item.points) {
      throw new LoyaltyError('INSUFFICIENT_POINTS',
        `need ${item.points} points, have ${balance}`);
    }
    const entry = this.#append({
      userId, type: 'REDEEM', points: -item.points, source: itemId,
      atMs, idempotencyKey, meta: { request, kind: item.kind },
    });
    return {
      entry, duplicate: false, item,
      fulfilmentCode: `LOY-${entry.hash.slice(0, 12).toUpperCase()}`,
      balanceAfter: entry.balanceAfter,
    };
  }

  catalogue() {
    return REDEEM_CATALOGUE;
  }

  balance(userId) {
    requireUserId(userId);
    return this.#state(userId).balance;
  }

  // Balance minus points that have aged out but not yet been swept.
  availableBalance(userId, at) {
    requireUserId(userId);
    const atMs = this.#parseAt(at, { allowBackfill: true, allowFuture: true });
    const state = this.#state(userId);
    return state.balance - this.#expiredPoints(state, atMs);
  }

  getAccount(userId, at) {
    requireUserId(userId);
    const atMs = this.#parseAt(at, { allowBackfill: true, allowFuture: true });
    const state = this.#state(userId);
    return {
      userId,
      balance: state.balance,
      availableBalance: state.balance - this.#expiredPoints(state, atMs),
      paid: state.paidSince !== null,
      streak: this.getStreak(userId, atMs),
    };
  }
}
