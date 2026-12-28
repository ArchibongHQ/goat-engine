// Lane 4634: Paystack proof run record shape, lane 4598 slice G.
// The record is the evidence a proof run leaves behind. It must never
// carry a secret, a card, an email or a signature, and it must never
// read paid on an initialized checkout alone.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { buildPaystackProofRecord } from '../payments/proof-record.mjs';

const good = () => ({
  recordedAt: '2026-12-28T05:30:00+01:00',
  keyMode: 'test',
  keyRegisteredAt: '2026-12-16',
  ping: { status: 200, ok: true, count: 1, at: '2026-12-28T05:31:00+01:00' },
  readiness: { state: 'configured', missingNames: [] },
  reference: 'proof-jjc-20261228-001',
  tier: 'jjc',
  amountKobo: 20000,
  currency: 'NGN',
  verifyStatus: 'success',
  entitlementGrantCount: 1,
  webhookEvents: [{ type: 'charge.success', grantCount: 1 }],
  replayResult: 'granted_nothing_twice',
  forgeryResult: 'refused',
  reconciliation: { checked: 1, joined: 1, orphans: 0, unexplained: 0 },
  refundResult: 'credit_only',
  disputeResult: 'revoked',
  mail: [
    { template: 'payment_receipt', retryKey: 'payment_receipt:proof-jjc-20261228-001' },
    { template: 'pass_activated', retryKey: 'pass_activated:proof-jjc-20261228-001' },
  ],
  steps: [
    { step: 1, at: '2026-12-28T05:30:00+01:00', result: 'test_mode_named' },
    { step: 6, at: '2026-12-28T05:40:00+01:00', result: 'verify_success' },
  ],
});

test('a complete test proof reads paid proven with every field kept', () => {
  const out = buildPaystackProofRecord(good());
  assert.equal(out.ok, true);
  assert.equal(out.record.schema, 'paystack-proof-record-v1');
  assert.equal(out.record.verdict, 'paid_proven');
  assert.deepEqual(out.record.verdictReasons, []);
  assert.equal(out.record.reference, 'proof-jjc-20261228-001');
  assert.equal(out.record.amountKobo, 20000);
  assert.equal(out.record.steps.length, 2);
});

test('initialized or authorized never counts as paid', () => {
  for (const verifyStatus of ['initialized', 'authorized', 'queued', 'pending']) {
    const out = buildPaystackProofRecord({ ...good(), verifyStatus });
    assert.equal(out.ok, true, verifyStatus);
    assert.equal(out.record.verdict, 'not_proven', verifyStatus);
    assert.ok(out.record.verdictReasons.includes('verify_not_success'), verifyStatus);
  }
});

test('paid needs one grant and zero unexplained, each missing leg named', () => {
  const two = buildPaystackProofRecord({ ...good(), entitlementGrantCount: 2 });
  assert.equal(two.record.verdict, 'not_proven');
  assert.ok(two.record.verdictReasons.includes('entitlement_grant_count_not_one'));
  const zero = buildPaystackProofRecord({ ...good(), entitlementGrantCount: 0 });
  assert.ok(zero.record.verdictReasons.includes('entitlement_grant_count_not_one'));
  const unexplained = buildPaystackProofRecord({
    ...good(),
    reconciliation: { checked: 1, joined: 0, orphans: 1, unexplained: 1 },
  });
  assert.equal(unexplained.record.verdict, 'not_proven');
  assert.ok(unexplained.record.verdictReasons.includes('reconciliation_unexplained_not_zero'));
  const missing = buildPaystackProofRecord({ ...good(), reconciliation: undefined });
  assert.equal(missing.record.verdict, 'not_proven');
  assert.ok(missing.record.verdictReasons.includes('reconciliation_missing'));
});

test('live mode never proves the test run and names the gate', () => {
  const out = buildPaystackProofRecord({ ...good(), keyMode: 'live' });
  assert.equal(out.ok, true);
  assert.equal(out.record.verdict, 'not_proven');
  assert.ok(out.record.verdictReasons.includes('live_mode_outside_test_proof'));
  const unknown = buildPaystackProofRecord({ ...good(), keyMode: 'unknown' });
  assert.ok(unknown.record.verdictReasons.includes('key_mode_not_test'));
});

test('secret shaped values are refused and never echoed', () => {
  const shapes = [
    'sk_live_' + 'a'.repeat(24),
    'sk_test_' + 'b'.repeat(24),
    'pk_live_' + 'c'.repeat(24),
    'Bearer ' + 'd'.repeat(24),
    '4111 1111 1111 1111',
    'someone@example.com',
  ];
  for (const shape of shapes) {
    const out = buildPaystackProofRecord({ ...good(), reference: shape });
    assert.equal(out.ok, false, shape.slice(0, 8));
    assert.ok(!JSON.stringify(out).includes(shape), 'refused value must not echo');
  }
  const nested = buildPaystackProofRecord({
    ...good(),
    mail: [{ template: 'payment_receipt', retryKey: 'sk_test_' + 'e'.repeat(24) }],
  });
  assert.equal(nested.ok, false);
  assert.ok(!JSON.stringify(nested).includes('eeee'));
});

test('forbidden field names and unknown fields are refused by name', () => {
  for (const field of ['secretKey', 'webhookSignature', 'cardNumber', 'authorizationCode', 'customerEmail', 'bankAccountNumber', 'sessionToken']) {
    const out = buildPaystackProofRecord({ ...good(), [field]: 'x' });
    assert.equal(out.ok, false, field);
    assert.ok(out.errors.some((e) => e.includes(field)), field);
  }
  const unknown = buildPaystackProofRecord({ ...good(), note: 'hello' });
  assert.equal(unknown.ok, false);
  assert.ok(unknown.errors.some((e) => e.includes('note')));
});

test('malformed shapes refuse instead of recording a guess', () => {
  const cases = [
    { ...good(), amountKobo: 200.5 },
    { ...good(), amountKobo: 0 },
    { ...good(), amountKobo: -20000 },
    { ...good(), currency: 'USD' },
    { ...good(), recordedAt: 'not a date' },
    { ...good(), keyMode: 'production' },
    { ...good(), entitlementGrantCount: 1.5 },
    { ...good(), reconciliation: { checked: 1, joined: 1, orphans: 0, unexplained: -1 } },
    { ...good(), steps: [{ step: 11, at: '2026-12-28T05:30:00+01:00', result: 'x' }] },
    { ...good(), steps: [{ step: 1, result: 'undated' }] },
    { ...good(), reference: '' },
    null,
    'proof',
  ];
  for (const input of cases) {
    const out = buildPaystackProofRecord(input);
    assert.equal(out.ok, false, JSON.stringify(input)?.slice(0, 60));
    assert.ok(Array.isArray(out.errors) && out.errors.length > 0);
  }
});

test('a step with no dated evidence is not recorded as done', () => {
  const out = buildPaystackProofRecord({ ...good(), steps: [] });
  assert.equal(out.ok, true);
  assert.deepEqual(out.record.steps, []);
  const dup = buildPaystackProofRecord({
    ...good(),
    steps: [
      { step: 1, at: '2026-12-28T05:30:00+01:00', result: 'a' },
      { step: 1, at: '2026-12-28T05:31:00+01:00', result: 'b' },
    ],
  });
  assert.equal(dup.ok, false);
});
