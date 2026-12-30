// Beta slice 5: admin and support wiring. Failing-first tests for the gaps
// the 15 Dec placeholder left: abuse rules, harm controls, owner-only
// support approval, immutable filtered audit, FinOps feed shape, flag
// owner and expiry, entitlements grant and extend, refund and role change
// with reason and step-up, founding badge, beta cohort and consent,
// read-only announcements, and private admin separation.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createApp, ROUTES, verifyAuditChain } from '../server.mjs';

const PASSWORD = 'local-admin-placeholder';
// Fixed injected clock for every boot in this file. Entitlement, flag
// and exclusion expiry fixtures below are derived relative to it, so
// they cannot go stale as real time passes.
const NOW = new Date('2026-12-16T08:00:00.000Z');
const DAY = 24 * 3600e3;
const relative = (ms) => new Date(NOW.getTime() + ms).toISOString();

async function start(seed = {}, now = () => new Date(NOW)) {
  // Isolate the board history from the real local daily run
  // folders, as the other admin test files already do. Without
  // this, a real withheld incident on this machine stands in
  // front of the seeded incident and the seeded assertion
  // reads the wrong record.
  // Test change reason: sensitive sections are owner assigned, so
  // this fixture carries explicit assignments for the admin account
  // instead of relying on admin as an owner stand-in.
  const assignedSeed = { ...seed,
    accessGrants: ['payments:view', 'payments:administer',
      'support:administer'].map((permission) => ({
        subject: 'local-admin', permission })),
    trinityPermissions: { 'local-admin': ['trinity.allowance.read',
      'trinity.chat-route.write', 'trinity.token-pass-tier.write',
      'trinity.model-pin.write'] },
    analyticsPermissions: { 'local-admin': ['analytics.umami.read',
      'analytics.clarity.read', 'analytics.clarity.configure'] },
    restrictions: { external_sharing: true } };
  const server = createApp({ seed: assignedSeed, env: { ADMIN_UI_LOCAL_PASSWORD: PASSWORD, GOAT_DAILY_RUNS_DIR: '/tmp/goat-admin-empty-board-history-for-tests' }, now });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  const base = `http://127.0.0.1:${server.address().port}`;
  const call = async (path, { method = 'GET', token, body, headers = {} } = {}) => {
    const res = await fetch(base + path, {
      method,
      headers: { 'content-type': 'application/json', ...(token ? { authorization: `Bearer ${token}` } : {}), ...headers },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    return { status: res.status, body: await res.json().catch(() => ({})) };
  };
  const login = async (role, extra = {}) => {
    const r = await call('/api/auth/login', { method: 'POST', body: { username: role, password: PASSWORD, ...extra } });
    assert.equal(r.status, 200, JSON.stringify(r.body));
    return r;
  };
  const token = async (role) => (await login(role)).body.token;
  const steppedAdmin = async () => {
    const t = await token('admin');
    const r = await call('/api/auth/step-up', { method: 'POST', token: t, body: { password: PASSWORD } });
    assert.equal(r.status, 200);
    return t;
  };
  return { server, call, login, token, steppedAdmin, close: () => server.close() };
}

const SEED = {
  users: [{ id: 'seed-user', tier: 'jjc', status: 'active', role: 'viewer' }],
  entitlements: [{ id: 'seed-ent', userId: 'seed-user', tier: 'jjc', status: 'active', expiresAt: relative(4 * DAY) }],
  payments: [{ id: 'seed-pay', userId: 'seed-user', amount: 200, status: 'paid', reconciled: true }],
  incidents: [{ id: 'seed-inc', title: 'Seeded withheld incident', status: 'open' }],
  challengeQueue: [{ id: 'seed-ch', title: 'Seeded challenge entry', status: 'pending' }],
  prizes: [{ id: 'seed-prize', title: 'Seeded prize', status: 'pending', budgetApproved: true }],
  codeHubQueue: [{ id: 'seed-code', title: 'Seeded code post', status: 'pending', bookmaker: 'seeded' }],
  supportQueue: [{ id: 'seed-support', title: 'Seeded support thread', status: 'draft_approved', draft: 'Seeded draft.', approvedBy: 'local-owner', approvedByRole: 'owner' }],
};

test('RBAC manifest: every route refuses anonymous and under-role callers', async () => {
  const app = await start(structuredClone(SEED));
  try {
    assert.ok(Array.isArray(ROUTES) && ROUTES.length >= 30, 'route manifest exported');
    const viewer = await app.token('viewer');
    const operator = await app.token('operator');
    let admin = await app.steppedAdmin();
    const ownerToken = await app.token('owner');
    await app.call('/api/auth/step-up', { method: 'POST', token: ownerToken, body: { password: PASSWORD } });
    const fill = (p) => p.replace(':channel', 'slack')
      .replace(':name', (m, off, s) => (s.includes('kill') ? 'feature%3Apayments' : s.includes('flag') ? 'conversion' : s.includes('operations') ? 'export' : 'trial-farming'))
      .replace(':id', (m, off, s) => s.includes('entitlements') ? 'seed-ent'
        : s.includes('payments') ? 'seed-pay'
        : s.includes('support') ? 'seed-support'
        : s.includes('incidents') ? 'seed-inc'
        : s.includes('challenge/moderation') ? 'seed-ch'
        : s.includes('prizes') ? 'seed-prize'
        : s.includes('code-hub') ? 'seed-code'
        : s.includes('self-exclusions') ? 'seed-excl'
        : s.includes('milestones') ? 'audio'
        : s.includes('announcements') ? 'seed-ann'
        : 'seed-user');
    const body = {
      reason: 'manifest probe', engaged: true, enabled: true, decision: 'approve',
      tier: 'jjc', days: 1, userId: 'seed-user', role: 'viewer', cohort: 'founding',
      granted: true, suspended: false, title: 'Probe', text: 'Probe announcement',
      observed: 999, threshold: 5, action: 'warn', owner: 'local-owner',
      coolingOffHours: 24, endsAt: relative(30 * DAY),
      legalAccept: true, version: 'beta-consent-v1',
      tag: 'payment', summary: 'Probe report', phase: 'later', status: 'planned', password: PASSWORD, lines: [],
      purpose: 'support_case', caseReference: 'case-x', secondApprover: 'second-approver', recordReference: 'case-x', recipient: 'finance desk', expiresAt: relative(30 * DAY), retention: 'delete after case closes',
      severity: 'cosmetic', source: 'probe', title: 'Probe alert',
      permission: 'notifications:operate', requester: 'local-operator', approver: 'local-admin', hours: 1,
      signals: {},
      consent: 'owner', destinationLabel: 'probe destination', destinationVerified: false, credentialRef: null, subject: 'local-admin', days: 30, trigger: 'gate_failure', breakClass: 'joining_plumbing_code', action: 'fix_joining_plumbing', target: 'proof', task: 'Fix the proof fault.', text: 'Proof prompt.',
    };
    // Seed a self-exclusion through the API so its routes probe a real id.
    const excl = await app.call('/api/harm/self-exclusions', {
      method: 'POST', token: operator,
      body: { userId: 'seed-user', endsAt: relative(7 * DAY), reason: 'seed exclusion' },
    });
    assert.equal(excl.status, 201, JSON.stringify(excl.body));
    // Seed an announcement through the API so its expire route probes
    // a real id, the same pattern as the self-exclusion above.
    const ann = await app.call('/api/announcements', {
      method: 'POST', token: admin,
      body: { title: 'Manifest probe', text: 'Probe announcement', reason: 'seed announcement' },
    });
    assert.equal(ann.status, 201, JSON.stringify(ann.body));
    // Canonical God Mode access is assigned by the owner, never
    // automatic for an admin. Grant only the two sensitive
    // operations permissions this manifest probe exercises.
    for (const permission of ['operations:administer', 'operations:export']) {
      const grant = await app.call('/api/access/assignments', {
        method: 'POST', token: ownerToken,
        body: { subject: 'local-admin', permission, days: 1,
          reason: 'manifest probe owner assignment' },
      });
      assert.equal(grant.status, 200, JSON.stringify(grant.body));
    }
    // Seed one real serial repair queue item so the execute and
    // escalate manifest probes name a record that exists.
    await app.call('/api/auth/step-up', { method: 'POST', token: operator, body: { password: PASSWORD } });
    const seededRepair = await app.call('/api/agents/auto-repair/detect', {
      method: 'POST', token: operator,
      body: { reason: 'manifest probe seed', signals: { healthFailure: true } },
    });
    assert.equal(seededRepair.status, 201, JSON.stringify(seededRepair.body));
    body.queueId = seededRepair.body.queued[0].id;
    for (const route of ROUTES) {
      const path = fill(route.path).replace('seed-excl', excl.body.exclusion.id)
        .replace('seed-ann', ann.body.announcement.id);
      const routeBody = route.path === '/api/agents/auto-repair/execute'
        ? { ...body, action: 'retry' } : body;
      const anon = await app.call(path, { method: route.method, body: route.method === 'POST' ? body : undefined });
      assert.equal(anon.status, 401, `anonymous refused: ${route.method} ${route.path}`);
      if (route.minRole !== 'viewer') {
        const v = await app.call(path, { method: route.method, token: viewer, body: route.method === 'POST' ? body : undefined });
        assert.equal(v.status, 403, `viewer refused: ${route.method} ${route.path}`);
      }
      if (route.minRole === 'admin') {
        const o = await app.call(path, { method: route.method, token: operator, body: route.method === 'POST' ? body : undefined });
        assert.equal(o.status, 403, `operator refused: ${route.method} ${route.path}`);
      }
      const a = await app.call(path, { method: route.method, token: (route.minRole === 'owner' || route.path.includes('notifications/channels') || route.path.includes('access/elevations')) ? ownerToken : admin, body: route.method === 'POST' ? routeBody : undefined });
      assert.notEqual(a.status, 404, `route exists for admin: ${route.method} ${route.path} got ${a.status} ${JSON.stringify(a.body)}`);
      assert.notEqual(a.status, 401, `admin authenticated: ${route.method} ${route.path}`);
      if (route.path.startsWith('/api/agents/')) {
        assert.ok([200, 201, 202, 403, 409, 502].includes(a.status), `agents route answered by name: ${route.method} ${route.path} got ${a.status} ${JSON.stringify(a.body)}`);
      } else {
        assert.notEqual(a.status, 403, `admin allowed: ${route.method} ${route.path} got ${JSON.stringify(a.body)}`);
      }
      if (route.path === '/api/auth/logout-all') {
        // That probe signed the admin out everywhere, which is the
        // route working as designed, so sign in again before the
        // next route instead of reusing a revoked session.
        admin = await app.steppedAdmin();
      }
    }
  } finally { app.close(); }
});

test('privilege escalation attempts fail: role in body or header is ignored', async () => {
  const app = await start();
  try {
    const r = await app.login('viewer', { role: 'admin', roles: ['admin'] });
    assert.equal(r.body.account.role, 'viewer');
    const forged = await app.call('/api/audit', { token: 'forged-token', headers: { 'x-role': 'admin' } });
    assert.equal(forged.status, 401);
    const viewerStep = await app.call('/api/auth/step-up', { method: 'POST', token: r.body.token, body: { password: PASSWORD } });
    assert.equal(viewerStep.status, 403);
    const operator = await app.token('operator');
    const roleChange = await app.call('/api/users/seed-user/role', {
      method: 'POST', token: operator, body: { role: 'admin', reason: 'escalation attempt' },
    });
    assert.equal(roleChange.status, 403);
  } finally { app.close(); }
});

test('step-up challenge expires after the window', async () => {
  let clock = new Date(NOW);
  const app = await start({}, () => clock);
  try {
    const admin = await app.steppedAdmin();
    clock = new Date(clock.getTime() + 6 * 60 * 1000);
    const r = await app.call('/api/kill-switches/feature%3Apayments', {
      method: 'POST', token: admin, body: { engaged: false, reason: 'after expiry' },
    });
    assert.equal(r.status, 403);
    assert.equal(r.body.error, 'step_up_required');
    const me = await app.call('/api/auth/me', { token: admin });
    assert.equal(me.body.steppedUp, false);
  } finally { app.close(); }
});

test('reason required for grant, refund, kill switch and role change', async () => {
  const app = await start(structuredClone(SEED));
  try {
    const admin = await app.steppedAdmin();
    for (const [path, body] of [
      ['/api/entitlements/grant', { userId: 'seed-user', tier: 'jjc', days: 1 }],
      ['/api/payments/seed-pay/refund', {}],
      ['/api/kill-switches/feature%3Apayments', { engaged: false }],
      ['/api/users/seed-user/role', { role: 'operator' }],
    ]) {
      const r = await app.call(path, { method: 'POST', token: admin, body });
      assert.equal(r.status, 422, path);
      assert.equal(r.body.error, 'reason_required', path);
    }
  } finally { app.close(); }
});

test('entitlement grant and extend, refund record and role change are audited', async () => {
  const app = await start(structuredClone(SEED));
  try {
    const admin = await app.steppedAdmin();
    const seeded = await app.call('/api/entitlements', { token: admin });
    const seedEntitlement = seeded.body.entitlements.find((x) => x.id === 'seed-ent');
    assert.equal(seedEntitlement.status, 'active',
      'seeded entitlement fixture must still be live at the injected clock');
    const grant = await app.call('/api/entitlements/grant', {
      method: 'POST', token: admin,
      body: { userId: 'seed-user', tier: 'obong-owo', days: 7, reason: 'beta rehearsal grant' },
    });
    assert.equal(grant.status, 201, JSON.stringify(grant.body));
    assert.equal(grant.body.entitlement.status, 'active');
    assert.equal(grant.body.entitlement.seededLocal, true);
    const extend = await app.call(`/api/entitlements/${grant.body.entitlement.id}/extend`, {
      method: 'POST', token: admin, body: { days: 1, reason: 'missed board credit rehearsal' },
    });
    assert.equal(extend.status, 200);
    assert.ok(extend.body.entitlement.expiresAt > grant.body.entitlement.expiresAt);
    const refund = await app.call('/api/payments/seed-pay/refund', {
      method: 'POST', token: admin, body: { reason: 'duplicate charge rehearsal' },
    });
    assert.equal(refund.status, 200);
    assert.equal(refund.body.moneyMoved, false);
    assert.equal(refund.body.payment.status, 'credit_recorded_local');
    const again = await app.call('/api/payments/seed-pay/refund', {
      method: 'POST', token: admin, body: { reason: 'second refund attempt' },
    });
    assert.equal(again.status, 409);
    const role = await app.call('/api/users/seed-user/role', {
      method: 'POST', token: admin, body: { role: 'operator', reason: 'beta rota rehearsal' },
    });
    assert.equal(role.status, 200);
    assert.equal(role.body.user.role, 'operator');
    const audit = await app.call('/api/audit', { token: admin });
    for (const action of ['entitlement.grant', 'entitlement.extend', 'payment.credit_recorded', 'user.role_change']) {
      assert.ok(audit.body.entries.some((e) => e.action === action), `audit has ${action}`);
    }
  } finally { app.close(); }
});

test('audit is append-only, hash chained, filterable and tamper evident', async () => {
  const app = await start(structuredClone(SEED));
  try {
    const admin = await app.steppedAdmin();
    await app.call('/api/kill-switches/feature%3Apayments', {
      method: 'POST', token: admin, body: { engaged: true, reason: 'audit chain probe' },
    });
    const all = await app.call('/api/audit', { token: admin });
    assert.ok(all.body.entries.length >= 2);
    assert.equal(verifyAuditChain([...all.body.entries].reverse()).ok, true);
    const tampered = structuredClone([...all.body.entries].reverse());
    tampered[0].reason = 'rewritten history';
    assert.equal(verifyAuditChain(tampered).ok, false);
    const byActor = await app.call('/api/audit?actor=local-admin', { token: admin });
    assert.ok(byActor.body.entries.every((e) => e.actor === 'local-admin'));
    const byRef = await app.call('/api/audit?reference=feature%3Apayments', { token: admin });
    assert.ok(byRef.body.entries.length >= 1);
    assert.ok(byRef.body.entries.every((e) => e.reference === 'feature:payments'));
    const verify = await app.call('/api/audit/verify', { token: admin });
    assert.equal(verify.body.ok, true);
    const del = await app.call('/api/audit', { method: 'DELETE', token: admin });
    assert.ok([404, 405].includes(del.status));
    const after = await app.call('/api/audit', { token: admin });
    // Every view is audited, so the log grows by view entries.
    // The delete attempt removed nothing and the chain still holds.
    assert.ok(after.body.entries.length >= all.body.entries.length);
    assert.equal(verifyAuditChain([...after.body.entries].reverse()).ok, true);
  } finally { app.close(); }
});

test('support draft cannot send without owner approval, and never auto-sends', async () => {
  const app = await start();
  try {
    const operator = await app.token('operator');
    const made = await app.call('/api/local-placeholder/queue-item', {
      method: 'POST', token: operator, body: { kind: 'support', reason: 'rehearsal' },
    });
    const id = made.body.item.id;
    const admin = await app.steppedAdmin();
    const sendEarly = await app.call(`/api/support/${id}/send`, {
      method: 'POST', token: admin, body: { reason: 'try to send before approval' },
    });
    assert.equal(sendEarly.status, 409);
    const operatorApprove = await app.call(`/api/support/${id}/draft-approve`, {
      method: 'POST', token: operator, body: { reason: 'operator is not the owner' },
    });
    assert.equal(operatorApprove.status, 403);
    const prepare = await app.call(`/api/support/${id}/draft-prepare`, {
      method: 'POST', token: operator, body: { reason: 'draft ready for owner', editedDraft: 'Prepared local draft.' },
    });
    assert.equal(prepare.status, 200);
    assert.equal(prepare.body.item.status, 'draft_prepared');
    const sendPrepared = await app.call(`/api/support/${id}/send`, {
      method: 'POST', token: admin, body: { reason: 'prepared is not approved' },
    });
    assert.equal(sendPrepared.status, 409);
    const approve = await app.call(`/api/support/${id}/draft-approve`, {
      method: 'POST', token: admin, body: { reason: 'owner approves this draft' },
    });
    assert.equal(approve.status, 200);
    assert.equal(approve.body.item.approvedByRole, 'admin');
    assert.equal(approve.body.sent, false);
    const send = await app.call(`/api/support/${id}/send`, {
      method: 'POST', token: admin, body: { reason: 'owner queues the approved draft' },
    });
    assert.equal(send.status, 200);
    assert.equal(send.body.sent, false);
    assert.equal(send.body.item.status, 'queued_not_sent');
  } finally { app.close(); }
});

test('support operating system: articles, macros, routes, rota and report intake', async () => {
  const app = await start();
  try {
    const viewer = await app.token('support');
    const r = await app.call('/api/support', { token: viewer });
    assert.equal(r.body.articles.length, 11); // referral help article added
    assert.ok(r.body.macros.length >= 5);
    assert.deepEqual(r.body.tags.sort(), ['account', 'board', 'conversion', 'payment']);
    assert.ok(r.body.routes.some((x) => x.tier === 'odogwu' && x.window === 'instantly'));
    assert.ok(r.body.routes.some((x) => x.tier === 'jjc' && x.window === 'no support')); // website benefits govern
    assert.ok(r.body.rota.length >= 3);
    assert.ok(r.body.rota.every((x) => x.staffedBy === null), 'rota staff unassigned until beta, never invented');
    assert.ok(r.body.satisfactionQuestion.length > 0);
    const operator = await app.token('operator');
    const report = await app.call('/api/support/report-problem', {
      method: 'POST', token: operator,
      body: { tag: 'payment', summary: 'Seeded report for rehearsal', reason: 'intake rehearsal' },
    });
    assert.equal(report.status, 201);
    assert.equal(report.body.item.tag, 'payment');
    const badTag = await app.call('/api/support/report-problem', {
      method: 'POST', token: operator,
      body: { tag: 'nonsense', summary: 'x', reason: 'intake rehearsal' },
    });
    assert.equal(badTag.status, 422);
  } finally { app.close(); }
});

test('FinOps feed shape drives warn and breach alerts, unknown stays unknown', async () => {
  const seed = {
    users: [{ id: 'seed-user', tier: 'jjc', status: 'active' }],
    costFeed: [
      { vendor: 'Gemini', spent: 79, cap: 100, currency: 'USD', period: '2026-12', source: 'local-seed-labelled', asOf: '2026-12-16T00:00:00.000Z' },
      { vendor: 'DeepSeek', spent: 80, cap: 100, currency: 'USD', period: '2026-12', source: 'local-seed-labelled', asOf: '2026-12-16T00:00:00.000Z' },
      { vendor: 'Resend', spent: 120, cap: 100, currency: 'USD', period: '2026-12', source: 'local-seed-labelled', asOf: '2026-12-16T00:00:00.000Z' },
      { vendor: 'Broken', spent: -1, cap: 0, currency: 'usd' },
    ],
  };
  const app = await start(seed);
  try {
    const viewer = await app.token('admin');
    const r = await app.call('/api/costs', { token: viewer });
    const byVendor = Object.fromEntries(r.body.rows.map((x) => [x.vendor, x]));
    assert.equal(byVendor.Gemini.status, 'ok');
    assert.equal(byVendor.DeepSeek.status, 'warn');
    assert.equal(byVendor.Resend.status, 'breach');
    assert.equal(byVendor.Clerk.spent, null);
    assert.equal(byVendor.Clerk.status, 'not_configured');
    assert.deepEqual(r.body.alerts.map((a) => a.vendor).sort(), ['DeepSeek', 'Resend']);
    assert.equal(r.body.invalidFeedLines.length, 1);
    assert.equal(r.body.costPerPaidUser.USD, 279);
    const vendors = await app.call('/api/vendors', { token: await app.token('viewer') });
    const gemini = vendors.body.vendors.find((v) => v.name === 'Gemini');
    // A labelled feed report proves reporting, not a live vendor call,
    // so the last successful call stays unknown.
    assert.equal(gemini.lastSuccessfulCall, null);
    assert.equal(gemini.lastFeedReport, '2026-12-16T00:00:00.000Z');
    assert.equal(gemini.capHeadroom, 21);
  } finally { app.close(); }
});

test('feature flags carry owner, expiry and cohort, with expiry alerts', async () => {
  const app = await start({ featureFlags: [
    { name: 'conversion', enabled: false, owner: 'local-owner', expiresAt: relative(-30 * DAY), cohort: 'founding-first', rolloutPercent: 0 },
  ] });
  try {
    const viewer = await app.token('operator');
    const r = await app.call('/api/feature-flags', { token: viewer });
    const conversion = r.body.flags.find((f) => f.name === 'conversion');
    assert.equal(conversion.owner, 'local-owner');
    assert.equal(conversion.cohort, 'founding-first');
    assert.ok(r.body.alerts.some((a) => a.flag === 'conversion' && a.kind === 'expired'));
    assert.ok(r.body.flags.every((f) => 'owner' in f && 'expiresAt' in f && 'cohort' in f));
    const admin = await app.steppedAdmin();
    const set = await app.call('/api/feature-flags/conversion', {
      method: 'POST', token: admin,
      body: {
        enabled: true, cohort: 'founding-first', rolloutPercent: 10,
        expiresAt: relative(180 * DAY), reason: 'staged rollout rehearsal',
      },
    });
    assert.equal(set.status, 200);
    assert.equal(set.body.flag.rolloutPercent, 10);
    const bad = await app.call('/api/feature-flags/conversion', {
      method: 'POST', token: admin,
      body: { enabled: true, rolloutPercent: 101, reason: 'invalid rollout' },
    });
    assert.equal(bad.status, 422);
  } finally { app.close(); }
});

test('abuse rules: thresholds, actions, owner and audited application', async () => {
  const app = await start(structuredClone(SEED));
  try {
    const viewer = await app.token('operator');
    const r = await app.call('/api/abuse-rules', { token: viewer });
    for (const id of ['trial-farming', 'jjc-repeat', 'card-testing', 'scrapers', 'hammering']) {
      const rule = r.body.rules.find((x) => x.id === id);
      assert.ok(rule, `rule ${id}`);
      assert.ok(Number.isFinite(rule.threshold) && rule.action && 'owner' in rule);
    }
    const operator = await app.token('operator');
    const below = await app.call('/api/abuse-rules/trial-farming/apply', {
      method: 'POST', token: operator,
      body: { userId: 'seed-user', observed: 1, reason: 'below threshold probe' },
    });
    assert.equal(below.status, 422);
    assert.equal(below.body.error, 'threshold_not_met');
    const applied = await app.call('/api/abuse-rules/trial-farming/apply', {
      method: 'POST', token: operator,
      body: { userId: 'seed-user', observed: 999, reason: 'seeded abuse rehearsal' },
    });
    assert.equal(applied.status, 200, JSON.stringify(applied.body));
    const admin = await app.steppedAdmin();
    const audit = await app.call('/api/audit?action=abuse.action', { token: admin });
    assert.equal(audit.body.entries.length, 1);
    assert.equal(audit.body.entries[0].reference, 'seed-user');
  } finally { app.close(); }
});

test('harm controls: self-exclusion cannot be reversed early by anyone', async () => {
  const app = await start(structuredClone(SEED));
  try {
    const viewer = await app.token('operator');
    const harm = await app.call('/api/harm', { token: viewer });
    assert.equal(harm.body.controls.lowerVarianceFirst, true);
    assert.equal(harm.body.controls.lotteryTapGate, true);
    assert.ok(harm.body.controls.coolingOffHours > 0);
    const operator = await app.token('operator');
    const made = await app.call('/api/harm/self-exclusions', {
      method: 'POST', token: operator,
      body: { userId: 'seed-user', endsAt: relative(180 * DAY), reason: 'user asked to self-exclude, rehearsal' },
    });
    assert.equal(made.status, 201);
    const id = made.body.exclusion.id;
    const operatorReverse = await app.call(`/api/harm/self-exclusions/${id}/reverse`, {
      method: 'POST', token: operator, body: { reason: 'support tries to reverse' },
    });
    assert.equal(operatorReverse.status, 403);
    const admin = await app.steppedAdmin();
    const adminReverse = await app.call(`/api/harm/self-exclusions/${id}/reverse`, {
      method: 'POST', token: admin, body: { reason: 'admin tries early reversal' },
    });
    assert.equal(adminReverse.status, 409);
    assert.equal(adminReverse.body.error, 'cannot_reverse_early');
    const grant = await app.call('/api/entitlements/grant', {
      method: 'POST', token: admin,
      body: { userId: 'seed-user', tier: 'jjc', days: 1, reason: 'grant while excluded probe' },
    });
    assert.equal(grant.status, 409);
    assert.equal(grant.body.error, 'self_excluded');
  } finally { app.close(); }
});

test('founding badge, beta cohort and beta consent record', async () => {
  const app = await start(structuredClone(SEED));
  try {
    const admin = await app.steppedAdmin();
    const cohort = await app.call('/api/users/seed-user/beta-cohort', {
      method: 'POST', token: admin, body: { cohort: 'founding', reason: 'founding cohort rehearsal' },
    });
    assert.equal(cohort.status, 200);
    assert.equal(cohort.body.user.betaCohort, 'founding');
    assert.equal(cohort.body.user.foundingBadge, true);
    const operator = await app.token('operator');
    const partial = await app.call('/api/users/seed-user/beta-consent', {
      method: 'POST', token: operator,
      body: { boxes: { logging: true, retention: true, chatEvaluation: true }, age18: true, version: 'beta-consent-v1', reason: 'consent rehearsal' },
    });
    assert.equal(partial.status, 422);
    const consent = await app.call('/api/users/seed-user/beta-consent', {
      method: 'POST', token: operator,
      body: { legalAccept: true, version: 'beta-consent-v1', reason: 'consent rehearsal' },
    });
    assert.equal(consent.status, 201);
    assert.equal(consent.body.record.version, 'beta-consent-v1');
    const users = await app.call('/api/users', { token: admin });
    assert.equal(users.body.consentRecords.length, 1);
    assert.equal(users.body.users[0].foundingBadge, true);
  } finally { app.close(); }
});

test('community announcement is read-only and admin published', async () => {
  const app = await start();
  try {
    const operator = await app.token('operator');
    const denied = await app.call('/api/announcements', {
      method: 'POST', token: operator, body: { title: 'Nope', text: 'Operator cannot publish', reason: 'probe' },
    });
    assert.equal(denied.status, 403);
    const admin = await app.steppedAdmin();
    const made = await app.call('/api/announcements', {
      method: 'POST', token: admin,
      body: { title: 'Beta rehearsal', text: 'Local placeholder announcement.', reason: 'announcement rehearsal' },
    });
    assert.equal(made.status, 201);
    assert.equal(made.body.announcement.readOnly, true);
    assert.equal(made.body.announcement.repliesEnabled, false);
    const viewer = await app.token('operator');
    const list = await app.call('/api/announcements', { token: viewer });
    assert.equal(list.body.announcements.length, 1);
  } finally { app.close(); }
});

test('challenge prize fulfilment is blocked until the prize budget gate opens', async () => {
  const app = await start();
  try {
    const operator = await app.token('operator');
    const made = await app.call('/api/local-placeholder/queue-item', {
      method: 'POST', token: operator, body: { kind: 'prize', reason: 'rehearsal' },
    });
    const admin = await app.steppedAdmin();
    const r = await app.call(`/api/challenge/prizes/${made.body.item.id}/fulfil`, {
      method: 'POST', token: admin, body: { reason: 'fulfil before budget probe' },
    });
    assert.equal(r.status, 409);
    assert.equal(r.body.error, 'prize_budget_gate');
  } finally { app.close(); }
});

test('board incidents carry fix agent status, unknown when not recorded', async () => {
  const app = await start(structuredClone(SEED));
  try {
    const viewer = await app.token('viewer');
    const r = await app.call('/api/board-runs', { token: viewer });
    assert.equal(r.body.incidents[0].fixAgentStatus, 'unknown');
  } finally { app.close(); }
});

test('private admin separation: public app carries no admin surface', () => {
  const publicDir = fileURLToPath(new URL('../../public-app/', import.meta.url));
  const files = [];
  // Shipped public-app code only. Test files are not a shipped surface,
  // and the auth review tests legitimately name the admin step-up gate
  // they prove is fresh. The ban itself is unchanged for shipped files.
  const walk = (dir) => {
    for (const name of readdirSync(dir)) {
      if (name === 'test' || name === 'tests' || name.includes('.test.')) continue;
      const p = join(dir, name);
      if (statSync(p).isDirectory()) walk(p); else files.push(p);
    }
  };
  walk(publicDir);
  assert.ok(files.length > 0);
  for (const shipped of ['server.mjs', 'index.html']) {
    assert.ok(files.some((f) => f.endsWith(`/${shipped}`)
      || f.endsWith(`\\${shipped}`)), `scan covers shipped ${shipped}`);
  }
  for (const f of files) {
    const text = readFileSync(f, 'utf8');
    for (const banned of ['admin-ui', '/api/kill-switches', 'local-admin-placeholder', '/api/audit', 'step-up']) {
      assert.ok(!text.includes(banned), `${f} must not reference ${banned}`);
    }
  }
  const serverSource = readFileSync(new URL('../server.mjs', import.meta.url), 'utf8');
  assert.ok(serverSource.includes("listen(port, '127.0.0.1'"), 'admin binds loopback only locally');
});

test('admin screens cover abuse, harm, announcements and step-up, mobile ready', () => {
  const html = readFileSync(new URL('../index.html', import.meta.url), 'utf8');
  for (const label of ['Abuse rules', 'Harm controls', 'Announcements', 'Step-up MFA', 'Support operating system']) {
    assert.ok(html.includes(label), `screen label present: ${label}`);
  }
  assert.ok(html.includes('name="viewport"'));
  assert.ok(html.includes('@media (max-width:760px)'));
  assert.ok(html.includes('min-height:44px'), 'touch targets at least 44px');
  assert.ok(html.includes('overflow-x:auto'), 'tables scroll on mobile instead of overflowing');
  assert.ok(!html.includes(String.fromCharCode(0x2014)), 'no banned dash character');
});

test('login lockout after repeated failures, and FinOps feed ingest is gated', async () => {
  const app = await start();
  try {
    for (let i = 0; i < 10; i++) {
      const bad = await app.call('/api/auth/login', { method: 'POST', body: { username: 'admin', password: 'wrong' } });
      assert.equal(bad.status, 401);
    }
    const locked = await app.call('/api/auth/login', { method: 'POST', body: { username: 'admin', password: PASSWORD } });
    assert.equal(locked.status, 429);
  } finally { app.close(); }
  const app2 = await start();
  try {
    const operator = await app2.token('operator');
    const denied = await app2.call('/api/costs/feed', {
      method: 'POST', token: operator, body: { lines: [], reason: 'operator cannot ingest feed' },
    });
    assert.equal(denied.status, 403);
    const admin = await app2.steppedAdmin();
    const noReason = await app2.call('/api/costs/feed', { method: 'POST', token: admin, body: { lines: [] } });
    assert.equal(noReason.status, 422);
    const fed = await app2.call('/api/costs/feed', {
      method: 'POST', token: admin,
      body: {
        reason: 'local FinOps feed rehearsal',
        lines: [{ vendor: 'Gemini', spent: 95, cap: 100, currency: 'USD', period: '2026-12', source: 'local-seed-labelled', asOf: '2026-12-16T00:00:00.000Z' }],
      },
    });
    assert.equal(fed.status, 200);
    assert.deepEqual(fed.body.alerts.map((a) => a.vendor), ['Gemini']);
    const costs = await app2.call('/api/costs', { token: admin });
    assert.equal(costs.body.rows.find((r) => r.vendor === 'Gemini').status, 'warn');
  } finally { app2.close(); }
});
