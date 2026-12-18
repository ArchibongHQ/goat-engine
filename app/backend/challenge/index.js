// Weekly Challenge backend slice: categories, submission validation, pooling,
// settlement and daily/weekly/monthly leaderboards. Pure JS ESM, no deps.
// In-memory store only: persistence, auth, prizes and HTTP are other slices.
// All period boundaries are Africa/Lagos (WAT, UTC+1, no DST).

export const LOCK_MS = 30 * 60 * 1000; // every leg kicks off >=30 min after submit
export const MAX_SUBMISSIONS_PER_DAY = 5; // all five categories, one each
export const PRIZE_MULTIPLIERS = Object.freeze({
  'odds-5': 1, 'odds-100': 2, 'odds-1000': 4,
  'odds-10000': 8, 'odds-50000': 16,
}); // literal doubling per category, owner decision 15 Dec 2026
export function prizeMultiplier(category) {
  if (!Object.hasOwn(PRIZE_MULTIPLIERS, category))
    throw new TypeError(`invalid category "${category}"`);
  return PRIZE_MULTIPLIERS[category];
}
export const MAX_LEGS = 50;
export const MONTHLY_NO_LOSS_MIN_SETTLED = 12;
export const LEG_RESULTS = ['win', 'loss', 'push', 'void', 'pending'];

// Ascending bands. A slip lands in the highest band it reaches; the top band
// is reached by total odds >= 50000 OR by 40+ legs, whichever comes first.
export const CATEGORIES = [
  { id: 'odds-5', label: '5+', minOdds: 5 },
  { id: 'odds-100', label: '100+', minOdds: 100 },
  { id: 'odds-1000', label: '1,000+', minOdds: 1000 },
  { id: 'odds-10000', label: '10,000+', minOdds: 10000 },
  { id: 'odds-50000', label: '50,000+ or 40 legs', minOdds: 50000, minLegs: 40 },
];

const WAT_OFFSET_MS = 60 * 60 * 1000;
const round4 = (n) => Math.round(n * 10000) / 10000;
const clone = (v) => structuredClone(v);

export function totalOdds(legs) {
  return legs.reduce((acc, leg) => acc * leg.odds, 1);
}

/** Category id for a slip, or null when below the 5+ entry floor. */
export function classifyCategory(odds, legCount) {
  if (!Number.isFinite(odds) || !Number.isInteger(legCount) || legCount < 1) return null;
  let found = null;
  for (const cat of CATEGORIES) {
    if (odds >= cat.minOdds || (cat.minLegs && legCount >= cat.minLegs)) found = cat.id;
  }
  return found;
}

/** WAT period keys for a Date/ISO string. Week key is its Monday (WAT). */
export function periodKeys(at) {
  const t = at instanceof Date ? at.getTime() : Date.parse(at);
  if (!Number.isFinite(t)) throw new TypeError('periodKeys: invalid date');
  const wat = new Date(t + WAT_OFFSET_MS); // read WAT wall clock via UTC fields
  const y = wat.getUTCFullYear(), m = wat.getUTCMonth(), d = wat.getUTCDate();
  const fmt = (yy, mm, dd) =>
    `${yy}-${String(mm + 1).padStart(2, '0')}-${String(dd).padStart(2, '0')}`;
  const monday = new Date(Date.UTC(y, m, d - ((wat.getUTCDay() + 6) % 7)));
  return {
    day: fmt(y, m, d),
    week: fmt(monday.getUTCFullYear(), monday.getUTCMonth(), monday.getUTCDate()),
    month: `${y}-${String(m + 1).padStart(2, '0')}`,
  };
}

const err = (code, message) => ({ code, message });

/**
 * Pure submission validation. `submittedAt` is server time, never client time.
 * Returns { ok, errors, category, totalOdds } and never throws on bad input.
 */
