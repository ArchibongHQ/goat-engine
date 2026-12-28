// Clerk MFA refusal audit: an admin exchange refused for a missing
// second factor must leave one audit record per refusal, carrying
// the reason name only. No token, claim value, subject or session
// identifier is ever written. Other refusals and admissions leave
// no such record.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { generateKeyPairSync, sign } from 'node:crypto';
import { createApp } from '../server.mjs';
import { LEGAL_VERSION } from '../local-services.mjs';

const { publicKey, privateKey } = generateKeyPairSync('rsa', { modulusLength: 2048 });
const jwk = { ...publicKey.export({ format: 'jwk' }), kid: 'kid-1', alg: 'RS256', use: 'sig' };
const b64 = (o) => Buffer.from(JSON.stringify(o)).toString('base64url');
const NOW = Date.parse('2026-12-28T04:45:00Z');

function clerkToken(claims = {}) {
  const h = b64({ alg: 'RS256', kid: 'kid-1', typ: 'JWT' });
  const p = b64({ sub: 'user_admin_secret_subject', sid: 'sess_secret_1',
    iss: 'https://clerk.example.com',
    iat: Math.floor(Date.now() / 1000) - 60, nbf: Math.floor(Date.now() / 1000) - 60,
    exp: Math.floor(Date.now() / 1000) + 600,
    azp: 'http://localhost:3000', fva: [1, -1],
    publicMetadata: { role: 'admin' }, ...claims });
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
  const call = async (token) => {
    const r = await fetch(base + '/api/auth/clerk-session', { method: 'POST',
      headers: { 'content-type': 'application/json',
        ...(token ? { authorization: `Bearer ${token}` } : {}) },
      body: JSON.stringify({ ageDeclared18: true, legalVersion: LEGAL_VERSION }) });
    return { status: r.status, body: await r.json().catch(() => ({})) };
  };
  const mfaAudits = () => server.goat.db.data.audit
    .filter((a) => a.action === 'auth.clerk_mfa_refused');
  try { await fn(call, mfaAudits); } finally { server.close(); }
}

test('admin without second factor refuses and leaves one reason-only audit record', async () => {
  await withServer(async (call, mfaAudits) => {
    const token = clerkToken();
    const r = await call(token);
    assert.equal(r.status, 401);
    assert.equal(r.body.reason, 'mfa_required');
    const audits = mfaAudits();
    assert.equal(audits.length, 1);
    assert.deepEqual(audits[0].detail, { reason: 'mfa_required' });
    const text = JSON.stringify(audits[0]);
    assert.equal(text.includes(token), false);
    assert.equal(text.includes('user_admin_secret_subject'), false);
    assert.equal(text.includes('sess_secret_1'), false);

    const again = await call(clerkToken());
    assert.equal(again.status, 401);
    assert.equal(mfaAudits().length, 2);
  });
});

test('other refusals and admissions leave no mfa audit record', async () => {
  await withServer(async (call, mfaAudits) => {
    const bad = await call('not-a-jwt');
    assert.equal(bad.status, 401);
    assert.equal(mfaAudits().length, 0);
    const viewer = await call(clerkToken({ publicMetadata: {} }));
    assert.equal(viewer.status, 201);
    assert.equal(mfaAudits().length, 0);
  });
});
