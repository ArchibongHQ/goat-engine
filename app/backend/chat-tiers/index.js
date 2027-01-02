// Chat tier policy and delay enforcement.
//
// Pure, deterministic ESM: no I/O, no timers, no network, no LLM call.
// Time only enters through an injected clock (`now`) or explicit
// millisecond timestamps, so every decision is reproducible in tests.
//
// This TIERS table is the one governing quota table for every public quota
// statement. Web copy, the dashboard table and tests read or agree with it
// tier for tier; no number changes without Peter exact words at the slot.
//
// Policy (15 Dec 2026):
//   Free Trial  no chat, next day 3 odds code once, visible 24 hours
//   JJC         chat after a 60 second delay, no support (website benefits govern, Peter 30 Dec 2026)
//   Obong Owo   analyse / convert / book, 10 second chat delay,
//               support within 4 hours
//   Odogwu      analyse / convert / book, instant chat, instant support
//
// Support windows are separate from chat delay. Paid tiers get an
// instant acknowledgement; the response window is the human reply target.

const SECOND_MS = 1_000;
const HOUR_MS = 60 * 60 * SECOND_MS;

export const ACTIONS = Object.freeze(['chat', 'analyse', 'convert', 'book']);

function freezePolicy(policy) {
  Object.freeze(policy.chat);
  Object.freeze(policy.capabilities);
  Object.freeze(policy.support); Object.freeze(policy.quotas); Object.freeze(policy.benefits);
  return Object.freeze(policy);
}

export const TIERS = Object.freeze({
  'free-trial': freezePolicy({
    id: 'free-trial',
    displayName: 'Free Trial',
    chat: { enabled: false, delayMs: null },
    capabilities: { chat: false, analyse: false, convert: false, book: false },
    support: { acknowledgementMs: null, responseWindowMs: null }, quotas:{queriesPerDay:0,conversionsPerDay:0}, benefits:{graceDays:0,freezeMaxDays:0,freeMerch:false,adsRemoved:false,teamSpecial:false}, // rule-map: D35 effect=quota
  }),
  jjc: freezePolicy({
    id: 'jjc',
    displayName: 'JJC',
    chat: { enabled: true, delayMs: 60 * SECOND_MS },
    // Chat and analyse are allowed, convert is allowed once a day, and
    // book is reserved for the tiers above. Change this one line if the
    // ladder is ever re-cut, the queue reads only this table.
    capabilities: { chat: true, analyse: true, convert: true, book: false }, quotas:{queriesPerDay:10,conversionsPerDay:1},
    support: { acknowledgementMs: null, responseWindowMs: null }, benefits:{graceDays:0,freezeMaxDays:0,freeMerch:false,adsRemoved:false,teamSpecial:false}, // rule-map: D35 effect=quota
  }),
  'obong-owo': freezePolicy({
    id: 'obong-owo',
    displayName: 'Ọbọñg Owo',
    chat: { enabled: true, delayMs: 10 * SECOND_MS },
    capabilities: { chat: true, analyse: true, convert: true, book: true },
    support: { acknowledgementMs: 0, responseWindowMs: 4 * HOUR_MS }, quotas:{queriesPerDay:50,conversionsPerDay:10}, benefits:{graceDays:0,freezeMaxDays:0,freeMerch:false,adsRemoved:false,teamSpecial:false}, // rule-map: D35 effect=quota
  }),
  odogwu: freezePolicy({
    id: 'odogwu',
    displayName: 'Òdógwú',
    chat: { enabled: true, delayMs: 0 },
    capabilities: { chat: true, analyse: true, convert: true, book: true },
    support: { acknowledgementMs: 0, responseWindowMs: 0 }, quotas:{queriesPerDay:200,conversionsPerDay:50}, benefits:{graceDays:2,freezeMaxDays:30,freeMerch:true,adsRemoved:true,teamSpecial:true}, // rule-map: D35 effect=quota
  }),
});

