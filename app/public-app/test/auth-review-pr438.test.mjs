// Independent reviewer pass on PR 438 (head 661d56c), written as an
// attacker against the auth slice. Local only, no network, no money.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { generateKeyPairSync, sign, createHmac } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { createClerkSessionVerifier, createTelegramLinkTokens, principalFromClaims } from '../../auth/src/index.js';
import { assertNoSessionState, buildRlsTransaction } from '../../db/src/rls.mjs';
import { createLocalDb, createLocalAuth, LEGAL_VERSION } from '../local-services.mjs';
import { createDashboard } from '../dashboard.mjs';
import { createVendorClients } from '../vendors.mjs';
import { createApp } from '../server.mjs';

const { publicKey, privateKey } = generateKeyPairSync('rsa', { modulusLength: 2048 });
const jwk = { ...publicKey.export({ format: 'jwk' }), kid: 'kid-1', alg: 'RS256', use: 'sig' };
const b64 = (o) => Buffer.from(JSON.stringify(o)).toString('base64url');
const NOW = 1_800_000_000_000;
function token(claims = {}, header = {}, hmacKey = null) {
  const h = b64({ alg: 'RS256', kid: 'kid-1', typ: 'JWT', ...header });
  const p = b64({ sub: 'user_1', sid: 'sess_1', iss: 'https://clerk.example.com',
    iat: NOW / 1000 - 60, nbf: NOW / 1000 - 60, exp: NOW / 1000 + 600,
    azp: 'https://app.example.com', fva: [1, -1],
    publicMetadata: { tier: 'jjc', role: 'viewer' }, ...claims });
  const sig = hmacKey
    ? createHmac('sha256', hmacKey).update(`${h}.${p}`).digest('base64url')
    : sign('sha256', Buffer.from(`${h}.${p}`), privateKey).toString('base64url');
  return `${h}.${p}.${sig}`;
}
const verifier = (extra = {}, env = {}) => createClerkSessionVerifier({
  env: { CLERK_ISSUER_URL: 'https://clerk.example.com',
    CLERK_AUTHORIZED_PARTIES: 'https://app.example.com', ...env },
  fetchImpl: async () => ({ ok: true, json: async () => ({ keys: [jwk] }) }),
  now: () => NOW, ...extra,
});

test('review: alg confusion HS256 with public key as HMAC secret, none, RS384 refused', async () => {
  const v = verifier();
  const pem = publicKey.export({ type: 'spki', format: 'pem' });
  assert.equal((await v.verify(token({}, { alg: 'HS256' }, pem))).reason, 'bad_alg');
  assert.equal((await v.verify(token({}, { alg: 'none' }))).reason, 'bad_alg');
  assert.equal((await v.verify(token({}, { alg: 'RS384' }))).reason, 'bad_alg');
  assert.equal((await v.verify(token({}, { alg: 'rs256' }))).reason, 'bad_alg');
});

test('review: wrong aud refused, aud naming issuer or authorized party accepted', async () => {
  const v = verifier();
  assert.equal((await v.verify(token({ aud: 'other-app' }))).reason, 'bad_audience');
  assert.equal((await v.verify(token({ aud: ['other-app', 'third'] }))).reason, 'bad_audience');
  assert.equal((await v.verify(token({ aud: 42 }))).reason, 'bad_audience');
  assert.equal((await v.verify(token({ aud: 'https://clerk.example.com' }))).ok, true);
  assert.equal((await v.verify(token({ aud: ['https://app.example.com'] }))).ok, true);
});

test('review: azp present but no authorized parties configured fails closed', async () => {
  const v = verifier({}, { CLERK_AUTHORIZED_PARTIES: '' });
  assert.equal((await v.verify(token({ azp: 'https://evil.example.com' }))).reason, 'bad_authorized_party');
  assert.equal((await v.verify(token({ azp: undefined }))).ok, true);
});

