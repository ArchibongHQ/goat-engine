// CP-34 credit metering with reserve and refund.
//
// Charge order, documented: targets are reserved in the order the
// caller lists them, all or nothing. If the balance cannot cover the
// whole reservation, nothing is reserved and nothing is charged.
// After the attempt, settle charges only targets that completed or
// partly converted. A failed, killed or unknown-status target is
// refunded in full, so a failed target costs nothing. Every receipt
// shows the charge, the refund and the balance after the movement.
// Credits are tool credits only. They are not money and the ledger
// never holds money. Tier quota stays separate and unchanged.
import { randomUUID } from 'node:crypto';

const CHARGED_STATUSES = new Set(['complete', 'partial']);

function checkName(value, field) {
  if (typeof value !== 'string' || !value.trim()) {
    throw new Error(`${field} required`);
  }
  return value;
}

export function createCreditLedger(initial = {}) {
  if (!initial || typeof initial !== 'object' || Array.isArray(initial)) {
    throw new Error('initial balances must be an object');
  }
  const balances = new Map();
  for (const [userId, balance] of Object.entries(initial)) {
    checkName(userId, 'userId');
    if (!Number.isInteger(balance) || balance < 0) {
      throw new Error(`balance for ${userId} must be a non-negative integer`);
    }
    balances.set(userId, balance);
  }
  const reservations = new Map(); // reservationId -> record
  const byKey = new Map(); // userId:idempotencyKey -> reservationId

  const balance = (userId) => balances.get(userId) ?? 0;

  function reserve({ userId, idempotencyKey, targets } = {}) {
    checkName(userId, 'userId');
    checkName(idempotencyKey, 'idempotencyKey');
    if (!Array.isArray(targets) || targets.length === 0) {
      throw new Error('at least one target required');
    }
    const lines = targets.map((t) => {
      checkName(t?.targetBookmaker, 'targetBookmaker');
      if (!Number.isInteger(t.cost) || t.cost < 1) {
        throw new Error('cost must be a positive integer');
      }
      return { targetBookmaker: t.targetBookmaker, cost: t.cost };
    });
    if (new Set(lines.map((l) => l.targetBookmaker)).size !== lines.length) {
      throw new Error('targets must not repeat a bookmaker');
    }
    const key = `${userId}:${idempotencyKey}`;
    const existingId = byKey.get(key);
    if (existingId) {
      const existing = reservations.get(existingId);
      if (JSON.stringify(existing.lines) !== JSON.stringify(lines)) {
        throw new Error('idempotency key already used for a different reservation');
      }
      return existing.receipt ?? {
        status: 'reserved', reservationId: existingId, userId,
        reserved: existing.total, charged: 0, refunded: 0,
        balance: balance(userId), lines: existing.lines, idempotentReplay: true,
      };
    }
    const total = lines.reduce((sum, l) => sum + l.cost, 0);
    if (balance(userId) < total) {
      return { status: 'insufficient-credits', reservationId: null, userId,
        reserved: 0, charged: 0, refunded: 0, balance: balance(userId),
        lines, flags: ['insufficient-credits'] };
    }
    balances.set(userId, balance(userId) - total);
    const reservationId = randomUUID();
    reservations.set(reservationId,
      { userId, lines, total, receipt: null });
    byKey.set(key, reservationId);
    return { status: 'reserved', reservationId, userId, reserved: total,
      charged: 0, refunded: 0, balance: balance(userId), lines };
  }

  function settle(reservationId, results) {
    const record = reservations.get(reservationId);
    if (!record) throw new Error('unknown reservation');
    if (record.receipt) return record.receipt;
    if (!Array.isArray(results)) throw new Error('results must be an array');
    const statusByTarget = new Map();
    for (const r of results) {
      if (r && typeof r.targetBookmaker === 'string') {
        statusByTarget.set(r.targetBookmaker, r.status);
      }
    }
    let charged = 0;
    let refunded = 0;
    const lines = record.lines.map((line) => {
      const status = statusByTarget.get(line.targetBookmaker);
      if (CHARGED_STATUSES.has(status)) {
        charged += line.cost;
        return { ...line, status, outcome: 'charged' };
      }
      refunded += line.cost;
      const flag = status === undefined ? 'no-result-refunded'
        : status === 'failed' || status === 'adapter-killed'
          ? 'failed-target-refunded' : 'unknown-status-refunded';
      return { ...line, status: status ?? null, outcome: 'refunded', flag };
    });
    balances.set(record.userId, balance(record.userId) + refunded);
    record.receipt = { status: 'settled', reservationId,
      userId: record.userId, reserved: record.total, charged, refunded,
      balance: balance(record.userId), lines };
    return record.receipt;
  }

  return { balance, reserve, settle };
}
