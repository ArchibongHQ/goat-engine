// Clerk MFA session carry: the verifier second factor state and age
// reach the app session record, admin freshness is 5 minutes, and
// ordinary sign in never needs a second factor.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { generateKeyPairSync, sign } from 'node:crypto';
import { createClerkSessionVerifier } from '../../auth/src/clerk-session.js';
import { createLocalAuth, createLocalDb, LEGAL_VERSION } from '../local-services.mjs';

const { publicKey, privateKey } = generateKeyPairSync('rsa', { modulusLength: 2048 });
const jwk = { ...publicKey.export({ format: 'jwk' }), kid: 'kid-1', alg: 'RS256', use: 'sig' };
const b64 = (o) => Buffer.from(JSON.stringify(o)).toString('base64url');
const NOW = 1_800_000_000_000;
function token(claims = {}) {
  const h = b64({ alg: 'RS256', kid: 'kid-1', typ: 'JWT' });
  const p = b64({ sub: 'user_1', sid: 'sess_1', iss: 'https://clerk.example.com',
    iat: NOW / 1000 - 60, nbf: NOW / 1000 - 60, exp: NOW / 1000 + 600,
    azp: 'https://app.example.com', fva: [1, -1], publicMetadata: {}, ...claims });
  const sig = sign('sha256', Buffer.from(`${h}.${p}`), privateKey).toString('base64url');
  return `${h}.${p}.${sig}`;
}
const verifier = () => createClerkSessionVerifier({
  env: { CLERK_ISSUER_URL: 'https://clerk.example.com', CLERK_AUTHORIZED_PARTIES: 'https://app.example.com' },
  fetchImpl: async () => ({ ok: true, json: async () => ({ keys: [jwk] }) }),
  now: () => NOW,
});
const consent = { ageDeclared18: true, legalVersion: LEGAL_VERSION };

test('verifier returns second factor age, null when never verified', async () => {
  const v = verifier();
  const fresh = await v.verify(token({ publicMetadata: { role: 'admin' }, fva: [1, 2] }));
  assert.equal(fresh.ok, true);
  assert.equal(fresh.mfaVerified, true);
  assert.equal(fresh.mfaAgeMin, 2);
  const none = await v.verify(token({ fva: [1, -1] }));
  assert.equal(none.ok, true);
  assert.equal(none.mfaVerified, false);
  assert.equal(none.mfaAgeMin, null);
});

test('admin freshness is 5 minutes, ordinary sign in unchanged', async () => {
  const v = verifier();
  const atLimit = await v.verify(token({ publicMetadata: { role: 'admin' }, fva: [9, 5] }));
  assert.equal(atLimit.ok, true);
  const stale = await v.verify(token({ publicMetadata: { role: 'admin' }, fva: [9, 6] }));
  assert.deepEqual(stale, { ok: false, reason: 'mfa_required' });
  const viewer = await v.verify(token({ publicMetadata: { role: 'viewer' }, fva: [9, 600] }));
  assert.equal(viewer.ok, true);
  assert.equal(viewer.mfaVerified, false);
  assert.equal(viewer.mfaAgeMin, 600);
});

test('provision carries MFA state into the app session record', () => {
  const db = createLocalDb();
  const auth = createLocalAuth({ db, now: () => NOW });
  const r = auth.provisionClerk(
    { id: 'user_admin', roles: ['admin'], tier: null },
    consent,
    { mfaVerified: true, mfaAgeMin: 2 },
  );
  assert.equal(r.ok, true);
  const row = db.data.sessions.at(-1);
  assert.equal(row.mfaVerified, true);
  assert.equal(row.mfaAgeMin, 2);
  assert.equal(row.mfaRecordedAt, NOW);
  // Returning login records the new exchange state on its own session.
  const again = auth.provisionClerk(
    { id: 'user_admin', roles: ['admin'], tier: null },
    {},
    { mfaVerified: true, mfaAgeMin: 4 },
  );
  assert.equal(again.ok, true);
  assert.equal(db.data.sessions.at(-1).mfaAgeMin, 4);
});

test('client body can never forge MFA state, malformed meta reads false', () => {
  const db = createLocalDb();
  const auth = createLocalAuth({ db, now: () => NOW });
  const forged = auth.provisionClerk(
    { id: 'user_2', roles: ['viewer'], tier: null },
    { ...consent, mfaVerified: true, mfaAgeMin: 0 },
  );
  assert.equal(forged.ok, true);
  assert.equal(db.data.sessions.at(-1).mfaVerified, false);
  assert.equal(db.data.sessions.at(-1).mfaAgeMin, null);
  for (const meta of [
    { mfaVerified: 'true', mfaAgeMin: 1 },
    { mfaVerified: true, mfaAgeMin: -1 },
    { mfaVerified: true, mfaAgeMin: '1' },
    { mfaVerified: true },
    null,
  ]) {
    const r = auth.provisionClerk({ id: 'user_2', roles: ['viewer'], tier: null }, {}, meta);
    assert.equal(r.ok, true);
    assert.equal(db.data.sessions.at(-1).mfaVerified, false);
    assert.equal(db.data.sessions.at(-1).mfaAgeMin, null);
  }
});