export function validateSubmission(input, { submittedAt, submissionsToday = 0, categoriesToday = [] } = {}) {
  const errors = [];
  const at = submittedAt instanceof Date ? submittedAt.getTime() : Date.parse(submittedAt);
  if (!Number.isFinite(at)) errors.push(err('invalid_submitted_at', 'submittedAt must be a valid date'));
  if (!input || typeof input !== 'object') {
    return { ok: false, errors: [err('invalid_submission', 'submission must be an object')], category: null, totalOdds: null, practice: false };
  }
  const tier = String(input.tier ?? '').toLowerCase().replace(/[ _]/g,'-');
  const practice = tier === 'free-trial';
  if (!['jjc','obong-owo','odogwu','free-trial'].includes(tier))
    errors.push(err('tier_not_eligible', 'challenge open to JJC, Obong Owo, Odogwu; Free Trial practice only'));
  if (typeof input.userId !== 'string' || !input.userId.trim())
    errors.push(err('invalid_user', 'userId must be a non-empty string'));
  if (submissionsToday >= MAX_SUBMISSIONS_PER_DAY)
    errors.push(err('daily_limit', `max ${MAX_SUBMISSIONS_PER_DAY} submissions per day`));

  const legs = input.legs;
  if (!Array.isArray(legs) || legs.length === 0) {
    errors.push(err('no_legs', 'legs must be a non-empty array'));
    return { ok: false, errors, category: null, totalOdds: null, practice };
  }
  if (legs.length > MAX_LEGS)
    errors.push(err('too_many_legs', `max ${MAX_LEGS} legs per slip`));

  const seen = new Set();
  legs.forEach((leg, i) => {
    const where = `legs[${i}]`;
    if (!leg || typeof leg !== 'object') { errors.push(err('invalid_leg', `${where} must be an object`)); return; }
    const eventId = leg.eventId == null ? '' : String(leg.eventId).trim();
    if (!eventId) errors.push(err('invalid_event', `${where}.eventId is required`));
    else if (seen.has(eventId)) errors.push(err('duplicate_event', `${where}.eventId ${eventId} repeats in this slip`));
    else seen.add(eventId);
    if (typeof leg.selection !== 'string' || !leg.selection.trim())
      errors.push(err('invalid_selection', `${where}.selection is required`));
    // B51: exact scored-record identity. Optional for old slips, but
    // when present each part must be a short plain string. A leg
    // without market and outcome can only settle on an exact
    // selection match, never on eventId alone.
    for (const field of ['market', 'specifier', 'outcome']) {
      if (leg[field] !== undefined && leg[field] !== null
        && (typeof leg[field] !== 'string' || leg[field].length > 160))
        errors.push(err('invalid_leg_identity', `${where}.${field} must be a string up to 160 characters`));
    }
    if (!Number.isFinite(leg.odds) || leg.odds <= 1)
      errors.push(err('invalid_odds', `${where}.odds must be a finite number above 1`));
    const kickoff = leg.kickoffAt instanceof Date ? leg.kickoffAt.getTime() : Date.parse(leg.kickoffAt);
    if (!Number.isFinite(kickoff)) errors.push(err('invalid_kickoff', `${where}.kickoffAt must be a valid date`));
    else if (Number.isFinite(at) && kickoff - at < LOCK_MS)
      errors.push(err('lock_window', `${where} kicks off inside the 30-minute lock`));
  });

  const odds = legs.every((l) => Number.isFinite(l?.odds) && l.odds > 1) ? totalOdds(legs) : null;
  const category = odds == null ? null : classifyCategory(odds, legs.length);
  if (category != null && categoriesToday.includes(category))
    errors.push(err('category_limit', `one ${category} entry per day`));
  if (odds != null && category == null)
    errors.push(err('below_minimum', 'slip must reach 5+ total odds (or 40 legs)'));
  return { ok: errors.length === 0, errors, category, totalOdds: odds == null ? null : round4(odds), practice, tier };
}

/**
 * Settle a slip from per-leg results: a Map/object of eventId -> result, or
 * an array of { eventId, result }. Missing legs stay pending.
 * Any loss settles the slip as a loss at once. Push/void legs drop out at
 * odds 1.0, so a win pays the product of the winning legs only. All-void is
 * void; push with no win and no loss is a push. Points = effective odds on
 * a win, else 0.
 */
