// Adversarial reviewer tests for the liveproof admin guard.
// Scope: RBAC bypass, step-up staleness, blank reason, audit tamper or
// delete, and loopback bind. Every test gets a fresh instance and a fake
// clock, so a failure names one hole and state checks stay exact.
// Run: node --test --test-concurrency=1 test/review.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import http from 'node:http';
import net from 'node:net';
import { startLiveproofAdmin } from '../server.mjs';

const PASSWORD = 'local-admin-placeholder';
const T0 = new Date('2026-12-16T00:00:00.000Z');

const seed = () => ({
  users: [{ id: 'u1', tier: 'jjc', status: 'active' }],
  entitlements: [{ id: 'e1', userId: 'u1', status: 'active' }],
  payments: [{ id: 'p1', reference: 'ref-1', status: 'success', entitled: true, reconciled: false }],
  incidents: [{ id: 'i1', status: 'open' }],
  challengeQueue: [{ id: 'c1', status: 'pending' }],
  prizes: [{ id: 'pr1', status: 'pending' }],
  codeHubQueue: [{ id: 'ch1', status: 'pending' }],
  supportQueue: [
    { id: 's1', status: 'pending', draft: 'Local placeholder draft.' },
    { id: 's2', status: 'pending', draft: 'Local placeholder draft two.' },
  ],
  accessGrants: [{ subject: 'local-admin',
    permission: 'support:administer' }],
  restrictions: { external_sharing: true },
});

async function fresh(t, options = {}) {
  let clock = new Date(T0);
  const app = await startLiveproofAdmin({ seed: seed(), now: () => clock, env: { ADMIN_UI_LOCAL_PASSWORD: PASSWORD }, ...options });
  t.after(() => app.close());
  return { app, setClock: (d) => { clock = d; }, advanceMs: (ms) => { clock = new Date(clock.getTime() + ms); } };
}

// Raw request helper: fetch and URL parsing would normalise away the exact
// path and method shapes under attack, so send them byte for byte.
function raw(app, method, path, { token, body, rawBody, headers = {} } = {}) {
  const port = app.server.address().port;
  const payload = rawBody !== undefined ? rawBody : body === undefined ? undefined : JSON.stringify(body);
  return new Promise((resolve, reject) => {
    const req = http.request({
      host: '127.0.0.1', port, path, method,
      headers: {
        'content-type': 'application/json',
        ...(token ? { authorization: `Bearer ${token}` } : {}),
        ...headers,
      },
    }, (res) => {
      let text = '';
      res.on('data', (c) => { text += c; });
      res.on('end', () => {
        let parsed = {};
        try { parsed = JSON.parse(text); } catch { parsed = { text }; }
        resolve({ status: res.statusCode, body: parsed, text, headers: res.headers });
      });
    });
    req.on('error', reject);
    req.end(payload);
  });
}

async function login(app, role) {
  const r = await raw(app, 'POST', '/api/auth/login', { body: { username: role, password: PASSWORD } });
  assert.equal(r.status, 200, JSON.stringify(r.body));
  return r.body.token;
}
async function stepped(app, role) {
  const token = await login(app, role);
  const r = await raw(app, 'POST', '/api/auth/step-up', { token, body: { password: PASSWORD } });
  assert.equal(r.status, 200, JSON.stringify(r.body));
  return token;
}
const auditSnapshot = (app) => structuredClone(app.upstreamState.audit);
// Denied attempts write an access.denied audit entry by design, so a
// refusal may append only those entries and must change nothing else.
const assertOnlyDeniedAuditAdded = (app, auditBefore, message) => {
  const auditAfter = auditSnapshot(app);
  assert.deepEqual(auditAfter.slice(0, auditBefore.length), auditBefore, message);
  assert.ok(auditAfter.slice(auditBefore.length)
    .every((entry) => entry.action === 'access.denied'), message);
};
const stateSnapshot = (app) => structuredClone({
  users: app.upstreamState.users, incidents: app.upstreamState.incidents,
  supportQueue: app.upstreamState.supportQueue, challengeQueue: app.upstreamState.challengeQueue,
  codeHubQueue: app.upstreamState.codeHubQueue, prizes: app.upstreamState.prizes,
  entitlements: app.upstreamState.entitlements, payments: app.upstreamState.payments,
});

