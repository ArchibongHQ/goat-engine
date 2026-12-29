// Build identity resolver: artefact-derived identity binds,
// asserted identity never does. Every refusal shape is named.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { resolveBuildIdentity } from '../build-identity.mjs';

const HEAD = 'a'.repeat(40);
const OTHER = 'b'.repeat(40);

function root(t, manifest) {
  const dir = mkdtempSync(join(tmpdir(), 'build-identity-'));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  if (manifest !== undefined) {
    writeFileSync(join(dir, 'build-identity.json'),
      typeof manifest === 'string' ? manifest : JSON.stringify(manifest));
  }
  return dir;
}

const git = (status) => (cmd, args) => {
  assert.equal(cmd, 'git');
  return args[0] === 'rev-parse' ? `${HEAD}\n` : status;
};
const noGit = () => { throw new Error('no git'); };

test('artefact manifest wins over env and clean checkout', (t) => {
  const dir = root(t, { commit: OTHER, built_at: '2026-12-29T18:00:00Z' });
  const id = resolveBuildIdentity({
    env: { GOAT_BUILD_ID: 'asserted' }, rootDir: dir, exec: git(''),
  });
  assert.deepEqual(id, {
    buildId: OTHER, source: 'artefact-manifest', boundEligible: true,
  });
});

test('invalid manifest fails closed and never falls through', (t) => {
  for (const manifest of [
    { commit: 'short' }, { commit: OTHER, built_at: 'not-a-date' },
    '{broken json', { built_at: '2026-12-29T18:00:00Z' },
  ]) {
    const id = resolveBuildIdentity({
      env: { GOAT_BUILD_ID: 'asserted' },
      rootDir: root(t, manifest), exec: git(''),
    });
    assert.deepEqual(id, {
      buildId: 'local-unversioned',
      source: 'artefact-manifest-invalid', boundEligible: false,
    });
  }
});

test('clean checkout binds, dirty checkout only reports', (t) => {
  const dir = root(t);
  assert.deepEqual(
    resolveBuildIdentity({ env: {}, rootDir: dir, exec: git('') }),
    { buildId: HEAD, source: 'checkout-clean', boundEligible: true });
  assert.deepEqual(
    resolveBuildIdentity({
      env: { GOAT_BUILD_ID: 'asserted' },
      rootDir: dir, exec: git(' M app/server.mjs\n'),
    }),
    { buildId: HEAD, source: 'checkout-dirty', boundEligible: false });
});

test('env identity is display only, absence is honest', (t) => {
  const dir = root(t);
  assert.deepEqual(
    resolveBuildIdentity({
      env: { GIT_SHA: 'abc1234' }, rootDir: dir, exec: noGit,
    }),
    { buildId: 'abc1234', source: 'env', boundEligible: false });
  assert.deepEqual(
    resolveBuildIdentity({ env: {}, rootDir: dir, exec: noGit }),
    { buildId: 'local-unversioned', source: 'none', boundEligible: false });
});
