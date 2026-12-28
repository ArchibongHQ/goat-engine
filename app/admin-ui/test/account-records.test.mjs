import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createApp } from '../server.mjs';

const PASSWORD = 'local-admin-placeholder';
const NOW = new Date('2026-12-20T12:00:00.000Z');
const DAY = 24 * 3600e3;

function makeStores() {
  const dir = mkdtempSync(join(tmpdir(), 'goat-admin-account-records-'));
  const localDbPath = join(dir, 'local-db.json');
  const paymentsStorePath = join(dir, 'payments.json');
  const nowMs = NOW.getTime();
  writeFileSync(localDbPath, JSON.stringify({
    users: [
      {
        id: 'usr_real', email: 'real@example.com', displayName: 'Real User',
        password: { salt: 'private-salt', hash: 'private-password-hash' },
        clerkId: 'private-clerk-id', telegramId: 'private-telegram-id',
        roles: ['viewer'], paused: false, excluded: false,
        createdAt: '2026-12-19T10:00:00.000Z',
        legalVersion: '2026-12-draft', legalAcceptedAt: '2026-12-19T10:01:00.000Z',
      },
      {
        id: 'usr_trial', email: 'trial@example.com', password: null,
        authProvider: 'clerk', roles: ['viewer'], paused: false, excluded: false,
        createdAt: '2026-12-20T09:00:00.000Z', legalVersion: null, legalAcceptedAt: null,
      },
    ],
    sessions: [{ tokenHash: 'private-session-hash', userId: 'usr_real' }],
    checkouts: [
      {
        reference: 'local_paid_ref', userId: 'usr_real', tier: 'jjc', days: 1,
        provider: 'paystack', amountMinor: 20000, currency: 'NGN',
        status: 'paid', createdAt: nowMs - DAY,
      },
      {
        reference: 'local_pending_ref', userId: 'usr_trial', tier: 'jjc', days: 1,
        provider: 'paystack', amountMinor: 20000, currency: 'NGN',
        status: 'pending', createdAt: nowMs - 3600e3,
      },
    ],
    entitlements: [{
      userId: 'usr_real', tier: 'jjc', reference: 'local_paid_ref',
      provider: 'paystack', grantedAt: nowMs - DAY, expiresAt: nowMs + DAY,
      source: 'webhook',
    }],
    founding: [{ userId: 'usr_real', seq: 1, badge: 'Founding member', lockedAt: nowMs - DAY }],
    trials: [{ userId: 'usr_trial', startedAt: nowMs - 3600e3, expiresAt: nowMs + 23 * 3600e3 }],
    supportThreads: [],
  }));
  writeFileSync(paymentsStorePath, JSON.stringify({
    version: 1,
    checkouts: [
      ['goat_paid_ref', {
        reference: 'goat_paid_ref', userId: 'usr_real', tier: 'obong-owo', days: 7,
        provider: 'paystack', amountMinor: 189900, currency: 'NGN',
        status: 'paid', paidMinor: 189900, createdAtMs: nowMs - DAY, paidAtMs: nowMs - DAY,
      }],
      ['goat_pending_ref', {
        reference: 'goat_pending_ref', userId: 'usr_trial', tier: 'jjc', days: 1,
        provider: 'paystack', amountMinor: 20000, currency: 'NGN',
        status: 'pending', createdAtMs: nowMs - 3600e3,
      }],
    ],
    entitlements: [['usr_real', {
      userId: 'usr_real', tier: 'odogwu', days: 1, reference: 'goat_paid_ref',
      source: 'webhook', amountMinor: 59900, grantedAtMs: nowMs - DAY,
      startsAtMs: nowMs - DAY, expiresAtMs: nowMs + DAY, revoked: false,
      contributions: [{ reference: 'goat_paid_ref', ms: DAY }],
      queued: {
        userId: 'usr_real', tier: 'jjc', days: 1, reference: 'goat_queued_ref',
        source: 'webhook', amountMinor: 20000, grantedAtMs: nowMs - DAY,
        startsAtMs: nowMs + DAY, expiresAtMs: nowMs + 2 * DAY, revoked: false,
        contributions: [{ reference: 'goat_queued_ref', ms: DAY }],
      },
    }]],
    seenEvents: ['private-event-id'],
    mismatches: [{ reference: 'unknown_ref', reason: 'unknown_reference', atMs: nowMs - 3600e3 }],
    auditLog: [], usage: [], confirmCards: [], creditedBoards: [], disputes: [],
  }));
  return { localDbPath, paymentsStorePath };
}

