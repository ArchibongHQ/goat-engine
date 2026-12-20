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
  return { server, base, call };
}

const close = (server) => new Promise((resolve) => server.close(resolve));

test('sign-in, failed sign-in, and sign-out each write an audit entry', async () => {
  const clock = { at: Date.parse('2026-12-21T12:00:00Z') };
  const app = await start(clock);
  try {
    const failed = await app.call('/api/auth/login', {
      method: 'POST',
      body: { password: 'wrong-placeholder', username: 'admin' },
    });
    assert.equal(failed.status, 401, JSON.stringify(failed.body));

    const login = await app.call('/api/auth/login', {
      method: 'POST',
      body: { username: 'admin', password: PASSWORD },
    });
    assert.equal(login.status, 200, JSON.stringify(login.body));

    const logout = await app.call('/api/auth/logout', {
      method: 'POST',
      token: login.body.token,
    });
    assert.equal(logout.status, 200, JSON.stringify(logout.body));

    const loginAgain = await app.call('/api/auth/login', {
      method: 'POST',
      body: { username: 'admin', password: PASSWORD },
    });
    assert.equal(loginAgain.status, 200, JSON.stringify(loginAgain.body));

    const audit = await app.call('/api/audit', { token: loginAgain.body.token });
    assert.equal(audit.status, 200, JSON.stringify(audit.body));
    const actions = audit.body.entries.map((entry) => entry.action);
    assert.ok(actions.includes('auth.login_failed'), JSON.stringify(actions));
    assert.ok(actions.includes('auth.login'), JSON.stringify(actions));
    assert.ok(actions.includes('auth.logout'), JSON.stringify(actions));
    const failedEntry = audit.body.entries.find((entry) => entry.action === 'auth.login_failed');
    assert.equal(JSON.stringify(failedEntry).includes('wrong-placeholder'), false);
  } finally {
    await close(app.server);
  }
});

test('the heartbeat stream ends when the session signs out', async () => {
  const clock = { at: Date.parse('2026-12-21T12:00:00Z') };
  const app = await start(clock);
  try {
    const login = await app.call('/api/auth/login', {
      method: 'POST',
      body: { username: 'admin', password: PASSWORD },
    });
    assert.equal(login.status, 200, JSON.stringify(login.body));

    const res = await fetch(`${app.base}/api/heartbeat`, {
      headers: { authorization: `Bearer ${login.body.token}` },
    });
    assert.equal(res.status, 200);
    const reader = res.body.getReader();
    const first = await reader.read();
    assert.match(new TextDecoder().decode(first.value), /event: heartbeat/);

    const logout = await app.call('/api/auth/logout', {
      method: 'POST',
      token: login.body.token,
    });
    assert.equal(logout.status, 200, JSON.stringify(logout.body));

    const ended = await Promise.race([
      (async () => {
        for (;;) {
          const chunk = await reader.read();
          if (chunk.done) return true;
        }
      })(),
      new Promise((resolve) => setTimeout(() => resolve(false), 3500)),
    ]);
    assert.equal(ended, true, 'heartbeat stream must end after sign-out');
  } finally {
    app.server.closeAllConnections?.();
    await close(app.server);
  }
});

test('an expired session is refused and removed', async () => {
  const clock = { at: Date.parse('2026-12-21T12:00:00Z') };
  const app = await start(clock);
  try {
    const login = await app.call('/api/auth/login', {
      method: 'POST',
      body: { username: 'viewer', password: PASSWORD },
    });
    assert.equal(login.status, 200, JSON.stringify(login.body));
    const me = await app.call('/api/auth/me', { token: login.body.token });
    assert.equal(me.status, 200, JSON.stringify(me.body));

    clock.at += 8 * 60 * 60 * 1000 + 1000;
    const expired = await app.call('/api/auth/me', { token: login.body.token });
    assert.equal(expired.status, 401, JSON.stringify(expired.body));
  } finally {
    await close(app.server);
  }
});
