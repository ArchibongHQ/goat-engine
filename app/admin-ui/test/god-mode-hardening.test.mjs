// God Mode hardening slice. Test change reason: Peter ordered every
// pending access and server item implemented, so these tests name the
// owner stand-in, silent identity, spoofed elevation, in-memory grant,
// caller titled alert and unaudited view gaps before the fix.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createHmac } from 'node:crypto';
import { mkdtempSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createApp, ROUTES, hashLocalPassword } from '../server.mjs';
import {
  checkPermission, assignPermission, createNotificationRouter,
  defaultToolRegistry, registerChannel, PERMISSION_CATALOGUE,
} from '../notification-rbac.mjs';
import { defaultRestrictions, openPersonalRecord } from '../god-mode.mjs';

const PASSWORD = 'local-admin-placeholder';
const OWNER_PASSWORD = 'fake-owner-test-password';
const SUPPORT_PASSWORD = 'fake-support-test-password';

async function start({ seed = {}, env = {}, now } = {}) {
  const server = createApp({
    seed,
    env: { ADMIN_UI_LOCAL_PASSWORD: PASSWORD,
      GOAT_DAILY_RUNS_DIR: '/tmp/goat-admin-empty-board-history-for-tests',
      ...env },
    ...(now ? { now } : {}),
  });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  const base = `http://127.0.0.1:${server.address().port}`;
  const call = async (path, { method = 'GET', token, body } = {}) => {
    const res = await fetch(base + path, {
      method,
      headers: { 'content-type': 'application/json',
        ...(token ? { authorization: `Bearer ${token}` } : {}) },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    return { status: res.status, body: await res.json().catch(() => ({})) };
  };
  const login = async (username, password = PASSWORD, extra = {}) => {
    const r = await call('/api/auth/login',
      { method: 'POST', body: { username, password, ...extra } });
    assert.equal(r.status, 200, JSON.stringify(r.body));
    return r.body.token;
  };
  const stepped = async (username, password = PASSWORD, extra = {}) => {
    const token = await login(username, password, extra);
    const r = await call('/api/auth/step-up',
      { method: 'POST', token, body: { password, ...extra } });
    assert.equal(r.status, 200, JSON.stringify(r.body));
    return token;
  };
  return { server, call, login, stepped, close: () => server.close() };
}

function totp(secret, at = Date.now()) {
  const alphabet = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567';
  let bits = '';
  for (const ch of secret.replace(/=+$/, '').toUpperCase()) {
    bits += alphabet.indexOf(ch).toString(2).padStart(5, '0');
  }
  const key = Buffer.from(bits.match(/.{8}/g).map((b) => parseInt(b, 2)));
  const counter = Buffer.alloc(8);
  counter.writeBigUInt64BE(BigInt(Math.floor(at / 30000)));
  const digest = createHmac('sha1', key).update(counter).digest();
  const offset = digest[digest.length - 1] & 15;
  const code = (digest.readUInt32BE(offset) & 0x7fffffff) % 1000000;
  return String(code).padStart(6, '0');
}

test('every route declares a catalogue permission and support is a real role', async () => {
  for (const route of ROUTES) {
    assert.ok(PERMISSION_CATALOGUE.includes(route.permission),
      `${route.method} ${route.path} permission`);
  }
  const app = await start({ seed: {
    users: [{ id: 'u1', email: 'person@example.com', displayName: 'Real Person',
      tier: 'jjc', status: 'active' }],
    supportQueue: [{ id: 's1', title: 'Help', status: 'pending',
      email: 'person@example.com', draft: null }],
  } });
  try {
    const support = await app.login('support');
    const queue = await app.call('/api/support', { token: support });
    assert.equal(queue.status, 200, JSON.stringify(queue.body));
    assert.equal(JSON.stringify(queue.body).includes('person@example.com'), false);
    const users = await app.call('/api/users', { token: support });
    assert.equal(users.status, 200, JSON.stringify(users.body));
    assert.equal(JSON.stringify(users.body).includes('person@example.com'), false);
    assert.equal(JSON.stringify(users.body).includes('Real Person'), false);
    const payments = await app.call('/api/payments', { token: support });
    assert.equal(payments.status, 403);
    const viewer = await app.login('viewer');
    assert.equal((await app.call('/api/users', { token: viewer })).status, 403);
    assert.equal((await app.call('/api/payments', { token: viewer })).status, 403);
    const owner = await app.login('owner');
    const ownerUsers = await app.call('/api/users', { token: owner });
    assert.equal(ownerUsers.status, 200);
    assert.equal(JSON.stringify(ownerUsers.body).includes('person@example.com'), true);
    const audit = await app.call('/api/audit', { token: owner });
    assert.ok(audit.body.entries.some((e) => e.action === 'route.view'
      && e.target === '/api/users' && e.actor === 'local-support'));
    assert.equal(audit.body.retention.deletion, 'disabled');
  } finally { app.close(); }
});

test('admin is not an owner stand-in for Trinity, Analytics or support approval', async () => {
  const app = await start({ seed: {
    supportQueue: [{ id: 's1', title: 'Help', status: 'draft_prepared',
      draft: 'Reply', preparedBy: 'local-support' }],
  } });
  try {
    const admin = await app.stepped('admin');
    assert.equal((await app.call('/api/trinity', { token: admin })).status, 403);
    const analytics = await app.call('/api/analytics', { token: admin });
    assert.equal(analytics.status, 200);
    assert.equal(analytics.body.umami.state, 'not_permitted');
    assert.equal(analytics.body.clarity.state, 'not_permitted');
    const approve = await app.call('/api/support/s1/draft-approve',
      { method: 'POST', token: admin, body: { reason: 'admin tries approval' } });
    assert.equal(approve.status, 403);
    const owner = await app.stepped('owner');
    for (const permission of ['trinity.allowance.read', 'analytics.umami.read',
      'support:administer']) {
      const grant = await app.call('/api/access/assignments', {
        method: 'POST', token: owner,
        body: { subject: 'local-admin', permission, days: 1,
          reason: 'owner assignment for hardening proof' },
      });
      assert.equal(grant.status, 200, JSON.stringify(grant.body));
    }
    assert.equal((await app.call('/api/trinity', { token: admin })).status, 200);
    const assignedAnalytics = await app.call('/api/analytics', { token: admin });
    assert.notEqual(assignedAnalytics.body.umami.state, 'not_permitted');
    assert.equal(assignedAnalytics.body.clarity.state, 'not_permitted');
    const assignedApprove = await app.call('/api/support/s1/draft-approve',
      { method: 'POST', token: admin, body: { reason: 'assigned approver, not preparer' } });
    assert.equal(assignedApprove.status, 200, JSON.stringify(assignedApprove.body));
    assert.equal(assignedApprove.body.item.approvedBy, 'local-admin');
  } finally { app.close(); }
});

test('support preparer cannot approve or send own draft', async () => {
  const app = await start({ seed: {
    supportQueue: [{ id: 's1', title: 'Help', status: 'pending', draft: 'Reply' }],
  } });
  try {
    const owner = await app.stepped('owner');
    for (const permission of ['support:administer']) {
      await app.call('/api/access/assignments', { method: 'POST', token: owner,
        body: { subject: 'local-support', permission, days: 1,
          reason: 'separation proof assignment' } });
    }
    const support = await app.stepped('support');
    const prepared = await app.call('/api/support/s1/draft-prepare',
      { method: 'POST', token: support, body: { reason: 'prepare reply' } });
    assert.equal(prepared.status, 200, JSON.stringify(prepared.body));
    const approve = await app.call('/api/support/s1/draft-approve',
      { method: 'POST', token: support, body: { reason: 'approve own reply' } });
    assert.equal(approve.status, 403);
    assert.equal(approve.body.error, 'support_approval_separation');
  } finally { app.close(); }
});

test('elevation derives requester and permissions from the session', async () => {
  const app = await start();
  try {
    const ownerFirst = await app.stepped('owner');
    await app.call('/api/access/assignments', { method: 'POST',
      token: ownerFirst, body: { subject: 'local-admin',
        permission: 'access:administer', days: 1,
        reason: 'elevation approver assignment' } });
    const admin = await app.stepped('admin');
    const spoof = await app.call('/api/access/elevations', {
      method: 'POST', token: admin,
      body: { subject: 'local-admin', requester: 'local-owner',
        requesterPermissions: [], permission: 'payments:administer',
        approver: 'local-owner', reason: 'spoofed approver probe',
        hours: 1 },
    });
    assert.equal(spoof.status, 422, JSON.stringify(spoof.body));
    assert.equal(spoof.body.error, 'elevation_approval_required');
    const owner = await app.stepped('owner');
    const approved = await app.call('/api/access/elevations', {
      method: 'POST', token: owner,
      body: { subject: 'local-operator', permission: 'payments:administer',
        reason: 'owner approved elevation', hours: 1 },
    });
    assert.equal(approved.status, 200, JSON.stringify(approved.body));
    assert.equal(approved.body.grant.subject, 'local-operator');
    assert.equal(approved.body.grant.approver, 'local-owner');
    const self = await app.call('/api/access/elevations', {
      method: 'POST', token: owner,
      body: { subject: 'local-owner', permission: 'payments:administer',
        reason: 'self elevation probe', hours: 1 },
    });
    assert.equal(self.status, 422);
  } finally { app.close(); }
});

test('separation of duties and recertification suspension bind grants', () => {
  const now = Date.parse('2026-12-23T12:00:00Z');
  assert.equal(assignPermission({ actor: 'local-owner', actorRole: 'owner',
    subject: 'local-admin', permission: 'audit:administer',
    existingPermissions: ['payments:administer'], now }).error,
  'separation_of_duties');
  const staleGrant = { permission: 'payments:view', subject: 'local-admin',
    grantedAt: '2026-10-01T00:00:00Z', recertifyBy: '2026-10-31T00:00:00Z',
    expiresAt: '2027-10-01T00:00:00Z', revokedAt: null };
  assert.equal(checkPermission({ role: 'admin', grants: [staleGrant],
    section: 'payments', action: 'view', now }).error,
  'recertification_overdue');
  const recertified = { ...staleGrant, recertifiedAt: '2026-12-20T00:00:00Z',
    recertifyBy: '2027-01-19T00:00:00Z' };
  assert.equal(checkPermission({ role: 'admin', grants: [recertified],
    section: 'payments', action: 'view', now }).ok, true);
});

test('restriction toggles are consumed and personal opening can be closed', () => {
  const restrictions = defaultRestrictions();
  restrictions.personal_record_opening.enabled = false;
  assert.equal(openPersonalRecord({ purpose: 'support_case',
    caseReference: 'case-1', restrictions, actorRole: 'support' }).error,
  'personal_record_opening_disabled');
  assert.equal(openPersonalRecord({ restrictions,
    actorRole: 'owner' }).ok, true);
});

test('grants, restrictions, denied attempts, exports and router state persist', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'god-mode-access-'));
  const env = { ADMIN_ACCESS_PATH: join(dir, 'access.json'),
    ADMIN_AUDIT_LOG_PATH: join(dir, 'audit.jsonl') };
  // Relative clock injection: the export expiry is derived from the
  // injected server clock, never a fixed calendar date, so this
  // fixture cannot go stale as real time passes. The earlier fixed
  // midday 24 December 2026 expiry failed that same evening because
  // the server correctly refused an already expired export.
  const clockMs = Date.parse('2026-12-24T10:00:00.000Z');
  const now = () => new Date(clockMs);
  const exportExpiresAt = new Date(clockMs + 2 * 60 * 60 * 1000)
    .toISOString();
  const first = await start({ env, now });
  try {
    const owner = await first.stepped('owner');
    const grant = await first.call('/api/access/assignments', {
      method: 'POST', token: owner,
      body: { subject: 'local-admin', permission: 'operations:export',
        days: 2, reason: 'persist grant proof' },
    });
    assert.equal(grant.status, 200, JSON.stringify(grant.body));
    for (const name of ['export', 'external_sharing']) {
      const toggle = await first.call(
        `/api/operations/restrictions/${name}`, {
          method: 'POST', token: owner,
          body: { enabled: true, reason: 'persist toggle proof' },
        });
      assert.equal(toggle.status, 200, JSON.stringify(toggle.body));
    }
    const admin = await first.stepped('admin');
    // Negative proof: an expiry at the injected clock is already
    // expired and the server must still refuse it by name. Without
    // this attempt, removing the past expiry refusal would pass.
    const expired = await first.call('/api/operations/export', {
      method: 'POST', token: admin,
      body: { purpose: 'support_case', caseReference: 'case-9',
        secondApprover: 'local-owner', recipient: 'finance desk',
        expiresAt: new Date(clockMs).toISOString(),
        retention: 'delete after case',
        reason: 'expired export refusal proof' },
    });
    assert.equal(expired.status, 422, JSON.stringify(expired.body));
    assert.equal(expired.body.error, 'export_expiry_required');
    const exported = await first.call('/api/operations/export', {
      method: 'POST', token: admin,
      body: { purpose: 'support_case', caseReference: 'case-9',
        secondApprover: 'local-owner', recipient: 'finance desk',
        // Expiry must sit in the future whenever the suite runs;
        // a fixed December date rotted into the past and the
        // export gate refused it by name (30 Dec 2026). The slice
        // derives it from the injected server clock, which is the
        // stronger form of the same fix on main.
        expiresAt: exportExpiresAt, retention: 'delete after case',
        reason: 'persist export proof' },
    });
    assert.equal(exported.status, 200, JSON.stringify(exported.body));
    assert.ok(exported.body.exportRecord.id);
    assert.equal(exported.body.exportRecord.expiresAt, exportExpiresAt);
    const viewer = await first.login('viewer');
    assert.equal((await first.call('/api/payments', { token: viewer })).status, 403);
    const routed = await first.call('/api/notifications/route', {
      method: 'POST', token: await first.login('operator'),
      body: { severity: 'board_blocking', source: 'probe',
        title: 'person@example.com slip ABC123', section: 'board',
        soundUsers: [{ id: 'attacker', role: 'owner' }],
        reason: 'fixed title proof' },
    });
    assert.equal(routed.status, 200, JSON.stringify(routed.body));
    assert.equal(routed.body.alert.title, 'Board blocking alert');
    assert.equal(JSON.stringify(routed.body).includes('ABC123'), false);
    assert.equal(JSON.stringify(routed.body).includes('attacker'), false);
  } finally { first.close(); }
  const second = await start({ env, now });
  try {
    const owner = await second.login('owner');
    const access = await second.call('/api/access', { token: owner });
    assert.equal(access.status, 200, JSON.stringify(access.body));
    assert.ok(access.body.grants.some((g) => g.permission === 'operations:export'));
    assert.ok(access.body.deniedAttempts.some((d) => d.permission === 'payments:view'));
    assert.ok(access.body.exportRecords.some((r) => r.caseReference === 'case-9'));
    assert.ok(access.body.alerts >= 1);
    const restrictions = await second.call('/api/operations/restrictions',
      { token: owner });
    assert.equal(restrictions.body.restrictions.export.enabled, true);
  } finally { second.close(); }
});

