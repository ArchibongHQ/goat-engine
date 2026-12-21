import { test } from 'node:test';
import assert from 'node:assert/strict';
import { request } from 'node:http';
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
  const port = server.address().port;
  const base = `http://127.0.0.1:${port}`;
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
  // Opens a request and sends only the first half of its JSON body, so
  // the server has accepted the request and passed its first lockout
  // check, but cannot judge the password until finish is called.
  const delayedCall = (path, { token, body }) => {
    const text = JSON.stringify(body);
    const split = Math.floor(text.length / 2);
    let finish;
    const done = new Promise((resolve, reject) => {
      const req = request({
        host: '127.0.0.1',
        port,
        path,
        method: 'POST',
        headers: {
          'content-type': 'application/json',
          'content-length': Buffer.byteLength(text),
          ...(token ? { authorization: `Bearer ${token}` } : {}),
        },
      }, (res) => {
        let data = '';
        res.on('data', (chunk) => { data += chunk; });
        res.on('end', () => resolve({
          status: res.statusCode,
          body: JSON.parse(data || '{}'),
        }));
      });
      req.on('error', reject);
      req.write(text.slice(0, split));
      finish = () => req.end(text.slice(split));
    });
    return { done, finish };
  };
  return { server, call, delayedCall };
}

const settle = () => new Promise((resolve) => setTimeout(resolve, 50));

test('failures older than the fifteen minute window stop counting', async () => {
  const clock = { at: Date.parse('2026-12-21T12:00:00Z') };
  const { server, call } = await start(clock);
  try {
    for (let attempt = 0; attempt < 9; attempt += 1) {
      const failed = await call('/api/auth/login', {
        body: { password: 'wrong-placeholder', username: 'admin' },
      });
      assert.equal(failed.status, 401, JSON.stringify(failed.body));
    }
    clock.at += 15 * 60 * 1000;
    const freshFailure = await call('/api/auth/login', {
      body: { password: 'wrong-placeholder', username: 'admin' },
    });
    assert.equal(freshFailure.status, 401, JSON.stringify(freshFailure.body));
    const unlocked = await call('/api/auth/login', {
      body: { username: 'admin', password: PASSWORD },
    });
    assert.equal(unlocked.status, 200, JSON.stringify(unlocked.body));
  } finally {
    await new Promise((resolve) => server.close(resolve));
  }
});

test('a sign-in that started before the lock cannot test its password after the lock', async () => {
  const clock = { at: Date.parse('2026-12-21T12:00:00Z') };
  const { server, call, delayedCall } = await start(clock);
  try {
    const delayed = delayedCall('/api/auth/login', {
      body: { username: 'admin', password: PASSWORD },
    });
    await settle();
    for (let attempt = 0; attempt < 10; attempt += 1) {
      const failed = await call('/api/auth/login', {
        body: { password: 'wrong-placeholder', username: 'admin' },
      });
      assert.equal(failed.status, 401, JSON.stringify(failed.body));
    }
    delayed.finish();
    const refused = await delayed.done;
    assert.equal(refused.status, 429, JSON.stringify(refused.body));
    assert.equal(refused.body.error, 'login_locked');
  } finally {
    await new Promise((resolve) => server.close(resolve));
  }
});

test('a step-up that started before the lock cannot test its password after the lock', async () => {
  const clock = { at: Date.parse('2026-12-21T12:00:00Z') };
  const { server, call, delayedCall } = await start(clock);
  try {
    const login = await call('/api/auth/login', {
      body: { username: 'admin', password: PASSWORD },
    });
    assert.equal(login.status, 200, JSON.stringify(login.body));
    const token = login.body.token;
    const delayed = delayedCall('/api/auth/step-up', {
      token,
      body: { password: PASSWORD },
    });
    await settle();
    for (let attempt = 0; attempt < 10; attempt += 1) {
      const failed = await call('/api/auth/step-up', {
        token,
        body: { password: 'wrong-placeholder' },
      });
      assert.equal(failed.status, 401, JSON.stringify(failed.body));
    }
    delayed.finish();
    const refused = await delayed.done;
    assert.equal(refused.status, 429, JSON.stringify(refused.body));
    assert.equal(refused.body.error, 'step_up_locked');
  } finally {
    await new Promise((resolve) => server.close(resolve));
  }
});
