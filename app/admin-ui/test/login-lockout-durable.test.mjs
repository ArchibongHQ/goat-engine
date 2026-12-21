import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createApp } from '../server.mjs';

const PASSWORD = 'local-admin-placeholder';

async function start(recordsPath, clock) {
  const server = createApp({
    now: () => new Date(clock.at),
    env: {
      ADMIN_UI_LOCAL_PASSWORD: PASSWORD,
      ADMIN_RECORDS_PATH: recordsPath,
      GOAT_DAILY_RUNS_DIR: '/tmp/goat-admin-empty-board-history-for-tests',
    },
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
  return { server, call };
}

const close = (server) => new Promise((resolve) => server.close(resolve));

test('a sign-in lock survives restart and still expires on time', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'goat-admin-lockout-'));
  const recordsPath = join(dir, 'records.json');
  const clock = { at: Date.parse('2026-12-21T12:00:00Z') };
  const first = await start(recordsPath, clock);
  try {
    for (let attempt = 0; attempt < 10; attempt += 1) {
      const failed = await first.call('/api/auth/login', {
        method: 'POST',
        body: { password: 'wrong-placeholder', username: 'admin' },
      });
      assert.equal(failed.status, 401, JSON.stringify(failed.body));
    }
  } finally {
    await close(first.server);
  }

  const second = await start(recordsPath, clock);
  try {
    const locked = await second.call('/api/auth/login', {
      method: 'POST',
      body: { username: 'admin', password: PASSWORD },
    });
    assert.equal(locked.status, 429, JSON.stringify(locked.body));
    assert.equal(locked.body.error, 'login_locked');
    clock.at += 15 * 60 * 1000;
    const unlocked = await second.call('/api/auth/login', {
      method: 'POST',
      body: { username: 'admin', password: PASSWORD },
    });
    assert.equal(unlocked.status, 200, JSON.stringify(unlocked.body));
  } finally {
    await close(second.server);
  }
});

test('a step-up lock survives restart', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'goat-admin-stepup-lockout-'));
  const recordsPath = join(dir, 'records.json');
  const clock = { at: Date.parse('2026-12-21T12:00:00Z') };
  const first = await start(recordsPath, clock);
  try {
    const login = await first.call('/api/auth/login', {
      method: 'POST',
      body: { username: 'admin', password: PASSWORD },
    });
    assert.equal(login.status, 200, JSON.stringify(login.body));
    for (let attempt = 0; attempt < 10; attempt += 1) {
      const failed = await first.call('/api/auth/step-up', {
        method: 'POST',
        token: login.body.token,
        body: { password: 'wrong-placeholder' },
      });
      assert.equal(failed.status, 401, JSON.stringify(failed.body));
    }
  } finally {
    await close(first.server);
  }

  const second = await start(recordsPath, clock);
  try {
    const login = await second.call('/api/auth/login', {
      method: 'POST',
      body: { username: 'admin', password: PASSWORD },
    });
    assert.equal(login.status, 200, JSON.stringify(login.body));
    const locked = await second.call('/api/auth/step-up', {
      method: 'POST',
      token: login.body.token,
      body: { password: PASSWORD },
    });
    assert.equal(locked.status, 429, JSON.stringify(locked.body));
    assert.equal(locked.body.error, 'step_up_locked');
  } finally {
    await close(second.server);
  }
});

test('a records file written before lockouts were saved still loads', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'goat-admin-lockout-old-'));
  const recordsPath = join(dir, 'records.json');
  writeFileSync(recordsPath, JSON.stringify({
    version: 1,
    seq: 0,
    selfExclusions: [],
    announcements: [],
    milestones: [],
  }));
  const clock = { at: Date.parse('2026-12-21T12:00:00Z') };
  const app = await start(recordsPath, clock);
  try {
    const health = await app.call('/health');
    assert.equal(health.body.recordsStore, 'durable');
    const login = await app.call('/api/auth/login', {
      method: 'POST',
      body: { username: 'admin', password: PASSWORD },
    });
    assert.equal(login.status, 200, JSON.stringify(login.body));
  } finally {
    await close(app.server);
  }
});

test('a wrong-shaped saved lockout is named corrupt in health', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'goat-admin-lockout-corrupt-'));
  const recordsPath = join(dir, 'records.json');
  writeFileSync(recordsPath, JSON.stringify({
    version: 1,
    seq: 0,
    selfExclusions: [],
    announcements: [],
    milestones: [],
    lockouts: { login: [['127.0.0.1', { count: 'ten' }]], stepUp: [] },
  }));
  const clock = { at: Date.parse('2026-12-21T12:00:00Z') };
  const app = await start(recordsPath, clock);
  try {
    const health = await app.call('/health');
    assert.equal(health.body.recordsStore, 'corrupt');
  } finally {
    await close(app.server);
  }
});