export function settleSlip(legs, results) {
  const byId = new Map();
  if (results instanceof Map) for (const [k, v] of results) byId.set(String(k), v);
  else if (Array.isArray(results)) for (const r of results) byId.set(String(r?.eventId), r?.result);
  else if (results && typeof results === 'object')
    for (const [k, v] of Object.entries(results)) byId.set(String(k), v);

  const legResults = legs.map((leg) => {
    const result = byId.get(String(leg.eventId)) ?? 'pending';
    if (!LEG_RESULTS.includes(result))
      throw new TypeError(`invalid leg result "${result}" for event ${leg.eventId}`);
    return { eventId: String(leg.eventId), result };
  });
  const has = (r) => legResults.some((l) => l.result === r);
  let status, effectiveOdds = null;
  if (has('loss')) status = 'loss';
  else if (has('pending')) status = 'pending';
  else if (has('win')) {
    status = 'win';
    effectiveOdds = round4(legs.reduce(
      (acc, leg, i) => (legResults[i].result === 'win' ? acc * leg.odds : acc), 1));
  } else if (has('push')) { status = 'push'; effectiveOdds = 1; }
  else { status = 'void'; effectiveOdds = 1; }
  return { status, effectiveOdds, points: status === 'win' ? effectiveOdds : 0, legResults };
}

// Tie-break, in order: points, wins, win rate, best winning slip, fewest
// losses, earliest first win, then userId. Fully deterministic, no shared ranks.
export function compareLeaderboardRows(a, b) {
  return b.points - a.points
    || b.wins - a.wins
    || b.winRate - a.winRate
    || b.bestSlipOdds - a.bestSlipOdds
    || a.losses - b.losses
    || String(a.firstWinAt ?? '9999').localeCompare(String(b.firstWinAt ?? '9999'))
    || a.userId.localeCompare(b.userId);
}

/** Aggregate settled/pending entries into ranked leaderboard rows. */
export function buildLeaderboard(entries) {
  const byUser = new Map();
  for (const e of entries) {
    let row = byUser.get(e.userId);
    if (!row) {
      row = { userId: e.userId, entries: 0, settled: 0, pending: 0, wins: 0, losses: 0,
        pushes: 0, voids: 0, points: 0, bestSlipOdds: 0, firstWinAt: null };
      byUser.set(e.userId, row);
    }
    row.entries += 1;
    if (e.status === 'pending') { row.pending += 1; continue; }
    row.settled += 1;
    if (e.status === 'win') {
      row.wins += 1;
      row.points = round4(row.points + (e.points ?? 0));
      row.bestSlipOdds = Math.max(row.bestSlipOdds, e.effectiveOdds ?? 0);
      if (!row.firstWinAt || e.submittedAt < row.firstWinAt) row.firstWinAt = e.submittedAt;
    } else if (e.status === 'loss') row.losses += 1;
    else if (e.status === 'push') row.pushes += 1;
    else if (e.status === 'void') row.voids += 1;
  }
  const rows = [...byUser.values()].map((row) => ({
    ...row,
    winRate: row.wins + row.losses ? round4(row.wins / (row.wins + row.losses)) : 0,
  }));
  rows.sort(compareLeaderboardRows);
  return rows.map((row, i) => ({ rank: i + 1, ...row }));
}


const normText = (v) => String(v ?? '').trim().replace(/\s+/g, ' ').toLowerCase();
const GRADE_TO_RESULT = Object.freeze({
  w: 'win', win: 'win', l: 'loss', loss: 'loss',
  p: 'push', push: 'push', v: 'void', void: 'void',
});

/**
 * B51: match pending legs to scored records by exact identity.
 * A record settles a leg only when eventId matches and either the
 * leg carries market plus outcome (specifier must match too) or the
 * legacy selection text exactly equals "market outcome" or
 * "market|specifier|outcome". EventId alone never settles, because
 * one fixture carries many markets. Ungraded, unsupported and
 * conflicting records stay pending with a named reason.
 */
