// Payments store adapters: the persistence seam.
//
// Adapter contract (sync, smallest shape that keeps money state safe):
//   load()        -> saved state object, or null when nothing saved yet.
//                    Corrupt or unreadable state throws; callers fail
//                    closed and never fall back to empty state.
//   save(state)   -> durable, atomic replace of the whole state.
//   lock(fn)      -> optional. Runs fn under an exclusive lock so a
//                    reload, mutate, save cycle cannot interleave with
//                    another process doing the same. Returns fn result.
//
// The Neon adapter lands behind this same contract when the database
// slice opens (gated, no live DB in this slice): one row per state
// collection entry (checkouts, entitlements, webhook events,
// mismatches, audit, usage, confirm cards, board credits, disputes),
// load as a snapshot read, save as one transaction, lock as a
// Postgres advisory lock. Callers do not change.
import {
  closeSync, existsSync, fsyncSync, mkdirSync, openSync, readFileSync,
  renameSync, rmdirSync, writeSync,
} from 'node:fs';
import { dirname } from 'node:path';
import { randomBytes } from 'node:crypto';

export const corruptError = (detail) => {
  const e = new Error(`payments_store_corrupt: ${detail}`);
  e.code = 'payments_store_corrupt';
  return e;
};

// Shared in-process store. State is cloned in and out so two payments
// instances on one store behave like two processes on one database.
export function createMemoryStore() {
  let saved = null;
  return {
    load: () => (saved === null ? null : structuredClone(saved)),
    save: (state) => { saved = structuredClone(state); },
  };
}

// File store for localhost: JSON state, atomic replace (temp file in
// the same directory, fsync, rename, fsync directory) so a crash mid
// save leaves either the old or the new state, never a torn file.
// shortcut: whole-state JSON and a mkdir spin lock suit one localhost
// process pair; upgrade to the Neon adapter for real concurrency.
export function createFileStore(path, { lockTimeoutMs = 5000 } = {}) {
  if (!path) throw new TypeError('createFileStore needs a path');
  const lockDir = `${path}.lock`;
  return {
    load() {
      let raw;
      try { raw = readFileSync(path, 'utf8'); } catch (e) {
        if (e.code === 'ENOENT') return null;
        throw corruptError(`unreadable store file (${e.code || 'read_error'})`);
      }
      try { return JSON.parse(raw); } catch { throw corruptError('store file is not valid JSON'); }
    },
    save(state) {
      mkdirSync(dirname(path), { recursive: true });
      const tmp = `${path}.tmp-${process.pid}-${randomBytes(6).toString('hex')}`;
      const fd = openSync(tmp, 'w', 0o600);
      try {
        writeSync(fd, JSON.stringify(state));
        fsyncSync(fd);
      } finally { closeSync(fd); }
      renameSync(tmp, path);
      const dirFd = openSync(dirname(path), 'r');
      try { fsyncSync(dirFd); } finally { closeSync(dirFd); }
    },
    lock(fn) {
      mkdirSync(dirname(path), { recursive: true });
      const deadline = Date.now() + lockTimeoutMs;
      for (;;) {
        try { mkdirSync(lockDir); break; } catch (e) {
          if (e.code !== 'EEXIST') throw e;
          // Fail closed rather than mutate without the lock. A stale
          // lock from a crashed process needs a human to remove it.
          if (Date.now() > deadline) throw corruptError('store lock timeout');
          Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 5);
        }
      }
      try { return fn(); } finally { if (existsSync(lockDir)) rmdirSync(lockDir); }
    },
  };
}
