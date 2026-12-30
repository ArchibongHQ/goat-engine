// Payments store adapters: the persistence seam.
//
// Adapter contract (sync, smallest shape that keeps money state safe):
//   load()        -> saved state object, or null when nothing saved yet.
//                    Corrupt or unreadable state throws; callers fail
//                    closed and never fall back to empty state.
//   save(state)   -> durable, atomic replace of the whole state. In
//                    the file and database shaped adapters, one store
//                    object per writer, the save refuses with a
//                    conflict error when the saved snapshot moved
//                    since this instance last loaded or saved, so a
//                    stale writer can never overwrite a newer state.
//                    Reload, then retry. The memory store is one
//                    shared in-process object and carries no stale
//                    guard, because its callers reload before mutate
//                    in the same synchronous section.
//   lock(fn)      -> optional, synchronous only. Runs fn under an
//                    exclusive lock so a reload, mutate, save cycle
//                    cannot interleave with another process doing
//                    the same. Returns fn result. An async callback
//                    is outside the contract: the lock releases when
//                    the callback returns, not when a promise settles.
//   snapshotDigest() -> optional, only as a pair with seenDigest.
//                    Digest of the current saved snapshot, or null
//                    when none exists, so callers can skip parsing
//                    an unchanged snapshot.
//   seenDigest()  -> required partner of snapshotDigest. Digest of
//                    the snapshot this instance last loaded or
//                    saved, or null only when none exists. Without
//                    it, a deleted snapshot is indistinguishable
//                    from a loaded digest of null, so callers must
//                    not skip a reload on snapshotDigest alone.
//
// The Neon adapter lands behind this same contract when the database
// slice opens (gated, no live DB in this slice): one row per state
// collection entry (checkouts, entitlements, webhook events,
// mismatches, audit, usage, confirm cards, board credits, disputes),
// load as a snapshot read, save as one transaction guarded by the
// snapshot version the writer loaded, lock as a Postgres advisory
// lock. Callers do not change. The file store below keeps the same
// shape with a content digest standing in for the snapshot version,
// which is what the synthetic single writer and restart proof runs
// against until the deployed adapter exists.
import {
  closeSync, fsyncSync, lstatSync, mkdirSync, openSync, readFileSync,
  renameSync, rmSync, statSync, unlinkSync, writeFileSync, writeSync,
} from 'node:fs';
import { dirname, join } from 'node:path';
import { createHash, randomBytes } from 'node:crypto';

export const corruptError = (detail) => {
  const e = new Error(`payments_store_corrupt: ${detail}`);
  e.code = 'payments_store_corrupt';
  return e;
};

export const conflictError = (detail) => {
  const e = new Error(`payments_store_conflict: ${detail}`);
  e.code = 'payments_store_conflict';
  return e;
};

const digestOf = (raw) => createHash('sha256').update(raw).digest('hex');