test('quiet queue releases after quiet hours and escalation is server driven', async () => {
  let clock = Date.parse('2026-12-23T22:30:00Z'); // 23:30 WAT
  const calls = [];
  const registered = registerChannel(defaultToolRegistry(), {
    channel: 'slack', consent: 'owner', destinationLabel: 'alerts',
    destinationVerified: true, credentialRef: 'vault:notify/slack',
    actor: 'local-owner',
  });
  const router = createNotificationRouter({ registry: registered.registry,
    tools: { slack: async (call) => { calls.push(call);
      return { receiptId: 'r1' }; },
    sound: async (call) => { calls.push(call); return { receiptId: 's1' }; } },
  now: () => clock });
  const held = await router.route({ severity: 'degraded_quality',
    source: 'vendor', title: 'secret title', section: 'vendors',
    soundUsers: [{ id: 'local-operator', role: 'operator',
      soundSections: ['vendors'] }] });
  assert.equal(held.quietHoursHeld, true);
  assert.equal(held.alert.title, 'Degraded quality alert');
  assert.equal(router.state().quietQueue.length, 1);
  clock = Date.parse('2026-12-24T05:05:00Z'); // 06:05 WAT
  const released = await router.releaseQuietQueue();
  assert.deepEqual(released.released, [held.alert.id]);
  assert.equal(router.state().quietQueue.length, 0);
  assert.ok(calls.some((c) => c.tool === 'notify_slack'));
});

