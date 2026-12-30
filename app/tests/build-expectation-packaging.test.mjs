// Operator-record expectation and packaging manifest wiring:
// the record is the only expectation source, packaging verifies a
// clean checkout at that commit, and every refusal is named.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync,
  symlinkSync, writeFileSync,
} from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  readExpectedBuildRecord,
} from '../build-expectation.mjs';
import {
  writeBuildIdentityManifest,
} from '../build-identity-packaging.mjs';
import {
  backendPreparedHeads,
} from '../public-app/prepared-heads-backend-caller.mjs';
import { backendEvidence } from '../public-app/prepared-heads.mjs';
import {
  parseWriteBuildIdentityArgs,
} from '../scripts/write-build-identity.mjs';
import {
  parseBackendPreparedHeadsArgs,
} from '../scripts/backend-prepared-heads.mjs';

const COMMIT = 'a'.repeat(40);
const OTHER = 'b'.repeat(40);
const NOW = Date.parse('2026-12-29T18:00:00Z');
const now = () => NOW;

function tempDir(t, prefix) {
  const dir = mkdtempSync(join(tmpdir(), prefix));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  return dir;
}

function recordFile(t, overrides = {}, name = 'expected-build.json') {
  const dir = tempDir(t, 'expected-build-record-');
  const path = join(dir, name);
  writeFileSync(path, JSON.stringify({
    kind: 'expected-build',
    expected_commit: COMMIT,
    recorded_at: '2026-12-29T17:00:00Z',
    recorded_by: 'merge coordinator',
    source_ref: 'origin/main merge record',
    ...overrides,
  }));
  return path;
}

test('operator record is explicit, exact and independent', (t) => {
  const path = recordFile(t);
  assert.deepEqual(
    readExpectedBuildRecord({ recordPath: path, nowMs: NOW }),
    {
      ok: true,
      expectedBuildId: COMMIT,
      source: 'operator-record',
      recordedAt: '2026-12-29T17:00:00.000Z',
      reason: null,
    });
  for (const [recordPath, reason] of [
    [null, 'expected-build-record-path-missing'],
    ['relative.json', 'expected-build-record-path-not-absolute'],
    [join(tmpdir(), 'missing-expected-build.json'),
      'expected-build-record-missing'],
    [recordFile(t, {}, 'build-identity.json'),
      'expected-build-record-is-artefact-manifest'],
    [recordFile(t, { commit: COMMIT }),
      'expected-build-record-invalid'],
    [recordFile(t, { kind: 'artefact-manifest' }),
      'expected-build-record-invalid'],
    [recordFile(t, { expected_commit: 'short' }),
      'expected-build-record-invalid'],
    [recordFile(t, { recorded_at: '2026-12-29T19:00:00Z' }),
      'expected-build-record-from-future'],
  ]) {
    const result = readExpectedBuildRecord({
      recordPath, nowMs: NOW,
    });
    assert.equal(result.ok, false, reason);
    assert.equal(result.expectedBuildId, null, reason);
    assert.equal(result.reason, reason);
  }
  const dir = tempDir(t, 'expected-build-link-');
  const link = join(dir, 'record.json');
  symlinkSync(path, link);
  assert.equal(
    readExpectedBuildRecord({ recordPath: link, nowMs: NOW }).reason,
    'expected-build-record-not-regular-file');
  assert.equal(
    readExpectedBuildRecord({
      recordPath: path,
      forbiddenRoots: [join(path, '..')],
      nowMs: NOW,
    }).reason,
    'expected-build-record-inside-artefact');
});

