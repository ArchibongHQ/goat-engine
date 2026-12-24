// Fresh-boot deploy proof, no spend, no Docker needed.
// Boots the public app exactly as the container would (node
// app/main.mjs, HOST and PORT from env, state paths
// from env) on a spare port with a temp database, then proves:
// health, security headers, register, sign in, board feed, chat
// billing gate, billing 403 without legal acceptance, backup copy
// of both state files with checksums, restore into a second boot
// on fresh paths, sign in again on restored state, a corrupt copy
// refused at boot, then rollback to the previous good copy.
// Prints one JSON line per step and
// exits non-zero on the first failure.
// Usage: node deploy/proof-local.mjs
import { spawn } from 'node:child_process';
import { createServer } from 'node:net';
import { copyFileSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { createHash, randomBytes } from 'node:crypto';
import { tmpdir } from 'node:os';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const dir = mkdtempSync(join(tmpdir(), 'defter-proof-'));
const dbPath = join(dir, 'local-db.json');
const paymentsPath = join(dir, 'payments.json');
const backupDb = join(dir, 'backup-db.json');
const backupPayments = join(dir, 'backup-payments.json');
const sha256 = (path) => createHash('sha256').update(readFileSync(path)).digest('hex');
// A fixed port lets a stranger already listening there answer the
// health poll while the proof child dies on EADDRINUSE, and the
// proof then registers and checks out against the stranger. Take a
// free port per run instead, and still refuse a dead child below.
const port = await new Promise((resolve, reject) => {
  const probe = createServer();
  probe.once('error', reject);
  probe.listen(0, '127.0.0.1', () => {
    const free = probe.address().port;
    probe.close(() => resolve(free));
  });
});
const base = `http://127.0.0.1:${port}`;
const email = `proof-${Date.now()}@example.com`;
const password = randomBytes(18).toString('base64url') + 'Aa1';

// Allowlist, never denylist: the caller shell may hold live vendor
// keys, the live-vendor flag, a production mode or real board and
// runs paths. None of that may reach a proof boot. PATH only, plus
// the mode shape and temp state paths the proof itself sets. Staging
// proves placeholder auth refusal, W0-05. Local proves the register,
// backup and restore flow that placeholder auth may only serve locally.
const proofEnv = (db, payments, mode = 'local') => ({
  PATH: process.env.PATH,
  // Temp space only, never a credential or a mode: a full
  // system temp must not fail a proof boot.
  ...(process.env.TMPDIR ? { TMPDIR: process.env.TMPDIR } : {}),
  HOST: '127.0.0.1', PORT: String(port),
  GOAT_ENV: mode, GOAT_LOCAL_DB: db,
  GOAT_PAYMENTS_STORE_PATH: payments,
  GOAT_BOARD_DIR: join(dir, 'board'),
  GOAT_RUNS_DIR: join(dir, 'runs'),
});

const step = (name, ok, detail = '') => {
  console.log(JSON.stringify({ step: name, ok, detail }));
  if (!ok) throw new Error(`proof step failed: ${name}`);
  return ok;
};

async function boot(db, payments = paymentsPath, mode = 'local') {
  const child = spawn('node', ['app/main.mjs'], {
    cwd: root,
    env: proofEnv(db, payments, mode),
    stdio: ['ignore', 'pipe', 'pipe'],
  });
  let err = '';
  let exited = null;
  child.stderr.on('data', (d) => { err += d; });
  child.on('exit', (code) => { exited = code; });
  // About 30 seconds of polling. On a loaded box a cold node
  // boot can pass 10 seconds, and a short poll then reports a
  // healthy child as a boot failure with empty stderr.
  for (let i = 0; i < 150; i++) {
    if (exited !== null) break;
    try {
      const r = await fetch(`${base}/health`, { signal: AbortSignal.timeout(1000) });
      if (r.ok) {
        const health = await r.json();
        // Health from a process that is not our child proves
        // nothing. Give a dying child a beat to report its exit,
        // then require it alive and in the requested mode.
        await new Promise((res) => setTimeout(res, 250));
        if (exited === null && health.envMode === mode) {
          return { child, health, headers: r.headers };
        }
        break;
      }
    } catch { /* not up yet */ }
    await new Promise((r) => setTimeout(r, 200));
  }
  child.kill();
  throw new Error(`boot failed: exit=${exited} ${err.slice(0, 400)}`);
}

// A corrupt restored copy must exit, never serve an empty database.
async function bootRefused(db, payments) {
  const child = spawn('node', ['app/main.mjs'], {
    cwd: root,
    env: proofEnv(db, payments),
    stdio: ['ignore', 'pipe', 'pipe'],
  });
  let err = '';
  child.stderr.on('data', (d) => { err += d; });
  const code = await Promise.race([
    new Promise((r) => child.on('exit', r)),
    // 20 seconds: under load the child may not even reach the
    // corrupt check inside 5 seconds, which read as still
    // running and failed a refusal that was on its way.
    new Promise((r) => setTimeout(() => { child.kill(); r('still-running'); }, 20000)),
  ]);
  return { code, err };
}

// A redeploy stop is SIGTERM. The app must drain and exit 0 well
// inside the compose grace, never hang to a hard kill.
async function stopGracefully(child) {
  const exited = new Promise((r) => child.on('exit', (code, signal) => r({ code, signal })));
  const started = Date.now();
  child.kill('SIGTERM');
  const result = await Promise.race([
    exited,
    new Promise((r) => setTimeout(() => { child.kill('SIGKILL'); r({ code: 'timeout', signal: null }); }, 10000)),
  ]);
  return { ...result, ms: Date.now() - started };
}

const call = async (path, { method = 'GET', body, token } = {}) => {
  const r = await fetch(base + path, {
    method,
    // A hung app must fail the proof, not hang it.
    signal: AbortSignal.timeout(10000),
    headers: {
      'content-type': 'application/json',
      ...(token ? { authorization: `Bearer ${token}` } : {}),
    },
    ...(body ? { body: JSON.stringify(body) } : {}),
  });
  return { status: r.status, headers: r.headers, json: await r.json().catch(() => ({})) };
};

let child;
try {
  const staging = await boot(dbPath, paymentsPath, 'staging');
  child = staging.child;
  const stagingReg = await call('/api/auth/register', {
    method: 'POST',
    body: { email, password, ageDeclared18: true, legalVersion: '2026-12-draft' },
  });
  step('staging placeholder register refused', staging.health.envMode === 'staging'
    && stagingReg.status === 403, `status=${stagingReg.status}`);
  const stagingStop = await stopGracefully(child);
  step('graceful stop after staging refusal', stagingStop.code === 0,
    `exit=${stagingStop.code} ms=${stagingStop.ms}`);
  child = null;
  const first = await boot(dbPath);
  child = first.child;
  step('fresh boot health', first.health.ok === true, `mode=${first.health.mode} db=${first.health.database}`);
  step('security headers', first.headers.get('x-content-type-options') === 'nosniff'
    && first.headers.get('x-frame-options') === 'DENY'
    && !first.headers.get('strict-transport-security'),
    'nosniff and DENY present, HSTS absent outside production');

  const reg = await call('/api/auth/register', {
    method: 'POST',
    body: { email, password, ageDeclared18: true, legalVersion: '2026-12-draft' },
  });
  step('register', reg.status === 201 && Boolean(reg.json.token), `status=${reg.status}`);

  const login = await call('/api/auth/login', { method: 'POST', body: { email, password } });
  step('sign in', login.status === 200 && Boolean(login.json.token), `status=${login.status}`);
  const token = login.json.token;

  const board = await call('/api/board', { token });
  step('board feed', board.status === 200 && 'status' in board.json,
    `board=${board.json.status} date=${board.json.date || 'none'}`);

  const anonChat = await call('/api/chat', { method: 'POST', body: { message: 'hello' } });
  step('chat gate refuses anonymous', anonChat.status === 401, `status=${anonChat.status}`);

  const chat = await call('/api/chat', {
    method: 'POST', token, body: { message: 'What is on today board?' },
  });
  step('chat billing gate answers signed-in user', [200, 422].includes(chat.status),
    `status=${chat.status} note=${String(chat.json.note || chat.json.reason || '').slice(0, 80)}`);

  const noLegal = await call('/api/auth/register', {
    method: 'POST',
    body: { email: `proof-nolegal-${Date.now()}@example.com`, password, ageDeclared18: true },
  });
  const billing403 = await call('/api/billing/checkout', {
    method: 'POST', token: noLegal.json.token,
    body: { tier: 'odogwu', days: 1, provider: 'paystack' },
  });
  step('billing checkout refuses without legal acceptance', billing403.status === 403
    && billing403.json.error === 'legal_acceptance_required',
    `status=${billing403.status} error=${billing403.json.error}`);

  // A legal checkout writes the payments store, so the backup set
  // holds both state files the volume carries, not just the db.
  const checkout = await call('/api/billing/checkout', {
    method: 'POST', token,
    body: { tier: 'odogwu', days: 1, provider: 'paystack' },
  });
  step('billing checkout writes payments store', checkout.status === 201,
    `status=${checkout.status}`);

  const before = await call('/health');
  copyFileSync(dbPath, backupDb);
  copyFileSync(paymentsPath, backupPayments);
  const sums = { db: sha256(backupDb), payments: sha256(backupPayments) };
  step('backup copy taken, both state files', before.json.counts.users >= 1
    && sums.db === sha256(dbPath) && sums.payments === sha256(paymentsPath),
    `users=${before.json.counts.users} db=${sums.db.slice(0, 12)} payments=${sums.payments.slice(0, 12)}`);

  const stop1 = await stopGracefully(child);
  step('graceful stop before restore', stop1.code === 0 && stop1.signal === null,
    `exit=${stop1.code} ms=${stop1.ms}`);

  // Restore onto fresh paths. Reusing the live payments path would
  // prove nothing about the payments half of the backup.
  const restoredDb = join(dir, 'restored-db.json');
  const restoredPayments = join(dir, 'restored-payments.json');
  copyFileSync(backupDb, restoredDb);
  copyFileSync(backupPayments, restoredPayments);
  const second = await boot(restoredDb, restoredPayments);
  child = second.child;
  step('restore boot health', second.health.ok === true
    && second.health.envMode === 'local'
    && second.health.counts.users === before.json.counts.users
    && sha256(restoredDb) === sums.db,
    `users=${second.health.counts.users} envMode=${second.health.envMode}`);

  const relogin = await call('/api/auth/login', { method: 'POST', body: { email, password } });
  step('sign in on restored state', relogin.status === 200, `status=${relogin.status}`);

  const stop2 = await stopGracefully(child);
  step('graceful stop before rollback drill', stop2.code === 0 && stop2.signal === null,
    `exit=${stop2.code} ms=${stop2.ms}`);

  // Rollback drill: a torn copy is refused at boot and left as
  // evidence, then the previous good copy serves again.
  const corruptDb = join(dir, 'corrupt-db.json');
  writeFileSync(corruptDb, readFileSync(backupDb, 'utf8').slice(0, 40));
  const refused = await bootRefused(corruptDb, restoredPayments);
  step('corrupt copy refused at boot', refused.code !== 0 && refused.code !== 'still-running'
    && refused.err.includes('local_db_corrupt')
    && readFileSync(corruptDb, 'utf8').length === 40,
    `exit=${refused.code}`);
  const third = await boot(restoredDb, restoredPayments);
  child = third.child;
  step('rollback to previous good copy', third.health.ok === true
    && third.health.counts.users === before.json.counts.users,
    `users=${third.health.counts.users}`);
  const stop3 = await stopGracefully(child);
  step('graceful stop after rollback', stop3.code === 0 && stop3.signal === null,
    `exit=${stop3.code} ms=${stop3.ms}`);
  child = null;
} catch (e) {
  process.exitCode = 1;
  console.log(JSON.stringify({ step: 'proof aborted', ok: false, detail: String(e?.message || e) }));
} finally {
  if (child) child.kill();
  rmSync(dir, { recursive: true, force: true });
}
console.log(JSON.stringify({ done: !process.exitCode, exitCode: process.exitCode || 0 }));