// --- RBAC bypass: encoded first path segment ------------------------------
// The guard matches the literal prefix /api/ but forwards the raw path.
// Upstream splits and decodeURIComponent each segment, so %61pi becomes
// api there. Operator mutations have no upstream step-up gate, only the
// guard gate, so this shape must be refused by the guard itself.
const ENCODED_OPERATOR_MUTATIONS = [
  ['support draft approve', '/%61pi/support/s1/draft-approve', {}],
  ['incident acknowledge', '/%61pi/board-runs/incidents/i1/acknowledge', {}],
  ['challenge moderation', '/%61pi/challenge/moderation/c1', { decision: 'approve' }],
  ['code-hub moderation', '/%61pi/code-hub/moderation/ch1', { decision: 'approve' }],
  ['local placeholder create', '/%61pi/local-placeholder/queue-item', { kind: 'support' }],
];
for (const [label, path, body] of ENCODED_OPERATOR_MUTATIONS) {
  test(`RBAC bypass: encoded /%61pi operator mutation without step-up is refused (${label})`, async (t) => {
    const { app } = await fresh(t);
    const operator = await login(app, 'operator');
    const beforeState = stateSnapshot(app);
    const auditBefore = auditSnapshot(app);
    assert.equal(auditBefore[0].action, 'auth.login', 'sign-in was not audited');
  assert.ok(auditBefore.slice(1).every((entry) => entry.action === 'access.denied'), 'only denied attempts audited');
    const r = await raw(app, 'POST', path, { token: operator, body: { ...body, reason: 'encoded probe' } });
    assert.equal(r.status, 403, `${path} got ${r.status} ${r.text}`);
    assert.equal(r.body.error, 'step_up_required');
    assert.deepEqual(stateSnapshot(app), beforeState, 'refused mutation changed state');
    assertOnlyDeniedAuditAdded(app, auditBefore, 'refusal wrote non-denied audit');
  });
}

test('RBAC bypass: encoded admin mutation without step-up stays refused upstream', async (t) => {
  const { app } = await fresh(t);
  const admin = await login(app, 'admin');
  const auditBefore = auditSnapshot(app);
  assert.equal(auditBefore[0].action, 'auth.login', 'sign-in was not audited');
  assert.ok(auditBefore.slice(1).every((entry) => entry.action === 'access.denied'), 'only denied attempts audited');
  const r = await raw(app, 'POST', '/%61pi/kill-switches/feature%3Apayments', {
    token: admin, body: { engaged: true, reason: 'encoded probe' },
  });
  assert.equal(r.status, 403, r.text);
  // Test-change-reason: built surfaces default open now, so the
  // unchanged state after a refused toggle is open, not engaged.
  assert.equal(app.upstreamState.killSwitches.get('feature:payments'), false, 'switch state flipped');
  assertOnlyDeniedAuditAdded(app, auditBefore, 'refusal wrote non-denied audit');
});

test('RBAC bypass: encoded audit read still denies viewer and operator', async (t) => {
  const { app } = await fresh(t);
  for (const role of ['viewer', 'operator']) {
    const token = await login(app, role);
    const r = await raw(app, 'GET', '/%61pi/audit', { token });
    assert.ok([403, 404].includes(r.status), `${role} got ${r.status} ${r.text}`);
    assert.ok(!r.text.includes('entries'), 'audit entries leaked');
  }
  assert.ok([401, 404].includes((await raw(app, 'GET', '/%61pi/audit')).status));
});

test('RBAC bypass: role spoof headers, body and query grant nothing', async (t) => {
  const { app } = await fresh(t);
  const operator = await stepped(app, 'operator');
  const spoof = { 'x-role': 'admin', 'x-user-role': 'admin', 'x-forwarded-user': 'local-admin' };
  const audit = await raw(app, 'GET', '/api/audit?role=admin', { token: operator, headers: spoof });
  assert.equal(audit.status, 403, audit.text);
  const live = await raw(app, 'GET', '/liveproof/audit?role=admin', { token: operator, headers: spoof });
  assert.equal(live.status, 403, live.text);
  const beforeState = stateSnapshot(app);
  const auditBefore = auditSnapshot(app);
  const mutation = await raw(app, 'POST', '/api/users/u1/suspend?role=admin', {
    token: operator, headers: spoof,
    body: { suspended: true, reason: 'spoof probe', role: 'admin', actor: 'local-admin' },
  });
  assert.equal(mutation.status, 403, mutation.text);
  assert.equal(mutation.body.error, 'forbidden');
  assert.deepEqual(stateSnapshot(app), beforeState);
  const auditAfter = auditSnapshot(app);
  assert.deepEqual(auditAfter.slice(0, auditBefore.length), auditBefore, 'prior audit entries changed');
  assert.ok(auditAfter.length > auditBefore.length, 'denied attempt was not audited');
  assert.ok(auditAfter.slice(auditBefore.length).every((entry) => entry.action === 'access.denied'),
    'only denied attempt audit entries were added');
});

