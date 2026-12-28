// Lane 4727, from the lane 4723 round 6 review: invalid calendar
// dates rolled over in Date.parse and still proved, and a dispute
// result of resolved still proved though resolved can close against
// the merchant.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { buildPaystackProofRecord } from '../payments/proof-record.mjs';

const base = () => ({
  recordedAt: '2026-12-28T05:00:00Z', keyMode: 'test',
  reference: 'proof-run-1', amountKobo: 10000, currency: 'NGN',
  verifyStatus: 'success', entitlementGrantCount: 1,
  webhookEvents: [{ type: 'charge.success', grantCount: 1 }],
  reconciliation: { checked: 1, joined: 1, orphans: 0, unexplained: 0 },
  steps: [{ step: 1, at: '2026-12-28T04:00:00Z', result: 'passed' }],
});

test('invalid calendar dates refuse in every date field, no echo', () => {
  const bad = ['2026-02-31', '2026-02-29', '2026-04-31', '2026-06-31',
    '2026-11-31', '2100-02-29', '2026-02-30T05:00:00Z'];
  for (const date of bad) {
    for (const input of [
      { ...base(), recordedAt: date },
      { ...base(), steps: [{ step: 1, at: date, result: 'passed' }] },
      { ...base(), ping: { status: 200, ok: true, count: 1, at: date } },
      { ...base(), keyRegisteredAt: date },
    ]) {
      const out = buildPaystackProofRecord(input);
      assert.equal(out.ok, false, date);
      assert.ok(!JSON.stringify(out).includes(date), date);
    }
  }
  // Real calendar dates still pass, leap day and month ends included.
  for (const date of ['2028-02-29', '2026-02-28', '2026-04-30',
    '2026-01-31', '2000-02-29'.replace('2000', '2028')]) {
    const out = buildPaystackProofRecord({
      ...base(),
      recordedAt: `${date}T05:00:00Z`,
      steps: [{ step: 1, at: `${date}T04:00:00Z`, result: 'passed' }],
    });
    assert.equal(out.ok, true, date);
    assert.equal(out.record.verdict, 'paid_proven', date);
  }
});

test('dispute result resolved reads not proven, safe results prove', () => {
  const out = buildPaystackProofRecord({ ...base(), disputeResult: 'resolved' });
  assert.equal(out.ok, true);
  assert.equal(out.record.verdict, 'not_proven');
  assert.ok(out.record.verdictReasons.includes('dispute_reverses_payment'));
  // Resolved is a known outcome, kept by name, never hidden.
  assert.equal(out.record.disputeResult, 'resolved');
  for (const safe of ['revoked', 'won', 'none', 'not_applicable']) {
    const kept = buildPaystackProofRecord({ ...base(), disputeResult: safe });
    assert.equal(kept.record.verdict, 'paid_proven', safe);
  }
});