// Accept the spellings callers actually send: case, spaces, underscores,
// hyphens and diacritics are all ignored ("Ọbọñg Owo", "obong_owo",
// "OBONG-OWO" are the same tier).
const TIER_ALIASES = Object.freeze({
  freetrial: 'free-trial',
  free: 'free-trial',
  trial: 'free-trial',
  jjc: 'jjc',
  obongowo: 'obong-owo',
  odogwu: 'odogwu',
});

export function normalizeTier(tier) {
  if (typeof tier !== 'string' || tier.trim() === '') {
    throw new TypeError('tier must be a non-empty string');
  }
  const key = tier
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .replace(/[^a-z0-9]/g, '');
  // Own-property lookup only: a plain object lookup would resolve
  // inherited names such as "constructor" through the prototype
  // chain and return a function instead of refusing the tier.
  const id = Object.hasOwn(TIER_ALIASES, key) ? TIER_ALIASES[key] : undefined;
  if (!id) {
    throw new RangeError(`unknown tier: ${tier}`);
  }
  return id;
}

export function getTierPolicy(tier) {
  return TIERS[normalizeTier(tier)];
}

function normalizeAction(action) {
  if (typeof action !== 'string' || !ACTIONS.includes(action)) {
    throw new RangeError(`unknown action: ${action} (expected one of ${ACTIONS.join(', ')})`);
  }
  return action;
}

export function canPerform(tier, action) {
  return getTierPolicy(tier).capabilities[normalizeAction(action)];
}

function requireFiniteMs(value, name) {
  if (typeof value !== 'number' || !Number.isFinite(value)) {
    throw new TypeError(`${name} must be a finite number of milliseconds`);
  }
  return value;
}

// Pure delay decision for one request. `ready` is true only when the
// tier allows the action and the full delay has elapsed.
export function enforceDelay({ tier, action = 'chat', enqueuedAtMs, nowMs } = {}) {
  const policy = getTierPolicy(tier);
  const act = normalizeAction(action);
  requireFiniteMs(enqueuedAtMs, 'enqueuedAtMs');
  requireFiniteMs(nowMs, 'nowMs');

  if (!policy.capabilities[act]) {
    return Object.freeze({
      tier: policy.id,
      action: act,
      ready: false,
      rejected: true,
      reason: act === 'chat' ? 'tier_no_chat' : 'capability_not_in_tier',
      delayMs: policy.chat.delayMs,
      enqueuedAtMs,
      releaseAtMs: null,
      waitMs: null,
    });
  }

  const releaseAtMs = enqueuedAtMs + policy.chat.delayMs;
  const waitMs = Math.max(0, releaseAtMs - nowMs);
  return Object.freeze({
    tier: policy.id,
    action: act,
    ready: waitMs === 0,
    rejected: false,
    reason: waitMs === 0 ? 'delay_elapsed' : 'delay_pending',
    delayMs: policy.chat.delayMs,
    enqueuedAtMs,
    releaseAtMs,
    waitMs,
  });
}

// Support deadlines for a message received at `receivedAtMs`.
// Null fields mean the tier has no support window at all.
export function supportDeadline({ tier, receivedAtMs } = {}) {
  const policy = getTierPolicy(tier);
  requireFiniteMs(receivedAtMs, 'receivedAtMs');
  const { acknowledgementMs, responseWindowMs } = policy.support;
  return Object.freeze({
    tier: policy.id,
    receivedAtMs,
    acknowledgementMs,
    responseWindowMs,
    acknowledgementAtMs: acknowledgementMs === null ? null : receivedAtMs + acknowledgementMs,
    responseByMs: responseWindowMs === null ? null : receivedAtMs + responseWindowMs,
  });
}

