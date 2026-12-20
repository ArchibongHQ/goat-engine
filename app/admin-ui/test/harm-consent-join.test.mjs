import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createApp } from '../server.mjs';

const PASSWORD = 'local-admin-placeholder';

async function start(env, seed = {}) {
  const server = createApp({
    env: {
      ADMIN_UI_LOCAL_PASSWORD: PASSWORD,
      GOAT_DAILY_RUNS_DIR: '/tmp/goat-admin-empty-board-history-for-tests',
      ...env,
    },
    seed,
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
  const login = await call('/api/auth/login', {
    method: 'POST', body: { username: 'admin', password: PASSWORD },
  });
  assert.equal(login.status, 200, JSON.stringify(login.body));
  const stepUp = await call('/api/auth/step-up', {
    method: 'POST', token: login.body.token, body: { password: PASSWORD },
  });
  assert.equal(stepUp.status, 200);
  return { server, base, call, token: login.body.token };
}

function excludedStore() {
  const dir = mkdtempSync(join(tmpdir(), 'goat-admin-harm-join-'));
  const localDbPath = join(dir, 'local-db.json');
  writeFileSync(localDbPath, JSON.stringify({
    users: [
      {
        id: 'usr_excluded', email: 'excluded@example.com', displayName: 'Excluded User',
        roles: ['viewer'], paused: false, excluded: true,
        createdAt: '2026-12-19T10:00:00.000Z', legalVersion: null, legalAcceptedAt: null,
      },
      {
        id: 'usr_active', email: 'active@example.com', displayName: 'Active User',
        roles: ['viewer'], paused: false, excluded: false,
        createdAt: '2026-12-19T11:00:00.000Z', legalVersion: null, legalAcceptedAt: null,
      },
    ],
    sessions: [], checkouts: [], entitlements: [], founding: [], trials: [],
    supportThreads: [],
  }));
  return { dir, localDbPath };
}

test('a public app self-exclusion joins the harm screen and the overview count read only', async () => {
  const { localDbPath } = excludedStore();
  const app = await start({ GOAT_LOCAL_DB: localDbPath });
  try {
    const harm = await app.call('/api/harm', { token: app.token });
    assert.equal(harm.status, 200, JSON.stringify(harm.body));
    assert.equal(harm.body.accountStore, 'joined');
    const joined = harm.body.selfExclusions.find((x) => x.userId === 'usr_excluded');
    assert.ok(joined, 'the public app exclusion must be on the harm screen');
    assert.equal(joined.status, 'active');
    assert.equal(joined.source, 'public_app_store');
    assert.equal(joined.readOnly, true);
    assert.equal(joined.endsAt, null, 'no end date is invented for a public app exclusion');
    assert.equal(joined.endDateKnown, false);
    assert.equal(
      harm.body.selfExclusions.some((x) => x.userId === 'usr_active'), false,
      'an active user must not appear as excluded',
    );
    const overview = await app.call('/api/overview', { token: app.token });
    assert.equal(overview.status, 200, JSON.stringify(overview.body));
    assert.equal(overview.body.counts.selfExclusionsActive, 1);
  } finally {
    await new Promise((resolve) => app.server.close(resolve));
  }
});

test('a beta consent record survives restart in the durable records file', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'goat-admin-consent-durable-'));
  const recordsPath = join(dir, 'records.json');
  const seed = { users: [{ id: 'seed-user', tier: 'jjc', status: 'active' }] };
  const first = await start({ ADMIN_RECORDS_PATH: recordsPath }, seed);
  let recordId;
  try {
    const consent = await first.call('/api/users/seed-user/beta-consent', {
      method: 'POST', token: first.token,
      body: {
        legalAccept: true, version: 'beta-consent-v1',
        reason: 'proving the consent record survives restart',
      },
    });
    assert.equal(consent.status, 201, JSON.stringify(consent.body));
    recordId = consent.body.record.id;
  } finally {
    await new Promise((resolve) => first.server.close(resolve));
  }
  const second = await start({ ADMIN_RECORDS_PATH: recordsPath }, seed);
  try {
    const users = await second.call('/api/users', { token: second.token });
    assert.equal(users.status, 200, JSON.stringify(users.body));
    const saved = (users.body.consentRecords || []).find((x) => x.id === recordId);
    assert.ok(saved, 'the consent record must still exist after restart');
    assert.equal(saved.version, 'beta-consent-v1');
  } finally {
    await new Promise((resolve) => second.server.close(resolve));
  }
});

test('a records file written before consent records were saved still loads', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'goat-admin-consent-old-'));
  const recordsPath = join(dir, 'records.json');
  writeFileSync(recordsPath, JSON.stringify({
    version: 1, seq: 0, selfExclusions: [], announcements: [], milestones: [],
  }));
  const app = await start({ ADMIN_RECORDS_PATH: recordsPath });
  try {
    const health = await app.call('/health');
    assert.equal(health.body.recordsStore, 'durable');
  } finally {
    await new Promise((resolve) => app.server.close(resolve));
  }
});

test('a wrong-shaped saved consent record is named corrupt in health', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'goat-admin-consent-corrupt-'));
  const recordsPath = join(dir, 'records.json');
  writeFileSync(recordsPath, JSON.stringify({
    version: 1, seq: 0, selfExclusions: [], announcements: [], milestones: [],
    consentRecords: [{ id: 7, userId: 'seed-user', version: 'beta-consent-v1' }],
  }));
  const app = await start({ ADMIN_RECORDS_PATH: recordsPath });
  try {
    const health = await app.call('/health');
    assert.equal(health.body.recordsStore, 'corrupt');
  } finally {
    await new Promise((resolve) => app.server.close(resolve));
  }
});
