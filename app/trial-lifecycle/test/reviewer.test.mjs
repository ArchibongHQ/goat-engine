// Reviewer tests: written after the implementation, adversarial cases only.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createTrialPreview, createLifecycleReminders } from '../src/index.mjs';

const T0 = new Date('2026-12-16T09:00:00.000Z');
const D = 24 * 3600e3;
const trial = (over = {}) => ({
  userId: 'u1', tier: 'free_trial', activatedAt: T0.toISOString(),
  expiresAt: new Date(T0.getTime() + D).toISOString(), ...over,
});
const legs = [{ fixtureId: 'f1', market: '1X2', selection: 'Home' }];
const ok = async () => ({ ok: true, targetMarket: 'Match Winner', flags: [] });
function optedIn(svc, userId = 'u1') { svc.confirmOptIn(userId, svc.requestOptIn(userId).token); }

test('reviewer: opt-in token is single use and re-request invalidates the old token', () => {
  const svc = createTrialPreview({ previewLeg: ok });
  const first = svc.requestOptIn('u1').token;
  const second = svc.requestOptIn('u1').token;
  assert.equal(svc.confirmOptIn('u1', first).status, 'opt-in-token-mismatch');
  assert.equal(svc.confirmOptIn('u1', second).status, 'opted-in');
  assert.equal(svc.confirmOptIn('u1', second).status, 'opt-in-token-mismatch');
});

test('reviewer: opt-in is per user, a new trial earns a new preview', async () => {
  const svc = createTrialPreview({ previewLeg: ok });
  optedIn(svc, 'u1');
  assert.equal((await svc.preview({ entitlement: trial({ userId: 'u2' }), legs, idempotencyKey: 'a', now: T0 })).status, 'opt-in-required');
  assert.equal((await svc.preview({ entitlement: trial(), legs, idempotencyKey: 'a', now: T0 })).status, 'preview');
  const later = new Date(T0.getTime() + 30 * D);
  const fresh = trial({ activatedAt: later.toISOString(), expiresAt: new Date(later.getTime() + D).toISOString() });
  assert.equal((await svc.preview({ entitlement: fresh, legs, idempotencyKey: 'b', now: later })).status, 'preview');
});

test('reviewer: preview interface failure does not burn the one preview', async () => {
  let calls = 0;
  const flaky = async () => { if (++calls === 1) throw new Error('stub down'); return ok(); };
  const svc = createTrialPreview({ previewLeg: flaky });
  optedIn(svc);
  await assert.rejects(() => svc.preview({ entitlement: trial(), legs, idempotencyKey: 'a', now: T0 }));
  assert.equal((await svc.preview({ entitlement: trial(), legs, idempotencyKey: 'a', now: T0 })).status, 'preview');
});

test('reviewer: scheduling after expiry keeps only the future win-back', () => {
  const svc = createLifecycleReminders({ outbox: [] });
  const expiry = new Date(T0.getTime() + D);
  const r = svc.schedule({ userId: 'u1', expiresAt: expiry, channel: 'push', consent: true, now: new Date(expiry.getTime() + D) });
  assert.deepEqual(r.reminders.map((x) => x.kind), ['win-back-day-7']);
});

test('reviewer: changing channel cancels pending reminders on the old channel', () => {
  const outbox = [];
  const svc = createLifecycleReminders({ outbox });
  const expiry = new Date(T0.getTime() + D);
  svc.schedule({ userId: 'u1', expiresAt: expiry, channel: 'email', consent: true, now: T0 });
  svc.schedule({ userId: 'u1', expiresAt: expiry, channel: 'whatsapp', consent: true, now: T0 });
  assert.equal(svc.pending().length, 3);
  assert.ok(svc.pending().every((r) => r.channel === 'whatsapp'));
  svc.dispatchDue(new Date(expiry.getTime() + 7 * D));
  assert.ok(outbox.every((m) => m.channel === 'whatsapp'));
});

test('reviewer: unsubscribe and early dispatch do not touch other users or future reminders', () => {
  const outbox = [];
  const svc = createLifecycleReminders({ outbox });
  const expiry = new Date(T0.getTime() + D);
  svc.schedule({ userId: 'u1', expiresAt: expiry, channel: 'email', consent: true, now: T0 });
  svc.schedule({ userId: 'u2', expiresAt: expiry, channel: 'email', consent: true, now: T0 });
  assert.equal(svc.dispatchDue(new Date(T0.getTime() - 1)).sent, 0);
  svc.unsubscribe('u1');
  assert.equal(svc.dispatchDue(new Date(expiry.getTime() + 7 * D)).sent, 3);
  assert.ok(outbox.every((m) => m.userId === 'u2'));
});