// Premium benefit windows (website benefits govern). Grace extends access
// after expiry; freeze pauses the clock up to the tier maximum. Pure maths:
// callers persist the result, this module never writes entitlement state.
export function graceEndsAtMs({ tier, expiresAtMs } = {}) {
  const policy = getTierPolicy(tier); requireFiniteMs(expiresAtMs, 'expiresAtMs');
  return expiresAtMs + policy.benefits.graceDays * 24 * HOUR_MS;
}
export function freezeDecision({ tier, requestedDays } = {}) {
  const policy = getTierPolicy(tier);
  if (!Number.isInteger(requestedDays) || requestedDays < 1) return Object.freeze({allowed:false,reason:'freeze_days_invalid',maxDays:policy.benefits.freezeMaxDays});
  if (requestedDays > policy.benefits.freezeMaxDays) return Object.freeze({allowed:false,reason:'freeze_not_in_tier_or_over_max',maxDays:policy.benefits.freezeMaxDays});
  return Object.freeze({allowed:true,reason:'freeze_within_tier_max',days:requestedDays,maxDays:policy.benefits.freezeMaxDays});
}

// Billing-before-LLM check (STUB).
//
// This is the gate that must pass before any LLM call is made. It is a
// deterministic stand-in: it reads only the subscription snapshot the
// caller passes in and never talks to a payment provider or a model.
// Replace the body with the real billing lookup when payments wire up,
// keeping the same return shape. Fail closed on anything unverified.
export function checkBillingBeforeLlm({ tier, subscription = null, nowMs } = {}) {
  const policy = getTierPolicy(tier);
  requireFiniteMs(nowMs, 'nowMs');
  const base = { stage: 'billing-before-llm', stub: true, tier: policy.id };

  if (!policy.chat.enabled) {
    return Object.freeze({ ...base, allowed: false, reason: 'no_chat_on_tier' });
  }
  if (!subscription || typeof subscription !== 'object') {
    return Object.freeze({ ...base, allowed: false, reason: 'billing_not_verified' });
  }
  if (subscription.tier !== undefined) {
    let subTier;
    try {
      subTier = normalizeTier(subscription.tier);
    } catch {
      return Object.freeze({ ...base, allowed: false, reason: 'billing_not_verified' });
    }
    if (subTier !== policy.id) {
      return Object.freeze({ ...base, allowed: false, reason: 'subscription_tier_mismatch' });
    }
  }
  if (subscription.status !== 'active') {
    return Object.freeze({ ...base, allowed: false, reason: 'subscription_not_active' });
  }
  if (subscription.expiresAtMs !== undefined && subscription.expiresAtMs !== null) {
    const expiresAtMs =
      typeof subscription.expiresAtMs === 'string'
        ? Date.parse(subscription.expiresAtMs)
        : subscription.expiresAtMs;
    if (typeof expiresAtMs !== 'number' || !Number.isFinite(expiresAtMs)) {
      return Object.freeze({ ...base, allowed: false, reason: 'billing_not_verified' });
    }
    if (graceEndsAtMs({ tier: policy.id, expiresAtMs }) <= nowMs) {
      return Object.freeze({ ...base, allowed: false, reason: 'subscription_expired' });
    }
  }
  return Object.freeze({ ...base, allowed: true, reason: 'active_subscription' });
}

