import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { createApp } from '../server.mjs';

let server; let base;
const PASSWORD = 'local-admin-placeholder';
before(async () => {
  server = createApp({ env: { ADMIN_UI_LOCAL_PASSWORD: PASSWORD } });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  base = `http://127.0.0.1:${server.address().port}`;
});
after(() => server.close());
async function call(path, { method = 'GET', token, body } = {}) {
  const res = await fetch(base + path, { method, headers: { 'content-type': 'application/json', ...(token ? { authorization: `Bearer ${token}` } : {}) }, body: body === undefined ? undefined : JSON.stringify(body) });
  return { status: res.status, body: await res.json().catch(() => ({})) };
}
async function login(role) {
  const r = await call('/api/auth/login', { method: 'POST', body: { username: role, password: PASSWORD } });
  assert.equal(r.status, 200); return r.body.token;
}

test('milestones: auth gated, seeded deferred items, 360 phases', async () => {
  assert.equal((await call('/api/milestones')).status, 401);
  const viewer = await login('viewer');
  const r = await call('/api/milestones', { token: viewer });
  assert.equal(r.status, 200);
  const titles = r.body.milestones.map((m) => m.title.toLowerCase()).join(' | ');
  for (const item of ['audio', 'community', 'live scores', 'direct x', 'strategy search']) assert.ok(titles.includes(item), item);
  assert.ok(r.body.milestones.every((m) => m.id && m.phase && m.status && m.owner !== undefined));
  assert.ok(r.body.phases.length >= 3);
  // Betting-gap features approved 18 Dec 2026: all six seeded, phased.
  const byId = Object.fromEntries(r.body.milestones.map((m) => [m.id, m]));
  const gapPhases = {
    'bankroll-guardrail': 'launch',
    'slip-trimmer-warning': 'launch',
    'best-price-before-booking': 'launch',
    'personal-records': 'beta-phase-2',
    'bonus-real-value': 'later',
    'tilt-warning': 'later',
  };
  for (const [id, phase] of Object.entries(gapPhases)) {
    assert.ok(byId[id], `missing milestone ${id}`);
    assert.equal(byId[id].phase, phase, `${id} phase`);
    assert.equal(byId[id].status, 'planned', `${id} status`);
  }
});

test('milestones: operator adds and edits, viewer cannot, audit written', async () => {
  const viewer = await login('viewer');
  const denied = await call('/api/milestones', { method: 'POST', token: viewer, body: { title: 'X', phase: 'beta-2', reason: 'plan' } });
  assert.equal(denied.status, 403);
  const operator = await login('operator');
  const added = await call('/api/milestones', { method: 'POST', token: operator, body: { title: 'Basketball', phase: 'later', status: 'planned', reason: 'Decision 53 trigger' } });
  assert.equal(added.status, 201, JSON.stringify(added.body));
  const edited = await call(`/api/milestones/${added.body.milestone.id}`, { method: 'POST', token: operator, body: { status: 'blocked', notes: 'Needs football CLV proof', reason: 'update plan' } });
  assert.equal(edited.status, 200);
  assert.equal(edited.body.milestone.status, 'blocked');
  const noReason = await call('/api/milestones', { method: 'POST', token: operator, body: { title: 'Y', phase: 'later' } });
  assert.equal(noReason.status, 422);
  const admin = await login('admin');
  const audit = await call('/api/audit?action=milestone.create', { token: admin });
  assert.ok(audit.body.entries.length >= 1);
});
