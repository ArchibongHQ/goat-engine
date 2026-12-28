// Paystack proof run record shape, lane 4598 slice G (28 Dec 2026).
//
// One pure builder for the evidence a proof run leaves behind. It makes
// no provider call, reads no clock and writes no file: the caller hands
// in what each dated step observed, and this module decides whether the
// record is safe to keep and whether it proves a paid test transaction.
//
// The record never carries a secret key, a public key value, a webhook
// signature, a card detail, an authorization code, a customer email or
// name, a bank account number or a session token. Forbidden field names
// and secret shaped values are refused by name, and a refused value is
// never echoed back in the errors.
//
// Paid counts only on verify success plus entitlement granted exactly
// once plus reconciliation zero unexplained, in test mode. Queued,
// initialized or authorized never counts as paid. Live mode is step 10
// of the lane 4598 proof run, behind Peter gates, so a live record
// reads not proven here with that gate named.
//
// Lane 4650, from the lane 4646 fresh review: nested objects carry
// their own allowlists and the record rebuilds them field by field,
// so personal data nested inside a known field can never ride in.
// Paid also needs dated step evidence and counts that agree with
// each other. Error names redact secret shaped keys, and cyclic
// direct input refuses by name instead of throwing.

const TOP_FIELDS = new Set([
  'recordedAt', 'keyMode', 'keyRegisteredAt', 'ping', 'readiness',
  'reference', 'tier', 'amountKobo', 'currency', 'verifyStatus',
  'entitlementGrantCount', 'webhookEvents', 'replayResult',
  'forgeryResult', 'reconciliation', 'refundResult', 'disputeResult',
  'mail', 'steps',
]);

// Field names that must never enter the record, matched on the name
// with case and separators removed, at any depth.
const FORBIDDEN_NAME = /secret|signature|card|authorizationcode|authcode|email|bankaccount|accountnumber|token|password|customer|address|phone/;

// Nested allowlists: a known top field may only carry these keys, so
// a customer object or an auth code nested inside ping refuses.
const NESTED_FIELDS = {
  ping: new Set(['status', 'ok', 'count', 'at']),
  readiness: new Set(['state', 'missingNames']),
  webhookEvents: new Set(['type', 'grantCount']),
  reconciliation: new Set(['checked', 'joined', 'orphans', 'unexplained']),
  mail: new Set(['template', 'retryKey']),
  steps: new Set(['step', 'at', 'result']),
};