// In-memory FIFO queue with per-tier release times.
//
// `now` is required and injected: pass `() => Date.now()` in production
// wiring, a fake clock in tests. Nothing here sleeps or sets a timer;
// the caller polls `drainReady()` (or schedules on `nextReleaseAtMs()`).
//
// Billing is checked at enqueue time, before the request can ever reach
// an LLM. Inject `checkBilling` to swap the stub for the real lookup;
// it must be synchronous and return `{ allowed, reason }`.
export function createChatQueue({ now, checkBilling = checkBillingBeforeLlm } = {}) {
  if (typeof now !== 'function') {
    throw new TypeError('createChatQueue requires an injected clock: { now: () => ms }');
  }
  if (typeof checkBilling !== 'function') {
    throw new TypeError('checkBilling must be a function');
  }

  const pending = []; // sorted by (releaseAtMs, seq)
  let seq = 0;
  let lastSeenMs = -Infinity;

  function tick() {
    const value = requireFiniteMs(now(), 'now()');
    // A clock that steps backwards must never release a request early.
    lastSeenMs = Math.max(lastSeenMs, value);
    return lastSeenMs;
  }

  function snapshot(entry) {
    return Object.freeze({ ...entry });
  }

  return Object.freeze({
    enqueue({ id, tier, action = 'chat', subscription = null, payload = null } = {}) {
      const policy = getTierPolicy(tier);
      const act = normalizeAction(action);
      const enqueuedAtMs = tick();
      const requestId = id === undefined ? `chat-${seq + 1}` : id;
      if (typeof requestId !== 'string' || requestId === '') {
        throw new TypeError('id must be a non-empty string when provided');
      }

      if (pending.some((entry) => entry.id === requestId)) {
        return Object.freeze({
          status: 'rejected',
          reason: 'duplicate_id',
          id: requestId,
          tier: policy.id,
          action: act,
          enqueuedAtMs,
          releaseAtMs: null,
          waitMs: null,
        });
      }

      if (!policy.capabilities[act]) {
        return Object.freeze({
          status: 'rejected',
          reason: act === 'chat' ? 'tier_no_chat' : 'capability_not_in_tier',
          id: requestId,
          tier: policy.id,
          action: act,
          enqueuedAtMs,
          releaseAtMs: null,
          waitMs: null,
        });
      }

      const billing = checkBilling({ tier: policy.id, subscription, nowMs: enqueuedAtMs });
      if (!billing || billing.allowed !== true) {
        return Object.freeze({
          status: 'rejected',
          reason: billing?.reason ?? 'billing_not_verified',
          billing: billing ?? null,
          id: requestId,
          tier: policy.id,
          action: act,
          enqueuedAtMs,
          releaseAtMs: null,
          waitMs: null,
        });
      }

      seq += 1;
      const releaseAtMs = enqueuedAtMs + policy.chat.delayMs;
      const entry = {
        id: requestId,
        tier: policy.id,
        action: act,
        payload,
        seq,
        enqueuedAtMs,
        releaseAtMs,
        delayMs: policy.chat.delayMs,
      };
      pending.push(entry);
      pending.sort((a, b) => a.releaseAtMs - b.releaseAtMs || a.seq - b.seq);

      return Object.freeze({
        status: releaseAtMs <= enqueuedAtMs ? 'ready' : 'queued',
        reason: releaseAtMs <= enqueuedAtMs ? 'delay_elapsed' : 'delay_pending',
        billing,
        id: requestId,
        tier: policy.id,
        action: act,
        enqueuedAtMs,
        releaseAtMs,
        waitMs: Math.max(0, releaseAtMs - enqueuedAtMs),
      });
    },

    // Entries whose delay has fully elapsed, in release order.
    // Does not remove them.
    peekReady() {
      const nowMs = tick();
      return pending.filter((entry) => entry.releaseAtMs <= nowMs).map(snapshot);
    },

    // Same as peekReady, but removes the returned entries. This is the
    // point where a caller may hand a request to the LLM: billing was
    // verified at enqueue and the tier delay has elapsed.
    drainReady() {
      const nowMs = tick();
      const ready = [];
      while (pending.length > 0 && pending[0].releaseAtMs <= nowMs) {
        ready.push(snapshot(pending.shift()));
      }
      return ready;
    },

    pending() {
      return pending.map(snapshot);
    },

    pendingCount() {
      return pending.length;
    },

    nextReleaseAtMs() {
      return pending.length === 0 ? null : pending[0].releaseAtMs;
    },

    timeUntilNextMs() {
      if (pending.length === 0) return null;
      return Math.max(0, pending[0].releaseAtMs - tick());
    },
  });
}