export function scoredLegResults(legs, records) {
  const byEvent = new Map();
  for (const r of Array.isArray(records) ? records : []) {
    if (!r || r.eventId == null) continue;
    const key = String(r.eventId);
    if (!byEvent.has(key)) byEvent.set(key, []);
    byEvent.get(key).push(r);
  }
  const results = {};
  const pending = [];
  let matched = 0;
  for (const leg of legs) {
    const eventId = String(leg.eventId);
    const candidates = (byEvent.get(eventId) || []).filter((r) => {
      if (leg.market && leg.outcome) {
        return normText(r.market) === normText(leg.market)
          && normText(r.outcome) === normText(leg.outcome)
          && normText(r.specifier) === normText(leg.specifier);
      }
      const selection = normText(leg.selection);
      return selection === normText(`${r.market ?? ''} ${r.outcome ?? ''}`)
        || selection === normText(`${r.market ?? ''}|${r.specifier ?? ''}|${r.outcome ?? ''}`);
    });
    if (!candidates.length) {
      pending.push({ eventId, reason: 'no_exact_scored_record' });
      continue;
    }
    const mapped = [...new Set(candidates.map((r) =>
      GRADE_TO_RESULT[normText(r.grade?.outcome ?? r.grade)] ?? null))];
    if (mapped.length !== 1 || mapped[0] === null) {
      pending.push({ eventId,
        reason: mapped.includes(null) && mapped.length === 1
          ? 'scored_record_ungraded' : 'scored_record_conflict' });
      continue;
    }
    results[eventId] = mapped[0];
    matched += 1;
  }
  return { results, matched, pending };
}

