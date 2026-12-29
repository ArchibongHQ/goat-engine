// Deploy shutdown proof: a Coolify redeploy or rollback stop must
// drain in-flight work and exit 0, never hang to the hard kill.
// Node runs as PID 1 in the image, so without a signal handler the
// stop signal is ignored there and Docker kills mid-request.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { mkdtempSync, readFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { connect } from 'node:net';
import { EventEmitter } from 'node:events';
import { createApp, installGracefulShutdown } from '../server.mjs';
import { validateDeployConfig } from '../../../deploy/validate-config.mjs';

const here = dirname(fileURLToPath(import.meta.url));
const root = join(here, '..', '..', '..');
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
// Windows cannot deliver a catchable SIGTERM to a child process:
// child.kill('SIGTERM') terminates it abruptly, so the drain cannot be
// observed from outside. The handler itself is still tested in process.
const winSignal = process.platform === 'win32'
  ? 'Windows host cannot deliver a catchable SIGTERM to a child'
  : false;

async function bootChild() {
  const dir = mkdtempSync(join(tmpdir(), 'defter-shutdown-'));
  const port = 18788 + Math.floor(Math.random() * 800);
  const child = spawn(process.execPath, [join(here, '..', 'server.mjs')], {
    env: {
      ...process.env, HOST: '127.0.0.1', PORT: String(port),
      GOAT_ENV: 'staging',
      GOAT_LOCAL_DB: join(dir, 'local-db.json'),
      GOAT_PAYMENTS_STORE_PATH: join(dir, 'payments.json'),
      GOAT_BOARD_DIR: join(dir, 'board'),
    },
    stdio: ['ignore', 'pipe', 'pipe'],
  });
  let log = '';
  child.stdout.on('data', (d) => { log += d; });
  child.stderr.on('data', (d) => { log += d; });
  const exited = new Promise((r) => child.on('exit', (code, signal) => r({ code, signal })));
  for (let i = 0; i < 100; i++) {
    try {
      const res = await fetch(`http://127.0.0.1:${port}/health`);
      if (res.ok) return { child, port, exited, log: () => log };
    } catch { /* not up yet */ }
    await sleep(100);
  }
  child.kill('SIGKILL');
  throw new Error(`child never became healthy: ${log}`);
}

test('SIGTERM drains an in-flight request, refuses new work, exits 0', { skip: winSignal }, async () => {
  const { child, port, exited, log } = await bootChild();
  try {
    // In-flight: headers plus half a webhook body, held open.
    const body = JSON.stringify({ event: 'charge.success', data: { reference: 'drain-probe' } });
    const sock = connect(port, '127.0.0.1');
    let received = '';
    sock.on('data', (d) => { received += d; });
    await new Promise((r) => sock.on('connect', r));
    sock.write(
      `POST /api/billing/webhook/paystack HTTP/1.1\r\nhost: 127.0.0.1\r\n` +
      `content-type: application/json\r\ncontent-length: ${Buffer.byteLength(body)}\r\n` +
      `connection: close\r\n\r\n${body.slice(0, 10)}`);
    await sleep(150);

    child.kill('SIGTERM');
    await sleep(300);

    // New connections are refused while the old request drains.
    await assert.rejects(fetch(`http://127.0.0.1:${port}/health`));

    // The held request still completes and gets its answer.
    sock.write(body.slice(10));
    for (let i = 0; i < 50 && !received.includes('\r\n\r\n'); i++) await sleep(100);
    assert.match(received, /^HTTP\/1\.1 (200|422) /, `in-flight answer lost: ${received}`);
    sock.destroy();

    const { code, signal } = await Promise.race([
      exited, sleep(5000).then(() => ({ code: 'timeout', signal: null })),
    ]);
    assert.equal(signal, null, `killed by ${signal}, log: ${log()}`);
    assert.equal(code, 0, `exit ${code}, log: ${log()}`);
    assert.match(log(), /draining/);
  } finally {
    child.kill('SIGKILL');
  }
});

