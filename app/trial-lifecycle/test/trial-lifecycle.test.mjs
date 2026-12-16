import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createTrialPreview, createLifecycleReminders } from '../src/index.mjs';

const T0 = new Date('2026-12-16T09:00:00.000Z');
const H = 3600e3, D = 24 * H;
const trial = (over = {}) => ({
  userId: 'u1', tier: 'free_trial',
  activatedAt: T0.toISOString(), expiresAt: new Date(T0.getTime() + D).toISOString(), ...over,
});
const legs = [
  { fixtureId: 'f1', market: '1X2', selection: 'Home' },
  { fixtureId: 'f2', market: 'Over/Under 2.5', selection: 'Over' },
];
// Conversion-shaped per-leg preview interface: same leg/result shape as
// app/conversion, but preview only. It must never mint a code.
const previewLeg = async (leg) => leg.market === '1X2'
  ? { ok: true, targetMarket: 'Match Winner', flags: [], code: 'SHOULD-NOT-LEAK' }
  : { ok: false, targetMarket: null, flags: ['market-unavailable'] };

function optedInPreview(extra = {}) {
  const quotaLedger = { balance: () => 3, chargeAttempt() { throw new Error('must not charge'); } };
  const svc = createTrialPreview({ previewLeg, quotaLedger, ...extra });
  const { token } = svc.requestOptIn('u1');
  svc.confirmOptIn('u1', token);
  return svc;
}

test('Q19: one free preview per trial, per-leg results, no code minted, quota not charged', async () => {
  const svc = optedInPreview();
  const r = await svc.preview({ entitlement: trial(), legs, idempotencyKey: 'k1', now: T0 });
  assert.equal(r.status, 'preview');
  assert.equal(r.code, null);
  assert.equal(r.quotaCharged, 0);
  assert.equal(r.legs.length, 2);
  assert.deepEqual(r.legs.map((l) => [l.fixtureId, l.ok, l.targetMarket]),
    [['f1', true, 'Match Winner'], ['f2', false, null]]);
  assert.ok(!JSON.stringify(r).includes('SHOULD-NOT-LEAK'), 'no code from preview interface leaks');
  const second = await svc.preview({ entitlement: trial(), legs, idempotencyKey: 'k2', now: T0 });
  assert.equal(second.status, 'preview-already-used');
  assert.equal(second.code, null);
  assert.equal(second.quotaCharged, 0);
});

test('Q19: same idempotency key replays the one preview, not a second use', async () => {
  const svc = optedInPreview();
  const a = await svc.preview({ entitlement: trial(), legs, idempotencyKey: 'k1', now: T0 });
  const b = await svc.preview({ entitlement: trial(), legs, idempotencyKey: 'k1', now: T0 });
  assert.equal(b.status, 'preview');
  assert.deepEqual(b.legs, a.legs);
});

test('Q19: double opt-in required, wrong token does not confirm', async () => {
  const svc = createTrialPreview({ previewLeg });
  let r = await svc.preview({ entitlement: trial(), legs, idempotencyKey: 'k1', now: T0 });
  assert.equal(r.status, 'opt-in-required');
  const { token } = svc.requestOptIn('u1');
  assert.equal(svc.confirmOptIn('u1', 'wrong').status, 'opt-in-token-mismatch');
  r = await svc.preview({ entitlement: trial(), legs, idempotencyKey: 'k1', now: T0 });
  assert.equal(r.status, 'opt-in-required', 'refused attempt must not burn the one preview');
  assert.equal(svc.confirmOptIn('u1', token).status, 'opted-in');
  r = await svc.preview({ entitlement: trial(), legs, idempotencyKey: 'k1', now: T0 });
  assert.equal(r.status, 'preview');
});

