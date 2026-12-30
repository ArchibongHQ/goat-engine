// Independent expected-build operator record.
// Purpose: supply the expected commit for build binding from a
// record made outside the running artefact, for example the merged
// main head recorded by the merge coordinator at merge time. The
// reader has no default path and never falls back to an environment
// value, the checkout head, the artefact manifest, or a caller
// supplied commit, because any of those would let the artefact or
// its caller become its own expectation. Failure behaviour: every
// refusal is named, carries no expected commit, and never throws.
import {
  closeSync, constants, fstatSync, openSync, readFileSync,
  realpathSync,
} from 'node:fs';
import { basename, isAbsolute, relative, resolve, sep } from 'node:path';

export const EXPECTED_BUILD_RECORD_KIND = 'expected-build';
export const OPERATOR_RECORD_SOURCE = 'operator-record';

const COMMIT = /^[0-9a-f]{40}$/;
const MAX_RECORD_BYTES = 16 * 1024; // rule-map: D36 effect=gate
const MAX_CLOCK_SKEW_MS = 5 * 60 * 1000; // rule-map: D36 effect=gate
const RECORD_KEYS = Object.freeze([
  'kind', 'expected_commit', 'recorded_at', 'recorded_by',
  'source_ref',
]);

function refuse(reason) {
  return Object.freeze({
    ok: false,
    expectedBuildId: null,
    source: null,
    recordedAt: null,
    reason,
  });
}

function boundedText(value, max) {
  return typeof value === 'string'
    && value.trim().length > 0
    && value.trim().length <= max
    && !/[\u0000-\u001f\u007f]/.test(value);
}

function insideRoot(path, root) {
  const rel = relative(root, path);
  return rel === '' || (!rel.startsWith(`..${sep}`) && rel !== '..');
}

// Read one operator record. Inputs: an explicit absolute record
// path, roots the record must live outside (the artefact tree),
// and the current time in milliseconds for the future-record
// refusal. The record must carry exactly the expected-build kind,
// the expected commit, when it was recorded, who recorded it, and
// the independent source reference it was recorded from. Output:
// the expected commit with source operator-record, or a named
// refusal with no commit. A manifest-shaped file is refused by the
// exact kind and key checks, a file named build-identity.json is
// refused before reading, and a record inside the artefact tree is
// refused, so the artefact can never supply its own expectation.
export function readExpectedBuildRecord({
  recordPath = null,
  forbiddenRoots = [],
  nowMs = Date.now(),
} = {}) {
  if (typeof recordPath !== 'string' || recordPath.trim() === '') {
    return refuse('expected-build-record-path-missing');
  }
  const path = recordPath.trim();
  if (!isAbsolute(path)) {
    return refuse('expected-build-record-path-not-absolute');
  }
  if (basename(path) === 'build-identity.json') {
    return refuse('expected-build-record-is-artefact-manifest');
  }
  let realPath;
  try {
    realPath = realpathSync(path);
  } catch (error) {
    return refuse(error?.code === 'ENOENT'
      ? 'expected-build-record-missing'
      : 'expected-build-record-unreadable');
  }
  for (const root of Array.isArray(forbiddenRoots)
    ? forbiddenRoots : []) {
    if (typeof root !== 'string' || root.trim() === '') continue;
    let realRoot;
    try {
      realRoot = realpathSync(resolve(root));
    } catch {
      realRoot = resolve(root);
    }
    if (insideRoot(realPath, realRoot)) {
      return refuse('expected-build-record-inside-artefact');
    }
  }
  let fd;
  try {
    // No-follow open: a symlink swapped in after the path checks
    // refuses instead of being read as the operator record.
    fd = openSync(path, constants.O_RDONLY
      | (constants.O_NOFOLLOW || 0));
  } catch (error) {
    return refuse(error?.code === 'ENOENT'
      ? 'expected-build-record-missing'
      : error?.code === 'ELOOP'
        ? 'expected-build-record-not-regular-file'
        : 'expected-build-record-unreadable');
  }
  let record;
  try {
    const stat = fstatSync(fd);
    if (!stat.isFile()) {
      return refuse('expected-build-record-not-regular-file');
    }
    if (stat.size > MAX_RECORD_BYTES) { // rule-map: D36 effect=gate
      return refuse('expected-build-record-too-large');
    }
    record = JSON.parse(readFileSync(fd, 'utf8'));
  } catch {
    return refuse('expected-build-record-invalid');
  } finally {
    try { closeSync(fd); } catch { /* read already decided */ }
  }
  if (!record || typeof record !== 'object' || Array.isArray(record)) {
    return refuse('expected-build-record-invalid');
  }
  const keys = Object.keys(record).sort();
  const expectedKeys = [...RECORD_KEYS].sort();
  if (keys.length !== expectedKeys.length
    || keys.some((key, index) => key !== expectedKeys[index])) {
    return refuse('expected-build-record-invalid');
  }
  const expectedCommit = typeof record.expected_commit === 'string'
    ? record.expected_commit.trim() : '';
  const recordedAtMs = typeof record.recorded_at === 'string'
    ? Date.parse(record.recorded_at) : Number.NaN;
  if (record.kind !== EXPECTED_BUILD_RECORD_KIND
    || !COMMIT.test(expectedCommit)
    || !Number.isFinite(recordedAtMs)
    || !boundedText(record.recorded_by, 100)
    || !boundedText(record.source_ref, 200)) {
    return refuse('expected-build-record-invalid');
  }
  if (Number.isFinite(nowMs)
    && recordedAtMs > nowMs + MAX_CLOCK_SKEW_MS) { // rule-map: D36 effect=gate
    return refuse('expected-build-record-from-future');
  }
  return Object.freeze({
    ok: true,
    expectedBuildId: expectedCommit,
    source: OPERATOR_RECORD_SOURCE,
    recordedAt: new Date(recordedAtMs).toISOString(),
    reason: null,
  });
}
