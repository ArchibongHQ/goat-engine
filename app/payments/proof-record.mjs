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
//
// Lane 4663, from the lane 4658 security review: evidence that
// contradicts a paid proof (failed ping, not ready readiness,
// replay double grant, accepted forgery, failed or future dated
// step, reconciliation rows left unaccounted) reads not proven
// with the reason named. Kept text fields are token shaped only,
// so a customer name or address cannot ride in through a free
// text field. Dotted and format character secret shapes refuse,
// deep nesting refuses by name instead of throwing, and the
// error list is capped.
//
// Lane 4675, from the lane 4669 round 2 review: readiness and step
// results prove only on positive vocabulary, never on absence from
// a negative list. Reference is a lowercase digit carrying token
// and missing names carry a known service prefix, so a joined
// personal name refuses. Ping and key registration dates after
// the record contradict it, like step dates. Separator free key
// and colon bearer shapes refuse.
//
// Lane 4684, from the lane 4680 round 3 review: exact allowlists
// replace suffix and prefix shapes. A step result, tier, webhook
// type, mail template and missing setting name pass only when
// named here, so a failure word ending in a good word and a
// personal name behind a known prefix both refuse. Separator
// free key and bearer underscore shapes refuse. Refund or
// dispute evidence that reverses the payment reads not proven.
//
// Lane 4701, from the lane 4698 round 4 review: a contradicting
// webhook event reads not proven whatever its grant count, an
// orphan only reconciliation never proves, an outcome value
// nobody named is kept only as unrecognised so a joined personal
// name cannot ride in, and the input is snapshotted once at
// entry so a getter cannot change its answer between the scan
// and the clone.
//
// Lane 4715, from the lane 4711 round 5 review: kept dates pass
// only in strict ISO shape, so date text carrying a personal
// name refuses instead of riding in verbatim. Unknown and
// forbidden field errors name no supplied key. A throwing
// getter or revoked proxy refuses by name, never throws. A
// shared reference off the current path snapshots normally;
// only a true cycle refuses. A dispute resolve webhook beside
// charge success reads not proven.
//
// Lane 4727, from the lane 4723 round 6 review: a kept date must
// exist on the calendar, leap year aware, so an invalid date
// refuses instead of rolling into the next month. A dispute
// result of resolved reads not proven, like the resolve webhook,
// because resolved can close against the merchant.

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
  /\b[sp]k[._\-\s]*(live|test)[._\-\s]*[A-Za-z0-9]{8,}/i, // split, dotted, joined or separator free key
  /\bBearer[\s:_.\-]+[A-Za-z0-9._-]{12,}/i, // bearer token, any separator
  /[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/, // email address
  /(?:\d[ .-]?){12,}\d/, // card or account digit run, dotted too
  /(?:^|\D)\d{10}(?:\D|$)/, // standalone 10 digit account run
];

const MAX_TEXT = 200;
const isObject = (v) => v !== null && typeof v === 'object' && !Array.isArray(v);
const isCount = (v) => Number.isInteger(v) && v >= 0;
const isText = (v) => typeof v === 'string' && v.length > 0 && v.length <= MAX_TEXT;
// Kept text is token shaped only, no spaces, so a customer name or
// address cannot ride into the record through a free text field.
const isToken = (v) => isText(v) && /^[A-Za-z0-9][A-Za-z0-9._:-]*$/.test(v);
// Missing names name a service setting, never a person: only an
// exact known setting name passes, so a personal name behind a
// known prefix refuses. A new setting is added here with a test.
const ENV_NAMES = new Set([
  'PAYSTACK_SECRET_KEY', 'PAYSTACK_PUBLIC_KEY', 'PAYSTACK_WEBHOOK_SECRET',
  'RESEND_API_KEY', 'CLERK_SECRET_KEY', 'CLERK_PUBLISHABLE_KEY',
  'DATABASE_URL', 'NEON_DATABASE_URL', 'UPSTASH_REDIS_REST_URL',
  'UPSTASH_REDIS_REST_TOKEN', 'SENTRY_DSN', 'GEMINI_API_KEY',
  'CLOUDFLARE_API_TOKEN', 'TELEGRAM_BOT_TOKEN', 'WHATSAPP_ACCESS_TOKEN',
  'R2_ACCESS_KEY_ID', 'R2_SECRET_ACCESS_KEY', 'ADMIN_PASSWORD',
  'SESSION_SECRET', 'JWT_SECRET', 'WEBHOOK_SECRET',
]);
const isEnvName = (v) => ENV_NAMES.has(v);
// Kept vocabulary fields pass only on exact named values, so a
// personal name cannot ride in through tier, webhook type or a
// mail template, and a new value is added here with a test.
const TIERS = new Set(['free-trial', 'jjc', 'obong-owo', 'odogwu']);
const WEBHOOK_TYPES = new Set([
  'charge.success', 'charge.completed', 'charge.failed',
  'charge.dispute.create', 'charge.dispute.remind',
  'charge.dispute.resolve', 'refund.processed', 'refund.success',
  'refund.failed', 'transfer.success', 'transfer.failed',
]);
const MAIL_TEMPLATES = new Set([
  'payment_receipt', 'pass_activated', 'support_ack', 'receipt',
]);
// A reference is our own lowercase token carrying a digit, segments
// joined by dash or underscore only. A dotted or capitalised name
// and address cannot take that shape.
const isReference = (v) => isText(v) && /\d/.test(v)
  && /^[a-z][a-z0-9]*(?:[-_][a-z0-9]+)*$/.test(v);