// Value shapes that must never enter the record. A match refuses the
// whole record; the value itself is never copied into the error.
const SECRET_SHAPES = [
  /\b[sp]k_(live|test)_[A-Za-z0-9]{8,}/, // provider secret or public key
  /\b[sp]k[\s-]+(live|test)[\s-]+[A-Za-z0-9]{8,}/i, // split key spelling
  /\bBearer\s+[A-Za-z0-9._-]{12,}/i, // bearer token
  /[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/, // email address
  /(?:\d[ .-]?){12,}\d/, // card or account digit run, dotted too
  /(?:^|\D)\d{10}(?:\D|$)/, // standalone 10 digit account run
];

const MAX_TEXT = 200;
const isObject = (v) => v !== null && typeof v === 'object' && !Array.isArray(v);
const isCount = (v) => Number.isInteger(v) && v >= 0;
const isText = (v) => typeof v === 'string' && v.length > 0 && v.length <= MAX_TEXT;
// The builder reads no clock by design, so future dates are caught
// by a deterministic sanity bound instead of a now comparison.
const isDateText = (v) => {
  if (!isText(v)) return false;
  const parsed = Date.parse(v);
  if (Number.isNaN(parsed)) return false;
  const year = new Date(parsed).getUTCFullYear();
  return year >= 2020 && year <= 2100;
};
// A field name is safe to print in an error only when it is short
// and carries no secret shape itself; anything else redacts.
const safeName = (key) => (key.length <= 40
  && !SECRET_SHAPES.some((shape) => shape.test(key)) ? key : 'redacted');

// Walk every key and string in the input once. Forbidden names and
// secret shaped values collect named errors; values never echo, and
// a cycle refuses by name instead of recursing forever.
function scan(value, path, errors, seen = new WeakSet()) {
  if (typeof value === 'string') {
    if (SECRET_SHAPES.some((shape) => shape.test(value))) {
      errors.push(`secret_shaped_value_refused:${path}`);
    }
    return;
  }
  if (Array.isArray(value) || isObject(value)) {
    if (seen.has(value)) {
      errors.push(`cyclic_input_refused:${path}`);
      return;
    }
    seen.add(value);
  }
  if (Array.isArray(value)) {
    value.forEach((item, index) => scan(item, `${path}[${index}]`, errors, seen));
    return;
  }
  if (isObject(value)) {
    for (const [key, child] of Object.entries(value)) {
      const flat = key.toLowerCase().replace(/[^a-z]/g, '');
      if (FORBIDDEN_NAME.test(flat)) {
        errors.push(`forbidden_field_refused:${safeName(key)}`);
      }
      scan(child, path ? `${path}.${safeName(key)}` : safeName(key), errors, seen);
    }
  }
}

// Refuse any key outside a nested allowlist, named by parent path.
function checkNested(value, field, errors) {
  const allowed = NESTED_FIELDS[field];
  const items = Array.isArray(value) ? value : [value];
  items.forEach((item, index) => {
    if (!isObject(item)) return;
    for (const key of Object.keys(item)) {
      if (!allowed.has(key)) {
        const where = Array.isArray(value) ? `${field}[${index}]` : field;
        errors.push(`unknown_field_refused:${where}.${safeName(key)}`);
      }
    }
  });
}

// Build one proof record, or refuse with named errors. Optional legs
// may be absent, and absence reads in the verdict, never as a pass.
export function buildPaystackProofRecord(input) {
  const errors = [];
  if (!isObject(input)) return { ok: false, errors: ['record_not_an_object'] };
  scan(input, '', errors);
  for (const key of Object.keys(input)) {
    if (!TOP_FIELDS.has(key)
      && !errors.some((e) => e.endsWith(`:${safeName(key)}`))) {
      errors.push(`unknown_field_refused:${safeName(key)}`);
    }
  }
  for (const field of Object.keys(NESTED_FIELDS)) {
    if (input[field] !== undefined) checkNested(input[field], field, errors);
  }
  if (!isDateText(input.recordedAt)) errors.push('recorded_at_invalid');
  if (!['test', 'live', 'unknown'].includes(input.keyMode)) errors.push('key_mode_invalid');
  if (input.keyRegisteredAt !== undefined && !isDateText(input.keyRegisteredAt)) {
    errors.push('key_registered_at_invalid');
  }
  if (input.ping !== undefined) {
    const ping = input.ping;
    if (!isObject(ping) || !isCount(ping.status) || typeof ping.ok !== 'boolean'
      || !isCount(ping.count) || !isDateText(ping.at)) errors.push('ping_invalid');
  }
  if (input.readiness !== undefined) {
    const readiness = input.readiness;
    if (!isObject(readiness) || !isText(readiness.state)
      || !Array.isArray(readiness.missingNames)
      || !readiness.missingNames.every(isText)) errors.push('readiness_invalid');
  }
  if (!isText(input.reference)) errors.push('reference_invalid');
  if (input.tier !== undefined && !isText(input.tier)) errors.push('tier_invalid');
  if (!Number.isInteger(input.amountKobo) || input.amountKobo <= 0) {
    errors.push('amount_kobo_invalid');
  }
  if (input.currency !== 'NGN') errors.push('currency_invalid');
  if (input.verifyStatus !== undefined && !isText(input.verifyStatus)) {
    errors.push('verify_status_invalid');
  }
  if (input.entitlementGrantCount !== undefined && !isCount(input.entitlementGrantCount)) {
    errors.push('entitlement_grant_count_invalid');
  }
  if (input.webhookEvents !== undefined) {
    const events = input.webhookEvents;
    if (!Array.isArray(events) || !events.every((event) => isObject(event)
      && isText(event.type) && isCount(event.grantCount))) {
      errors.push('webhook_events_invalid');
    }
  }
  for (const field of ['replayResult', 'forgeryResult', 'refundResult', 'disputeResult']) {
    if (input[field] !== undefined && !isText(input[field])) errors.push(`${field}_invalid`);
  }
  if (input.reconciliation !== undefined) {
    const rec = input.reconciliation;
    if (!isObject(rec) || !['checked', 'joined', 'orphans', 'unexplained']
      .every((field) => isCount(rec[field]))) errors.push('reconciliation_invalid');
  }
  if (input.mail !== undefined) {
    if (!Array.isArray(input.mail) || !input.mail.every((item) => isObject(item)
      && isText(item.template) && isText(item.retryKey))) errors.push('mail_invalid');
  }
  const steps = input.steps === undefined ? [] : input.steps;
  if (!Array.isArray(steps)) {
    errors.push('steps_invalid');
  } else {
    const seen = new Set();
    for (const step of steps) {
      if (!isObject(step) || !Number.isInteger(step.step)
        || step.step < 1 || step.step > 10
        || !isDateText(step.at) || !isText(step.result)) {
        errors.push('step_invalid');
      } else if (seen.has(step.step)) {
        errors.push(`step_duplicate:${step.step}`);
      } else {
        seen.add(step.step);
      }
    }
  }
  if (errors.length > 0) return { ok: false, errors };

  // The verdict is computed here, never supplied by the caller, so an
  // initialized checkout cannot be recorded as a paid proof.
  const verdictReasons = [];
  if (input.keyMode === 'live') verdictReasons.push('live_mode_outside_test_proof');
  else if (input.keyMode !== 'test') verdictReasons.push('key_mode_not_test');
  if (input.verifyStatus !== 'success') verdictReasons.push('verify_not_success');
  if (input.entitlementGrantCount !== 1) {
    verdictReasons.push('entitlement_grant_count_not_one');
  }
  if (input.reconciliation === undefined) verdictReasons.push('reconciliation_missing');
  else if (input.reconciliation.unexplained !== 0) {
    verdictReasons.push('reconciliation_unexplained_not_zero');
  }
  // Counts must agree with each other, and paid needs dated step
  // evidence: a verdict computed from claims alone proves nothing.
  if (steps.length === 0) verdictReasons.push('steps_missing');
  if (input.reconciliation !== undefined) {
    const rec = input.reconciliation;
    if (rec.checked < 1 || rec.joined > rec.checked || rec.orphans > rec.checked
      || rec.unexplained > rec.checked || rec.joined + rec.orphans > rec.checked) {
      verdictReasons.push('reconciliation_inconsistent');
    }
  }
  if (input.webhookEvents !== undefined) {
    const granted = input.webhookEvents.reduce((sum, event) => sum + event.grantCount, 0);
    if (granted !== input.entitlementGrantCount) {
      verdictReasons.push('webhook_grant_count_inconsistent');
    }
  }

  // Rebuild nested objects from allowlisted fields only, so nothing
  // unlisted can ride into the kept record even if a check is missed.
  const pick = (item, field) => Object.fromEntries(
    [...NESTED_FIELDS[field]]
      .filter((key) => item[key] !== undefined)
      .map((key) => [key, structuredClone(item[key])]),
  );
  const record = { schema: 'paystack-proof-record-v1' };
  for (const field of TOP_FIELDS) {
    if (input[field] === undefined) continue;
    if (field in NESTED_FIELDS) {
      record[field] = Array.isArray(input[field])
        ? input[field].map((item) => pick(item, field))
        : pick(input[field], field);
    } else {
      record[field] = structuredClone(input[field]);
    }
  }
  record.steps = steps.map((step) => pick(step, 'steps'));
  record.verdict = verdictReasons.length === 0 ? 'paid_proven' : 'not_proven';
  record.verdictReasons = verdictReasons;
  return { ok: true, record };
}
