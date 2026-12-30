import assert from 'node:assert/strict';
import { test } from 'node:test';

import {
  TIERS,
  canPerform,
  checkBillingBeforeLlm,
  createChatQueue,
  enforceDelay,
  getTierPolicy,
  normalizeTier,
  supportDeadline,
  graceEndsAtMs,
  freezeDecision,
} from './index.js';

const T0 = 1_700_000_000_000;
const active = (tier, extra = {}) => ({ tier, status: 'active', ...extra });

function fakeClock(startMs = T0) {
  let current = startMs;
  return {
    now: () => current,
    advance: (ms) => {
      current += ms;
    },
    set: (ms) => {
      current = ms;
    },
  };
}

test('tier policy matches the decided ladder', () => {
  assert.equal(TIERS['free-trial'].chat.enabled, false);
  assert.equal(TIERS['free-trial'].chat.delayMs, null);
  assert.equal(TIERS.jjc.chat.delayMs, 60_000);
  assert.equal(TIERS['obong-owo'].chat.delayMs, 10_000);
  assert.equal(TIERS.odogwu.chat.delayMs, 0);

  for (const action of ['chat', 'analyse', 'convert', 'book']) {
    assert.equal(canPerform('free-trial', action), false, `free trial ${action}`);
    assert.equal(canPerform('obong-owo', action), true, `obong owo ${action}`);
    assert.equal(canPerform('odogwu', action), true, `odogwu ${action}`);
  }
  assert.equal(canPerform('jjc', 'chat'), true);
  assert.equal(canPerform('jjc', 'analyse'), true);
  assert.equal(canPerform('jjc', 'convert'), true);
  assert.equal(canPerform('jjc', 'book'), false);
});

test('policy table is frozen', () => {
  assert.throws(() => {
    TIERS.jjc.chat.delayMs = 0;
  }, TypeError);
});

test('normalizeTier accepts display names, case, separators, diacritics', () => {
  assert.equal(normalizeTier('Free Trial'), 'free-trial');
  assert.equal(normalizeTier('free_trial'), 'free-trial');
  assert.equal(normalizeTier('JJC'), 'jjc');
  assert.equal(normalizeTier('Ọbọñg Owo'), 'obong-owo');
  assert.equal(normalizeTier('obong-owo'), 'obong-owo');
  assert.equal(normalizeTier('Òdógwú'), 'odogwu');
  assert.equal(getTierPolicy('Odogwu').displayName, 'Òdógwú');
  assert.throws(() => normalizeTier('platinum'), RangeError);
  // Inherited Object property names are not tiers.
  assert.throws(() => normalizeTier('constructor'), RangeError);
  assert.throws(() => normalizeTier(''), TypeError);
  assert.throws(() => normalizeTier(null), TypeError);
  assert.throws(() => canPerform('jjc', 'teleport'), RangeError);
});

test('support windows are separate from chat delay', () => {
  const free = supportDeadline({ tier: 'free-trial', receivedAtMs: T0 });
  assert.equal(free.acknowledgementAtMs, null);
  assert.equal(free.responseByMs, null);

  const jjc = supportDeadline({ tier: 'jjc', receivedAtMs: T0 });
  assert.equal(jjc.acknowledgementAtMs, null); // website benefits govern: JJC no support
  assert.equal(jjc.responseByMs, null);

  const obong = supportDeadline({ tier: 'obong-owo', receivedAtMs: T0 });
  assert.equal(obong.acknowledgementAtMs, T0);
  assert.equal(obong.responseByMs, T0 + 4 * 60 * 60 * 1_000);

  const odogwu = supportDeadline({ tier: 'odogwu', receivedAtMs: T0 });
  assert.equal(odogwu.acknowledgementAtMs, T0);
  assert.equal(odogwu.responseByMs, T0);
});

test('enforceDelay: free trial chat is rejected, not delayed', () => {
  const decision = enforceDelay({
    tier: 'free-trial',
    enqueuedAtMs: T0,
    nowMs: T0 + 999_999,
  });
  assert.equal(decision.ready, false);
  assert.equal(decision.rejected, true);
  assert.equal(decision.reason, 'tier_no_chat');
  assert.equal(decision.releaseAtMs, null);
});

