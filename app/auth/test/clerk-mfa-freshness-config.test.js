// Lane 4574: admin second factor freshness as named configuration.
// Peter ruling 28 December 2026: 5 minutes for admin actions, ordinary
// sign in unchanged. Slice G from lane 4545.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { generateKeyPairSync, sign } from 'node:crypto';
import { createClerkSessionVerifier, authReadiness } from '../src/clerk-session.js';

const { publicKey, privateKey } = generateKeyPairSync('rsa', { modulusLength: 2048 });
const jwk = { ...publicKey.export({ format: 'jwk' }), kid: 'kid-1', alg: 'RS256', use: 'sig' };
const b64 = (o) => Buffer.from(JSON.stringify(o)).toString('base64url');
const NOW = 1_800_000_000_000;
function token(claims = {}) {
  const h = b64({ alg: 'RS256', kid: 'kid-1', typ: 'JWT' });
  const p = b64({ sub: 'user_1', sid: 'sess_1', iss: 'https://clerk.example.com',
    iat: NOW / 1000 - 60, nbf: NOW / 1000 - 60, exp: NOW / 1000 + 600,
    azp: 'https://app.example.com', fva: [1, 2],
    publicMetadata: { tier: 'jjc', role: 'admin' }, ...claims });
  const sig = sign('sha256', Buffer.from(`${h}.${p}`), privateKey).toString('base64url');
  return `${h}.${p}.${sig}`;
}
const verifier = (envExtra = {}, extra = {}) => createClerkSessionVerifier({
  env: { CLERK_ISSUER_URL: 'https://clerk.example.com',
    CLERK_AUTHORIZED_PARTIES: 'https://app.example.com', ...envExtra },
  fetchImpl: async () => ({ ok: true, json: async () => ({ keys: [jwk] }) }),
  now: () => NOW, ...extra,
});

test('absent config keeps the ruled 5 minute default for admins', async () => {
  const v = verifier();
  assert.equal((await v.verify(token({ fva: [1, 5] }))).ok, true);
  assert.equal((await v.verify(token({ fva: [1, 6] }))).reason, 'mfa_required');
  const r = authReadiness({});
  assert.equal(r.mfa.adminMaxAgeMin, 5);
  assert.equal(r.mfa.adminMaxAgeSource, 'default');
});

test('environment name sets the window inside the guard rail', async () => {
  const v = verifier({ CLERK_ADMIN_MFA_MAX_AGE_MIN: '15' });
  assert.equal((await v.verify(token({ fva: [1, 15] }))).ok, true);
  assert.equal((await v.verify(token({ fva: [1, 16] }))).reason, 'mfa_required');
  const r = authReadiness({ CLERK_ADMIN_MFA_MAX_AGE_MIN: '15' });
  assert.equal(r.mfa.adminMaxAgeMin, 15);
  assert.equal(r.mfa.adminMaxAgeSource, 'environment');
});

test('malformed environment value fails closed for admins, names itself, ordinary sign in unchanged', async () => {
  for (const bad of ['0', '-5', '2.5', 'soon', '720', ' 15', '15 ', '015', '']) {
    const v = verifier({ CLERK_ADMIN_MFA_MAX_AGE_MIN: bad });
    const admin = await v.verify(token({ fva: [1, 0] }));
    assert.equal(admin.reason, 'mfa_required', `value ${JSON.stringify(bad)}`);
    const viewer = await v.verify(token({
      publicMetadata: { tier: 'jjc', role: 'viewer' }, fva: [1, -1] }));
    assert.equal(viewer.ok, true, `value ${JSON.stringify(bad)}`);
    const r = authReadiness({ CLERK_ADMIN_MFA_MAX_AGE_MIN: bad });
    assert.equal(r.mfa.adminMaxAgeMin, 'malformed', `value ${JSON.stringify(bad)}`);
    assert.equal(r.mfa.adminMaxAgeSource, 'environment');
  }
});

test('explicit parameter wins over environment and is validated the same way', async () => {
  const v = verifier({ CLERK_ADMIN_MFA_MAX_AGE_MIN: '15' }, { adminMfaMaxAgeMin: 3 });
  assert.equal((await v.verify(token({ fva: [1, 3] }))).ok, true);
  assert.equal((await v.verify(token({ fva: [1, 4] }))).reason, 'mfa_required');
  for (const bad of [0, -1, 2.5, '15', Infinity, NaN, 720, null, true]) {
    const w = verifier({}, { adminMfaMaxAgeMin: bad });
    assert.equal((await w.verify(token({ fva: [1, 0] }))).reason, 'mfa_required',
      `parameter ${String(bad)}`);
  }
});