test('backend caller names record expectation and refuses conflicts',
  async (t) => {
    const recordPath = recordFile(t, { expected_commit: OTHER });
    const fromRecord = await backendPreparedHeads({
      now, expectedBuildRecordPath: recordPath,
    });
    assert.equal(fromRecord.expected_build_id, OTHER);
    assert.equal(fromRecord.expected_build_source, 'operator-record');
    assert.equal(fromRecord.expected_build_record_reason, null);
    assert.equal(fromRecord.build_binding, 'missing');
    assert.equal(fromRecord.evidence.api_health, false);

    const conflict = await backendPreparedHeads({
      now,
      expectedBuildId: OTHER,
      expectedBuildRecordPath: recordPath,
    });
    assert.equal(conflict.expected_build_id, null);
    assert.equal(conflict.expected_build_source, null);
    assert.equal(conflict.expected_build_record_reason,
      'expected-build-source-conflict');
    assert.equal(conflict.build_binding, 'missing');

    const direct = await backendPreparedHeads({
      now, expectedBuildId: OTHER,
    });
    assert.equal(direct.expected_build_id, OTHER);
    assert.equal(direct.expected_build_source, 'caller-supplied');
    assert.equal(direct.build_binding, 'missing');
    assert.equal(direct.evidence.api_health, false);
  });

test('backend caller refuses a record at the repository root',
  async (t) => {
    // A record outside app/ but inside the checkout tree must not
    // supply the expectation: committed there, it would leave the
    // tree clean and bind the artefact to its own record.
    const repoRoot = join(
      dirname(fileURLToPath(import.meta.url)), '..', '..');
    if (!existsSync(join(repoRoot, '.git'))) {
      t.skip('not running inside a checkout tree');
      return;
    }
    const recordPath = join(
      repoRoot, `.expected-build-test-${process.pid}.json`);
    t.after(() => rmSync(recordPath, { force: true }));
    writeFileSync(recordPath, JSON.stringify({
      kind: 'expected-build',
      expected_commit: OTHER,
      recorded_at: '2026-12-29T17:00:00Z',
      recorded_by: 'merge coordinator',
      source_ref: 'origin/main merge record',
    }));
    const result = await backendPreparedHeads({
      now, expectedBuildRecordPath: recordPath,
    });
    assert.equal(result.expected_build_id, null);
    assert.equal(result.expected_build_source, null);
    assert.equal(result.expected_build_record_reason,
      'expected-build-record-inside-artefact');
    assert.equal(result.build_binding, 'missing');
    assert.equal(result.evidence.api_health, false);
  });

test('producer requires operator-record expectation source', () => {
  const source = (expectedBuildSource) => ({
    health: {
      status: 'ok',
      build_id: COMMIT,
      expected_build_id: COMMIT,
      expected_build_source: expectedBuildSource,
      checkout_head: COMMIT,
      build_binding: 'bound',
      build_source: 'artefact-manifest',
      database_mode: 'local-file',
      money: false,
    },
    auth: {
      session_verified: true,
      revoked_after_logout: true,
      isolated_store: true,
    },
    persistence: { round_trip: true, reloaded_from_disk: true },
    pipeline: {
      board_produced: true,
      booking_reload_exact: true,
      generation_id: 'gen-1',
      codes_booked: 1,
      receipts_verified: 1,
    },
  });
  assert.equal(
    backendEvidence(source('operator-record')).api_health, true);
  assert.equal(
    backendEvidence(source('caller-supplied')).api_health, false);
  assert.equal(backendEvidence(source(null)).api_health, false);
});

function packagingDirs(t) {
  const root = tempDir(t, 'build-packaging-');
  const appDir = join(root, 'app');
  mkdirSync(appDir);
  return { root, appDir, manifest: join(appDir, 'build-identity.json') };
}

const gitClean = (head = COMMIT, status = '', listing = 'H app/server.mjs\0') =>
  (cmd, args) => {
    assert.equal(cmd, 'git');
    if (args[0] === 'rev-parse') return `${head}\n`;
    return args[0] === 'ls-files' ? listing : status;
  };

test('packaging writes manifest only for clean recorded commit', (t) => {
  const { root, appDir, manifest } = packagingDirs(t);
  const recordPath = recordFile(t);
  writeFileSync(manifest, JSON.stringify({ commit: OTHER }));
  const result = writeBuildIdentityManifest({
    recordPath, appDir, repoRoot: root, nowMs: NOW,
    exec: gitClean(),
  });
  assert.deepEqual(result, {
    ok: true,
    reason: null,
    commit: COMMIT,
    builtAt: '2026-12-29T18:00:00.000Z',
    manifestPath: manifest,
  });
  assert.deepEqual(JSON.parse(readFileSync(manifest, 'utf8')), {
    commit: COMMIT,
    built_at: '2026-12-29T18:00:00.000Z',
  });
});

