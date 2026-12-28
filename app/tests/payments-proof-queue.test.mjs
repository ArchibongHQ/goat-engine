// Lane 4772: Paystack proof queue command line, stacked on lane 4757.
// The producer had no operator entry, so the only command line path
// accepted hand written reconciliation. This entry derives counts
// from the payments store file and refuses hand supplied ones.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { main } from '../payments/proof-evidence.mjs';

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

// One paid jjc checkout joined to its webhook entitlement.
const storeState = () => ({
  version: 1,
  checkouts: [['proof-jjc-20261228-001', {
    reference: 'proof-jjc-20261228-001', userId: 'proof-user', tier: 'jjc',
    days: 1, amountMinor: 20000, provider: 'paystack', currency: 'NGN',
    status: 'paid', createdAtMs: 1766890000000, paidMinor: 20000,
  }]],
  entitlements: [['proof-user', {
    userId: 'proof-user', tier: 'jjc', days: 1, amountMinor: 20000,
    reference: 'proof-jjc-20261228-001', source: 'webhook',
    grantedAtMs: 1766890000000, startsAtMs: 1766890000000,
    expiresAtMs: 1766890000000 + 86400000, revoked: false,
  }]],
  seenEvents: [], mismatches: [], auditLog: [], usage: [],
  confirmCards: [], creditedBoards: [], disputes: [],
});

function scratch(t) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'proof-queue-'));
  t.after(() => fs.rmSync(dir, { recursive: true, force: true }));
  return dir;
}

function run(argv) {
  const out = [];
  const err = [];
  const code = main(argv, {
    stdout: (line) => out.push(line),
    stderr: (line) => err.push(line),
  });
  return { code, out: out.join('\n'), err: err.join('\n') };
}

function files(t, { obs = observed(), state = storeState() } = {}) {
  const dir = scratch(t);
  const observedPath = path.join(dir, 'observed.json');
  const storePath = path.join(dir, 'store.json');
  const outPath = path.join(dir, 'record.json');
  fs.writeFileSync(observedPath, JSON.stringify(obs));
  if (state !== null) fs.writeFileSync(storePath, JSON.stringify(state));
  return { dir, observedPath, storePath, outPath };
}

test('store derived reconciliation proves through the command line', (t) => {
  const f = files(t);
  const before = fs.readFileSync(f.storePath, 'utf8');
  const res = run(['--observed', f.observedPath, '--store', f.storePath, '--out', f.outPath]);
  assert.equal(res.code, 0);
  assert.match(res.out, /verdict=paid_proven/);
  assert.ok(!res.out.includes('proof-jjc'));
  const record = JSON.parse(fs.readFileSync(f.outPath, 'utf8'));
  assert.equal(record.verdict, 'paid_proven');
  assert.deepEqual(record.reconciliation,
    { checked: 1, joined: 1, orphans: 0, unexplained: 0 });
  assert.equal(fs.readFileSync(f.storePath, 'utf8'), before);
});

test('hand supplied reconciliation in observed file refuses, nothing written', (t) => {
  const obs = { ...observed(), reconciliation: { checked: 1, joined: 1, orphans: 0, unexplained: 0 } };
  const f = files(t, { obs });
  const res = run(['--observed', f.observedPath, '--store', f.storePath, '--out', f.outPath]);
  assert.equal(res.code, 2);
  assert.match(res.err, /reconciliation_must_come_from_payments/);
  assert.equal(fs.existsSync(f.outPath), false);
});

test('missing store is empty state and reads not proven, never invented', (t) => {
  const f = files(t, { state: null });
  const res = run(['--observed', f.observedPath, '--store', f.storePath, '--out', f.outPath]);
  assert.equal(res.code, 4);
  const record = JSON.parse(fs.readFileSync(f.outPath, 'utf8'));
  assert.equal(record.verdict, 'not_proven');
  assert.deepEqual(record.reconciliation,
    { checked: 0, joined: 0, orphans: 0, unexplained: 0 });
  assert.equal(fs.existsSync(f.storePath), false);
});

test('corrupt store refuses by name, no detail echoed, nothing written', (t) => {
  const f = files(t);
  fs.writeFileSync(f.storePath, '{"planted":"store-detail-123"');
  const res = run(['--observed', f.observedPath, '--store', f.storePath, '--out', f.outPath]);
  assert.equal(res.code, 2);
  assert.match(res.err, /payments_store_unreadable/);
  assert.ok(!res.err.includes('planted'));
  assert.equal(fs.existsSync(f.outPath), false);
});

test('usage and observed file refusals match caller exit codes', (t) => {
  const f = files(t);
  assert.equal(run([]).code, 1);
  assert.equal(run(['--observed', f.observedPath]).code, 1);
  assert.equal(run(['--bogus', 'x', '--store', f.storePath, '--out', f.outPath]).code, 1);
  assert.equal(run(['--observed', path.join(f.dir, 'absent.json'),
    '--store', f.storePath, '--out', f.outPath]).code, 1);
  fs.writeFileSync(f.observedPath, 'not json {');
  const res = run(['--observed', f.observedPath, '--store', f.storePath, '--out', f.outPath]);
  assert.equal(res.code, 2);
  assert.match(res.err, /observed_not_json/);
  fs.writeFileSync(f.observedPath, 'x'.repeat(256 * 1024 + 1));
  const big = run(['--observed', f.observedPath, '--store', f.storePath, '--out', f.outPath]);
  assert.equal(big.code, 2);
  assert.match(big.err, /observed_too_large/);
  assert.equal(fs.existsSync(f.outPath), false);
});

test('existing record is never overwritten through the command line', (t) => {
  const f = files(t);
  fs.writeFileSync(f.outPath, 'earlier evidence\n');
  const res = run(['--observed', f.observedPath, '--store', f.storePath, '--out', f.outPath]);
  assert.equal(res.code, 3);
  assert.equal(fs.readFileSync(f.outPath, 'utf8'), 'earlier evidence\n');
});
