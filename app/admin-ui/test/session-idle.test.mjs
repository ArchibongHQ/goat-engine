import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.mjs';

const PASSWORD = 'local-admin-placeholder';
const MINUTE = 60 * 1000;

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
  return { server, call, login, base };
}

const close = (server) => new Promise((resolve) => server.close(resolve));

test('a session idle for thirty minutes ends even inside its eight hours', async () => {
  const clock = { at: Date.parse('2026-12-21T12:00:00Z') };
  const app = await start(clock);
  try {
    const token = await app.login('admin');
    clock.at += 29 * MINUTE;
    const alive = await app.call('/api/auth/me', { token });
    assert.equal(alive.status, 200, JSON.stringify(alive.body));
    clock.at += 31 * MINUTE;
    const idle = await app.call('/api/auth/me', { token });
    assert.equal(idle.status, 401, JSON.stringify(idle.body));
    // The idle session is removed, not merely refused, so presenting
    // the same token again stays refused.
    const again = await app.call('/api/auth/me', { token });
    assert.equal(again.status, 401, JSON.stringify(again.body));
  } finally {
    await close(app.server);
  }
});

test('real use refreshes the idle clock, so an active session survives', async () => {
  const clock = { at: Date.parse('2026-12-21T12:00:00Z') };
  const app = await start(clock);
  try {
    const token = await app.login('admin');
    for (let i = 0; i < 6; i += 1) {
      clock.at += 29 * MINUTE;
      const me = await app.call('/api/overview', { token });
      assert.equal(me.status, 200, JSON.stringify(me.body));
    }
    // One hundred and seventy four minutes after sign-in the session
    // is still alive because it was used every twenty nine minutes.
    const me = await app.call('/api/auth/me', { token });
    assert.equal(me.status, 200, JSON.stringify(me.body));
  } finally {
    await close(app.server);
  }
});

test('the automatic heartbeat does not refresh the idle clock', async () => {
  const clock = { at: Date.parse('2026-12-21T12:00:00Z') };
  const app = await start(clock);
  try {
    const token = await app.login('admin');
    clock.at += 20 * MINUTE;
    const res = await fetch(`${app.base}/api/heartbeat`, {
      headers: { authorization: `Bearer ${token}` },
    });
    assert.equal(res.status, 200);
    const reader = res.body.getReader();
    const first = await reader.read();
    assert.match(new TextDecoder().decode(first.value), /heartbeat/);
    await reader.cancel();
    // Eleven more minutes with no real use passes thirty idle
    // minutes since sign-in, so the session must be over even
    // though the heartbeat ticked at minute twenty.
    clock.at += 11 * MINUTE;
    const me = await app.call('/api/auth/me', { token });
    assert.equal(me.status, 401, JSON.stringify(me.body));
  } finally {
    await close(app.server);
  }
});

test('an idle-expired session does not count against the session cap', async () => {
  const clock = { at: Date.parse('2026-12-21T12:00:00Z') };
  const app = await start(clock);
  try {
    for (let i = 0; i < 5; i += 1) await app.login('admin');
    clock.at += 31 * MINUTE;
    const tokens = [];
    for (let i = 0; i < 5; i += 1) tokens.push(await app.login('admin'));
    for (const token of tokens) {
      const me = await app.call('/api/auth/me', { token });
      assert.equal(me.status, 200, JSON.stringify(me.body));
    }
    const audit = await app.call('/api/audit', { token: tokens[4] });
    assert.equal(audit.status, 200, JSON.stringify(audit.body));
    const loginEntries = audit.body.entries.filter((entry) => entry.action === 'auth.login');
    assert.equal(loginEntries[0].detail.sessionsEnded, 0);
  } finally {
    await close(app.server);
  }
});
