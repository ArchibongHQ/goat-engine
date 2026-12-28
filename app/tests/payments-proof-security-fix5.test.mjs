// Lane 4715, from the lane 4711 round 5 review: date text carrying
// a personal name was kept verbatim and still proved, unknown field
// errors echoed the supplied field name, a throwing getter or a
// revoked proxy crashed the builder, a shared reference off the
// current path refused as cyclic, and a dispute resolve webhook
// beside charge success still proved.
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

test('name bearing date text refuses in every date field, no echo', () => {
  const cases = [
    { ...base(), recordedAt: 'John Doe Dec 28 2026' },
    { ...base(), steps: [{ step: 1, at: 'John Doe Dec 28 2026', result: 'passed' }] },
    { ...base(), ping: { status: 200, ok: true, count: 1, at: 'Dec 28 2026 (John Doe Street)' } },
    { ...base(), keyRegisteredAt: 'John Doe Dec 28 2026' },
    { ...base(), recordedAt: '12/28/2026' },
    { ...base(), recordedAt: '2026-12-28 05:00:00' },
  ];
  for (const input of cases) {
    const out = buildPaystackProofRecord(input);
    assert.equal(out.ok, false);
    assert.ok(!JSON.stringify(out).includes('John'));
  }
  // Strict ISO shapes still pass, offset and date only included.
  assert.equal(buildPaystackProofRecord({
    ...base(), recordedAt: '2026-12-28T06:00:00+01:00',
  }).record.verdict, 'paid_proven');
});

test('unknown field error never echoes the supplied field name', () => {
  const top = buildPaystackProofRecord({ ...base(), JohnDoe: 'x' });
  assert.equal(top.ok, false);
  assert.ok(!JSON.stringify(top).includes('JohnDoe'));
  const nested = buildPaystackProofRecord({
    ...base(),
    ping: { status: 200, ok: true, count: 1, at: '2026-12-28T04:00:00Z', JohnDoe: 'x' },
  });
  assert.equal(nested.ok, false);
  assert.ok(!JSON.stringify(nested).includes('JohnDoe'));
  assert.ok(nested.errors.some((e) => e.startsWith('unknown_field_refused:ping')));
});

test('throwing getter and revoked proxy refuse by name, never throw', () => {
  const thrower = base();
  Object.defineProperty(thrower, 'tier', {
    enumerable: true,
    get: () => { throw new Error('boom'); },
  });
  const out = buildPaystackProofRecord(thrower);
  assert.equal(out.ok, false);
  assert.ok(out.errors.length > 0);
  const revoked = Proxy.revocable(base(), {});
  revoked.revoke();
  const out2 = buildPaystackProofRecord(revoked.proxy);
  assert.equal(out2.ok, false);
});

test('shared reference off the path snapshots, true cycle refuses', () => {
  const sharedStep = { step: 1, at: '2026-12-28T04:00:00Z', result: 'passed' };
  const sharedPing = { status: 200, ok: true, count: 1, at: '2026-12-28T04:00:00Z' };
  const out = buildPaystackProofRecord({
    ...base(), ping: sharedPing, steps: [sharedStep, { ...sharedStep, step: 2 }],
  });
  assert.equal(out.ok, true);
  assert.equal(out.record.verdict, 'paid_proven');
  const sameTwice = buildPaystackProofRecord({ ...base(), steps: [sharedStep, sharedStep] });
  // Same step number twice is a duplicate, never a cycle refusal.
  assert.equal(sameTwice.ok, false);
  assert.ok(sameTwice.errors.some((e) => e.startsWith('step_duplicate')));
  assert.ok(!sameTwice.errors.some((e) => e.includes('cyclic')));
  const cyclic = base();
  cyclic.ping = { status: 200, ok: true, count: 1, at: '2026-12-28T04:00:00Z' };
  cyclic.ping.self = cyclic.ping;
  const out3 = buildPaystackProofRecord(cyclic);
  assert.equal(out3.ok, false);
  assert.ok(out3.errors.some((e) => e.includes('cyclic')));
});

test('dispute resolve webhook beside success reads not proven', () => {
  const out = buildPaystackProofRecord({
    ...base(),
    webhookEvents: [
      { type: 'charge.success', grantCount: 1 },
      { type: 'charge.dispute.resolve', grantCount: 0 },
    ],
  });
  assert.equal(out.ok, true);
  assert.equal(out.record.verdict, 'not_proven');
  assert.ok(out.record.verdictReasons.includes('webhook_contradicts_payment'));
  // Known neutral types beside success keep proving.
  for (const type of ['charge.completed', 'refund.failed', 'transfer.success']) {
    const neutral = buildPaystackProofRecord({
      ...base(),
      webhookEvents: [
        { type: 'charge.success', grantCount: 1 },
        { type, grantCount: 0 },
      ],
    });
    assert.equal(neutral.record.verdict, 'paid_proven', type);
  }
});
