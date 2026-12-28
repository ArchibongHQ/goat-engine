// Lane 4675: lane 4669 round 2 bypasses. Positive vocabulary only:
// readiness and step results prove only on named good outcomes, a
// joined name cannot ride in reference or missingNames, future
// ping and key dates contradict, separator-free secret shapes refuse.
import test from 'node:test';
import assert from 'node:assert/strict';
import { buildPaystackProofRecord } from '../payments/proof-record.mjs';

const good = () => ({
  recordedAt: '2026-12-28T05:00:00Z',
  keyMode: 'test',
  keyRegisteredAt: '2026-12-27T05:00:00Z',
  ping: { status: 200, ok: true, count: 1, at: '2026-12-28T04:59:00Z' },
  readiness: { state: 'configured', missingNames: [] },
  reference: 'proof-jjc-20261228-001',
  tier: 'jjc',
  amountKobo: 20000,
  currency: 'NGN',
  verifyStatus: 'success',
  entitlementGrantCount: 1,
  webhookEvents: [{ type: 'charge.success', grantCount: 1 }],
  replayResult: 'no_double_grant',
  forgeryResult: 'refused',
  reconciliation: { checked: 1, joined: 1, orphans: 0, unexplained: 0 },
  steps: [{ step: 6, at: '2026-12-28T04:58:00Z', result: 'verify_success' }],
});

test('readiness proves only on a named good state', () => {
  for (const state of ['failed', 'broken', 'down', 'degraded', 'unknown']) {
    const out = buildPaystackProofRecord({ ...good(), readiness: { state, missingNames: [] } });
    assert.equal(out.ok, true, state);
    assert.equal(out.record.verdict, 'not_proven', state);
    assert.ok(out.record.verdictReasons.includes('readiness_not_ready'), state);
  }
  for (const state of ['ready', 'configured']) {
    const out = buildPaystackProofRecord({ ...good(), readiness: { state, missingNames: [] } });
    assert.equal(out.record.verdict, 'paid_proven', state);
  }
});

test('step result proves only on a positive outcome token', () => {
  for (const result of ['timeout', 'not_passed', 'unsuccessful', 'incomplete', 'pending', 'whatever']) {
    const out = buildPaystackProofRecord({
      ...good(), steps: [{ step: 6, at: '2026-12-28T04:58:00Z', result }],
    });
    assert.equal(out.record.verdict, 'not_proven', result);
    assert.ok(out.record.verdictReasons.includes('steps_failed'), result);
  }
  for (const result of ['passed', 'ok', 'verify_success', 'test_mode_named', 'forgery_refused']) {
    const out = buildPaystackProofRecord({
      ...good(), steps: [{ step: 6, at: '2026-12-28T04:58:00Z', result }],
    });
    assert.equal(out.record.verdict, 'paid_proven', result);
  }
});

test('joined name refuses in reference and missingNames', () => {
  const dotted = buildPaystackProofRecord({ ...good(), reference: 'Adaeze.Okafor.12.Main.Street.Lagos' });
  assert.equal(dotted.ok, false);
  assert.ok(!JSON.stringify(dotted.errors).includes('Adaeze'));
  const named = buildPaystackProofRecord({
    ...good(), readiness: { state: 'configured', missingNames: ['ADAEZE_OKAFOR'] },
  });
  assert.equal(named.ok, false);
  const known = buildPaystackProofRecord({
    ...good(), readiness: { state: 'not_ready', missingNames: ['PAYSTACK_SECRET_KEY'] },
  });
  assert.equal(known.ok, true);
  assert.equal(known.record.verdict, 'not_proven');
});

test('future ping and key registration contradict the verdict', () => {
  const ping = buildPaystackProofRecord({
    ...good(), ping: { status: 200, ok: true, count: 1, at: '2099-01-01T00:00:00Z' },
  });
  assert.equal(ping.record.verdict, 'not_proven');
  assert.ok(ping.record.verdictReasons.includes('ping_after_recorded'));
  const key = buildPaystackProofRecord({ ...good(), keyRegisteredAt: '2099-01-01T00:00:00Z' });
  assert.equal(key.record.verdict, 'not_proven');
  assert.ok(key.record.verdictReasons.includes('key_registered_after_recorded'));
});

test('separator free secret shapes refuse without echo', () => {
  for (const shape of ['sklive_abcdefgh12345678', 'Bearer:abcdefgh12345678']) {
    const out = buildPaystackProofRecord({ ...good(), reference: shape });
    assert.equal(out.ok, false, shape.slice(0, 6));
    assert.ok(!JSON.stringify(out.errors).includes('abcdefgh'));
  }
});
