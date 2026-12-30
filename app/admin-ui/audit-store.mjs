// Audit store adapters. One contract, three backends:
//   append(fields) -> frozen hash-chained entry (id, prevHash, hash assigned)
//   entries()      -> entries in chain order
//   verify()       -> { ok, entries } or { ok: false, brokenAt, why }
// Memory is the default and behaves exactly as the old in-process log.
// File is durable local storage: one JSON entry per line, fsynced, with a
// lock file so concurrent appends from other instances or processes extend
// one chain instead of forking it. A corrupt or tampered file fails closed:
// opening, reading, verifying or appending throws AuditStoreCorruptError
// rather than silently starting a fresh chain over the evidence.
// The subscriber storage snapshot store carries the same hash chain in
// the adminAudit collection. The composition root loads it before boot
// and the administrator response gate commits it with the named joins.
// A version conflict fails closed, so a second writer cannot fork the
// chain or overwrite the first writer. No connection string or key is
// read here.
import {
  closeSync, existsSync, fsyncSync, mkdirSync, openSync,
  readFileSync, unlinkSync, writeSync,
} from 'node:fs';
import { dirname } from 'node:path';
import { createHash } from 'node:crypto';

export class AuditStoreCorruptError extends Error {
  constructor(message) {
    super(message);
    this.name = 'AuditStoreCorruptError';
    this.code = 'audit_store_corrupt';
  }
}

// Hash covers every field that matters. Rewriting any earlier entry breaks
// its own hash and every later prevHash link, so tampering is evident.
export function auditHash(entry) {
  return createHash('sha256').update(JSON.stringify([
    entry.prevHash, entry.id, entry.at, entry.actor, entry.role,
    entry.action, entry.target, entry.reason, entry.detail,
  ])).digest('hex');
}

export function verifyAuditChain(entries) {
  let prevHash = 'genesis';
  for (const entry of entries) {
    if (entry.prevHash !== prevHash) return { ok: false, brokenAt: entry.id, why: 'prev_hash_mismatch' };
    if (auditHash(entry) !== entry.hash) return { ok: false, brokenAt: entry.id, why: 'hash_mismatch' };
    prevHash = entry.hash;
  }
  return { ok: true, entries: entries.length };
}

const freezeEntry = (entry) => Object.freeze({
  ...entry, detail: Object.freeze({ ...(entry.detail ?? {}) }),
});

function buildEntry(fields, seq, prevHash) {
  const entry = {
    id: `audit-${seq}`,
    at: fields.at, actor: fields.actor, role: fields.role,
    action: fields.action, target: fields.target, reference: fields.target,
    reason: fields.reason, detail: { ...(fields.detail ?? {}) }, prevHash,
  };
  entry.hash = auditHash(entry);
  return freezeEntry(entry);
}

export function createMemoryAuditStore() {
  const log = [];
  return {
    kind: 'memory',
    append(fields) {
      const entry = buildEntry(fields, log.length + 1,
        log.length ? log[log.length - 1].hash : 'genesis');
      log.push(entry);
      return entry;
    },
    entries() { return [...log]; },
    verify() { return verifyAuditChain(log); },
  };
}

