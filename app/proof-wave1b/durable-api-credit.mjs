// PROD-024 durable public API key, idempotency and credit design,
// implemented as a non-colliding proof module.
//
// Today the public API keeps keys and idempotency rows in local
// memory, and conversion credits keep balances in local memory, so
// a restart forgets keys, replays and balances. This module proves
// the durable semantics those stores need, against a single JSON
// file written atomically (write a temporary file, then rename):
//
// - Keys are stored only as a SHA-256 hash and shown once. Revoke
//   and account erase survive a restart.
// - An idempotency key with the same body replays the stored result
//   after a restart and charges nothing twice. The same key with a
//   different body refuses.
// - Credits reserve all or nothing, settle charges only completed
//   or partial targets, a failed target refunds in full, and a
//   repeated settle returns the first receipt.
// - A corrupt store file fails closed. It never silently resets
//   balances or keys to empty, which would hand out free credit
//   and lock out real keys without a trace.
//
// This is not wired into the public application and is not live.
// Production wiring belongs to the owning lane and should use the
// canonical database with transactions and unique constraints on
// the key hash, the idempotency scope and the reservation key. The
// file shape here is the contract that wiring must keep, and the
// tests beside it are the restart proof it must pass.
import { createHash, randomBytes, randomUUID, timingSafeEqual }
  from 'node:crypto';
import { readFileSync, writeFileSync, renameSync, mkdirSync }
  from 'node:fs';
import { dirname } from 'node:path';

const hashKey = (key) => createHash('sha256').update(String(key)).digest('hex');
export const fingerprintBody = (body) =>
  createHash('sha256').update(JSON.stringify(body)).digest('hex');
const CHARGED = new Set(['complete', 'partial']);

function emptyState() {
  return { version: 1, keys: [], idempotency: {}, balances: {},
    reservations: {} };
}