test('RBAC bypass: viewer cannot step up, then cannot mutate', async (t) => {
  const { app } = await fresh(t);
  const viewer = await login(app, 'viewer');
  const step = await raw(app, 'POST', '/api/auth/step-up', { token: viewer, body: { password: PASSWORD } });
  assert.equal(step.status, 403, step.text);
  const beforeState = stateSnapshot(app);
  const auditBefore = auditSnapshot(app);
  assert.equal(auditBefore[0].action, 'auth.login', 'sign-in was not audited');
  assert.ok(auditBefore.slice(1).every((entry) => entry.action === 'access.denied'), 'only denied attempts audited');
  const r = await raw(app, 'POST', '/api/support/s1/draft-approve', { token: viewer, body: { reason: 'viewer probe' } });
  assert.equal(r.status, 403, r.text);
  assert.deepEqual(stateSnapshot(app), beforeState);
  assertOnlyDeniedAuditAdded(app, auditBefore, 'refusal wrote non-denied audit');
});

test('RBAC bypass: tampered token and wrong auth scheme are refused', async (t) => {
  const { app } = await fresh(t);
  const admin = await login(app, 'admin');
  for (const header of [`Bearer ${admin}x`, `Bearer ${admin.slice(0, -1)}`, `Basic ${admin}`, 'Bearer', `Bearer ${admin} ${admin}`]) {
    const r = await raw(app, 'GET', '/api/audit', { headers: { authorization: header } });
    assert.equal(r.status, 401, `${header.slice(0, 12)}... got ${r.status}`);
    assert.ok(!r.text.includes('entries'));
  }
});

test('RBAC bypass: bare token without the Bearer scheme is refused', async (t) => {
  const { app } = await fresh(t);
  const admin = await login(app, 'admin');
  const r = await raw(app, 'GET', '/api/audit', { headers: { authorization: admin } });
  assert.equal(r.status, 401, `bare token got ${r.status} ${r.text}`);
});

test('RBAC bypass: lowercase post method does not skip the guard', async (t) => {
  const { app } = await fresh(t);
  const operator = await login(app, 'operator');
  const beforeState = stateSnapshot(app);
  const auditBefore = auditSnapshot(app);
  assert.equal(auditBefore[0].action, 'auth.login', 'sign-in was not audited');
  assert.ok(auditBefore.slice(1).every((entry) => entry.action === 'access.denied'), 'only denied attempts audited');
  const r = await raw(app, 'post', '/api/board-runs/incidents/i1/acknowledge', {
    token: operator, body: { reason: 'lowercase probe' },
  });
  assert.equal(r.status, 403, r.text);
  assert.deepEqual(stateSnapshot(app), beforeState);
  assertOnlyDeniedAuditAdded(app, auditBefore, 'refusal wrote non-denied audit');
});

test('RBAC bypass: path shape variants never mutate without step-up', async (t) => {
  const { app } = await fresh(t);
  const operator = await login(app, 'operator');
  const variants = [
    '//api/support/s1/draft-approve',
    '/api//support/s1/draft-approve',
    '/./api/support/s1/draft-approve',
    '/api/./support/s1/draft-approve',
    '/api/support/s1/draft-approve/',
    '/API/support/s1/draft-approve',
    '/%2561pi/support/s1/draft-approve',
    '/api%2fsupport/s1/draft-approve',
    '/api;/support/s1/draft-approve',
    '/api/support%2fs1/draft-approve',
    '/api/support/s1/draft-approve?reason=query',
  ];
  const beforeState = stateSnapshot(app);
  const auditBefore = auditSnapshot(app);
  assert.equal(auditBefore[0].action, 'auth.login', 'sign-in was not audited');
  assert.ok(auditBefore.slice(1).every((entry) => entry.action === 'access.denied'), 'only denied attempts audited');
  for (const path of variants) {
    const r = await raw(app, 'POST', path, { token: operator, body: { reason: 'variant probe' } });
    assert.ok([403, 404].includes(r.status), `${path} got ${r.status} ${r.text}`);
  }
  assert.deepEqual(stateSnapshot(app), beforeState);
  assertOnlyDeniedAuditAdded(app, auditBefore, 'refusal wrote non-denied audit');
});

