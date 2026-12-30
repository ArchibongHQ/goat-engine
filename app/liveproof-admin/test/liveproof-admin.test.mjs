import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { startLiveproofAdmin } from '../server.mjs';
import {
  READS, MUTATIONS, SCREENS, RANK, reconciliationQueue, enrichFlag,
  enrichVendor, validateAbuseRule, filterAudit, emptyState,
} from '../policy.mjs';

const PASSWORD = 'local-admin-placeholder';
const NOW = new Date('2026-12-16T00:30:00.000Z');
const DAY = 24 * 3600e3;
const relative = (ms) => new Date(NOW.getTime() + ms).toISOString();
let app; let base;

const seed = {
  users: [{ id: 'u1', tier: 'jjc', status: 'active' }, { id: 'u2', tier: 'jjc', status: 'active' }],
  entitlements: [
    { id: 'e1', userId: 'u1', status: 'active' },
    { id: 'e2', userId: 'u1', status: 'active' },
  ],
  payments: [
    { id: 'p-clean', reference: 'ref-clean', status: 'success', entitled: true, reconciled: true, amountKobo: 20000, expectedAmountKobo: 20000, createdAt: '2026-12-15T10:00:00.000Z' },
    { id: 'p-no-ent', reference: 'ref-no-ent', status: 'success', entitled: false, reconciled: false, createdAt: '2026-12-14T10:00:00.000Z' },
    { id: 'p-no-pay', reference: 'ref-no-pay', status: 'failed', entitled: true, reconciled: false, createdAt: '2026-12-15T11:00:00.000Z' },
    { id: 'p-amount', reference: 'ref-amount', status: 'success', entitled: true, reconciled: false, amountKobo: 15000, expectedAmountKobo: 20000, createdAt: '2026-12-15T12:00:00.000Z' },
    { id: 'p-dup-a', reference: 'ref-dup', status: 'success', entitled: true, reconciled: true, createdAt: '2026-12-15T13:00:00.000Z' },
    { id: 'p-dup-b', reference: 'ref-dup', status: 'success', entitled: true, reconciled: true, createdAt: '2026-12-15T13:05:00.000Z' },
    { id: 'p-stale', reference: 'ref-stale', status: 'pending', entitled: false, reconciled: false, createdAt: '2026-12-13T10:00:00.000Z' },
    { id: 'p-unknown', reference: 'ref-unknown', createdAt: '2026-12-15T14:00:00.000Z' },
    { id: 'p-reconcile', reference: 'ref-reconcile', status: 'success', entitled: true, reconciled: false, createdAt: '2026-12-15T15:00:00.000Z' },
    { id: 'p-refund', reference: 'ref-refund', status: 'paid', entitled: true, reconciled: true, createdAt: '2026-12-15T16:00:00.000Z' },
  ],
  boardRuns: [{ id: 'b1', status: 'WITHHELD' }],
  incidents: [{ id: 'i1', status: 'open' }],
  challengeQueue: [{ id: 'c1', status: 'pending' }],
  // budgetApproved opens the prize budget gate for the ready matrix.
  // The gate itself is proven closed in its own test below.
  prizes: [{ id: 'pr1', status: 'pending', budgetApproved: true }],
  codeHubQueue: [{ id: 'ch1', status: 'pending' }],
  supportQueue: [
    { id: 's1', status: 'pending', draft: 'Local placeholder draft.' },
    { id: 's2', status: 'pending', draft: 'Local placeholder draft two.' },
    { id: 's3', status: 'draft_approved', draft: 'Approved local draft.', approvedBy: 'local-owner', approvedByRole: 'owner' },
    { id: 's4', status: 'pending', draft: 'Draft to prepare.' },
  ],
  // Ended exclusion, still marked active: reverse may close it out.
  // An unended one can never be reversed early, by anyone.
  selfExclusions: [
    { id: 'ex1', userId: 'u2', status: 'active', endsAt: relative(-DAY - 1800e3) },
  ],
  trinityModelVersions: [
    { route: 'coding', resolvedModel: 'glm-5.4', resolvedVersion: '5.4', source: 'latest' },
  ],
  // Explicit owner assignments for sensitive live proof mutations.
  accessGrants: ['payments:view', 'payments:administer',
    'support:administer', 'operations:export'].map((permission) => ({
      subject: 'local-admin', permission })),
  trinityPermissions: { 'local-admin': ['trinity.allowance.read',
    'trinity.chat-route.write', 'trinity.token-pass-tier.write',
    'trinity.model-pin.write'] },
  analyticsPermissions: { 'local-admin': ['analytics.umami.read',
    'analytics.clarity.read', 'analytics.clarity.configure'] },
  restrictions: { external_sharing: true, export: true },
  milestones: [
    { id: 'ms1', title: 'Liveproof rehearsal milestone', phase: 'beta-phase-1', status: 'planned', notes: '', owner: 'unassigned-local' },
  ],
};

