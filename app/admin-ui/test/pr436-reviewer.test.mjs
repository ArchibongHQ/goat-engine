// PR 436 independent reviewer tests. Separate reviewer, separate file:
// the owner-only support draft approval contract, the audit reason rule
// on the direct admin surface, the prize budget gate, and RBAC matrix
// agreement between the admin route manifest and the liveproof policy.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createApp, ROUTES } from '../server.mjs';
import { MUTATIONS } from '../../liveproof-admin/policy.mjs';

const PASSWORD = 'local-admin-placeholder';

async function start(seed = {}) {
  const assignedSeed = { ...seed,
    accessGrants: [{ subject: 'local-admin',
      permission: 'support:administer' }],
    restrictions: { external_sharing: true } };
  const server = createApp({ seed: assignedSeed, env: { ADMIN_UI_LOCAL_PASSWORD: PASSWORD } });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  const base = `http://127.0.0.1:${server.address().port}`;
  const call = async (path, { method = 'GET', token, body } = {}) => {
    const res = await fetch(base + path, {
      method,
      headers: {
        'content-type': 'application/json',
        ...(token ? { authorization: `Bearer ${token}` } : {}),
      },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    return { status: res.status, body: await res.json().catch(() => ({})) };
  };
  const token = async (role, stepped = false) => {
    const r = await call('/api/auth/login', {
      method: 'POST', body: { username: role, password: PASSWORD },
    });
    assert.equal(r.status, 200, JSON.stringify(r.body));
    if (stepped) {
      const s = await call('/api/auth/step-up', {
        method: 'POST', token: r.body.token, body: { password: PASSWORD },
      });
      assert.equal(s.status, 200, JSON.stringify(s.body));
    }
    return r.body.token;
  };
  return { server, call, token, close: () => server.close() };
}

test('reviewer: stepped operator cannot approve, reject or send a support draft', async () => {
  const app = await start({
    supportQueue: [{ id: 's1', status: 'draft_prepared', draft: 'Draft text.' }],
  });
  try {
    const operator = await app.token('operator', true);
    const auditBefore = app.server.adminState.audit.length;
    for (const action of ['draft-approve', 'draft-reject', 'send']) {
      const r = await app.call(`/api/support/s1/${action}`, {
        method: 'POST', token: operator, body: { reason: 'operator probe' },
      });
      assert.equal(r.status, 403, `${action} got ${r.status}`);
      assert.equal(r.body.error, 'forbidden');
      assert.equal(r.body.need, 'support:administer');
    }
    assert.equal(app.server.adminState.supportQueue[0].status, 'draft_prepared');
    assert.equal(app.server.adminState.audit.length, auditBefore + 3, 'denied attempts are audited and alerted');
  } finally { app.close(); }
});

test('reviewer: admin approval needs step-up and a written reason, then audits the owner decision', async () => {
  const app = await start({
    supportQueue: [{ id: 's1', status: 'draft_prepared', draft: 'Draft text.' }],
  });
  try {
    const adminPlain = await app.token('admin');
    const noStep = await app.call('/api/support/s1/draft-approve', {
      method: 'POST', token: adminPlain, body: { reason: 'owner probe' },
    });
    assert.equal(noStep.status, 403);
    assert.equal(noStep.body.error, 'step_up_required');

    const admin = await app.token('admin', true);
    // A written reason is text a person typed. Coerced values and
    // invisible format characters are not a reason, on the direct
    // admin surface as well as behind the liveproof guard.
    for (const reason of [undefined, '', '   ', 123, true, {}, ['x'], '\u200b', '\u200d\ufeff']) {
      const r = await app.call('/api/support/s1/draft-approve', {
        method: 'POST', token: admin, body: { reason },
      });
      assert.equal(r.status, 422, `reason ${JSON.stringify(reason)} got ${r.status}`);
      assert.equal(r.body.error, 'reason_required');
      assert.equal(app.server.adminState.supportQueue[0].status, 'draft_prepared');
    }

    const ok = await app.call('/api/support/s1/draft-approve', {
      method: 'POST', token: admin, body: { reason: '  owner approves  ' },
    });
    assert.equal(ok.status, 200, JSON.stringify(ok.body));
    assert.equal(ok.body.item.status, 'draft_approved');
    assert.equal(ok.body.item.approvedByRole, 'admin');
    assert.equal(ok.body.sent, false, 'approval never auto-sends');
    const entry = app.server.adminState.audit.at(-1);
    assert.equal(entry.action, 'support.draft_decision');
    assert.equal(entry.actor, 'local-admin');
    assert.equal(entry.role, 'admin');
    assert.equal(entry.target, 's1');
    assert.equal(entry.reason, 'owner approves');
  } finally { app.close(); }
});

test('reviewer: an empty or blank draft cannot be approved or queued for send', async () => {
  const app = await start({
    supportQueue: [
      { id: 's-empty', status: 'pending', draft: null },
      { id: 's-blank', status: 'draft_prepared', draft: '   ' },
      { id: 's-seeded', status: 'draft_approved', draft: null, approvedBy: 'local-owner', approvedByRole: 'owner' },
    ],
  });
  try {
    const admin = await app.token('admin', true);
    for (const id of ['s-empty', 's-blank']) {
      const r = await app.call(`/api/support/${id}/draft-approve`, {
        method: 'POST', token: admin, body: { reason: 'approve nothing probe' },
      });
      assert.equal(r.status, 422, `${id} approve got ${r.status} ${JSON.stringify(r.body)}`);
      assert.equal(r.body.error, 'draft_required');
    }
    const send = await app.call('/api/support/s-seeded/send', {
      method: 'POST', token: admin, body: { reason: 'send nothing probe' },
    });
    assert.equal(send.status, 422, `seeded blank send got ${send.status}`);
    assert.equal(send.body.error, 'draft_required');
    assert.equal(app.server.adminState.supportQueue[2].status, 'draft_approved');

    // Rejecting an empty draft stays allowed, and supplying the draft
    // text at approval time rescues an empty item.
    const rejected = await app.call('/api/support/s-empty/draft-reject', {
      method: 'POST', token: admin, body: { reason: 'nothing to send' },
    });
    assert.equal(rejected.status, 200, JSON.stringify(rejected.body));
    const rescued = await app.call('/api/support/s-blank/draft-approve', {
      method: 'POST', token: admin,
      body: { reason: 'owner wrote it', editedDraft: 'Real draft text.' },
    });
    assert.equal(rescued.status, 200, JSON.stringify(rescued.body));
    assert.equal(rescued.body.item.draft, 'Real draft text.');
  } finally { app.close(); }
});

test('reviewer: prize gate opens only on boolean budget approval', async () => {
  for (const budgetApproved of [undefined, false, 'true', 1, null]) {
    const app = await start({ prizes: [{ id: 'p1', status: 'pending', budgetApproved }] });
    try {
      const operator = await app.token('operator', true);
      const op = await app.call('/api/challenge/prizes/p1/fulfil', {
        method: 'POST', token: operator, body: { reason: 'operator probe' },
      });
      assert.equal(op.status, 403, `operator, budgetApproved=${String(budgetApproved)}`);
      const admin = await app.token('admin', true);
      const r = await app.call('/api/challenge/prizes/p1/fulfil', {
        method: 'POST', token: admin, body: { reason: 'fulfil probe' },
      });
      assert.equal(r.status, 409, `budgetApproved=${String(budgetApproved)} got ${r.status}`);
      assert.equal(r.body.error, 'prize_budget_gate');
      assert.equal(app.server.adminState.prizes[0].status, 'pending');
      assert.ok(app.server.adminState.audit.some(
        (e) => e.action === 'challenge.prize_fulfil_denied' && e.reason === 'fulfil probe',
      ), 'denied fulfilment audited with its reason');
    } finally { app.close(); }
  }
  const app = await start({ prizes: [{ id: 'p1', status: 'pending', budgetApproved: true }] });
  try {
    const admin = await app.token('admin', true);
    const ok = await app.call('/api/challenge/prizes/p1/fulfil', {
      method: 'POST', token: admin, body: { reason: 'budget approved' },
    });
    assert.equal(ok.status, 200, JSON.stringify(ok.body));
    const again = await app.call('/api/challenge/prizes/p1/fulfil', {
      method: 'POST', token: admin, body: { reason: 'twice probe' },
    });
    assert.equal(again.status, 409, 'second fulfilment refused');
  } finally { app.close(); }
});

test('reviewer: RBAC matrix agrees across admin routes and liveproof policy', () => {
  const route = (path) => ROUTES.find((r) => r.method === 'POST' && r.path === path);
  assert.equal(route('/api/support/:id/draft-prepare').minRole, 'support');
  for (const path of ['/api/support/:id/draft-approve', '/api/support/:id/draft-reject', '/api/support/:id/send']) {
    assert.equal(route(path).minRole, 'support', path);
    assert.equal(route(path).stepUp, true, path);
  }
  assert.equal(route('/api/challenge/prizes/:id/fulfil').minRole, 'admin');
  assert.equal(route('/api/challenge/prizes/:id/fulfil').stepUp, true);
  // Every liveproof mutation names a real admin route at the same role,
  // so the two copies of the matrix cannot drift apart silently.
  for (const m of MUTATIONS) {
    const r = ROUTES.find((x) => x.method === m.method && x.path === m.path);
    assert.ok(r, `${m.id} has no admin route`);
    assert.equal(r.minRole, m.minRole, `${m.id} role drift`);
    // auth.step-up is the gate itself, guard exempt, audited upstream.
    // Sign out everywhere confirms the password again upstream under
    // the step-up lockout and is audited there with a fixed reason,
    // so it is guard exempt too. A viewer cannot step up at all, so
    // demanding reason plus step-up first would make it unusable.
    const guarded = m.path !== '/api/auth/step-up'
      && m.path !== '/api/auth/logout-all';
    assert.equal(m.reasonRequired, guarded, m.id);
    assert.equal(m.stepUpRequired, guarded, m.id);
    assert.equal(m.auditRequired, true, m.id);
  }
});

test('reviewer: liveproof MUTATIONS inventory covers every admin POST route exactly once', () => {
  const posts = ROUTES.filter((r) => r.method === 'POST');
  const key = (r) => `${r.method} ${r.path}`;
  const byKey = new Map(MUTATIONS.map((m) => [key(m), m]));
  assert.equal(byKey.size, MUTATIONS.length, 'duplicate mutation inventory rows');
  assert.equal(new Set(MUTATIONS.map((m) => m.id)).size, MUTATIONS.length, 'duplicate mutation ids');
  const missing = posts.filter((r) => !byKey.has(key(r))).map(key);
  assert.deepEqual(missing, [], `POST routes missing from MUTATIONS: ${missing.join(', ')}`);
  const extra = MUTATIONS.filter((m) => !posts.some((r) => key(r) === key(m))).map(key);
  assert.deepEqual(extra, [], `MUTATIONS rows with no admin POST route: ${extra.join(', ')}`);
  assert.equal(MUTATIONS.length, posts.length, 'inventory and route manifest counts agree');
  for (const route of posts) {
    const m = byKey.get(key(route));
    assert.equal(m.minRole, route.minRole, `${m.id} minRole drift`);
    assert.ok(typeof m.auditAction === 'string' && m.auditAction.length > 0, `${m.id} auditAction`);
    assert.equal(m.auditRequired, true, `${m.id} auditRequired`);
    if (m.path === '/api/auth/step-up' || m.path === '/api/auth/logout-all') {
      // Step-up is the gate itself: the guard exempts it, upstream audits
      // it with a fixed reason. Claiming reason plus step-up required
      // here would be circular and false. Sign out everywhere confirms
      // the password again upstream under the step-up lockout, is
      // audited there with a fixed reason, and a viewer cannot step
      // up at all, so the same exemption holds for it.
      assert.equal(m.reasonRequired, false, `${m.id} reasonRequired`);
      assert.equal(m.stepUpRequired, false, `${m.id} stepUpRequired`);
    } else {
      assert.equal(m.reasonRequired, true, `${m.id} reasonRequired`);
      assert.equal(m.stepUpRequired, true, `${m.id} stepUpRequired`);
    }
  }
});
