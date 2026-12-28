// Lane 4500: one reconciliation report definition governs the
// payments module and the admin payments route, with zero
// unexplained difference as the gate. Placeholder seed rows never
// count toward the gate, and an unjoined store never reads as a
// false zero.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { buildReconciliationReport } from '../../payments/payments.mjs';
import { createApp } from '../server.mjs';

const PASSWORD = 'local-admin-placeholder';
const NOW = new Date('2026-12-28T03:20:00.000Z');
const DAY = 24 * 3600e3;

test('a clean book reconciles to zero unexplained difference', () => {
  const report = buildReconciliationReport({
    atMs: NOW.getTime(),
    payments: [
      { reference: 'paid_ref', userId: 'usr_1', status: 'paid', amountMinor: 20000 },
      { reference: 'success_ref', userId: 'usr_1', status: 'success', amountMinor: 189900 },
      { reference: 'pending_ref', userId: 'usr_2', status: 'pending', amountMinor: 20000 },
      { reference: 'underpaid_ref', userId: 'usr_2', status: 'underpaid', amountMinor: 59900 },
      { reference: 'refunded_ref', userId: 'usr_3', status: 'refunded', amountMinor: 20000 },
      { reference: 'disputed_ref', userId: 'usr_3', status: 'disputed', amountMinor: 20000 },
    ],
    entitlements: [
      { reference: 'success_ref', userId: 'usr_1', source: 'poller', contributionReferences: ['paid_ref'] },
      { reference: 'admin_ref', userId: 'usr_9', source: 'admin' },
    ],
    mismatches: [],
  });
  assert.equal(report.total, 6);
  assert.equal(report.paidCount, 2);
  assert.equal(report.paidMinor, 209900);
  assert.equal(report.pendingCount, 1);
  assert.equal(report.underpaidCount, 1);
  assert.equal(report.refundedCount, 1);
  assert.equal(report.disputedCount, 1);
  assert.deepEqual(report.orphanPayments, []);
  assert.deepEqual(report.orphanEntitlements, []);
  assert.equal(report.unexplainedCount, 0);
  assert.equal(report.zeroUnexplained, true);
});

test('orphans, mismatches, duplicates and bad rows are unexplained by reference', () => {
  const report = buildReconciliationReport({
    payments: [
      { reference: 'orphan_pay', userId: 'usr_1', status: 'paid', amountMinor: 20000 },
      { reference: 'dup_ref', userId: 'usr_1', status: 'pending', amountMinor: 20000 },
      { reference: 'dup_ref', userId: 'usr_1', status: 'pending', amountMinor: 20000 },
      { reference: 'bad_amount', userId: 'usr_2', status: 'pending', amountMinor: null },
      { reference: 'bad_status', userId: 'usr_2', status: 'mystery', amountMinor: 20000 },
      { reference: 'wrong_user', userId: 'usr_3', status: 'paid', amountMinor: 20000 },
    ],
    entitlements: [
      { reference: 'orphan_ent', userId: 'usr_1', source: 'webhook' },
      { reference: 'wrong_user', userId: 'usr_4', source: 'webhook' },
    ],
    mismatches: [
      { reference: 'unknown_ref', reason: 'unknown_reference' },
      { reference: null, reason: 'no_reference' },
      { reference: 'orphan_pay', reason: 'amount_mismatch' },
    ],
  });
  assert.deepEqual(report.orphanPayments, ['orphan_pay', 'wrong_user']);
  assert.deepEqual(report.orphanEntitlements, ['orphan_ent', 'wrong_user']);
  assert.equal(report.mismatchCount, 3);
  assert.deepEqual(report.duplicateReferences, ['dup_ref']);
  // Distinct problem references: orphan_pay, wrong_user, orphan_ent,
  // unknown_ref, dup_ref, bad_amount, bad_status, plus one mismatch
  // with no reference. The mismatch on orphan_pay counts once.
  assert.equal(report.unexplainedCount, 8);
  assert.equal(report.zeroUnexplained, false);
});

async function boot(env, seed = {}) {
  const server = createApp({
    now: () => new Date(NOW),
    env: { ADMIN_UI_LOCAL_PASSWORD: PASSWORD, GOAT_DAILY_RUNS_DIR: join(tmpdir(), 'goat-admin-recon-empty-runs'), ...env },
    seed,
  });
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  const base = `http://127.0.0.1:${server.address().port}`;
  const call = async (path, token) => {
    const response = await fetch(base + path, {
      headers: token ? { authorization: `Bearer ${token}` } : {},
    });
    return { status: response.status, body: await response.json().catch(() => ({})) };
  };
  const login = await fetch(`${base}/api/auth/login`, {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ username: 'owner', password: PASSWORD }),
  });
  const { token } = await login.json();
  return { server, call, token };
}

