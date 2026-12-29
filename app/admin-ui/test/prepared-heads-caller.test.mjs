import { test } from 'node:test';
import assert from 'node:assert/strict';
import { adminPreparedHeads, adminPreparedSource } from '../prepared-heads-caller.mjs';
import { createApp } from '../server.mjs';

const realArtefacts = () => ({
  auditEntries: [
    { actor: 'owner-1', role: 'owner', action: 'incident.acknowledge' },
    { actor: 'admin-1', role: 'admin', action: 'incident.acknowledge' },
  ],
  auditChainVerified: true,
  boardRuns: [{ status: 'published' }, { status: 'withheld' }],
  incidents: [
    { status: 'acknowledged', acknowledgedBy: 'operator-1' },
    { status: 'fixed' },
  ],
  incidentAckMechanism: {
    method: 'POST', path: '/api/board-runs/incidents/:id/acknowledge',
    minRole: 'operator', permission: 'board:operate',
  },
  stepUpWindowMs: 5 * 60 * 1000,
});

test('real admin artefacts derive ready admin evidence, spend still blocked', () => {
  const r = adminPreparedHeads(realArtefacts());
  assert.equal(r.admin_god_mode.ready, true);
  assert.deepEqual(r.admin_god_mode.missing, []);
  // Other surfaces have no real caller yet: named, not invented ready.
  assert.equal(r.ready, false);
  assert.equal(r.spend_allowed, false);
  assert.ok(r.surfaces.frontend.missing.length > 0);
});

test('open incident and non-owner audit fail closed by name', () => {
  const a = realArtefacts();
  a.incidents = [{ status: 'open' }];
  a.auditEntries = [{ actor: 'admin-1', role: 'admin', action: 'x' }];
  const r = adminPreparedHeads(a);
  assert.equal(r.admin_god_mode.ready, false);
  assert.ok(r.admin_god_mode.missing.includes('incident_ack'));
  assert.ok(r.admin_god_mode.missing.includes('owner_audit'));
});

test('clean queue, login-only audit and withheld board are judged honestly', () => {
  const clean = realArtefacts();
  clean.incidents = [{ status: 'fixed' }];
  assert.equal(adminPreparedHeads(clean).admin_god_mode.ready, true);
  clean.incidents = [];
  assert.equal(adminPreparedHeads(clean).evidence.incident_ack, true);
  const weak = realArtefacts();
  weak.auditEntries = [{ actor: 'owner-1', role: 'owner', action: 'auth.login' }];
  weak.boardRuns = [{ status: 'withheld' }];
  const r = adminPreparedHeads(weak);
  assert.equal(r.evidence.owner_audit, false);
  assert.equal(r.evidence.board_runs, false);
  assert.equal(r.admin_god_mode.ready, false);
  const unverified = realArtefacts();
  unverified.auditChainVerified = false;
  assert.equal(adminPreparedHeads(unverified).evidence.owner_audit, false);
});

test('wrong step-up window and empty artefacts never pass', () => {
  const a = realArtefacts();
  a.stepUpWindowMs = 30 * 60 * 1000;
  assert.ok(adminPreparedHeads(a).admin_god_mode.missing
    .includes('step_up_5min'));
  const empty = adminPreparedHeads({});
  assert.equal(empty.admin_god_mode.ready, false);
  assert.equal(empty.spend_allowed, false);
  assert.deepEqual(adminPreparedSource({}).incidents, []);
  assert.equal(adminPreparedSource({}).audit_chain_verified, false);
});

test('server route serves admin readiness from real board history', async () => {
  const password = 'local-admin-placeholder';
  const server = createApp({
    env: { ADMIN_UI_LOCAL_PASSWORD: password },
    boardRunsLoader: () => ({
      status: 'loaded',
      runs: [{ id: 'daily-run-2026-12-20', status: 'published' }],
      incidents: [{ id: 'withheld-1', status: 'open' }],
      note: 'loaded',
    }),
  });
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  const base = `http://127.0.0.1:${server.address().port}`;
  try {
    const anon = await fetch(`${base}/api/operations/prepared-heads`);
    assert.equal(anon.status, 401);
    const login = await fetch(`${base}/api/auth/login`, {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ username: 'owner', password }),
    });
    assert.equal(login.status, 200);
    const { token } = await login.json();
    const body = await fetch(`${base}/api/operations/prepared-heads`, {
      headers: { authorization: `Bearer ${token}` },
    }).then((res) => res.json());
    assert.equal(body.ok, true);
    assert.equal(body.evidence.step_up_5min, true);
    assert.equal(body.evidence.board_runs, true);
    // Login plus route view is not an owner audit proof.
    assert.equal(body.evidence.owner_audit, false);
    assert.equal(body.evidence.incident_ack, false);
    assert.ok(body.admin_god_mode.missing.includes('incident_ack'));
    assert.equal(body.spend_allowed, false);
  } finally {
    await new Promise((resolve) => server.close(resolve));
  }
});