before(async () => {
  app = await startLiveproofAdmin({ seed, now: () => NOW, env: { ADMIN_UI_LOCAL_PASSWORD: PASSWORD } });
  base = app.base;
});
after(() => app.close());

async function call(path, { method = 'GET', token, body, baseUrl = base } = {}) {
  const res = await fetch(baseUrl + path, {
    method,
    headers: { 'content-type': 'application/json', ...(token ? { authorization: `Bearer ${token}` } : {}) },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const text = await res.text();
  let parsed = {};
  try { parsed = JSON.parse(text); } catch { parsed = { text }; }
  return { status: res.status, body: parsed, text };
}
async function login(role, baseUrl = base) {
  const r = await call('/api/auth/login', { method: 'POST', body: { username: role, password: PASSWORD }, baseUrl });
  assert.equal(r.status, 200, JSON.stringify(r.body));
  return r.body.token;
}
async function stepped(role, baseUrl = base) {
  const token = await login(role, baseUrl);
  const r = await call('/api/auth/step-up', { method: 'POST', token, body: { password: PASSWORD }, baseUrl });
  assert.equal(r.status, 200, JSON.stringify(r.body));
  return token;
}

// Concrete valid calls for every ready mutation, keyed by policy id.
const CALLS = {
  'kill-switch.toggle': ['/api/kill-switches/feature%3Apayments', { engaged: true }],
  'feature-flag.toggle': ['/api/feature-flags/conversion', { enabled: false }],
  'user.tier': ['/api/users/u1/tier', { tier: 'jjc' }],
  'user.suspend': ['/api/users/u1/suspend', { suspended: false }],
  'entitlement.revoke': ['/api/entitlements/e1/revoke', {}],
  'payment.reconcile': ['/api/payments/p-reconcile/reconcile', {}],
  'challenge.prize-fulfil': ['/api/challenge/prizes/pr1/fulfil', {}],
  'incident.acknowledge': ['/api/board-runs/incidents/i1/acknowledge', {}],
  'challenge.moderation': ['/api/challenge/moderation/c1', { decision: 'approve' }],
  'code-hub.moderation': ['/api/code-hub/moderation/ch1', { decision: 'reject' }],
  'support.draft-approve': ['/api/support/s1/draft-approve', {}],
  'support.draft-reject': ['/api/support/s2/draft-reject', {}],
  'local-placeholder.create': ['/api/local-placeholder/queue-item', { kind: 'support' }],
  'entitlement.grant': ['/api/entitlements/grant', { userId: 'u1', tier: 'obong-owo', days: 7 }],
  'entitlement.extend': ['/api/entitlements/e2/extend', { days: 1 }],
  'payment.refund': ['/api/payments/p-refund/refund', {}],
  'user.role-change': ['/api/users/u1/role', { role: 'operator' }],
  // Sign out everywhere confirms the password again and ends every
  // session for the account, so the matrices handle it last with a
  // dedicated token. The guard still demands step-up and a reason.
  'auth.logout-all': ['/api/auth/logout-all', { password: PASSWORD }],
  'user.beta-cohort': ['/api/users/u1/beta-cohort', { cohort: 'founding' }],
  'user.founding-badge': ['/api/users/u1/founding-badge', { granted: true }],
  'user.beta-consent': ['/api/users/u1/beta-consent', {
    legalAccept: true, version: 'beta-consent-v1',
  }],
  'support.report-problem': ['/api/support/report-problem', { tag: 'payment', summary: 'Paid but no access.' }],
  'support.draft-prepare': ['/api/support/s4/draft-prepare', {}],
  'support.send': ['/api/support/s3/send', {}],
  'abuse-rule.apply': ['/api/abuse-rules/trial-farming/apply', { userId: 'u1', observed: 3 }],
  'abuse-rule.update': ['/api/abuse-rules/scrapers', { threshold: 100 }],
  'harm.controls': ['/api/harm/controls', { coolingOffHours: 24 }],
  'harm.self-exclusion-start': ['/api/harm/self-exclusions', { userId: 'u2', endsAt: relative(30 * DAY) }],
  'harm.self-exclusion-reverse': ['/api/harm/self-exclusions/ex1/reverse', {}],
  'announcement.publish': ['/api/announcements', { title: 'Beta note', text: 'Local rehearsal announcement.' }],
  // Expire names the announcement publish just created. In the
  // refusal matrix no announcement exists yet and every refusal
  // lands before the handler, so a placeholder identifier is enough.
  'announcement.expire': (ctx) => [
    `/api/announcements/${ctx['announcement.publish']?.body?.announcement?.id || 'announcement-pending'}/expire`, {}],
  'milestone.create': ['/api/milestones', { title: 'Added in live proof', phase: 'later', status: 'planned' }],
  'milestone.update': ['/api/milestones/ms1', { status: 'in-progress', notes: 'Started in live proof.' }],
  'costs.feed': ['/api/costs/feed', { lines: [{ vendor: 'Clerk', spent: 10, cap: 100, currency: 'USD' }] }],
  'operations.restriction': ['/api/operations/restrictions/export', { enabled: true, secondApprover: 'local-owner' }],
  'operations.personal-record': ['/api/operations/personal-record', { recordReference: 'case-x', purpose: 'support_case', caseReference: 'case-x' }],
  'operations.auto-repair': ['/api/operations/auto-repair', { trigger: 'gate_failure', target: 'live-proof', task: 'Fix the live proof fault.' }],
  'operations.incident-sweep': ['/api/operations/incident-sweep', {}],
  'operations.autonomous-sweep': ['/api/operations/autonomous-sweep', {}],
  'operations.export': ['/api/operations/export', { purpose: 'support_case', caseReference: 'case-x', secondApprover: 'local-owner', recipient: 'finance desk', expiresAt: '2027-01-01T00:00:00.000Z', retention: 'delete after case closes' }],
  'evaluations.regression-gate': ['/api/evaluations/regression-gate', {}],
  'notifications.route': ['/api/notifications/route', { severity: 'cosmetic', source: 'probe', title: 'Probe alert' }],
  'notifications.acknowledge': ['/api/notifications/alert-1/acknowledge', {}],
  'notifications.channel': ['/api/notifications/channels/slack', { consent: 'owner', destinationLabel: 'probe destination', destinationVerified: false, credentialRef: null }],
  'access.elevation': ['/api/access/elevations', { permission: 'notifications:operate', requester: 'local-operator', approver: 'local-admin', hours: 1 }],
  'access.assignment': ['/api/access/assignments', { subject: 'local-admin', permission: 'notifications:administer', days: 30 }],
  'analytics.clarity-project': ['/api/analytics/clarity-project', { projectId: 'abc123xyz9' }],
  'trinity.chat-route': ['/api/trinity/chat-route', { route: 'hybrid' }],
  'trinity.token-pass-tier': ['/api/trinity/token-pass-tier', { tier: 'five-dollar' }],
  'trinity.model-pin': ['/api/trinity/model-pin', { route: 'coding', model: 'glm-5.3', expiresAt: '2026-12-16T02:00:00.000Z' }],
  'trinity.usage': ['/api/trinity/usage', { event: { at: '2026-12-22T12:00:00.000Z', job: 'live-proof-probe', model: 'probe', operator: 'probe', section: 'trinity', units: 0 } }],
  'access.assignment-revoke': ['/api/access/assignments/revoke', { subject: 'local-admin', permission: 'notifications:administer' }],
  'agents.auto-repair-detect': ['/api/agents/auto-repair/detect', { signals: { healthFailure: true } }],
  // Execute and escalate name the queue item detection just created.
  // In the refusal matrix no item exists yet and every refusal lands
  // before the handler, so a placeholder identifier is enough there.
  'agents.auto-repair-execute': (ctx) => ['/api/agents/auto-repair/execute',
    { queueId: ctx['agents.auto-repair-detect']?.body?.queued?.[0]?.id || 'repair-pending' }],
  'agents.auto-repair-escalate': (ctx) => ['/api/agents/auto-repair/escalate',
    { queueId: ctx['agents.auto-repair-detect']?.body?.queued?.[0]?.id || 'repair-pending',
      escalationReason: 'live_proof_escalation' }],
  // Closeout body carries bindings only; empty bindings judge every
  // artefact missing by name, ready and spend stay false, and the
  // run still audits. The matrix adds the written reason.
  'operations.prepared-heads-closeout': ['/api/operations/prepared-heads/closeout', {}],
};

// A CALLS entry is a fixed [path, body] pair, or a function of the
// responses already seen in the success matrix when a later mutation
// must name a record an earlier mutation created.
const callSpec = (id, ctx = {}) => (typeof CALLS[id] === 'function' ? CALLS[id](ctx) : CALLS[id]);

test('admin binds loopback only and health says never public', async () => {
  assert.equal(app.server.address().address, '127.0.0.1');
  const r = await call('/health');
  assert.equal(r.body.public, false);
  assert.equal(r.body.separateOrigin, true);
  assert.ok(!r.text.includes(PASSWORD));
});

test('screens map covers every Section C screen', async () => {
  const labels = SCREENS.map((s) => s.label).join(' | ');
  for (const want of ['Overview', 'Users and tiers', 'Entitlements', 'Payments and reconciliation',
    'Board runs and withheld incidents', 'Challenge moderation', 'Code Hub moderation',
    'Support queue', 'Costs vs caps', 'Kill switches', 'Audit log', 'Vendor status',
    'Feature flags', 'Abuse rules', 'step-up MFA']) {
    assert.ok(labels.includes(want), `screen present: ${want}`);
  }
  const token = await login('viewer');
  const page = await call('/', { token });
  assert.ok(page.text.includes('Feature flags'), 'upstream shell serves screens');
  const policy = await call('/liveproof/policy', { token });
  assert.equal(policy.body.screens.length, SCREENS.length);
  assert.ok(policy.body.mutations.every((m) => m.auditRequired
    && (m.path === '/api/auth/step-up' || m.path === '/api/auth/logout-all'
      ? m.reasonRequired === false && m.stepUpRequired === false
      : m.reasonRequired && m.stepUpRequired)),
  'guarded mutations need reason, step-up and audit; step-up and sign out everywhere are exempt');
});

test('RBAC read matrix: anon, viewer, operator, admin on every read', async () => {
  const tokens = { viewer: await login('viewer'), operator: await login('operator'), admin: await login('admin') };
  for (const read of READS) {
    assert.equal((await call(read.route)).status, 401, `anon refused ${read.route}`);
    for (const role of ['viewer', 'operator', 'admin']) {
      const want = RANK[role] >= RANK[read.minRole] ? 200 : 403;
      const r = await call(read.route, { token: tokens[role] });
      assert.equal(r.status, want, `${role} ${read.route} want ${want} got ${r.status}`);
    }
  }
  // Liveproof reads follow the same matrix shape.
  const live = [
    ['/liveproof/policy', 'viewer'], ['/liveproof/vendors', 'viewer'],
    ['/liveproof/flags', 'operator'], ['/liveproof/abuse-rules', 'operator'],
    ['/liveproof/reconciliation', 'admin'], ['/liveproof/audit', 'admin'],
  ];
  for (const [route, minRole] of live) {
    assert.equal((await call(route)).status, 401, `anon refused ${route}`);
    for (const role of ['viewer', 'operator', 'admin']) {
      const want = RANK[role] >= RANK[minRole] ? 200 : 403;
      assert.equal((await call(route, { token: tokens[role] })).status, want, `${role} ${route}`);
    }
  }
});

test('RBAC mutation refusal matrix: every ready mutation refuses anon, viewer, wrong role, no step-up, no reason', async () => {
  let viewer = await login('viewer');
  let operator = await stepped('operator');
  let adminPlain = await login('admin');
  let admin = await stepped('admin');
  // Live sessions are capped per account, and this matrix signs in
  // again for plain operator probes, so a shared token can be ended
  // by the cap mid-matrix. Refresh a dead shared token instead of
  // reading its 401 as a mutation refusal.
  const alive = async (token) => (await call('/api/auth/me', { token })).status === 200;
  for (const m of MUTATIONS.filter((x) => x.status === 'ready')) {
    if (!(await alive(viewer))) viewer = await login('viewer');
    if (!(await alive(operator))) operator = await stepped('operator');
    if (!(await alive(adminPlain))) adminPlain = await login('admin');
    if (!(await alive(admin))) admin = await stepped('admin');
    const [path, body] = callSpec(m.id);
    const withReason = { ...body, reason: 'matrix refusal rehearsal' };
    assert.equal((await call(path, { method: 'POST', body: withReason })).status, 401, `anon ${m.id}`);
    const v = await call(path, { method: 'POST', token: viewer, body: withReason });
    assert.equal(v.status, 403, `viewer ${m.id}`);
    if (m.id === 'auth.logout-all') {
      // A viewer may sign out everywhere in principle, but a viewer can
      // never step up, so the guard refusal is the step-up refusal.
      assert.equal(v.body.error, 'step_up_required', 'viewer logout-all step-up error');
    }
    if (m.minRole === 'admin') {
      const o = await call(path, { method: 'POST', token: operator, body: withReason });
      assert.equal(o.status, 403, `operator on admin mutation ${m.id}`);
      assert.equal(o.body.error, 'forbidden', `operator error ${m.id}`);
    }
    const noStep = await call(path, { method: 'POST', token: adminPlain, body: withReason });
    assert.equal(noStep.status, 403, `admin without step-up ${m.id}`);
    assert.equal(noStep.body.error, 'step_up_required', `step-up error ${m.id}`);
    const noReason = await call(path, { method: 'POST', token: admin, body });
    assert.equal(noReason.status, 422, `admin without reason ${m.id}`);
    assert.equal(noReason.body.error, 'reason_required', `reason error ${m.id}`);
    const blank = await call(path, { method: 'POST', token: admin, body: { ...body, reason: '   ' } });
    assert.equal(blank.status, 422, `admin blank reason ${m.id}`);
    if (m.minRole === 'operator') {
      const opNoReason = await call(path, { method: 'POST', token: operator, body });
      assert.equal(opNoReason.status, 422, `operator without reason ${m.id}`);
      const opPlain = await login('operator');
      const opNoStep = await call(path, { method: 'POST', token: opPlain, body: withReason });
      assert.equal(opNoStep.status, 403, `operator without step-up ${m.id}`);
      assert.equal(opNoStep.body.error, 'step_up_required', `operator step-up error ${m.id}`);
      // The five session cap ends the oldest operator session as
      // this loop signs in again, so refresh the stepped token
      // before the next mutation instead of reusing an ended one.
      operator = await stepped('operator');
    }
  }
});

test('prize fulfilment stays budget gated until the budget is approved', async () => {
  // Fresh instance: the shared seed has budgetApproved true so the ready
  // matrix can fulfil. Here the gate is closed and must refuse cleanly.
  const gated = await startLiveproofAdmin({
    seed: { prizes: [{ id: 'pr-gated', status: 'pending' }] }, now: () => NOW, env: { ADMIN_UI_LOCAL_PASSWORD: PASSWORD },
  });
  try {
    const adminPlain = await login('admin', gated.base);
    const admin = await stepped('admin', gated.base);
    const noStep = await call('/api/challenge/prizes/pr-gated/fulfil', {
      method: 'POST', token: adminPlain, body: { reason: 'rehearsal' }, baseUrl: gated.base,
    });
    assert.equal(noStep.status, 403, 'no step-up refused');
    const r = await call('/api/challenge/prizes/pr-gated/fulfil', {
      method: 'POST', token: admin, body: { reason: 'fulfil before budget probe' }, baseUrl: gated.base,
    });
    assert.equal(r.status, 409, `budget gate refuses, got ${r.status} ${r.text}`);
    assert.equal(r.body.error, 'prize_budget_gate');
    assert.equal(gated.upstreamState.prizes[0].status, 'pending', 'gated prize unchanged');
    assert.ok(gated.upstreamState.audit.some((e) => e.action === 'challenge.prize_fulfil_denied'),
      'denied fulfilment is audited');
  } finally { gated.close(); }
});

test('reconciliation mismatch queue: kinds, oldest first, target zero, insufficient data not guessed', async () => {
  const operator = await login('admin');
  const r = await call('/liveproof/reconciliation', { token: operator });
  assert.equal(r.status, 200);
  assert.equal(r.body.target, 0);
  assert.equal(r.body.insufficientData, 1, 'row with no evidence is not a mismatch');
  const kinds = r.body.queue.map((q) => q.kind);
  for (const kind of ['paid_no_entitlement', 'entitled_no_payment', 'amount_mismatch', 'duplicate_reference', 'stale_pending', 'unreconciled']) {
    assert.ok(kinds.includes(kind), `kind present ${kind}`);
  }
  assert.equal(r.body.byKind.duplicate_reference, 2);
  const times = r.body.queue.map((q) => q.createdAt);
  assert.deepEqual(times, [...times].sort(), 'oldest first drain order');
  assert.ok(r.body.queue.every((q) => q.owner && q.nextAction), 'owner and next action on every queue row');
  assert.ok(!kinds.includes('insufficient'), 'no invented kind');
  // Pure logic: clean and empty inputs stay honest.
  assert.equal(reconciliationQueue([], { now: NOW }).mismatchCount, 0);
  assert.equal(reconciliationQueue([], { now: NOW }).empty, true);
  assert.equal(reconciliationQueue([{ id: 'x', status: 'success', entitled: true, reconciled: true }], { now: NOW }).mismatchCount, 0);
});

test('vendors, flags and abuse rules: honest unknowns, alerts, blockers', async () => {
  const viewer = await login('viewer');
  const vendors = await call('/liveproof/vendors', { token: viewer });
  assert.ok(vendors.body.vendors.length >= 10);
  assert.ok(vendors.body.vendors.every((v) => v.health === 'not_configured'
    && v.lastSuccessfulCall === null && v.capHeadroom === null), 'unknown vendor facts stay null');
  assert.ok(!vendors.text.includes(PASSWORD));
  assert.equal(enrichVendor({ name: 'x', status: 'configured', cap: 100, used: 30 }).capHeadroom, 70);
  assert.equal(enrichVendor({ name: 'x', status: 'configured' }).capHeadroom, null);

  const flags = await call('/liveproof/flags', { token: await login('operator') });
  assert.ok(flags.body.flags.length >= 5);
  assert.ok(flags.body.flags.every((f) => f.owner === 'unassigned' && f.expiry === null
    && f.expired === null && f.alerts.includes('owner_unassigned')
    && f.alerts.includes('expiry_missing')), 'flag owner and expiry gaps alert, not invented');
  const expired = enrichFlag({ name: 'old', enabled: true }, { owner: 'ops', expiry: relative(-30 * DAY), cohort: 'beta' }, NOW);
  assert.equal(expired.expired, true);
  assert.ok(expired.alerts.includes('expired_flag'));
  const soon = enrichFlag({ name: 'soon', enabled: false }, { owner: 'ops', expiry: relative(9 * DAY) }, NOW);
  assert.ok(soon.alerts.includes('expiring_within_14_days'));

  const abuse = await call('/liveproof/abuse-rules', { token: await login('operator') });
  assert.equal(abuse.body.ready, false);
  assert.ok(abuse.body.rules.every((r) => r.threshold === null && r.owner === 'unassigned'
    && r.blockers.includes('threshold_not_approved') && r.blockers.includes('owner_unassigned')));
  const readyRule = validateAbuseRule({ signal: 's', threshold: 5, window: '1h', action: 'lock', owner: 'ops' });
  assert.equal(readyRule.ready, true);
});

test('every ready mutation succeeds with step-up and reason, and writes its audit entry', async () => {
  const admin = await stepped('admin');
  const operator = await stepped('operator');
  const owner = await stepped('owner');
  // Sign out everywhere runs last with a dedicated token, because it
  // really ends every session for that account, including the shared
  // operator token the other operator mutations use.
  // Canonical God Mode access is assigned by the owner, never
  // automatic for an admin. Grant only the sensitive operations
  // permissions these ready mutations exercise.
  for (const permission of ['operations:administer', 'operations:export']) {
    const grant = await call('/api/access/assignments', {
      method: 'POST', token: owner,
      body: { subject: 'local-admin', permission, days: 1,
        reason: 'live proof owner assignment' },
    });
    assert.equal(grant.status, 200, JSON.stringify(grant.body));
  }
  const ready = MUTATIONS.filter((x) => x.status === 'ready')
    .sort((a, b) => (a.id === 'auth.logout-all') - (b.id === 'auth.logout-all'));
  const seen = {};
  for (const m of ready) {
    const [path, body] = callSpec(m.id, seen);
    const token = m.id === 'auth.logout-all' ? await stepped('operator')
      : (m.minRole === 'owner' || m.id === 'notifications.channel' || m.id === 'access.elevation' || m.id === 'trinity.model-pin') ? owner
      : (m.minRole === 'admin'
        || ['support.draft-approve', 'support.draft-reject', 'support.send']
          .includes(m.id)) ? admin : operator;
    const reason = `live proof ${m.id}`;
    const r = await call(path, { method: 'POST', token, body: { ...body, reason } });
    seen[m.id] = r;
    assert.ok([200, 201].includes(r.status), `${m.id} got ${r.status} ${JSON.stringify(r.body)}`);
    const audit = await call(`/liveproof/audit?action=${encodeURIComponent(m.auditAction)}`, { token: admin });
    const entry = audit.body.entries.find((e) => e.reason === reason);
    assert.ok(entry, `audit entry for ${m.id}`);
    assert.equal(entry.action, m.auditAction);
    // The audit entry names the actor role. That is the minimum role
    // for every mutation except sign out everywhere, whose minimum is
    // viewer but which only a stepped operator or admin can pass.
    // The Trinity chat route audit names the owner, because the
    // local admin account is the Trinity section owner.
    assert.equal(entry.role, m.id === 'auth.logout-all' ? 'operator'
      : (m.id === 'notifications.channel' || m.id === 'access.elevation' || m.id === 'trinity.model-pin') ? 'owner'
      : (m.minRole === 'support'
        && !['support.report-problem', 'support.draft-prepare',
          'operations.personal-record'].includes(m.id)) ? 'admin'
      : m.minRole === 'support' ? 'operator' : m.minRole);
    if (m.id === 'auth.logout-all') {
      assert.equal((await call('/api/auth/me', { token })).status, 401,
        'sign out everywhere ended the dedicated session');
    }
    assert.ok(entry.actor && entry.target && entry.at, `audit fields for ${m.id}`);
  }
  // State actually changed, not just reported.
  const ent = await call('/api/entitlements', { token: admin });
  assert.equal(ent.body.entitlements[0].status, 'revoked');
  const payments = await call('/api/payments', { token: admin });
  assert.equal(payments.body.payments.find((p) => p.id === 'p-reconcile').reconciled, true);
  const support = await call('/api/support', { token: admin });
  assert.equal(support.body.queue.find((s) => s.id === 's1').status, 'draft_approved');
  assert.equal(support.body.queue.find((s) => s.id === 's2').status, 'draft_rejected');
  const milestones = await call('/api/milestones', { token: admin });
  assert.equal(milestones.body.milestones.find((m) => m.id === 'ms1').status, 'in-progress');
  assert.ok(milestones.body.milestones.some((m) => m.title === 'Added in live proof' && m.phase === 'later'),
    'created milestone is stored');
});

test('audit filter by actor, reference and action; no delete route', async () => {
  const admin = await stepped('admin');
  const all = await call('/liveproof/audit', { token: admin });
  assert.ok(all.body.total > 0);
  const byActor = await call('/liveproof/audit?actor=local-admin', { token: admin });
  assert.ok(byActor.body.entries.length > 0);
  assert.ok(byActor.body.entries.every((e) => e.actor === 'local-admin'));
  const first = all.body.entries[0];
  const byRef = await call(`/liveproof/audit?ref=${encodeURIComponent(first.id)}`, { token: admin });
  assert.equal(byRef.body.entries.length, 1);
  assert.equal(byRef.body.entries[0].id, first.id);
  const byTarget = await call('/liveproof/audit?ref=feature%3Apayments', { token: admin });
  assert.ok(byTarget.body.entries.every((e) => e.target === 'feature:payments'));
  assert.deepEqual(filterAudit(all.body.entries, { actor: 'nobody' }), []);
  const del = await call('/api/audit', { method: 'DELETE', token: admin });
  assert.equal(del.status, 404, 'audit log has no delete route');
  const operator = await login('operator');
  assert.equal((await call('/liveproof/audit', { token: operator })).status, 403);
});

test('honest empty states and step-up expiry on a fresh empty instance', async () => {
  let clock = new Date('2026-12-16T01:00:00.000Z');
  const empty = await startLiveproofAdmin({ seed: {}, now: () => clock, env: { ADMIN_UI_LOCAL_PASSWORD: PASSWORD } });
  try {
    const viewer = await login('viewer', empty.base);
    const overview = await call('/api/overview', { token: viewer, baseUrl: empty.base });
    assert.equal(overview.body.counts.users, 0);
    assert.equal(overview.body.counts.payments, 0);
    const operator = await login('owner', empty.base);
    const queue = await call('/liveproof/reconciliation', { token: operator, baseUrl: empty.base });
    assert.equal(queue.body.mismatchCount, 0);
    assert.equal(queue.body.empty, true);
    assert.ok(queue.body.note.includes('honest'));
    assert.equal(emptyState('X', []).empty, true);

    const admin = await stepped('admin', empty.base);
    const ok = await call('/api/kill-switches/feature%3Apayments', {
      method: 'POST', token: admin, body: { engaged: true, reason: 'fresh step-up' }, baseUrl: empty.base,
    });
    assert.equal(ok.status, 200);
    clock = new Date(clock.getTime() + 6 * 60 * 1000);
    const stale = await call('/api/kill-switches/feature%3Apayments', {
      method: 'POST', token: admin, body: { engaged: false, reason: 'stale step-up' }, baseUrl: empty.base,
    });
    assert.equal(stale.status, 403);
    assert.equal(stale.body.error, 'step_up_required');
    const reStep = await call('/api/auth/step-up', { method: 'POST', token: admin, body: { password: PASSWORD }, baseUrl: empty.base });
    assert.equal(reStep.status, 200);
    const retry = await call('/api/kill-switches/feature%3Apayments', {
      method: 'POST', token: admin, body: { engaged: false, reason: 'after re step-up' }, baseUrl: empty.base,
    });
    assert.equal(retry.status, 200);
    // Wrong step-up password never opens the gate.
    const admin2 = await login('admin', empty.base);
    const bad = await call('/api/auth/step-up', { method: 'POST', token: admin2, body: { password: 'wrong' }, baseUrl: empty.base });
    assert.equal(bad.status, 401);
    const blocked = await call('/api/feature-flags/conversion', {
      method: 'POST', token: admin2, body: { enabled: true, reason: 'bad step-up' }, baseUrl: empty.base,
    });
    assert.equal(blocked.status, 403);
  } finally {
    empty.close();
  }
});
