// Wave 0 W0-05 and W0-06 trust proof. Error injected on purpose:
// forged and unsigned boards, placeholder auth in deployed mode,
// a failing audit store, a tampered audit chain, and a compose
// file with its isolation removed. No secret values are printed.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { generateKeyPairSync, createHmac } from 'node:crypto';
import { mkdtempSync, writeFileSync, readFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { loadBoard, BOARD_CATEGORY_VERSION } from '../board-feed.mjs';
import { createApp as createPublicApp } from '../server.mjs';
import { signBundle, CATEGORY_DEFS } from '../../board-product/src/index.js';
import { createApp as createAdminApp, hashLocalPassword, verifyAuditChain } from '../../admin-ui/server.mjs';
import { createMemoryAuditStore } from '../../admin-ui/audit-store.mjs';
import { validateDeployConfig } from '../../../deploy/validate-config.mjs';

const NOW = new Date('2026-12-24T05:00:00Z'); // 06:00 in Lagos.
const TODAY = '2026-12-24';
const keys = generateKeyPairSync('ed25519');
const pub = keys.publicKey.export({ type: 'spki', format: 'pem' });
const priv = keys.privateKey.export({ type: 'pkcs8', format: 'pem' });
const deployedEnv = { GOAT_ENV: 'staging', BUNDLE_SIGNING_PUBLIC_KEY: pub,
  BUNDLE_SIGNING_KEY_ID: 'board-1' };

function boardDir({ signed = null, unsigned = true } = {}) {
  const dir = mkdtempSync(join(tmpdir(), 'wave0-board-'));
  if (unsigned) {
    writeFileSync(join(dir, 'codes.json'), JSON.stringify({
      date: TODAY, codes: { steady_5: 'FORGED1' },
      slips: [{ category: 'steady_5', code: 'FORGED1', legs: 5 }],
    }));
    writeFileSync(join(dir, 'verdicts.json'),
      JSON.stringify({ date: TODAY, verdicts: [] }));
  }
  if (signed) writeFileSync(join(dir, 'signed-bundle.json'), JSON.stringify(signed));
  return dir;
}
function envelope({ date = TODAY, categoryVersion = BOARD_CATEGORY_VERSION,
  code = 'TEST13', expiresAt = '2026-12-25T00:00:00Z' } = {}) {
  return signBundle({
    privateKeyPem: priv, keyId: 'board-1', sequence: 7,
    issuedAt: '2026-12-24T04:30:00Z', expiresAt,
    payload: {
      date, categoryVersion,
      categories: CATEGORY_DEFS.map((c) => ({ category: c.category,
        name: c.name, status: c.category === 'steady_5' ? 'booked' : 'empty',
        code: c.category === 'steady_5' ? code : null,
        legs: c.category === 'steady_5' ? 5 : 0 })),
      codes: { date, codes: { steady_5: code },
        slips: [{ category: 'steady_5', code, legs: 5, combined_odds: 5.1 }] },
      verdicts: { date, verdicts: [] },
      selections: [],
    },
  });
}
const noCodes = (board) => {
  assert.notEqual(board.status, 'published');
  assert.deepEqual(board.slips, []);
  assert.deepEqual(board.fixtures, []);
  assert.ok(!JSON.stringify(board).includes('FORGED1'));
  assert.ok(!JSON.stringify(board).includes('TEST13'));
};

test('W0-05 deployed board feed refuses unsigned run folder JSON', () => {
  noCodes(loadBoard({ dir: boardDir(), env: deployedEnv, now: NOW }));
});

test('W0-05 deployed board feed refuses a forged signed bundle', () => {
  const forged = envelope();
  forged.payload.codes.codes.steady_5 = 'FORGED1';
  forged.payload.codes.slips[0].code = 'FORGED1';
  noCodes(loadBoard({ dir: boardDir({ signed: forged }), env: deployedEnv, now: NOW }));
});

test('W0-05 deployed board feed serves only a valid signed bundle for today', () => {
  const board = loadBoard({ dir: boardDir({ signed: envelope() }),
    env: deployedEnv, now: NOW });
  assert.equal(board.status, 'published');
  assert.equal(board.source, 'signed-bundle');
  assert.equal(board.date, TODAY);
  assert.equal(board.slips.find((s) => s.category === 'steady_5').code, 'TEST13');
  // A second read of the same bundle still serves. Reads do not
  // consume a sequence and turn the board unknown.
  const again = loadBoard({ dir: boardDir({ signed: envelope() }),
    env: deployedEnv, now: NOW });
  assert.equal(again.status, 'published');
});

test('W0-05 stale, expired and wrong category version bundles read unknown', () => {
  for (const signed of [
    envelope({ date: '2026-12-23' }),
    envelope({ expiresAt: '2026-12-24T04:59:00Z' }),
    envelope({ categoryVersion: 'approved-13-v0' }),
  ]) {
    const board = loadBoard({ dir: boardDir({ signed }), env: deployedEnv, now: NOW });
    assert.equal(board.status, 'unknown');
    noCodes(board);
  }
  // No verification key configured in deployed mode: unknown, no codes.
  noCodes(loadBoard({ dir: boardDir({ signed: envelope() }),
    env: { GOAT_ENV: 'production' }, now: NOW }));
});

test('W0-05 local unsigned board stays labelled local, never signed', () => {
  const board = loadBoard({ dir: boardDir(), env: {}, now: NOW });
  assert.equal(board.status, 'published');
  assert.equal(board.source, 'local-run-folder');
});

async function withServer(server, fn) {
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  const base = `http://127.0.0.1:${server.address().port}`;
  const call = async (path, { method = 'GET', token, body } = {}) => {
    const res = await fetch(base + path, { method,
      headers: { 'content-type': 'application/json',
        ...(token ? { authorization: `Bearer ${token}` } : {}) },
      body: body === undefined ? undefined : JSON.stringify(body) });
    return { status: res.status, body: await res.json().catch(() => ({})) };
  };
  try { return await fn(call); } finally { server.close(); }
}

test('W0-05 placeholder register, login and simulate are unreachable in staging', async () => {
  const server = createPublicApp({ env: { GOAT_ENV: 'staging',
      GOAT_KILL_SWITCH_PATH: '/tmp/wave0-kill.json',
      GOAT_ANNOUNCEMENTS_PATH: '/tmp/wave0-announcements.json' },
    boardDir: boardDir(),
    subscriberStorage: {
      mode: 'neon', label: 'Neon subscriber storage', version: 0,
      state: { localDb: {}, paymentsState: null },
      commit: async ({ expectedVersion }) => ({ version: expectedVersion + 1 }),
    } });
  await withServer(server, async (call) => {
    const register = await call('/api/auth/register', { method: 'POST',
      body: { email: 'a@example.com', password: 'fake-long-enough-password',
        ageDeclared18: true } });
    assert.equal(register.status, 403);
    assert.equal(register.body.error, 'social_login_required');
    const login = await call('/api/auth/login', { method: 'POST',
      body: { email: 'a@example.com', password: 'fake-long-enough-password' } });
    assert.equal(login.status, 403);
    assert.equal(login.body.error, 'social_login_required');
    const simulate = await call('/api/payments/simulate-success',
      { method: 'POST', body: { reference: 'x' } });
    assert.equal(simulate.status, 404);
    // The board route in staging serves no unsigned code either.
    const board = await call('/api/board');
    assert.ok(!JSON.stringify(board.body).includes('FORGED1'));
  });
});

function totp(secretBase32, at = Date.now()) {
  const alphabet = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567';
  let bits = '';
  for (const ch of secretBase32) bits += alphabet.indexOf(ch).toString(2).padStart(5, '0');
  const key = Buffer.from((bits.match(/.{8}/g) || []).map((b) => parseInt(b, 2)));
  const counter = Buffer.alloc(8);
  counter.writeBigUInt64BE(BigInt(Math.floor(at / 30000)));
  const digest = createHmac('sha1', key).update(counter).digest();
  const offset = digest[digest.length - 1] & 15;
  return String((digest.readUInt32BE(offset) & 0x7fffffff) % 1000000).padStart(6, '0');
}

test('W0-05 admin placeholder auth is unreachable in deployed mode', async () => {
  assert.throws(() => createAdminApp({ env: { GOAT_ENV: 'staging',
    ADMIN_UI_LOCAL_PASSWORD: 'fake-shared-local-only',
    GOAT_DAILY_RUNS_DIR: '/tmp/wave0-empty' } }), /deployed|placeholder/i);
  assert.throws(() => createAdminApp({ env: { GOAT_ENV: 'production',
    GOAT_ADMIN_STATE_DIR: mkdtempSync(join(tmpdir(), 'wave0-admin-')),
    GOAT_DAILY_RUNS_DIR: '/tmp/wave0-empty' } }), /deployed|placeholder|credential/i);
  // Owner password hash alone is not enough deployed: second factor
  // enrolment is required, and with it sign in works.
  const fakeTotpValue = 'JBSWY3DPEHPK3PXP';
  const baseEnv = { GOAT_ENV: 'staging', GOAT_DAILY_RUNS_DIR: '/tmp/wave0-empty',
    GOAT_KILL_SWITCH_PATH: '/tmp/wave0-kill.json',
    GOAT_ANNOUNCEMENTS_PATH: '/tmp/wave0-announcements.json',
    ADMIN_UI_LOCAL_PASSWORD_HASH: hashLocalPassword('fake-owner-password-1') };
  // Deployed administrator storage is Neon only since referral
  // slice 2, so the auth assertions run against a fake Neon
  // snapshot. No live database or credential is used.
  const fakeNeonStorage = () => ({
    mode: 'neon', label: 'Neon subscriber storage', version: 1,
    state: {
      localDb: { users: [], checkouts: [], entitlements: [], founding: [],
        trials: [], supportThreads: [], codeHubEntries: [], challengeEntries: [] },
      paymentsState: null,
      adminState: { adminAudit: [], adminRecords: null, adminControls: null },
    },
    commit: async ({ expectedVersion }) => ({ version: expectedVersion + 1 }),
  });
  await withServer(createAdminApp({ env: baseEnv, adminStorage: fakeNeonStorage() }), async (call) => {
    const refused = await call('/api/auth/login', { method: 'POST',
      body: { password: 'fake-owner-password-1', username: 'owner' } });
    assert.equal(refused.status, 401);
    const placeholder = await call('/api/auth/login', { method: 'POST',
      body: { password: 'fake-owner-password-1', username: 'admin' } });
    assert.equal(placeholder.status, 401);
  });
  const enrolled = { ...baseEnv,
    ADMIN_UI_ACCOUNT_TOTP_SECRETS: JSON.stringify({ owner: fakeTotpValue }) };
  await withServer(createAdminApp({ env: enrolled, adminStorage: fakeNeonStorage() }), async (call) => {
    const ok = await call('/api/auth/login', { method: 'POST',
      body: { password: 'fake-owner-password-1', username: 'owner', totp: totp(fakeTotpValue) } });
    assert.equal(ok.status, 200, JSON.stringify(ok.body));
  });
});

test('W0-05 owner personal fields wait for audit, export raises a local alert', async () => {
  const env = { ADMIN_UI_LOCAL_PASSWORD: 'local-admin-placeholder',
    GOAT_DAILY_RUNS_DIR: '/tmp/wave0-empty' };
  await withServer(createAdminApp({ env }), async (call) => {
    const login = await call('/api/auth/login', { method: 'POST',
      body: { password: 'local-admin-placeholder', username: 'owner' } });
    const token = login.body.token;
    const opened = await call('/api/operations/personal-record',
      { method: 'POST', token, body: { recordReference: 'case-x' } });
    assert.equal(opened.status, 200);
    const exported = await call('/api/operations/export',
      { method: 'POST', token, body: {} });
    assert.equal(exported.status, 200, JSON.stringify(exported.body));
    assert.equal(exported.body.exportAlert.source, 'operations-export');
    const notes = await call('/api/notifications', { token });
    assert.ok(notes.body.alertsList.some((a) => a.source === 'operations-export'),
      'export alert is recorded locally while Slack capture is a Peter step');
    const audit = await call('/api/audit', { token });
    // The audit route lists newest first. Chain order is the reverse.
    const chainEntries = [...audit.body.entries].reverse();
    const actions = chainEntries.map((e) => e.action);
    assert.ok(actions.indexOf('operations.personal_record_opened')
      < actions.indexOf('operations.export_approved'));
    assert.equal(verifyAuditChain(chainEntries).ok, true);
    const tampered = structuredClone(chainEntries);
    tampered[0].reason = 'rewritten after the fact';
    assert.equal(verifyAuditChain(tampered).ok, false);
  });
  // Audit store failure: no personal fields leave, plain 503.
  const inner = createMemoryAuditStore();
  const failing = { kind: 'memory',
    append(fields) {
      if (fields.action === 'operations.personal_record_opened') {
        throw new Error('audit unavailable');
      }
      return inner.append(fields);
    },
    entries: () => inner.entries(), verify: () => inner.verify() };
  await withServer(createAdminApp({ env, auditStore: failing }), async (call) => {
    const login = await call('/api/auth/login', { method: 'POST',
      body: { password: 'local-admin-placeholder', username: 'owner' } });
    const opened = await call('/api/operations/personal-record',
      { method: 'POST', token: login.body.token, body: { recordReference: 'case-y' } });
    assert.equal(opened.status, 503);
    assert.equal(opened.body.error, 'audit_store_corrupt');
    assert.ok(!JSON.stringify(opened.body).includes('full_record'));
  });
});

test('W0-06 compose keeps one isolated stack and signed board only', () => {
  const root = new URL('../../../', import.meta.url).pathname;
  const read = (p) => readFileSync(root + p, 'utf8');
  const input = { dockerfile: read('deploy/Dockerfile'),
    compose: read('deploy/docker-compose.coolify.yml'),
    dockerignore: read('.dockerignore') };
  assert.deepEqual(validateDeployConfig(input), { ok: true, problems: [] });
  for (const broken of [
    input.compose.replace(/networks:[\s\S]*$/, ''),
    input.compose.replace(/^\s+mem_limit:.*$/m, ''),
    input.compose.replace(/^\s+GOAT_BOARD_REQUIRE_SIGNED:.*$/m, ''),
    input.compose.replace(/^\s+BUNDLE_SIGNING_PUBLIC_KEY:.*$/m, ''),
  ]) {
    assert.equal(validateDeployConfig({ ...input, compose: broken }).ok, false);
  }
});
