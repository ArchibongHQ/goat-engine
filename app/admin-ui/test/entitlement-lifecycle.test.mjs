import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.mjs';

const PASSWORD = 'local-admin-placeholder';
const NOW = new Date('2026-12-21T02:00:00.000Z');
const DAY = 24 * 3600e3;
const relative = (ms) => new Date(NOW.getTime() + ms).toISOString();

async function start(seed = {}) {
  const server = createApp({
    now: () => new Date(NOW),
    env: {
      ADMIN_UI_LOCAL_PASSWORD: PASSWORD,
      GOAT_DAILY_RUNS_DIR: '/tmp/goat-admin-empty-board-history-for-tests',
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
    method: 'POST', body: { username: 'admin', password: PASSWORD },
  });
  assert.equal(login.status, 200, JSON.stringify(login.body));
  const stepUp = await call('/api/auth/step-up', {
    method: 'POST', token: login.body.token, body: { password: PASSWORD },
  });
  assert.equal(stepUp.status, 200);
  return { server, call, token: login.body.token };
}

const seed = {
  users: [{ id: 'seed-user', tier: 'jjc', status: 'active' }],
  entitlements: [
    {
      id: 'ent-ended', userId: 'seed-user', tier: 'obong-owo', status: 'active',
      grantedAt: relative(-30 * DAY - 2 * 3600e3), expiresAt: relative(-26 * 3600e3),
    },
    {
      id: 'ent-live', userId: 'seed-user', tier: 'jjc', status: 'active',
      grantedAt: relative(-20 * DAY - 2 * 3600e3), expiresAt: relative(10 * DAY + 22 * 3600e3),
    },
    {
      id: 'ent-revoked', userId: 'seed-user', tier: 'jjc', status: 'revoked',
      grantedAt: relative(-50 * DAY - 2 * 3600e3), expiresAt: relative(-20 * DAY - 2 * 3600e3),
    },
  ],
};

test('a local entitlement whose end date has passed reads expired, like a real one', async () => {
  const app = await start(seed);
  try {
    const res = await app.call('/api/entitlements', { token: app.token });
    assert.equal(res.status, 200, JSON.stringify(res.body));
    const byId = Object.fromEntries(res.body.entitlements.map((x) => [x.id, x]));
    assert.equal(byId['ent-ended'].status, 'expired');
    assert.equal(byId['ent-live'].status, 'active');
    assert.equal(byId['ent-revoked'].status, 'revoked');
  } finally {
    await new Promise((resolve) => app.server.close(resolve));
  }
});

test('revoking an already revoked or expired entitlement is refused, never decided twice', async () => {
  const app = await start(seed);
  try {
    const first = await app.call('/api/entitlements/ent-live/revoke', {
      method: 'POST', token: app.token, body: { reason: 'grant was made in error' },
    });
    assert.equal(first.status, 200, JSON.stringify(first.body));
    const second = await app.call('/api/entitlements/ent-live/revoke', {
      method: 'POST', token: app.token, body: { reason: 'revoke again by mistake' },
    });
    assert.equal(second.status, 409, JSON.stringify(second.body));
    assert.equal(second.body.error, 'already_decided');
    assert.equal(second.body.status, 'revoked');
    const expired = await app.call('/api/entitlements/ent-ended/revoke', {
      method: 'POST', token: app.token, body: { reason: 'tidy up the ended grant' },
    });
    assert.equal(expired.status, 409, JSON.stringify(expired.body));
    assert.equal(expired.body.error, 'already_decided');
    assert.equal(expired.body.status, 'expired');
    const audit = await app.call('/api/audit?action=entitlement.revoke', { token: app.token });
    assert.equal(audit.body.entries.length, 1);
    assert.equal(audit.body.entries[0].reference, 'ent-live');
  } finally {
    await new Promise((resolve) => app.server.close(resolve));
  }
});

test('extending an expired entitlement renews it from today, extending a revoked one stays refused', async () => {
  const app = await start(seed);
  try {
    const renewed = await app.call('/api/entitlements/ent-ended/extend', {
      method: 'POST', token: app.token, body: { days: 30, reason: 'user renewed after the grant ended' },
    });
    assert.equal(renewed.status, 200, JSON.stringify(renewed.body));
    assert.equal(renewed.body.entitlement.status, 'active');
    assert.equal(renewed.body.entitlement.expiresAt, relative(30 * DAY));
    const revoked = await app.call('/api/entitlements/ent-revoked/extend', {
      method: 'POST', token: app.token, body: { days: 30, reason: 'try to revive a revoked grant' },
    });
    assert.equal(revoked.status, 409, JSON.stringify(revoked.body));
    assert.equal(revoked.body.error, 'entitlement_revoked');
  } finally {
    await new Promise((resolve) => app.server.close(resolve));
  }
});
