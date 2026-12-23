import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createApp } from '../server.mjs';

const PASSWORD = 'local-admin-placeholder';

async function start(recordsPath) {
  const server = createApp({
    // Owner assigned support approval and external sharing for
    // this durable queue rehearsal. Admin alone cannot approve.
    seed: { accessGrants: [{ subject: 'local-admin',
        permission: 'support:administer' }],
      restrictions: { external_sharing: true } },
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

test('admin queue items and their decisions survive restart', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'goat-admin-queues-'));
  const recordsPath = join(dir, 'records.json');
  const first = await start(recordsPath);
  let challengeId; let supportId; let incidentId; let prizeId;
  try {
    const token = await steppedUpAdmin(first.base);
    for (const kind of ['challenge', 'support', 'incident', 'prize']) {
      const created = await call(first.base, '/api/local-placeholder/queue-item', {
        method: 'POST', token,
        body: { kind, reason: `proving the saved ${kind} queue item survives restart` },
      });
      assert.equal(created.status, 201, JSON.stringify(created.body));
      if (kind === 'challenge') challengeId = created.body.item.id;
      if (kind === 'support') supportId = created.body.item.id;
      if (kind === 'incident') incidentId = created.body.item.id;
      if (kind === 'prize') prizeId = created.body.item.id;
    }
    const moderated = await call(first.base, `/api/challenge/moderation/${challengeId}`, {
      method: 'POST', token,
      body: { decision: 'approve', reason: 'proving the moderation decision survives restart' },
    });
    assert.equal(moderated.status, 200, JSON.stringify(moderated.body));
    const approved = await call(first.base, `/api/support/${supportId}/draft-approve`, {
      method: 'POST', token,
      body: { reason: 'proving the draft approval survives restart' },
    });
    assert.equal(approved.status, 200, JSON.stringify(approved.body));
    const acknowledged = await call(first.base, `/api/board-runs/incidents/${incidentId}/acknowledge`, {
      method: 'POST', token,
      body: { reason: 'proving the incident acknowledgement survives restart' },
    });
    assert.equal(acknowledged.status, 200, JSON.stringify(acknowledged.body));
    const health = await call(first.base, '/health');
    assert.equal(health.body.recordsStore, 'durable');
  } finally {
    await new Promise((resolve) => first.server.close(resolve));
  }
  const second = await start(recordsPath);
  try {
    const token = await steppedUpAdmin(second.base);
    const challenge = await call(second.base, '/api/challenge', { token });
    assert.equal(challenge.status, 200, JSON.stringify(challenge.body));
    assert.equal(challenge.body.queue.find((x) => x.id === challengeId)?.status, 'approved');
    assert.equal(challenge.body.prizes.find((x) => x.id === prizeId)?.status, 'pending');
    const support = await call(second.base, '/api/support', { token });
    assert.equal(support.body.queue.find((x) => x.id === supportId)?.status, 'draft_approved');
    const boardRuns = await call(second.base, '/api/board-runs', { token });
    assert.equal(boardRuns.body.incidents.find((x) => x.id === incidentId)?.status, 'acknowledged');
  } finally {
    await new Promise((resolve) => second.server.close(resolve));
  }
});

test('a records file written before queues were saved still loads', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'goat-admin-queues-old-'));
  const recordsPath = join(dir, 'records.json');
  writeFileSync(recordsPath, JSON.stringify({
    version: 1, seq: 0, selfExclusions: [], announcements: [], milestones: [],
  }));
  const app = await start(recordsPath);
  try {
    const health = await call(app.base, '/health');
    assert.equal(health.body.recordsStore, 'durable');
  } finally {
    await new Promise((resolve) => app.server.close(resolve));
  }
});

test('a wrong-shaped saved queue blocks queue changes and is named in health', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'goat-admin-queues-corrupt-'));
  const recordsPath = join(dir, 'records.json');
  writeFileSync(recordsPath, JSON.stringify({
    version: 1, seq: 0, selfExclusions: [], announcements: [], milestones: [],
    queues: { challengeQueue: [{ id: 7, status: 'pending' }] },
  }));
  const app = await start(recordsPath);
  try {
    const health = await call(app.base, '/health');
    assert.equal(health.body.recordsStore, 'corrupt');
    const token = await steppedUpAdmin(app.base);
    const created = await call(app.base, '/api/local-placeholder/queue-item', {
      method: 'POST', token,
      body: { kind: 'challenge', reason: 'proving a corrupt queue store blocks changes' },
    });
    assert.equal(created.status, 503, JSON.stringify(created.body));
  } finally {
    await new Promise((resolve) => app.server.close(resolve));
  }
});
