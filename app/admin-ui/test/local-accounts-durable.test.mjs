import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createApp } from '../server.mjs';

const PASSWORD = 'local-admin-placeholder';

async function start(env, seed = {}) {
  const server = createApp({
    env: {
      ADMIN_UI_LOCAL_PASSWORD: PASSWORD,
      GOAT_DAILY_RUNS_DIR: '/tmp/goat-admin-empty-board-history-for-tests',
      ...env,
    },
    seed,
  });
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  const base = `http://127.0.0.1:${server.address().port}`;
  const call = async (path, { method = 'GET', token, body } = {}) => {
    const res = await fetch(base + path, {
      method,
      headers: {
        'content-type': 'application/json',
        ...(token ? { authorization: `Bearer ${token}` } : {}),
      },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    return { status: res.status, body: await res.json().catch(() => ({})) };
  };
  const login = await call('/api/auth/login', {
    method: 'POST', body: { username: 'owner', password: PASSWORD },
  });
  assert.equal(login.status, 200, JSON.stringify(login.body));
  const stepUp = await call('/api/auth/step-up', {
    method: 'POST', token: login.body.token, body: { password: PASSWORD },
  });
  assert.equal(stepUp.status, 200);
  return { server, call, token: login.body.token };
}

const seed = () => ({
  users: [{ id: 'seed-user', tier: 'jjc', status: 'active' }],
  payments: [{ id: 'seed-payment', userId: 'seed-user', status: 'paid' }],
});

test('a local grant, suspension, and recorded credit survive restart', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'goat-admin-local-accounts-'));
  const recordsPath = join(dir, 'records.json');
  const first = await start({ ADMIN_RECORDS_PATH: recordsPath }, seed());
  let entitlementId;
  try {
    const grant = await first.call('/api/entitlements/grant', {
      method: 'POST', token: first.token,
      body: {
        userId: 'seed-user', tier: 'odogwu', days: 7,
        reason: 'proving the local grant survives restart',
      },
    });
    assert.equal(grant.status, 201, JSON.stringify(grant.body));
    entitlementId = grant.body.entitlement.id;
    const suspend = await first.call('/api/users/seed-user/suspend', {
      method: 'POST', token: first.token,
      body: { suspended: true, reason: 'proving the suspension survives restart' },
    });
    assert.equal(suspend.status, 200, JSON.stringify(suspend.body));
    const credit = await first.call('/api/payments/seed-payment/refund', {
      method: 'POST', token: first.token,
      body: { reason: 'proving the recorded credit survives restart' },
    });
    assert.equal(credit.status, 200, JSON.stringify(credit.body));
    assert.equal(credit.body.moneyMoved, false);
  } finally {
    await new Promise((resolve) => first.server.close(resolve));
  }
  const second = await start({ ADMIN_RECORDS_PATH: recordsPath }, seed());
  try {
    const entitlements = await second.call('/api/entitlements', { token: second.token });
    assert.equal(entitlements.status, 200, JSON.stringify(entitlements.body));
    const saved = entitlements.body.entitlements.find((x) => x.id === entitlementId);
    assert.ok(saved, 'the granted entitlement must still exist after restart');
    assert.equal(saved.status, 'active');
    const users = await second.call('/api/users', { token: second.token });
    const user = users.body.users.find((x) => x.id === 'seed-user');
    assert.ok(user, 'the local user must still exist after restart');
    assert.equal(user.status, 'suspended', 'the suspension must not silently revert');
    const payments = await second.call('/api/payments', { token: second.token });
    const payment = payments.body.payments.find((x) => x.id === 'seed-payment');
    assert.ok(payment, 'the local payment must still exist after restart');
    assert.equal(payment.status, 'credit_recorded_local');
  } finally {
    await new Promise((resolve) => second.server.close(resolve));
  }
});

test('a records file written before local accounts were saved still loads', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'goat-admin-local-accounts-old-'));
  const recordsPath = join(dir, 'records.json');
  writeFileSync(recordsPath, JSON.stringify({
    version: 1, seq: 0, selfExclusions: [], announcements: [], milestones: [],
  }));
  const app = await start({ ADMIN_RECORDS_PATH: recordsPath }, seed());
  try {
    const health = await app.call('/health');
    assert.equal(health.body.recordsStore, 'durable');
    const users = await app.call('/api/users', { token: app.token });
    assert.ok(users.body.users.some((x) => x.id === 'seed-user'));
  } finally {
    await new Promise((resolve) => app.server.close(resolve));
  }
});

test('a wrong-shaped saved local account list is named corrupt in health', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'goat-admin-local-accounts-corrupt-'));
  const recordsPath = join(dir, 'records.json');
  writeFileSync(recordsPath, JSON.stringify({
    version: 1, seq: 0, selfExclusions: [], announcements: [], milestones: [],
    localAccounts: { users: [{ id: 7 }], entitlements: [], payments: [] },
  }));
  const app = await start({ ADMIN_RECORDS_PATH: recordsPath }, seed());
  try {
    const health = await app.call('/health');
    assert.equal(health.body.recordsStore, 'corrupt');
  } finally {
    await new Promise((resolve) => app.server.close(resolve));
  }
});
