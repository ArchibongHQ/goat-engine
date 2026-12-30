// Neon settings route: fake database only, no network, no secret.
// Identity comes from the verified session. The Clerk subject maps
// to users.clerk_id through a service provision, then settings read
// and write run as the user role with the Neon uuid as context.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { generateKeyPairSync, sign } from 'node:crypto';
import { createApp } from '../server.mjs';
import { createMainApp } from '../../main.mjs';
import { LEGAL_VERSION } from '../local-services.mjs';
import { DEFAULT_SETTINGS } from '../dashboard.mjs';

const SERVICE_UUID = '33333333-3333-4333-8333-333333333333';
const USER_UUID = '11111111-1111-4111-8111-111111111111';
const { publicKey, privateKey } = generateKeyPairSync('rsa', { modulusLength: 2048 });
const jwk = { ...publicKey.export({ format: 'jwk' }), kid: 'kid-1', alg: 'RS256', use: 'sig' };
const b64 = (o) => Buffer.from(JSON.stringify(o)).toString('base64url');
const consent = { ageDeclared18: true, legalVersion: LEGAL_VERSION };

function clerkToken(sub = 'user_clerk_1') {
  const h = b64({ alg: 'RS256', kid: 'kid-1', typ: 'JWT' });
  const p = b64({ sub, sid: 'sess_1', iss: 'https://clerk.example.com',
    iat: Math.floor(Date.now() / 1000) - 60, nbf: Math.floor(Date.now() / 1000) - 60,
    exp: Math.floor(Date.now() / 1000) + 600, azp: 'http://localhost:3000',
    fva: [1, -1], publicMetadata: {} });
  return `${h}.${p}.${sign('sha256', Buffer.from(`${h}.${p}`), privateKey).toString('base64url')}`;
}

// Fake Neon client with the real batch shape: caller rows sit at
// results[4]. Service provision returns the uuid, user update and
// select echo the stored row. Records every call.
function fakeDatabase(calls, { failAt = null, absent = false, placeholder = false } = {}) {
  let stored = { display_name: 'Seed One', settings: { notifications: false } };
  return {
    async neonRlsQuery({ userId, role, statements }) {
      const { sql, params } = statements[0];
      calls.push({ userId, role, sql, params });
      if (placeholder) return { ok: true, mode: 'local-placeholder', rows: [] };
      if (failAt === role) return { ok: false, mode: 'vendor-error', rows: [] };
      let rows;
      if (role === 'service' && sql.startsWith('INSERT')) rows = [{ id: USER_UUID }];
      else if (role === 'service') rows = absent ? [] : [{ id: USER_UUID }];
      else if (sql.startsWith('UPDATE')) {
        stored = { display_name: params[1] ?? stored.display_name,
          settings: { ...stored.settings, ...JSON.parse(params[2]) } };
        rows = [stored];
      } else rows = [stored];
      return { ok: true, mode: 'vendor', rows,
        results: [{}, {}, {}, {}, { rows }, {}] };
    },
    async neonQuery() { throw new Error('route must use the RLS batch'); },
  };
}

async function withServer(opts, fn) {
  const server = createApp({ now: () => new Date('2026-12-19T06:00:00Z'),
    env: { CLERK_ISSUER_URL: 'https://clerk.example.com',
      CLERK_AUTHORIZED_PARTIES: 'http://localhost:3000' },
    fetchImpl: async () => ({ ok: true, json: async () => ({ keys: [jwk] }) }),
    ...opts });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  const base = `http://127.0.0.1:${server.address().port}`;
  const call = async (path, { method = 'GET', body, token } = {}) => {
    const r = await fetch(base + path, { method,
      headers: { 'content-type': 'application/json',
        ...(token ? { authorization: `Bearer ${token}` } : {}) },
      body: body === undefined ? undefined : JSON.stringify(body) });
    return { status: r.status, body: await r.json().catch(() => ({})) };
  };
  try { await fn(call, server); } finally { server.close(); }
}
const clerkSession = async (call) => {
  const r = await call('/api/auth/clerk-session',
    { method: 'POST', token: clerkToken(), body: consent });
  assert.equal(r.status, 201, JSON.stringify(r.body));
  assert.equal(JSON.stringify(r.body).includes('user_clerk_1'), false,
    'clerk subject never serialised');
  return r.body.token;
};
const neonOpts = (calls, fakeOpts) => ({
  database: fakeDatabase(calls, fakeOpts), serviceUserId: SERVICE_UUID });

