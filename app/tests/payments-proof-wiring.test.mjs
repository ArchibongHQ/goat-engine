// Lane 4745: Paystack proof wiring, stacked on lane 4727.
// The proof record builder and caller had no producer: every count,
// including reconciliation unexplained zero, was hand written. This
// wiring derives reconciliation from the payments runtime report and
// refuses a hand supplied one, then records through the caller.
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

const paymentsWith = (report) => ({ reconciliationReport: () => report });
const clean = () => ({
  atMs: 1, paidMinor: 20000, paidCount: 1, pendingCount: 0,
  underpaidCount: 0, refundedCount: 0, disputedCount: 0,
  mismatchCount: 0, orphanPayments: [], orphanEntitlements: [],
});

function scratch(t) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'proof-wiring-'));
  t.after(() => fs.rmSync(dir, { recursive: true, force: true }));
  return dir;
}

test('clean runtime report derives joined reconciliation and proves', (t) => {
  const built = evidenceFromPayments({ payments: paymentsWith(clean()), observed: observed() });
  assert.equal(built.ok, true);
  assert.deepEqual(built.evidence.reconciliation,
    { checked: 1, joined: 1, orphans: 0, unexplained: 0 });
  const out = path.join(scratch(t), 'record.json');
  const res = recordPaystackProof({
    payments: paymentsWith(clean()), observed: observed(), outputPath: out,
  });
  assert.equal(res.ok, true);
  assert.equal(res.exitCode, 0);
  assert.equal(JSON.parse(fs.readFileSync(out, 'utf8')).verdict, 'paid_proven');
});

test('orphan and mismatch rows derive counts that cannot prove', (t) => {
  const report = {
    ...clean(), paidCount: 3, mismatchCount: 1,
    orphanPayments: ['proof-orphan-001'], orphanEntitlements: ['proof-orphan-002'],
  };
  const built = evidenceFromPayments({ payments: paymentsWith(report), observed: observed() });
  assert.equal(built.ok, true);
  assert.deepEqual(built.evidence.reconciliation,
    { checked: 5, joined: 2, orphans: 2, unexplained: 1 });
  const out = path.join(scratch(t), 'record.json');
  const res = recordPaystackProof({
    payments: paymentsWith(report), observed: observed(), outputPath: out,
  });
  assert.equal(res.ok, true);
  assert.equal(res.exitCode, 4);
  assert.equal(res.record.verdict, 'not_proven');
});

test('hand supplied reconciliation refuses, nothing written', (t) => {
  const out = path.join(scratch(t), 'record.json');
  const res = recordPaystackProof({
    payments: paymentsWith(clean()),
    observed: { ...observed(), reconciliation: { checked: 1, joined: 1, orphans: 0, unexplained: 0 } },
    outputPath: out,
  });
  assert.equal(res.ok, false);
  assert.deepEqual(res.errors, ['reconciliation_must_come_from_payments']);
  assert.equal(fs.existsSync(out), false);
});

test('missing or malformed runtime report refuses by name, no echo', () => {
  for (const payments of [
    undefined, {}, { reconciliationReport: 'nope' },
    paymentsWith(null), paymentsWith({ ...clean(), paidCount: 'one' }),
    paymentsWith({ ...clean(), orphanPayments: 'proof-orphan-001' }),
    paymentsWith({ ...clean(), mismatchCount: -1 }),
    { reconciliationReport: () => { throw new Error('planted detail'); } },
  ]) {
    const built = evidenceFromPayments({ payments, observed: observed() });
    assert.equal(built.ok, false);
    assert.deepEqual(built.errors, ['payments_reconciliation_unreadable']);
    assert.ok(!JSON.stringify(built).includes('planted'));
  }
});

test('observed fields pass through for the builder to judge', (t) => {
  const out = path.join(scratch(t), 'record.json');
  const planted = 'sk_' + 'test_' + 'plantedvalue123';
  const res = recordPaystackProof({
    payments: paymentsWith(clean()),
    observed: { ...observed(), tier: planted },
    outputPath: out,
  });
  assert.equal(res.ok, false);
  assert.equal(res.exitCode, 2);
  assert.ok(!JSON.stringify(res).includes(planted));
  assert.equal(fs.existsSync(out), false);
});

test('an existing record is never overwritten through the wiring', (t) => {
  const out = path.join(scratch(t), 'record.json');
  fs.writeFileSync(out, 'earlier evidence\n');
  const res = recordPaystackProof({
    payments: paymentsWith(clean()), observed: observed(), outputPath: out,
  });
  assert.equal(res.ok, false);
  assert.equal(res.exitCode, 3);
  assert.equal(fs.readFileSync(out, 'utf8'), 'earlier evidence\n');
});