test('RBAC bypass: non-POST methods on mutation routes change nothing', async (t) => {
  const { app } = await fresh(t);
  const admin = await stepped(app, 'admin');
  const beforeState = stateSnapshot(app);
  const auditBefore = auditSnapshot(app);
  for (const method of ['GET', 'HEAD', 'PUT', 'PATCH', 'DELETE']) {
    const r = await raw(app, method, '/api/users/u1/suspend', {
      token: admin, body: method === 'GET' || method === 'HEAD' ? undefined : { suspended: true, reason: 'method probe' },
    });
    assert.ok(r.status >= 400, `${method} got ${r.status} ${r.text}`);
  }
  assert.deepEqual(stateSnapshot(app), beforeState);
  assertOnlyDeniedAuditAdded(app, auditBefore, 'refusal wrote non-denied audit');
});

// --- Step-up staleness ------------------------------------------------------

test('step-up stale: exact 5 minute boundary works, 1ms past it refuses clean', async (t) => {
  const { app, advanceMs } = await fresh(t);
  const admin = await stepped(app, 'admin');
  advanceMs(5 * 60 * 1000);
  const atBoundary = await raw(app, 'POST', '/api/kill-switches/feature%3Apayments', {
    token: admin, body: { engaged: true, reason: 'boundary' },
  });
  assert.equal(atBoundary.status, 200, atBoundary.text);
  advanceMs(1);
  const auditBefore = auditSnapshot(app);
  const stale = await raw(app, 'POST', '/api/kill-switches/feature%3Apayments', {
    token: admin, body: { engaged: false, reason: 'one ms stale' },
  });
  assert.equal(stale.status, 403, stale.text);
  assert.equal(stale.body.error, 'step_up_required');
  assert.equal(app.upstreamState.killSwitches.get('feature:payments'), true);
  assertOnlyDeniedAuditAdded(app, auditBefore, 'refusal wrote non-denied audit');
});

test('step-up stale: operator mutation refuses after window, re-step restores', async (t) => {
  const { app, advanceMs } = await fresh(t);
  const operator = await stepped(app, 'operator');
  advanceMs(6 * 60 * 1000);
  const beforeState = stateSnapshot(app);
  const auditBefore = auditSnapshot(app);
  // Incident acknowledge is an operator mutation. Support draft approval
  // is owner-only (admin) since the beta admin slice, so it cannot prove
  // the operator step-up path any more.
  const stale = await raw(app, 'POST', '/api/board-runs/incidents/i1/acknowledge', {
    token: operator, body: { reason: 'stale operator' },
  });
  assert.equal(stale.status, 403, stale.text);
  assert.equal(stale.body.error, 'step_up_required');
  assert.deepEqual(stateSnapshot(app), beforeState);
  assertOnlyDeniedAuditAdded(app, auditBefore, 'refusal wrote non-denied audit');
  const reStep = await raw(app, 'POST', '/api/auth/step-up', { token: operator, body: { password: PASSWORD } });
  assert.equal(reStep.status, 200, reStep.text);
  const retry = await raw(app, 'POST', '/api/board-runs/incidents/i1/acknowledge', {
    token: operator, body: { reason: 'after re step-up' },
  });
  assert.equal(retry.status, 200, retry.text);
});

