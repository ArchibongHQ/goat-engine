// Clerk MFA server companion: the exchange route passes the
// verifier second factor state into provisioning, so the app
// session record carries it. State comes only from the verified
// token, never from the client body. Admin freshness is
// 5 minutes, ordinary sign in needs no second factor.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { generateKeyPairSync, sign } from 'node:crypto';
import { createApp } from '../server.mjs';
import { LEGAL_VERSION } from '../local-services.mjs';

const { publicKey, privateKey } = generateKeyPairSync('rsa', { modulusLength: 2048 });
const jwk = { ...publicKey.export({ format: 'jwk' }), kid: 'kid-1', alg: 'RS256', use: 'sig' };
const b64 = (o) => Buffer.from(JSON.stringify(o)).toString('base64url');
const NOW = Date.parse('2026-12-28T04:41:00+01:00');

function clerkToken(claims = {}) {
  const h = b64({ alg: 'RS256', kid: 'kid-1', typ: 'JWT' });
  const p = b64({ sub: 'user_clerk_1', sid: 'sess_1', iss: 'https://clerk.example.com',
    iat: Math.floor(Date.now() / 1000) - 60, nbf: Math.floor(Date.now() / 1000) - 60,
    exp: Math.floor(Date.now() / 1000) + 600,
    azp: 'http://localhost:3000', fva: [1, -1], publicMetadata: {}, ...claims });
  const sig = sign('sha256', Buffer.from(`${h}.${p}`), privateKey).toString('base64url');
  return `${h}.${p}.${sig}`;
}

async function withServer(fn) {
  const server = createApp({ now: () => new Date(NOW),
    env: { CLERK_ISSUER_URL: 'https://clerk.example.com',
      CLERK_AUTHORIZED_PARTIES: 'http://localhost:3000' },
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
  try { await fn(call, server.goat.db); } finally { server.close(); }
}
const consent = { ageDeclared18: true, legalVersion: LEGAL_VERSION };

test('fresh admin second factor lands on the app session record', async () => {
  await withServer(async (call, db) => {
    const r = await call('/api/auth/clerk-session', { method: 'POST',
      token: clerkToken({ publicMetadata: { role: 'admin' }, fva: [1, 2] }),
      body: consent });
    assert.equal(r.status, 201);
    const row = db.data.sessions.at(-1);
    assert.equal(row.mfaVerified, true);
    assert.equal(row.mfaAgeMin, 2);
    assert.equal(row.mfaRecordedAt, NOW);
    // Returning login records the new exchange state on its own session.
    const again = await call('/api/auth/clerk-session', { method: 'POST',
      token: clerkToken({ publicMetadata: { role: 'admin' }, fva: [1, 4] }),
      body: {} });
    assert.equal(again.status, 200);
    assert.equal(db.data.sessions.at(-1).mfaVerified, true);
    assert.equal(db.data.sessions.at(-1).mfaAgeMin, 4);
  });
});

test('viewer without second factor records false, body cannot forge', async () => {
  await withServer(async (call, db) => {
    const forged = await call('/api/auth/clerk-session', { method: 'POST',
      token: clerkToken(),
      body: { ...consent, mfaVerified: true, mfaAgeMin: 0 } });
    assert.equal(forged.status, 422);
    assert.equal(forged.body.error, 'unknown_fields');
    const r = await call('/api/auth/clerk-session', { method: 'POST',
      token: clerkToken(), body: consent });
    assert.equal(r.status, 201);
    const row = db.data.sessions.at(-1);
    assert.equal(row.mfaVerified, false);
    assert.equal(row.mfaAgeMin, null);
  });
});

test('stale admin second factor refuses before any session exists', async () => {
  await withServer(async (call, db) => {
    const r = await call('/api/auth/clerk-session', { method: 'POST',
      token: clerkToken({ publicMetadata: { role: 'admin' }, fva: [1, 6] }),
      body: consent });
    assert.equal(r.status, 401);
    assert.equal(r.body.reason, 'mfa_required');
    assert.equal(db.data.sessions.length, 0);
  });
});
