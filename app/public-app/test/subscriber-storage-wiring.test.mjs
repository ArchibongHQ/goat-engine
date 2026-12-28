// Public application subscriber storage wiring proof. The storage
// object is an offline fake with the same commit contract the Neon
// composition root injects. No credential or network is used.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.mjs';

async function withServer(server, run) {
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  const base = `http://127.0.0.1:${server.address().port}`;
  try { return await run(base); } finally {
    server.closeAllConnections?.();
    await new Promise((resolve) => server.close(resolve));
  }
}

const register = (base, email) => fetch(`${base}/api/auth/register`, {
  method: 'POST',
  headers: { 'content-type': 'application/json' },
  body: JSON.stringify({
    email, password: 'password123', ageDeclared18: true,
    legalVersion: '2026-12-draft',
  }),
});

test('registration response waits for subscriber storage commit and health names Neon', async () => {
  const commits = [];
  const subscriberStorage = {
    mode: 'neon',
    label: 'Neon subscriber storage',
    version: 2,
    state: { localDb: { users: [] }, paymentsState: null },
    async commit(input) {
      commits.push(structuredClone(input));
      return { version: 3 };
    },
  };
  const server = createApp({ env: {}, subscriberStorage });
  await withServer(server, async (base) => {
    const response = await register(base, 'stored@example.com');
    assert.equal(response.status, 201);
    assert.equal(commits.length, 1);
    assert.equal(commits[0].expectedVersion, 2);
    assert.equal(commits[0].localDb.users.length, 1);
    assert.equal(commits[0].localDb.users[0].email, 'stored@example.com');
    assert.ok(commits[0].localDb.audit.some(
      (row) => row.action === 'auth.register',
    ));
    const health = await (await fetch(`${base}/health`)).json();
    assert.equal(health.database, 'neon');
    assert.equal(health.storageLabel, 'Neon subscriber storage');
    assert.equal(health.storageVersion, 3);
    assert.equal(health.subscriberData, true);
  });
});

test('storage commit failure returns unavailable instead of a false success', async () => {
  const subscriberStorage = {
    mode: 'neon',
    label: 'Neon subscriber storage',
    version: 0,
    state: { localDb: {}, paymentsState: null },
    async commit() { throw new Error('database unavailable'); },
  };
  const server = createApp({ env: {}, subscriberStorage });
  await withServer(server, async (base) => {
    const response = await register(base, 'failed@example.com');
    assert.equal(response.status, 503);
    assert.equal((await response.json()).error, 'subscriber_storage_unavailable');
    const health = await fetch(`${base}/health`);
    assert.equal(health.status, 503);
    assert.equal((await health.json()).ok, false);
    const page = await fetch(`${base}/community`);
    assert.equal(page.status, 503);
    assert.equal((await page.json()).error, 'subscriber_storage_unavailable');
  });
});

test('deployed application refuses to start without Neon subscriber storage', () => {
  assert.throws(
    () => createApp({ env: { GOAT_ENV: 'staging' } }),
    /subscriber_storage_neon_required_in_deployed_mode/,
  );
});

test('local application health is labelled local development only', async () => {
  const server = createApp({ env: {} });
  await withServer(server, async (base) => {
    const health = await (await fetch(`${base}/health`)).json();
    assert.equal(health.database, 'local-development-memory');
    assert.equal(health.storageLabel, 'Local development only');
    assert.equal(health.subscriberData, false);
  });
});