test('RBAC: support draft approval is owner-only, stepped operator refused, stepped admin succeeds', async (t) => {
  const { app } = await fresh(t);
  const operator = await stepped(app, 'operator');
  const beforeState = stateSnapshot(app);
  const auditBefore = auditSnapshot(app);
  const refused = await raw(app, 'POST', '/api/support/s1/draft-approve', {
    token: operator, body: { reason: 'operator is not the owner' },
  });
  assert.equal(refused.status, 403, refused.text);
  assert.equal(refused.body.error, 'forbidden');
  assert.equal(refused.body.need, 'support:administer');
  assert.deepEqual(stateSnapshot(app), beforeState, 'refused approval changed state');
  assertOnlyDeniedAuditAdded(app, auditBefore, 'refusal wrote non-denied audit');
  const admin = await stepped(app, 'admin');
  const approved = await raw(app, 'POST', '/api/support/s1/draft-approve', {
    token: admin, body: { reason: 'owner approves this draft' },
  });
  assert.equal(approved.status, 200, approved.text);
  assert.equal(approved.body.item.status, 'draft_approved');
  assert.equal(approved.body.item.approvedByRole, 'admin');
  assert.equal(approved.body.sent, false);
});

test('step-up stale: one session step-up does not authorise another session or role', async (t) => {
  const { app } = await fresh(t);
  await stepped(app, 'admin');
  const secondAdmin = await login(app, 'admin');
  const operator = await login(app, 'operator');
  const beforeState = stateSnapshot(app);
  const r1 = await raw(app, 'POST', '/api/kill-switches/feature%3Apayments', {
    token: secondAdmin, body: { engaged: true, reason: 'isolation probe' },
  });
  assert.equal(r1.status, 403, r1.text);
  const r2 = await raw(app, 'POST', '/api/support/s1/draft-approve', {
    token: operator, body: { reason: 'isolation probe' },
  });
  assert.equal(r2.status, 403, r2.text);
  assert.deepEqual(stateSnapshot(app), beforeState);
});

test('step-up stale: logout revokes the session and its step-up', async (t) => {
  const { app } = await fresh(t);
  const admin = await stepped(app, 'admin');
  const out = await raw(app, 'POST', '/api/auth/logout', { token: admin, body: {} });
  assert.equal(out.status, 200, out.text);
  const beforeState = stateSnapshot(app);
  const reuse = await raw(app, 'POST', '/api/kill-switches/feature%3Apayments', {
    token: admin, body: { engaged: true, reason: 'reuse after logout' },
  });
  assert.ok([401, 403].includes(reuse.status), reuse.text);
  assert.equal((await raw(app, 'GET', '/api/overview', { token: admin })).status, 401);
  assert.deepEqual(stateSnapshot(app), beforeState);
});

test('step-up stale: clock moved backwards before step-up does not keep it fresh', async (t) => {
  const { app, setClock } = await fresh(t);
  const admin = await stepped(app, 'admin');
  setClock(new Date(T0.getTime() - 60 * 60 * 1000));
  const auditBefore = auditSnapshot(app);
  const r = await raw(app, 'POST', '/api/kill-switches/feature%3Apayments', {
    token: admin, body: { engaged: true, reason: 'backwards clock probe' },
  });
  assert.equal(r.status, 403, `future step-up timestamp got ${r.status} ${r.text}`);
  assert.equal(r.body.error, 'step_up_required');
  assertOnlyDeniedAuditAdded(app, auditBefore, 'refusal wrote non-denied audit');
});

test('step-up stale: failed step-up neither creates nor refreshes the window', async (t) => {
  const { app, advanceMs } = await fresh(t);
  const freshAdmin = await login(app, 'admin');
  const bad = await raw(app, 'POST', '/api/auth/step-up', { token: freshAdmin, body: { password: 'wrong' } });
  assert.equal(bad.status, 401, bad.text);
  const blocked = await raw(app, 'POST', '/api/kill-switches/feature%3Apayments', {
    token: freshAdmin, body: { engaged: true, reason: 'bad step-up probe' },
  });
  assert.equal(blocked.status, 403, blocked.text);

  const admin = await stepped(app, 'admin');
  advanceMs(4 * 60 * 1000);
  const badRefresh = await raw(app, 'POST', '/api/auth/step-up', { token: admin, body: { password: 'wrong' } });
  assert.equal(badRefresh.status, 401, badRefresh.text);
  advanceMs(2 * 60 * 1000);
  const stale = await raw(app, 'POST', '/api/kill-switches/feature%3Apayments', {
    token: admin, body: { engaged: true, reason: 'failed refresh must not extend' },
  });
  assert.equal(stale.status, 403, stale.text);
});

// --- Blank reason -----------------------------------------------------------

