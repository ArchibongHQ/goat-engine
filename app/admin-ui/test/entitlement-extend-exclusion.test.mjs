import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.mjs';

const PASSWORD = 'local-admin-placeholder';
const NOW = new Date('2026-12-21T02:00:00.000Z');
const DAY = 24 * 3600e3;
const relative = (ms) => new Date(NOW.getTime() + ms).toISOString();
const ENTITLEMENT_EXPIRY = relative(10 * DAY + 22 * 3600e3);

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
  users: [
    { id: 'excluded-user', tier: 'jjc', status: 'active' },
    { id: 'returned-user', tier: 'jjc', status: 'active' },
  ],
  entitlements: [
    {
      id: 'ent-excluded', userId: 'excluded-user', tier: 'jjc', status: 'active',
      grantedAt: relative(-20 * DAY - 2 * 3600e3), expiresAt: ENTITLEMENT_EXPIRY,
    },
    {
      id: 'ent-returned', userId: 'returned-user', tier: 'jjc', status: 'active',
      grantedAt: relative(-20 * DAY - 2 * 3600e3), expiresAt: ENTITLEMENT_EXPIRY,
    },
  ],
  selfExclusions: [
    {
      id: 'excl-active', userId: 'excluded-user', status: 'active',
      startedAt: relative(-6 * DAY - 2 * 3600e3), endsAt: relative(175 * DAY + 22 * 3600e3),
    },
    {
      id: 'excl-ended', userId: 'returned-user', status: 'active',
      startedAt: relative(-50 * DAY - 2 * 3600e3), endsAt: relative(-26 * 3600e3),
    },
  ],
};

test('extending an entitlement for a self-excluded user is refused and audited, like a new grant', async () => {
  const app = await start(structuredClone(seed));
  try {
    const refused = await app.call('/api/entitlements/ent-excluded/extend', {
      method: 'POST', token: app.token,
      body: { days: 30, reason: 'extend access during self-exclusion' },
    });
    assert.equal(refused.status, 409, JSON.stringify(refused.body));
    assert.equal(refused.body.error, 'self_excluded');
    const entitlements = await app.call('/api/entitlements', { token: app.token });
    const held = entitlements.body.entitlements.find((x) => x.id === 'ent-excluded');
    assert.equal(held.expiresAt, ENTITLEMENT_EXPIRY);
    const audit = await app.call('/api/audit?action=entitlement.extend_denied', { token: app.token });
    assert.equal(audit.body.entries.length, 1);
    assert.equal(audit.body.entries[0].reference, 'ent-excluded');
  } finally {
    await new Promise((resolve) => app.server.close(resolve));
  }
});

test('extending an entitlement after the exclusion has ended still works', async () => {
  const app = await start(structuredClone(seed));
  try {
    const extended = await app.call('/api/entitlements/ent-returned/extend', {
      method: 'POST', token: app.token,
      body: { days: 30, reason: 'user returned after the exclusion ended' },
    });
    assert.equal(extended.status, 200, JSON.stringify(extended.body));
    assert.equal(extended.body.entitlement.expiresAt, relative(40 * DAY + 22 * 3600e3));
  } finally {
    await new Promise((resolve) => app.server.close(resolve));
  }
});
