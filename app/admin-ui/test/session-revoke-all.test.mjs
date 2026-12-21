import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.mjs';

const PASSWORD = 'local-admin-placeholder';

async function start() {
  const server = createApp({
    env: {
      ADMIN_UI_LOCAL_PASSWORD: PASSWORD,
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
  const login = async (username) => {
    const res = await call('/api/auth/login', {
      method: 'POST',
      body: { username, password: PASSWORD },
    });
    assert.equal(res.status, 200, JSON.stringify(res.body));
    return res.body.token;
  };
  return { server, call, login };
}

const close = (server) => new Promise((resolve) => server.close(resolve));

test('signing out everywhere ends every session for the account', async () => {
  const app = await start();
  try {
    const first = await app.login('admin');
    const second = await app.login('admin');
    const third = await app.login('admin');
    const other = await app.login('operator');
    const res = await app.call('/api/auth/logout-all', {
      method: 'POST', token: first, body: { password: PASSWORD },
    });
    assert.equal(res.status, 200, JSON.stringify(res.body));
    assert.equal(res.body.sessionsEnded, 3);
    for (const token of [first, second, third]) {
      const me = await app.call('/api/auth/me', { token });
      assert.equal(me.status, 401, JSON.stringify(me.body));
    }
    // Another account keeps its session. Revoking one account
    // must never sign anyone else out.
    const me = await app.call('/api/auth/me', { token: other });
    assert.equal(me.status, 200, JSON.stringify(me.body));
  } finally {
    await close(app.server);
  }
});

test('signing out everywhere needs the password confirmed again', async () => {
  const app = await start();
  try {
    const first = await app.login('admin');
    const second = await app.login('admin');
    const wrong = await app.call('/api/auth/logout-all', {
      method: 'POST', token: first,
      body: { password: 'wrong-placeholder' },
    });
    assert.equal(wrong.status, 401, JSON.stringify(wrong.body));
    // A refused attempt ends nothing, so both sessions stay live.
    for (const token of [first, second]) {
      const me = await app.call('/api/auth/me', { token });
      assert.equal(me.status, 200, JSON.stringify(me.body));
    }
    const anonymous = await app.call('/api/auth/logout-all', {
      method: 'POST', body: { password: PASSWORD },
    });
    assert.equal(anonymous.status, 401, JSON.stringify(anonymous.body));
  } finally {
    await close(app.server);
  }
});

test('signing out everywhere is audited with the count ended', async () => {
  const app = await start();
  try {
    const first = await app.login('admin');
    await app.login('admin');
    const res = await app.call('/api/auth/logout-all', {
      method: 'POST', token: first, body: { password: PASSWORD },
    });
    assert.equal(res.status, 200, JSON.stringify(res.body));
    const fresh = await app.login('admin');
    const audit = await app.call('/api/audit', { token: fresh });
    assert.equal(audit.status, 200, JSON.stringify(audit.body));
    const entry = audit.body.entries.find((e) => e.action === 'auth.logout_all');
    assert.ok(entry, 'the audit log names the sign out everywhere action');
    assert.equal(entry.detail.sessionsEnded, 2);
  } finally {
    await close(app.server);
  }
});