test('settings POST writes through service provision then user role', async () => {
  const calls = [];
  await withServer(neonOpts(calls), async (call) => {
    const token = await clerkSession(call);
    const r = await call('/api/dashboard/settings', { method: 'POST', token,
      body: { displayName: 'Adaeze', notifications: false } });
    assert.equal(r.status, 200, JSON.stringify(r.body));
    assert.equal(r.body.ok, true);
    assert.equal(r.body.displayName, 'Adaeze');
    assert.equal(r.body.settings.notifications, false);
    assert.equal(r.body.settings.language, DEFAULT_SETTINGS.language);
    assert.equal(calls.length, 2);
    assert.equal(calls[0].role, 'service');
    assert.equal(calls[0].userId, SERVICE_UUID);
    assert.deepEqual(calls[0].params, ['user_clerk_1']);
    assert.match(calls[0].sql, /^INSERT INTO users \(clerk_id\)/);
    assert.equal(calls[1].role, 'user');
    assert.equal(calls[1].userId, USER_UUID);
    assert.equal(calls[1].params[0], USER_UUID);
    assert.equal(calls[1].params[1], 'Adaeze');
    assert.deepEqual(JSON.parse(calls[1].params[2]), { notifications: false });
    for (const c of calls) {
      assert.equal(c.sql.includes('Adaeze'), false, 'input never in SQL text');
      assert.equal(c.sql.includes('user_clerk_1'), false);
    }
  });
});

test('settings POST refuses body userId before any database call', async () => {
  const calls = [];
  await withServer(neonOpts(calls), async (call) => {
    const token = await clerkSession(call);
    const r = await call('/api/dashboard/settings', { method: 'POST', token,
      body: { userId: 'usr_other', displayName: 'Pwned' } });
    assert.equal(r.status, 422);
    assert.equal(calls.length, 0);
  });
});

test('settings POST database failure is 503 and saves nothing local', async () => {
  for (const failAt of ['service', 'user']) {
    const calls = [];
    await withServer(neonOpts(calls, { failAt }), async (call) => {
      const token = await clerkSession(call);
      const r = await call('/api/dashboard/settings', { method: 'POST', token,
        body: { displayName: 'Should Not Save', notifications: false } });
      assert.equal(r.status, 503, failAt);
      assert.deepEqual(r.body, { ok: false, reason: 'database_unavailable' });
      const dash = await call('/api/dashboard', { token });
      // Reads follow Neon writes: Neon down means dashboard 503,
      // never stale local settings presented as current.
      assert.equal(dash.status, 503, failAt);
    });
  }
  const calls = [];
  await withServer(neonOpts(calls, { placeholder: true }), async (call) => {
    const token = await clerkSession(call);
    const r = await call('/api/dashboard/settings', { method: 'POST', token,
      body: { notifications: false } });
    assert.equal(r.status, 503);
    assert.equal(r.body.reason, 'database_unavailable');
  });
});