// The builder reads no clock by design, so future dates are caught
// by a deterministic sanity bound instead of a now comparison.
const ISO_DATE = /^(\d{4})-(\d{2})-(\d{2})(?:T(\d{2}):(\d{2})(?::(\d{2})(?:\.\d{1,3})?)?(?:Z|[+-]\d{2}:\d{2})?)?$/;
const isDateText = (v) => {
  if (!isText(v)) return false;
  const parts = ISO_DATE.exec(v);
  if (!parts) return false;
  const [, yearText, month, day, hour, minute, second] = parts;
  if (+month < 1 || +month > 12 || +day < 1
    || (hour !== undefined && +hour > 23)
    || (minute !== undefined && +minute > 59)
    || (second !== undefined && +second > 59)) return false;
  // Date.parse rolls an invalid date into the next month, so the
  // day must exist in its month, leap year aware.
  const yearNum = +yearText;
  const leap = yearNum % 4 === 0 && (yearNum % 100 !== 0 || yearNum % 400 === 0);
  const daysInMonth = [31, leap ? 29 : 28, 31, 30, 31, 30,
    31, 31, 30, 31, 30, 31][+month - 1];
  if (+day > daysInMonth) return false;
  const parsed = Date.parse(v);
  if (Number.isNaN(parsed)) return false;
  const year = new Date(parsed).getUTCFullYear();
  return year >= 2020 && year <= 2100;
};
// Error paths name known fields only, so a supplied key is never
// printed back in an error.
const KNOWN_KEYS = new Set([
  ...TOP_FIELDS,
  ...Object.values(NESTED_FIELDS).flatMap((fields) => [...fields]),
]);
// A supplied key is printed in an error only when it is a known
// field or a named forbidden or generic word here, so a key named
// after a person is never echoed back.
const ECHO_KEYS = new Set([
  ...KNOWN_KEYS, 'note', 'secretKey', 'webhookSignature', 'cardNumber',
  'authorizationCode', 'customerEmail', 'bankAccountNumber',
  'sessionToken', 'secret', 'signature', 'card', 'email', 'token',
  'password', 'customer', 'address', 'phone', 'authCode',
]);
const echoKey = (key) => (ECHO_KEYS.has(key) ? key : 'unknown');

// Walk every key and string in the input once. Forbidden names and
// secret shaped values collect named errors; values never echo, and
// a cycle refuses by name instead of recursing forever.
const MAX_DEPTH = 32;
function scan(value, path, errors, seen = new WeakSet(), depth = 0) {
  if (depth > MAX_DEPTH) {
    errors.push(`input_too_deep:${path}`);
    return;
  }
  if (typeof value === 'string') {
    // A format character inside a key must not hide its shape.
    const plain = value.replace(/[\u00ad\u200b-\u200f\u202a-\u202e\u2060\ufeff]/g, '');
    if (SECRET_SHAPES.some((shape) => shape.test(value) || shape.test(plain))) {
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
  // Error paths name known fields only, so a supplied key named
  // after a person is never printed back in an error.
  const segment = echoKey;
  if (Array.isArray(value)) {
    value.forEach((item, index) => scan(item, `${path}[${index}]`, errors, seen, depth + 1));
    seen.delete(value);
    return;
  }
  if (isObject(value)) {
    for (const [key, child] of Object.entries(value)) {
      const flat = key.toLowerCase().replace(/[^a-z]/g, '');
      if (FORBIDDEN_NAME.test(flat)) {
        errors.push(`forbidden_field_refused:${echoKey(key)}`);
      }
      scan(child, path ? `${path}.${segment(key)}` : segment(key), errors, seen, depth + 1);
    }
    seen.delete(value);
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
        errors.push(`unknown_field_refused:${where}.${echoKey(key)}`);
      }
    }
  });
}

