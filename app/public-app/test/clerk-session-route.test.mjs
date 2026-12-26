// Server Clerk session route: a verified Clerk JWT becomes an app
// session. First sight provisions the Free Trial, one coded
// 3 odds opportunity in total (full board,
// no chat) once. Claim tier never grants a paid entitlement here:
// paid tiers still come from the signed payment webhook only.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { generateKeyPairSync, sign } from 'node:crypto';
import { createApp } from '../server.mjs';
import { LEGAL_VERSION } from '../local-services.mjs';

const { publicKey, privateKey } = generateKeyPairSync('rsa', { modulusLength: 2048 });
const jwk = { ...publicKey.export({ format: 'jwk' }), kid: 'kid-1', alg: 'RS256', use: 'sig' };
const b64 = (o) => Buffer.from(JSON.stringify(o)).toString('base64url');
const NOW = Date.parse('2026-12-18T20:30:00Z');

function clerkToken(claims = {}) {
  const h = b64({ alg: 'RS256', kid: 'kid-1', typ: 'JWT' });
  const p = b64({ sub: 'user_clerk_1', sid: 'sess_1', iss: 'https://clerk.example.com',
    iat: Math.floor(Date.now() / 1000) - 60, nbf: Math.floor(Date.now() / 1000) - 60,
    exp: Math.floor(Date.now() / 1000) + 600,
    azp: 'http://localhost:3000', fva: [1, -1], publicMetadata: {}, ...claims });
  const sig = sign('sha256', Buffer.from(`${h}.${p}`), privateKey).toString('base64url');
  return `${h}.${p}.${sig}`;
}

async function withServer(env, fn) {
  const server = createApp({ now: () => new Date(NOW), env,
    fetchImpl: async () => ({ ok: true, json: async () => ({ keys: [jwk] }) }) });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  const base = `http://127.0.0.1:${server.address().port}`;
  const call = async (path, { method = 'GET', body, token } = {}) => {
    const r = await fetch(base + path, { method,
      headers: { 'content-type': 'application/json',
        ...(token ? { authorization: `Bearer ${token}` } : {}) },
      body: body === undefined ? undefined : JSON.stringify(body) });
    return { status: r.status, body: await r.json().catch(() => ({})) };
  };
  try { await fn(call); } finally { server.close(); }
}
const configured = { CLERK_ISSUER_URL: 'https://clerk.example.com',
  CLERK_AUTHORIZED_PARTIES: 'http://localhost:3000' };
const consent = { ageDeclared18: true, legalVersion: LEGAL_VERSION };

test('first Clerk sign-in provisions Free Trial once, no chat, app session works', async () => {
  await withServer(configured, async (call) => {
    const r = await call('/api/auth/clerk-session',
      { method: 'POST', token: clerkToken(), body: consent });
    assert.equal(r.status, 201);
    assert.equal(r.body.ok, true);
    assert.equal(r.body.provisioned, true);
    assert.equal(r.body.user.authProvider, 'clerk');
    assert.deepEqual(r.body.user.roles, ['viewer']);
    assert.equal(r.body.user.legalAccepted, true);
    assert.equal(r.body.entitlement, null);
    assert.equal(r.body.trial.active, true);
    assert.equal(r.body.trial.chat, false);
    assert.equal(r.body.trial.fullBoard, false); // Test-change-reason: Peter's correction of 20 Dec 2026, 3 odds code one time only, no full board.
    assert.ok(r.body.token);

    const me = await call('/api/auth/me', { token: r.body.token });
    assert.equal(me.status, 200);
    assert.equal(me.body.user.id, r.body.user.id);
    assert.equal(me.body.entitlement, null);
    assert.equal(me.body.trial.active, true);
    assert.equal(me.body.trial.chat, false);

    const chat = await call('/api/chat',
      { method: 'POST', token: r.body.token, body: { message: 'hello' } });
    assert.equal(chat.status, 422);
    assert.equal(chat.body.reason, 'tier_no_chat');

    // Returning sign-in: same user, trial not restarted, no consent needed again.
    const again = await call('/api/auth/clerk-session',
      { method: 'POST', token: clerkToken(), body: {} });
    assert.equal(again.status, 200);
    assert.equal(again.body.provisioned, false);
    assert.equal(again.body.user.id, r.body.user.id);
    assert.equal(again.body.trial.startedAt, r.body.trial.startedAt);
  });
});

test('first sight without 18+ consent or with stale legal version creates nothing', async () => {
  await withServer(configured, async (call) => {
    const noAge = await call('/api/auth/clerk-session',
      { method: 'POST', token: clerkToken(), body: { legalVersion: LEGAL_VERSION } });
    assert.equal(noAge.status, 422);
    assert.equal(noAge.body.reason, 'age_declaration_required');
    const stale = await call('/api/auth/clerk-session',
      { method: 'POST', token: clerkToken(),
        body: { ageDeclared18: true, legalVersion: 'old' } });
    assert.equal(stale.status, 422);
    assert.equal(stale.body.reason, 'legal_version_outdated');
    const ok = await call('/api/auth/clerk-session',
      { method: 'POST', token: clerkToken(), body: consent });
    assert.equal(ok.status, 201);
    assert.equal(ok.body.provisioned, true);
  });
});

test('bad, expired and unconfigured Clerk tokens fail closed', async () => {
  await withServer(configured, async (call) => {
    const bad = await call('/api/auth/clerk-session',
      { method: 'POST', token: 'not-a-jwt', body: consent });
    assert.equal(bad.status, 401);
    assert.equal(bad.body.reason, 'malformed_token');
    const expired = await call('/api/auth/clerk-session',
      { method: 'POST', token: clerkToken({ exp: Math.floor(Date.now() / 1000) - 3600 }), body: consent });
    assert.equal(expired.status, 401);
    assert.equal(expired.body.reason, 'token_expired');
    const none = await call('/api/auth/clerk-session', { method: 'POST', body: consent });
    assert.equal(none.status, 401);
  });
  await withServer({}, async (call) => {
    const r = await call('/api/auth/clerk-session',
      { method: 'POST', token: clerkToken(), body: consent });
    assert.equal(r.status, 503);
    assert.equal(r.body.reason, 'clerk_not_configured');
  });
});

test('claim tier and unsafeMetadata never grant paid entitlement or admin', async () => {
  await withServer(configured, async (call) => {
    const r = await call('/api/auth/clerk-session', { method: 'POST',
      token: clerkToken({ publicMetadata: { tier: 'odogwu' },
        unsafeMetadata: { tier: 'odogwu', role: 'admin' } }),
      body: consent });
    assert.equal(r.status, 201);
    assert.deepEqual(r.body.user.roles, ['viewer']);
    assert.equal(r.body.entitlement, null);
    assert.equal(r.body.trial.chat, false);
    const chat = await call('/api/chat',
      { method: 'POST', token: r.body.token, body: { message: 'hello' } });
    assert.equal(chat.body.reason, 'tier_no_chat');
  });
});

test('smuggled fields are refused before any provisioning', async () => {
  await withServer(configured, async (call) => {
    const r = await call('/api/auth/clerk-session', { method: 'POST',
      token: clerkToken(), body: { ...consent, tier: 'odogwu', role: 'admin' } });
    assert.equal(r.status, 422);
    assert.equal(r.body.error, 'unknown_fields');
    const ok = await call('/api/auth/clerk-session',
      { method: 'POST', token: clerkToken(), body: consent });
    assert.equal(ok.body.provisioned, true);
  });
});
