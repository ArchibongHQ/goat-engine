// Payments and entitlement, beta slice 2 (16 Dec 2026).
//
// Localhost first, $0 spend, test mode or mock only. A live provider
// key fails closed here: live money stays gated on the chosen name,
// CAC registration, and the receipts and VAT treatment. Refund policy
// is decided: no refunds, credit only, except where law requires. Entitlement comes from a signature
// verified provider webhook (or the reconciliation poller verifying
// with the provider) and from nothing else. A client return, a
// checkout start and a simulate click grant nothing on their own.
//
// Covers checklist B (payments placeholder, subscription wiring,
// pending-payment, how-billing-works), Q15, Q20, Q22, Q23, Q24, Q25,
// Q26, Q27, Q33, Q37, Q58, section F Paystack and Bachs, promise D23.
// Amounts are integer kobo. Times are epoch ms; the quota reset clock
// is 00:00 Africa/Lagos (WAT, UTC+1, no daylight saving).
import { createHash, createHmac, randomBytes, timingSafeEqual } from 'node:crypto';
import { getTierPolicy } from '../backend/chat-tiers/index.js';
import { corruptError } from './store.mjs';

export const PLANS = Object.freeze({
  'free-trial': Object.freeze([{ days: 1, naira: 0 }]),
  jjc: Object.freeze([{ days: 1, naira: 200 }]),
  'obong-owo': Object.freeze([{ days: 7, naira: 1899 }, { days: 30, naira: 5999 }]),
  odogwu: Object.freeze([{ days: 1, naira: 599 }, { days: 7, naira: 3499 }, { days: 30, naira: 9999 }]),
});
const TIER_RANK = { 'free-trial': 0, jjc: 1, 'obong-owo': 2, odogwu: 3 };
const DAY_MS = 24 * 3600e3;
const WAT_OFFSET_MS = 3600e3;
export const watDayKey = (ms) => new Date(ms + WAT_OFFSET_MS).toISOString().slice(0, 10);
export const nextWatResetMs = (ms) => Math.floor((ms + WAT_OFFSET_MS) / DAY_MS) * DAY_MS + DAY_MS - WAT_OFFSET_MS;

// Q20 code side: a 10 percent naira move against the reference rate
// makes a price review due. The review itself is a human decision.
export function fxGuard({ rate, referenceRate } = {}) {
  if (!(rate > 0) || !(referenceRate > 0)) return { ok: false, reason: 'fx_rate_missing', priceReviewDue: false };
  const movePct = Math.abs(rate - referenceRate) / referenceRate * 100;
  return { ok: true, movePct, priceReviewDue: movePct >= 10 };
}

// Q33 reconciliation, one definition for the payments store and
// the admin screen. Input is plain rows: payments with reference
// or id, userId, status and amountMinor (or amount in naira),
// entitlements with reference, userId and source or
// entitlementSource, and mismatch rows with a reference. Pending
// and underpaid rows are explained as awaiting the provider, and
// refunded, disputed and failed rows are terminal. Everything
// else that cannot be matched is unexplained, counted once per
// reference, and zero unexplained is the gate before live money.
const SETTLED_STATUSES = new Set(['paid', 'success', 'successful']);
const EXPLAINED_STATUSES = new Set([
  ...SETTLED_STATUSES, 'pending', 'underpaid', 'refunded', 'disputed', 'failed',
]);
export function buildReconciliationReport({
  payments = [], entitlements = [], mismatches = [], atMs = null,
} = {}) {
  const rows = Array.isArray(payments) ? payments : [];
  const grants = Array.isArray(entitlements) ? entitlements : [];
  const queue = Array.isArray(mismatches) ? mismatches : [];
  const referenceOf = (row) => (typeof row?.reference === 'string' && row.reference
    ? row.reference
    : typeof row?.id === 'string' && row.id ? row.id : null);
  const amountMinorOf = (row) => (row?.amountMinor !== undefined && row?.amountMinor !== null
    ? (Number.isInteger(row.amountMinor) && row.amountMinor >= 0 ? row.amountMinor : null)
    : Number.isFinite(row?.amount) && row.amount >= 0 ? Math.round(row.amount * 100) : null);
  const userOf = (row) => (typeof row?.userId === 'string' && row.userId ? row.userId : null);

  const byStatus = {};
  const seenReferences = new Set();
  const duplicateReferences = new Set();
  const invalidAmountReferences = new Set();
  const unexplainedRowReferences = new Set();
  let missingReferenceRows = 0;
  const settledKeys = new Set();
  let paidMinor = 0;
  const count = (status) => rows.filter((row) => row?.status === status).length;
  for (const row of rows) {
    const status = typeof row?.status === 'string' && row.status ? row.status : 'unknown';
    byStatus[status] = (byStatus[status] || 0) + 1;
    const reference = referenceOf(row);
    if (!reference) {
      missingReferenceRows += 1;
      continue;
    }
    if (!userOf(row)) unexplainedRowReferences.add(reference);
    if (seenReferences.has(reference)) duplicateReferences.add(reference);
    seenReferences.add(reference);
    const amountMinor = amountMinorOf(row);
    if (amountMinor === null) invalidAmountReferences.add(reference);
    if (!EXPLAINED_STATUSES.has(status)) unexplainedRowReferences.add(reference);
    if (SETTLED_STATUSES.has(status) && userOf(row)) {
      settledKeys.add(`${row.userId}|${reference}`);
    }
    if (SETTLED_STATUSES.has(status)) paidMinor += amountMinor || 0;
  }

  // Only provider-sourced grants must match a settled payment.
  // Admin and trial grants are decisions, not money, so they are
  // never orphans. Contribution references explain stacked and
  // converted passes whose primary reference is a later checkout.
  const grantKeys = new Set();
  const orphanEntitlements = new Set();
  for (const grant of grants) {
    const source = grant?.entitlementSource || grant?.source;
    if (source !== 'webhook' && source !== 'poller') continue;
    const reference = referenceOf(grant);
    if (!reference || !userOf(grant)) {
      missingReferenceRows += 1;
      continue;
    }
    grantKeys.add(`${grant.userId}|${reference}`);
    const contributions = [
      ...(Array.isArray(grant.contributionReferences) ? grant.contributionReferences : []),
      ...(Array.isArray(grant.contributions)
        ? grant.contributions.map((entry) => entry?.reference) : []),
    ];
    for (const extra of contributions) {
      if (typeof extra === 'string' && extra) grantKeys.add(`${grant.userId}|${extra}`);
    }
    if (!settledKeys.has(`${grant.userId}|${reference}`)) {
      orphanEntitlements.add(reference);
    }
  }
  const orphanPayments = new Set(rows
    .filter((row) => SETTLED_STATUSES.has(row?.status) && referenceOf(row)
      && !(userOf(row) && grantKeys.has(`${row.userId}|${referenceOf(row)}`)))
    .map((row) => referenceOf(row)));

  const mismatchReferences = new Set();
  let unreferencedMismatches = 0;
  for (const mismatch of queue) {
    const reference = referenceOf(mismatch);
    if (reference) mismatchReferences.add(reference);
    else unreferencedMismatches += 1;
  }
  const unexplainedReferences = [...new Set([
    ...orphanPayments, ...orphanEntitlements, ...mismatchReferences,
    ...duplicateReferences, ...invalidAmountReferences, ...unexplainedRowReferences,
  ])].sort();
  const unexplainedCount = unexplainedReferences.length + unreferencedMismatches + missingReferenceRows;
  return {
    atMs,
    total: rows.length,
    byStatus,
    paidMinor,
    paidCount: rows.filter((row) => SETTLED_STATUSES.has(row?.status)).length,
    pendingCount: count('pending'),
    underpaidCount: count('underpaid'),
    refundedCount: count('refunded'),
    disputedCount: count('disputed'),
    failedCount: count('failed'),
    mismatchCount: queue.length,
    orphanPayments: [...orphanPayments].sort(),
    orphanEntitlements: [...orphanEntitlements].sort(),
    duplicateReferences: [...duplicateReferences].sort(),
    unexplainedReferences,
    unreferencedMismatches,
    missingReferenceRows,
    unexplainedCount,
    zeroUnexplained: unexplainedCount === 0,
  };
}