function makeStores({ orphan = true } = {}) {
  const dir = mkdtempSync(join(tmpdir(), 'goat-admin-recon-'));
  const localDbPath = join(dir, 'local-db.json');
  const paymentsStorePath = join(dir, 'payments.json');
  const nowMs = NOW.getTime();
  writeFileSync(localDbPath, JSON.stringify({
    users: [{ id: 'usr_real', email: 'real@example.com', roles: ['viewer'], createdAt: '2026-12-27T10:00:00.000Z' }],
    checkouts: [{
      reference: 'local_paid_ref', userId: 'usr_real', tier: 'jjc', days: 1,
      provider: 'paystack', amountMinor: 20000, currency: 'NGN',
      status: 'paid', createdAt: nowMs - DAY,
    }],
    entitlements: [{
      userId: 'usr_real', tier: 'jjc', reference: 'local_paid_ref',
      provider: 'paystack', grantedAt: nowMs - DAY, expiresAt: nowMs + DAY,
      source: 'webhook',
    }],
    founding: [], trials: [], supportThreads: [],
  }));
  writeFileSync(paymentsStorePath, JSON.stringify({
    version: 1,
    checkouts: orphan ? [['goat_orphan_ref', {
      reference: 'goat_orphan_ref', userId: 'usr_real', tier: 'jjc', days: 1,
      provider: 'paystack', amountMinor: 20000, currency: 'NGN',
      status: 'paid', paidMinor: 20000, createdAtMs: nowMs - DAY, paidAtMs: nowMs - DAY,
    }]] : [],
    entitlements: [],
    seenEvents: [],
    mismatches: orphan ? [{ reference: 'unknown_ref', reason: 'unknown_reference', atMs: nowMs - 3600e3 }] : [],
    auditLog: [], usage: [], confirmCards: [], creditedBoards: [], disputes: [],
  }));
  return { localDbPath, paymentsStorePath };
}

test('admin payments route wires the report over joined records only', async () => {
  const { localDbPath, paymentsStorePath } = makeStores();
  const app = await boot(
    { GOAT_LOCAL_DB: localDbPath, GOAT_PAYMENTS_STORE_PATH: paymentsStorePath },
    { payments: [{ id: 'seed-pay', userId: 'seed-user', amount: 200, status: 'paid', reconciled: true }] },
  );
  try {
    const payments = await app.call('/api/payments', app.token);
    assert.equal(payments.status, 200, JSON.stringify(payments.body));
    const recon = payments.body.reconciliation;
    assert.equal(recon.total, 3);
    assert.equal(recon.report.scope, 'joined_records');
    assert.equal(recon.report.placeholderExcluded, 1);
    assert.equal(recon.report.total, 2);
    assert.equal(recon.report.paidMinor, 40000);
    assert.deepEqual(recon.report.orphanPayments, ['goat_orphan_ref']);
    assert.equal(recon.report.unexplainedCount, 2);
    assert.equal(recon.report.zeroUnexplained, false);
    assert.equal(recon.gatePassed, false);
    assert.equal(recon.gateState, 'unexplained_difference');
  } finally {
    await new Promise((resolve) => app.server.close(resolve));
  }
});

test('a clean joined book passes the gate and an unjoined store never does', async () => {
  const { localDbPath, paymentsStorePath } = makeStores({ orphan: false });
  const clean = await boot({ GOAT_LOCAL_DB: localDbPath, GOAT_PAYMENTS_STORE_PATH: paymentsStorePath });
  try {
    const payments = await clean.call('/api/payments', clean.token);
    assert.equal(payments.body.reconciliation.report.unexplainedCount, 0);
    assert.equal(payments.body.reconciliation.gatePassed, true);
    assert.equal(payments.body.reconciliation.gateState, 'zero_unexplained');
  } finally {
    await new Promise((resolve) => clean.server.close(resolve));
  }

  const unjoined = await boot({});
  try {
    const payments = await unjoined.call('/api/payments', unjoined.token);
    assert.equal(payments.body.reconciliation.gatePassed, false);
    assert.equal(payments.body.reconciliation.gateState, 'not_joined');
  } finally {
    await new Promise((resolve) => unjoined.server.close(resolve));
  }
});
