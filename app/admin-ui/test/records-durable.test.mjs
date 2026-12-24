import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createApp } from '../server.mjs';

const PASSWORD = 'local-admin-placeholder';
const NOW = new Date('2026-12-21T02:00:00.000Z');
const DAY = 24 * 3600e3;
const relative = (ms) => new Date(NOW.getTime() + ms).toISOString();

async function start(recordsPath) {
  const server = createApp({
    now: () => new Date(NOW),
    seed: { users: [{ id: 'user-1', name: 'Local rehearsal user' }], restrictions: { external_sharing: true } },
    env: {
      ADMIN_UI_LOCAL_PASSWORD: PASSWORD,
      ADMIN_RECORDS_PATH: recordsPath,
      GOAT_DAILY_RUNS_DIR: '/tmp/goat-admin-empty-board-history-for-tests',
    },
  });
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  return { server, base: `http://127.0.0.1:${server.address().port}` };
}

async function call(base, path, { method = 'GET', token, body } = {}) {
  const res = await fetch(base + path, {
    method,
    headers: {
      'content-type': 'application/json',
      ...(token ? { authorization: `Bearer ${token}` } : {}),
    },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  return { status: res.status, body: await res.json().catch(() => ({})) };
}

async function steppedUpAdmin(base) {
  const login = await call(base, '/api/auth/login', {
    method: 'POST', body: { username: 'admin', password: PASSWORD },
  });
  assert.equal(login.status, 200, JSON.stringify(login.body));
  const stepUp = await call(base, '/api/auth/step-up', {
    method: 'POST', token: login.body.token, body: { password: PASSWORD },
  });
  assert.equal(stepUp.status, 200);
  return login.body.token;
}

test('admin records survive restart through the durable records file', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'goat-admin-records-'));
  const recordsPath = join(dir, 'records.json');
  const first = await start(recordsPath);
  try {
    const token = await steppedUpAdmin(first.base);
    const exclusion = await call(first.base, '/api/harm/self-exclusions', {
      method: 'POST', token,
      body: {
        userId: 'user-1', endsAt: relative(180 * DAY),
        reason: 'proving the saved self-exclusion survives restart',
      },
    });
    assert.equal(exclusion.status, 201, JSON.stringify(exclusion.body));
    const announcement = await call(first.base, '/api/announcements', {
      method: 'POST', token,
      body: {
        title: 'Restart proof', text: 'This announcement must survive restart.',
        reason: 'proving the saved announcement survives restart',
      },
    });
    assert.equal(announcement.status, 201, JSON.stringify(announcement.body));
    const milestone = await call(first.base, '/api/milestones', {
      method: 'POST', token,
      body: {
        title: 'Restart proof milestone', phase: 'beta-phase-1', status: 'in-progress',
        reason: 'proving the saved milestone survives restart',
      },
    });
    assert.equal(milestone.status, 201, JSON.stringify(milestone.body));
    const health = await call(first.base, '/health');
    assert.equal(health.body.recordsStore, 'durable');
    assert.equal(health.body.counts.selfExclusionsActive, 1);
  } finally {
    first.server.close();
  }

  const second = await start(recordsPath);
  try {
    const token = await steppedUpAdmin(second.base);
    const harm = await call(second.base, '/api/harm', { token });
    assert.equal(harm.body.recordsStore, 'durable');
    assert.equal(harm.body.selfExclusions.length, 1);
    assert.equal(harm.body.selfExclusions[0].status, 'active');
    assert.equal(harm.body.selfExclusions[0].endsAt, relative(180 * DAY));
    const announcements = await call(second.base, '/api/announcements', { token });
    assert.equal(announcements.body.announcements.length, 1);
    assert.equal(announcements.body.announcements[0].title, 'Restart proof');
    const milestones = await call(second.base, '/api/milestones', { token });
    assert.ok(milestones.body.milestones
      .some((item) => item.title === 'Restart proof milestone'));
    const health = await call(second.base, '/health');
    assert.equal(health.body.counts.selfExclusionsActive, 1);
    assert.equal(health.body.counts.announcements, 1);
  } finally {
    second.server.close();
  }
});

test('a corrupt records file blocks record changes and is named in health', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'goat-admin-records-corrupt-'));
  const recordsPath = join(dir, 'records.json');
  writeFileSync(recordsPath, 'not json at all');
  const app = await start(recordsPath);
  try {
    const health = await call(app.base, '/health');
    assert.equal(health.body.recordsStore, 'corrupt');
    const token = await steppedUpAdmin(app.base);
    const announcement = await call(app.base, '/api/announcements', {
      method: 'POST', token,
      body: {
        title: 'Must not save', text: 'This change must be refused.',
        reason: 'proving a corrupt records file blocks the change',
      },
    });
    assert.equal(announcement.status, 503, JSON.stringify(announcement.body));
    assert.equal(announcement.body.error, 'records_store_unavailable');
    const announcements = await call(app.base, '/api/announcements', { token });
    assert.equal(announcements.body.announcements.length, 0);
  } finally {
    app.server.close();
  }
});
