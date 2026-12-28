// Lane 4757: Paystack wiring fix, stacked on lane 4745.
// Lane 4753 fresh review blockers: hostile observed objects throw
// instead of refusing by name, report fields are read more than
// once so a flipping getter yields impossible counts, and huge
// counts exceed the safe integer range.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { evidenceFromPayments, recordPaystackProof } from '../payments/proof-evidence.mjs';

const observed = () => ({
  recordedAt: '2026-12-28T05:30:00+01:00',
  keyMode: 'test',
  reference: 'proof-jjc-20261228-001',
  tier: 'jjc',
  amountKobo: 20000,
  currency: 'NGN',
  verifyStatus: 'success',
  entitlementGrantCount: 1,
  steps: [{ step: 6, at: '2026-12-28T05:40:00+01:00', result: 'verify_success' }],
});
const clean = () => ({
  paidCount: 1, mismatchCount: 0, orphanPayments: [], orphanEntitlements: [],
});
const paymentsWith = (report) => ({ reconciliationReport: () => report });

test('throwing observed getter refuses by name, no echo, nothing written', (t) => {
  const hostile = { ...observed() };
  Object.defineProperty(hostile, 'tier', {
    enumerable: true,
    get() { throw new Error('planted getter detail'); },
  });
  const built = evidenceFromPayments({ payments: paymentsWith(clean()), observed: hostile });
  assert.equal(built.ok, false);
  assert.deepEqual(built.errors, ['observed_evidence_invalid']);
  assert.ok(!JSON.stringify(built).includes('planted'));
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'proof-wiring-fix-'));
  t.after(() => fs.rmSync(dir, { recursive: true, force: true }));
  const out = path.join(dir, 'record.json');
  const res = recordPaystackProof({
    payments: paymentsWith(clean()), observed: hostile, outputPath: out,
  });
  assert.equal(res.ok, false);
  assert.equal(res.exitCode, 2);
  assert.deepEqual(res.errors, ['observed_evidence_invalid']);
  assert.ok(!JSON.stringify(res).includes('planted'));
  assert.equal(fs.existsSync(out), false);
});

test('proxy throwing on the in check refuses by name, no echo', () => {
  const hostile = new Proxy(observed(), {
    has() { throw new Error('planted proxy detail'); },
  });
  const built = evidenceFromPayments({ payments: paymentsWith(clean()), observed: hostile });
  assert.equal(built.ok, false);
  assert.deepEqual(built.errors, ['observed_evidence_invalid']);
  assert.ok(!JSON.stringify(built).includes('planted'));
});

test('flipping report getter is read once, counts stay possible', () => {
  let reads = 0;
  const report = { mismatchCount: 0, orphanPayments: ['a', 'b', 'c'], orphanEntitlements: [] };
  Object.defineProperty(report, 'paidCount', {
    enumerable: true,
    get() { reads += 1; return reads === 1 ? 5 : 0; },
  });
  const built = evidenceFromPayments({ payments: paymentsWith(report), observed: observed() });
  assert.equal(reads, 1);
  assert.equal(built.ok, true);
  assert.deepEqual(built.evidence.reconciliation,
    { checked: 5, joined: 2, orphans: 3, unexplained: 0 });
});

test('flipping orphan length is read once', () => {
  let reads = 0;
  const orphans = new Proxy(['a'], {
    get(target, prop, receiver) {
      if (prop === 'length') { reads += 1; return reads === 1 ? 1 : 99; }
      return Reflect.get(target, prop, receiver);
    },
  });
  const report = { paidCount: 2, mismatchCount: 0, orphanPayments: orphans, orphanEntitlements: [] };
  const built = evidenceFromPayments({ payments: paymentsWith(report), observed: observed() });
  assert.equal(reads, 1);
  assert.equal(built.ok, true);
  assert.deepEqual(built.evidence.reconciliation,
    { checked: 2, joined: 1, orphans: 1, unexplained: 0 });
});

test('huge counts beyond safe integer refuse by name', () => {
  for (const report of [
    { ...clean(), paidCount: Number.MAX_SAFE_INTEGER, mismatchCount: Number.MAX_SAFE_INTEGER },
    { ...clean(), paidCount: Number.MAX_SAFE_INTEGER + 1 },
    { ...clean(), mismatchCount: Number.MAX_SAFE_INTEGER + 1 },
  ]) {
    const built = evidenceFromPayments({ payments: paymentsWith(report), observed: observed() });
    assert.equal(built.ok, false);
    assert.deepEqual(built.errors, ['payments_reconciliation_unreadable']);
  }
});
