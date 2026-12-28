import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createApp } from '../server.mjs';

const PASSWORD = 'local-admin-placeholder';
const NOW = new Date('2026-12-21T01:00:00.000Z');
const DAY = 24 * 3600e3;
const relative = (ms) => new Date(NOW.getTime() + ms).toISOString();

async function start(env, seed = {}) {
  const server = createApp({
    now: () => new Date(NOW),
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
  selfExclusions: [{
    id: 'excl-ended', userId: 'seed-user', status: 'active',
    startedAt: relative(-20 * DAY - 3600e3), endsAt: relative(-25 * 3600e3),
  }],
};

test('an exclusion whose end date has passed reads expired and stops counting as active', async () => {
  const app = await start({}, seed);
  try {
    const harm = await app.call('/api/harm', { token: app.token });
    assert.equal(harm.status, 200, JSON.stringify(harm.body));
    const ended = harm.body.selfExclusions.find((x) => x.id === 'excl-ended');
    assert.equal(ended.status, 'expired');
    const overview = await app.call('/api/overview', { token: app.token });
    assert.equal(overview.body.counts.selfExclusionsActive, 0);
    const health = await app.call('/health');
    assert.equal(health.body.counts.selfExclusionsActive, 0);
  } finally {
    await new Promise((resolve) => app.server.close(resolve));
  }
});

test('a second active exclusion for the same user is refused and audited, an ended one does not block a new one', async () => {
  const app = await start({}, seed);
  try {
    const created = await app.call('/api/harm/self-exclusions', {
      method: 'POST', token: app.token,
      body: { userId: 'seed-user', endsAt: relative(30 * DAY + 23 * 3600e3), reason: 'user asked again after the first exclusion ended' },
    });
    assert.equal(created.status, 201, JSON.stringify(created.body));
    const duplicate = await app.call('/api/harm/self-exclusions', {
      method: 'POST', token: app.token,
      body: { userId: 'seed-user', endsAt: relative(61 * DAY + 23 * 3600e3), reason: 'duplicate attempt' },
    });
    assert.equal(duplicate.status, 409, JSON.stringify(duplicate.body));
    assert.equal(duplicate.body.error, 'already_self_excluded');
    const harm = await app.call('/api/harm', { token: app.token });
    assert.equal(
      harm.body.selfExclusions.filter((x) => x.userId === 'seed-user' && x.status === 'active').length,
      1,
    );
    const audit = await app.call('/api/audit?action=harm.self_exclusion_denied', { token: app.token });
    assert.equal(audit.body.entries.length, 1);
  } finally {
    await new Promise((resolve) => app.server.close(resolve));
  }
});

test('starting an exclusion for a real public app user is refused as read only, never user not found', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'goat-admin-exclusion-real-'));
  const localDbPath = join(dir, 'local-db.json');
  writeFileSync(localDbPath, JSON.stringify({
    users: [{
      id: 'usr_real', email: 'real@example.com', displayName: 'Real User',
      roles: ['viewer'], paused: false, excluded: false,
      createdAt: '2026-12-19T10:00:00.000Z', legalVersion: null, legalAcceptedAt: null,
    }],
    sessions: [], checkouts: [], entitlements: [], founding: [], trials: [],
    supportThreads: [],
  }));
  const app = await start({ GOAT_LOCAL_DB: localDbPath });
  try {
    const created = await app.call('/api/harm/self-exclusions', {
      method: 'POST', token: app.token,
      body: { userId: 'usr_real', endsAt: relative(30 * DAY + 23 * 3600e3), reason: 'user asked support to exclude them' },
    });
    assert.equal(created.status, 409, JSON.stringify(created.body));
    assert.equal(created.body.error, 'real_record_read_only');
    const audit = await app.call('/api/audit?action=account_record.write_denied', { token: app.token });
    assert.equal(audit.body.entries.length, 1);
    assert.equal(audit.body.entries[0].reference, 'usr_real');
  } finally {
    await new Promise((resolve) => app.server.close(resolve));
  }
});
