// Lane 4663: Paystack proof security fix, stacked on lane 4650.
// Lane 4658 security probe proved contradicting evidence still read
// paid_proven, reconciliation left rows unaccounted, a failed future
// step passed, a customer name and address rode in through free text
// fields, dotted and zero width secret shapes passed, deep nesting
// threw, and error lists grew without bound.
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
  readiness: { state: 'configured', missingNames: [] },
  webhookEvents: [{ type: 'charge.success', grantCount: 1 }],
  replayResult: 'granted_nothing_twice',
  forgeryResult: 'refused',
  reconciliation: { checked: 1, joined: 1, orphans: 0, unexplained: 0 },
  steps: [{ step: 6, at: '2026-12-28T05:30:00+01:00', result: 'verify_success' }],
});

test('contradicting evidence never reads paid proven', () => {
  assert.equal(buildPaystackProofRecord(good()).record.verdict, 'paid_proven');
  const cases = [
    [{ ping: { status: 500, ok: false, count: 0, at: good().recordedAt } }, 'ping_not_ok'],
    [{ readiness: { state: 'not_ready', missingNames: ['PAYSTACK_SECRET_KEY'] } },
      'readiness_not_ready'],
    [{ readiness: { state: 'configured', missingNames: ['PAYSTACK_SECRET_KEY'] } },
      'readiness_not_ready'],
    [{ replayResult: 'double_grant' }, 'replay_not_safe'],
    [{ forgeryResult: 'accepted' }, 'forgery_not_refused'],
    [{ reconciliation: { checked: 10, joined: 1, orphans: 0, unexplained: 0 } },
      'reconciliation_inconsistent'],
    [{ steps: [{ step: 7, at: good().recordedAt, result: 'failed' }] }, 'steps_failed'],
    [{ steps: [{ step: 7, at: '2099-01-01T00:00:00Z', result: 'ok' }] },
      'step_after_recorded'],
  ];
  for (const [patch, reason] of cases) {
    const out = buildPaystackProofRecord({ ...good(), ...patch });
    assert.equal(out.ok, true, reason);
    assert.equal(out.record.verdict, 'not_proven', reason);
    assert.ok(out.record.verdictReasons.includes(reason), reason);
  }
});

test('kept text fields are token shaped, names and addresses refuse', () => {
  const cases = [
    { reference: 'Adaeze Okafor 14 Allen Avenue Ikeja' },
    { readiness: { state: 'configured', missingNames: ['Adaeze Okafor'] } },
    { readiness: { state: 'configured', missingNames: ['14 Allen Avenue'] } },
    { tier: 'Adaeze Okafor' },
    { steps: [{ step: 1, at: good().recordedAt, result: 'failed everything' }] },
    { mail: [{ template: 'payment receipt', retryKey: 'k' }] },
  ];
  for (const patch of cases) {
    const out = buildPaystackProofRecord({ ...good(), ...patch });
    assert.equal(out.ok, false);
    assert.ok(!JSON.stringify(out).includes('Adaeze'));
    assert.ok(!JSON.stringify(out).includes('Allen'));
  }
});

test('dotted and zero width secret shapes refuse without echo', () => {
  const shapes = [
    'sk.live.' + 'a'.repeat(16),
    'sk\u200b_live_' + 'b'.repeat(16),
    'sk_live\ufeff_' + 'c'.repeat(16),
  ];
  for (const shape of shapes) {
    const out = buildPaystackProofRecord({ ...good(), reference: shape });
    assert.equal(out.ok, false);
    assert.ok(!JSON.stringify(out).includes(shape));
  }
});

test('deep nesting and error floods refuse by name, never throw', () => {
  let deep = [];
  let cur = deep;
  for (let i = 0; i < 60000; i += 1) { const next = []; cur.push(next); cur = next; }
  const out = buildPaystackProofRecord({
    ...good(), readiness: { state: 'configured', missingNames: deep },
  });
  assert.equal(out.ok, false);
  assert.ok(out.errors.some((e) => e.includes('input_too_deep')));
  const flood = good();
  for (let i = 0; i < 5000; i += 1) flood[`unknown${i}`] = 1;
  const flooded = buildPaystackProofRecord(flood);
  assert.equal(flooded.ok, false);
  assert.ok(flooded.errors.length <= 101);
  assert.ok(flooded.errors.includes('errors_truncated'));
});