test('packaging refusals leave no usable stale manifest', (t) => {
  const recordPath = recordFile(t);
  for (const [exec, reason] of [
    [gitClean(OTHER), 'build-identity-checkout-head-mismatch'],
    [gitClean(COMMIT, ' M app/server.mjs\n'),
      'build-identity-checkout-dirty'],
    [() => { throw new Error('no git'); },
      'build-identity-checkout-unavailable'],
  ]) {
    const { root, appDir, manifest } = packagingDirs(t);
    writeFileSync(manifest, JSON.stringify({ commit: OTHER }));
    const result = writeBuildIdentityManifest({
      recordPath, appDir, repoRoot: root, nowMs: NOW, exec,
    });
    assert.equal(result.ok, false, reason);
    assert.equal(result.reason, reason);
    assert.equal(existsSync(manifest), false, reason);
  }
  const { root, appDir, manifest } = packagingDirs(t);
  writeFileSync(manifest, JSON.stringify({ commit: OTHER }));
  const invalid = writeBuildIdentityManifest({
    recordPath: join(root, 'missing.json'),
    appDir, repoRoot: root, nowMs: NOW, exec: gitClean(),
  });
  assert.equal(invalid.reason, 'expected-build-record-missing');
  assert.equal(existsSync(manifest), false);
});

test('packaging refuses hidden index flags status cannot see', (t) => {
  // Status is empty in both shapes: skip-worktree and
  // assume-unchanged hide the tracked change from status, so the
  // ls-files listing is the only place the refusal can come from.
  const recordPath = recordFile(t);
  for (const [listing, reason] of [
    ['H app/server.mjs\0S files/golden.json\0',
      'build-identity-checkout-skip-worktree'],
    ['h app/server.mjs\0',
      'build-identity-checkout-assume-unchanged'],
  ]) {
    const { root, appDir, manifest } = packagingDirs(t);
    writeFileSync(manifest, JSON.stringify({ commit: OTHER }));
    const result = writeBuildIdentityManifest({
      recordPath, appDir, repoRoot: root, nowMs: NOW,
      exec: gitClean(COMMIT, '', listing),
    });
    assert.equal(result.ok, false, reason);
    assert.equal(result.reason, reason);
    assert.equal(existsSync(manifest), false, reason);
  }
});

test('packaging unlinks a manifest symlink without following it', (t) => {
  const { root, appDir, manifest } = packagingDirs(t);
  const target = join(root, 'target.json');
  writeFileSync(target, JSON.stringify({ commit: OTHER }));
  symlinkSync(target, manifest);
  const result = writeBuildIdentityManifest({
    recordPath: recordFile(t),
    appDir, repoRoot: root, nowMs: NOW, exec: gitClean(),
  });
  assert.equal(result.ok, true);
  assert.equal(JSON.parse(readFileSync(target, 'utf8')).commit, OTHER);
  assert.equal(JSON.parse(readFileSync(manifest, 'utf8')).commit, COMMIT);
});

test('production commands accept only the operator record path', () => {
  for (const parse of [
    parseWriteBuildIdentityArgs, parseBackendPreparedHeadsArgs,
  ]) {
    assert.deepEqual(
      parse(['--expected-build-record', '/tmp/record.json']),
      { ok: true, recordPath: '/tmp/record.json', reason: null });
    for (const args of [
      [],
      ['--expected-build-id', COMMIT],
      ['--build-identity-root', '/tmp/fabricated'],
      ['--expected-build-record'],
      ['--expected-build-record', '/tmp/record.json', '--extra'],
    ]) {
      assert.equal(parse(args).ok, false, args.join(' '));
    }
  }
});
