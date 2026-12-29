// Regression cover for the Windows portability defects fixed with
// the public-app suite close-out. Each test drives a real product
// entrypoint or real contract on this host, so it fails on the old
// POSIX-only guards and passes with the portable path handling.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { spawn, spawnSync } from 'node:child_process';
import { mkdtempSync, readFileSync, writeFileSync } from 'node:fs';
import { createServer } from 'node:net';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createVendorClients } from '../vendors.mjs';

const root = join(dirname(fileURLToPath(import.meta.url)), '..', '..', '..');
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const freePort = () => new Promise((resolve, reject) => {
  const probe = createServer();
  probe.once('error', reject);
  probe.listen(0, '127.0.0.1', () => {
    const port = probe.address().port;
    probe.close(() => resolve(port));
  });
});

async function scriptAnswersHealth(script) {
  const dir = mkdtempSync(join(tmpdir(), 'goat-entrypoint-'));
  const port = await freePort();
  const child = spawn(process.execPath, [join(root, script)], {
    cwd: root,
    env: {
      ...process.env,
      HOST: '127.0.0.1', PORT: String(port),
      GOAT_ENV: 'staging',
      GOAT_LOCAL_DB: join(dir, 'local-db.json'),
      GOAT_PAYMENTS_STORE_PATH: join(dir, 'payments.json'),
      GOAT_BOARD_DIR: join(dir, 'board'),
      GOAT_RUNS_DIR: join(dir, 'runs'),
    },
    stdio: ['ignore', 'pipe', 'pipe'],
  });
  let log = '';
  child.stdout.on('data', (d) => { log += d; });
  child.stderr.on('data', (d) => { log += d; });
  const exited = new Promise((resolve) => {
    child.on('exit', (code, signal) => resolve({ code, signal }));
  });
  try {
    for (let i = 0; i < 100; i++) {
      try {
        const res = await fetch(`http://127.0.0.1:${port}/health`);
        if (res.ok) return;
      } catch { /* not listening yet */ }
      await sleep(100);
    }
    throw new Error(`${script} never became healthy: ${log}`);
  } finally {
    child.kill();
    const stopped = await Promise.race([
      exited.then(() => true),
      sleep(3000).then(() => false),
    ]);
    if (!stopped) child.kill('SIGKILL');
  }
}

test('public-app server entrypoint boots and answers health on this host', async () => {
  await scriptAnswersHealth('app/public-app/server.mjs');
});

test('composition root entrypoint boots and answers health on this host', async () => {
  await scriptAnswersHealth('app/main.mjs');
});

for (const [script, args] of [
  ['deploy/validate-config.mjs', ['a.json', 'b.json']],
  ['scripts/release-notes.mjs', ['v0.1.0', 'extra']],
  ['app/scripts/scan-client-bundle.mjs', ['extra']],
]) {
  test(`${script} CLI runs its argument guard on this host`, () => {
    const r = spawnSync(process.execPath, [join(root, script), ...args], {
      cwd: root, encoding: 'utf8',
    });
    assert.equal(r.status, 2, `silent exit: ${r.stdout}${r.stderr}`);
    assert.match(`${r.stdout}${r.stderr}`, /usage/);
  });
}

test('deploy validator CLI reads the real deploy tree on this host', () => {
  const r = spawnSync(process.execPath,
    [join(root, 'deploy/validate-config.mjs'), '--local-beta'], {
      cwd: root, encoding: 'utf8',
    });
  assert.equal(r.status, 0, `${r.stdout}${r.stderr}`);
  assert.match(r.stdout, /not a public deploy/i);
});

test('vendor helper uses an available Python launcher on this host', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'goat-python-helper-'));
  const helper = join(dir, 'helper.py');
  writeFileSync(helper, [
    'import json, sys',
    'cmd, model, prompt = sys.argv[1], sys.argv[2], sys.argv[3]',
    'print(json.dumps({"status": 200, "model": model,',
    '  "text": "portable helper reply", "error": None}))',
  ].join('\n'));
  const v = createVendorClients({
    env: { GEMINI_HELPER_PATH: helper, GEMINI_CHAT_MODEL: 'gemini-test-model' },
    fetchImpl: async () => { throw new Error('helper route must not fetch'); },
  });
  const r = await v.ai.chat({ prompt: 'portable launcher check' });
  assert.equal(r.ok, true, JSON.stringify(r));
  assert.equal(r.mode, 'vendor');
  assert.equal(r.reply, 'portable helper reply');
});

test('deploy contract names both board identity env vars', () => {
  const doc = readFileSync(join(root, 'deploy/DEPLOY.md'), 'utf8');
  assert.ok(doc.includes('GOAT_BOARD_IDENTITY_URL'));
  assert.ok(doc.includes('GOAT_BOARD_IDENTITY_SECRET'));
});
