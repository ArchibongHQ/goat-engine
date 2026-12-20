import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, mkdirSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createApp } from '../server.mjs';

const PASSWORD = 'local-admin-placeholder';

function makeRunsFolder() {
  const root = mkdtempSync(join(tmpdir(), 'goat-admin-overview-count-'));
  const open = join(root, '2026-12-19');
  mkdirSync(open);
  writeFileSync(join(open, 'withheld_2026-12-19.json'), JSON.stringify({
    date: '2026-12-19',
    run_id: 'withheld-run-open',
    status: 'open',
    fixed: false,
    failing_checks: ['validator failed'],
    fix_attempts: [],
    timestamp_utc: '2026-12-19T05:30:00.000Z',
  }));
  return root;
}

async function start(clock, runsDir) {
  const server = createApp({
    now: () => new Date(clock.at),
    env: {
      ADMIN_UI_LOCAL_PASSWORD: PASSWORD,
      GOAT_DAILY_RUNS_DIR: runsDir,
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

async function login(app, username) {
  const res = await app.call('/api/auth/login', {
    method: 'POST', body: { username, password: PASSWORD },
  });
  assert.equal(res.status, 200, JSON.stringify(res.body));
  return res.body.token;
}

test('the overview open incident count agrees with the board screen after acknowledgement', async () => {
  const clock = { at: Date.parse('2026-12-21T12:00:00Z') };
  const app = await start(clock, makeRunsFolder());
  try {
    const token = await login(app, 'operator');
    const before = await app.call('/api/overview', { token });
    assert.equal(before.status, 200, JSON.stringify(before.body));
    assert.equal(before.body.counts.openIncidents, 1);
    assert.equal(before.body.boardHistory.openIncidents, 1);

    const acknowledged = await app.call(
      '/api/board-runs/incidents/withheld-run-open/acknowledge',
      { method: 'POST', token, body: { reason: 'the withheld board is being fixed' } },
    );
    assert.equal(acknowledged.status, 200, JSON.stringify(acknowledged.body));

    const after = await app.call('/api/overview', { token });
    assert.equal(after.status, 200, JSON.stringify(after.body));
    assert.equal(after.body.counts.openIncidents, 0);
    assert.equal(
      after.body.boardHistory.openIncidents,
      after.body.counts.openIncidents,
      'the overview board history count must not keep counting an acknowledged incident as open',
    );
  } finally {
    await close(app.server);
  }
});

test('a dead session ended by sign-out is audited as expired, not as a sign-out', async () => {
  const clock = { at: Date.parse('2026-12-21T12:00:00Z') };
  const app = await start(clock, '/tmp/goat-admin-empty-board-history-for-tests');
  try {
    const token = await login(app, 'admin');
    clock.at += 31 * 60 * 1000;
    const logout = await app.call('/api/auth/logout', { method: 'POST', token });
    assert.equal(logout.status, 200, JSON.stringify(logout.body));

    const fresh = await login(app, 'admin');
    const audit = await app.call('/api/audit', { token: fresh });
    assert.equal(audit.status, 200, JSON.stringify(audit.body));
    const actions = audit.body.entries.map((entry) => entry.action);
    assert.ok(actions.includes('auth.session_expired'), JSON.stringify(actions));
    assert.equal(actions.includes('auth.logout'), false, JSON.stringify(actions));
    const expired = audit.body.entries.find((entry) => entry.action === 'auth.session_expired');
    assert.match(expired.reason, /thirty idle minutes/);
  } finally {
    await close(app.server);
  }
});

test('a dead session purged at the next sign-in is audited as expired', async () => {
  const clock = { at: Date.parse('2026-12-21T12:00:00Z') };
  const app = await start(clock, '/tmp/goat-admin-empty-board-history-for-tests');
  try {
    await login(app, 'viewer');
    clock.at += 9 * 60 * 60 * 1000;
    const fresh = await login(app, 'admin');
    const audit = await app.call('/api/audit', { token: fresh });
    assert.equal(audit.status, 200, JSON.stringify(audit.body));
    const expired = audit.body.entries.filter((entry) => entry.action === 'auth.session_expired');
    assert.equal(expired.length, 1, JSON.stringify(audit.body.entries));
    assert.equal(expired[0].target, 'viewer');
    assert.match(expired[0].reason, /eight hour limit/);
  } finally {
    await close(app.server);
  }
});