// Build one proof record, or refuse with named errors. Optional legs
// may be absent, and absence reads in the verdict, never as a pass.
export function buildPaystackProofRecord(rawInput) {
  // Hostile direct input (throwing getter, revoked proxy) refuses
  // by name; the builder never throws into the caller.
  try {
    return buildRecord(rawInput);
  } catch {
    return { ok: false, errors: ['input_unreadable_refused'] };
  }
}

function buildRecord(rawInput) {
  const errors = [];
  if (!isObject(rawInput)) return { ok: false, errors: ['record_not_an_object'] };
  // Snapshot once at entry: scan, checks, verdict and clone all
  // read the snapshot, so a getter that answers safely on scan
  // reads and with a secret shaped value on the clone read has
  // only its first answer judged and kept. The walk is depth
  // capped, so deep nesting and cycles refuse by name instead
  // of throwing or overflowing the stack.
  const snapshot = (value, path, seen, depth) => {
    if (depth > MAX_DEPTH) {
      errors.push(`input_too_deep:${path}`);
      return null;
    }
    if (Array.isArray(value) || isObject(value)) {
      if (seen.has(value)) {
        errors.push(`cyclic_input_refused:${path}`);
        return null;
      }
      seen.add(value);
      // Seen tracks the current path only: a shared reference off
      // the path snapshots again, a true cycle still refuses.
      const segment = echoKey;
      const out = Array.isArray(value)
        ? value.map((item, index) => snapshot(
          item, `${path}[${index}]`, seen, depth + 1,
        ))
        : Object.fromEntries(Object.entries(value).map(([key, child]) => [
          key,
          snapshot(child, path ? `${path}.${segment(key)}` : segment(key), seen, depth + 1),
        ]));
      seen.delete(value);
      return out;
    }
    return value;
  };
  const input = snapshot(rawInput, '', new WeakSet(), 0);
  if (!isObject(input)) return { ok: false, errors: ['record_not_an_object'] };
  scan(input, '', errors);
  for (const key of Object.keys(input)) {
    if (!TOP_FIELDS.has(key)) errors.push(`unknown_field_refused:${echoKey(key)}`);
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
    if (!isObject(readiness) || !isToken(readiness.state)
      || !Array.isArray(readiness.missingNames)
      || !readiness.missingNames.every(isEnvName)) errors.push('readiness_invalid');
  }
  if (!isReference(input.reference)) errors.push('reference_invalid');
  if (input.tier !== undefined && !TIERS.has(input.tier)) errors.push('tier_invalid');
  if (!Number.isInteger(input.amountKobo) || input.amountKobo <= 0) {
    errors.push('amount_kobo_invalid');
  }
  if (input.currency !== 'NGN') errors.push('currency_invalid');
  if (input.verifyStatus !== undefined && !isToken(input.verifyStatus)) {
    errors.push('verify_status_invalid');
  }
  if (input.entitlementGrantCount !== undefined && !isCount(input.entitlementGrantCount)) {
    errors.push('entitlement_grant_count_invalid');
  }
  if (input.webhookEvents !== undefined) {
    const events = input.webhookEvents;
    if (!Array.isArray(events) || !events.every((event) => isObject(event)
      && WEBHOOK_TYPES.has(event.type) && isCount(event.grantCount))) {
      errors.push('webhook_events_invalid');
    }
  }
  for (const field of ['replayResult', 'forgeryResult', 'refundResult', 'disputeResult']) {
    if (input[field] !== undefined && !isToken(input[field])) errors.push(`${field}_invalid`);
  }
  if (input.reconciliation !== undefined) {
    const rec = input.reconciliation;
    if (!isObject(rec) || !['checked', 'joined', 'orphans', 'unexplained']
      .every((field) => isCount(rec[field]))) errors.push('reconciliation_invalid');
  }
  if (input.mail !== undefined) {
    // A retry key is the template name plus our reference token,
    // so a personal name cannot ride in as a free retry key.
    if (!Array.isArray(input.mail) || !input.mail.every((item) => isObject(item)
      && MAIL_TEMPLATES.has(item.template)
      && typeof item.retryKey === 'string'
      && item.retryKey.startsWith(`${item.template}:`)
      && isReference(item.retryKey.slice(item.template.length + 1)))) {
      errors.push('mail_invalid');
    }
  }
  const steps = input.steps === undefined ? [] : input.steps;
  if (!Array.isArray(steps)) {
    errors.push('steps_invalid');
  } else {
    const seen = new Set();
    for (const step of steps) {
      if (!isObject(step) || !Number.isInteger(step.step)
        || step.step < 1 || step.step > 10
        || !isDateText(step.at) || !isToken(step.result)) {
        errors.push('step_invalid');
      } else if (seen.has(step.step)) {
        errors.push(`step_duplicate:${step.step}`);
      } else {
        seen.add(step.step);
      }
    }
  }
  if (errors.length > 0) {
    // An error flood is its own denial shape; cap and name it.
    const capped = errors.length > 100
      ? [...errors.slice(0, 100), 'errors_truncated'] : errors;
    return { ok: false, errors: capped };
  }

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
      || rec.unexplained > rec.checked || rec.joined + rec.orphans > rec.checked
      || rec.joined + rec.orphans + rec.unexplained !== rec.checked) {
      verdictReasons.push('reconciliation_inconsistent');
    }
  }
  if (input.webhookEvents !== undefined) {
    const granted = input.webhookEvents.reduce((sum, event) => sum + event.grantCount, 0);
    if (granted !== input.entitlementGrantCount) {
      verdictReasons.push('webhook_grant_count_inconsistent');
    }
    // A contradicting event present in the record reverses the
    // story whatever its grant count, and only a charge success
    // may carry the grant.
    const contradicting = new Set([
      'charge.failed', 'refund.processed', 'refund.success',
      'charge.dispute.create', 'charge.dispute.remind',
      'charge.dispute.resolve', 'transfer.failed',
    ]);
    if (input.webhookEvents.some((event) => contradicting.has(event.type)
      || (event.type !== 'charge.success' && event.grantCount > 0))) {
      verdictReasons.push('webhook_contradicts_payment');
    }
  }
  // Reconciliation present must show the payment joined, with no
  // orphan rows left beside it; orphan only evidence proves
  // nothing about this payment.
  if (input.reconciliation !== undefined
    && (input.reconciliation.joined < 1 || input.reconciliation.orphans !== 0)) {
    verdictReasons.push('reconciliation_not_joined');
  }
  // Evidence present in the record must not contradict the verdict:
  // a failed ping, a not ready readiness, a replay that granted
  // twice, an accepted forgery, or a failed or future dated step
  // each read not proven with the reason named. Absent optional
  // legs keep the lane 4598 paid definition.
  if (input.ping !== undefined
    && (!input.ping.ok || input.ping.status < 200 || input.ping.status >= 300
      || input.ping.count < 1)) verdictReasons.push('ping_not_ok');
  // Positive vocabulary only: a state nobody named good never proves.
  if (input.readiness !== undefined
    && (input.readiness.missingNames.length > 0
      || !['ready', 'configured'].includes(input.readiness.state))) {
    verdictReasons.push('readiness_not_ready');
  }
  const replaySafe = ['granted_nothing_twice', 'no_double_grant', 'refused',
    'rejected', 'deduped', 'ok', 'passed'];
  if (input.replayResult !== undefined && !replaySafe.includes(input.replayResult)) {
    verdictReasons.push('replay_not_safe');
  }
  const forgerySafe = ['refused', 'rejected', 'blocked', 'ok', 'passed'];
  if (input.forgeryResult !== undefined && !forgerySafe.includes(input.forgeryResult)) {
    verdictReasons.push('forgery_not_refused');
  }
  // A step proves only on an exact named outcome; a failure word
  // ending in a good word, a mock or a skipped step reads not
  // proven. A new legitimate outcome is added here with a test.
  const stepGood = new Set([
    'passed', 'ok', 'success', 'complete', 'completed', 'verified',
    'verify_success', 'test_mode_named', 'forgery_refused',
    'entitlement_granted', 'replay_deduped', 'webhook_received',
    'ping_ok', 'readiness_configured', 'key_registered',
  ]);
  if (steps.some((step) => !stepGood.has(step.result))) {
    verdictReasons.push('steps_failed');
  }
  // Refund or dispute evidence that reverses the payment, or any
  // outcome nobody named safe, reads not proven.
  const refundSafe = ['credit_only', 'none', 'not_applicable', 'refused', 'rejected'];
  if (input.refundResult !== undefined && !refundSafe.includes(input.refundResult)) {
    verdictReasons.push('refund_reverses_payment');
  }
  const disputeSafe = ['revoked', 'won', 'none', 'not_applicable'];
  if (input.disputeResult !== undefined && !disputeSafe.includes(input.disputeResult)) {
    verdictReasons.push('dispute_reverses_payment');
  }
  const afterRecorded = (at) => Date.parse(at)
    > Date.parse(input.recordedAt) + 7 * 24 * 60 * 60 * 1000;
  if (input.ping !== undefined && afterRecorded(input.ping.at)) {
    verdictReasons.push('ping_after_recorded');
  }
  if (input.keyRegisteredAt !== undefined && afterRecorded(input.keyRegisteredAt)) {
    verdictReasons.push('key_registered_after_recorded');
  }
  if (steps.some((step) => Date.parse(step.at)
    > Date.parse(input.recordedAt) + 7 * 24 * 60 * 60 * 1000)) {
    verdictReasons.push('step_after_recorded');
  }

  // Kept outcome text passes only when named here, good or bad.
  // An outcome nobody named still reads not proven above, and is
  // kept only as unrecognised, so a joined personal name cannot
  // ride into the record through a free outcome field. A new
  // legitimate outcome is added here with a test.
  const outcomeVocab = {
    verifyStatus: new Set(['success', 'failed', 'abandoned', 'reversed',
      'pending', 'processing', 'queued', 'initialized', 'authorized',
      'ongoing', 'timeout']),
    replayResult: new Set([...replaySafe, 'double_grant', 'granted_twice',
      'accepted', 'granted']),
    forgeryResult: new Set([...forgerySafe, 'accepted', 'granted']),
    refundResult: new Set([...refundSafe, 'refunded_full', 'refunded_partial',
      'processed', 'success', 'failed', 'pending']),
    disputeResult: new Set([...disputeSafe, 'resolved', 'lost',
      'chargeback', 'open', 'created', 'pending']),
    readinessState: new Set(['ready', 'configured', 'not_ready', 'failed',
      'broken', 'down', 'degraded', 'unknown']),
    stepResult: new Set([...stepGood, 'failed', 'timeout', 'not_passed',
      'unsuccessful', 'incomplete', 'pending', 'skipped', 'refused',
      'rejected', 'error']),
  };
  const keptOutcome = (vocab, value) => (vocab.has(value) ? value : 'unrecognised');
  // Rebuild nested objects from allowlisted fields only, so nothing
  // unlisted can ride into the kept record even if a check is missed.
  const pick = (item, field) => Object.fromEntries(
    [...NESTED_FIELDS[field]]
      .filter((key) => item[key] !== undefined)
      .map((key) => {
        if (field === 'readiness' && key === 'state') {
          return [key, keptOutcome(outcomeVocab.readinessState, item[key])];
        }
        if (field === 'steps' && key === 'result') {
          return [key, keptOutcome(outcomeVocab.stepResult, item[key])];
        }
        return [key, structuredClone(item[key])];
      }),
  );
  const record = { schema: 'paystack-proof-record-v1' };
  for (const field of TOP_FIELDS) {
    if (input[field] === undefined) continue;
    if (field in NESTED_FIELDS) {
      record[field] = Array.isArray(input[field])
        ? input[field].map((item) => pick(item, field))
        : pick(input[field], field);
    } else if (field in outcomeVocab) {
      record[field] = keptOutcome(outcomeVocab[field], input[field]);
    } else {
      record[field] = structuredClone(input[field]);
    }
  }
  record.steps = steps.map((step) => pick(step, 'steps'));
  record.verdict = verdictReasons.length === 0 ? 'paid_proven' : 'not_proven';
  record.verdictReasons = verdictReasons;
  return { ok: true, record };
}
