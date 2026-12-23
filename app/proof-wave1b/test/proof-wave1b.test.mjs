// Wave 1B proof harness tests. Fake data only, named fake, error
// injected in every area. Run from app/:
//   node --test --test-concurrency=2 proof-wave1b/test/proof-wave1b.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, writeFileSync, readFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { detectFreshnessProblems } from '../freshness-detector.mjs';
import { runGodModeProof } from '../godmode-proof.mjs';
import { runAccessMatrix } from '../access-matrix.mjs';
import { runPaperclipProof } from '../paperclip-proof.mjs';
import { runRewardsTrustProof } from '../rewards-trust-proof.mjs';
import { createDurableApiCreditStore, fingerprintBody }
  from '../durable-api-credit.mjs';

test('PROD-028 detector: stale, unknown and placeholder never read green', () => {
  const stale = detectFreshnessProblems({ panel: { state: 'passed',
    source: 'board record',
    freshness: { state: 'stale', ageMinutes: 5000 } } });
  assert.equal(stale.verdict, 'not_green');
  assert.ok(stale.findings.some(
    (f) => f.problem === 'stale_or_missing_reads_healthy'));
  const unknown = detectFreshnessProblems(
    { panel: { state: 'unknown', source: 'board record' } });
  assert.equal(unknown.verdict, 'not_green');
  const placeholder = detectFreshnessProblems({ panel: { state: 'live',
    source: 'mock vendor feed',
    freshness: { state: 'fresh', ageMinutes: 1 } } });
  assert.equal(placeholder.verdict, 'not_green');
  const freshNoAge = detectFreshnessProblems({ panel: { state: 'joined',
    source: 'board record',
    freshness: { state: 'fresh', ageMinutes: null } } });
  assert.ok(freshNoAge.findings.some((f) => f.problem === 'fresh_without_age'));
  const clean = detectFreshnessProblems({ panel: { state: 'passed',
    source: 'board record',
    freshness: { state: 'fresh', ageMinutes: 5 } } });
  assert.equal(clean.verdict, 'green');
  assert.deepEqual(clean.findings, []);
});

test('PROD-027 PROD-028 injected failures read failed or unknown', () => {
  const proof = runGodModeProof();
  assert.equal(proof.fake, true);
  assert.equal(proof.harnessOk, true, JSON.stringify(proof.checks));
  // The stale headline defect is named as a product finding for the
  // owning lane. This test proves the detector catches it. It does
  // not claim the product surface is fixed.
  assert.ok(proof.productFindings.some(
    (f) => f.path === 'headline'
      && f.problem === 'stale_or_missing_reads_healthy'));
  assert.match(proof.deployedProof, /blocked/);
});

test('PROD-029 access matrix: anonymous, non-owner and owner', () => {
  const matrix = runAccessMatrix();
  assert.equal(matrix.harnessOk, true,
    JSON.stringify(matrix.rows.filter((r) => !r.pass)));
  assert.equal(matrix.catalogueSize, 88);
  assert.equal(matrix.ownerAllowed, 88);
  assert.ok(matrix.rows.filter((r) => r.role === 'anonymous')
    .every((r) => r.ok === false));
});

test('PROD-032 PROD-033 Paperclip fake dual mode quality cases', async () => {
  const proof = await runPaperclipProof();
  assert.equal(proof.fake, true);
  assert.equal(proof.harnessOk, true, JSON.stringify(proof.checks));
  assert.match(proof.realProvisioning, /blocked/);
});

test('PROD-022 PROD-023 rewards, ledger and trust checks', () => {
  const proof = runRewardsTrustProof();
  assert.equal(proof.harnessOk, true, JSON.stringify(proof.checks));
  assert.ok(proof.blocked.length >= 4);
});

test('PROD-024 durable keys, replay and credits survive a restart', () => {
  const dir = mkdtempSync(join(tmpdir(), 'fake-wave1b-durable-'));
  const path = join(dir, 'store.json');
  try {
    const first = createDurableApiCreditStore({ path });
    first.seedBalance('fake-user', 10);
    const minted = first.mintKey('fake-user', 'fake key');
    assert.equal(minted.ok, true);
    const scope = 'fake-user:fake-convert-1';
    const fingerprint = fingerprintBody({ code: 'FAKE', targets: ['a'] });
    first.idempotencyStore(scope, fingerprint, 200, { ok: true, fake: true });
    const reserved = first.reserveCredits({ userId: 'fake-user',
      idempotencyKey: 'fake-reserve-1',
      targets: [{ targetBookmaker: 'fake-a', cost: 3 },
        { targetBookmaker: 'fake-b', cost: 2 }] });
    assert.equal(reserved.balance, 5);
    // The raw key never reaches disk.
    assert.equal(readFileSync(path, 'utf8').includes(minted.key), false);
    assert.ok(first.storedKeyRows().every((row) => row.keyHash
      && !('key' in row)));

    // Restart: a new store over the same file.
    const second = createDurableApiCreditStore({ path });
    assert.equal(second.verifyKey(minted.key)?.userId, 'fake-user');
    assert.equal(second.verifyKey('gk_live_wrong'), null);
    assert.deepEqual(second.idempotencyLookup(scope, fingerprint),
      { state: 'replay', status: 200, body: { ok: true, fake: true } });
    assert.equal(second.idempotencyLookup(scope,
      fingerprintBody({ code: 'OTHER' })).state, 'reused');
    assert.equal(second.balance('fake-user'), 5);
    // Reserve replay after restart charges nothing twice.
    const replayed = second.reserveCredits({ userId: 'fake-user',
      idempotencyKey: 'fake-reserve-1',
      targets: [{ targetBookmaker: 'fake-a', cost: 3 },
        { targetBookmaker: 'fake-b', cost: 2 }] });
    assert.equal(replayed.idempotentReplay, true);
    assert.equal(second.balance('fake-user'), 5);
    // Settle: completed target charged, failed target refunded.
    const receipt = second.settleCredits(reserved.reservationId, [
      { targetBookmaker: 'fake-a', status: 'complete' },
      { targetBookmaker: 'fake-b', status: 'failed' },
    ]);
    assert.equal(receipt.charged, 3);
    assert.equal(receipt.refunded, 2);
    assert.equal(receipt.balance, 7);
    // Repeated settle returns the first receipt, no double refund.
    assert.deepEqual(second.settleCredits(reserved.reservationId, []),
      receipt);
    assert.equal(second.balance('fake-user'), 7);
    // Insufficient credits reserve nothing.
    const poor = second.reserveCredits({ userId: 'fake-user',
      idempotencyKey: 'fake-reserve-2',
      targets: [{ targetBookmaker: 'fake-a', cost: 99 }] });
    assert.equal(poor.status, 'insufficient-credits');
    assert.equal(second.balance('fake-user'), 7);
    // Revoke survives a restart too.
    assert.equal(second.revokeKey('fake-user', minted.record.id), true);
    const third = createDurableApiCreditStore({ path });
    assert.equal(third.verifyKey(minted.key), null);
    assert.equal(third.balance('fake-user'), 7);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});

test('PROD-024 corrupt durable store fails closed, never resets', () => {
  const dir = mkdtempSync(join(tmpdir(), 'fake-wave1b-corrupt-'));
  const path = join(dir, 'store.json');
  try {
    writeFileSync(path, '{"version":1,"keys":');
    assert.throws(() => createDurableApiCreditStore({ path }),
      /refusing to reset/);
    writeFileSync(path, '{"version":99}');
    assert.throws(() => createDurableApiCreditStore({ path }),
      /refusing to reset/);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});
