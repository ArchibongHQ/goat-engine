// Umami event taxonomy: the one registry of event names a caller may
// send, the fields each event may carry, and the consent class each
// event needs. Wiring slices validate through validateUmamiEvent
// before calling the analytics adapter, so an unknown event or a
// personal data field is refused at the caller by name. The adapter
// filter in vendors.mjs stays as defence in depth, never as the only
// guard.
//
// Consent: every event is consent_required, matching the adapter,
// which refuses without explicit consent. Whether cookieless counting
// may run without that consent is the owner's ruling, still open.
// When it lands, the class changes here with a test, not caller by
// caller.
//
// No field is free text. Every field is a named enum value, a real
// calendar date, or a bounded integer, so a name, email, phone
// number, booking code, or note has nowhere to ride along.

const TIERS = Object.freeze(['free_trial', 'jjc', 'obong_owo', 'odogwu']);
const METHODS = Object.freeze(
  ['google', 'apple', 'facebook', 'x', 'phone', 'username']);
const SURFACES = Object.freeze(
  ['home', 'dashboard', 'board', 'referral', 'pricing', 'legal']);

const enumField = (values) => Object.freeze({ kind: 'enum', values });
const intField = (min, max) => Object.freeze({ kind: 'integer', min, max });
const dateField = () => Object.freeze({ kind: 'date' });

// Days bounds cover the governing passes and referral credit with
// headroom. The amount cap covers governing prices with headroom and
// is a sanity bound, not a copy of the price list.
export const UMAMI_EVENTS = Object.freeze({
  goat_test_event: Object.freeze({
    purpose: 'Proof event for vendor readiness checks only.',
    consent: 'consent_required',
    fields: Object.freeze({}),
  }),
  page_viewed: Object.freeze({
    purpose: 'A public surface was viewed.',
    consent: 'consent_required',
    fields: Object.freeze({ surface: enumField(SURFACES) }),
  }),
  signup_completed: Object.freeze({
    purpose: 'An account signup finished.',
    consent: 'consent_required',
    fields: Object.freeze({ method: enumField(METHODS) }),
  }),
  trial_started: Object.freeze({
    purpose: 'A Free Trial signup was recorded.',
    consent: 'consent_required',
    fields: Object.freeze({}),
  }),
  trial_code_delivered: Object.freeze({
    purpose: 'The one Free Trial code reached the dashboard. '
      + 'The code itself is never an event field.',
    consent: 'consent_required',
    fields: Object.freeze({}),
  }),
  board_viewed: Object.freeze({
    purpose: 'A daily board was viewed.',
    consent: 'consent_required',
    fields: Object.freeze({
      board_date: dateField(),
      tier: enumField(TIERS),
    }),
  }),
  payment_completed: Object.freeze({
    purpose: 'A pass payment completed and entitlement was granted.',
    consent: 'consent_required',
    fields: Object.freeze({
      tier: enumField(TIERS),
      days: intField(1, 30),
      amount_ngn: intField(1, 100000),
    }),
  }),
  referral_claimed: Object.freeze({
    purpose: 'A referral code claim succeeded.',
    consent: 'consent_required',
    fields: Object.freeze({ days: intField(1, 30) }),
  }),
  referral_credit_granted: Object.freeze({
    purpose: 'Referral access days were granted.',
    consent: 'consent_required',
    fields: Object.freeze({ days: intField(1, 30) }),
  }),
});

export const UMAMI_EVENT_NAMES = Object.freeze(Object.keys(UMAMI_EVENTS));

// Keys that must never appear in event data, even if a future
// registry edit tried to allow one. Mirrors the adapter filter so
// the caller refusal and the adapter refusal cannot drift apart in
// meaning.
const PERSONAL_KEY = /(pass|secret|token|key|auth|cookie|card|cvv|email|phone|name|address|code|user_?id|account)/i;

function refusal(reason, field) {
  return { ok: false, reason, ...(field ? { field } : {}) };
}

function validDate(value) {
  if (typeof value !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(value)) {
    return false;
  }
  const [year, month, day] = value.split('-').map(Number);
  const date = new Date(Date.UTC(year, month - 1, day));
  return date.getUTCFullYear() === year
    && date.getUTCMonth() === month - 1
    && date.getUTCDate() === day;
}

/**
 * Validate one event against the registry.
 * Input: event name and a plain data object, both from the caller.
 * Output: { ok: true, name, consent, data } with a clean copy holding
 * only allowed fields, or { ok: false, reason, field } naming the
 * refusal. Missing optional fields stay absent, never guessed.
 * Failure behaviour: never throws on caller input, never mutates it.
 */
export function validateUmamiEvent(name, data = {}) {
  const entry = typeof name === 'string' ? UMAMI_EVENTS[name] : undefined;
  if (!entry) return refusal('unknown_event');
  if (!data || typeof data !== 'object' || Array.isArray(data)) {
    return refusal('invalid_data');
  }
  const clean = {};
  for (const [field, value] of Object.entries(data)) {
    if (PERSONAL_KEY.test(field)) {
      return refusal('personal_data_field_refused', field);
    }
    const rule = entry.fields[field];
    if (!rule) return refusal('unknown_field', field);
    if (rule.kind === 'enum' && !rule.values.includes(value)) {
      return refusal('invalid_field_value', field);
    }
    if (rule.kind === 'integer'
      && (!Number.isInteger(value) || value < rule.min || value > rule.max)) {
      return refusal('invalid_field_value', field);
    }
    if (rule.kind === 'date' && !validDate(value)) {
      return refusal('invalid_field_value', field);
    }
    clean[field] = value;
  }
  return { ok: true, name, consent: entry.consent, data: clean };
}
