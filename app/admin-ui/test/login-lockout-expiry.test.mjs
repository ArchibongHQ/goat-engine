import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.mjs';

const PASSWORD = 'local-admin-placeholder';

async function start(clock) {
  const server = createApp({
    now: () => new Date(clock.at),
    env: {
      ADMIN_UI_LOCAL_PASSWORD: PASSWORD,
      GOAT_DAILY_RUNS_DIR: '/tmp/goat-admin-empty-board-history-for-tests',
    },
  });
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  const base = `http://127.0.0.1:${server.address().port}`;
  const call = async (path, { token, body } = {}) => {
    const res = await fetch(base + path, {
      method: 'POST',
      headers: {
        'content-type': 'application/json',
        ...(token ? { authorization: `Bearer ${token}` } : {}),
      },
      body: JSON.stringify(body),
    });
    return { status: res.status, body: await res.json().catch(() => ({})) };
  };
  return { server, call };
}

test('the sign-in lockout expires after fifteen minutes instead of lasting until restart', async () => {
  const clock = { at: Date.parse('2026-12-20T12:00:00Z') };
  const { server, call } = await start(clock);
  try {
    for (let attempt = 0; attempt < 10; attempt += 1) {
      const failed = await call('/api/auth/login', {
        body: { password: 'wrong-placeholder', username: 'admin' },
      });
      assert.equal(failed.status, 401, JSON.stringify(failed.body));
    }
    const locked = await call('/api/auth/login', {
      body: { username: 'admin', password: PASSWORD },
    });
    assert.equal(locked.status, 429, JSON.stringify(locked.body));
    assert.equal(locked.body.retryAfterMinutes, 15);
    clock.at += 14 * 60 * 1000;
    const stillLocked = await call('/api/auth/login', {
      body: { username: 'admin', password: PASSWORD },
    });
    assert.equal(stillLocked.status, 429, JSON.stringify(stillLocked.body));
    assert.equal(stillLocked.body.retryAfterMinutes, 1);
    clock.at += 60 * 1000;
    const unlocked = await call('/api/auth/login', {
      body: { username: 'admin', password: PASSWORD },
    });
    assert.equal(unlocked.status, 200, JSON.stringify(unlocked.body));
  } finally {
    await new Promise((resolve) => server.close(resolve));
  }
});

test('step-up failures lock the step-up for fifteen minutes and then expire', async () => {
  const clock = { at: Date.parse('2026-12-20T12:00:00Z') };
  const { server, call } = await start(clock);
  try {
    const login = await call('/api/auth/login', {
      body: { username: 'admin', password: PASSWORD },
    });
    assert.equal(login.status, 200, JSON.stringify(login.body));
    for (let attempt = 0; attempt < 10; attempt += 1) {
      const failed = await call('/api/auth/step-up', {
        token: login.body.token, body: { password: 'wrong-placeholder' },
      });
      assert.equal(failed.status, 401, JSON.stringify(failed.body));
    }
    const locked = await call('/api/auth/step-up', {
      token: login.body.token, body: { password: PASSWORD },
    });
    assert.equal(locked.status, 429, JSON.stringify(locked.body));
    assert.equal(locked.body.retryAfterMinutes, 15);
    clock.at += 15 * 60 * 1000;
    const unlocked = await call('/api/auth/step-up', {
      token: login.body.token, body: { password: PASSWORD },
    });
    assert.equal(unlocked.status, 200, JSON.stringify(unlocked.body));
  } finally {
    await new Promise((resolve) => server.close(resolve));
  }
});
