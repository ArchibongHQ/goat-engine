// Q19 Free Trial conversion preview + Q32 lifecycle reminders.
// Local only, $0: no network, no live bookmaker, no real send.
// Shapes reused by interface, not by importing other slices:
// - entitlement: { userId, tier, activatedAt, expiresAt } (payments shape)
// - leg in: { fixtureId, market, selection }; leg out adds
//   { ok, targetMarket, flags } (conversion shape), code always null
// - quotaLedger: { balance(userId) } read-only here; preview never charges
// - outbox: array the mock dispatch appends payloads to

import { randomUUID } from 'node:crypto';

const DAY = 24 * 3600e3;
const CHANNELS = ['email', 'whatsapp', 'push'];

export function createTrialPreview({ previewLeg, quotaLedger } = {}) {
  if (typeof previewLeg !== 'function') throw new Error('previewLeg interface required');
  const pendingTokens = new Map(); // userId -> token (step 1 done, step 2 pending)
  const optedIn = new Set();
  const usedTrials = new Map(); // trialKey -> { idempotencyKey, result }
  const refused = (status) => ({ status, code: null, quotaCharged: 0, legs: [] });

  return {
    // Double opt-in step 1: user asks; step 2: user confirms with token.
    requestOptIn(userId) {
      const token = randomUUID();
      pendingTokens.set(userId, token);
      return { status: 'opt-in-pending', token };
    },
    confirmOptIn(userId, token) {
      if (!pendingTokens.has(userId) || pendingTokens.get(userId) !== token) {
        return { status: 'opt-in-token-mismatch' };
      }
      pendingTokens.delete(userId);
      optedIn.add(userId);
      return { status: 'opted-in' };
    },
    async preview({ entitlement, legs, idempotencyKey, now = new Date() } = {}) {
      const { userId, tier, activatedAt, expiresAt } = entitlement ?? {};
      if (!userId || !idempotencyKey) throw new Error('entitlement.userId and idempotencyKey required');
      if (!Array.isArray(legs) || legs.length === 0) throw new Error('at least one leg required');
      if (tier !== 'free_trial') return refused('not-free-trial');
      if (!optedIn.has(userId)) return refused('opt-in-required');
      const at = new Date(now).getTime();
      if (!(at < new Date(expiresAt).getTime())) return refused('trial-expired');
      if (at < new Date(activatedAt).getTime()) return refused('trial-not-started');

      const trialKey = `${userId}:${activatedAt}`;
      const prior = usedTrials.get(trialKey);
      if (prior) {
        return prior.idempotencyKey === idempotencyKey ? prior.result : refused('preview-already-used');
      }
      const before = quotaLedger?.balance(userId);
      const out = [];
      for (const leg of legs) {
        const r = await previewLeg({ fixtureId: leg.fixtureId, market: leg.market, selection: leg.selection });
        // Pick fields explicitly: a code from the preview interface never leaks.
        out.push({ ...leg, ok: !!r.ok, targetMarket: r.targetMarket ?? null, flags: r.flags ?? [] });
      }
      if (quotaLedger && quotaLedger.balance(userId) !== before) throw new Error('preview must not charge quota');
      const result = { status: 'preview', code: null, quotaCharged: 0, legs: out, flags: ['preview-only', 'odds-may-differ'] };
      usedTrials.set(trialKey, { idempotencyKey, result });
      return result;
    },
  };
}

export function createLifecycleReminders({ outbox } = {}) {
  if (!Array.isArray(outbox)) throw new Error('mock outbox array required');
  const reminders = new Map(); // id -> reminder, id makes schedule idempotent
  const unsubscribed = new Set();

  return {
    schedule({ userId, expiresAt, channel, consent, now = new Date() } = {}) {
      if (!userId || !expiresAt) throw new Error('userId and expiresAt required');
      if (!CHANNELS.includes(channel)) return { status: 'unknown-channel', reminders: [] };
      if (unsubscribed.has(userId)) return { status: 'unsubscribed', reminders: [] };
      if (consent !== true) return { status: 'consent-required', reminders: [] };
      const exp = new Date(expiresAt).getTime();
      const at = new Date(now).getTime();
      const plan = [
        ['expiry-minus-24h', exp - DAY],
        ['expiry', exp],
        ['win-back-day-7', exp + 7 * DAY],
      ];
      // Channel choice is one channel: a new choice cancels pending
      // reminders for the same expiry on the old channel.
      for (const r of reminders.values()) {
        if (r.userId === userId && r.channel !== channel && r.state === 'pending'
          && r.id.endsWith(new Date(exp).toISOString())) r.state = 'cancelled';
      }
      const mine = [];
      for (const [kind, when] of plan) {
        if (when < at) continue; // already past at schedule time: do not send stale reminders
        const id = `${userId}:${channel}:${kind}:${new Date(exp).toISOString()}`;
        if (!reminders.has(id)) {
          // Only opaque userId is kept. Email, phone and name inputs are
          // dropped here and never reach a payload.
          reminders.set(id, {
            id, userId, kind, channel, template: `lifecycle-${kind}`,
            scheduledFor: new Date(when).toISOString(), state: 'pending',
          });
        }
        const r = reminders.get(id);
        if (r.state === 'cancelled') r.state = 'pending'; // channel switched back
        mine.push(r);
      }
      return { status: 'scheduled', reminders: mine.map(({ id, state, ...r }) => r) };
    },
    unsubscribe(userId) {
      unsubscribed.add(userId);
      for (const r of reminders.values()) {
        if (r.userId === userId && r.state === 'pending') r.state = 'cancelled';
      }
      return { status: 'unsubscribed' };
    },
    pending() {
      return [...reminders.values()].filter((r) => r.state === 'pending');
    },
    // Mock send: appends to outbox, marks sent, so a repeat dispatch is a no-op.
    dispatchDue(now = new Date()) {
      const at = new Date(now).getTime();
      let sent = 0;
      const due = [...reminders.values()]
        .filter((r) => r.state === 'pending' && new Date(r.scheduledFor).getTime() <= at)
        .sort((a, b) => a.scheduledFor.localeCompare(b.scheduledFor));
      for (const r of due) {
        r.state = 'sent';
        outbox.push({
          userId: r.userId, kind: r.kind, channel: r.channel,
          template: r.template, scheduledFor: r.scheduledFor,
        });
        sent++;
      }
      return { sent };
    },
  };
}