async function boot(env, seed = {}) {
  const server = createApp({
    now: () => new Date(NOW),
    env: { ADMIN_UI_LOCAL_PASSWORD: PASSWORD, GOAT_DAILY_RUNS_DIR: join(tmpdir(), 'goat-admin-account-empty-runs'), ...env },
    seed,
  });
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  const base = `http://127.0.0.1:${server.address().port}`;
  const call = async (path, { method = 'GET', token, body } = {}) => {
    const response = await fetch(base + path, {
      method,
      headers: {
        'content-type': 'application/json',
        ...(token ? { authorization: `Bearer ${token}` } : {}),
      },
      ...(body ? { body: JSON.stringify(body) } : {}),
    });
    return { status: response.status, body: await response.json().catch(() => ({})) };
  };
  const login = async (role = 'admin', stepUp = false) => {
    const result = await call('/api/auth/login', { method: 'POST', body: { username: role, password: PASSWORD } });
    assert.equal(result.status, 200, JSON.stringify(result.body));
    if (stepUp) {
      const stepped = await call('/api/auth/step-up', {
        method: 'POST', token: result.body.token, body: { password: PASSWORD },
      });
      assert.equal(stepped.status, 200, JSON.stringify(stepped.body));
    }
    return result.body.token;
  };
  return { server, call, login };
}

test('admin account screens read real local and billing records without private fields', async () => {
  const { localDbPath, paymentsStorePath } = makeStores();
  const app = await boot(
    { GOAT_LOCAL_DB: localDbPath, GOAT_PAYMENTS_STORE_PATH: paymentsStorePath },
    {
      users: [{ id: 'seed-user', tier: 'jjc', status: 'active' }],
      entitlements: [{ id: 'seed-ent', userId: 'seed-user', tier: 'jjc', status: 'active', expiresAt: new Date(NOW.getTime() + DAY).toISOString() }],
      payments: [{ id: 'seed-pay', userId: 'seed-user', amount: 200, status: 'paid', reconciled: true }],
    },
  );
  try {
    const token = await app.login('owner');
    const overview = await app.call('/api/overview', { token });
    assert.equal(overview.status, 200, JSON.stringify(overview.body));
    assert.equal(overview.body.joined, true);
    assert.equal(overview.body.billingJoined, true);
    assert.equal(overview.body.counts.users, 3);
    assert.equal(overview.body.counts.entitlements, 4);
    assert.equal(overview.body.counts.payments, 5);
    assert.equal(overview.body.counts.consentRecords, 1);
    assert.equal(overview.body.tiers.find((tier) => tier.code === 'odogwu').users, 1);
    assert.equal(overview.body.tiers.find((tier) => tier.code === 'free-trial').users, 1);
    assert.equal(overview.body.tiers.find((tier) => tier.code === 'jjc').users, 1);

    const users = await app.call('/api/users', { token });
    assert.equal(users.status, 200, JSON.stringify(users.body));
    assert.equal(users.body.joined, true);
    assert.equal(users.body.billingJoined, true);
    const real = users.body.users.find((user) => user.id === 'usr_real');
    assert.equal(real.email, 'real@example.com');
    assert.equal(real.tier, 'odogwu');
    assert.equal(real.source, 'public_app_store');
    assert.equal(real.readOnly, true);
    assert.equal(real.foundingBadge, true);
    assert.equal(real.betaCohort, 'founding');
    const trial = users.body.users.find((user) => user.id === 'usr_trial');
    assert.equal(trial.tier, 'free-trial');
    assert.equal(trial.trialActive, true);
    assert.equal(users.body.betaCohort.founding, 1);
    assert.equal(users.body.consentRecords.length, 1);
    assert.equal(users.body.consentRecords[0].version, '2026-12-draft');

    const entitlements = await app.call('/api/entitlements', { token });
    assert.equal(entitlements.status, 200, JSON.stringify(entitlements.body));
    assert.equal(entitlements.body.entitlements.length, 4);
    assert.ok(entitlements.body.entitlements.some((entry) => entry.id === 'goat_paid_ref' && entry.status === 'active' && entry.source === 'billing_store'));
    assert.ok(entitlements.body.entitlements.some((entry) => entry.id === 'goat_queued_ref' && entry.status === 'queued'));
    assert.ok(entitlements.body.entitlements.some((entry) => entry.id === 'local_paid_ref' && entry.status === 'active' && entry.source === 'public_app_store'));

    const payments = await app.call('/api/payments', { token });
    assert.equal(payments.status, 200, JSON.stringify(payments.body));
    assert.equal(payments.body.payments.length, 5);
    const paid = payments.body.payments.find((payment) => payment.id === 'goat_paid_ref');
    assert.equal(paid.amount, 1899);
    assert.equal(paid.amountMinor, 189900);
    assert.equal(paid.currency, 'NGN');
    assert.equal(paid.reconciled, true);
    assert.equal(paid.readOnly, true);
    assert.equal(payments.body.reconciliation.total, 5);
    assert.equal(payments.body.reconciliation.mismatches, 3);
    assert.equal(payments.body.reconciliation.mismatchQueue.length, 1);
    assert.equal(payments.body.reconciliation.mismatchQueue[0].reason, 'unknown_reference');

    const shown = JSON.stringify([overview.body, users.body, entitlements.body, payments.body]);
    for (const privateValue of [
      'private-salt', 'private-password-hash', 'private-clerk-id',
      'private-telegram-id', 'private-session-hash', 'private-event-id',
    ]) assert.equal(shown.includes(privateValue), false, privateValue);
  } finally {
    await new Promise((resolve) => app.server.close(resolve));
  }
});

