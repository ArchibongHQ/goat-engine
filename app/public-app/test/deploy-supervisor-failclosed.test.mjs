// The localhost supervisor must fail closed: a hostile caller shell
// must not expose the app past loopback, switch it to production or
// live vendors, or set it crash-looping on a bad or taken port.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { createServer } from 'node:net';
import { mkdtempSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = join(dirname(fileURLToPath(import.meta.url)), '..', '..', '..');

function freePort() {
  return new Promise((resolve, reject) => {
    const s = createServer();
    s.once('error', reject);
    s.listen(0, '127.0.0.1', () => {
      const { port } = s.address();
      s.close(() => resolve(port));
    });
  });
}

async function baseEnv(extra = {}) {
  const dir = mkdtempSync(join(tmpdir(), 'supervisor-test-'));
  return {
    PATH: process.env.PATH,
    HOME: process.env.HOME,
    PORT: String(await freePort()),
    ADMIN_PORT: String(await freePort()),
    GOAT_LOCAL_DB: join(dir, 'local-db.json'),
    GOAT_PAYMENTS_STORE_PATH: join(dir, 'payments.json'),
    ...extra,
  };
}

// Run the supervisor; resolve on exit, or after `until` matches output.
function runSupervisor(env, until = null, timeoutMs = 15000) {
  return new Promise((resolve) => {
    const child = spawn('bash', ['scripts/localhost-supervisor.sh'], {
      cwd: root, env, detached: true, stdio: ['ignore', 'pipe', 'pipe'],
    });
    let out = '';
    const done = (code) => {
      clearTimeout(timer);
      try { process.kill(-child.pid, 'SIGKILL'); } catch { /* already gone */ }
      resolve({ code, out });
    };
    const timer = setTimeout(() => done(null), timeoutMs);
    const onData = (d) => {
      out += d;
      if (until && out.includes(until)) done('matched');
      if (!until && out.includes('app start')) done('started');
    };
    child.stdout.on('data', onData);
    child.stderr.on('data', onData);
    child.on('exit', (code) => done(code));
  });
}

test('supervisor refuses bad ports and production or live-vendor env', async () => {
  const cases = [
    [{ PORT: 'abc' }, 'PORT'],
    [{ PORT: '80' }, 'PORT'],
    [{ PORT: '70000' }, 'PORT'],
    [{ ADMIN_PORT: '12x' }, 'ADMIN_PORT'],
    [{ GOAT_ENV: 'production' }, 'GOAT_ENV'],
    [{ NODE_ENV: ' Prod ' }, 'NODE_ENV'],
    [{ APP_ENV: 'production' }, 'APP_ENV'],
    [{ GOAT_ALLOW_LIVE_VENDORS: 'true' }, 'GOAT_ALLOW_LIVE_VENDORS'],
  ];
  for (const [extra, name] of cases) {
    const r = await runSupervisor(await baseEnv(extra));
    assert.equal(r.code, 2, `${name}=${extra[name]} should refuse, got ${r.code}:\n${r.out}`);
    assert.ok(r.out.includes(name), `refusal names ${name}:\n${r.out}`);
    assert.ok(!r.out.includes('app start'), `app never started for ${name}:\n${r.out}`);
  }
  const env = await baseEnv();
  env.ADMIN_PORT = env.PORT;
  const same = await runSupervisor(env);
  assert.equal(same.code, 2, `same app and admin port should refuse:\n${same.out}`);
  assert.ok(!same.out.includes('app start'), 'app never started on a shared port');
});

test('supervisor refuses when the app port is already taken', async () => {
  const stranger = createServer((socket) => socket.end());
  await new Promise((resolve, reject) => {
    stranger.once('error', reject);
    stranger.listen(0, '127.0.0.1', resolve);
  });
  try {
    const env = await baseEnv({ PORT: String(stranger.address().port) });
    const r = await runSupervisor(env);
    assert.equal(r.code, 2, `taken port should refuse, got ${r.code}:\n${r.out}`);
    assert.ok(r.out.includes('already'), `refusal says the port is taken:\n${r.out}`);
  } finally {
    stranger.close();
  }
});

test('supervisor pins loopback whatever HOST the caller set', async () => {
  const env = await baseEnv({ HOST: '0.0.0.0' });
  const r = await runSupervisor(env, 'GOAT AI public app');
  assert.equal(r.code, 'matched', `app should start:\n${r.out}`);
  assert.ok(
    r.out.includes(`GOAT AI public app http://127.0.0.1:${env.PORT}`),
    `app binds loopback only:\n${r.out}`,
  );
  assert.ok(!r.out.includes('0.0.0.0'), `no public bind in log:\n${r.out}`);
});
