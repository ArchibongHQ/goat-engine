// Lane 4802: Paystack proof queue descriptor leak fix, stacked on
// lane 4786. Lane 4792 probe: refusal paths leak one file
// descriptor each, 100 directory refusals moved open descriptors
// from 25 to 125, so repeated calls exhaust descriptors and honest
// runs then refuse. Every refusal must close what it opened.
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

function openDescriptors() {
  return fs.readdirSync('/proc/self/fd').length;
}

function run(argv) {
  const out = [];
  const err = [];
  const code = main(argv, {
    stdout: (line) => out.push(line),
    stderr: (line) => err.push(line),
  });
  return { code, out, err };
}

test('refusal paths close their descriptors and honest run still proves', (t) => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'proof-fd-leak-'));
  t.after(() => fs.rmSync(dir, { recursive: true, force: true }));
  const observedPath = path.join(dir, 'observed.json');
  const storePath = path.join(dir, 'store.json');
  const outPath = path.join(dir, 'record.json');
  const bigObserved = path.join(dir, 'big-observed.json');
  const bigStore = path.join(dir, 'big-store.json');
  fs.writeFileSync(observedPath, JSON.stringify(observed()));
  fs.writeFileSync(storePath, JSON.stringify(storeState()));
  fs.writeFileSync(bigObserved, 'x'.repeat(300 * 1024));
  const bigFd = fs.openSync(bigStore, 'w');
  fs.ftruncateSync(bigFd, 17 * 1024 * 1024);
  fs.closeSync(bigFd);

  const refusals = [
    // Directory observed: not regular refusal.
    { argv: ['--observed', dir, '--store', storePath, '--out', outPath], code: 1 },
    // Oversize observed: too large refusal.
    { argv: ['--observed', bigObserved, '--store', storePath, '--out', outPath], code: 2 },
    // Directory store: not regular refusal.
    { argv: ['--observed', observedPath, '--store', dir, '--out', outPath], code: 2 },
    // Oversize store: too large refusal.
    { argv: ['--observed', observedPath, '--store', bigStore, '--out', outPath], code: 2 },
  ];

  // Warm up once so one-time lazy opens sit inside the baseline.
  for (const refusal of refusals) {
    assert.equal(run(refusal.argv).code, refusal.code);
  }
  const before = openDescriptors();
  for (let i = 0; i < 25; i += 1) {
    for (const refusal of refusals) {
      assert.equal(run(refusal.argv).code, refusal.code);
    }
  }
  const after = openDescriptors();
  assert.ok(after - before <= 2,
    `descriptors grew from ${before} to ${after} across 100 refusals`);

  // Honest run still proves after the refusal loop, store untouched.
  const storeBefore = fs.readFileSync(storePath);
  const honest = run(['--observed', observedPath, '--store', storePath, '--out', outPath]);
  assert.equal(honest.code, 0);
  assert.ok(fs.readFileSync(storePath).equals(storeBefore));
});