test('real account records stay read only until write-through proof exists', async () => {
  const { localDbPath, paymentsStorePath } = makeStores();
  const beforeLocal = readFileSync(localDbPath, 'utf8');
  const beforePayments = readFileSync(paymentsStorePath, 'utf8');
  const app = await boot({ GOAT_LOCAL_DB: localDbPath, GOAT_PAYMENTS_STORE_PATH: paymentsStorePath });
  try {
    const token = await app.login('owner', true);
    const suspended = await app.call('/api/users/usr_real/suspend', {
      method: 'POST', token, body: { suspended: true, reason: 'operator review' },
    });
    assert.equal(suspended.status, 409, JSON.stringify(suspended.body));
    assert.equal(suspended.body.error, 'real_record_read_only');
    const extended = await app.call('/api/entitlements/goat_paid_ref/extend', {
      method: 'POST', token, body: { days: 1, reason: 'operator review' },
    });
    assert.equal(extended.status, 409, JSON.stringify(extended.body));
    assert.equal(extended.body.error, 'real_record_read_only');
    const reconciled = await app.call('/api/payments/local_pending_ref/reconcile', {
      method: 'POST', token, body: { reason: 'operator review' },
    });
    assert.equal(reconciled.status, 409, JSON.stringify(reconciled.body));
    assert.equal(reconciled.body.error, 'real_record_read_only');
    assert.equal(readFileSync(localDbPath, 'utf8'), beforeLocal);
    assert.equal(readFileSync(paymentsStorePath, 'utf8'), beforePayments);
  } finally {
    await new Promise((resolve) => app.server.close(resolve));
  }
});

test('unjoined and corrupt account stores stay honest and fail closed', async () => {
  const unjoined = await boot({});
  try {
    const token = await unjoined.login('admin');
    const users = await unjoined.call('/api/users', { token });
    assert.equal(users.status, 200, JSON.stringify(users.body));
    assert.equal(users.body.joined, false);
    assert.equal(users.body.billingJoined, false);
    assert.match(users.body.note, /Not joined/);
    assert.deepEqual(users.body.users, []);
  } finally {
    await new Promise((resolve) => unjoined.server.close(resolve));
  }

  const dir = mkdtempSync(join(tmpdir(), 'goat-admin-account-corrupt-'));
  const badPath = join(dir, 'local-db.json');
  writeFileSync(badPath, JSON.stringify({ users: { usr_real: {} } }));
  const corrupt = await boot({ GOAT_LOCAL_DB: badPath });
  try {
    const token = await corrupt.login('owner');
    for (const path of ['/api/overview', '/api/users', '/api/entitlements', '/api/payments']) {
      const result = await corrupt.call(path, { token });
      assert.equal(result.status, 503, `${path}: ${JSON.stringify(result.body)}`);
      assert.equal(result.body.error, 'account_store_corrupt');
    }
    const health = await corrupt.call('/health');
    assert.equal(health.status, 200);
    assert.equal(health.body.counts.users, null);
    assert.equal(health.body.counts.entitlements, null);
    assert.equal(health.body.counts.payments, null);
  } finally {
    await new Promise((resolve) => corrupt.server.close(resolve));
  }
});

test('localhost supervisor shares the billing store path with both processes', () => {
  const script = readFileSync(new URL('../../../scripts/localhost-supervisor.sh', import.meta.url), 'utf8');
  assert.match(script, /export GOAT_PAYMENTS_STORE_PATH="\$\{GOAT_PAYMENTS_STORE_PATH:-\$\(dirname "\$GOAT_LOCAL_DB"\)\/payments\.json\}"/);
});
