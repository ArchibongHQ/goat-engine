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
    method: 'POST', body: { username: 'admin', password: PASSWORD },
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
});

test('an applied abuse suspension and warning survive restart', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'goat-admin-abuse-action-'));
  const recordsPath = join(dir, 'records.json');
  const first = await start({ ADMIN_RECORDS_PATH: recordsPath }, seed());
  try {
    const warn = await first.call('/api/abuse-rules/jjc-repeat/apply', {
      method: 'POST', token: first.token,
      body: {
        userId: 'seed-user', observed: 2,
        reason: 'proving the abuse warning survives restart',
      },
    });
    assert.equal(warn.status, 200, JSON.stringify(warn.body));
    assert.equal(warn.body.user.warnings, 1);
    const suspend = await first.call('/api/abuse-rules/card-testing/apply', {
      method: 'POST', token: first.token,
      body: {
        userId: 'seed-user', observed: 5,
        reason: 'proving the abuse suspension survives restart',
      },
    });
    assert.equal(suspend.status, 200, JSON.stringify(suspend.body));
    assert.equal(suspend.body.user.status, 'suspended');
  } finally {
    await new Promise((resolve) => first.server.close(resolve));
  }
  const second = await start({ ADMIN_RECORDS_PATH: recordsPath }, seed());
  try {
    const users = await second.call('/api/users', { token: second.token });
    assert.equal(users.status, 200, JSON.stringify(users.body));
    const user = users.body.users.find((x) => x.id === 'seed-user');
    assert.ok(user, 'the local user must still exist after restart');
    assert.equal(user.status, 'suspended', 'the abuse suspension must not silently revert');
    assert.equal(user.warnings, 1, 'the abuse warning count must not silently reset');
    assert.deepEqual(
      (user.abuseFlags ?? []).map((flag) => flag.rule),
      ['jjc-repeat', 'card-testing'],
      'the abuse flags must still name both applied rules after restart',
    );
  } finally {
    await new Promise((resolve) => second.server.close(resolve));
  }
});

test('a failed records write rolls the abuse action back', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'goat-admin-abuse-action-blocked-'));
  const blocker = join(dir, 'blocker');
  writeFileSync(blocker, 'a regular file where a folder would need to be');
  const recordsPath = join(blocker, 'records.json');
  const app = await start({ ADMIN_RECORDS_PATH: recordsPath }, seed());
  try {
    const suspend = await app.call('/api/abuse-rules/card-testing/apply', {
      method: 'POST', token: app.token,
      body: {
        userId: 'seed-user', observed: 5,
        reason: 'proving a failed write changes nothing',
      },
    });
    assert.equal(suspend.status, 503, JSON.stringify(suspend.body));
    const users = await app.call('/api/users', { token: app.token });
    const user = users.body.users.find((x) => x.id === 'seed-user');
    assert.equal(user.status, 'active', 'the screen must not show a suspension restart would lose');
    assert.deepEqual(user.abuseFlags ?? [], []);
  } finally {
    await new Promise((resolve) => app.server.close(resolve));
  }
});