test('per account password and TOTP replace the shared secret locally', async () => {
  const fakeTotpSeed = 'JBSWY3DPEHPK3PXP'; // standard fake test vector
  const env = {
    ADMIN_UI_ACCOUNT_PASSWORD_HASHES: JSON.stringify({
      owner: hashLocalPassword(OWNER_PASSWORD),
      support: hashLocalPassword(SUPPORT_PASSWORD),
    }),
    ADMIN_UI_ACCOUNT_TOTP_SECRETS: JSON.stringify({ owner: fakeTotpSeed }),
  };
  const app = await start({ env });
  try {
    const sharedOwner = await app.call('/api/auth/login', { method: 'POST',
      body: { username: 'owner', password: PASSWORD } });
    assert.equal(sharedOwner.status, 401);
    const noTotp = await app.call('/api/auth/login', { method: 'POST',
      body: { username: 'owner', password: OWNER_PASSWORD } });
    assert.equal(noTotp.status, 401);
    const owner = await app.login('owner', OWNER_PASSWORD,
      { totp: totp(fakeTotpSeed) });
    const me = await app.call('/api/auth/me', { token: owner });
    assert.equal(me.body.credential.mode, 'per_account_password');
    assert.equal(me.body.credential.mfa, 'totp_enrolled');
    const supportShared = await app.call('/api/auth/login', { method: 'POST',
      body: { username: 'support', password: PASSWORD } });
    assert.equal(supportShared.status, 401);
    const support = await app.login('support', SUPPORT_PASSWORD);
    const supportMe = await app.call('/api/auth/me', { token: support });
    assert.equal(supportMe.body.credential.mfa, 'not_enrolled_blocker');
    assert.equal(JSON.stringify(supportMe.body).includes(fakeTotpSeed), false);
  } finally { app.close(); }
});
