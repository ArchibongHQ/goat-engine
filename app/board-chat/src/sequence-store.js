// Persisted bundle sequence store: replay protection that survives a
// process restart. Localhost first, $0 spend, no live database.
//
// Store interface (the seam a Neon adapter fills later, unchanged
// semantics, one row per bundle stream):
//   readLastSequence() -> integer >= 0
//     Throws on a corrupt or unavailable store. Never defaults to 0
//     on error: an unreadable store fails closed, it does not reset
//     replay protection. Neon: SELECT last_sequence WHERE stream = $1.
//   claimSequence(sequence) -> boolean
//     Atomically persists sequence and returns true only if it is
//     greater than the stored value; returns false for a replay and
//     writes nothing. Throws on corrupt or unavailable store.
//     Neon: UPDATE ... SET last_sequence = $2
//           WHERE stream = $1 AND last_sequence < $2 RETURNING
//     (row returned means claimed). That adapter is async, so it
//     needs an async consumer variant when it lands; this local
//     adapter is synchronous and no live DB is touched here.
import {
  closeSync, fsyncSync, mkdirSync, openSync, readFileSync, renameSync,
  statSync, unlinkSync, writeFileSync,
} from 'node:fs';
import { dirname } from 'node:path';
import { randomUUID } from 'node:crypto';
import { createBundleConsumer } from '../../board-product/src/index.js';

const STORE_VERSION = 1;
const LOCK_TIMEOUT_MS = 5_000;
const LOCK_STALE_MS = 30_000;

function corrupt(path, why) {
  return new Error(`sequence store corrupt (${why}), failing closed: ${path}`);
}

function readStoreFile(path) {
  let raw;
  try {
    raw = readFileSync(path, 'utf8');
  } catch (err) {
    if (err.code === 'ENOENT') return 0; // fresh store, nothing consumed yet
    throw corrupt(path, `unreadable: ${err.code ?? err.message}`);
  }
  let parsed;
  try {
    parsed = JSON.parse(raw);
  } catch {
    throw corrupt(path, 'not JSON');
  }
  if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)
    || parsed.version !== STORE_VERSION
    || !Number.isInteger(parsed.lastSequence) || parsed.lastSequence < 0) {
    throw corrupt(path, 'unexpected shape');
  }
  return parsed.lastSequence;
}

// Atomic replace: temp file in the same directory, fsync, rename over
// the store, fsync the directory. A crash leaves the old or the new
// value, never a torn file.
function writeStoreFile(path, lastSequence) {
  const tmp = `${path}.tmp-${process.pid}-${randomUUID()}`;
  const body = `${JSON.stringify({
    version: STORE_VERSION, lastSequence, updatedAt: new Date().toISOString(),
  })}\n`;
  try {
    const fd = openSync(tmp, 'wx');
    try {
      writeFileSync(fd, body);
      fsyncSync(fd);
    } finally {
      closeSync(fd);
    }
    renameSync(tmp, path);
  } catch (err) {
    try { unlinkSync(tmp); } catch { /* temp already gone */ }
    throw err;
  }
  try {
    const dirFd = openSync(dirname(path), 'r');
    try { fsyncSync(dirFd); } finally { closeSync(dirFd); }
  } catch { /* rename already landed; directory fsync is best effort */ }
}

const sleepSync = (ms) => Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, ms);

// Local lock file so concurrent processes claim one at a time. The
// claim re-reads inside the lock, so exactly one racer wins a given
// sequence and the rest see it as a replay.
// shortcut: stale-lock takeover after 30s is not race-proof against a
// holder paused that long mid-claim; upgrade to the Neon row claim
// (or flock) before multi-host use.
function acquireLock(path) {
  const lockPath = `${path}.lock`;
  const token = `${process.pid}:${randomUUID()}`;
  const deadline = Date.now() + LOCK_TIMEOUT_MS;
  for (;;) {
    try {
      const fd = openSync(lockPath, 'wx');
      try { writeFileSync(fd, token); } finally { closeSync(fd); }
      return () => {
        try {
          if (readFileSync(lockPath, 'utf8') === token) unlinkSync(lockPath);
        } catch { /* already released or taken over as stale */ }
      };
    } catch (err) {
      if (err.code !== 'EEXIST') throw err;
      try {
        if (Date.now() - statSync(lockPath).mtimeMs > LOCK_STALE_MS) {
          unlinkSync(lockPath);
          continue;
        }
      } catch { continue; } // lock vanished; retry at once
      if (Date.now() >= deadline) {
        throw new Error(`sequence store lock timeout, failing closed: ${path}`);
      }
      sleepSync(10);
    }
  }
}

export function createFileSequenceStore(path) {
  if (!path || typeof path !== 'string') throw new Error('sequence store path required');
  return {
    path,
    readLastSequence: () => readStoreFile(path),
    claimSequence(sequence) {
      if (!Number.isInteger(sequence) || sequence < 1) {
        throw new Error(`sequence must be a positive integer: ${sequence}`);
      }
      mkdirSync(dirname(path), { recursive: true });
      const release = acquireLock(path);
      try {
        if (sequence <= readStoreFile(path)) return false;
        writeStoreFile(path, sequence);
        return true;
      } finally {
        release();
      }
    },
  };
}

// Same interface, process memory only. Explicit opt-in for tests and
// ephemeral local runs; it does not survive a restart.
export function createMemorySequenceStore(initial = 0) {
  if (!Number.isInteger(initial) || initial < 0) throw new Error('initial sequence must be an integer >= 0');
  let lastSequence = initial;
  return {
    readLastSequence: () => lastSequence,
    claimSequence(sequence) {
      if (!Number.isInteger(sequence) || sequence < 1) {
        throw new Error(`sequence must be a positive integer: ${sequence}`);
      }
      if (sequence <= lastSequence) return false;
      lastSequence = sequence;
      return true;
    },
  };
}

// Bundle consumer whose replay state lives in a sequence store.
// Verification runs first on a throwaway in-memory consumer (its
// sequence starts at 0, every other check is the board product
// consumer's own), so a tampered, expired, wrong-key or retired-key
// bundle throws before the store is touched and never consumes its
// sequence. Only a verified bundle reaches the atomic claim; a lost
// claim is a replay. A crash after the claim but before the caller
// serves the board consumes the sequence: fail closed, the next
// bundle carries the next sequence.
export function createPersistedBundleConsumer({ keyring, store } = {}) {
  if (!store?.readLastSequence || !store?.claimSequence) {
    throw new Error('sequence store with readLastSequence and claimSequence required');
  }
  return {
    get lastSequence() { return store.readLastSequence(); },
    consume(envelope, options = {}) {
      store.readLastSequence(); // corrupt store fails closed before anything else
      const verified = createBundleConsumer({ keyring }).consume(envelope, options);
      if (!store.claimSequence(verified.sequence)) {
        throw new Error(`replay or out-of-order sequence ${verified.sequence}`);
      }
      return verified;
    },
  };
}
