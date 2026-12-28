// Lane 4701, from the lane 4698 round 4 security review: a
// contradicting webhook event, an orphan only reconciliation, a
// joined personal name in a kept outcome field and a getter that
// changes its answer between scan and clone must never read as a
// paid proof or keep the name or secret shaped value.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { buildPaystackProofRecord } from '../payments/proof-record.mjs';

const good = () => ({
  recordedAt: '2026-12-28T05:00:00Z', keyMode: 'test',
  keyRegisteredAt: '2026-12-20T05:00:00Z',
  ping: { status: 200, ok: true, count: 1, at: '2026-12-28T04:59:00Z' },
  readiness: { state: 'ready', missingNames: [] },
  reference: 'proof-20261228-1', tier: 'obong-owo', amountKobo: 10000,
  currency: 'NGN', verifyStatus: 'success', entitlementGrantCount: 1,
  webhookEvents: [{ type: 'charge.success', grantCount: 1 }],
  replayResult: 'deduped', forgeryResult: 'refused',
  reconciliation: { checked: 1, joined: 1, orphans: 0, unexplained: 0 },
  steps: [{ step: 1, at: '2026-12-28T04:58:00Z', result: 'passed' }],
});

test('contradicting webhook events never prove, whatever the grant', () => {
  for (const type of ['charge.failed', 'refund.processed', 'refund.success',
    'charge.dispute.create', 'transfer.failed']) {
    const out = buildPaystackProofRecord({
      ...good(), webhookEvents: [{ type, grantCount: 1 }],
    });
    assert.equal(out.record.verdict, 'not_proven', type);
    assert.ok(out.record.verdictReasons.includes('webhook_contradicts_payment'), type);
  }
  const mixed = buildPaystackProofRecord({
    ...good(),
    webhookEvents: [
      { type: 'charge.success', grantCount: 1 },
      { type: 'refund.processed', grantCount: 0 },
    ],
  });
  assert.equal(mixed.record.verdict, 'not_proven');
  assert.ok(mixed.record.verdictReasons.includes('webhook_contradicts_payment'));
  assert.equal(buildPaystackProofRecord(good()).record.verdict, 'paid_proven');
});

test('orphan only reconciliation never proves', () => {
  for (const reconciliation of [
    { checked: 1, joined: 0, orphans: 1, unexplained: 0 },
    { checked: 2, joined: 1, orphans: 1, unexplained: 0 },
    { checked: 2, joined: 0, orphans: 2, unexplained: 0 },
  ]) {
    const out = buildPaystackProofRecord({ ...good(), reconciliation });
    assert.equal(out.record.verdict, 'not_proven', JSON.stringify(reconciliation));
    assert.ok(out.record.verdictReasons.includes('reconciliation_not_joined'));
  }
});

test('a joined name in a kept outcome field is never kept verbatim', () => {
  const name = 'john-doe-lagos';
  const patches = [
    { verifyStatus: name }, { replayResult: name }, { forgeryResult: name },
    { refundResult: name }, { disputeResult: name },
    { readiness: { state: name, missingNames: [] } },
    { steps: [{ step: 1, at: '2026-12-28T04:58:00Z', result: name }] },
  ];
  for (const patch of patches) {
    const out = buildPaystackProofRecord({ ...good(), ...patch });
    assert.equal(out.ok, true, JSON.stringify(patch));
    assert.equal(out.record.verdict, 'not_proven', JSON.stringify(patch));
    assert.ok(!JSON.stringify(out.record).includes('john'), JSON.stringify(patch));
  }
});

test('a getter cannot change its answer between scan and clone', () => {
  const input = good();
  let reads = 0;
  Object.defineProperty(input, 'reference', {
    enumerable: true,
    get() { reads += 1; return reads < 4 ? 'proof-20261228-1' : 'sk_live_12345678abcd'; },
  });
  const out = buildPaystackProofRecord(input);
  assert.ok(!JSON.stringify(out).includes('sk_live'), 'secret shaped value never kept or echoed');
  if (out.ok) assert.equal(out.record.reference, 'proof-20261228-1');
});

test('cyclic and deep input still refuse by name, never throw', () => {
  const cyclic = good();
  cyclic.self = cyclic;
  const out = buildPaystackProofRecord(cyclic);
  assert.equal(out.ok, false);
  assert.ok(out.errors.some((e) => e.includes('cyclic')));
  const deep = good();
  let nest = 'x';
  for (let n = 0; n < 60; n += 1) nest = [nest];
  deep.readiness = { state: 'ready', missingNames: nest };
  const deepOut = buildPaystackProofRecord(deep);
  assert.equal(deepOut.ok, false);
  assert.ok(deepOut.errors.some((e) => e.includes('input_too_deep')));
});