test('settings for local password user with database use local record scoped to user', async () => {
  const calls = [];
  await withServer(neonOpts(calls), async (call) => {
    const reg = await call('/api/auth/register', { method: 'POST',
      body: { email: 'local@example.com', password: 'password123', ...consent } });
    assert.equal(reg.status, 201);
    const r = await call('/api/dashboard/settings', { method: 'POST',
      token: reg.body.token, body: { displayName: 'Local Name', notifications: false } });
    assert.equal(r.status, 200);
    assert.equal(r.body.displayName, 'Local Name');
    assert.equal(r.body.settings.notifications, false);
    assert.equal(calls.length, 0, 'local identity makes no Neon call');
    const g = await call('/api/dashboard/settings', { token: reg.body.token });
    assert.equal(g.status, 200);
    assert.equal(g.body.displayName, 'Local Name');
    assert.equal(g.body.settings.notifications, false);
    assert.equal(calls.length, 0);
    // A second local user sees only their own record.
    const reg2 = await call('/api/auth/register', { method: 'POST',
      body: { email: 'local2@example.com', password: 'password123', ...consent } });
    assert.equal(reg2.status, 201);
    const g2 = await call('/api/dashboard/settings', { token: reg2.body.token });
    assert.equal(g2.status, 200);
    assert.notEqual(g2.body.displayName, 'Local Name');
    assert.equal(calls.length, 0);
  });
});

test('settings without database keeps the local path', async () => {
  await withServer({}, async (call) => {
    const token = await clerkSession(call);
    const r = await call('/api/dashboard/settings', { method: 'POST', token,
      body: { displayName: 'Local Name', notifications: false } });
    assert.equal(r.status, 200);
    assert.equal(r.body.displayName, 'Local Name');
    const g = await call('/api/dashboard/settings', { token });
    assert.equal(g.status, 200);
    assert.equal(g.body.displayName, 'Local Name');
    assert.equal(g.body.settings.notifications, false);
  });
});

test('settings GET absent row gives defaults with no write, present row reads as user', async () => {
  const absentCalls = [];
  await withServer(neonOpts(absentCalls, { absent: true }), async (call) => {
    const token = await clerkSession(call);
    const r = await call('/api/dashboard/settings', { token });
    assert.equal(r.status, 200);
    assert.equal(r.body.displayName, '');
    assert.deepEqual(r.body.settings, { ...DEFAULT_SETTINGS });
    assert.equal(absentCalls.length, 1);
    assert.equal(absentCalls[0].role, 'service');
    assert.match(absentCalls[0].sql, /^SELECT id FROM users/);
  });
  const calls = [];
  await withServer(neonOpts(calls), async (call) => {
    const token = await clerkSession(call);
    const r = await call('/api/dashboard/settings', { token });
    assert.equal(r.status, 200);
    assert.equal(r.body.displayName, 'Seed One');
    assert.equal(r.body.settings.notifications, false);
    assert.equal(r.body.settings.language, 'en');
    assert.deepEqual(calls.map((c) => c.role), ['service', 'user']);
    assert.equal(calls[1].userId, USER_UUID);
    assert.match(calls[1].sql, /^SELECT display_name, settings FROM users/);
  });
});

test('boot guard: production DATABASE_URL without service uuid fails by name', () => {
  const base = { NODE_ENV: 'production',
    DATABASE_URL: 'postgres://app@example.invalid/db?sslmode=require' };
  assert.throws(() => createMainApp({ env: { ...base } }),
    /GOAT_SERVICE_USER_ID/);
  assert.throws(() => createMainApp({ env: { ...base, GOAT_SERVICE_USER_ID: 'usr_x' } }),
    /GOAT_SERVICE_USER_ID/);
  // Valid uuid passes this guard; the wider production env gate is
  // what refuses next, and it must not blame the service uuid.
  assert.throws(
    () => createMainApp({ env: { ...base, GOAT_SERVICE_USER_ID: SERVICE_UUID } }),
    (e) => !/GOAT_SERVICE_USER_ID/.test(e.message));
  const server = createMainApp({ env: { DATABASE_URL: base.DATABASE_URL,
    GOAT_SERVICE_USER_ID: SERVICE_UUID,
    GOAT_STORAGE_MODE: 'local-development' } });
  server.close();
});