test('Q19: expired trial refused, paid tier refused, refusal does not burn preview', async () => {
  const svc = optedInPreview();
  const after = new Date(T0.getTime() + D);
  assert.equal((await svc.preview({ entitlement: trial(), legs, idempotencyKey: 'k1', now: after })).status, 'trial-expired');
  assert.equal((await svc.preview({ entitlement: trial({ tier: 'jjc' }), legs, idempotencyKey: 'k1', now: T0 })).status, 'not-free-trial');
  assert.equal((await svc.preview({ entitlement: trial(), legs, idempotencyKey: 'k1', now: T0 })).status, 'preview');
});

const expiry = new Date(T0.getTime() + D);

test('Q32: consented reminders at T-24h, expiry and win-back day 7, on chosen channel', () => {
  const outbox = [];
  const svc = createLifecycleReminders({ outbox });
  const r = svc.schedule({ userId: 'u1', expiresAt: expiry, channel: 'whatsapp', consent: true, now: T0 });
  assert.equal(r.status, 'scheduled');
  assert.deepEqual(r.reminders.map((x) => [x.kind, x.channel, x.scheduledFor]), [
    ['expiry-minus-24h', 'whatsapp', T0.toISOString()],
    ['expiry', 'whatsapp', expiry.toISOString()],
    ['win-back-day-7', 'whatsapp', new Date(expiry.getTime() + 7 * D).toISOString()],
  ]);
});

test('Q32: no consent, no reminders; unknown channel refused', () => {
  const svc = createLifecycleReminders({ outbox: [] });
  assert.equal(svc.schedule({ userId: 'u1', expiresAt: expiry, channel: 'email', consent: false, now: T0 }).status, 'consent-required');
  assert.equal(svc.schedule({ userId: 'u1', expiresAt: expiry, channel: 'sms', consent: true, now: T0 }).status, 'unknown-channel');
  assert.equal(svc.pending().length, 0);
});

test('Q32: schedule is idempotent and dispatch sends each reminder once to mock outbox', () => {
  const outbox = [];
  const svc = createLifecycleReminders({ outbox });
  svc.schedule({ userId: 'u1', expiresAt: expiry, channel: 'email', consent: true, now: T0 });
  const again = svc.schedule({ userId: 'u1', expiresAt: expiry, channel: 'email', consent: true, now: T0 });
  assert.equal(again.reminders.length, 3);
  assert.equal(svc.pending().length, 3, 're-schedule must not duplicate');
  assert.equal(svc.dispatchDue(T0).sent, 1);
  assert.equal(svc.dispatchDue(T0).sent, 0, 'second dispatch sends nothing new');
  assert.equal(svc.dispatchDue(new Date(expiry.getTime() + 7 * D)).sent, 2);
  assert.equal(outbox.length, 3);
  assert.deepEqual(outbox.map((m) => m.kind), ['expiry-minus-24h', 'expiry', 'win-back-day-7']);
});

test('Q32: unsubscribe stops pending reminders and blocks re-schedule', () => {
  const outbox = [];
  const svc = createLifecycleReminders({ outbox });
  svc.schedule({ userId: 'u1', expiresAt: expiry, channel: 'email', consent: true, now: T0 });
  svc.unsubscribe('u1');
  assert.equal(svc.pending().length, 0);
  assert.equal(svc.dispatchDue(new Date(expiry.getTime() + 30 * D)).sent, 0);
  assert.equal(outbox.length, 0);
  assert.equal(svc.schedule({ userId: 'u1', expiresAt: expiry, channel: 'email', consent: true, now: T0 }).status, 'unsubscribed');
});

test('Q32: payload carries no personal data', () => {
  const outbox = [];
  const svc = createLifecycleReminders({ outbox });
  svc.schedule({
    userId: 'u1', expiresAt: expiry, channel: 'email', consent: true, now: T0,
    email: 'person@example.com', phone: '+2340000000000', name: 'A Person',
  });
  svc.dispatchDue(new Date(expiry.getTime() + 7 * D));
  const blob = JSON.stringify(outbox);
  for (const secret of ['person@example.com', '+2340000000000', 'A Person']) assert.ok(!blob.includes(secret));
  for (const m of outbox) assert.deepEqual(Object.keys(m).sort(), ['channel', 'kind', 'scheduledFor', 'template', 'userId']);
});
