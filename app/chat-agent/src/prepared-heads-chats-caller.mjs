// Real user-chats caller for the prepared-heads readiness contract.
// Purpose: prove billing order, numeric grounding, fallback stripping
// and quota by running the chat agent locally with recording fake
// billing and fake providers. No real provider call, no personal data
// beyond synthetic shapes created here, and no spend. Observed verdicts
// only: a failed scenario yields a source shape the producer rejects, // rule-map: D36 effect=gate
// never a caller-asserted pass. Other surfaces stay missing and named.
import { randomUUID } from 'node:crypto';
import { createChatAgent } from './chat-agent.mjs';
import { getTierPolicy } from '../../backend/chat-tiers/index.js';
import {
  chatsEvidence, preparedHeadsFromSources,
} from '../../public-app/prepared-heads.mjs';

const obj = (v) => (v && typeof v === 'object' && !Array.isArray(v) ? v : {});

// A bundle is the numeric source of truth, so the caller refuses to
// run without at least one pick carrying a finite odds number.
function usableBundle(bundle) {
  const picks = Array.isArray(obj(bundle).picks) ? bundle.picks : [];
  return picks.length > 0
    && picks.every((p) => Number.isFinite(obj(p).odds)
      && typeof obj(p).fixture === 'string' && obj(p).fixture.length > 0); // rule-map: D36 effect=cap
}

const BUNDLE_DATE = /^\d{4}-\d{2}-\d{2}$/;

// Bundle binding: the numeric source must be the real loaded bundle
// for today in Nigerian time, identified by generation and source,
// and must match the binding the closeout caller expected. A stale,
// hand-made or unbound bundle fails closed before any scenario runs.
function bundleBinding(bundle, expected, nowMs) {
  const b = obj(bundle);
  const e = obj(expected);
  const generationId = b.generation_id ?? b.generationId;
  const sourceId = b.source_id ?? b.sourceId;
  const today = new Intl.DateTimeFormat('en-CA', {
    timeZone: 'Africa/Lagos', year: 'numeric', month: '2-digit',
    day: '2-digit',
  }).format(new Date(nowMs));
  const binding = {
    bundle_date: typeof b.date === 'string' ? b.date : null,
    generation_id: nonEmpty(generationId) ? generationId : null,
    source_id: nonEmpty(sourceId) ? sourceId : null,
    expected_date: today,
    bound: false,
    reason: null,
  };
  if (!BUNDLE_DATE.test(binding.bundle_date || '')) {
    binding.reason = 'bundle_date_missing_or_invalid';
  } else if (binding.bundle_date !== today) {
    binding.reason = 'bundle_date_stale';
  } else if (!binding.generation_id) {
    binding.reason = 'bundle_generation_missing';
  } else if (!binding.source_id) {
    binding.reason = 'bundle_source_missing';
  } else if (e.bundle_date !== binding.bundle_date
    || e.generation_id !== binding.generation_id
    || e.source_id !== binding.source_id) {
    binding.reason = 'bundle_binding_mismatch';
  } else {
    binding.bound = true;
  }
  return binding;
}
const nonEmpty = (v) => typeof v === 'string' && v.trim().length > 0; // rule-map: D36 effect=cap