test('enforceDelay: exact delay boundaries per tier', () => {
  const jjcEarly = enforceDelay({ tier: 'jjc', enqueuedAtMs: T0, nowMs: T0 + 59_999 });
  assert.equal(jjcEarly.ready, false);
  assert.equal(jjcEarly.waitMs, 1);
  assert.equal(jjcEarly.releaseAtMs, T0 + 60_000);
  assert.equal(enforceDelay({ tier: 'jjc', enqueuedAtMs: T0, nowMs: T0 + 60_000 }).ready, true);

  assert.equal(
    enforceDelay({ tier: 'obong-owo', action: 'convert', enqueuedAtMs: T0, nowMs: T0 + 9_999 })
      .ready,
    false,
  );
  assert.equal(
    enforceDelay({ tier: 'obong-owo', action: 'book', enqueuedAtMs: T0, nowMs: T0 + 10_000 })
      .ready,
    true,
  );
  assert.equal(enforceDelay({ tier: 'odogwu', enqueuedAtMs: T0, nowMs: T0 }).ready, true);

  const jjcConvert = enforceDelay({
    tier: 'jjc',
    action: 'convert',
    enqueuedAtMs: T0,
    nowMs: T0 + 999_999,
  });
  assert.equal(jjcConvert.ready, true); // JJC 1 conversion/day taste, quota enforced by caller
});

test('billing stub fails closed and only passes an active subscription', () => {
  assert.deepEqual(
    { ...checkBillingBeforeLlm({ tier: 'free-trial', subscription: active('free-trial'), nowMs: T0 }) },
    {
      stage: 'billing-before-llm',
      stub: true,
      tier: 'free-trial',
      allowed: false,
      reason: 'no_chat_on_tier',
    },
  );
  assert.equal(checkBillingBeforeLlm({ tier: 'jjc', nowMs: T0 }).reason, 'billing_not_verified');
  assert.equal(
    checkBillingBeforeLlm({ tier: 'jjc', subscription: { status: 'past_due' }, nowMs: T0 }).reason,
    'subscription_not_active',
  );
  assert.equal(
    checkBillingBeforeLlm({ tier: 'jjc', subscription: active('odogwu'), nowMs: T0 }).reason,
    'subscription_tier_mismatch',
  );
  assert.equal(
    checkBillingBeforeLlm({
      tier: 'jjc',
      subscription: active('jjc', { expiresAtMs: T0 }),
      nowMs: T0,
    }).reason,
    'subscription_expired',
  );
  assert.equal(
    checkBillingBeforeLlm({
      tier: 'jjc',
      subscription: active('jjc', { expiresAtMs: 'not-a-date' }),
      nowMs: T0,
    }).reason,
    'billing_not_verified',
  );
  const ok = checkBillingBeforeLlm({
    tier: 'obong-owo',
    subscription: active('Ọbọñg Owo', { expiresAtMs: T0 + 1 }),
    nowMs: T0,
  });
  assert.equal(ok.allowed, true);
  assert.equal(ok.reason, 'active_subscription');
});

test('queue requires an injected clock', () => {
  assert.throws(() => createChatQueue(), TypeError);
  assert.throws(() => createChatQueue({ now: 42 }), TypeError);
});

test('queue holds JJC for 60s, Obong Owo for 10s, Odogwu instant', () => {
  const clock = fakeClock();
  const queue = createChatQueue({ now: clock.now });

  const jjc = queue.enqueue({ id: 'a', tier: 'jjc', subscription: active('jjc') });
  assert.equal(jjc.status, 'queued');
  assert.equal(jjc.waitMs, 60_000);
  assert.equal(jjc.releaseAtMs, T0 + 60_000);

  const obong = queue.enqueue({
    id: 'b',
    tier: 'obong-owo',
    action: 'convert',
    subscription: active('obong-owo'),
    payload: { code: 'ABC123' },
  });
  assert.equal(obong.status, 'queued');
  assert.equal(obong.waitMs, 10_000);

  const odogwu = queue.enqueue({ id: 'c', tier: 'odogwu', subscription: active('odogwu') });
  assert.equal(odogwu.status, 'ready');
  assert.equal(odogwu.waitMs, 0);

  assert.equal(queue.pendingCount(), 3);
  assert.deepEqual(
    queue.drainReady().map((entry) => entry.id),
    ['c'],
  );

  clock.advance(9_999);
  assert.deepEqual(queue.peekReady(), []);
  assert.equal(queue.timeUntilNextMs(), 1);
  assert.equal(queue.nextReleaseAtMs(), T0 + 10_000);

  clock.advance(1);
  const drained = queue.drainReady();
  assert.deepEqual(
    drained.map((entry) => entry.id),
    ['b'],
  );
  assert.deepEqual(drained[0].payload, { code: 'ABC123' });
  assert.deepEqual(queue.drainReady(), []); // drained entries are gone

  clock.advance(50_000);
  assert.deepEqual(
    queue.drainReady().map((entry) => entry.id),
    ['a'],
  );
  assert.equal(queue.pendingCount(), 0);
  assert.equal(queue.nextReleaseAtMs(), null);
  assert.equal(queue.timeUntilNextMs(), null);
});