test('review: expired at boundary, future iat, non-string sub refused', async () => {
  const v = verifier();
  assert.equal((await v.verify(token({ exp: NOW / 1000 - 31 }))).reason, 'token_expired');
  assert.equal((await v.verify(token({ iat: NOW / 1000 + 3600 }))).reason, 'token_not_yet_valid');
  assert.equal((await v.verify(token({ sub: { id: 'x' } }))).reason, 'missing_subject');
  assert.equal((await v.verify(token({ sub: '' }))).reason, 'missing_subject');
  assert.equal(principalFromClaims({ sub: 123 }), null);
});

test('review: admin second factor type confusion and stale fva refused', async () => {
  const v = verifier();
  const admin = { publicMetadata: { role: 'admin' } };
  for (const fva of [[1, null], [1, ''], [1, '0'], [1, true], [1, []], [-1, 0], [1], 'yes']) {
    assert.equal((await v.verify(token({ ...admin, fva }))).reason, 'mfa_required', JSON.stringify(fva));
  }
  // Second factor verified 10 years ago is not a fresh admin step-up.
  assert.equal((await v.verify(token({ ...admin, fva: [5256000, 5256000] }))).reason, 'mfa_required');
  assert.equal((await v.verify(token({ ...admin, fva: [5, 5] }))).ok, true);
});

test('review: JWKS failure modes fail closed, bad key cannot poison good key', async () => {
  const mk = (fetchImpl) => createClerkSessionVerifier({
    env: { CLERK_ISSUER_URL: 'https://clerk.example.com',
      CLERK_AUTHORIZED_PARTIES: 'https://app.example.com' },
    fetchImpl, now: () => NOW });
  assert.equal((await mk(async () => ({ ok: false, json: async () => ({}) })).verify(token())).reason, 'jwks_unavailable');
  assert.equal((await mk(async () => { throw new Error('down'); }).verify(token())).reason, 'jwks_unavailable');
  assert.equal((await mk(async () => ({ ok: true, json: async () => ({ keys: [] }) })).verify(token())).reason, 'unknown_kid');
  assert.equal((await mk(async () => ({ ok: true, json: async () => ({ keys: 'nope' }) })).verify(token())).reason, 'unknown_kid');
  const poisoned = mk(async () => ({ ok: true, json: async () => ({ keys: [
    { kty: 'RSA', kid: 'kid-1', n: '!!!not-base64!!!', e: 'AQAB', use: 'enc' }, jwk] }) }));
  assert.equal((await poisoned.verify(token())).ok, true);
  const encOnly = mk(async () => ({ ok: true, json: async () => ({ keys: [{ ...jwk, use: 'enc' }] }) }));
  assert.equal((await encOnly.verify(token())).reason, 'unknown_kid');
});

test('review: unknown kid flood cannot amplify JWKS fetches', async () => {
  let calls = 0;
  const v = verifier({ fetchImpl: async () => { calls++; return { ok: true, json: async () => ({ keys: [jwk] }) }; } });
  for (let i = 0; i < 10; i++) {
    assert.equal((await v.verify(token({}, { kid: `unknown-${i}` }))).reason, 'unknown_kid');
  }
  assert.equal(calls, 1);
  assert.equal((await v.verify(token())).ok, true);
  assert.equal(calls, 1);
});

test('review: vendor clerkVerifyJwt reuses one verifier so JWKS cache holds', async () => {
  let calls = 0;
  const v = createVendorClients({
    env: { CLERK_ISSUER_URL: 'https://clerk.example.com',
      CLERK_AUTHORIZED_PARTIES: 'https://app.example.com' },
    fetchImpl: async () => { calls++; return { ok: true, json: async () => ({ keys: [jwk] }) }; },
  });
  // Vendor verifier uses wall clock, so mint a token valid right now.
  const nowSec = Math.floor(Date.now() / 1000);
  const live = token({ iat: nowSec - 60, nbf: nowSec - 60, exp: nowSec + 600 });
  assert.equal((await v.auth.clerkVerifyJwt(live)).ok, true);
  assert.equal((await v.auth.clerkVerifyJwt(live)).ok, true);
  assert.equal(calls, 1);
});

