import { test } from 'node:test';
import assert from 'node:assert/strict';
import { generateKeyPairSync, sign } from 'node:crypto';
import { createClerkSessionVerifier, authReadiness, createTelegramLinkTokens } from '../src/index.js';

const { publicKey, privateKey } = generateKeyPairSync('rsa', { modulusLength: 2048 });
const jwk = { ...publicKey.export({ format: 'jwk' }), kid: 'kid-1', alg: 'RS256', use: 'sig' };
const b64 = (o) => Buffer.from(JSON.stringify(o)).toString('base64url');
const NOW = 1_800_000_000_000;
function token(claims = {}, header = {}) {
  const h = b64({ alg: 'RS256', kid: 'kid-1', typ: 'JWT', ...header });
  const p = b64({ sub: 'user_1', sid: 'sess_1', iss: 'https://clerk.example.com',
    iat: NOW / 1000 - 60, nbf: NOW / 1000 - 60, exp: NOW / 1000 + 600,
    azp: 'https://app.example.com', fva: [1, -1],
    publicMetadata: { tier: 'jjc', role: 'viewer' }, ...claims });
  const sig = sign('sha256', Buffer.from(`${h}.${p}`), privateKey).toString('base64url');
  return `${h}.${p}.${sig}`;
}
const verifier = (extra = {}) => createClerkSessionVerifier({
  env: { CLERK_ISSUER_URL: 'https://clerk.example.com', CLERK_AUTHORIZED_PARTIES: 'https://app.example.com' },
  fetchImpl: async () => ({ ok: true, json: async () => ({ keys: [jwk] }) }),
  now: () => NOW, ...extra,
});

test('valid Clerk JWT verifies to principal, JWKS cached', async () => {
  let calls = 0;
  const v = verifier({ fetchImpl: async () => { calls++; return { ok: true, json: async () => ({ keys: [jwk] }) }; } });
  const r = await v.verify(token());
  assert.equal(r.ok, true);
  assert.deepEqual(r.principal, { id: 'user_1', tier: 'jjc', roles: ['viewer'] });
  assert.equal(r.sessionId, 'sess_1');
  assert.equal(r.mfaVerified, false);
  await v.verify(token());
  assert.equal(calls, 1);
});

test('unconfigured verifier fails closed with zero network', async () => {
  let calls = 0;
  const v = createClerkSessionVerifier({ env: {}, fetchImpl: async () => { calls++; throw new Error('net'); } });
  assert.deepEqual(await v.verify(token()), { ok: false, reason: 'clerk_not_configured' });
  assert.equal(calls, 0);
});

test('adversarial: expired, wrong issuer, wrong azp, alg none, tampered payload rejected', async () => {
  const v = verifier();
  assert.equal((await v.verify(token({ exp: NOW / 1000 - 3600 }))).reason, 'token_expired');
  assert.equal((await v.verify(token({ iss: 'https://evil.example.com' }))).reason, 'bad_issuer');
  assert.equal((await v.verify(token({ azp: 'https://evil.example.com' }))).reason, 'bad_authorized_party');
  assert.equal((await v.verify(token({}, { alg: 'none' }))).reason, 'bad_alg');
  const t = token(); const [h, , s] = t.split('.');
  const forged = `${h}.${b64({ sub: 'user_2', iss: 'https://clerk.example.com', exp: NOW / 1000 + 600, publicMetadata: { role: 'admin' } })}.${s}`;
  assert.equal((await v.verify(forged)).reason, 'bad_signature');
  assert.equal((await v.verify('not-a-jwt')).reason, 'malformed_token');
  assert.equal((await v.verify(token({ nbf: NOW / 1000 + 3600 }))).reason, 'token_not_yet_valid');
});

test('role escalation: org role maps, unsafeMetadata ignored, admin needs MFA', async () => {
  const v = verifier();
  const org = await v.verify(token({ publicMetadata: { tier: 'jjc' }, org_role: 'org:operator' }));
  assert.deepEqual(org.principal.roles, ['operator']);
  const unsafe = await v.verify(token({ publicMetadata: {}, unsafeMetadata: { role: 'admin', tier: 'odogwu' } }));
  assert.deepEqual(unsafe.principal.roles, []); assert.equal(unsafe.principal.tier, null);
  const adminNoMfa = await v.verify(token({ publicMetadata: { role: 'admin' }, fva: [1, -1] }));
  assert.deepEqual(adminNoMfa, { ok: false, reason: 'mfa_required' });
  const adminMfa = await v.verify(token({ publicMetadata: { role: 'admin' }, fva: [1, 2] }));
  assert.equal(adminMfa.ok, true); assert.equal(adminMfa.mfaVerified, true);
});

test('authReadiness names slots only, never values, MFA and passkey gated honestly', () => {
  const r = authReadiness({ CLERK_SECRET_KEY: 'sk_live_should_not_appear', CLERK_ISSUER_URL: 'https://clerk.example.com' });
  assert.equal(r.mode, 'partial');
  assert.ok(!JSON.stringify(r).includes('should_not_appear'));
  assert.deepEqual(r.missing, ['NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY', 'CLERK_WEBHOOK_SECRET']);
  assert.equal(r.mfa.requiredForAdmin, true);
  assert.match(r.mfa.gated, /Clerk plan/);
  assert.match(r.passkeys.gated, /Clerk plan/);
  // Publishable key alone satisfies the issuer slot: issuerFrom
  // decodes the issuer host from it, so readiness must not demand both.
  const pkOnly = authReadiness({ CLERK_SECRET_KEY: 'x', CLERK_WEBHOOK_SECRET: 'y',
    NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY: 'pk_' + 'test_' + Buffer.from('example.com$').toString('base64') });
  assert.deepEqual(pkOnly.missing, []);
  assert.equal(pkOnly.mode, 'configured');
});

test('telegram link token: single use, 10 minute expiry, hashed at rest, one account', () => {
  let now = NOW;
  const links = createTelegramLinkTokens({ now: () => now });
  const issued = links.issue('user_1');
  assert.equal(issued.ok, true);
  assert.equal(issued.expiresAt - now, 10 * 60_000);
  assert.ok(!JSON.stringify(links.snapshot()).includes(issued.token));
  assert.deepEqual(links.redeem(issued.token, 'tg_9'), { ok: true, userId: 'user_1', telegramId: 'tg_9' });
  assert.equal(links.redeem(issued.token, 'tg_9').reason, 'token_used_or_unknown');
  const second = links.issue('user_2');
  assert.equal(links.redeem(second.token, 'tg_9').reason, 'telegram_already_linked');
  const third = links.issue('user_3');
  now += 10 * 60_000;
  assert.equal(links.redeem(third.token, 'tg_3').reason, 'token_expired');
  assert.equal(links.linkedTelegramId('user_1'), 'tg_9');
  links.unlink('user_1');
  assert.equal(links.linkedTelegramId('user_1'), null);
});
