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

test('a failed step-up confirmation is audited like a failed sign-in', async () => {
  const app = await start();
  try {
    const admin = await app.login('admin');
    const bad = await app.call('/api/auth/step-up', {
      method: 'POST', token: admin, body: { password: 'wrong-guess' },
    });
    assert.equal(bad.status, 401, JSON.stringify(bad.body));
    const good = await app.call('/api/auth/step-up', {
      method: 'POST', token: admin, body: { password: PASSWORD },
    });
    assert.equal(good.status, 200, JSON.stringify(good.body));
    const audit = await app.call('/api/audit?action=auth.step_up_failed', { token: admin });
    assert.equal(audit.status, 200, JSON.stringify(audit.body));
    assert.equal(audit.body.entries.length, 1, 'one failed confirmation, one audit entry');
    const entry = audit.body.entries[0];
    assert.equal(entry.actor, 'local-admin');
    assert.equal(entry.role, 'admin');
    assert.ok(!JSON.stringify(entry).includes('wrong-guess'), 'the guessed password is never recorded');
  } finally {
    await close(app.server);
  }
});

test('a failed sign out everywhere confirmation is audited and ends nothing', async () => {
  const app = await start();
  try {
    const first = await app.login('admin');
    const second = await app.login('admin');
    const bad = await app.call('/api/auth/logout-all', {
      method: 'POST', token: first, body: { password: 'wrong-guess' },
    });
    assert.equal(bad.status, 401, JSON.stringify(bad.body));
    for (const token of [first, second]) {
      const me = await app.call('/api/auth/me', { token });
      assert.equal(me.status, 200, 'a failed confirmation ends no session');
    }
    const audit = await app.call('/api/audit?action=auth.logout_all_failed', { token: first });
    assert.equal(audit.status, 200, JSON.stringify(audit.body));
    assert.equal(audit.body.entries.length, 1, 'one failed confirmation, one audit entry');
    assert.equal(audit.body.entries[0].actor, 'local-admin');
    assert.ok(!JSON.stringify(audit.body.entries[0]).includes('wrong-guess'),
      'the guessed password is never recorded');
  } finally {
    await close(app.server);
  }
});
