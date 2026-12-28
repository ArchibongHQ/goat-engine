// Lane 4684, from the lane 4680 security review round 3: step
// results, tiers, webhook types, mail templates and missing names
// prove or pass only on exact named values, never on a good suffix
// or a known prefix. Separator free key and bearer underscore
// shapes refuse. Refund or dispute evidence that reverses the
// payment reads not proven.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { buildPaystackProofRecord } from '../payments/proof-record.mjs';

const good = () => ({
  recordedAt: '2026-12-28T05:00:00Z', keyMode: 'test',
  keyRegisteredAt: '2026-12-20T05:00:00Z',
  ping: { status: 200, ok: true, count: 1, at: '2026-12-28T04:59:00Z' },
  readiness: { state: 'configured', missingNames: [] },
  reference: 'proof-20261228-1', tier: 'jjc', amountKobo: 10000,
  currency: 'NGN', verifyStatus: 'success', entitlementGrantCount: 1,
  webhookEvents: [{ type: 'charge.success', grantCount: 1 }],
  replayResult: 'deduped', forgeryResult: 'refused',
  refundResult: 'credit_only', disputeResult: 'revoked',
  mail: [{ template: 'payment_receipt', retryKey: 'payment_receipt:proof-20261228-1' }],
  reconciliation: { checked: 1, joined: 1, orphans: 0, unexplained: 0 },
  steps: [{ step: 6, at: '2026-12-28T04:58:00Z', result: 'verify_success' }],
});

test('step result proves only on an exact named outcome', () => {
  for (const result of ['no_success', 'never_passed', 'nothing_verified',
    'zero_granted', 'double_granted', 'payment_refused', 'verify_rejected',
    'skipped_success', 'mock_success', 'simulated_passed', 'fake_verified',
    'assumed_success', 'unpaid_success', 'chargeback_granted',
    'refund_granted', 'bypassed_ok', 'skipped', 'mock', 'whatever']) {
    const out = buildPaystackProofRecord({
      ...good(), steps: [{ step: 6, at: '2026-12-28T04:58:00Z', result }],
    });
    assert.equal(out.record.verdict, 'not_proven', result);
    assert.ok(out.record.verdictReasons.includes('steps_failed'), result);
  }
  for (const result of ['passed', 'ok', 'verify_success', 'test_mode_named',
    'forgery_refused', 'entitlement_granted', 'replay_deduped']) {
    const out = buildPaystackProofRecord({
      ...good(), steps: [{ step: 6, at: '2026-12-28T04:58:00Z', result }],
    });
    assert.equal(out.record.verdict, 'paid_proven', result);
  }
});

test('personal name refuses in tier, mail and webhook type', () => {
  for (const patch of [
    { tier: 'john.doe.lagos' },
    { tier: 'john-doe' },
    { mail: [{ template: 'receipt', retryKey: 'john-doe-lagos' }] },
    { mail: [{ template: 'john_doe', retryKey: 'john_doe:proof-20261228-1' }] },
    { webhookEvents: [{ type: 'john.doe', grantCount: 1 }] },
  ]) {
    const out = buildPaystackProofRecord({ ...good(), ...patch });
    assert.equal(out.ok, false, JSON.stringify(Object.keys(patch)));
    assert.ok(!JSON.stringify(out).includes('john'), 'name never echoed');
  }
  const ok = buildPaystackProofRecord(good());
  assert.equal(ok.record.verdict, 'paid_proven');
});

test('missing names must be exact known setting names', () => {
  const spoof = buildPaystackProofRecord({
    ...good(),
    readiness: { state: 'not_ready', missingNames: ['PAYSTACK_JOHN_DOE'] },
  });
  assert.equal(spoof.ok, false);
  assert.ok(!JSON.stringify(spoof).includes('JOHN'));
  const known = buildPaystackProofRecord({
    ...good(),
    readiness: { state: 'not_ready', missingNames: ['PAYSTACK_SECRET_KEY'] },
  });
  assert.equal(known.ok, true);
  assert.equal(known.record.verdict, 'not_proven');
});

test('separator free key and bearer underscore shapes refuse', () => {
  for (const tier of ['sklive12345678abcd', 'sktest12345678abcd',
    'Bearer_abcdefghijklmnop', 'Bearer-abcdefghijklmnop']) {
    const out = buildPaystackProofRecord({ ...good(), tier });
    assert.equal(out.ok, false, tier.slice(0, 6));
    assert.ok(!JSON.stringify(out).includes('abcdefgh'), 'value never echoed');
  }
});

test('refund or dispute reversal reads not proven', () => {
  for (const [patch, reason] of [
    [{ refundResult: 'refunded_full' }, 'refund_reverses_payment'],
    [{ refundResult: 'whatever' }, 'refund_reverses_payment'],
    [{ disputeResult: 'lost' }, 'dispute_reverses_payment'],
    [{ disputeResult: 'chargeback' }, 'dispute_reverses_payment'],
  ]) {
    const out = buildPaystackProofRecord({ ...good(), ...patch });
    assert.equal(out.record.verdict, 'not_proven', reason);
    assert.ok(out.record.verdictReasons.includes(reason), reason);
  }
  const ok = buildPaystackProofRecord(good());
  assert.equal(ok.record.verdict, 'paid_proven');
});