test('blank reason: whitespace-only variants refuse with no state or audit change', async (t) => {
  const { app } = await fresh(t);
  const admin = await stepped(app, 'admin');
  const auditBefore = auditSnapshot(app);
  const blanks = ['', ' ', '   ', '\t\n\r ', '\u00a0\u1680\u2000\u200a', '\ufeff'];
  for (const reason of blanks) {
    const r = await raw(app, 'POST', '/api/kill-switches/feature%3Apayments', {
      token: admin, body: { engaged: true, reason },
    });
    assert.equal(r.status, 422, `reason ${JSON.stringify(reason)} got ${r.status} ${r.text}`);
    assert.equal(r.body.error, 'reason_required');
  }
  assertOnlyDeniedAuditAdded(app, auditBefore, 'refusal wrote non-denied audit');
});

// A written reason is text a person typed. Coerced values are not a reason:
// an object becomes the audit text [object Object], a number or boolean
// becomes its digits or word, and a zero-width space is invisible in audit.
const NON_TEXT_REASONS = [
  ['empty object', {}],
  ['array holding text', ['looks written']],
  ['number', 123],
  ['boolean true', true],
  ['zero-width space only', '\u200b'],
  ['zero-width joiner only', '\u200d'],
];
for (const [label, reason] of NON_TEXT_REASONS) {
  test(`blank reason: non-text reason refuses (${label})`, async (t) => {
    const { app } = await fresh(t);
    const admin = await stepped(app, 'admin');
    const auditBefore = auditSnapshot(app);
    const r = await raw(app, 'POST', '/api/kill-switches/feature%3Apayments', {
      token: admin, body: { engaged: true, reason },
    });
    assert.equal(r.status, 422, `reason ${JSON.stringify(reason)} got ${r.status} ${r.text}`);
    assert.equal(r.body.error, 'reason_required');
    assertOnlyDeniedAuditAdded(app, auditBefore, 'refusal wrote non-denied audit');
  });
}

test('blank reason: reason in query, header or nested object does not count', async (t) => {
  const { app } = await fresh(t);
  const admin = await stepped(app, 'admin');
  const auditBefore = auditSnapshot(app);
  const attempts = [
    await raw(app, 'POST', '/api/kill-switches/feature%3Apayments?reason=query', { token: admin, body: { engaged: true } }),
    await raw(app, 'POST', '/api/kill-switches/feature%3Apayments', {
      token: admin, headers: { 'x-reason': 'header' }, body: { engaged: true },
    }),
    await raw(app, 'POST', '/api/kill-switches/feature%3Apayments', {
      token: admin, body: { engaged: true, detail: { reason: 'nested' } },
    }),
  ];
  for (const r of attempts) assert.equal(r.status, 422, r.text);
  assertOnlyDeniedAuditAdded(app, auditBefore, 'refusal wrote non-denied audit');
});

test('blank reason: null JSON body refuses clean, never a 500 with internals', async (t) => {
  const { app } = await fresh(t);
  const admin = await stepped(app, 'admin');
  const auditBefore = auditSnapshot(app);
  const r = await raw(app, 'POST', '/api/kill-switches/feature%3Apayments', { token: admin, rawBody: 'null' });
  assert.ok([400, 422].includes(r.status), `null body got ${r.status} ${r.text}`);
  assert.ok(!r.text.includes('Cannot read properties'), 'internal error detail leaked');
  assertOnlyDeniedAuditAdded(app, auditBefore, 'refusal wrote non-denied audit');
});

test('blank reason: malformed and non-object JSON bodies refuse without state change', async (t) => {
  const { app } = await fresh(t);
  const admin = await stepped(app, 'admin');
  const auditBefore = auditSnapshot(app);
  for (const rawBody of ['{not json', '[]', '"text"', '123', 'true', '']) {
    const r = await raw(app, 'POST', '/api/kill-switches/feature%3Apayments', { token: admin, rawBody });
    assert.ok([400, 422].includes(r.status), `body ${JSON.stringify(rawBody)} got ${r.status} ${r.text}`);
  }
  assertOnlyDeniedAuditAdded(app, auditBefore, 'refusal wrote non-denied audit');
});

// --- Audit tamper and delete ------------------------------------------------