// Run every chats scenario against local fakes and return the observed
// source shape plus the named checks behind it. The captured fallback
// payload is inspected here and never returned or logged.
export async function observeChatsSource({
  bundle, expected_bundle: expectedBundle, now = () => Date.now(),
} = {}) {
  const checks = {
    billing_before_model: false,
    unpaid_zero_provider_calls: false,
    grounded_passes: false,
    ungrounded_refused: false,
    fallback_stripped: false,
    quota_sequence: false,
  };
  const binding = bundleBinding(bundle, expectedBundle, now());
  if (!usableBundle(bundle) || !binding.bound) {
    return {
      source: {}, checks, bundle_date: binding.bundle_date,
      bundle_binding: binding, tier: null,
    };
  }
  const pick = bundle.picks[0];
  const groundedReply = `${pick.fixture} is priced at ${pick.odds} in the bundle.`;
  const message = `${pick.fixture.split(' vs ')[0]} outlook please`;
  // Anchor the scenario clock to midday Nigerian time on the
  // bound bundle date. The quota sequence walks the tier delay
  // (61 seconds a step, ten steps) on this clock; starting from
  // the real time late at night crosses Lagos midnight, the
  // daily quota resets mid-sequence, and the over-limit query
  // succeeds, failing readiness for a reason that is only the
  // time of day the check ran.
  const midday = Date.parse(`${binding.bundle_date}T12:00:00+01:00`);
  let clock = Number.isFinite(midday) ? midday : now();
  const tick = () => clock;
  const localSecret = randomUUID();

  // Billing order and unpaid refusal, observed from recording fakes.
  const order = [];
  let providerCalls = 0;
  const paidAgent = createChatAgent({
    billing: { check: async () => { order.push('billing'); return { ok: true }; } },
    bundle, now: tick, secret: localSecret,
    providers: {
      gemini: async () => {
        order.push('model'); providerCalls += 1;
        return { ok: true, text: groundedReply };
      },
    },
  });
  const paid = await paidAgent.handle(
    { userId: 'local-paid', tier: 'odogwu', message });
  checks.billing_before_model = paid.ok === true
    && order.indexOf('billing') >= 0
    && order.indexOf('model') > order.indexOf('billing');

  let unpaidProviderCalls = 0;
  const unpaidAgent = createChatAgent({
    billing: { check: async () => ({ ok: false, reason: 'unpaid' }) },
    bundle, now: tick, secret: localSecret,
    providers: {
      gemini: async () => { unpaidProviderCalls += 1; return { ok: true, text: groundedReply }; },
      deepseek: async () => { unpaidProviderCalls += 1; return { ok: true, text: groundedReply }; },
    },
  });
  const unpaid = await unpaidAgent.handle(
    { userId: 'local-unpaid', tier: 'odogwu', message });
  checks.unpaid_zero_provider_calls = unpaid.ok === false
    && unpaid.reason === 'unpaid' && unpaidProviderCalls === 0;

  // Grounding verdicts: an invented number refuses, a bundle number
  // passes. Both verdicts must be observed, not assumed.
  const bundleNumbers = new Set(bundle.picks.flatMap((p) => [
    p.odds, p.probability, p.ev,
  ].filter(Number.isFinite)));
  let invented = 9.99;
  while (bundleNumbers.has(invented)) invented += 0.01;
  const replies = [`The price is ${invented.toFixed(2)} today.`, groundedReply];
  const groundingAgent = createChatAgent({
    billing: { check: async () => ({ ok: true }) },
    bundle, now: tick, secret: localSecret,
    providers: { gemini: async () => ({ ok: true, text: replies.shift() }) },
  });
  const ungrounded = await groundingAgent.handle(
    { userId: 'local-ungrounded', tier: 'odogwu', message });
  const grounded = await groundingAgent.handle(
    { userId: 'local-grounded', tier: 'odogwu', message });
  checks.ungrounded_refused = ungrounded.ok === false
    && ungrounded.reason === 'ungrounded_numbers';
  checks.grounded_passes = grounded.ok === true && grounded.route === 'model';

  // Fallback stripping: primary fake fails, fallback fake captures the
  // exact payload. Synthetic email, phone and name shapes must be
  // absent from what the fallback received.
  let captured = '';
  const fallbackAgent = createChatAgent({
    billing: { check: async () => ({ ok: true }) },
    bundle, now: tick, secret: localSecret,
    providers: {
      gemini: async () => { throw new Error('local_primary_down'); },
      deepseek: async ({ message: payload }) => {
        captured = String(payload);
        return { ok: true, text: groundedReply };
      },
    },
  });
  const fallback = await fallbackAgent.handle({
    userId: 'local-fallback', tier: 'odogwu',
    message: `Adaeze Obi here, ${message}, email adaeze@example.com `
      + 'phone 0803 123 4567',
  });
  const capturedLower = captured.toLowerCase();
  const syntheticShapes = [
    'adaeze obi', 'adaeze', 'obi', 'adaeze@example.com', 'adaeze@',
    'example.com', '0803 123 4567', '08031234567', '0803', '123',
    '4567',
  ];
  checks.fallback_stripped = fallback.ok === true
    && fallback.provider === 'deepseek_fallback'
    && captured.length > 0
    && syntheticShapes.every((shape) => !capturedLower.includes(shape));

  // Quota sequence on the smallest paid tier: limit minus one passes,
  // the limit-th query passes, the next refuses before any provider // rule-map: D36 effect=gate
  // call. The tier delay is walked with the local clock, never slept.
  const policy = getTierPolicy('jjc');
  const limit = policy.quotas.queriesPerDay; // rule-map: D36 effect=gate
  let quotaProviderCalls = 0; // rule-map: D36 effect=gate
  const quotaAgent = createChatAgent({
    billing: { check: async () => ({ ok: true }) },
    bundle, now: tick, secret: localSecret,
    providers: {
      gemini: async () => {
        quotaProviderCalls += 1;
        return { ok: true, text: groundedReply };
      },
    },
  });
  let successes = 0;
  for (let i = 0; i < limit; i += 1) { // rule-map: D36 effect=gate
    await quotaAgent.handle({ userId: 'local-quota', tier: 'jjc', message }); // rule-map: D36 effect=gate
    clock += (policy.chat.delayMs || 0) + 1000;
    const r = await quotaAgent.handle(
      { userId: 'local-quota', tier: 'jjc', message }); // rule-map: D36 effect=gate
    if (r.ok === true && r.route === 'model') successes += 1;
  }
  const overLimit = await quotaAgent.handle(
    { userId: 'local-quota', tier: 'jjc', message }); // rule-map: D36 effect=gate
  checks.quota_sequence = successes === limit // rule-map: D36 effect=gate
    && overLimit.ok === false
    && overLimit.reason === 'quota_exceeded' // rule-map: D36 effect=gate
    && quotaProviderCalls === limit; // rule-map: D36 effect=gate

  const source = {
    call_order: checks.billing_before_model
      && checks.unpaid_zero_provider_calls ? order : [],
    grounded_numbers: checks.grounded_passes && checks.ungrounded_refused
      ? [{ value: pick.odds, source: `bundle:${binding.bundle_date}:${binding.generation_id}:${binding.source_id}` }]
      : [],
    personal_data: {
      stripped: checks.fallback_stripped,
      fallback_used: fallback.provider === 'deepseek_fallback',
    },
    quota: {
      limit,
      used: checks.quota_sequence ? successes : limit + 1,
    },
  };
  return {
    source, checks,
    bundle_date: binding.bundle_date,
    bundle_binding: binding,
    tier: policy.id,
  };
}

// Judge the user-chats surface from observed local runs. The full
// prepared-heads verdict is returned so missing admin, frontend,
// backend and dashboard proof stays named; spend is never allowed
// from this caller alone.
export async function chatsPreparedHeads(options = {}) {
  const observed = await observeChatsSource(options);
  const evidence = chatsEvidence(observed.source);
  const verdict = preparedHeadsFromSources({ user_chats: observed.source });
  return {
    ok: true,
    user_chats: verdict.surfaces.user_chats,
    evidence,
    checks: observed.checks,
    bundle_date: observed.bundle_date,
    bundle_binding: observed.bundle_binding,
    quota_tier: observed.tier,
    ready: verdict.ready,
    spend_allowed: false,
    surfaces: verdict.surfaces,
    note: verdict.note,
  };
}