export function createChallengeStore({ now = () => new Date(), idGen, initial = [], onChange } = {}) {
  // B39 join: initial entries come from the shared local store and
  // onChange writes the full list back, the same seam Code Hub uses,
  // so entries survive a restart and admin moderation decisions land
  // here. Without them the store stays in memory, as before.
  const entries = new Map();
  for (const e of initial) if (e?.id) entries.set(e.id, clone(e));
  let seq = [...entries.keys()].reduce((max, id) => {
    const n = Number(String(id).replace(/^ch_/, ''));
    return Number.isInteger(n) && n > max ? n : max;
  }, 0);
  const nextId = idGen ?? (() => `ch_${++seq}`);
  const persist = () => { if (onChange) onChange([...entries.values()].map(clone)); };
  const inPeriod = (e, period, key) => e.periods[period] === key;
  const select = ({ period = 'day', at = now(), category = null } = {}) => {
    if (!['day', 'week', 'month'].includes(period)) throw new TypeError(`invalid period "${period}"`);
    if (category != null && !CATEGORIES.some((c) => c.id === category))
      throw new TypeError(`invalid category "${category}"`);
    const key = periodKeys(at)[period];
    return { key, list: [...entries.values()]
      .filter((e) => !e.practice && e.moderation !== 'rejected' && inPeriod(e, period, key) && (category == null || e.category === category)) };
  };

  return {
    get size() { return entries.size; },

    submit(input) {
      const submittedAt = now();
      const day = periodKeys(submittedAt).day;
      const userId = typeof input?.userId === 'string' ? input.userId.trim() : input?.userId;
      const mineToday = typeof userId === 'string'
        ? [...entries.values()].filter((e) => e.userId === userId && e.periods.day === day)
        : [];
      const check = validateSubmission(input, {
        submittedAt,
        submissionsToday: mineToday.length,
        categoriesToday: mineToday.map((e) => e.category),
      });
      if (!check.ok) return { ok: false, errors: check.errors };
      const entry = {
        id: nextId(),
        userId, tier: check.tier, practice: check.practice,
        legs: input.legs.map((leg) => ({
          eventId: String(leg.eventId), selection: leg.selection, odds: leg.odds,
          ...(leg.market ? { market: leg.market.trim() } : {}),
          ...(leg.specifier ? { specifier: leg.specifier.trim() } : {}),
          ...(leg.outcome ? { outcome: leg.outcome.trim() } : {}),
          kickoffAt: new Date(leg.kickoffAt).toISOString(),
        })),
        totalOdds: check.totalOdds,
        category: check.category,
        submittedAt: submittedAt.toISOString(),
        periods: periodKeys(submittedAt),
        status: 'pending', effectiveOdds: null, points: 0, legResults: null, settledAt: null, settlement: null,
        moderation: 'pending', moderationHistory: [],
      };
      entries.set(entry.id, entry);
      persist();
      return { ok: true, entry: clone(entry) };
    },

    settle(id, results) {
      const entry = entries.get(id);
      if (!entry) return { ok: false, errors: [err('not_found', `no entry ${id}`)] };
      if (entry.status !== 'pending')
        return { ok: false, errors: [err('already_settled', `entry ${id} is already ${entry.status}`)] };
      let outcome;
      try { outcome = settleSlip(entry.legs, results); }
      catch (e) { return { ok: false, errors: [err('invalid_result', e.message)] }; }
      Object.assign(entry, outcome);
      if (outcome.status !== 'pending') entry.settledAt = now().toISOString();
      persist();
      return { ok: true, entry: clone(entry) };
    },

    // B51: score every pending entry from scored records. Only
    // exact leg matches count. Anything else stays pending and the
    // reason is stored on the entry, so the leaderboard and the
    // admin queue can say why instead of guessing. Idempotent:
    // settled entries are never touched again.
    settleFromScoredRecords(records) {
      let settled = 0, stillPending = 0, matchedLegs = 0, pendingLegs = 0;
      for (const entry of entries.values()) {
        if (entry.status !== 'pending' || entry.moderation === 'rejected') continue;
        const scored = scoredLegResults(entry.legs, records);
        const outcome = settleSlip(entry.legs, scored.results);
        Object.assign(entry, outcome);
        entry.settlement = {
          source: 'scored_records',
          matchedLegs: scored.matched,
          pendingLegs: scored.pending,
          checkedAt: now().toISOString(),
        };
        if (outcome.status !== 'pending') {
          entry.settledAt = now().toISOString();
          settled += 1;
        } else stillPending += 1;
        matchedLegs += scored.matched;
        pendingLegs += scored.pending.length;
      }
      if (settled || stillPending) persist();
      return { settled, stillPending, matchedLegs, pendingLegs };
    },

    get(id) {
      const entry = entries.get(id);
      return entry ? clone(entry) : null;
    },

    // Account delete (B46): own entries go, others stay.
    deleteByUser(userId) {
      let removed = 0;
      for (const [id, entry] of entries)
        if (entry.userId === userId) { entries.delete(id); removed += 1; }
      return removed;
    },

    list({ userId = null, status = null, category = null } = {}) {
      return [...entries.values()]
        .filter((e) => (userId == null || e.userId === userId)
          && (status == null || e.status === status)
          && (category == null || e.category === category))
        .map(clone);
    },

    // Pooling: every entry competing in one period (and one category, when
    // given). No prize amounts here; prizes are a separate, counsel-gated slice.
    pool(opts = {}) {
      const { period = 'day', category = null } = opts;
      const { key, list } = select(opts);
      const byStatus = { pending: 0, win: 0, loss: 0, push: 0, void: 0 };
      const byCategory = Object.fromEntries(CATEGORIES.map((c) => [c.id, 0]));
      for (const e of list) { byStatus[e.status] += 1; byCategory[e.category] += 1; }
      return { period, periodKey: key, category, entryCount: list.length,
        entrantCount: new Set(list.map((e) => e.userId)).size,
        byStatus, byCategory, entries: list.map(clone) };
    },

    pools(opts = {}) {
      return CATEGORIES.map((c) => this.pool({ ...opts, category: c.id }));
    },

    leaderboard({ period = 'day', at = now(), category = null, limit = null } = {}) {
      const { key, list } = select({ period, at, category });
      const rows = buildLeaderboard(list);
      const byStatus = { pending: 0, win: 0, loss: 0, push: 0, void: 0 };
      for (const e of list) if (byStatus[e.status] !== undefined) byStatus[e.status] += 1;
      return { period, periodKey: key, category,
        settlement: { entries: list.length, byStatus,
          settled: list.length - byStatus.pending, pending: byStatus.pending,
          note: byStatus.pending
            ? 'Pending entries have no exact scored record yet. They score 0 until one lands.'
            : 'Every entry in this pool has an exact scored record.' },
        rows: limit == null ? rows : rows.slice(0, limit) };
    },

    // Monthly no-loss board: at least 12 settled entries in the month, zero
    // losses, at least one win. Push/void count as settled and do not break
    // the run; pending entries neither qualify nor disqualify.
    monthlyNoLoss({ at = now(), category = null, limit = null } = {}) {
      const { key, list } = select({ period: 'month', at, category });
      const rows = buildLeaderboard(list)
        .filter((r) => r.settled >= MONTHLY_NO_LOSS_MIN_SETTLED && r.losses === 0 && r.wins >= 1)
        .map((row, i) => ({ ...row, rank: i + 1 }));
      return { period: 'month', periodKey: key, category,
        minSettled: MONTHLY_NO_LOSS_MIN_SETTLED,
        rows: limit == null ? rows : rows.slice(0, limit) };
    },
  };
}
