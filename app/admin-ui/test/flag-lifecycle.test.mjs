import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.mjs';

const PASSWORD = 'local-admin-placeholder';
const NOW = new Date('2026-12-21T02:00:00.000Z');
const DAY = 24 * 3600e3;
const relative = (ms) => new Date(NOW.getTime() + ms).toISOString();
const EXPIRED_FLAG_EXPIRY = relative(-26 * 3600e3);
const LIVE_FLAG_EXPIRY = relative(41 * DAY + 22 * 3600e3);
const PAST_EXPIRY = relative(-20 * DAY - 2 * 3600e3);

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
  featureFlags: [
    {
      name: 'conversion', enabled: true, owner: 'local-owner',
      expiresAt: EXPIRED_FLAG_EXPIRY, cohort: 'beta', rolloutPercent: 50,
    },
    {
      name: 'payments', enabled: true, owner: 'local-owner',
      expiresAt: LIVE_FLAG_EXPIRY, cohort: 'all', rolloutPercent: 100,
    },
  ],
};

test('a feature flag whose expiry has passed reads expired and not effectively enabled', async () => {
  const app = await start(seed);
  try {
    const res = await app.call('/api/feature-flags', { token: app.token });
    assert.equal(res.status, 200, JSON.stringify(res.body));
    const byName = Object.fromEntries(res.body.flags.map((f) => [f.name, f]));
    assert.equal(byName.conversion.status, 'expired');
    assert.equal(byName.conversion.effectiveEnabled, false);
    assert.equal(byName.payments.status, 'enabled');
    assert.equal(byName.payments.effectiveEnabled, true);
    assert.ok(res.body.alerts.some((a) => a.flag === 'conversion' && a.kind === 'expired'));
  } finally {
    await new Promise((resolve) => app.server.close(resolve));
  }
});

test('enabling an expired flag is refused and audited until its expiry is extended', async () => {
  const app = await start(seed);
  try {
    const refused = await app.call('/api/feature-flags/conversion', {
      method: 'POST', token: app.token,
      body: { enabled: true, reason: 'turn the ended flag back on' },
    });
    assert.equal(refused.status, 409, JSON.stringify(refused.body));
    assert.equal(refused.body.error, 'flag_expired');
    assert.equal(refused.body.expiresAt, EXPIRED_FLAG_EXPIRY);
    const past = await app.call('/api/feature-flags/payments', {
      method: 'POST', token: app.token,
      body: {
        enabled: true, expiresAt: PAST_EXPIRY,
        reason: 'move the expiry into the past while enabled',
      },
    });
    assert.equal(past.status, 409, JSON.stringify(past.body));
    assert.equal(past.body.error, 'flag_expired');
    const audit = await app.call('/api/audit?action=feature_flag.toggle_denied', { token: app.token });
    assert.equal(audit.body.entries.length, 2);
    const flags = await app.call('/api/feature-flags', { token: app.token });
    const payments = flags.body.flags.find((f) => f.name === 'payments');
    assert.equal(payments.expiresAt, LIVE_FLAG_EXPIRY);
    assert.equal(payments.effectiveEnabled, true);
  } finally {
    await new Promise((resolve) => app.server.close(resolve));
  }
});

test('extending the expiry in the same change re-enables the flag, and disabling an expired flag still works', async () => {
  const app = await start(seed);
  try {
    const renewed = await app.call('/api/feature-flags/conversion', {
      method: 'POST', token: app.token,
      body: {
        enabled: true, expiresAt: relative(69 * DAY + 22 * 3600e3),
        reason: 'owner extended the flag for another rollout window',
      },
    });
    assert.equal(renewed.status, 200, JSON.stringify(renewed.body));
    assert.equal(renewed.body.flag.status, 'enabled');
    assert.equal(renewed.body.flag.effectiveEnabled, true);
    const ended = await app.call('/api/feature-flags/payments', {
      method: 'POST', token: app.token,
      body: {
        enabled: false, expiresAt: PAST_EXPIRY,
        reason: 'retire the flag and record the ended date',
      },
    });
    assert.equal(ended.status, 200, JSON.stringify(ended.body));
    assert.equal(ended.body.flag.status, 'expired');
    assert.equal(ended.body.flag.effectiveEnabled, false);
  } finally {
    await new Promise((resolve) => app.server.close(resolve));
  }
});
