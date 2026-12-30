import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, readFileSync, statSync, writeFileSync, existsSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createApp, hashLocalPassword } from '../server.mjs';

// First-run setup: no env hash and no hash file means setup-only mode.
// Peter sets the password twice in the browser panel; only the scrypt
// hash is stored, in the state dir, mode 0600. Throwaway passwords only.
const PASSWORD = 'placeholder-test-only-setup-passphrase';

async function withServer(env, fn) {
  const server = createApp({ env });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  try { return await fn(`http://127.0.0.1:${server.address().port}`); }
  finally { server.close(); }
}
const post = (base, path, body) => fetch(base + path, {
  method: 'POST', headers: { 'content-type': 'application/json' },
  body: JSON.stringify(body),
});
const stateDir = () => mkdtempSync(join(tmpdir(), 'goat-admin-setup-'));

test('setup mode: page serves the set-password panel, CSP safe, no external assets', async () => {
  await withServer({ GOAT_ADMIN_STATE_DIR: stateDir() }, async (base) => {
    const res = await fetch(`${base}/`);
    assert.equal(res.status, 200);
    assert.match(res.headers.get('content-security-policy') || '', /default-src 'none'/);
    const html = await res.text();
    assert.match(html, /Set the admin password/);
    assert.match(html, /type="password"/);
    assert.doesNotMatch(html, /https?:\/\//);
    assert.doesNotMatch(html, /src=/);
  });
});

test('setup mode: anonymous milestones and heartbeat are 401, login refused', async () => {
  await withServer({ GOAT_ADMIN_STATE_DIR: stateDir() }, async (base) => {
    assert.equal((await fetch(`${base}/api/milestones`)).status, 401);
    assert.equal((await fetch(`${base}/api/heartbeat`)).status, 401);
    assert.equal((await fetch(`${base}/api/overview`)).status, 401);
    const login = await post(base, '/api/auth/login', { username: 'owner', password: PASSWORD });
    assert.notEqual(login.status, 200);
  });
});

test('setup rejects mismatch and short passwords, stores nothing', async () => {
  const dir = stateDir();
  await withServer({ GOAT_ADMIN_STATE_DIR: dir }, async (base) => {
    const mismatch = await post(base, '/api/auth/setup', { password: PASSWORD, confirm: `${PASSWORD}x` });
    assert.equal(mismatch.status, 422);
    const short = await post(base, '/api/auth/setup', { password: 'short', confirm: 'short' });
    assert.equal(short.status, 422);
    assert.equal(existsSync(join(dir, 'admin-password-hash')), false);
  });
});

test('setup stores only the hash at mode 0600, locks forever, login then works', async () => {
  const dir = stateDir();
  await withServer({ GOAT_ADMIN_STATE_DIR: dir }, async (base) => {
    const res = await post(base, '/api/auth/setup', { password: PASSWORD, confirm: PASSWORD });
    assert.equal(res.status, 201);
    const file = join(dir, 'admin-password-hash');
    // Windows does not map POSIX 0600 onto chmod; assert the mode
    // where the platform enforces it (Linux CI) and keep the hash
    // and no-plaintext assertions on every platform.
    if (process.platform !== 'win32') {
      assert.equal(statSync(file).mode & 0o777, 0o600);
    }
    const stored = readFileSync(file, 'utf8');
    assert.match(stored.trim(), /^scrypt\$/);
    assert.doesNotMatch(stored, new RegExp(PASSWORD));
    // Locked forever: a second setup attempt is refused.
    const again = await post(base, '/api/auth/setup', { password: 'placeholder-another-long-passphrase', confirm: 'placeholder-another-long-passphrase' });
    assert.equal(again.status, 409);
    // Login with the set password works in the same process.
    const login = await post(base, '/api/auth/login', { username: 'owner', password: PASSWORD });
    assert.equal(login.status, 200);
    const { token } = await login.json();
    const milestones = await fetch(`${base}/api/milestones`, { headers: { authorization: `Bearer ${token}` } });
    assert.equal(milestones.status, 200);
    // Anonymous stays refused after setup.
    assert.equal((await fetch(`${base}/api/milestones`)).status, 401);
    assert.equal((await fetch(`${base}/api/heartbeat`)).status, 401);
  });
});

test('restart loads the hash file when the env hash is unset', async () => {
  const dir = stateDir();
  writeFileSync(join(dir, 'admin-password-hash'), `${hashLocalPassword(PASSWORD)}\n`, { mode: 0o600 });
  await withServer({ GOAT_ADMIN_STATE_DIR: dir }, async (base) => {
    // No setup panel once a hash exists.
    const html = await (await fetch(`${base}/`)).text();
    assert.doesNotMatch(html, /Set the admin password/);
    const setup = await post(base, '/api/auth/setup', { password: 'placeholder-another-long-passphrase', confirm: 'placeholder-another-long-passphrase' });
    assert.equal(setup.status, 409);
    const login = await post(base, '/api/auth/login', { username: 'owner', password: PASSWORD });
    assert.equal(login.status, 200);
  });
});

test('setup is disabled when the env hash exists', async () => {
  const dir = stateDir();
  const env = { GOAT_ADMIN_STATE_DIR: dir, ADMIN_UI_LOCAL_PASSWORD_HASH: hashLocalPassword(PASSWORD) };
  await withServer(env, async (base) => {
    const setup = await post(base, '/api/auth/setup', { password: 'placeholder-another-long-passphrase', confirm: 'placeholder-another-long-passphrase' });
    assert.equal(setup.status, 409);
    assert.equal(existsSync(join(dir, 'admin-password-hash')), false);
  });
});

test('a malformed hash file fails closed at boot, never reopens setup', () => {
  const dir = stateDir();
  writeFileSync(join(dir, 'admin-password-hash'), 'not-a-hash\n', { mode: 0o600 });
  assert.throws(() => createApp({ env: { GOAT_ADMIN_STATE_DIR: dir } }), /malformed/);
});