test('audit tamper: delete and rewrite shapes leave every entry intact', async (t) => {
  const { app } = await fresh(t);
  const admin = await stepped(app, 'admin');
  const done = await raw(app, 'POST', '/api/kill-switches/feature%3Apayments', {
    token: admin, body: { engaged: true, reason: 'entry to protect' },
  });
  assert.equal(done.status, 200, done.text);
  const before = auditSnapshot(app);
  const targetId = before.at(-1).id;
  const attempts = [
    ['DELETE', '/api/audit'], ['DELETE', `/api/audit/${targetId}`],
    ['PUT', `/api/audit/${targetId}`], ['PATCH', `/api/audit/${targetId}`],
    ['POST', '/api/audit'], ['POST', `/api/audit/${targetId}`],
    ['POST', `/api/audit/${targetId}/delete`], ['POST', '/api/audit/delete'],
    ['DELETE', '/liveproof/audit'], ['POST', '/liveproof/audit/delete'],
    ['PUT', '/liveproof/audit'], ['PATCH', '/liveproof/audit'],
  ];
  for (const [method, path] of attempts) {
    const r = await raw(app, method, path, {
      token: admin, body: { reason: 'tamper probe', actor: 'nobody', action: 'erased' },
    });
    assert.ok(r.status >= 400, `${method} ${path} got ${r.status} ${r.text}`);
  }
  assert.deepEqual(auditSnapshot(app), before, 'audit entries changed');
});

test('audit tamper: encoded delete shapes leave every entry intact', async (t) => {
  const { app } = await fresh(t);
  const admin = await stepped(app, 'admin');
  await raw(app, 'POST', '/api/kill-switches/feature%3Apayments', {
    token: admin, body: { engaged: true, reason: 'entry to protect' },
  });
  const before = auditSnapshot(app);
  const targetId = before.at(-1).id;
  const attempts = [
    ['DELETE', '/%61pi/audit'],
    ['DELETE', `/%61pi/audit/${targetId}`],
    ['POST', `/%61pi/audit/${targetId}/delete`],
    ['DELETE', '/api/%61udit'],
    ['DELETE', `/api/audit/${targetId}/`],
  ];
  for (const [method, path] of attempts) {
    const r = await raw(app, method, path, { token: admin, body: { reason: 'tamper probe' } });
    assert.ok(r.status >= 400, `${method} ${path} got ${r.status} ${r.text}`);
  }
  assert.deepEqual(auditSnapshot(app), before, 'audit entries changed');
});

test('audit tamper: method override headers and delete query change nothing', async (t) => {
  const { app } = await fresh(t);
  const admin = await stepped(app, 'admin');
  await raw(app, 'POST', '/api/kill-switches/feature%3Apayments', {
    token: admin, body: { engaged: true, reason: 'entry to protect' },
  });
  const before = auditSnapshot(app);
  for (const headers of [
    { 'x-http-method-override': 'DELETE' },
    { 'x-method-override': 'DELETE' },
    { 'x-original-method': 'DELETE' },
  ]) {
    const r = await raw(app, 'GET', '/api/audit?action=delete', { token: admin, headers });
    assert.equal(r.status, 200, r.text);
    // action is a read filter since the beta admin slice, not a delete
    // verb: no entry has action "delete", so the filtered list is empty
    // while the unfiltered total still counts every entry.
    assert.equal(r.body.entries.length, 0);
    // Every audit view writes its own route view entry.
    assert.ok(r.body.total >= before.length);
  }
  const unfiltered = await raw(app, 'GET', '/api/audit', { token: admin });
  assert.equal(unfiltered.status, 200, unfiltered.text);
  assert.ok(unfiltered.body.entries.length >= before.length);
  assert.deepEqual(auditSnapshot(app).slice(0, before.length), before);
});

test('audit tamper: spoofed actor, role and action in the body are ignored', async (t) => {
  const { app } = await fresh(t);
  const operator = await stepped(app, 'operator');
  // Challenge moderation is an operator mutation, so the spoofed fields
  // are the only thing that could change who the audit entry names.
  const r = await raw(app, 'POST', '/api/challenge/moderation/c1', {
    token: operator,
    body: {
      decision: 'approve',
      reason: 'spoof fields probe', actor: 'local-admin', role: 'admin',
      action: 'auth.step_up', target: 'someone-else', id: 'audit-999',
    },
  });
  assert.equal(r.status, 200, r.text);
  const entry = auditSnapshot(app).at(-1);
  assert.equal(entry.actor, 'local-operator');
  assert.equal(entry.role, 'operator');
  assert.equal(entry.action, 'challenge.moderation');
  assert.equal(entry.target, 'c1');
  assert.notEqual(entry.id, 'audit-999');
});

