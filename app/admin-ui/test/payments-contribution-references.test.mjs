// Lane 4616: account record views carry contribution references, so
// a stacked paid checkout is explained on the admin reconciliation
// report instead of reading as an orphan payment. Malformed slices
// fail closed, never silently dropped or trusted.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createApp } from '../server.mjs';

const PASSWORD = 'local-admin-placeholder';
const NOW = new Date('2026-12-28T04:20:00.000Z');
const DAY = 24 * 3600e3;

async function boot(env) {
  const server = createApp({
    now: () => new Date(NOW),
    env: { ADMIN_UI_LOCAL_PASSWORD: PASSWORD, GOAT_DAILY_RUNS_DIR: join(tmpdir(), 'goat-admin-contrib-empty-runs'), ...env },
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

// One user, two paid billing checkouts. The second checkout stacked
// onto the first pass, so the single entitlement carries the later
// reference as its primary reference and both references as
// contribution slices.
function makeStores({ contributions } = {}) {
  const dir = mkdtempSync(join(tmpdir(), 'goat-admin-contrib-'));
  const localDbPath = join(dir, 'local-db.json');
  const paymentsStorePath = join(dir, 'payments.json');
  const nowMs = NOW.getTime();
  writeFileSync(localDbPath, JSON.stringify({
    users: [{ id: 'usr_real', email: 'real@example.com', roles: ['viewer'], createdAt: '2026-12-27T10:00:00.000Z' }],
    checkouts: [], entitlements: [], founding: [], trials: [], supportThreads: [],
  }));
  const checkout = (reference, createdAtMs) => [reference, {
    reference, userId: 'usr_real', tier: 'jjc', days: 1,
    provider: 'paystack', amountMinor: 20000, currency: 'NGN',
    status: 'paid', paidMinor: 20000, createdAtMs, paidAtMs: createdAtMs,
  }];
  writeFileSync(paymentsStorePath, JSON.stringify({
    version: 1,
    checkouts: [checkout('stack_first_ref', nowMs - DAY), checkout('stack_second_ref', nowMs - 3600e3)],
    entitlements: [['usr_real', {
      userId: 'usr_real', tier: 'jjc', days: 1, reference: 'stack_second_ref',
      source: 'webhook', amountMinor: 20000, grantedAtMs: nowMs - 3600e3,
      startsAtMs: nowMs - DAY, expiresAtMs: nowMs + DAY, revoked: false,
      contributions: contributions ?? [
        { reference: 'stack_first_ref', ms: DAY },
        { reference: 'stack_second_ref', ms: DAY },
      ],
    }]],
    seenEvents: [], mismatches: [],
    auditLog: [], usage: [], confirmCards: [], creditedBoards: [], disputes: [],
  }));
  return { localDbPath, paymentsStorePath };
}

test('a stacked paid checkout is explained, not an orphan payment', async () => {
  const { localDbPath, paymentsStorePath } = makeStores();
  const app = await boot({ GOAT_LOCAL_DB: localDbPath, GOAT_PAYMENTS_STORE_PATH: paymentsStorePath });
  try {
    const entitlements = await app.call('/api/entitlements', app.token);
    assert.equal(entitlements.status, 200, JSON.stringify(entitlements.body));
    const stacked = entitlements.body.entitlements.find((entry) => entry.id === 'stack_second_ref');
    assert.deepEqual(stacked.contributionReferences, ['stack_first_ref', 'stack_second_ref']);

    const payments = await app.call('/api/payments', app.token);
    assert.equal(payments.status, 200, JSON.stringify(payments.body));
    const report = payments.body.reconciliation.report;
    assert.deepEqual(report.orphanPayments, []);
    assert.deepEqual(report.orphanEntitlements, []);
    assert.equal(report.unexplainedCount, 0);
    assert.equal(report.zeroUnexplained, true);
    assert.equal(payments.body.reconciliation.gatePassed, true);
    assert.equal(payments.body.reconciliation.gateState, 'zero_unexplained');
  } finally {
    await new Promise((resolve) => app.server.close(resolve));
  }
});

test('a malformed contribution slice fails closed, never silently read', async () => {
  const { localDbPath, paymentsStorePath } = makeStores({
    contributions: [{ reference: 'stack_first_ref', ms: 'soon' }],
  });
  const app = await boot({ GOAT_LOCAL_DB: localDbPath, GOAT_PAYMENTS_STORE_PATH: paymentsStorePath });
  try {
    const payments = await app.call('/api/payments', app.token);
    assert.equal(payments.status, 503, JSON.stringify(payments.body));
    assert.equal(payments.body.error, 'account_store_corrupt');
  } finally {
    await new Promise((resolve) => app.server.close(resolve));
  }
});
