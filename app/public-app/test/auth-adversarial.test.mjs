// Reviewer pass, written against the implementation as an attacker:
// cross-user access, role escalation, replay, enumeration, gate bypass.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.mjs';
import { principalFromClaims } from '../../auth/src/index.js';
import { LEGAL_VERSION } from '../local-services.mjs';

async function withServer(fn) {
  let clock = new Date('2026-12-16T12:00:00Z').getTime();
  const server = createApp({ now: () => new Date(clock), env: {} });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  const base = `http://127.0.0.1:${server.address().port}`;
  const call = async (path, { method = 'GET', body, token } = {}) => {
    const r = await fetch(base + path, { method,
      headers: { 'content-type': 'application/json', ...(token ? { authorization: `Bearer ${token}` } : {}) },
      body: body === undefined ? undefined : JSON.stringify(body) });
    return { status: r.status, body: await r.json().catch(() => ({})) };
  };
  try { await fn(call, (ms) => { clock += ms; }); } finally { server.close(); }
}
const reg = (call, email) => call('/api/auth/register', { method: 'POST',
  body: { email, password: 'password123', ageDeclared18: true, legalVersion: LEGAL_VERSION } });

test('claims: generic metadata never grants role or tier', () => {
  const p = principalFromClaims({ sub: 'u', metadata: { role: 'admin', tier: 'odogwu' } });
  assert.deepEqual(p.roles, []); assert.equal(p.tier, null);
});

test('enumeration: unknown email and wrong password look identical', async () => {
  await withServer(async (call) => {
    await reg(call, 'real@example.com');
    const unknown = await call('/api/auth/login', { method: 'POST', body: { email: 'ghost@example.com', password: 'password123' } });
    const wrong = await call('/api/auth/login', { method: 'POST', body: { email: 'real@example.com', password: 'wrong-password' } });
    assert.equal(unknown.status, wrong.status);
    assert.equal(unknown.body.reason, wrong.body.reason);
  });
});

test('cross-user: B cannot read, change or delete A through any dashboard route', async () => {
  await withServer(async (call) => {
    const a = (await reg(call, 'victim@example.com')).body;
    const b = (await reg(call, 'attacker@example.com')).body;
    await call('/api/dashboard/settings', { method: 'POST', token: a.token, body: { displayName: 'Victim' } });
    const expB = await call('/api/dashboard/export', { token: b.token });
    assert.ok(!JSON.stringify(expB.body).includes('victim@example.com'));
    assert.ok(!JSON.stringify(expB.body).includes(a.user.id));
    // Body-supplied userId is ignored; identity comes from the session.
    await call('/api/dashboard/settings', { method: 'POST', token: b.token, body: { userId: a.user.id, displayName: 'Pwned' } });
    const dashA = await call('/api/dashboard', { token: a.token });
    assert.equal(dashA.body.profile.displayName, 'Victim');
    const delB = await call('/api/dashboard/account', { method: 'DELETE', token: b.token });
    assert.equal(delB.body.deleted, true);
    assert.equal((await call('/api/auth/me', { token: a.token })).status, 200);
  });
});

test('expired and forged sessions rejected everywhere', async () => {
  await withServer(async (call, advance) => {
    const a = (await reg(call, 'exp@example.com')).body;
    assert.equal((await call('/api/dashboard', { token: 'forged-token-value' })).status, 401);
    advance(13 * 3600_000);
    assert.equal((await call('/api/dashboard', { token: a.token })).status, 401);
    assert.equal((await call('/api/auth/me', { token: a.token })).status, 401);
    assert.equal((await call('/api/dashboard/export', { token: a.token })).status, 401);
  });
});

test('legal gate cannot be bypassed through settings or profile routes', async () => {
  await withServer(async (call) => {
    // No legalVersion: this user has not accepted the current legal
    // text, so every gated route must refuse. Test-change-reason: a
    // blanket edit added the current version here, which accepted the
    // terms and defeated the setup. Assertions are unchanged, plus
    // both checkout routes, since no pay without acceptance.
    const r = await call('/api/auth/register', { method: 'POST',
      body: { email: 'gate@example.com', password: 'password123', ageDeclared18: true } });
    const token = r.body.token;
    assert.equal(r.body.user.legalAccepted, false);
    assert.equal((await call('/api/dashboard/settings', { method: 'POST', token, body: { notifications: false } })).status, 403);
    assert.equal((await call('/api/dashboard', { token })).status, 403);
    assert.equal((await call('/api/payments/checkout', { method: 'POST', token, body: { tier: 'jjc', days: 1 } })).status, 403);
    assert.equal((await call('/api/billing/checkout', { method: 'POST', token, body: { tier: 'jjc', days: 1, provider: 'paystack' } })).status, 403);
    // Safety and data rights stay open without acceptance.
    assert.equal((await call('/api/dashboard/pause', { method: 'POST', token, body: {} })).status, 200);
  });
});
