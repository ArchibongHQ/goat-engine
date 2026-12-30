import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createApp } from '../server.mjs';

let server; let base;
const PASSWORD = 'local-admin-placeholder';

before(async () => {
  server = createApp({
    seed: { accessGrants: [{ subject: 'local-admin',
        permission: 'support:administer' }],
      restrictions: { external_sharing: true } },
    env: {
      ADMIN_UI_LOCAL_PASSWORD: PASSWORD,
      GOAT_DAILY_RUNS_DIR: '/tmp/goat-admin-empty-board-history-for-tests',
    },
  });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  base = `http://127.0.0.1:${server.address().port}`;
});
after(() => server.close());

async function call(path, { method = 'GET', token, body } = {}) {
  const res = await fetch(base + path, {
    method,
    headers: { 'content-type': 'application/json', ...(token ? { authorization: `Bearer ${token}` } : {}) },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  return { status: res.status, body: await res.json().catch(() => ({})) };
}
async function login(role) {
  const r = await call('/api/auth/login', { method: 'POST', body: { username: role, password: PASSWORD } });
  assert.equal(r.status, 200, JSON.stringify(r.body));
  return r.body.token;
}
async function steppedUpAdmin() {
  const token = await login('admin');
  const r = await call('/api/auth/step-up', { method: 'POST', token, body: { password: PASSWORD } });
  assert.equal(r.status, 200);
  return token;
}

test('auth gate: no token and bad login are refused', async () => {
  assert.equal((await call('/api/overview')).status, 401);
  assert.equal((await call('/api/audit')).status, 401);
  const bad = await call('/api/auth/login', { method: 'POST', body: { username: 'admin', password: 'wrong' } });
  assert.equal(bad.status, 401);
});

test('honest empty state: no invented users, payments or wins', async () => {
  const token = await login('viewer');
  const overview = await call('/api/overview', { token });
  assert.equal(overview.status, 200);
  assert.equal(overview.body.counts.users, 0);
  assert.equal(overview.body.counts.payments, 0);
  assert.equal(overview.body.counts.boardRuns, 0);
  const adminToken = await login('admin');
  const users = await call('/api/users', { token: adminToken });
  assert.deepEqual(users.body.users, []);
  assert.ok(users.body.tiers.length >= 4);
  const costs = await call('/api/costs', { token: adminToken });
  assert.ok(costs.body.rows.every((r) => r.spent === null && r.cap === null));
});

test('role gate: viewer is read only, operator cannot use admin actions', async () => {
  const viewer = await login('viewer');
  const mod = await call('/api/challenge/moderation/x', { method: 'POST', token: viewer, body: { decision: 'approve', reason: 'test' } });
  assert.equal(mod.status, 403);
  assert.equal((await call('/api/kill-switches', { token: viewer })).status, 403);
  const operator = await login('operator');
  assert.equal((await call('/api/kill-switches', { token: operator })).status, 200);
  const kill = await call('/api/kill-switches/feature%3Apayments', { method: 'POST', token: operator, body: { engaged: false, reason: 'test' } });
  assert.equal(kill.status, 403);
  assert.equal(kill.body.error, 'forbidden');
  assert.equal((await call('/api/audit', { token: operator })).status, 403);
});

test('step-up gate: admin without step-up cannot toggle a kill switch', async () => {
  const token = await login('admin');
  const r = await call('/api/kill-switches/feature%3Apayments', { method: 'POST', token, body: { engaged: false, reason: 'rehearsal' } });
  assert.equal(r.status, 403);
  assert.equal(r.body.error, 'step_up_required');
});

test('reason required: stepped-up admin with no reason is refused', async () => {
  const token = await steppedUpAdmin();
  const r = await call('/api/kill-switches/feature%3Apayments', { method: 'POST', token, body: { engaged: false } });
  assert.equal(r.status, 422);
  assert.equal(r.body.error, 'reason_required');
  const blank = await call('/api/feature-flags/conversion', { method: 'POST', token, body: { enabled: true, reason: '   ' } });
  assert.equal(blank.status, 422);
});

test('kill switch toggle changes state and writes an audit entry', async () => {
  const token = await steppedUpAdmin();
  const before = await call('/api/kill-switches', { token });
  const was = before.body.switches.find((s) => s.name === 'feature:payments').engaged;
  const r = await call('/api/kill-switches/feature%3Apayments', {
    method: 'POST', token, body: { engaged: !was, reason: 'rehearsing the kill switch before beta' },
  });
  assert.equal(r.status, 200);
  assert.equal(r.body.switch.engaged, !was);
  const afterList = await call('/api/kill-switches', { token });
  assert.equal(afterList.body.switches.find((s) => s.name === 'feature:payments').engaged, !was);
  const audit = await call('/api/audit', { token });
  const entry = audit.body.entries.find((e) => e.id === r.body.auditId);
  assert.ok(entry, 'audit entry exists');
  assert.equal(entry.action, 'kill_switch.toggle');
  assert.equal(entry.reason, 'rehearsing the kill switch before beta');
  assert.equal(entry.role, 'admin');
  // Restore the fail-closed default.
  await call('/api/kill-switches/feature%3Apayments', { method: 'POST', token, body: { engaged: true, reason: 'restore fail-closed default' } });
});

test('moderation action: placeholder item approved once, second decision refused', async () => {
  const operator = await login('operator');
  const made = await call('/api/local-placeholder/queue-item', {
    method: 'POST', token: operator, body: { kind: 'challenge', reason: 'rehearsing the moderation queue' },
  });
  assert.equal(made.status, 201);
  assert.equal(made.body.item.placeholder, true);
  const id = made.body.item.id;
  const noReason = await call(`/api/challenge/moderation/${id}`, { method: 'POST', token: operator, body: { decision: 'approve' } });
  assert.equal(noReason.status, 422);
  const ok = await call(`/api/challenge/moderation/${id}`, { method: 'POST', token: operator, body: { decision: 'approve', reason: 'placeholder entry is clean' } });
  assert.equal(ok.status, 200);
  assert.equal(ok.body.item.status, 'approved');
  const again = await call(`/api/challenge/moderation/${id}`, { method: 'POST', token: operator, body: { decision: 'reject', reason: 'second try' } });
  assert.equal(again.status, 409);
});

test('code hub moderation reject and support draft approve are real state changes', async () => {
  const operator = await login('operator');
  const post = await call('/api/local-placeholder/queue-item', { method: 'POST', token: operator, body: { kind: 'code-hub', reason: 'rehearsal' } });
  const rejected = await call(`/api/code-hub/moderation/${post.body.item.id}`, {
    method: 'POST', token: operator, body: { decision: 'reject', reason: 'placeholder post breaks queue rules' },
  });
  assert.equal(rejected.body.item.status, 'rejected');

  const thread = await call('/api/local-placeholder/queue-item', { method: 'POST', token: operator, body: { kind: 'support', reason: 'rehearsal' } });
  const prepared = await call(`/api/support/${thread.body.item.id}/draft-prepare`, {
    method: 'POST', token: operator, body: { reason: 'draft ready for owner', editedDraft: 'Edited local placeholder draft.' },
  });
  assert.equal(prepared.body.item.status, 'draft_prepared');
  const operatorApprove = await call(`/api/support/${thread.body.item.id}/draft-approve`, {
    method: 'POST', token: operator, body: { reason: 'operator is not the owner' },
  });
  assert.equal(operatorApprove.status, 403);
  const owner = await steppedUpAdmin();
  const approved = await call(`/api/support/${thread.body.item.id}/draft-approve`, {
    method: 'POST', token: owner, body: { reason: 'draft reads correctly' },
  });
  assert.equal(approved.status, 200);
  assert.equal(approved.body.item.status, 'draft_approved');
  assert.equal(approved.body.item.draft, 'Edited local placeholder draft.');
  assert.equal(approved.body.sent, false);
});

test('feature flag toggle needs admin plus step-up and audits', async () => {
  const token = await steppedUpAdmin();
  const r = await call('/api/feature-flags/conversion', { method: 'POST', token, body: { enabled: true, owner: 'ops-owner', expiresAt: '2027-06-01T00:00:00.000Z', reason: 'local rehearsal only' } });
  assert.equal(r.status, 200);
  assert.equal(r.body.flag.enabled, true);
  const flags = await call('/api/feature-flags', { token });
  assert.equal(flags.body.flags.find((f) => f.name === 'conversion').enabled, true);
  await call('/api/feature-flags/conversion', { method: 'POST', token, body: { enabled: false, reason: 'restore off' } });
});

test('vendor status is placeholder only and carries no secret values', async () => {
  const token = await login('viewer');
  const r = await call('/api/vendors', { token });
  assert.ok(r.body.vendors.length >= 10);
  assert.ok(r.body.vendors.every((v) => v.status === 'placeholder_not_configured'));
  assert.ok(!JSON.stringify(r.body).includes(PASSWORD));
});

test('unknown switch and unknown routes fail cleanly', async () => {
  const token = await steppedUpAdmin();
  const r = await call('/api/kill-switches/feature%3Anope', { method: 'POST', token, body: { engaged: true, reason: 'test' } });
  assert.equal(r.status, 404);
  assert.equal((await call('/api/nope', { token })).status, 404);
});

test('index page carries every admin screen and no banned writing', () => {
  const html = readFileSync(new URL('../index.html', import.meta.url), 'utf8');
  for (const label of ['Overview', 'Users and tiers', 'Entitlements', 'Payments and reconciliation',
    'Board runs and withheld incidents', 'Challenge moderation and prizes', 'Code Hub moderation queue',
    'Support queue and draft approval', 'Costs vs caps', 'Kill switches', 'Audit log viewer',
    'Vendor status', 'Feature flags']) {
    assert.ok(html.includes(label), `screen label present: ${label}`);
  }
  assert.ok(!html.includes(String.fromCharCode(0x2014)), 'no banned dash character');
  assert.ok(!html.toLowerCase().includes('jar' + 'vis'), 'no banned name');
  const serverSource = readFileSync(new URL('../server.mjs', import.meta.url), 'utf8');
  assert.ok(!serverSource.includes(String.fromCharCode(0x2014)), 'no banned dash character in server');
  assert.ok(!serverSource.toLowerCase().includes('jar' + 'vis'), 'no banned name in server');
});

test('owner is unfettered in every view and still audited', async () => {
  const owner = await login('owner');
  for (const audience of ['owner', 'admin', 'operator', 'support',
    'viewer', 'demonstration', 'masked_support', 'aggregate']) {
    const view = await call(`/api/operations?audience=${audience}`,
      { token: owner });
    assert.equal(view.status, 200, audience);
    assert.equal(view.body.audienceView, audience);
  }
  const viewer = await login('viewer');
  assert.equal((await call('/api/operations?audience=owner',
    { token: viewer })).status, 403);
  const opened = await call('/api/operations/personal-record', {
    method: 'POST', token: owner, body: { recordReference: 'case-x' } });
  assert.equal(opened.status, 200);
  assert.equal(opened.body.record.identity, 'visible_to_owner');
  assert.equal(opened.body.record.fields, 'full_record');
  const exported = await call('/api/operations/export', {
    method: 'POST', token: owner, body: {} });
  assert.equal(exported.status, 200);
  const assigned = await call('/api/operations/restrictions/export', {
    method: 'POST', token: owner,
    body: { enabled: true, assignedRoles: ['operator'] } });
  assert.equal(assigned.status, 200);
  assert.deepEqual(assigned.body.restrictions.export.roles,
    ['owner', 'operator']);
  const audit = await call('/api/audit', { token: owner });
  assert.equal(audit.status, 200);
  const ownerEntries = audit.body.entries.filter((e) => e.role === 'owner');
  assert.ok(ownerEntries.some((e) => e.action === 'operations.view'));
  assert.ok(ownerEntries.some(
    (e) => e.action === 'operations.personal_record_opened'));
  assert.ok(ownerEntries.some((e) => e.action === 'operations.export_approved'));
  assert.ok(ownerEntries.some(
    (e) => e.action === 'operations.restriction_changed'));
});

test('owner assigns and revokes admin access through the server', async () => {
  const owner = await login('owner');
  const assigned = await call('/api/access/assignments', {
    method: 'POST', token: owner,
    body: { subject: 'local-admin', permission: 'payments:view', days: 7 } });
  assert.equal(assigned.status, 200);
  assert.equal(assigned.body.grant.subject, 'local-admin');
  assert.ok(assigned.body.grant.expiresAt);
  const admin = await login('admin');
  assert.equal((await call('/api/access/assignments', {
    method: 'POST', token: admin,
    body: { subject: 'local-admin', permission: 'audit:view' } })).status, 403);
  const revoked = await call('/api/access/assignments/revoke', {
    method: 'POST', token: owner,
    body: { subject: 'local-admin', permission: 'payments:view' } });
  assert.equal(revoked.status, 200);
  assert.ok(revoked.body.grant.revokedAt);
  const audit = await call('/api/audit', { token: owner });
  assert.ok(audit.body.entries.some(
    (e) => e.action === 'access.assignment_granted' && e.role === 'owner'));
  assert.ok(audit.body.entries.some(
    (e) => e.action === 'access.assignment_revoked' && e.role === 'owner'));
});