const sha256 = (v) => createHash('sha256').update(v).digest('hex');
// Canonical JSON so confirm-card payloads hash the same whatever key
// order the caller built them in.
const canonical = (v) => (v && typeof v === 'object' && !Array.isArray(v)
  ? `{${Object.keys(v).sort().map((k) => `${JSON.stringify(k)}:${canonical(v[k])}`).join(',')}}`
  : JSON.stringify(v));
function constantTimeEqual(a, b) {
  const x = Buffer.from(String(a || ''));
  const y = Buffer.from(String(b || ''));
  return x.length === y.length && x.length > 0 && timingSafeEqual(x, y);
}

export function createPayments({
  now = () => Date.now(),
  env = {},
  fetchImpl = globalThis.fetch,
  webhookSecret = env.GOAT_LOCAL_WEBHOOK_SECRET || 'local-placeholder-webhook-secret',
  // Explicit null (deployed, unset) stays null. Only a caller that
  // passes nothing falls back to the shared local test secret.
  bachsWebhookSecret = env.BACHS_WEBHOOK_SECRET || webhookSecret,
  confirmSecret = env.GOAT_LOCAL_CONFIRM_SECRET || 'local-placeholder-confirm-secret',
  bachs = {},               // Q26 staged: { enabled, apiUrl } only after written terms
  secondRail = {},          // Q25: { configured, initialize, verify } when pre-qualified
  fxReferenceRate = null,   // Q20 reference NGN per unit for the FX guard
  pendingPollAfterMs = 10 * 60e3,
  webhookWindowMs = 5 * 60e3,
  providerTimeoutMs = 15000, // a hung provider fails the call in
  // bounded time; the test seam passes a small value
  store = null, // persistence adapter (store.mjs); null keeps the
                // original in-memory behaviour exactly
} = {}) {
  let checkouts = new Map();       // reference -> checkout
  let entitlements = new Map();    // userId -> entitlement (one active pass)
  let seenEvents = new Set();      // provider event ids, replay guard
  let mismatches = [];             // Q23 mismatch queue, target zero
  let auditLog = [];               // Q22 user-visible billing audit trail
  let usage = new Map();           // `${userId}|${watDay}` -> { query, conversion }
  let confirmCards = new Map();    // cardId -> { payloadHash, used, expiresAtMs }
  let creditedBoards = new Set();  // `${userId}|${boardDate}` Q15 idempotency
  let disputes = new Map();        // userId -> count

  // Persistence seam. With a store, every outermost call reloads the
  // saved state first and mutating calls save before returning, under
  // the store lock when it has one. Restart, replay and a second
  // instance therefore see one shared truth. Corrupt saved state
  // throws at boot and on reload: fail closed, never empty state.
  if (store && (typeof store.load !== 'function' || typeof store.save !== 'function')) {
    throw new TypeError('payments store needs load() and save(state)');
  }
  let hadSavedState = false;
  let depth = 0;
  let dirty = false; // read-path mutation (queued pass promotion)
  const serialize = () => ({
    version: 1,
    checkouts: [...checkouts], entitlements: [...entitlements],
    seenEvents: [...seenEvents], mismatches, auditLog,
    usage: [...usage], confirmCards: [...confirmCards],
    creditedBoards: [...creditedBoards], disputes: [...disputes],
  });
  function loadState(state) {
    const pairs = (v) => Array.isArray(v) && v.every((e) => Array.isArray(e) && e.length === 2
      && typeof e[0] === 'string' && e[1] && typeof e[1] === 'object' && !Array.isArray(e[1]))
      && new Set(v.map((e) => e[0])).size === v.length;
    const strings = (v) => Array.isArray(v) && v.every((e) => typeof e === 'string');
    const objects = (v) => Array.isArray(v) && v.every((e) => e && typeof e === 'object');
    const nonNegInt = (v) => Number.isInteger(v) && v >= 0;
    const finite = (v) => Number.isFinite(v);
    // Semantic checks, not just shape: a tampered tier, string expiry,
    // negative quota use or repriced checkout is corrupt state and
    // must fail closed instead of granting.
    const validCheckout = ([key, c]) => key === c.reference && typeof c.userId === 'string'
      && PLANS[c.tier] && PLANS[c.tier].some((p) => p.days === c.days && p.naira * 100 === c.amountMinor)
      && ['paystack', 'bachs', 'second-ngn'].includes(c.provider) && c.currency === 'NGN'
      && ['pending', 'paid', 'failed', 'underpaid', 'refunded', 'disputed'].includes(c.status)
      && finite(c.createdAtMs)
      && (c.paidMinor === undefined || nonNegInt(c.paidMinor));
    const validPass = (e, nested) => e && typeof e.userId === 'string' && PLANS[e.tier]
      && PLANS[e.tier].some((p) => p.days === e.days && p.naira * 100 === e.amountMinor)
      && typeof e.reference === 'string'
      && finite(e.grantedAtMs) && finite(e.startsAtMs) && finite(e.expiresAtMs)
      && e.expiresAtMs > e.startsAtMs && typeof e.revoked === 'boolean'
      && (e.contributions === undefined || (Array.isArray(e.contributions)
        && e.contributions.every((x) => x && typeof x.reference === 'string' && finite(x.ms) && x.ms > 0)))
      && (e.queued === undefined || (nested < 10 && validPass(e.queued, nested + 1)
        && e.queued.userId === e.userId));
    if (!state || typeof state !== 'object' || Array.isArray(state) || state.version !== 1
      || !pairs(state.checkouts) || !state.checkouts.every(validCheckout)
      || !pairs(state.entitlements)
      || !state.entitlements.every(([key, e]) => key === e.userId && validPass(e, false)
        && (e.queued === undefined || e.queued.userId === e.userId)
        && (e.contributions === undefined || e.expiresAtMs - e.startsAtMs
          <= e.contributions.reduce((s, x) => s + x.ms, 0)
            + (Array.isArray(state.creditedBoards)
              ? state.creditedBoards.filter((b) => typeof b === 'string' && b.startsWith(`${e.userId}|`)).length * DAY_MS : 0)
            + 1000))
      || !pairs(state.usage)
      || !state.usage.every(([, u]) => nonNegInt(u.query) && nonNegInt(u.conversion))
      || !pairs(state.confirmCards)
      || !state.confirmCards.every(([, c]) => /^[0-9a-f]{64}$/.test(c.payloadHash || '')
        && typeof c.used === 'boolean' && finite(c.expiresAtMs))
      || !strings(state.seenEvents)
      || !strings(state.creditedBoards) || !objects(state.mismatches) || !objects(state.auditLog)
      || !Array.isArray(state.disputes)
      || !state.disputes.every((e) => Array.isArray(e) && typeof e[0] === 'string' && nonNegInt(e[1]))) {
      throw corruptError('saved state shape is not version 1 payments state');
    }
    checkouts = new Map(state.checkouts);
    entitlements = new Map(state.entitlements);
    seenEvents = new Set(state.seenEvents);
    mismatches = state.mismatches;
    auditLog = state.auditLog;
    usage = new Map(state.usage);
    confirmCards = new Map(state.confirmCards);
    creditedBoards = new Set(state.creditedBoards);
    disputes = new Map(state.disputes);
  }
  function reload() {
    if (!store) return;
    const state = store.load();
    if (state === null) {
      if (hadSavedState) throw corruptError('saved state disappeared');
      return;
    }
    loadState(state);
    hadSavedState = true;
  }
  function persist() {
    if (!store) return;
    store.save(serialize());
    hadSavedState = true;
    dirty = false;
  }
  // One atomic reload, mutate, save section. Async callers commit
  // through here after their awaits, never across them.
  function commitSync(fn) {
    if (!store) return fn();
    const run = () => { reload(); const r = fn(); persist(); return r; };
    return typeof store.lock === 'function' ? store.lock(run) : run();
  }
  reload(); // boot: corrupt state fails closed here

  const audit = (userId, action, detail = {}) => {
    auditLog.push({ userId, action, detail, atMs: now() });
  };
  const planFor = (tier, days) => (PLANS[tier] || []).find((p) => p.days === days && p.naira > 0) || null;
  const shiftChain = (head, deltaMs) => {
    for (let e = head; e; e = e.queued) { e.startsAtMs += deltaMs; e.expiresAtMs += deltaMs; }
    return head;
  };
  const chainRefs = (head) => {
    const refs = [];
    for (let e = head; e; e = e.queued) {
      refs.push(e.reference, ...(e.contributions || []).map((x) => x.reference));
    }
    return refs;
  };
  // Promote the queued chain head after the main pass ends early.
  // Duration is preserved when promotion is ahead of schedule.
  function promoteQueued(userId, ended, atMs) {
    const queued = ended?.queued;
    if (!queued) { entitlements.delete(userId); return null; }
    if (atMs < queued.startsAtMs) shiftChain(queued, atMs - queued.startsAtMs);
    entitlements.set(userId, queued);
    return queued;
  }

  // Grant or extend a pass. Same tier stacks from the current end.
  // An upgrade starts now and converts the remaining value of the old
  // pass at the old daily rate into time on the new pass. A lower
  // tier bought while a higher pass runs queues after it.
  function grantPass({ userId, tier, days, reference, source, amountMinor }) {
    const t = now();
    let current = entitlements.get(userId);
    while (current?.queued && t >= current.expiresAtMs) {
      current = current.queued;
      entitlements.set(userId, current);
      dirty = true;
    }
    const active = current && !current.revoked && t >= current.startsAtMs && t < current.expiresAtMs
      ? current : null;
    const preservedQueued = !active && current?.queued && !current.queued.revoked
      ? current.queued : null;
    let expiresAtMs;
    let startsAtMs = t;
    // Contributions track which checkout bought which slice of time,
    // so refunding one stacked or converted pass claws back only its
    // slice instead of nothing or everything.
    let contributions = [{ reference, ms: days * DAY_MS }];
    const prior = active
      ? (active.contributions || [{ reference: active.reference, ms: active.expiresAtMs - active.startsAtMs }])
      : [];
    if (!active) expiresAtMs = t + days * DAY_MS;
    else if (active.tier === tier) {
      expiresAtMs = active.expiresAtMs + days * DAY_MS;
      contributions = [...prior, ...contributions];
    } else if (TIER_RANK[tier] > TIER_RANK[active.tier]) {
      const remainingMs = active.expiresAtMs - t;
      const oldDailyMinor = active.amountMinor / active.days;
      const newDailyMinor = amountMinor / days;
      const convertedMs = oldDailyMinor > 0 && newDailyMinor > 0
        ? Math.floor(remainingMs * (oldDailyMinor / newDailyMinor)) : 0;
      expiresAtMs = t + days * DAY_MS + convertedMs;
      const priorMs = prior.reduce((s, x) => s + x.ms, 0);
      contributions = [
        ...prior.filter(() => convertedMs > 0 && priorMs > 0)
          .map((x) => ({ reference: x.reference, ms: Math.floor(convertedMs * x.ms / priorMs) }))
          .filter((x) => x.ms > 0),
        ...contributions,
      ];
    } else {
      let tail = active;
      while (tail.queued) tail = tail.queued;
      startsAtMs = tail.expiresAtMs;
      expiresAtMs = startsAtMs + days * DAY_MS;
    }
    const entitlement = {
      userId, tier, days, reference, source, amountMinor,
      grantedAtMs: t, startsAtMs, expiresAtMs, revoked: false, contributions,
    };
    if (active && TIER_RANK[tier] < TIER_RANK[active.tier]) {
      entitlement.queuedAfter = active.tier;
      let tail = active;
      while (tail.queued) tail = tail.queued;
      tail.queued = entitlement;
      entitlements.set(userId, active);
    } else {
      // Stack, upgrade or fresh grant: the queued chain survives and
      // shifts by the main pass expiry change, duration preserved.
      const queued = active?.queued || preservedQueued;
      if (queued) {
        const anchor = active ? active.expiresAtMs : queued.startsAtMs;
        entitlement.queued = shiftChain(queued, expiresAtMs - anchor);
      }
      entitlements.set(userId, entitlement);
    }
    audit(userId, 'entitlement.granted', { tier, days, reference, source });
    return entitlement;
  }

  function activeEntitlement(userId) {
    const t = now();
    let e = entitlements.get(userId);
    while (e && e.queued && t >= e.expiresAtMs) {
      e = e.queued;
      entitlements.set(userId, e);
      dirty = true;
    }
    return e && !e.revoked && t >= e.startsAtMs && t < e.expiresAtMs ? e : null;
  }

  function snapshot(userId) {
    const t = now();
    const e = activeEntitlement(userId);
    const tier = e ? e.tier : 'free-trial';
    const policy = getTierPolicy(tier);
    const used = usage.get(`${userId}|${watDayKey(t)}`) || { query: 0, conversion: 0 };
    return {
      userId, tier, displayName: policy.displayName,
      chatEnabled: policy.chat.enabled, delayMs: policy.chat.delayMs,
      expiresAtMs: e ? e.expiresAtMs : null,
      resetAtMs: nextWatResetMs(t),
      quota: {
        queriesPerDay: policy.quotas.queriesPerDay,
        conversionsPerDay: policy.quotas.conversionsPerDay,
        queriesUsed: used.query, conversionsUsed: used.conversion,
        queriesRemaining: Math.max(0, policy.quotas.queriesPerDay - used.query),
        conversionsRemaining: Math.max(0, policy.quotas.conversionsPerDay - used.conversion),
      },
    };
  }

  // Provider adapters, test-mode ready behind config. Mock is the
  // default and makes no network call. A live key fails closed.
  async function providerInitialize(provider, checkout, email) {
    if (provider === 'paystack') {
      const key = env.PAYSTACK_SECRET_KEY || '';
      if (key.startsWith('sk_live_')) return { ok: false, reason: 'live_money_gated' };
      if (!key) return { ok: true, mode: 'mock', hostedCheckoutUrl: `/pay/mock?reference=${checkout.reference}` };
      let res;
      try {
        res = await fetchImpl('https://api.paystack.co/transaction/initialize', {
          method: 'POST',
          headers: { 'content-type': 'application/json', authorization: `Bearer ${key}` },
          body: JSON.stringify({ email, amount: checkout.amountMinor, reference: checkout.reference, currency: 'NGN' }),
          signal: AbortSignal.timeout(providerTimeoutMs),
        });
      } catch { return { ok: false, reason: 'provider_initialize_failed' }; }
      const data = await res.json().catch(() => ({}));
      if (!res.ok || !data.data?.authorization_url) return { ok: false, reason: 'provider_initialize_failed' };
      return { ok: true, mode: 'test', hostedCheckoutUrl: data.data.authorization_url };
    }
    if (provider === 'bachs') {
      const key = env.BACHS_API_KEY || '';
      if (key.startsWith('sk_live_')) return { ok: false, reason: 'live_money_gated' };
      if (!key || !bachs.apiUrl) return { ok: true, mode: 'mock', hostedCheckoutUrl: `/pay/mock?reference=${checkout.reference}` };
      let res;
      try {
        res = await fetchImpl(`${bachs.apiUrl.replace(/\/$/, '')}/checkouts`, {
          method: 'POST',
          headers: { 'content-type': 'application/json', authorization: `Bearer ${key}` },
          body: JSON.stringify({ email, amount_minor: checkout.amountMinor, reference: checkout.reference, currency: 'NGN' }),
          signal: AbortSignal.timeout(providerTimeoutMs),
        });
      } catch { return { ok: false, reason: 'provider_initialize_failed' }; }
      const data = await res.json().catch(() => ({}));
      const url = data.checkout_url || data.url;
      if (!res.ok || !url) return { ok: false, reason: 'provider_initialize_failed' };
      return { ok: true, mode: 'test', hostedCheckoutUrl: url };
    }
    // Q25 second Nigerian rail: same interface, fail closed until a
    // rail is pre-qualified and configured.
    if (!secondRail.configured || typeof secondRail.initialize !== 'function') {
      return { ok: false, reason: 'second_rail_not_configured' };
    }
    return secondRail.initialize(checkout, email);
  }

  async function providerVerify(provider, reference) {
    const checkout = checkouts.get(reference);
    // No Bachs verify adapter exists yet (written terms gated), and a
    // live key must never reconcile live money here. Both fail closed
    // instead of falling through to the mock success below, which
    // would grant an underpaid crypto checkout in full.
    if (provider === 'bachs') return { status: 'unknown', reason: 'bachs_verify_not_configured' };
    if (provider === 'paystack' && (env.PAYSTACK_SECRET_KEY || '').startsWith('sk_live_')) {
      return { status: 'unknown', reason: 'live_money_gated' };
    }
    if (provider === 'paystack' && env.PAYSTACK_SECRET_KEY) {
      let res;
      try {
        res = await fetchImpl(`https://api.paystack.co/transaction/verify/${encodeURIComponent(reference)}`, {
          method: 'GET', headers: { authorization: `Bearer ${env.PAYSTACK_SECRET_KEY}` },
          signal: AbortSignal.timeout(providerTimeoutMs),
        });
      } catch { return { status: 'unknown', reason: 'provider_verify_failed' }; }
      const data = await res.json().catch(() => ({}));
      return { status: data.data?.status, amountMinor: data.data?.amount, currency: data.data?.currency || 'NGN' };
    }
    if (provider === 'second-ngn' && typeof secondRail.verify === 'function') return secondRail.verify(reference);
    // Mock provider: a hosted checkout the user completed reports
    // success at the exact amount. Tests drive failures through the
    // webhook path, which is where real providers report them.
    return { status: 'success', amountMinor: checkout?.amountMinor, currency: 'NGN', mode: 'mock' };
  }

  function settleSuccess(checkout, { amountMinor, currency, source }) {
    if (checkout.status === 'paid') return { ok: true, deduped: true, entitlementGranted: false };
    if (checkout.status === 'refunded' || checkout.status === 'disputed') {
      // A refunded or disputed checkout is terminal. A later success
      // event for the same reference never resurrects the pass.
      mismatches.push({ reference: checkout.reference, reason: 'success_after_terminal', atMs: now() });
      return { ok: false, reason: 'checkout_terminal', entitlementGranted: false };
    }
    if (currency !== checkout.currency) {
      mismatches.push({ reference: checkout.reference, reason: 'currency_mismatch', atMs: now() });
      return { ok: false, reason: 'amount_or_currency_mismatch', entitlementGranted: false };
    }
    // A webhook amount is that charge increment, so an underpaid
    // checkout tops up cumulatively. A poller verify amount is the
    // transaction total, so it replaces rather than adds.
    const totalMinor = source === 'poller'
      ? amountMinor
      : (checkout.status === 'underpaid' ? (checkout.paidMinor || 0) : 0) + amountMinor;
    if (totalMinor < checkout.amountMinor) {
      // Underpaid, the crypto case: no grant, top-up recorded, the
      // checkout stays open for the balance (Q24 runbook, local).
      checkout.status = 'underpaid';
      checkout.paidMinor = totalMinor;
      audit(checkout.userId, 'payment.underpaid', { reference: checkout.reference, topUpMinor: checkout.amountMinor - totalMinor });
      return { ok: false, reason: 'underpaid', topUpMinor: checkout.amountMinor - totalMinor, entitlementGranted: false };
    }
    if (totalMinor > checkout.amountMinor) {
      mismatches.push({ reference: checkout.reference, reason: 'overpaid_excess_flagged', excessMinor: totalMinor - checkout.amountMinor, atMs: now() });
    }
    checkout.status = 'paid';
    checkout.paidMinor = totalMinor;
    checkout.paidAtMs = now();
    const entitlement = grantPass({
      userId: checkout.userId, tier: checkout.tier, days: checkout.days,
      reference: checkout.reference, source, amountMinor: checkout.amountMinor,
    });
    audit(checkout.userId, 'payment.paid', { reference: checkout.reference, amountMinor: totalMinor, provider: checkout.provider });
    return { ok: true, entitlementGranted: true, entitlement };
  }

  function revokeForReference(reference, action) {
    const checkout = checkouts.get(reference);
    if (!checkout) return { ok: false, reason: 'unknown_reference' };
    checkout.status = action === 'payment.refunded' ? 'refunded' : 'disputed';
    const t = now();
    let e = entitlements.get(checkout.userId);
    while (e?.queued && t >= e.expiresAtMs) e = e.queued;
    if (e) entitlements.set(checkout.userId, e);
    let revoked = false;
    let clawedBackMs = 0;
    // Walk main pass plus queued chain. A contribution slice is
    // clawed back from its pass; a queued pass bought by this
    // checkout is removed and the rest of the chain shifts earlier;
    // ending the main pass promotes the queued paid pass.
    let parent = null;
    for (let pass = e; pass; parent = pass, pass = pass.queued) {
      const slice = (pass.contributions || []).find((x) => x.reference === reference);
      const legacyMain = !pass.contributions && pass.reference === reference;
      if (!slice && !legacyMain) continue;
      clawedBackMs = slice ? slice.ms : pass.expiresAtMs - pass.startsAtMs;
      if (parent) {
        // Queued pass: remove only this slice, or the whole queued
        // pass when the slice was all of it.
        if (slice && pass.contributions.length > 1) {
          pass.contributions = pass.contributions.filter((x) => x.reference !== reference);
          pass.expiresAtMs -= clawedBackMs;
          shiftChain(pass.queued, -clawedBackMs);
        } else {
          parent.queued = pass.queued ? shiftChain(pass.queued, pass.startsAtMs - pass.queued.startsAtMs) : undefined;
          if (!parent.queued) delete parent.queued;
        }
        revoked = true;
        break;
      }
      if (slice && pass.contributions.length > 1) {
        pass.contributions = pass.contributions.filter((x) => x.reference !== reference);
        pass.expiresAtMs -= clawedBackMs;
        if (pass.queued) shiftChain(pass.queued, -clawedBackMs);
        if (pass.expiresAtMs <= t) {
          pass.revoked = true;
          promoteQueued(checkout.userId, pass, t);
          revoked = true;
        }
      } else if (!pass.revoked) {
        pass.revoked = true;
        promoteQueued(checkout.userId, pass, t);
        revoked = true;
      }
      break;
    }
    audit(checkout.userId, action, { reference, quotaReversed: revoked, clawedBackMs });
    return { ok: true, revoked, clawedBackMs, frozen: action === 'payment.disputed' };
  }

  const api = {
    PLANS, snapshot,

    // Active pass in the local payments shape, so every gate reads
    // one entitlement whichever checkout route granted it. Null when
    // no pass is active: expired, revoked or not yet started.
    entitlementFor(userId) {
      const e = activeEntitlement(userId);
      if (!e) return null;
      return {
        userId: e.userId, tier: e.tier, reference: e.reference,
        grantedAt: e.grantedAtMs, expiresAt: e.expiresAtMs,
        source: e.source,
      };
    },

    async startCheckout({ userId, tier, days, provider = 'paystack', email, fx = null } = {}) {
      if (!userId) return { ok: false, reason: 'auth_required' };
      const plan = planFor(tier, days);
      if (!plan) return { ok: false, reason: 'plan_not_found' };
      if (!['paystack', 'bachs', 'second-ngn'].includes(provider)) return { ok: false, reason: 'unknown_provider' };
      if (tier === 'jjc' && provider === 'bachs') return { ok: false, reason: 'jjc_local_rails_only' };
      const t = now();
      const jjcBlocked = () => tier === 'jjc' && [...checkouts.values()].some((c) => c.userId === userId
        && c.tier === 'jjc' && c.status !== 'failed' && now() - c.createdAtMs < 7 * DAY_MS);
      if (jjcBlocked()) return { ok: false, reason: 'jjc_once_per_7_days' };
      if (provider === 'bachs') {
        if (!bachs.enabled) return { ok: false, reason: 'bachs_staged_gated' };
        if (!fx || !(fx.rate > 0) || !Number.isFinite(fx.quotedAtMs)) return { ok: false, reason: 'fx_quote_missing' };
        if (t - fx.quotedAtMs > 15 * 60e3) return { ok: false, reason: 'fx_quote_stale' };
        if (fxReferenceRate && fxGuard({ rate: fx.rate, referenceRate: fxReferenceRate }).priceReviewDue) {
          return { ok: false, reason: 'fx_moved_reprice' };
        }
      }
      const checkout = {
        reference: `goat_${provider}_${randomBytes(10).toString('hex')}`,
        userId, tier, days, provider, amountMinor: plan.naira * 100,
        currency: 'NGN', status: 'pending', createdAtMs: t,
      };
      const init = await providerInitialize(provider, checkout, email);
      if (!init.ok) return init;
      // Commit after the provider await: reload inside the lock so a
      // webhook landing meanwhile is never overwritten.
      return commitSync(() => {
        // Recheck on freshly reloaded state: parallel checkout starts
        // both passed the entry check before the provider await.
        if (jjcBlocked()) return { ok: false, reason: 'jjc_once_per_7_days', entitlementGranted: false };
        checkouts.set(checkout.reference, checkout);
        audit(userId, 'payment.checkout_started', { reference: checkout.reference, tier, days, provider, amountMinor: checkout.amountMinor });
        return {
          ok: true, mode: init.mode, checkout: { ...checkout },
          hostedCheckoutUrl: init.hostedCheckoutUrl, entitlementGranted: false,
          note: 'Entitlement comes from the signed provider webhook only. No auto-renew.',
        };
      });
    },

    confirmFromClient() { return { ok: false, reason: 'webhook_only', entitlementGranted: false }; },

    // Q58: raw-body HMAC, constant-time compare, timestamp window,
    // event-id replay guard, redacted audit (no card or secret data
    // is ever stored from a webhook body).
    handleWebhook(rawBody, signature, { provider = 'paystack' } = {}) {
      if (!['paystack', 'bachs', 'second-ngn'].includes(provider)) {
        return { ok: false, reason: 'unknown_provider', entitlementGranted: false };
      }
      const raw = Buffer.isBuffer(rawBody) ? rawBody.toString('utf8') : String(rawBody || '');
      // Each rail verifies with its own secret. A Paystack signature
      // must never satisfy the Bachs route, or the other way round.
      // The second naira rail (Flutterwave shape) sends a shared
      // verif-hash header instead of a body HMAC, checked by the
      // rail adapter in constant time. No adapter, no grant.
      if (provider === 'second-ngn') {
        if (typeof secondRail.verifyWebhookHash !== 'function') {
          return { ok: false, reason: 'webhook_not_configured', entitlementGranted: false };
        }
        if (!secondRail.verifyWebhookHash(signature)) {
          audit(null, 'webhook.bad_signature', { provider, bodyHash: sha256(raw) });
          return { ok: false, reason: 'bad_signature', entitlementGranted: false };
        }
      } else {
        const secret = provider === 'bachs' ? bachsWebhookSecret : webhookSecret;
        if (!secret) return { ok: false, reason: 'webhook_not_configured', entitlementGranted: false };
        const algo = provider === 'bachs' ? 'sha256' : 'sha512';
        const expected = createHmac(algo, secret).update(raw).digest('hex');
        if (!constantTimeEqual(signature, expected)) {
          audit(null, 'webhook.bad_signature', { provider, bodyHash: sha256(raw) });
          return { ok: false, reason: 'bad_signature', entitlementGranted: false };
        }
      }
      let event;
      try { event = JSON.parse(raw); } catch { return { ok: false, reason: 'invalid_json', entitlementGranted: false }; }
      const stamp = event.timestamp ?? event.data?.timestamp;
      if (stamp !== undefined && stamp !== null
        && (!Number.isFinite(stamp) || Math.abs(now() - stamp) > webhookWindowMs)) {
        return { ok: false, reason: 'stale_timestamp', entitlementGranted: false };
      }
      const rawEventId = event.id ?? event.data?.id;
      if ((typeof rawEventId !== 'string' && typeof rawEventId !== 'number') || String(rawEventId) === '') {
        return { ok: false, reason: 'missing_event_id', entitlementGranted: false };
      }
      const eventId = String(rawEventId);
      if (seenEvents.has(`${provider}:${eventId}`)) return { ok: true, deduped: true, entitlementGranted: false };
      const type = event.event || event.type;
      const data = event.data || event;
      // Flutterwave shape: tx_ref is our reference, amount is naira.
      const reference = provider === 'second-ngn' ? data.tx_ref : data.reference;
      const checkout = checkouts.get(reference);
      if (!checkout) {
        mismatches.push({ reference: reference || null, reason: 'unknown_reference', atMs: now() });
        return { ok: false, reason: 'unknown_reference', entitlementGranted: false };
      }
      // The rail in the route must be the rail that created the
      // checkout. A cross-rail delivery is refused before the event
      // id is burned, so the real rail can still deliver it.
      if (provider !== checkout.provider) {
        mismatches.push({ reference, reason: 'provider_mismatch', atMs: now() });
        return { ok: false, reason: 'provider_mismatch', entitlementGranted: false };
      }
      seenEvents.add(`${provider}:${eventId}`);
      if (type === 'refund.processed' || type === 'refund.success') return revokeForReference(reference, 'payment.refunded');
      if (type === 'charge.dispute.create') {
        disputes.set(checkout.userId, (disputes.get(checkout.userId) || 0) + 1);
        return revokeForReference(reference, 'payment.disputed');
      }
      const successType = provider === 'second-ngn' ? 'charge.completed' : 'charge.success';
      const successStatus = provider === 'second-ngn' ? 'successful' : 'success';
      if (type !== successType || (data.status && data.status !== successStatus)) {
        if (checkout.status === 'pending') checkout.status = 'failed';
        audit(checkout.userId, 'payment.failed', { reference, type });
        return { ok: false, reason: 'not_a_successful_charge', entitlementGranted: false };
      }
      // Paystack and Bachs report integer kobo. Flutterwave reports
      // naira, so convert and refuse anything that is not a whole
      // kobo amount. Float money never grants.
      let amountMinor = data.amount;
      if (provider === 'second-ngn') {
        amountMinor = typeof data.amount === 'number' ? Math.round(data.amount * 100) : NaN;
        if (!Number.isFinite(data.amount) || Math.abs(data.amount * 100 - amountMinor) > 1e-6) amountMinor = NaN;
      }
      if (!Number.isInteger(amountMinor) || amountMinor <= 0) {
        mismatches.push({ reference, reason: 'amount_not_integer_kobo', atMs: now() });
        return { ok: false, reason: 'amount_or_currency_mismatch', entitlementGranted: false };
      }
      // Paystack must match to the kobo. Bachs and the second rail
      // can underpay, so they top up cumulatively in settleSuccess
      // and grant only when the full amount has arrived.
      if (amountMinor !== checkout.amountMinor && provider === 'paystack') {
        mismatches.push({ reference, reason: 'amount_mismatch', expectedMinor: checkout.amountMinor, gotMinor: amountMinor, atMs: now() });
        audit(checkout.userId, 'payment.amount_mismatch', { reference });
        return { ok: false, reason: 'amount_or_currency_mismatch', entitlementGranted: false };
      }
      return settleSuccess(checkout, { amountMinor, currency: data.currency || 'NGN', source: 'webhook' });
    },

    // Q23: pending checkouts older than 10 minutes are verified with
    // the provider and reconciled. Bounded batch, reports counts.
    async pollPending({ limit = 50 } = {}) {
      const t = now();
      const due = [...checkouts.values()]
        .filter((c) => (c.status === 'pending' || c.status === 'underpaid') && t - c.createdAtMs > pendingPollAfterMs)
        .slice(0, limit);
      let granted = 0; let mismatched = 0; let stillPending = 0;
      for (const { reference, provider } of due) {
        let v;
        try { v = await providerVerify(provider, reference); } catch {
          stillPending += 1; // one provider failure never stalls the batch
          continue;
        }
        if (v.status === 'success' && Number.isInteger(v.amountMinor)) {
          // Settle on freshly reloaded state: a webhook that landed
          // during the verify await dedupes instead of double granting.
          const r = commitSync(() => {
            const fresh = checkouts.get(reference);
            return fresh
              ? settleSuccess(fresh, { amountMinor: v.amountMinor, currency: v.currency || 'NGN', source: 'poller' })
              : { entitlementGranted: false };
          });
          if (r.entitlementGranted) granted += 1; else mismatched += 1;
        } else stillPending += 1;
      }
      return { checked: due.length, granted, mismatched, stillPending };
    },

    mismatchQueue: () => mismatches.map((m) => ({ ...m })),

    // Q33 revenue ops: daily payment to entitlement reconciliation.
    reconciliationReport() {
      // Same builder the admin route reads, with contribution
      // references from each pass chain so stacked and converted
      // checkouts explain themselves.
      const grants = [...entitlements.values()]
        .flatMap((e) => { const passes = []; for (let p = e; p; p = p.queued) passes.push(p); return passes; })
        .map((e) => ({ ...e, contributionReferences: chainRefs(e) }));
      return buildReconciliationReport({
        payments: [...checkouts.values()],
        entitlements: grants,
        mismatches,
        atMs: now(),
      });
    },

    consume(userId, kind) {
      if (!['query', 'conversion'].includes(kind)) return { ok: false, reason: 'unknown_kind' };
      const snap = snapshot(userId);
      const remaining = kind === 'query' ? snap.quota.queriesRemaining : snap.quota.conversionsRemaining;
      if (remaining <= 0) return { ok: false, reason: 'quota_exhausted', snapshot: snap };
      const key = `${userId}|${watDayKey(now())}`;
      const used = usage.get(key) || { query: 0, conversion: 0 };
      used[kind] += 1;
      usage.set(key, used);
      return { ok: true, snapshot: snapshot(userId) };
    },

    // Q15: a missed board credits every active pass one day, once
    // per board date, with an audit entry and a user message record.
    creditMissedBoard({ boardDate } = {}) {
      if (!boardDate) return { ok: false, reason: 'board_date_required', credited: 0 };
      let credited = 0;
      for (const userId of [...entitlements.keys()]) {
        const e = activeEntitlement(userId);
        if (!e) continue;
        const key = `${e.userId}|${boardDate}`;
        if (creditedBoards.has(key)) continue;
        creditedBoards.add(key);
        e.expiresAtMs += DAY_MS;
        if (e.queued) shiftChain(e.queued, DAY_MS);
        audit(e.userId, 'credit.missed_board', { boardDate, days: 1, message: 'Board missed. One day added to your pass.' });
        credited += 1;
      }
      return { ok: true, credited };
    },

    // Q24 dunning: reminders only. There is no auto-renew and no
    // stored card, so nothing is ever auto charged.
    dunningPlan: () => [0, 1, 3, 5, 7].map((day) => ({
      day, action: day === 7 ? 'pass_expires_notice' : 'renewal_reminder', autoCharge: false,
    })),

    // Signed confirm cards for admin money actions: hash-bound to
    // the exact payload, single-use, short expiry. Admin UI is a
    // separate slice; this is the route contract it calls.
    issueConfirmCard(payload = {}) {
      if (!confirmSecret) return { ok: false, reason: 'confirm_not_configured' };
      const cardId = randomBytes(10).toString('hex');
      const payloadHash = sha256(canonical(payload));
      const token = `${cardId}.${createHmac('sha256', confirmSecret).update(`${cardId}.${payloadHash}`).digest('hex')}`;
      confirmCards.set(cardId, { payloadHash, used: false, expiresAtMs: now() + 10 * 60e3 });
      return { ok: true, token, expiresAtMs: now() + 10 * 60e3 };
    },
    redeemConfirmCard(token, payload) {
      if (!confirmSecret) return { ok: false, reason: 'confirm_not_configured' };
      if (!token) return { ok: false, reason: 'confirm_required' };
      const parts = String(token).split('.');
      if (parts.length !== 2) return { ok: false, reason: 'confirm_mismatch' };
      const [cardId, mac] = parts;
      const card = confirmCards.get(cardId);
      if (!card) return { ok: false, reason: 'confirm_unknown' };
      if (card.used) return { ok: false, reason: 'confirm_used' };
      if (now() > card.expiresAtMs) return { ok: false, reason: 'confirm_expired' };
      const payloadHash = sha256(canonical(payload));
      const expected = createHmac('sha256', confirmSecret).update(`${cardId}.${payloadHash}`).digest('hex');
      if (!constantTimeEqual(mac, expected) || payloadHash !== card.payloadHash) {
        return { ok: false, reason: 'confirm_mismatch' };
      }
      card.used = true;
      return { ok: true };
    },
    adminGrant({ userId, tier, days, actor, confirmToken } = {}) {
      if (!userId || !actor) return { ok: false, reason: 'actor_and_user_required' };
      const plan = planFor(tier, days)
        || (tier === 'free-trial' && days === 1 ? { naira: 0 } : null);
      if (!plan) return { ok: false, reason: 'plan_not_found' };
      const payload = { action: 'admin.grant', userId, tier, days, actor };
      const check = api.redeemConfirmCard(confirmToken, payload);
      if (!check.ok) return check;
      const entitlement = grantPass({
        userId, tier, days, reference: `admin_${randomBytes(8).toString('hex')}`,
        source: 'admin', amountMinor: plan.naira * 100,
      });
      audit(userId, 'admin.grant', { tier, days, actor });
      return { ok: true, entitlement };
    },
    // No refunds, credit only. The confirm card hash-binds the credit
    // days, so the amount cannot grow after approval. Cash moves only
    // where law requires a refund, outside this path.
    adminRefund({ userId, actor, confirmToken, days = 1 } = {}) {
      if (!userId || !actor) return { ok: false, reason: 'actor_and_user_required' };
      if (!Number.isInteger(days) || days < 1 || days > 366) return { ok: false, reason: 'credit_days_1_to_366' };
      const payload = { action: 'admin.refund', userId, actor, days };
      const check = api.redeemConfirmCard(confirmToken, payload);
      if (!check.ok) return check;
      const e = activeEntitlement(userId);
      if (e && !e.revoked) e.expiresAtMs += days * DAY_MS;
      audit(userId, 'admin.credit', { actor, creditDays: days, applied: Boolean(e) });
      return { ok: true, refunded: false, credited: Boolean(e), creditDays: days,
        note: 'No refunds, credit only. Credit days added to the active pass; no money moved.' };
    },

    // Screens wiring data (checklist B). The public app renders
    // these; every figure comes from the same snapshot.
    subscriptionScreen(userId) {
      return {
        current: snapshot(userId),
        plans: Object.entries(PLANS).map(([tier, options]) => ({
          tier, displayName: getTierPolicy(tier).displayName,
          delayMs: getTierPolicy(tier).chat.delayMs,
          quotas: getTierPolicy(tier).quotas, options,
          rails: tier === 'jjc' ? ['paystack', 'second-ngn'] : ['paystack', 'bachs', 'second-ngn'],
        })),
        autoRenew: 'No auto-renew. A pass ends when its days run out.',
      };
    },
    pendingPaymentScreen(reference) {
      const c = checkouts.get(reference);
      if (!c) return { state: 'unknown', reference };
      const state = c.status === 'paid' ? 'confirmed'
        : c.status === 'underpaid' ? 'underpaid_top_up_needed'
          : c.status === 'failed' ? 'failed'
            : c.status === 'refunded' ? 'refunded'
              : c.status === 'disputed' ? 'disputed' : 'confirming';
      return {
        state, reference, tier: c.tier, days: c.days, amountMinor: c.amountMinor,
        provider: c.provider, createdAtMs: c.createdAtMs,
        pollAfterMs: c.createdAtMs + pendingPollAfterMs,
        message: state === 'confirming'
          ? 'Confirming with the payment provider. Your pass starts when the signed confirmation arrives.'
          : state === 'confirmed' ? 'Payment confirmed. Your pass is active.' : `Payment state: ${state}.`,
      };
    },
    howBillingWorks() {
      return {
        autoRenew: 'No auto-renew. Nothing is charged again without you paying again.',
        entitlementSource: 'signed provider webhook only',
        rails: [
          { provider: 'paystack', label: 'Card, bank and transfer in naira', state: 'test-mode ready, live gated' },
          { provider: 'bachs', label: 'Stablecoin', state: bachs.enabled ? 'staged, test mode' : 'staged off until written terms' },
          { provider: 'second-ngn', label: 'Second naira rail', state: secondRail.configured ? 'configured' : 'pre-qualification pending' },
        ],
        jjcRule: 'JJC is local rails only, once per 7 days.',
        missedBoard: 'If a daily board is missed, active passes get one extra day automatically.',
        refunds: 'No refunds, credit only, except where law requires otherwise. Duplicate payments and service failures are credited as pass time.',
        receipts: 'Receipts and VAT treatment land with live payments, gated on registration and accountant sign-off.',
      };
    },
    // Q22: what the user can see. No secrets, no card data, ever.
    billingAudit: (userId) => auditLog.filter((e) => e.userId === userId).map((e) => ({ ...e })),
    // SEC-015 export mirror: billing history belongs in the data
    // export, not only in this store.
    exportFor(userId) {
      return {
        checkouts: [...checkouts.values()].filter((c) => c.userId === userId)
          .map((c) => ({ ...c })),
        audit: auditLog.filter((e) => e.userId === userId).map((e) => ({ ...e })),
        snapshot: snapshot(userId),
      };
    },
    // SEC-015 deletion reaches this store. Entitlement, usage,
    // dispute count and credited-board marks go. Checkout rows are
    // money records, so they stay for reconciliation with the
    // identity replaced by a deleted marker; the retention reason
    // is named on the deletion receipt and the final retention
    // period is the legal record decision. Audit identity goes.
    // Seen event ids stay: they are the replay guard and carry no
    // identity.
    eraseUser(userId) {
      const hadEntitlement = entitlements.delete(userId);
      let anonymisedCheckouts = 0;
      for (const c of checkouts.values()) {
        if (c.userId === userId) { c.userId = 'deleted-account'; anonymisedCheckouts += 1; }
      }
      for (const key of [...usage.keys()]) {
        if (key.startsWith(`${userId}|`)) usage.delete(key);
      }
      for (const key of [...creditedBoards]) {
        if (key.startsWith(`${userId}|`)) creditedBoards.delete(key);
      }
      disputes.delete(userId);
      let anonymisedAudit = 0;
      for (const e of auditLog) {
        if (e.userId === userId) { e.userId = null; anonymisedAudit += 1; }
      }
      mismatches = mismatches.filter((m) => m.userId !== userId);
      return { ok: true, hadEntitlement, anonymisedCheckouts, anonymisedAudit };
    },
  };

  if (store) {
    // Outermost sync call only: nested calls (adminGrant redeeming
    // its own confirm card, consume reading its snapshot) must not
    // reload away uncommitted work. Sync mutating calls run reload,
    // mutate, save inside the store lock. Snapshot reads take the
    // lock too, because a queued pass promotion persists. Async
    // calls reload at entry and commit through commitSync after
    // their awaits; depth is never held across an await, or a
    // webhook landing meanwhile would run unpersisted and then be
    // overwritten by the async commit reload.
    const wrapSync = (name, mutating, lockRead = false) => {
      const fn = api[name];
      api[name] = (...args) => {
        if (depth > 0) return fn(...args);
        depth += 1;
        try {
          const run = () => {
            reload();
            const r = fn(...args);
            if (mutating || dirty) persist();
            return r;
          };
          return (mutating || lockRead) && typeof store.lock === 'function' ? store.lock(run) : run();
        } finally { depth -= 1; }
      };
    };
    const wrapAsync = (name) => {
      const fn = api[name];
      api[name] = async (...args) => {
        if (depth > 0) return fn(...args);
        reload();
        return fn(...args);
      };
    };
    for (const n of ['handleWebhook', 'consume', 'creditMissedBoard', 'issueConfirmCard',
      'redeemConfirmCard', 'adminGrant', 'adminRefund', 'eraseUser']) wrapSync(n, true);
    for (const n of ['snapshot', 'subscriptionScreen']) wrapSync(n, false, true);
    for (const n of ['mismatchQueue', 'reconciliationReport',
      'pendingPaymentScreen', 'billingAudit', 'exportFor']) wrapSync(n, false);
    wrapAsync('startCheckout');
    wrapAsync('pollPending');
  }
  return api;
}
