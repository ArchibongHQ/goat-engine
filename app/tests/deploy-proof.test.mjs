// Deploy-proof fixes (16 Dec 2026): build id on every health surface,
// admin password from env only, public pricing route, and production
// fail-closed guards where auth is not wired yet.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { readFileSync } from 'node:fs';

const ADMIN_ENV = { ADMIN_UI_LOCAL_PASSWORD: 'test-only-admin-password' };

async function withServer(server, fn) {
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  const base = `http://127.0.0.1:${server.address().port}`;
  try { return await fn(base); } finally { server.close(); }
}

async function surfaces(env) {
  const pub = await import('../public-app/server.mjs');
  const admin = await import('../admin-ui/server.mjs');
  const dash = await import('../user-dashboard/server.mjs');
  const backend = await import('../backend/server.mjs');
  return [
    ['public-app', () => pub.createApp({ env })],
    ['admin-ui', () => admin.createApp({ env: { ...ADMIN_ENV, ...env } })],
    ['user-dashboard', () => dash.createApp({ env })],
    ['backend', () => backend.createApp({ env })],
  ];
}

test('health buildId comes from GOAT_BUILD_ID on every surface', async () => {
  for (const [name, make] of await surfaces({ GOAT_BUILD_ID: 'build-123', GIT_SHA: 'sha-ignored' })) {
    await withServer(make(), async (base) => {
      const h = await (await fetch(base + '/health')).json();
      assert.equal(h.ok, true, name);
      assert.equal(h.buildId, 'build-123', name);
    });
  }
});

test('health buildId falls back to GIT_SHA, then honest local-unversioned', async () => {
  for (const [name, make] of await surfaces({ GIT_SHA: 'abc1234' })) {
    await withServer(make(), async (base) => {
      const h = await (await fetch(base + '/health')).json();
      assert.equal(h.buildId, 'abc1234', name);
    });
  }
  for (const [name, make] of await surfaces({})) {
    await withServer(make(), async (base) => {
      const h = await (await fetch(base + '/health')).json();
      assert.equal(h.buildId, 'local-unversioned', name);
    });
  }
});
