// Q19 Free Trial conversion preview + Q32 lifecycle reminders.
// Local only, $0: no network, no live bookmaker, no real send.
// Shapes reused by interface, not by importing other slices:
// - entitlement: { userId, tier, activatedAt, expiresAt } (payments shape)
// - leg in: { fixtureId, market, selection }; leg out adds
//   { ok, targetMarket, flags } (conversion shape), code always null
// - quotaLedger: { balance(userId) } read-only here; preview never charges
// - outbox: array the mock dispatch appends payloads to

import { createHash, createHmac, randomUUID, timingSafeEqual } from 'node:crypto';

const DAY = 24 * 3600e3;
const CHANNELS = ['email', 'whatsapp', 'push', 'telegram'];

// Consent is true, or { granted: true, expiresAt }; consentExpiresAt
// alongside a boolean works too. Expired consent refuses, never schedules
// or issues a card. Returns null when consent is live.
function consentRefusal(consent, consentExpiresAt, now) {
  const granted = consent === true || consent?.granted === true;
  if (!granted) return 'consent-required';
  const exp = consentExpiresAt ?? consent?.expiresAt;
  if (exp && !(new Date(now).getTime() < new Date(exp).getTime())) return 'consent-expired';
  return null;
}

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
    schedule({ userId, expiresAt, channel, consent, consentExpiresAt, now = new Date() } = {}) {
      if (!userId || !expiresAt) throw new Error('userId and expiresAt required');
      if (!CHANNELS.includes(channel)) return { status: 'unknown-channel', reminders: [] };
      if (unsubscribed.has(userId)) return { status: 'unsubscribed', reminders: [] };
      const refusal = consentRefusal(consent, consentExpiresAt, now);
      if (refusal) return { status: refusal, reminders: [] };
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
    // Dispatch exactly one named reminder when it is pending and
    // due. Queue callers use this so one job can never dispatch a
    // sibling reminder past its own retry or dead-letter state.
    dispatchOne({ userId, kind, channel, scheduledFor } = {}, now = new Date()) {
      const at = new Date(now).getTime();
      const r = [...reminders.values()].find((x) => x.userId === userId
        && x.kind === kind && x.channel === channel
        && x.scheduledFor === scheduledFor && x.state === 'pending'
        && new Date(x.scheduledFor).getTime() <= at);
      if (!r) return { sent: 0 };
      r.state = 'sent';
      outbox.push({
        userId: r.userId, kind: r.kind, channel: r.channel,
        template: r.template, scheduledFor: r.scheduledFor,
      });
      return { sent: 1 };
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

// Q32 one-tap re-checkout: intent only. It creates a signed confirm card in
// the same shape as the promises confirm card (id, tool, userId, argsHash,
// preview, issuedAt, expiresAt, cardHash) and charges nothing. The charge
// itself stays behind the user confirming that card in the payments slice;
// a charge function passed here is never called by intent. No secret means
// no card: an unsigned card is never issued. Amount is caller supplied in
// kobo; this module invents no price.
const canonical = (v) => (v && typeof v === 'object' && !Array.isArray(v))
  ? `{${Object.keys(v).sort().map((k) => `${JSON.stringify(k)}:${canonical(v[k])}`).join(',')}}`
  : JSON.stringify(v) ?? 'undefined';
const sign = (secret, rest) => createHmac('sha256', secret).update(canonical(rest)).digest('hex');

export function createOneTapRecheckout({ secret } = {}) {
  const intents = new Map(); // userId:idempotencyKey -> result
  return {
    intent({ userId, tier, amountKobo, idempotencyKey, consent, consentExpiresAt, now = new Date() } = {}) {
      if (!userId || !tier || !idempotencyKey) throw new Error('userId, tier and idempotencyKey required');
      if (!Number.isInteger(amountKobo) || amountKobo <= 0) throw new Error('amountKobo must be a positive integer');
      const refusal = consentRefusal(consent, consentExpiresAt, now);
      if (refusal) return { status: refusal, card: null, charged: 0 };
      if (typeof secret !== 'string' || !secret) return { status: 'secret-unconfigured', card: null, charged: 0 };
      const key = `${userId}:${idempotencyKey}`;
      if (intents.has(key)) return intents.get(key);
      const at = new Date(now).getTime();
      const preview = { tier, amountKobo, currency: 'NGN' };
      const card = {
        id: randomUUID(), tool: 'one-tap-recheckout', userId,
        argsHash: createHash('sha256').update(canonical({ tool: 'one-tap-recheckout', userId, ...preview })).digest('hex'),
        preview, issuedAt: new Date(at).toISOString(),
        expiresAt: new Date(at + 5 * 60e3).toISOString(),
      };
      card.cardHash = sign(secret, card);
      const result = { status: 'confirm-required', card, charged: 0 };
      intents.set(key, result);
      return result;
    },
  };
}

export function verifyRecheckoutCard(card, { secret, now = new Date(), userId } = {}) {
  if (!card || typeof card !== 'object' || typeof secret !== 'string' || !secret) return { ok: false, reason: 'no-card' };
  const { cardHash, ...rest } = card;
  const want = Buffer.from(sign(secret, rest), 'hex');
  const got = typeof cardHash === 'string' ? Buffer.from(cardHash, 'hex') : Buffer.alloc(0);
  if (got.length !== want.length || !timingSafeEqual(got, want)) return { ok: false, reason: 'card-tampered' };
  if (card.tool !== 'one-tap-recheckout') return { ok: false, reason: 'tool-mismatch' };
  if (userId !== undefined && card.userId !== userId) return { ok: false, reason: 'user-mismatch' };
  if (!(new Date(now).getTime() < new Date(card.expiresAt).getTime())) return { ok: false, reason: 'card-expired' };
  return { ok: true };
}