export function createDurableApiCreditStore({ path,
  now = () => Date.now(), maxKeysPerUser = 5,
  idempotencyTtlMs = 24 * 3600e3 } = {}) {
  if (!path) throw new Error('durable store path required');
  let state;
  try {
    state = JSON.parse(readFileSync(path, 'utf8'));
    if (state.version !== 1 || !Array.isArray(state.keys)
      || typeof state.balances !== 'object') {
      throw new Error('shape');
    }
  } catch (error) {
    if (error.code === 'ENOENT') state = emptyState();
    else {
      // Fail closed: a corrupt durable store is an incident, never
      // a reason to start again from empty balances.
      throw new Error(`durable store at ${path} is unreadable or `
        + 'corrupt; refusing to reset keys, replays or balances');
    }
  }
  const persist = () => {
    mkdirSync(dirname(path), { recursive: true });
    const tmp = `${path}.tmp-${process.pid}`;
    writeFileSync(tmp, JSON.stringify(state));
    renameSync(tmp, path);
  };
  const balance = (userId) => state.balances[userId] ?? 0;

  return {
    // Test and seeding seam only. Production balances change through
    // reserve and settle, and through the owning lane grant path.
    seedBalance(userId, credits) {
      if (!Number.isInteger(credits) || credits < 0) {
        throw new Error('credits must be a non-negative integer');
      }
      state.balances[userId] = credits;
      persist();
      return balance(userId);
    },
    balance,
    mintKey(userId, label) {
      const live = state.keys.filter((k) => k.userId === userId && !k.revokedAt);
      if (live.length >= maxKeysPerUser) {
        return { ok: false, reason: 'api_key_limit_reached' };
      }
      const key = `gk_live_${randomBytes(24).toString('base64url')}`;
      const row = { id: `key_${randomBytes(6).toString('hex')}`, userId,
        label: String(label || 'unnamed').slice(0, 60),
        prefix: key.slice(0, 12), keyHash: hashKey(key),
        createdAt: new Date(now()).toISOString(), revokedAt: null };
      state.keys.push(row);
      persist();
      return { ok: true, key, record: { id: row.id, label: row.label,
        prefix: row.prefix, createdAt: row.createdAt } };
    },
    verifyKey(key) {
      if (!key || typeof key !== 'string' || key.length > 200) return null;
      const digest = Buffer.from(hashKey(key));
      const row = state.keys.find((k) => !k.revokedAt
        && timingSafeEqual(Buffer.from(k.keyHash), digest));
      return row ? { userId: row.userId, keyId: row.id } : null;
    },
    revokeKey(userId, id) {
      const row = state.keys.find((k) => k.id === id
        && k.userId === userId && !k.revokedAt);
      if (!row) return false;
      row.revokedAt = new Date(now()).toISOString();
      persist();
      return true;
    },
    eraseUser(userId) {
      const before = state.keys.length;
      state.keys = state.keys.filter((k) => k.userId !== userId);
      delete state.balances[userId];
      persist();
      return before - state.keys.length;
    },
    idempotencyLookup(scope, fingerprint) {
      const row = state.idempotency[scope];
      if (!row || now() - row.at > idempotencyTtlMs) return { state: 'new' };
      if (row.fingerprint !== fingerprint) return { state: 'reused' };
      return { state: 'replay', status: row.status, body: row.body };
    },
    idempotencyStore(scope, fingerprint, status, body) {
      state.idempotency[scope] = { fingerprint, status, body, at: now() };
      persist();
    },
    reserveCredits({ userId, idempotencyKey, targets } = {}) {
      if (!userId || !idempotencyKey || !Array.isArray(targets)
        || targets.length === 0) {
        throw new Error('userId, idempotencyKey and targets required');
      }
      const lines = targets.map((t) => {
        if (!t?.targetBookmaker || !Number.isInteger(t.cost) || t.cost < 1) {
          throw new Error('each target needs a bookmaker and positive integer cost');
        }
        return { targetBookmaker: t.targetBookmaker, cost: t.cost };
      });
      const scope = `${userId}:${idempotencyKey}`;
      const existing = Object.values(state.reservations)
        .find((r) => r.scope === scope);
      if (existing) {
        if (JSON.stringify(existing.lines) !== JSON.stringify(lines)) {
          throw new Error('idempotency key already used for a different reservation');
        }
        return existing.receipt ?? { status: 'reserved',
          reservationId: existing.id, userId, reserved: existing.total,
          charged: 0, refunded: 0, balance: balance(userId), lines,
          idempotentReplay: true };
      }
      const total = lines.reduce((sum, l) => sum + l.cost, 0);
      if (balance(userId) < total) {
        return { status: 'insufficient-credits', reservationId: null,
          userId, reserved: 0, charged: 0, refunded: 0,
          balance: balance(userId), lines };
      }
      state.balances[userId] = balance(userId) - total;
      const id = randomUUID();
      state.reservations[id] = { id, scope, userId, lines, total,
        receipt: null };
      persist();
      return { status: 'reserved', reservationId: id, userId,
        reserved: total, charged: 0, refunded: 0,
        balance: balance(userId), lines };
    },
    settleCredits(reservationId, results) {
      const record = state.reservations[reservationId];
      if (!record) throw new Error('unknown reservation');
      if (record.receipt) return record.receipt;
      const statusByTarget = new Map((results || [])
        .filter((r) => r?.targetBookmaker)
        .map((r) => [r.targetBookmaker, r.status]));
      let charged = 0;
      let refunded = 0;
      const lines = record.lines.map((line) => {
        const status = statusByTarget.get(line.targetBookmaker);
        if (CHARGED.has(status)) {
          charged += line.cost;
          return { ...line, status, outcome: 'charged' };
        }
        refunded += line.cost;
        return { ...line, status: status ?? null, outcome: 'refunded',
          flag: status === undefined ? 'no-result-refunded'
            : 'failed-target-refunded' };
      });
      state.balances[record.userId] = balance(record.userId) + refunded;
      record.receipt = { status: 'settled', reservationId,
        userId: record.userId, reserved: record.total, charged,
        refunded, balance: balance(record.userId), lines };
      persist();
      return record.receipt;
    },
    // Stored rows for proof that no raw key is kept on disk.
    storedKeyRows() { return state.keys.map((k) => ({ ...k })); },
  };
}
