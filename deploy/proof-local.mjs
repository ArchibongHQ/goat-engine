// Fresh-boot deploy proof, no spend, no Docker needed.
// Boots the public app exactly as the container would (node
// app/public-app/server.mjs, HOST and PORT from env, state paths
// from env) on a spare port with a temp database, then proves:
// health, security headers, register, sign in, board feed, chat
// billing gate, billing 403 without legal acceptance, backup copy,
// restore into a second boot, sign in
// again on restored state. Prints one JSON line per step and
// exits non-zero on the first failure.
// Usage: node deploy/proof-local.mjs
import { spawn } from 'node:child_process';
import { copyFileSync, mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const dir = mkdtempSync(join(tmpdir(), 'defter-proof-'));
const dbPath = join(dir, 'local-db.json');
const backupPath = join(dir, 'backup.json');
const port = 18788;
const base = `http://127.0.0.1:${port}`;
const email = `proof-${Date.now()}@example.com`;
const password = 'proof-password-123';

const step = (name, ok, detail = '') => {
  console.log(JSON.stringify({ step: name, ok, detail }));
  if (!ok) process.exitCode = 1;
  return ok;
};

async function boot(db) {
  const child = spawn('node', ['app/public-app/server.mjs'], {
    cwd: root,
    env: {
      // Staging refuses local-only names, so the proof boots with a
      // clean staging shape instead of inheriting the caller shell.
      ...Object.fromEntries(Object.entries(process.env).filter(([k]) =>
        !/^(GOAT_LOCAL_WEBHOOK_SECRET|GOAT_LOCAL_CONFIRM_SECRET|GOAT_TEST_|PAYSTACK_HELPER_PATH|CHROME|CHROME_PATH|LEDGER_KEY|PROMISES_CONFIRM_SECRET|GOAT_ALLOW_SIMULATE)$/.test(k))),
      HOST: '127.0.0.1', PORT: String(port),
      GOAT_ENV: 'staging', GOAT_LOCAL_DB: db,
      GOAT_PAYMENTS_STORE_PATH: join(dir, 'payments.json'),
    },
    stdio: ['ignore', 'pipe', 'pipe'],
  });
  let err = '';
  child.stderr.on('data', (d) => { err += d; });
  for (let i = 0; i < 50; i++) {
    try {
      const r = await fetch(`${base}/health`);
      if (r.ok) return { child, health: await r.json(), headers: r.headers };
    } catch { /* not up yet */ }
    await new Promise((r) => setTimeout(r, 200));
  }
  child.kill();
  throw new Error(`boot failed: ${err.slice(0, 400)}`);
}

const call = async (path, { method = 'GET', body, token } = {}) => {
  const r = await fetch(base + path, {
    method,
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

  const before = await call('/health');
  copyFileSync(dbPath, backupPath);
  step('backup copy taken', before.json.counts.users >= 1, `users=${before.json.counts.users}`);

  child.kill();
  await new Promise((r) => setTimeout(r, 500));

  const restoredDb = join(dir, 'restored.json');
  copyFileSync(backupPath, restoredDb);
  const second = await boot(restoredDb);
  child = second.child;
  step('restore boot health', second.health.ok === true
    && second.health.counts.users === before.json.counts.users,
    `users=${second.health.counts.users}`);

  const relogin = await call('/api/auth/login', { method: 'POST', body: { email, password } });
  step('sign in on restored state', relogin.status === 200, `status=${relogin.status}`);
} finally {
  if (child) child.kill();
  rmSync(dir, { recursive: true, force: true });
}
console.log(JSON.stringify({ done: true, exitCode: process.exitCode || 0 }));
