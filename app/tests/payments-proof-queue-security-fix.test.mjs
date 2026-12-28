// Lane 4786: Paystack proof queue security fix, stacked on lane
// 4772. Lane 4782 probe: FIFO observed and FIFO store hang with no
// refusal, and a 30MB store parses unbounded and proves. Both files
// must be regular files under a size cap before any blocking read.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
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

function files(t) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'proof-queue-sec-'));
  t.after(() => fs.rmSync(dir, { recursive: true, force: true }));
  const observedPath = path.join(dir, 'observed.json');
  const storePath = path.join(dir, 'store.json');
  const outPath = path.join(dir, 'record.json');
  fs.writeFileSync(observedPath, JSON.stringify(observed()));
  fs.writeFileSync(storePath, JSON.stringify(storeState()));
  return { dir, observedPath, storePath, outPath };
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

// FIFO cases run in a child with a timeout so a regression fails
// the test instead of hanging the suite.
function runChild(f) {
  const entry = fileURLToPath(new URL('../payments/proof-evidence.mjs', import.meta.url));
  const res = spawnSync(process.execPath,
    [entry, '--observed', f.observedPath, '--store', f.storePath, '--out', f.outPath],
    { encoding: 'utf8', timeout: 5000 });
  return { status: res.status, out: res.stdout || '', err: res.stderr || '' };
}

function makeFifo(p) {
  const res = spawnSync('mkfifo', [p]);
  assert.equal(res.status, 0);
}

test('FIFO observed refuses by name instead of hanging', (t) => {
  const f = files(t);
  fs.rmSync(f.observedPath);
  makeFifo(f.observedPath);
  const res = runChild(f);
  assert.equal(res.status, 1);
  assert.match(res.err, /observed_not_regular_file/);
  assert.equal(fs.existsSync(f.outPath), false);
});

test('FIFO store refuses by name instead of hanging', (t) => {
  const f = files(t);
  fs.rmSync(f.storePath);
  makeFifo(f.storePath);
  const res = runChild(f);
  assert.equal(res.status, 2);
  assert.match(res.err, /payments_store_not_regular_file/);
  assert.equal(fs.existsSync(f.outPath), false);
});

test('oversize store refuses by name before parsing, nothing written', (t) => {
  const f = files(t);
  fs.writeFileSync(f.storePath, 'x'.repeat(16 * 1024 * 1024 + 1));
  const res = run(['--observed', f.observedPath, '--store', f.storePath, '--out', f.outPath]);
  assert.equal(res.code, 2);
  assert.match(res.err, /payments_store_too_large/);
  assert.equal(fs.existsSync(f.outPath), false);
});

test('directory observed and store refuse by name, symlink to regular still proves', (t) => {
  const f = files(t);
  const dirObs = run(['--observed', f.dir, '--store', f.storePath, '--out', f.outPath]);
  assert.equal(dirObs.code, 1);
  assert.match(dirObs.err, /observed_not_regular_file/);
  const dirStore = run(['--observed', f.observedPath, '--store', f.dir, '--out', f.outPath]);
  assert.equal(dirStore.code, 2);
  assert.match(dirStore.err, /payments_store_not_regular_file/);
  assert.equal(fs.existsSync(f.outPath), false);
  const link = path.join(f.dir, 'store-link.json');
  fs.symlinkSync(f.storePath, link);
  const ok = run(['--observed', f.observedPath, '--store', link, '--out', f.outPath]);
  assert.equal(ok.code, 0);
  assert.match(ok.out, /verdict=paid_proven/);
});
