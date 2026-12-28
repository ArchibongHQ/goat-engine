// Umami event taxonomy registry: unknown events and personal data
// fields refuse at the caller by name, before any adapter call.
import test from 'node:test';
import assert from 'node:assert/strict';
import {
  UMAMI_EVENTS, UMAMI_EVENT_NAMES, validateUmamiEvent,
} from '../umami-events.mjs';

test('registry names the proof event and the product events', () => {
  for (const name of ['goat_test_event', 'page_viewed',
    'signup_completed', 'trial_started', 'trial_code_delivered',
    'board_viewed', 'payment_completed', 'referral_claimed',
    'referral_credit_granted']) {
    assert.ok(UMAMI_EVENT_NAMES.includes(name), name);
  }
});

test('every event states purpose, consent class and fields', () => {
  for (const [name, entry] of Object.entries(UMAMI_EVENTS)) {
    assert.equal(typeof entry.purpose, 'string', name);
    assert.ok(entry.purpose.length > 0, name);
    // Consent ruling is still open, so no event may claim a
    // cookieless class before the owner rules.
    assert.equal(entry.consent, 'consent_required', name);
    assert.equal(typeof entry.fields, 'object', name);
  }
});

test('valid events return a clean copy, input untouched', () => {
  const data = { tier: 'odogwu', days: 30, amount_ngn: 9999 };
  const result = validateUmamiEvent('payment_completed', data);
  assert.equal(result.ok, true);
  assert.equal(result.name, 'payment_completed');
  assert.equal(result.consent, 'consent_required');
  assert.deepEqual(result.data, data);
  assert.notEqual(result.data, data);
  assert.deepEqual(data, { tier: 'odogwu', days: 30, amount_ngn: 9999 });
});

test('missing optional fields stay absent, never guessed', () => {
  const result = validateUmamiEvent('board_viewed', {});
  assert.equal(result.ok, true);
  assert.deepEqual(result.data, {});
});

test('unknown event refuses by name', () => {
  assert.deepEqual(validateUmamiEvent('checkout_started', {}),
    { ok: false, reason: 'unknown_event' });
  assert.equal(validateUmamiEvent('', {}).ok, false);
  assert.equal(validateUmamiEvent(undefined, {}).ok, false);
});

test('unknown field refuses by name', () => {
  const result = validateUmamiEvent('signup_completed',
    { method: 'google', campaign: 'launch' });
  assert.deepEqual(result,
    { ok: false, reason: 'unknown_field', field: 'campaign' });
});

test('personal data keys refuse even beside valid fields', () => {
  for (const field of ['email', 'phone', 'name', 'booking_code',
    'user_id', 'token', 'address']) {
    const result = validateUmamiEvent('trial_started',
      { [field]: 'synthetic' });
    assert.equal(result.ok, false, field);
    assert.equal(result.reason, 'personal_data_field_refused', field);
    assert.equal(result.field, field);
  }
});

test('enum fields accept only named values', () => {
  assert.equal(validateUmamiEvent('signup_completed',
    { method: 'phone' }).ok, true);
  assert.equal(validateUmamiEvent('signup_completed',
    { method: 'password' }).reason, 'invalid_field_value');
  assert.equal(validateUmamiEvent('page_viewed',
    { surface: 'checkout' }).reason, 'invalid_field_value');
});

test('integer fields are bounded whole numbers', () => {
  assert.equal(validateUmamiEvent('referral_claimed',
    { days: 3 }).ok, true);
  for (const days of [0, 31, 1.5, '3', Number.NaN]) {
    assert.equal(validateUmamiEvent('referral_claimed', { days }).reason,
      'invalid_field_value', String(days));
  }
  assert.equal(validateUmamiEvent('payment_completed',
    { amount_ngn: 0 }).reason, 'invalid_field_value');
  assert.equal(validateUmamiEvent('payment_completed',
    { amount_ngn: 100001 }).reason, 'invalid_field_value');
});

test('board date must be a real calendar date', () => {
  assert.equal(validateUmamiEvent('board_viewed',
    { board_date: '2026-12-28' }).ok, true);
  for (const boardDate of ['2026-02-30', '28-12-2026', 'today', 20261228]) {
    assert.equal(validateUmamiEvent('board_viewed',
      { board_date: boardDate }).reason, 'invalid_field_value',
      String(boardDate));
  }
});

test('non-object data refuses, never throws', () => {
  for (const data of [null, 'x', 3, ['surface']]) {
    assert.deepEqual(validateUmamiEvent('page_viewed', data),
      { ok: false, reason: 'invalid_data' });
  }
});

test('registry is frozen against caller edits', () => {
  assert.equal(Object.isFrozen(UMAMI_EVENTS), true);
  assert.equal(Object.isFrozen(UMAMI_EVENTS.board_viewed.fields), true);
});
