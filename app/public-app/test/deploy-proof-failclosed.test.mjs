// Fresh-boot proof must fail closed: a hostile caller shell and a
// stranger already on the old fixed port must not change what the
// proof proves, and the proof must never talk to the stranger.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { createServer } from 'node:http';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = join(dirname(fileURLToPath(import.meta.url)), '..', '..', '..');
// The local proof stops the app with SIGTERM. Windows kills the child
// abruptly instead of running the drain handler, so this deployment
// proof is a Linux host check; the handler logic has in-process tests.
const winSignal = process.platform === 'win32'
  ? 'Windows host cannot deliver a catchable SIGTERM to a child'
  : false;

function runProof(env) {
  return new Promise((resolve) => {
    const child = spawn('node', ['deploy/proof-local.mjs'], {
      cwd: root,
      // TMPDIR is temp space, not a hostile setting. A full
      // system temp must not fail the proof.
      env: { ...env, ...(process.env.TMPDIR ? { TMPDIR: process.env.TMPDIR } : {}) },
      stdio: ['ignore', 'pipe', 'pipe'],
    });
    let out = '', err = '';
    child.stdout.on('data', (d) => { out += d; });
    child.stderr.on('data', (d) => { err += d; });
    // The proof boots the app four times. On a loaded box
    // that passes 60 seconds with every step healthy, so the
    // harness budget is 180 seconds. Assertions are unchanged.
    const timer = setTimeout(() => child.kill('SIGKILL'), 180000);
    child.on('exit', (code) => { clearTimeout(timer); resolve({ code, out, err }); });
  });
}

test('proof ignores a hostile caller environment', { skip: winSignal }, async () => {
  const r = await runProof({
    PATH: process.env.PATH,
    NODE_ENV: 'production',
    GOAT_ENV: 'production',
    GOAT_ALLOW_LIVE_VENDORS: '1',
    GOAT_ALLOW_SIMULATE: '1',
    PAYSTACK_SECRET_KEY: 'sk_live_not_a_real_key',
    CLERK_SECRET_KEY: 'sk_live_not_a_real_key',
    DATABASE_URL: 'postgres://invalid.invalid/db',
    GOAT_BOARD_DIR: '/nonexistent-board-dir',
    GOAT_RUNS_DIR: '/nonexistent-runs-dir',
    BASE_URL: 'https://invalid.invalid',
  });
  assert.equal(r.code, 0, `proof failed under hostile env:\n${r.out}\n${r.err}`);
  assert.ok(r.out.includes('"done":true'), 'proof reports done');
  assert.ok(!r.out.includes('"ok":false'), 'every proof step passed');
});

test('proof never registers against a stranger on the old fixed port', { skip: winSignal }, async () => {
  const seen = [];
  const stranger = createServer((req, res) => {
    seen.push(`${req.method} ${req.url}`);
    res.setHeader('content-type', 'application/json');
    res.setHeader('x-content-type-options', 'nosniff');
    res.setHeader('x-frame-options', 'DENY');
    if (req.url === '/health') {
      return res.end(JSON.stringify({
        ok: true, mode: 'local-beta', envMode: 'staging',
        database: 'local-file', counts: { users: 1 },
      }));
    }
    if (req.url === '/api/auth/register') { res.statusCode = 201; return res.end('{"token":"stranger"}'); }
    if (req.url === '/api/auth/login') return res.end('{"token":"stranger"}');
    if (req.url === '/api/board') return res.end('{"status":"withheld"}');
    res.statusCode = 401;
    return res.end('{}');
  });
  await new Promise((resolve, reject) => {
    stranger.once('error', reject);
    stranger.listen(18788, '127.0.0.1', resolve);
  });
  try {
    const r = await runProof({ PATH: process.env.PATH });
    assert.deepEqual(seen, [], `proof talked to the stranger: ${seen.join(', ')}`);
    assert.equal(r.code, 0, `proof failed beside a stranger:\n${r.out}\n${r.err}`);
  } finally {
    stranger.close();
  }
});