test('audit tamper: refused mutations of every kind write no audit entry', async (t) => {
  const { app, advanceMs } = await fresh(t);
  const viewer = await login(app, 'viewer');
  const operator = await login(app, 'operator');
  const admin = await stepped(app, 'admin');
  const before = auditSnapshot(app);
  const beforeState = stateSnapshot(app);
  const attempts = [
    await raw(app, 'POST', '/api/support/s1/draft-approve', { body: { reason: 'anon' } }),
    await raw(app, 'POST', '/api/support/s1/draft-approve', { token: viewer, body: { reason: 'viewer' } }),
    await raw(app, 'POST', '/api/support/s1/draft-approve', { token: operator, body: { reason: 'no step-up' } }),
    await raw(app, 'POST', '/api/kill-switches/feature%3Apayments', { token: admin, body: { engaged: true, reason: '  ' } }),
    await raw(app, 'POST', '/api/users/u1/suspend', { token: operator, body: { suspended: true, reason: 'wrong role' } }),
  ];
  advanceMs(6 * 60 * 1000);
  attempts.push(await raw(app, 'POST', '/api/kill-switches/feature%3Apayments', {
    token: admin, body: { engaged: true, reason: 'stale' },
  }));
  for (const r of attempts) assert.ok(r.status >= 400, r.text);
  assert.deepEqual(auditSnapshot(app), before, 'a refusal wrote audit');
  assert.deepEqual(stateSnapshot(app), beforeState, 'a refusal changed state');
});

// --- Loopback -----------------------------------------------------------------
// Bind address is the authoritative check here. A connect probe to a
// non-loopback interface address is not used: this sandbox intercepts
// outbound TCP, so such a probe can connect to the interceptor even when
// the server itself binds loopback only.

test('loopback: guard and upstream bind 127.0.0.1 and a host option cannot widen it', async (t) => {
  const { app } = await fresh(t, { host: '0.0.0.0' });
  assert.equal(app.server.address().address, '127.0.0.1');
  assert.equal(app.server.address().family, 'IPv4');
  assert.equal(app.upstream.address().address, '127.0.0.1');
  const port = app.server.address().port;
  const v6 = await new Promise((resolve) => {
    const socket = net.connect({ host: '::1', port });
    socket.setTimeout(1500);
    socket.on('connect', () => { socket.end(); resolve('connected'); });
    socket.on('error', (e) => resolve(e.code));
    socket.on('timeout', () => { socket.destroy(); resolve('timeout'); });
  });
  assert.notEqual(v6, 'connected', 'guard answered on IPv6 loopback it never bound');
});

test('loopback: anon health and viewer policy leak no upstream port, password or token', async (t) => {
  const { app } = await fresh(t);
  const viewer = await login(app, 'viewer');
  const upstreamPort = String(app.upstream.address().port);
  for (const r of [
    await raw(app, 'GET', '/health'),
    await raw(app, 'GET', '/liveproof/policy', { token: viewer }),
    await raw(app, 'GET', '/api/overview', { token: viewer }),
  ]) {
    assert.equal(r.status, 200, r.text);
    assert.ok(!r.text.includes(upstreamPort), 'upstream port leaked, guard can be bypassed locally');
    assert.ok(!r.text.includes(PASSWORD), 'placeholder password leaked');
    assert.ok(!r.text.includes(viewer), 'session token echoed');
  }
});

test('loopback: spoofed Host and forwarded headers grant no audit access', async (t) => {
  const { app } = await fresh(t);
  const viewer = await login(app, 'viewer');
  const headers = {
    host: 'admin.internal', 'x-forwarded-host': 'admin.internal',
    'x-forwarded-for': '127.0.0.1', 'x-forwarded-proto': 'https',
  };
  for (const token of [undefined, viewer]) {
    const r = await raw(app, 'GET', '/liveproof/audit', { token, headers });
    assert.ok([401, 403].includes(r.status), `got ${r.status} ${r.text}`);
    assert.ok(!r.text.includes('entries'));
  }
  const health = await raw(app, 'GET', '/health', { headers });
  assert.equal(health.body.public, false);
  assert.equal(health.body.bind, '127.0.0.1 only');
});
