// Q32 refill: Telegram channel, expired consent, one-tap re-checkout intent.
// Written first, observed red, then implemented. Local only, no charge.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  createLifecycleReminders, createOneTapRecheckout, verifyRecheckoutCard,
} from '../src/index.mjs';

const T0 = new Date('2026-12-16T09:00:00.000Z');
const D = 24 * 3600e3;
const expiry = new Date(T0.getTime() + D);
const SECRET = 'should_not_appear_fake_dummy'; // fixture only, marker dominates

test('Q32: telegram is a consented reminder channel, whatsapp kept', () => {
  const outbox = [];
  const svc = createLifecycleReminders({ outbox });
  const tg = svc.schedule({ userId: 'u1', expiresAt: expiry, channel: 'telegram', consent: true, now: T0 });
  assert.equal(tg.status, 'scheduled');
  assert.deepEqual(tg.reminders.map((r) => [r.kind, r.channel]), [
    ['expiry-minus-24h', 'telegram'], ['expiry', 'telegram'], ['win-back-day-7', 'telegram'],
  ]);
  // Channel switch to whatsapp still works and cancels pending telegram.
  const wa = svc.schedule({ userId: 'u1', expiresAt: expiry, channel: 'whatsapp', consent: true, now: T0 });
  assert.equal(wa.status, 'scheduled');
  assert.ok(svc.pending().every((r) => r.channel === 'whatsapp'));
  svc.dispatchDue(new Date(expiry.getTime() + 7 * D));
  assert.deepEqual(outbox.map((m) => m.channel), ['whatsapp', 'whatsapp', 'whatsapp']);
});

test('Q32: expired consent is refused for reminders, nothing scheduled', () => {
  const svc = createLifecycleReminders({ outbox: [] });
  const past = new Date(T0.getTime() - 1).toISOString();
  for (const channel of ['telegram', 'email', 'whatsapp', 'push']) {
    const r = svc.schedule({
      userId: 'u1', expiresAt: expiry, channel, consent: true, consentExpiresAt: past, now: T0,
    });
    assert.equal(r.status, 'consent-expired', channel);
    assert.deepEqual(r.reminders, []);
  }
  // Object consent shape with expiry is refused the same way.
  const obj = svc.schedule({
    userId: 'u1', expiresAt: expiry, channel: 'telegram',
    consent: { granted: true, expiresAt: past }, now: T0,
  });
  assert.equal(obj.status, 'consent-expired');
  assert.equal(svc.pending().length, 0);
  // Unexpired consent still schedules.
  const ok = svc.schedule({
    userId: 'u1', expiresAt: expiry, channel: 'telegram', consent: true,
    consentExpiresAt: new Date(T0.getTime() + D).toISOString(), now: T0,
  });
  assert.equal(ok.status, 'scheduled');
});

test('Q32: one-tap re-checkout intent creates a signed confirm card, no charge', () => {
  let charges = 0;
  const svc = createOneTapRecheckout({ secret: SECRET, charge: () => { charges++; } });
  const r = svc.intent({
    userId: 'u1', tier: 'jjc', amountKobo: 20000, idempotencyKey: 'rc1',
    consent: true, consentExpiresAt: new Date(T0.getTime() + D).toISOString(), now: T0,
  });
  assert.equal(r.status, 'confirm-required');
  assert.equal(r.charged, 0);
  assert.equal(charges, 0, 'intent must never call charge');
  const card = r.card;
  assert.equal(card.tool, 'one-tap-recheckout');
  assert.equal(card.userId, 'u1');
  assert.deepEqual(card.preview, { tier: 'jjc', amountKobo: 20000, currency: 'NGN' });
  assert.ok(card.id && card.argsHash && card.cardHash);
  assert.ok(new Date(card.expiresAt).getTime() > T0.getTime());
  assert.deepEqual(verifyRecheckoutCard(card, { secret: SECRET, now: T0, userId: 'u1' }), { ok: true });
  // Tamper and wrong user and expiry all refuse.
  assert.equal(verifyRecheckoutCard({ ...card, preview: { ...card.preview, amountKobo: 1 } },
    { secret: SECRET, now: T0, userId: 'u1' }).ok, false);
  assert.equal(verifyRecheckoutCard(card, { secret: SECRET, now: T0, userId: 'u2' }).ok, false);
  assert.equal(verifyRecheckoutCard(card,
    { secret: SECRET, now: new Date(new Date(card.expiresAt).getTime() + 1), userId: 'u1' }).ok, false);
  // Same idempotency key replays the same card, still no charge.
  const again = svc.intent({
    userId: 'u1', tier: 'jjc', amountKobo: 20000, idempotencyKey: 'rc1',
    consent: true, consentExpiresAt: new Date(T0.getTime() + D).toISOString(), now: T0,
  });
  assert.equal(again.card.id, card.id);
  assert.equal(charges, 0);
});

test('Q32: one-tap re-checkout refuses expired or missing consent, no card, no charge', () => {
  let charges = 0;
  const svc = createOneTapRecheckout({ secret: SECRET, charge: () => { charges++; } });
  const base = { userId: 'u1', tier: 'jjc', amountKobo: 20000, idempotencyKey: 'rc2', now: T0 };
  const expired = svc.intent({ ...base, consent: true, consentExpiresAt: new Date(T0.getTime() - 1).toISOString() });
  assert.equal(expired.status, 'consent-expired');
  assert.equal(expired.card, null);
  assert.equal(expired.charged, 0);
  assert.equal(svc.intent({ ...base, consent: false }).status, 'consent-required');
  assert.equal(charges, 0);
  // No secret configured fails closed: no unsigned card.
  const bare = createOneTapRecheckout({});
  const r = bare.intent({ ...base, consent: true });
  assert.equal(r.status, 'secret-unconfigured');
  assert.equal(r.card, null);
  assert.equal(r.charged, 0);
});
