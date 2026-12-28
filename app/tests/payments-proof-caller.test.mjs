// Lane 4641: Paystack proof caller, stacked on lane 4634.
// The caller turns a dated evidence file into the kept proof record.
// It makes no provider call, never overwrites an earlier record, and
// never writes through a planted link at the output path.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { writePaystackProofRecord, main } from '../payments/proof-caller.mjs';

const good = () => ({
  recordedAt: '2026-12-28T05:30:00+01:00',
  keyMode: 'test',
  reference: 'proof-jjc-20261228-001',
  tier: 'jjc',
  amountKobo: 20000,
  currency: 'NGN',
  verifyStatus: 'success',
  entitlementGrantCount: 1,
  reconciliation: { checked: 1, joined: 1, orphans: 0, unexplained: 0 },
  steps: [{ step: 6, at: '2026-12-28T05:40:00+01:00', result: 'verify_success' }],
});

function scratch(t) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'proof-caller-'));
  t.after(() => fs.rmSync(dir, { recursive: true, force: true }));
  return dir;
}

test('complete evidence writes one paid proven record, mode 600, no temp left', (t) => {
  const dir = scratch(t);
  const out = path.join(dir, 'record.json');
  const res = writePaystackProofRecord({ evidence: good(), outputPath: out });
  assert.equal(res.ok, true);
  assert.equal(res.exitCode, 0);
  assert.equal(res.record.verdict, 'paid_proven');
  const kept = JSON.parse(fs.readFileSync(out, 'utf8'));
  assert.equal(kept.schema, 'paystack-proof-record-v1');
  assert.equal(kept.verdict, 'paid_proven');
  assert.equal(fs.statSync(out).mode & 0o777, 0o600);
  assert.deepEqual(fs.readdirSync(dir), ['record.json']);
});

test('a not proven run is still written as evidence, exit 4', (t) => {
  const dir = scratch(t);
  const out = path.join(dir, 'record.json');
  const res = writePaystackProofRecord({
    evidence: { ...good(), verifyStatus: 'initialized' },
    outputPath: out,
  });
  assert.equal(res.ok, true);
  assert.equal(res.exitCode, 4);
  assert.equal(JSON.parse(fs.readFileSync(out, 'utf8')).verdict, 'not_proven');
});

test('secret shaped evidence is refused, nothing written, value never echoed', (t) => {
  const dir = scratch(t);
  const out = path.join(dir, 'record.json');
  // Labelled refusal fixture only. It must never reach disk or output.
  const planted = 'sk_' + 'test_' + 'plantedvalue123';
  const res = writePaystackProofRecord({
    evidence: { ...good(), tier: planted },
    outputPath: out,
  });
  assert.equal(res.ok, false);
  assert.equal(res.exitCode, 2);
  assert.ok(res.errors.length > 0);
  assert.ok(!JSON.stringify(res).includes(planted));
  assert.equal(fs.existsSync(out), false);
  assert.deepEqual(fs.readdirSync(dir), []);
});

test('an existing record is never overwritten, exit 3, bytes kept', (t) => {
  const dir = scratch(t);
  const out = path.join(dir, 'record.json');
  fs.writeFileSync(out, 'earlier evidence\n');
  const res = writePaystackProofRecord({ evidence: good(), outputPath: out });
  assert.equal(res.ok, false);
  assert.equal(res.exitCode, 3);
  assert.deepEqual(res.errors, ['proof_record_exists']);
  assert.equal(fs.readFileSync(out, 'utf8'), 'earlier evidence\n');
  assert.deepEqual(fs.readdirSync(dir), ['record.json']);
});

test('a planted symlink at the output path is never written through', (t) => {
  const dir = scratch(t);
  const victim = path.join(dir, 'victim.txt');
  fs.writeFileSync(victim, 'keep me\n');
  const out = path.join(dir, 'record.json');
  fs.symlinkSync(victim, out);
  const res = writePaystackProofRecord({ evidence: good(), outputPath: out });
  assert.equal(res.ok, false);
  assert.equal(res.exitCode, 3);
  assert.equal(fs.readFileSync(victim, 'utf8'), 'keep me\n');
});

test('main reads an evidence file, prints verdict only, exit 0', (t) => {
  const dir = scratch(t);
  const evidencePath = path.join(dir, 'evidence.json');
  const out = path.join(dir, 'record.json');
  fs.writeFileSync(evidencePath, JSON.stringify(good()));
  const lines = [];
  const code = main(['--evidence', evidencePath, '--out', out], {
    stdout: (line) => lines.push(line),
    stderr: (line) => lines.push(line),
  });
  assert.equal(code, 0);
  assert.equal(lines.length, 1);
  assert.match(lines[0], /paid_proven/);
  assert.ok(!lines[0].includes('proof-jjc-20261228-001'));
  assert.equal(JSON.parse(fs.readFileSync(out, 'utf8')).verdict, 'paid_proven');
});

test('main refuses malformed and oversize evidence by name, writes nothing', (t) => {
  const dir = scratch(t);
  const out = path.join(dir, 'record.json');
  const badPath = path.join(dir, 'bad.json');
  fs.writeFileSync(badPath, '{not json');
  const lines = [];
  const io = { stdout: (l) => lines.push(l), stderr: (l) => lines.push(l) };
  assert.equal(main(['--evidence', badPath, '--out', out], io), 2);
  assert.match(lines.join('\n'), /evidence_not_json/);
  const bigPath = path.join(dir, 'big.json');
  fs.writeFileSync(bigPath, ' '.repeat(256 * 1024 + 1));
  assert.equal(main(['--evidence', bigPath, '--out', out], io), 2);
  assert.match(lines.join('\n'), /evidence_too_large/);
  assert.equal(fs.existsSync(out), false);
});

test('main usage error exits 1 and names the missing flag', () => {
  const lines = [];
  const io = { stdout: (l) => lines.push(l), stderr: (l) => lines.push(l) };
  assert.equal(main(['--evidence', 'only.json'], io), 1);
  assert.match(lines.join('\n'), /usage/);
});
