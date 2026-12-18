// B58 offline payment proof harness. Fake signed webhooks only.
// No provider key, no send, no spend, no initialize call.
import test from 'node:test';
import assert from 'node:assert/strict';
import { runPaymentProofHarness } from '../payments/proof-harness.mjs';

test('B58 harness proves signed replay and underpaid fakes offline', () => {
  const r = runPaymentProofHarness({ nowMs: Date.UTC(2026, 11, 18, 8, 0, 0) });
  assert.equal(r.ok, true, JSON.stringify(r.checks.filter((c) => !c.pass), null, 2));
  assert.equal(r.offline, true);
  assert.equal(r.networkCalls, 0);
  assert.equal(r.initializeCalls, 0);
  assert.equal(r.liveProofCount, 0);
  assert.match(r.blocker, /test mode confirmation/i);
  const names = r.checks.map((c) => c.name);
  for (const name of [
    'paystack bad signature grants nothing',
    'paystack signed underpaid grants nothing',
    'paystack signed exact grants once',
    'paystack replay deduped',
    'flutterwave wrong hash grants nothing',
    'flutterwave signed underpaid grants nothing',
    'flutterwave underpaid replay deduped',
    'flutterwave top up grants once',
    'flutterwave replay deduped',
    'cross rail webhook grants nothing',
  ]) assert.ok(names.includes(name), `missing check ${name}`);
  assert.ok(r.checks.every((c) => c.pass));
});
