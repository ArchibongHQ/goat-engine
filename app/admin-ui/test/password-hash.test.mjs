import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { createApp, hashLocalPassword } from '../server.mjs';

// Peter-held credential route: the server holds only a scrypt hash, the
// plaintext password is typed by Peter into the restart script and is
// never stored. These tests use a throwaway test password only.
const PASSWORD = 'placeholder-test-only-passphrase';
let server; let base;
before(async () => {
  server = createApp({ env: { ADMIN_UI_LOCAL_PASSWORD_HASH: hashLocalPassword(PASSWORD) } });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  base = `http://127.0.0.1:${server.address().port}`;
});
after(() => server.close());

async function login(password) {
  const res = await fetch(`${base}/api/auth/login`, {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ username: 'owner', password }),
  });
  return { status: res.status, body: await res.json().catch(() => ({})) };
}

test('hash-only boot: correct password logs in, milestones open', async () => {
  const r = await login(PASSWORD);
  assert.equal(r.status, 200);
  const res = await fetch(`${base}/api/milestones`, {
    headers: { authorization: `Bearer ${r.body.token}` },
  });
  assert.equal(res.status, 200);
});

test('hash-only boot: wrong password and anonymous are refused', async () => {
  assert.equal((await login('wrong-passphrase')).status, 401);
  const res = await fetch(`${base}/api/milestones`);
  assert.equal(res.status, 401);
});

test('step-up accepts the same password under hash-only boot', async () => {
  const r = await login(PASSWORD);
  const res = await fetch(`${base}/api/auth/step-up`, {
    method: 'POST',
    headers: { 'content-type': 'application/json', authorization: `Bearer ${r.body.token}` },
    body: JSON.stringify({ password: PASSWORD }),
  });
  assert.equal(res.status, 200);
});

test('malformed hash fails closed at boot', () => {
  assert.throws(
    () => createApp({ env: { ADMIN_UI_LOCAL_PASSWORD_HASH: 'not-a-hash' } }),
    /malformed/,
  );
});

test('hash and plaintext together fail closed at boot', () => {
  assert.throws(
    () => createApp({
      env: {
        ADMIN_UI_LOCAL_PASSWORD_HASH: hashLocalPassword(PASSWORD),
        ADMIN_UI_LOCAL_PASSWORD: PASSWORD,
      },
    }),
    /only one/,
  );
});

test('no credential at all boots setup-only, never open', async () => {
  const { mkdtempSync } = await import('node:fs');
  const { tmpdir } = await import('node:os');
  const { join } = await import('node:path');
  const dir = mkdtempSync(join(tmpdir(), 'goat-admin-setup-'));
  const s = createApp({ env: { GOAT_ADMIN_STATE_DIR: dir } });
  await new Promise((r) => s.listen(0, '127.0.0.1', r));
  try {
    const base = `http://127.0.0.1:${s.address().port}`;
    assert.equal((await fetch(`${base}/api/milestones`)).status, 401);
    assert.match(await (await fetch(`${base}/`)).text(), /Set the admin password/);
  } finally { s.close(); }
});

test('absurd scrypt parameters fail closed at boot, not at first login', () => {
  const salt = Buffer.alloc(16, 1).toString('base64');
  const hash = Buffer.alloc(32, 2).toString('base64');
  for (const params of ['1099511627776$8$1', '16383$8$1', '16384$999$1', '16384$8$999']) {
    assert.throws(
      () => createApp({ env: { ADMIN_UI_LOCAL_PASSWORD_HASH: `scrypt$${params}$${salt}$${hash}` } }),
      /malformed/,
      params,
    );
  }
});

test('pbkdf2 hash import: browser-made hash boots, login works, setup locked', async () => {
  const { pbkdf2Sync, randomBytes } = await import('node:crypto');
  const { mkdtempSync, writeFileSync } = await import('node:fs');
  const { tmpdir } = await import('node:os');
  const { join } = await import('node:path');
  const salt = randomBytes(16);
  const hash = pbkdf2Sync(PASSWORD, salt, 600000, 32, 'sha256');
  const line = ['pbkdf2', 600000, salt.toString('base64'), hash.toString('base64')].join('$');
  const dir = mkdtempSync(join(tmpdir(), 'goat-admin-pbkdf2-'));
  writeFileSync(join(dir, 'admin-password-hash'), line + '\n', { mode: 0o600 });
  const s = createApp({ env: { GOAT_ADMIN_STATE_DIR: dir } });
  await new Promise((r) => s.listen(0, '127.0.0.1', r));
  try {
    const base = `http://127.0.0.1:${s.address().port}`;
    assert.equal((await fetch(`${base}/api/milestones`)).status, 401);
    const setup = await fetch(`${base}/api/auth/setup`, {
      method: 'POST', headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ password: 'placeholder-another-long-passphrase', confirm: 'placeholder-another-long-passphrase' }),
    });
    assert.equal(setup.status, 409);
    const ok = await fetch(`${base}/api/auth/login`, {
      method: 'POST', headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ username: 'owner', password: PASSWORD }),
    });
    assert.equal(ok.status, 200);
    const bad = await fetch(`${base}/api/auth/login`, {
      method: 'POST', headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ username: 'owner',
        password: 'fake-wrong-passphrase' }),
    });
    assert.equal(bad.status, 401);
  } finally { s.close(); }
});

test('weak or absurd pbkdf2 parameters fail closed at boot', () => {
  const salt = Buffer.alloc(16, 1).toString('base64');
  const hash = Buffer.alloc(32, 2).toString('base64');
  for (const iters of ['1', '99999', '999999999', 'abc']) {
    assert.throws(
      () => createApp({ env: { ADMIN_UI_LOCAL_PASSWORD_HASH: `pbkdf2$${iters}$${salt}$${hash}` } }),
      /malformed/,
      iters,
    );
  }
});
