// Packaging writer for the artefact build identity manifest.
// Purpose: write app/build-identity.json only for a clean checkout
// at exactly the commit named by an independent operator record.
// The checkout head is checked against that record; it is never
// copied into the manifest as its own authority, and no environment
// value is read. Failure behaviour: a named refusal, no usable
// manifest left behind, and never a throw to the packaging caller.
// A stale manifest is removed before verification so a failed
// packaging attempt cannot ship the previous artefact identity.
import { execFileSync } from 'node:child_process';
import { randomBytes } from 'node:crypto';
import {
  closeSync, fsyncSync, lstatSync, openSync, readFileSync,
  renameSync, unlinkSync, writeSync,
} from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { readExpectedBuildRecord } from './build-expectation.mjs';
import { hiddenIndexFlag } from './build-identity.mjs';

const APP_DIR = dirname(fileURLToPath(import.meta.url));
const COMMIT = /^[0-9a-f]{40}$/;

function refuse(reason, manifestPath) {
  return Object.freeze({
    ok: false,
    reason,
    commit: null,
    builtAt: null,
    manifestPath,
  });
}

// Remove a previous manifest without following it. A regular file
// or a symlink is unlinked itself; a directory or other entry is
// refused by name because packaging must not guess at its meaning.
function clearPreviousManifest(manifestPath) {
  let stat;
  try {
    stat = lstatSync(manifestPath);
  } catch (error) {
    return error?.code === 'ENOENT'
      ? null : 'build-identity-manifest-unreadable';
  }
  if (!stat.isFile() && !stat.isSymbolicLink()) {
    return 'build-identity-manifest-not-regular-file';
  }
  try {
    unlinkSync(manifestPath);
    return null;
  } catch {
    return 'build-identity-manifest-clear-failed';
  }
}

// Verify the source tree being packaged. Inputs: the repository
// root, the operator-record commit, and a git executor seam for
// tests. Output: null when the head matches and the tree is clean,
// otherwise the named refusal. Clean means status empty and no
// hidden index flag, because skip-worktree and assume-unchanged
// hide tracked changes from status. The manifest itself is
// gitignored, so removing or writing it does not dirty the tree.
function verifyCleanCheckout(repoRoot, expectedCommit, exec) {
  let head;
  try {
    head = exec('git', ['rev-parse', 'HEAD'], {
      cwd: repoRoot, encoding: 'utf8', timeout: 10000,
    }).trim();
  } catch {
    return 'build-identity-checkout-unavailable';
  }
  if (!COMMIT.test(head)) return 'build-identity-checkout-unavailable';
  if (head !== expectedCommit) {
    return 'build-identity-checkout-head-mismatch';
  }
  let status;
  try {
    status = exec('git', ['status', '--porcelain=v1'], {
      cwd: repoRoot, encoding: 'utf8', timeout: 10000,
    });
  } catch {
    return 'build-identity-checkout-unavailable';
  }
  if (status.trim() !== '') return 'build-identity-checkout-dirty';
  let hidden;
  try {
    hidden = hiddenIndexFlag(exec, repoRoot);
  } catch {
    return 'build-identity-checkout-unavailable';
  }
  return hidden
    ? `build-identity-checkout-${hidden}` : null;
}

// Write the manifest atomically in the app directory. The temporary
// file is created exclusively beside the target, fsynced, renamed
// over the cleared target path, then read back and checked field
// by field. Directory fsync is best effort because some platforms
// refuse it; the rename and readback are the proof here, and crash
// durability on those platforms stays a named limit.
function writeManifest(manifestPath, commit, builtAt) {
  const tempPath = join(
    dirname(manifestPath),
    `.build-identity.${randomBytes(8).toString('hex')}.tmp`,
  );
  let fd = null;
  try {
    fd = openSync(tempPath, 'wx', 0o600);
    writeSync(fd, `${JSON.stringify({
      commit, built_at: builtAt,
    })}\n`, null, 'utf8');
    fsyncSync(fd);
    closeSync(fd);
    fd = null;
    renameSync(tempPath, manifestPath);
    try {
      const dirFd = openSync(dirname(manifestPath), 'r');
      try { fsyncSync(dirFd); } finally { closeSync(dirFd); }
    } catch { /* best effort directory durability, see header */ }
    const readBack = JSON.parse(readFileSync(manifestPath, 'utf8'));
    if (readBack?.commit !== commit
      || readBack?.built_at !== builtAt
      || Object.keys(readBack).length !== 2) {
      try { unlinkSync(manifestPath); } catch { /* named below */ }
      return 'build-identity-manifest-readback-mismatch';
    }
    return null;
  } catch {
    if (fd !== null) {
      try { closeSync(fd); } catch { /* cleanup only */ }
    }
    try { unlinkSync(tempPath); } catch { /* cleanup only */ }
    return 'build-identity-manifest-write-failed';
  }
}

// Package the build identity. Inputs: the explicit operator record
// path, the app and repository roots, the current time, and a git
// executor seam for tests. The production command fixes the roots
// to this module tree and accepts no commit, root, or environment
// expectation. Output: the written commit and manifest path, or a
// named refusal with no usable manifest left behind.
export function writeBuildIdentityManifest({
  recordPath = null,
  appDir = APP_DIR,
  repoRoot = join(APP_DIR, '..'),
  nowMs = Date.now(),
  exec = execFileSync,
} = {}) {
  const manifestPath = join(appDir, 'build-identity.json');
  const clearReason = clearPreviousManifest(manifestPath);
  if (clearReason) return refuse(clearReason, manifestPath);
  const record = readExpectedBuildRecord({
    recordPath,
    // The record must live outside the tree being packaged.
    forbiddenRoots: [repoRoot, appDir],
    nowMs,
  });
  if (!record.ok) return refuse(record.reason, manifestPath);
  const checkoutReason = verifyCleanCheckout(
    repoRoot, record.expectedBuildId, exec);
  if (checkoutReason) return refuse(checkoutReason, manifestPath);
  const builtAt = new Date(nowMs).toISOString();
  const writeReason = writeManifest(
    manifestPath, record.expectedBuildId, builtAt);
  if (writeReason) return refuse(writeReason, manifestPath);
  return Object.freeze({
    ok: true,
    reason: null,
    commit: record.expectedBuildId,
    builtAt,
    manifestPath,
  });
}