export function createFileAuditStore(path, { lockTimeoutMs = 5000 } = {}) {
  if (!path || typeof path !== 'string') throw new Error('audit log path required');
  mkdirSync(dirname(path), { recursive: true });
  if (!existsSync(path)) closeSync(openSync(path, 'a'));

  // Always read from disk: an external edit must be seen, not masked by a
  // cache. Any parse or chain failure is corruption and fails closed.
  const readAll = () => {
    const raw = readFileSync(path, 'utf8');
    if (!raw.trim()) return [];
    const entries = raw.replace(/\n$/, '').split('\n').map((line, i) => {
      let entry;
      try { entry = JSON.parse(line); } catch {
        throw new AuditStoreCorruptError(`audit log corrupt at line ${i + 1}: not JSON`);
      }
      if (!entry || typeof entry.id !== 'string' || typeof entry.hash !== 'string'
        || typeof entry.prevHash !== 'string') {
        throw new AuditStoreCorruptError(`audit log corrupt at line ${i + 1}: missing chain fields`);
      }
      return freezeEntry(entry);
    });
    const check = verifyAuditChain(entries);
    if (!check.ok) {
      throw new AuditStoreCorruptError(
        `audit log corrupt: ${check.why} at ${check.brokenAt}`);
    }
    return entries;
  };
  readAll(); // refuse to open over a corrupt or tampered log

  const sleep = (ms) => Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, ms);
  const withLock = (fn) => {
    const lockPath = `${path}.lock`;
    const deadline = Date.now() + lockTimeoutMs;
    let fd;
    for (;;) {
      try { fd = openSync(lockPath, 'wx'); break; } catch (e) {
        if (e.code !== 'EEXIST') throw e;
        if (Date.now() > deadline) {
          throw new AuditStoreCorruptError('audit log lock held too long; refusing to append');
        }
        sleep(5);
      }
    }
    try { return fn(); } finally {
      closeSync(fd);
      try { unlinkSync(lockPath); } catch { /* already gone */ }
    }
  };

  return {
    kind: 'file',
    path,
    append(fields) {
      // Under the lock, re-read and re-verify the tail before extending it.
      // That is what keeps concurrent writers on one chain and makes a
      // tampered file refuse new entries instead of chaining onto a forgery.
      return withLock(() => {
        const entries = readAll();
        const tail = entries[entries.length - 1];
        const seq = tail ? Number(tail.id.replace('audit-', '')) + 1 : 1;
        if (!Number.isInteger(seq) || seq < 1) {
          throw new AuditStoreCorruptError(`audit log corrupt: bad tail id ${tail?.id}`);
        }
        const entry = buildEntry(fields, seq, tail ? tail.hash : 'genesis');
        const fd = openSync(path, 'a');
        try {
          writeSync(fd, `${JSON.stringify(entry)}\n`);
          fsyncSync(fd); // durable before the action is reported done
        } finally { closeSync(fd); }
        return entry;
      });
    },
    entries() { return readAll(); },
    verify() {
      try { return verifyAuditChain(readAll()); } catch (e) {
        if (e instanceof AuditStoreCorruptError) {
          return { ok: false, brokenAt: null, why: 'corrupt', detail: e.message };
        }
        throw e;
      }
    },
  };
}

export function createSnapshotAuditStore(initialEntries = [], {
  kind = 'neon', onAppend = null,
} = {}) {
  if (!Array.isArray(initialEntries)) {
    throw new AuditStoreCorruptError('audit snapshot is not a list');
  }
  const log = initialEntries.map((entry) => {
    if (!entry || typeof entry.id !== 'string' || typeof entry.hash !== 'string'
      || typeof entry.prevHash !== 'string') {
      throw new AuditStoreCorruptError('audit snapshot entry is missing chain fields');
    }
    return freezeEntry(structuredClone(entry));
  });
  const check = verifyAuditChain(log);
  if (!check.ok) {
    throw new AuditStoreCorruptError(`audit snapshot corrupt: ${check.why} at ${check.brokenAt}`);
  }
  return {
    kind,
    append(fields) {
      const tail = log[log.length - 1];
      const seq = tail ? Number(tail.id.replace('audit-', '')) + 1 : 1;
      if (!Number.isInteger(seq) || seq < 1) {
        throw new AuditStoreCorruptError(`audit snapshot corrupt: bad tail id ${tail?.id}`);
      }
      const entry = buildEntry(fields, seq, tail ? tail.hash : 'genesis');
      log.push(entry);
      if (onAppend) onAppend(entry);
      return entry;
    },
    entries() { return [...log]; },
    verify() { return verifyAuditChain(log); },
  };
}

export function createNeonAuditStore({ query } = {}) {
  if (typeof query !== 'function') {
    throw new Error('Neon audit store needs an injected query(sql, params) function');
  }
  const notWired = () => {
    throw new Error('Direct Neon audit store is not used. Administrator audit '
      + 'runs through the subscriber storage snapshot seam. '
      + 'Refusing to fall back to memory.');
  };
  return { kind: 'neon', append: notWired, entries: notWired, verify: notWired };
}
