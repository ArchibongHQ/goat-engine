// Owner closeout route tests: only the owner, freshly stepped up,
// can run the combined closeout, the body cannot supply evidence or
// spend approval, real observers run inside the combined caller,
// and unregistered artefact loaders keep their proof missing by
// name. No merge, deploy, payment or provider.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  CLOSEOUT_ROUTE, parseCloseoutRequest, runOwnerCloseout,
} from '../prepared-heads-closeout-route.mjs';
import { createApp, ROUTES } from '../server.mjs';

const NOW = Date.parse('2026-12-29T12:00:00Z');
const ownerSession = (steppedUpAt) => ({
  account: { id: 'local-owner', role: 'owner' }, steppedUpAt,
});
const bindings = {
  expected_bundle: {
    bundle_date: '2026-12-29', generation_id: 'g1', source_id: 's1',
  },
  expected_board: { board_date: '2026-12-29', source_id: 's1' },
};

test('manifest entry is owner only with step-up', () => {
  const route = ROUTES.find((r) => r.path === CLOSEOUT_ROUTE.path);
  assert.deepEqual(
    { method: route.method, minRole: route.minRole, stepUp: route.stepUp, permission: route.permission },
    { method: 'POST', minRole: 'owner', stepUp: true, permission: 'operations:administer' });
});

test('body may carry only expected bindings', () => {
  const ok = parseCloseoutRequest({
    expected_bundle: { bundle_date: '2026-12-29', generation_id: 'g1', source_id: 's1' },
    expected_board: {
      board_date: '2026-12-29', generation_id: 'g1', source_id: 's1',
    },
    expected_mobile: {
      head: 'abc1234', producer_id: 'p1', source_id: 's1',
    },
  });
  assert.equal(ok.ok, true);
  assert.equal(ok.expectedBoard.generation_id, 'g1');
  assert.equal(ok.expectedMobile.producer_id, 'p1');
  const refused = parseCloseoutRequest({
    expected_bundle: { bundle_date: '2026-12-29', picks: [] },
    bundle: { picks: [] }, board: {}, ownerSpendApproval: true,
    observeFrontend: {}, admin: {},
  });
  assert.equal(refused.ok, false);
  assert.deepEqual(refused.refused.sort(), [
    'admin', 'board', 'bundle', 'expected_bundle.picks',
    'observeFrontend', 'ownerSpendApproval',
  ]);
});

test('non-owner and stale step-up are refused before any verdict', async () => {
  const admin = await runOwnerCloseout({
    session: { account: { id: 'a', role: 'admin' }, steppedUpAt: NOW },
    nowMs: NOW,
  });
  assert.equal(admin.status, 403);
  assert.equal(admin.body.error, 'owner_only');
  const stale = await runOwnerCloseout({
    session: ownerSession(NOW - 6 * 60000), nowMs: NOW,
  });
  assert.equal(stale.status, 403);
  assert.equal(stale.body.error, 'step_up_required');
  const anon = await runOwnerCloseout({ session: null, nowMs: NOW });
  assert.equal(anon.status, 401);
});

test('owner closeout names unregistered artefacts, spend false', async () => {
  const r = await runOwnerCloseout({
    session: ownerSession(NOW), nowMs: NOW, admin: {}, body: bindings,
  });
  assert.equal(r.status, 200);
  assert.equal(r.body.ready, false);
  assert.equal(r.body.spend_allowed, false);
  assert.equal(r.body.loaders.chats_bundle, 'missing');
  assert.equal(r.body.loaders.board, 'missing');
  assert.equal(r.body.loaders.mobile_proof, 'missing');
  assert.equal(r.body.loaders.booking_receipts, 'missing');
  // Real observers ran even with no artefacts loaded.
  assert.equal(r.body.observers.frontend, 'ran');
  assert.equal(r.body.observers.backend, 'ran');
  assert.ok(r.body.missing.user_chats.length > 0);
  assert.ok(r.body.missing.frontend.length > 0);
});