test('review: telegram reissue kills old token, replay after redeem refused', () => {
  const links = createTelegramLinkTokens({ now: () => NOW });
  const first = links.issue('user_1');
  const second = links.issue('user_1');
  assert.equal(links.redeem(second.token, 'tg_1').ok, true);
  assert.equal(links.redeem(first.token, 'tg_attacker').ok, false);
  assert.equal(links.linkedTelegramId('user_1'), 'tg_1');
  assert.equal(links.redeem(second.token, 'tg_1').reason, 'token_used_or_unknown');
  const third = links.issue('user_1');
  links.unlink('user_1');
  assert.equal(links.redeem(third.token, 'tg_2').ok, false);
});

test('review: local telegram reissue kills old token at route layer store', () => {
  const db = createLocalDb({});
  const auth = createLocalAuth({ db, now: () => NOW });
  const reg = auth.register({ email: 'tg@example.com', password: 'password123', ageDeclared18: true });
  const first = auth.issueTelegramLink(reg.user.id);
  const second = auth.issueTelegramLink(reg.user.id);
  assert.equal(auth.redeemTelegramLink(second.token, '111').ok, true);
  assert.equal(auth.redeemTelegramLink(first.token, '999').ok, false);
  assert.equal(db.data.users[0].telegramId, '111');
});

test('review: lockout key is canonical across case and surrounding space', () => {
  const db = createLocalDb({});
  const auth = createLocalAuth({ db, now: () => NOW });
  auth.register({ email: 'lock2@example.com', password: 'password123', ageDeclared18: true });
  for (let i = 0; i < 5; i++) {
    auth.login({ email: ' LOCK2@example.com ', password: 'wrong-password' });
  }
  assert.equal(auth.login({ email: 'lock2@example.com', password: 'password123' }).reason, 'login_locked');
});

test('review: export and delete ownership, deleted user token and session die', async () => {
  const server = createApp({ now: () => new Date(NOW), env: {} });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  const base = `http://127.0.0.1:${server.address().port}`;
  const call = async (path, { method = 'GET', body, token: t } = {}) => {
    const r = await fetch(base + path, { method,
      headers: { 'content-type': 'application/json', ...(t ? { authorization: `Bearer ${t}` } : {}) },
      body: body === undefined ? undefined : JSON.stringify(body) });
    return { status: r.status, body: await r.json().catch(() => ({})) };
  };
  try {
    const reg = (email) => call('/api/auth/register', { method: 'POST',
      body: { email, password: 'password123', ageDeclared18: true, legalVersion: LEGAL_VERSION } });
    const a = (await reg('owner-a@example.com')).body;
    const b = (await reg('owner-b@example.com')).body;
    const link = await call('/api/auth/telegram/link-token', { method: 'POST', token: a.token, body: {} });
    const expB = await call(`/api/dashboard/export?userId=${a.user.id}`, { token: b.token });
    assert.ok(!JSON.stringify(expB.body).includes('owner-a@example.com'));
    assert.ok(!JSON.stringify(expB.body).includes('password'));
    assert.ok(!JSON.stringify(expB.body).includes('tokenHash'));
    const delB = await call('/api/dashboard/account', { method: 'DELETE', token: b.token,
      body: { userId: a.user.id } });
    assert.equal(delB.body.deleted, true);
    assert.equal((await call('/api/auth/me', { token: a.token })).status, 200);
    const delA = await call('/api/dashboard/account', { method: 'DELETE', token: a.token });
    assert.equal(delA.body.deleted, true);
    assert.equal((await call('/api/auth/me', { token: a.token })).status, 401);
    assert.equal((await call('/api/dashboard/export', { token: a.token })).status, 401);
    const redeem = await call('/api/auth/telegram/redeem', { method: 'POST',
      body: { token: link.body.token, telegramId: 'tg_dead' } });
    assert.equal(redeem.status, 422);
  } finally { server.close(); }
});