test('SIGTERM with only an idle keep-alive socket exits 0 fast', { skip: winSignal }, async () => {
  const { child, port, exited, log } = await bootChild();
  try {
    const sock = connect(port, '127.0.0.1');
    await new Promise((r) => sock.on('connect', r));
    sock.write('GET /health HTTP/1.1\r\nhost: 127.0.0.1\r\nconnection: keep-alive\r\n\r\n');
    await new Promise((r) => sock.once('data', r));
    const started = Date.now();
    child.kill('SIGTERM');
    const { code, signal } = await Promise.race([
      exited, sleep(4000).then(() => ({ code: 'timeout', signal: null })),
    ]);
    sock.destroy();
    assert.equal(signal, null, `killed by ${signal}, log: ${log()}`);
    assert.equal(code, 0, `exit ${code}, log: ${log()}`);
    assert.ok(Date.now() - started < 3000, 'idle socket held the shutdown open');
  } finally {
    child.kill('SIGKILL');
  }
});

test('drain deadline force-closes, second signal exits at once', async () => {
  const signals = new EventEmitter();
  const calls = [];
  let exitCode = null;
  const fake = {
    draining: false,
    close(cb) { calls.push('close'); this.closeCb = cb; },
    closeIdleConnections() { calls.push('idle'); },
    closeAllConnections() { calls.push('all'); },
  };
  installGracefulShutdown(fake, {
    timeoutMs: 60, signals, log: () => {},
    exit: (code) => { exitCode = code; },
  });
  signals.emit('SIGTERM');
  assert.equal(fake.draining, true);
  assert.deepEqual(calls.slice(0, 2), ['close', 'idle']);
  assert.equal(exitCode, null, 'must wait for in-flight work first');
  await sleep(160);
  assert.ok(calls.includes('all'), 'deadline must force-close stragglers');
  assert.equal(exitCode, 0);

  // Second signal during a fresh drain: no waiting.
  const signals2 = new EventEmitter();
  let exit2 = null;
  const fake2 = { close() {}, closeIdleConnections() {}, closeAllConnections() {} };
  installGracefulShutdown(fake2, {
    timeoutMs: 60000, signals: signals2, log: () => {},
    exit: (code) => { exit2 = code; },
  });
  signals2.emit('SIGINT');
  assert.equal(exit2, null);
  signals2.emit('SIGINT');
  assert.equal(exit2, 0);
});

test('a request starting during drain gets 503, health included', async () => {
  const server = createApp({ env: { GOAT_ENV: 'staging' } });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  try {
    const { port } = server.address();
    const before = await fetch(`http://127.0.0.1:${port}/health`);
    assert.equal(before.status, 200);
    server.draining = true;
    const during = await fetch(`http://127.0.0.1:${port}/health`);
    assert.equal(during.status, 503);
    assert.equal((await during.json()).error, 'draining');
  } finally {
    server.closeAllConnections();
    server.close();
  }
});

test('compose grace covers the drain, image CMD stays exec form', () => {
  const files = {
    dockerfile: readFileSync(join(root, 'deploy/Dockerfile'), 'utf8'),
    compose: readFileSync(join(root, 'deploy/docker-compose.coolify.yml'), 'utf8'),
    dockerignore: readFileSync(join(root, '.dockerignore'), 'utf8'),
  };
  assert.equal(validateDeployConfig(files).ok, true,
    validateDeployConfig(files).problems.join('; '));
  const noGrace = { ...files, compose: files.compose.replace(/^\s+stop_grace_period:.*$/m, '') };
  assert.ok(validateDeployConfig(noGrace).problems.some((p) => p.includes('stop_grace_period')),
    'missing grace must be refused');
  const shortGrace = { ...files, compose: files.compose.replace(/stop_grace_period:\s*\S+/, 'stop_grace_period: 2s') };
  assert.ok(validateDeployConfig(shortGrace).problems.some((p) => p.includes('stop_grace_period')),
    'grace shorter than the drain must be refused');
  const shellCmd = { ...files, dockerfile: files.dockerfile.replace(
    'CMD ["node", "app/main.mjs"]', 'CMD node app/main.mjs') };
  assert.ok(validateDeployConfig(shellCmd).problems.some((p) => p.includes('exec form')),
    'shell-form CMD swallows the stop signal and must be refused');
});