test('queue rejects free trial, unentitled actions, and unverified billing', () => {
  const clock = fakeClock();
  const queue = createChatQueue({ now: clock.now });

  assert.equal(
    queue.enqueue({ id: 'f', tier: 'free-trial', subscription: active('free-trial') }).reason,
    'tier_no_chat',
  );
  assert.equal(
    queue.enqueue({ id: 'j', tier: 'jjc', action: 'book', subscription: active('jjc') }).reason,
    'capability_not_in_tier',
  );
  const unpaid = queue.enqueue({ id: 'u', tier: 'odogwu' });
  assert.equal(unpaid.status, 'rejected');
  assert.equal(unpaid.reason, 'billing_not_verified');
  assert.equal(queue.pendingCount(), 0);
});

test('queue orders by release time, then arrival; duplicate ids rejected', () => {
  const clock = fakeClock();
  const queue = createChatQueue({ now: clock.now });

  queue.enqueue({ id: 'jjc-1', tier: 'jjc', subscription: active('jjc') });
  queue.enqueue({ id: 'obong-1', tier: 'obong-owo', subscription: active('obong-owo') });
  queue.enqueue({ id: 'obong-2', tier: 'obong-owo', subscription: active('obong-owo') });
  assert.deepEqual(
    queue.pending().map((entry) => entry.id),
    ['obong-1', 'obong-2', 'jjc-1'],
  );

  const dup = queue.enqueue({ id: 'obong-1', tier: 'obong-owo', subscription: active('obong-owo') });
  assert.equal(dup.status, 'rejected');
  assert.equal(dup.reason, 'duplicate_id');
  assert.equal(queue.pendingCount(), 3);
});

test('auto ids are deterministic and a backwards clock never releases early', () => {
  const clock = fakeClock();
  const queue = createChatQueue({ now: clock.now });

  const first = queue.enqueue({ tier: 'jjc', subscription: active('jjc') });
  assert.equal(first.id, 'chat-1');

  clock.set(T0 - 3_600_000); // clock steps back an hour
  assert.deepEqual(queue.drainReady(), []);
  const second = queue.enqueue({ tier: 'odogwu', subscription: active('odogwu') });
  assert.equal(second.id, 'chat-2');
  assert.equal(second.enqueuedAtMs, T0); // clamped to last seen time

  clock.set(T0 + 60_000);
  assert.deepEqual(
    queue.drainReady().map((entry) => entry.id),
    ['chat-2', 'chat-1'],
  );
});

test('injected billing checker replaces the stub', () => {
  const clock = fakeClock();
  const queue = createChatQueue({
    now: clock.now,
    checkBilling: () => ({ allowed: false, reason: 'card_declined' }),
  });
  const result = queue.enqueue({ id: 'x', tier: 'odogwu', subscription: active('odogwu') });
  assert.equal(result.status, 'rejected');
  assert.equal(result.reason, 'card_declined');
  assert.equal(queue.pendingCount(), 0);
});

test('website Premium benefits: grace, freeze, merch, ads, Team Special', () => {
  assert.deepEqual(TIERS.odogwu.benefits, {graceDays:2,freezeMaxDays:30,freeMerch:true,adsRemoved:true,teamSpecial:true}); // rule-map: D35 effect=quota
  for (const id of ['free-trial','jjc','obong-owo']) assert.equal(TIERS[id].benefits.teamSpecial, false);
  assert.equal(graceEndsAtMs({tier:'odogwu',expiresAtMs:T0}), T0 + 2*86400e3);
  assert.equal(graceEndsAtMs({tier:'jjc',expiresAtMs:T0}), T0);
  assert.equal(freezeDecision({tier:'odogwu',requestedDays:30}).allowed, true);
  assert.equal(freezeDecision({tier:'odogwu',requestedDays:31}).allowed, false);
  assert.equal(freezeDecision({tier:'obong-owo',requestedDays:1}).allowed, false);
  // Grace honoured by billing gate: expired 1 day ago still allowed on Premium.
  assert.equal(checkBillingBeforeLlm({tier:'odogwu',subscription:active('odogwu',{expiresAtMs:T0-86400e3}),nowMs:T0}).allowed, true);
  assert.equal(checkBillingBeforeLlm({tier:'odogwu',subscription:active('odogwu',{expiresAtMs:T0-3*86400e3}),nowMs:T0}).allowed, false);
});