test('live route: anon 401, admin 403, owner needs step-up', async () => {
  const password = 'local-admin-placeholder';
  const server = createApp({
    env: { ADMIN_UI_LOCAL_PASSWORD: password },
    boardRunsLoader: () => ({
      status: 'loaded', runs: [], incidents: [], note: 'loaded',
    }),
  });
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  const base = `http://127.0.0.1:${server.address().port}`;
  const call = async (path, token, body = {}) => {
    const res = await fetch(base + path, {
      method: 'POST',
      headers: {
        'content-type': 'application/json',
        ...(token ? { authorization: `Bearer ${token}` } : {}),
      },
      body: JSON.stringify(body),
    });
    return { status: res.status, body: await res.json() };
  };
  const login = async (username) => {
    const r = await call('/api/auth/login', null, { username, password });
    assert.equal(r.status, 200);
    return r.body.token;
  };
  try {
    const anon = await call(CLOSEOUT_ROUTE.path, null);
    assert.equal(anon.status, 401);
    const adminToken = await login('admin');
    const admin = await call(CLOSEOUT_ROUTE.path, adminToken);
    assert.equal(admin.status, 403);
    // The gate rank check refuses admin first; owner_only in the
    // route module is the second fence behind it.
    assert.equal(admin.body.error, 'forbidden');
    const ownerToken = await login('owner');
    const noStep = await call(CLOSEOUT_ROUTE.path, ownerToken);
    assert.equal(noStep.status, 403);
    assert.equal(noStep.body.error, 'step_up_required');
    const step = await call('/api/auth/step-up', ownerToken, { password });
    assert.equal(step.status, 200);
    const echo = await call(CLOSEOUT_ROUTE.path, ownerToken, {
      ownerSpendApproval: true, bundle: { picks: [] },
    });
    assert.equal(echo.status, 422);
    assert.equal(echo.body.error, 'closeout_fields_refused');
    const run = await call(CLOSEOUT_ROUTE.path, ownerToken, {
      expected_bundle: {
        bundle_date: '2026-12-29', generation_id: 'g1', source_id: 's1',
      },
      expected_board: {
        board_date: '2026-12-29', generation_id: 'g1', source_id: 's1',
      },
      expected_mobile: {
        head: 'abc1234', producer_id: 'p1', source_id: 's1',
      },
    });
    assert.equal(run.status, 200);
    assert.equal(run.body.ready, false);
    assert.equal(run.body.spend_allowed, false);
    assert.ok(run.body.missing.frontend.length > 0);
    assert.ok(run.body.missing.backend.length > 0);
  } finally {
    await new Promise((resolve) => server.close(resolve));
  }
});

test('malformed body and incomplete bindings refuse by name', async () => {
  assert.deepEqual(parseCloseoutRequest([]),
    { ok: false, error: 'closeout_body_invalid', refused: ['body'] });
  assert.deepEqual(parseCloseoutRequest('x').error, 'closeout_body_invalid');
  const partial = parseCloseoutRequest({
    expected_bundle: { bundle_date: '2026-12-29' },
    expected_board: { board_date: '2026-12-29', source_id: '  ' },
  });
  assert.equal(partial.ok, false);
  assert.equal(partial.error, 'closeout_bindings_incomplete');
  assert.deepEqual(partial.missing, [
    'expected_bundle.generation_id', 'expected_bundle.source_id',
    'expected_board.source_id',
  ]);
  const r = await runOwnerCloseout({
    session: ownerSession(NOW), nowMs: NOW, admin: {}, body: {},
  });
  assert.equal(r.status, 422);
  assert.equal(r.body.error, 'closeout_bindings_incomplete');
});

test('future step-up refuses and throwing loader names surface', async () => {
  const future = await runOwnerCloseout({
    session: ownerSession(NOW + 60000), nowMs: NOW, body: bindings,
  });
  assert.equal(future.status, 403);
  assert.equal(future.body.error, 'step_up_required');
  // A throwing loader must not propagate: the verdict returns with
  // the loader named failed, ready and spend false, so the server
  // audit entry for the run is still written by the handler.
  const r = await runOwnerCloseout({
    session: ownerSession(NOW), nowMs: NOW, admin: {}, body: bindings,
    loadChatsBundle: () => { throw new Error('loader down'); },
    loadDashboardBoard: async () => { throw new Error('board down'); },
  });
  assert.equal(r.status, 200);
  assert.equal(r.body.ok, false);
  assert.equal(r.body.ready, false);
  assert.equal(r.body.spend_allowed, false);
  assert.equal(r.body.loaders.chats_bundle, 'failed');
  assert.equal(r.body.loaders.dashboard_board, 'failed');
  assert.ok(r.body.missing.user_chats.length > 0);
  assert.ok(r.body.missing.user_dashboard.length > 0);
});
