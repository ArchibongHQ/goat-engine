// Subscriber and administrator local synthetic end-to-end proof.
// One labelled local development snapshot file is the shared storage
// seam. The public process writes first and stops. The administrator
// process then loads the same snapshot, sends a staff reply and stops.
// The public process reloads and the synthetic subscriber reads the
// reply. Sequential boots honour the single-writer limit. No live
// database, credential, payment or real user data is used.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createMainAppAsync } from '../../main.mjs';
import { createAdminAppAsync } from '../../admin-main.mjs';

const ADMIN_PASSWORD = 'local-admin-placeholder';

async function boot(server) {
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  return `http://127.0.0.1:${server.address().port}`;
}

async function stop(server) {
  await new Promise((resolve) => server.close(resolve));
}

async function call(base, path, { method = 'GET', token, body } = {}) {
  const response = await fetch(base + path, {
    method,
    headers: {
      'content-type': 'application/json',
      ...(token ? { authorization: `Bearer ${token}` } : {}),
    },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  return { status: response.status, body: await response.json().catch(() => ({})) };
}

test('synthetic subscriber support reply survives public to administrator to public reload', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'goat-admin-subscriber-e2e-'));
  const storagePath = join(dir, 'subscriber-storage.json');
  const sharedEnv = {
    GOAT_ENV: 'development',
    GOAT_STORAGE_MODE: 'local-development',
    GOAT_LOCAL_SUBSCRIBER_STORAGE_PATH: storagePath,
  };

  let publicServer = await createMainAppAsync({ env: { ...sharedEnv } });
  let publicBase = await boot(publicServer);
  let threadId;
  let reference;
  try {
    const registered = await call(publicBase, '/api/auth/register', {
      method: 'POST',
      body: {
        email: 'synthetic-subscriber@example.com',
        password: 'fake-synthetic-password-123',
        ageDeclared18: true,
        legalVersion: '2026-12-draft',
      },
    });
    assert.equal(registered.status, 201, JSON.stringify(registered.body));
    const sent = await call(publicBase, '/api/support/report-problem', {
      method: 'POST',
      token: registered.body.token,
      body: { tag: 'conversion', summary: 'Synthetic support request for local proof.' },
    });
    assert.equal(sent.status, 201, JSON.stringify(sent.body));
    threadId = sent.body.item.id;
    reference = sent.body.item.reference;
    assert.ok(threadId);
    assert.ok(reference);
  } finally {
    await publicServer.flushSubscriberStorage();
    await stop(publicServer);
  }

  const adminServer = await createAdminAppAsync({
    env: { ...sharedEnv, ADMIN_UI_LOCAL_PASSWORD: ADMIN_PASSWORD },
  });
  const adminBase = await boot(adminServer);
  try {
    const health = await call(adminBase, '/health');
    assert.equal(health.status, 200, JSON.stringify(health.body));
    assert.equal(health.body.storage.mode, 'local-development-file');
    assert.equal(health.body.storage.label, 'Local development file only');
    assert.equal(health.body.storage.cutoverCounts.users, 1);
    assert.equal(health.body.storage.cutoverCounts.supportThreads, 1);
    assert.equal(health.body.storage.singleWriter, true);

    const operatorLogin = await call(adminBase, '/api/auth/login', {
      method: 'POST',
      body: { username: 'operator', password: ADMIN_PASSWORD },
    });
    assert.equal(operatorLogin.status, 200, JSON.stringify(operatorLogin.body));
    const operator = operatorLogin.body.token;
    const queue = await call(adminBase, '/api/support', { token: operator });
    assert.equal(queue.status, 200, JSON.stringify(queue.body));
    assert.equal(queue.body.joined, true);
    const item = queue.body.queue.find((row) => row.id === threadId);
    assert.ok(item, 'administrator queue contains the synthetic subscriber thread');
    assert.equal(item.reference, reference);

    const prepared = await call(adminBase, `/api/support/${threadId}/draft-prepare`, {
      method: 'POST',
      token: operator,
      body: {
        reason: 'answer the synthetic support request',
        editedDraft: 'Synthetic staff reply delivered through the shared snapshot.',
      },
    });
    assert.equal(prepared.status, 200, JSON.stringify(prepared.body));

    const ownerLogin = await call(adminBase, '/api/auth/login', {
      method: 'POST',
      body: { username: 'owner', password: ADMIN_PASSWORD },
    });
    assert.equal(ownerLogin.status, 200, JSON.stringify(ownerLogin.body));
    const owner = ownerLogin.body.token;
    const stepped = await call(adminBase, '/api/auth/step-up', {
      method: 'POST',
      token: owner,
      body: { password: ADMIN_PASSWORD },
    });
    assert.equal(stepped.status, 200, JSON.stringify(stepped.body));
    const approved = await call(adminBase, `/api/support/${threadId}/draft-approve`, {
      method: 'POST',
      token: owner,
      body: { reason: 'owner checked the synthetic reply' },
    });
    assert.equal(approved.status, 200, JSON.stringify(approved.body));
    const delivered = await call(adminBase, `/api/support/${threadId}/send`, {
      method: 'POST',
      token: owner,
      body: { reason: 'deliver the synthetic reply' },
    });
    assert.equal(delivered.status, 200, JSON.stringify(delivered.body));
    assert.equal(delivered.body.sent, true);
    assert.equal(delivered.body.delivered, 'in_app_thread');
  } finally {
    await adminServer.flushAdminStorage();
    await stop(adminServer);
  }

  publicServer = await createMainAppAsync({ env: { ...sharedEnv } });
  publicBase = await boot(publicServer);
  try {
    const login = await call(publicBase, '/api/auth/login', {
      method: 'POST',
      body: {
        email: 'synthetic-subscriber@example.com',
        password: 'fake-synthetic-password-123',
      },
    });
    assert.equal(login.status, 200, JSON.stringify(login.body));
    const mine = await call(publicBase, '/api/support/threads', {
      token: login.body.token,
    });
    assert.equal(mine.status, 200, JSON.stringify(mine.body));
    const thread = mine.body.threads.find((row) => row.id === threadId);
    assert.ok(thread, 'reloaded public application contains the synthetic thread');
    assert.equal(thread.reference, reference);
    assert.equal(thread.status, 'answered');
    assert.ok(thread.messages.some((message) => (
      message.from === 'support'
      && message.text === 'Synthetic staff reply delivered through the shared snapshot.'
    )));
  } finally {
    await publicServer.flushSubscriberStorage();
    await stop(publicServer);
  }
});