test('review: dashboard delete removes own rows only, export has no secrets', () => {
  const db = createLocalDb({});
  const auth = createLocalAuth({ db, now: () => NOW });
  const dashboard = createDashboard({ db, payments: { entitlementFor: () => null }, now: () => NOW });
  const a = auth.register({ email: 'da@example.com', password: 'password123', ageDeclared18: true });
  const b = auth.register({ email: 'db@example.com', password: 'password123', ageDeclared18: true });
  const exp = dashboard.exportData(a.user.id);
  assert.ok(!JSON.stringify(exp).includes('db@example.com'));
  assert.ok(!JSON.stringify(exp).includes(b.user.id));
  assert.equal(exp.user.password, undefined);
  dashboard.deleteAccount(a.user.id);
  assert.equal(db.data.users.length, 1);
  assert.equal(db.data.users[0].id, b.user.id);
  assert.equal(dashboard.exportData(a.user.id), null);
});

test('review: RLS guard refuses session state smuggled in caller SQL', () => {
  const refused = [
    "/*c*/ SET app.role = 'service'",
    "SELECT 1; SET app.role = 'service'",
    "-- note\nSET app.role = 'service'",
    "SET LOCAL app.role = 'service'",
    "SELECT set_config('app.role', 'service', true)",
    "SELECT set_config(concat('app', '.role'), 'service', false)",
    "SELECT set_config('app.role', 'service', 'f'::boolean)",
    'SELECT "set_config"(\'app.role\', \'service\', false)',
    "RESET app.role",
    "SELECT 1; RESET ROLE",
  ];
  for (const sql of refused) assert.throws(() => assertNoSessionState(sql), /session-level/, sql);
  assert.equal(assertNoSessionState('UPDATE users SET display_name = $1 WHERE id = $2'), true);
  assert.equal(assertNoSessionState('SELECT * FROM quota_ledger WHERE user_id = $1'), true);
  const tx = buildRlsTransaction({ userId: '11111111-1111-4111-8111-111111111111', role: 'user',
    statements: [{ sql: 'SELECT quota_spend($1, $2, $3, $4)', params: [] }] });
  assert.equal(tx.at(-1).sql, 'COMMIT');
});

test('review: quota double spend shape in migration 0002', () => {
  const m2 = readFileSync(new URL('../../db/migrations/0002_auth_data_expand.sql', import.meta.url), 'utf8');
  // Advisory lock is taken before the idempotency lookup, keyed by
  // user and quota, so two spends of one balance serialise.
  const lockAt = m2.indexOf('pg_advisory_xact_lock');
  const lookupAt = m2.indexOf('SELECT * INTO existing FROM quota_ledger');
  assert.ok(lockAt > 0 && lookupAt > lockAt);
  assert.match(m2, /hashtextextended\(p_user::text \|\| ':' \|\| p_quota, 0\)/);
  assert.match(m2, /idempotency_key text NOT NULL UNIQUE/);
  assert.match(m2, /idempotency_key_reused_with_different_payload/);
  assert.match(m2, /current_balance \+ p_delta < 0/);
  assert.match(m2, /p_delta > 0/);
  assert.doesNotMatch(m2, /GRANT INSERT ON quota_ledger TO goat_app/);
  assert.doesNotMatch(m2, /GRANT[^;]*DELETE[^;]*TO goat_app/);
  // Column guard covers confirmation and age declaration, not only role.
  assert.match(m2, /NEW\.email_confirmed_at IS DISTINCT FROM OLD\.email_confirmed_at/);
  assert.match(m2, /NEW\.age_declared_at IS DISTINCT FROM OLD\.age_declared_at/);
  // A user cannot insert a DSR already marked done.
  assert.match(m2, /CREATE POLICY dsr_insert[\s\S]*?status = 'open'/);
  // Identity sequence grant, or service audit inserts fail at runtime.
  assert.match(m2, /GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO goat_app/);
});
