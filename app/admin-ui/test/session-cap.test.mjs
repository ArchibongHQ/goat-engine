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

test('the sixth sign-in for one account ends its oldest session', async () => {
  const clock = { at: Date.parse('2026-12-21T12:00:00Z') };
  const app = await start(clock);
  try {
    const tokens = [];
    for (let i = 0; i < 6; i += 1) tokens.push(await app.login('admin'));
    const oldest = await app.call('/api/auth/me', { token: tokens[0] });
    assert.equal(oldest.status, 401, JSON.stringify(oldest.body));
    for (const token of tokens.slice(1)) {
      const me = await app.call('/api/auth/me', { token });
      assert.equal(me.status, 200, JSON.stringify(me.body));
    }
    const audit = await app.call('/api/audit', { token: tokens[5] });
    assert.equal(audit.status, 200, JSON.stringify(audit.body));
    const loginEntries = audit.body.entries.filter((entry) => entry.action === 'auth.login');
    assert.equal(loginEntries[0].detail.sessionsEnded, 1);
  } finally {
    await close(app.server);
  }
});

test('the session cap is per account, so another account keeps its sessions', async () => {
  const clock = { at: Date.parse('2026-12-21T12:00:00Z') };
  const app = await start(clock);
  try {
    const viewer = await app.login('viewer');
    for (let i = 0; i < 6; i += 1) await app.login('admin');
    const me = await app.call('/api/auth/me', { token: viewer });
    assert.equal(me.status, 200, JSON.stringify(me.body));
  } finally {
    await close(app.server);
  }
});

test('expired sessions do not count against the cap', async () => {
  const clock = { at: Date.parse('2026-12-21T12:00:00Z') };
  const app = await start(clock);
  try {
    for (let i = 0; i < 5; i += 1) await app.login('admin');
    clock.at += 9 * 60 * 60 * 1000;
    const tokens = [];
    for (let i = 0; i < 5; i += 1) tokens.push(await app.login('admin'));
    for (const token of tokens) {
      const me = await app.call('/api/auth/me', { token });
      assert.equal(me.status, 200, JSON.stringify(me.body));
    }
  } finally {
    await close(app.server);
  }
});
