// Deploy proof without buying: env contract, fail-closed boot,
// security headers, container files match settled decisions.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createApp } from '../server.mjs';

const here = dirname(fileURLToPath(import.meta.url));
const root = join(here, '..', '..', '..');
const deployMd = readFileSync(join(root, 'deploy/DEPLOY.md'), 'utf8');
const dockerfile = readFileSync(join(root, 'deploy/Dockerfile'), 'utf8');
const compose = readFileSync(join(root, 'deploy/docker-compose.coolify.yml'), 'utf8');

function envNamesInCode() {
  const names = new Set();
  const dirs = ['app/public-app', 'app/liveproof-publicapp', 'app/payments', 'app/admin-ui'];
  for (const dir of dirs) {
    for (const file of readdirSync(join(root, dir))) {
      if (!/\.(mjs|js)$/.test(file)) continue;
      const src = readFileSync(join(root, dir, file), 'utf8');
      for (const m of src.matchAll(/(?:process\.env|env)\.([A-Z][A-Z0-9_]*)/g)) names.add(m[1]);
      for (const m of src.matchAll(/env\[['"]([A-Z][A-Z0-9_]*)['"]\]/g)) names.add(m[1]);
    }
  }
  return names;
}

test('every env var read in app code is named in deploy/DEPLOY.md', () => {
  const missing = [...envNamesInCode()].filter((n) => !deployMd.includes(n));
  assert.deepEqual(missing, [], `undocumented env names: ${missing.join(', ')}`);
});

test('production boot fails closed with no vendor slots', () => {
  assert.throws(() => createApp({ env: { GOAT_ENV: 'production' } }), /env_fail_closed/);
  assert.throws(() => createApp({ env: { NODE_ENV: 'production' } }), /env_fail_closed/);
});

test('staging boot serves health with security headers and HSTS', async () => {
  // Deployed boot requires Neon subscriber storage. This offline
  // fake carries the same commit contract, with no network.
  const subscriberStorage = {
    mode: 'neon', label: 'Neon subscriber storage', version: 0,
    state: { localDb: {}, paymentsState: null },
    async commit() { return { version: 1 }; },
  };
  const server = createApp({
    env: { GOAT_ENV: 'staging',
      GOAT_KILL_SWITCH_PATH: '/tmp/goat-proof-kill.json',
      GOAT_ANNOUNCEMENTS_PATH: '/tmp/goat-proof-announcements.json' },
    subscriberStorage,
  });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  try {
    const { port } = server.address();
    const res = await fetch(`http://127.0.0.1:${port}/health`);
    assert.equal(res.status, 200);
    assert.equal(res.headers.get('x-content-type-options'), 'nosniff');
    assert.equal(res.headers.get('x-frame-options'), 'DENY');
    assert.match(res.headers.get('strict-transport-security') || '', /max-age=/);
    const body = await res.json();
    assert.equal(body.ok, true);
    assert.equal(body.money, false);
  } finally {
    server.close();
  }
});

test('container files match settled domain and staging default', () => {
  assert.ok(compose.includes('usedefter.app'), 'compose names usedefter.app');
  assert.ok(!compose.includes('getdefter.app'), 'compose has no stale domain');
  assert.ok(!deployMd.includes('getdefter.app'), 'DEPLOY.md has no stale domain');
  assert.ok(!/NODE_ENV=production/.test(dockerfile),
    'image must not bake production mode, first deploy is test mode');
  assert.ok(dockerfile.includes('GOAT_ENV=staging'));
  assert.ok(dockerfile.includes('USER node'), 'non-root user');
  assert.ok(dockerfile.includes('/health'), 'healthcheck present');
  assert.ok(compose.includes('app-data:/data'), 'state volume mounted');
  assert.ok(!/8789|admin/i.test(compose.replace(/#.*$/gm, '')),
    'admin never in public compose services');
});
