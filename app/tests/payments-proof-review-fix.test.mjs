// Lane 4650: Paystack proof review fix, stacked on lane 4641.
// Lane 4646 fresh review proved nested personal data rode into the
// record, paid_proven passed with no steps or inconsistent counts,
// a secret shaped key echoed in errors, split secrets and dotted
// cards passed, future dates passed, and cyclic input threw.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { buildPaystackProofRecord } from '../payments/proof-record.mjs';

const good = () => ({
  recordedAt: '2026-12-28T05:30:00+01:00',
  keyMode: 'test',
  reference: 'proof-jjc-20261228-001',
  tier: 'jjc',
  amountKobo: 20000,
  currency: 'NGN',
  verifyStatus: 'success',
  entitlementGrantCount: 1,
  ping: { status: 200, ok: true, count: 1, at: '2026-12-28T05:31:00+01:00' },
  webhookEvents: [{ type: 'charge.success', grantCount: 1 }],
  reconciliation: { checked: 1, joined: 1, orphans: 0, unexplained: 0 },
  mail: [{ template: 'payment_receipt', retryKey: 'payment_receipt:proof-jjc-20261228-001' }],
  steps: [{ step: 6, at: '2026-12-28T05:40:00+01:00', result: 'verify_success' }],
});

test('nested unknown fields refuse, personal data never rides in', () => {
  const cases = [
    { ...good(), ping: { ...good().ping, customer: { name: 'Ada Lovelace', address: '1 Street' } } },
    { ...good(), ping: { ...good().ping, authCode: '123456' } },
    { ...good(), ping: { ...good().ping, note: 'bank acct 0123456789' } },
    { ...good(), reconciliation: { ...good().reconciliation, extra: 1 } },
    { ...good(), mail: [{ template: 'payment_receipt', retryKey: 'k', to: 'x' }] },
    { ...good(), steps: [{ step: 6, at: good().recordedAt, result: 'ok', by: 'someone' }] },
    { ...good(), webhookEvents: [{ type: 'charge.success', grantCount: 1, data: {} }] },
  ];
  for (const input of cases) {
    const out = buildPaystackProofRecord(input);
    assert.equal(out.ok, false);
    assert.ok(!JSON.stringify(out).includes('Ada Lovelace'));
    assert.ok(!JSON.stringify(out).includes('0123456789'));
  }
});

test('paid proven needs dated steps and consistent counts', () => {
  const noSteps = buildPaystackProofRecord({ ...good(), steps: [] });
  assert.equal(noSteps.record.verdict, 'not_proven');
  assert.ok(noSteps.record.verdictReasons.includes('steps_missing'));
  const absent = buildPaystackProofRecord({ ...good(), steps: undefined });
  assert.ok(absent.record.verdictReasons.includes('steps_missing'));
  const recon = buildPaystackProofRecord({
    ...good(), reconciliation: { checked: 0, joined: 0, orphans: 999, unexplained: 0 },
  });
  assert.equal(recon.record.verdict, 'not_proven');
  assert.ok(recon.record.verdictReasons.includes('reconciliation_inconsistent'));
  const webhook = buildPaystackProofRecord({
    ...good(), webhookEvents: [{ type: 'charge.success', grantCount: 99 }],
  });
  assert.equal(webhook.record.verdict, 'not_proven');
  assert.ok(webhook.record.verdictReasons.includes('webhook_grant_count_inconsistent'));
  assert.equal(buildPaystackProofRecord(good()).record.verdict, 'paid_proven');
});

test('secret shaped keys and split shapes refuse without echo', () => {
  const key = 'sk_test_' + 'A'.repeat(16);
  const byKey = buildPaystackProofRecord({ ...good(), [key]: 'x' });
  assert.equal(byKey.ok, false);
  assert.ok(!JSON.stringify(byKey).includes(key));
  for (const shape of ['sk test ' + 'B'.repeat(16), '4111.1111.1111.1111', '0123456789']) {
    const out = buildPaystackProofRecord({ ...good(), tier: shape });
    assert.equal(out.ok, false, shape.slice(0, 6));
    assert.ok(!JSON.stringify(out).includes(shape));
  }
});

test('future dated and cyclic input refuse by name, never throw', () => {
  const future = buildPaystackProofRecord({
    ...good(), recordedAt: '2999-01-01',
    steps: [{ step: 1, at: '2999-01-01', result: 'ok' }],
  });
  assert.equal(future.ok, false);
  const cyclic = good();
  cyclic.ping.self = cyclic.ping;
  const out = buildPaystackProofRecord(cyclic);
  assert.equal(out.ok, false);
  assert.ok(out.errors.some((e) => e.includes('cyclic')));
});
