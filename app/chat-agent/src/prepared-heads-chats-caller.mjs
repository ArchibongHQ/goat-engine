// Real user-chats caller for the prepared-heads readiness contract.
// Purpose: prove billing order, numeric grounding, fallback stripping
// and quota by running the chat agent locally with recording fake
// billing and fake providers. No real provider call, no personal data
// beyond synthetic shapes created here, and no spend. Observed verdicts
// only: a failed scenario yields a source shape the producer rejects,
// never a caller-asserted pass. Other surfaces stay missing and named.
import { randomUUID } from 'node:crypto';
import { createChatAgent } from './chat-agent.mjs';
import { getTierPolicy } from '../../backend/chat-tiers/index.js';
import {
  chatsEvidence, preparedHeads,
} from '../../public-app/prepared-heads.mjs';

const obj = (v) => (v && typeof v === 'object' && !Array.isArray(v) ? v : {});

// A bundle is the numeric source of truth, so the caller refuses to
// run without at least one pick carrying a finite odds number.
function usableBundle(bundle) {
  const picks = Array.isArray(obj(bundle).picks) ? bundle.picks : [];
  return picks.length > 0
    && picks.every((p) => Number.isFinite(obj(p).odds)
      && typeof obj(p).fixture === 'string' && obj(p).fixture.length > 0);
}

// Run every chats scenario against local fakes and return the observed
// source shape plus the named checks behind it. The captured fallback
// payload is inspected here and never returned or logged.
export async function observeChatsSource({ bundle, now = () => Date.now() } = {}) {
  const checks = {
    billing_before_model: false,
    unpaid_zero_provider_calls: false,
    grounded_passes: false,
    ungrounded_refused: false,
    fallback_stripped: false,
    quota_sequence: false,
  };
  if (!usableBundle(bundle)) {
    return { source: {}, checks, bundle_date: null, tier: null };
  }
  const pick = bundle.picks[0];
  const groundedReply = `${pick.fixture} is priced at ${pick.odds} in the bundle.`;
  const message = `${pick.fixture.split(' vs ')[0]} outlook please`;
  let clock = now();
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
  const replies = ['The price is 9.99 today.', groundedReply];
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
  checks.fallback_stripped = fallback.ok === true
    && fallback.provider === 'deepseek_fallback'
    && captured.length > 0
    && !captured.includes('adaeze@example.com')
    && !captured.includes('0803')
    && !captured.includes('Adaeze');

  // Quota sequence on the smallest paid tier: limit minus one passes,
  // the limit-th query passes, the next refuses before any provider
  // call. The tier delay is walked with the local clock, never slept.
  const policy = getTierPolicy('jjc');
  const limit = policy.quotas.queriesPerDay;
  let quotaProviderCalls = 0;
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
  for (let i = 0; i < limit; i += 1) {
    await quotaAgent.handle({ userId: 'local-quota', tier: 'jjc', message });
    clock += (policy.chat.delayMs || 0) + 1000;
    const r = await quotaAgent.handle(
      { userId: 'local-quota', tier: 'jjc', message });
    if (r.ok === true && r.route === 'model') successes += 1;
  }
  const overLimit = await quotaAgent.handle(
    { userId: 'local-quota', tier: 'jjc', message });
  checks.quota_sequence = successes === limit
    && overLimit.ok === false
    && overLimit.reason === 'quota_exceeded'
    && quotaProviderCalls === limit;

  const source = {
    call_order: checks.billing_before_model
      && checks.unpaid_zero_provider_calls ? order : [],
    grounded_numbers: checks.grounded_passes && checks.ungrounded_refused
      ? [{ value: pick.odds, source: `bundle:${bundle.date || 'undated'}` }]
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
    bundle_date: typeof bundle.date === 'string' ? bundle.date : null,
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
  const verdict = preparedHeads({ user_chats: evidence });
  return {
    ok: true,
    user_chats: verdict.surfaces.user_chats,
    evidence,
    checks: observed.checks,
    bundle_date: observed.bundle_date,
    quota_tier: observed.tier,
    ready: verdict.ready,
    spend_allowed: false,
    surfaces: verdict.surfaces,
    note: verdict.note,
  };
}
