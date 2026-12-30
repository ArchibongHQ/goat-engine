// Deploy-proof fixes (16 Dec 2026): build id on every health surface,
// admin password from env only, public pricing route, and production
// fail-closed guards where auth is not wired yet.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const ADMIN_ENV = { ADMIN_UI_LOCAL_PASSWORD: 'test-only-admin-password' };

async function withServer(server, fn) {
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  const base = `http://127.0.0.1:${server.address().port}`;
  try { return await fn(base); } finally { server.close(); }
}

// An empty identity root pins the display-only env fallback. The
// real artefact identity contract lives in build-identity tests.
const EMPTY_ROOT = mkdtempSync(join(tmpdir(), 'deploy-proof-identity-'));

async function surfaces(env, buildIdentityRoot = EMPTY_ROOT) {
  const pub = await import('../public-app/server.mjs');
  const admin = await import('../admin-ui/server.mjs');
  const dash = await import('../user-dashboard/server.mjs');
  const backend = await import('../backend/server.mjs');
  return [
    ['public-app', () => pub.createApp({ env, buildIdentityRoot })],
    ['admin-ui', () => admin.createApp({ env: { ...ADMIN_ENV, ...env }, buildIdentityRoot })],
    ['user-dashboard', () => dash.createApp({ env, buildIdentityRoot })],
    ['backend', () => backend.createApp({ env, buildIdentityRoot })],
  ];
}

test('env buildId is display only on every surface', async () => {
  for (const [name, make] of await surfaces({ GOAT_BUILD_ID: 'build-123', GIT_SHA: 'sha-ignored' })) {
    await withServer(make(), async (base) => {
      const h = await (await fetch(base + '/health')).json();
      assert.equal(h.ok, true, name);
      assert.equal(h.buildId, 'build-123', name);
      assert.equal(h.buildSource, 'env', name);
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
      assert.equal(h.buildSource, 'none', name);
    });
  }
});

test('seam manifest identity wins over env but is seam-named on every surface', async (t) => {
  const commit = 'e'.repeat(40);
  const dir = mkdtempSync(join(tmpdir(), 'deploy-proof-manifest-'));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  writeFileSync(join(dir, 'build-identity.json'),
    JSON.stringify({ commit, built_at: '2026-12-29T18:00:00Z' }));
  for (const [name, make] of await surfaces(
    { GOAT_BUILD_ID: 'asserted' }, dir)) {
    await withServer(make(), async (base) => {
      const h = await (await fetch(base + '/health')).json();
      assert.equal(h.buildId, commit, name);
      // The root came through the test seam, so the source is
      // seam-named and can never earn bound proof.
      assert.equal(h.buildSource, 'artefact-manifest-seam', name);
    });
  }
});

test('admin without a credential boots setup-only locally and refuses deployed, W0-05', async () => {
  const admin = await import('../admin-ui/server.mjs');
  const { mkdtempSync } = await import('node:fs');
  const { tmpdir } = await import('node:os');
  const { join } = await import('node:path');
  for (const env of [{}, { ADMIN_UI_LOCAL_PASSWORD: '' }]) {
    const dir = mkdtempSync(join(tmpdir(), 'goat-admin-setup-'));
    await withServer(admin.createApp({ env: { ...env, GOAT_ADMIN_STATE_DIR: dir } }), async (base) => {
      assert.equal((await fetch(`${base}/api/milestones`)).status, 401);
      assert.equal((await fetch(`${base}/api/heartbeat`)).status, 401);
      assert.match(await (await fetch(`${base}/`)).text(), /Set the admin password/);
    });
  }
  const dir = mkdtempSync(join(tmpdir(), 'goat-admin-deployed-'));
  assert.throws(
    () => admin.createApp({ env: { NODE_ENV: 'production', GOAT_ADMIN_STATE_DIR: dir } }),
    // Test-change-reason: deployed admin now refuses missing Neon
    // storage before the placeholder setup check. Either named
    // refusal proves deployed boot fails closed.
    /admin_storage_neon_required_in_deployed_mode|placeholder first run setup panel is unreachable deployed/);
});

test('admin source, page and README carry no placeholder password', () => {
  for (const rel of ['../admin-ui/server.mjs', '../admin-ui/index.html', '../admin-ui/README.md']) {
    const text = readFileSync(new URL(rel, import.meta.url), 'utf8');
    assert.ok(!text.includes('local-admin-placeholder'), rel);
  }
});

test('admin boot log never prints the password value', async () => {
  const secret = 'fake_fake_fake';
  const child = spawn(process.execPath, ['server.mjs'], {
    cwd: new URL('../admin-ui/', import.meta.url),
    env: { ...process.env, PORT: '0', ADMIN_UI_LOCAL_PASSWORD: secret },
    stdio: ['ignore', 'pipe', 'pipe'],
  });
  let out = '';
  child.stdout.on('data', (d) => { out += d; });
  child.stderr.on('data', (d) => { out += d; });
  try {
    for (let i = 0; i < 300 && !out.includes('ADMIN_UI_LOCAL_PASSWORD'); i++) { // rule-map: D36 effect=cap
      await new Promise((r) => setTimeout(r, 100));
    }
    assert.ok(out.includes('ADMIN_UI_LOCAL_PASSWORD'), out);
    assert.ok(!out.includes(secret), 'password value in boot log');
    assert.ok(!out.includes('local-admin-placeholder'), 'placeholder in boot log');
  } finally {
    child.kill();
  }
});

test('public /pricing serves signed out and matches /api/tiers prices', async () => {
  const pub = await import('../public-app/server.mjs');
  await withServer(pub.createApp({ env: {} }), async (base) => {
    const res = await fetch(base + '/pricing');
    assert.equal(res.status, 200);
    const html = await res.text();
    const { tiers } = await (await fetch(base + '/api/tiers')).json();
    assert.ok(tiers.length >= 4);
    for (const tier of tiers) {
      assert.ok(html.includes(tier.displayName), tier.id);
      for (const price of tier.prices) {
        assert.ok(html.includes(`NGN ${price.naira}`), `${tier.id} ${price.naira}`);
        assert.ok(html.includes(`${price.days} day`), `${tier.id} ${price.days}`);
      }
    }
    assert.ok(!html.includes('\u2014'), 'no em dash');
  });
});

test('user-dashboard and backend refuse production start while auth is not wired', async () => {
  const dash = await import('../user-dashboard/server.mjs');
  const backend = await import('../backend/server.mjs');
  assert.throws(() => dash.createApp({ env: { NODE_ENV: 'production' } }), /auth is not wired/);
  assert.throws(() => backend.createApp({ env: { NODE_ENV: 'production' } }), /auth is not wired/);
  // Local development stays unchanged.
  await withServer(dash.createApp({ env: {} }), async (base) => {
    assert.equal((await fetch(base + '/health')).status, 200);
  });
  await withServer(backend.createApp({ env: {} }), async (base) => {
    assert.equal((await fetch(base + '/health')).status, 200);
  });
});