// Shared in-process store. State is cloned in and out so two payments
// instances on one store behave like two processes on one database.
// One shared object has one writer at a time by construction in a
// single thread, so the stale snapshot guard lives in the file and
// Neon shaped adapters, where separate instances can race.
export function createMemoryStore() {
  let saved = null;
  return {
    load: () => (saved === null ? null : structuredClone(saved)),
    save: (state) => {
      if (!state || typeof state !== 'object' || Array.isArray(state)) {
        throw new TypeError('payments store save needs a state object');
      }
      saved = structuredClone(state);
    },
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
  // Digest of the snapshot this instance last loaded or saved.
  // Undefined means this instance has seen nothing yet, null means
  // it saw no saved state. A save whose on-disk digest differs is
  // a stale writer and refuses instead of overwriting.
  let seenDigest;
  let lockDepth = 0;

  function readCurrent() {
    let raw;
    try { raw = readFileSync(path, 'utf8'); } catch (e) {
      if (e.code === 'ENOENT') return { state: null, digest: null };
      throw corruptError(`unreadable store file (${e.code || 'read_error'})`);
    }
    let state;
    try { state = JSON.parse(raw); } catch {
      throw corruptError('store file is not valid JSON');
    }
    return { state, digest: digestOf(raw) };
  }

  function saveLocked(state) {
    if (!state || typeof state !== 'object' || Array.isArray(state)) {
      throw new TypeError('payments store save needs a state object');
    }
    // A hard linked or symlinked snapshot would split into two
    // divergent copies at the atomic rename. Refuse instead of
    // breaking the link or replacing it.
    try {
      if (lstatSync(path).isSymbolicLink()) {
        throw conflictError('saved state path is a symbolic link; point the store at the real file, then retry');
      }
      if (statSync(path).nlink > 1) {
        throw conflictError('saved state file has an extra hard link; remove the extra link, then retry');
      }
    } catch (e) {
      if (e.code !== 'ENOENT') throw e;
    }
    const current = readCurrent();
    if (seenDigest === undefined) {
      // Blind first save may create the snapshot, never replace one
      // this instance has not read.
      if (current.digest !== null) {
        throw conflictError('saved state exists but this writer never loaded it; reload, then retry');
      }
    } else if (current.digest !== seenDigest) {
      throw conflictError('saved state changed since this writer loaded it; reload, then retry');
    }
    mkdirSync(dirname(path), { recursive: true });
    const raw = JSON.stringify(state);
    if (typeof raw !== 'string') {
      throw new TypeError('payments store state did not serialise to JSON text');
    }
    const tmp = `${path}.tmp-${process.pid}-${randomBytes(6).toString('hex')}`;
    const fd = openSync(tmp, 'w', 0o600);
    try {
      writeSync(fd, raw);
      fsyncSync(fd);
    } catch (e) {
      try { unlinkSync(tmp); } catch { /* already gone */ }
      throw e;
    } finally { closeSync(fd); }
    renameSync(tmp, path);
    // Directory fsync is unavailable on Windows (EPERM on a read-only
    // directory handle). POSIX keeps the durability fence.
    if (process.platform !== 'win32') {
      const dirFd = openSync(dirname(path), 'r');
      try { fsyncSync(dirFd); } finally { closeSync(dirFd); }
    }
    seenDigest = digestOf(raw);
  }

  const store = {
    load() {
      const current = readCurrent();
      seenDigest = current.digest;
      return current.state;
    },
    save(state) {
      // Take the lock when the caller has not, so the stale check
      // and the rename are one atomic step against other writers.
      if (lockDepth > 0) return saveLocked(state);
      return store.lock(() => saveLocked(state));
    },
    seenDigest() { return seenDigest === undefined ? null : seenDigest; },
    snapshotDigest() {
      let raw;
      try { raw = readFileSync(path, 'utf8'); } catch (e) {
        if (e.code === 'ENOENT') return null;
        throw corruptError(`unreadable store file (${e.code || 'read_error'})`);
      }
      return digestOf(raw);
    },
    lock(fn) {
      if (lockDepth > 0) return fn();
      mkdirSync(dirname(path), { recursive: true });
      const deadline = Date.now() + lockTimeoutMs;
      const token = randomBytes(16).toString('hex');
      for (;;) {
        try {
          mkdirSync(lockDir);
          // Owner token inside the lock directory. Release removes
          // the lock only while the token still matches, so a lock
          // replaced during recovery is never removed by the first
          // owner on exit.
          writeFileSync(join(lockDir, 'owner.json'),
            JSON.stringify({ pid: process.pid, token }), { mode: 0o600 });
          break;
        } catch (e) {
          if (e.code !== 'EEXIST') throw e;
          // Fail closed rather than mutate without the lock. A stale
          // lock from a crashed process needs a human to remove it.
          if (Date.now() > deadline) throw corruptError('store lock timeout');
          Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 5);
        }
      }
      lockDepth += 1;
      try { return fn(); } finally {
        lockDepth -= 1;
        try {
          const owner = JSON.parse(readFileSync(join(lockDir, 'owner.json'), 'utf8'));
          if (owner.token === token) rmSync(lockDir, { recursive: true, force: true });
        } catch { /* missing or replaced lock is not ours to remove */ }
      }
    },
  };
  return store;
}
