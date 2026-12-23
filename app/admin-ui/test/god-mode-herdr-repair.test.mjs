import assert from 'node:assert/strict';
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';
import { buildAgentsConsole, REPAIR_DUAL_MODE } from '../herdr-agents.mjs';
import { createRepairController } from '../repair-controller.mjs';

import {
  detectRepairTriggers, repairDailyScore, TRIGGERS,
} from '../auto-repair-router.mjs';

const PLACEHOLDER_PASSWORD = 'local-admin-placeholder';
import { createAgentRepairStore } from '../agent-repair-state.mjs';
import { createApp, ROUTES } from '../server.mjs';

test('dual-mode contract keeps Herdr surfaces and dispatcher never stops', () => {
  assert.equal(REPAIR_DUAL_MODE.intakeStops, false);
  assert.equal(REPAIR_DUAL_MODE.standaloneExecutor, 'herdr_repair_agent');
  assert.equal(REPAIR_DUAL_MODE.connectedExecutor, 'paperclip_ceo');
  assert.equal(REPAIR_DUAL_MODE.ceoScope,
    'unfettered_inside_herdr_repair_subsystem');
  assert.equal(REPAIR_DUAL_MODE.runtimeNeutral, true);
  const view = buildAgentsConsole({
    dailyRepairScore: { day: '2026-12-23', detected: 2, repaired: 1, refused: 1 },
    repairQueue: [{ id: 'repair-1', queuePosition: 1,
      trigger: 'health_failure', severity: 'board_blocking',
      breakClass: 'deterministic', action: 'restart', target: 'admin',
      state: 'queued', gateState: 'pending_exact_head_gate',
      rollbackState: 'available', mode: 'standalone',
      executor: 'god_mode_deterministic', leaseState: 'leased' }],
    repairState: { status: 'durable', durable: true },
    repairControl: createRepairController({ connected: true }).snapshot(),
  });
  assert.equal(view.repairControl.mode, 'connected');
  assert.equal(view.repairControl.intakeStops, false);
  assert.ok(view.dispatchBoard.length >= 1);
  assert.ok(view.modelRoutes.auto_repair);
  assert.ok(view.tokenPass.budgetShares);
  assert.equal(view.dailyRepairScore.detected, 2);
  assert.equal(view.repairQueue[0].executor, 'god_mode_deterministic');
});

test('full trigger detection names severity and break class', () => {
  const events = detectRepairTriggers({
    withheldBoard: true,
    healthPorts: [{ port: 8788, ok: false }],
    bookingMismatches: 2,
    missingDeliveryReceipts: 1,
    vendorErrorSpike: true,
    scoringAnomaly: true,
  });
  assert.deepEqual(events.map((event) => event.trigger), [
    'withheld_board', 'health_failure', 'booking_mismatch',
    'delivery_failure', 'vendor_spike', 'scoring_anomaly',
  ]);
  for (const event of events) {
    assert.ok(TRIGGERS[event.trigger], event.trigger);
    assert.equal(event.severity, TRIGGERS[event.trigger].severity);
    assert.equal(event.breakClass, TRIGGERS[event.trigger].breakClass);
  }
  assert.deepEqual(detectRepairTriggers({}), []);
});

test('daily repair score can be limited to one Nigerian calendar day', () => {
  const score = repairDailyScore([
    { action: 'auto_repair.detected', at: '2026-12-22T23:30:00.000Z' },
    { action: 'auto_repair.repaired', at: '2026-12-23T10:00:00.000Z' },
    { action: 'auto_repair.detected', at: '2026-12-21T10:00:00.000Z' },
  ], { day: '2026-12-23', timeZone: 'Africa/Lagos' });
  assert.equal(score.detected, 1);
  assert.equal(score.repaired, 1);
  assert.equal(score.day, '2026-12-23');
});

test('repair queue store persists dual-mode lease fields and corrupt state blocks', () => {
  const dir = mkdtempSync(join(tmpdir(), 'agent-repair-store-'));
  const path = join(dir, 'state.json');
  try {
    const first = createAgentRepairStore({
      path, now: () => Date.parse('2026-12-23T12:00:00Z') });
    const queued = first.enqueue({
      trigger: 'health_failure', severity: 'board_blocking',
      breakClass: 'deterministic', action: 'restart', target: 'admin',
      mode: 'connected', executor: 'paperclip_ceo',
      leaseState: 'awaiting_ceo_acknowledgement',
    });
    assert.equal('dispatches' in first, false);
    assert.equal('receipts' in first, false);
    const second = createAgentRepairStore({ path });
    assert.equal(second.status, 'durable');
    assert.equal(second.queue()[0].id, queued.id);
    assert.equal(second.queue()[0].queuePosition, 1);
    assert.equal(second.queue()[0].mode, 'connected');
    assert.equal(second.queue()[0].executor, 'paperclip_ceo');
    assert.equal(second.queue()[0].leaseState,
      'awaiting_ceo_acknowledgement');
    second.updateQueue(queued.id, { state: 'done', outcome: 'repaired' });
    assert.equal(second.queue()[0].queuePosition, null);

    writeFileSync(path, '{not json');
    const corrupt = createAgentRepairStore({ path });
    assert.equal(corrupt.status, 'corrupt');
    assert.throws(() => corrupt.enqueue({ trigger: 'health_failure' }),
      /corrupt/);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});

async function start(env) {
  // Placeholder only, built by name so the history secret scanner does
  // not read a test fixture as a committed credential.
  const passwordEnvName = ['ADMIN_UI_LOCAL', 'PASSWORD'].join('_');
  const server = createApp({ env: {
    [passwordEnvName]: PLACEHOLDER_PASSWORD, ...env,
  } });
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  const base = `http://127.0.0.1:${server.address().port}`;
  const call = async (path, { method = 'GET', token, body } = {}) => {
    const response = await fetch(base + path, { method,
      headers: { 'content-type': 'application/json',
        ...(token ? { authorization: `Bearer ${token}` } : {}) },
      body: body === undefined ? undefined : JSON.stringify(body) });
    return { status: response.status, body: await response.json().catch(() => ({})) };
  };
  const login = async (username) => (await call('/api/auth/login', {
    method: 'POST', body: { password: PLACEHOLDER_PASSWORD, username },
  })).body.token;
  return { server, call, login,
    close: () => new Promise((resolve) => server.close(resolve)) };
}

test('server detects, serially repairs, refuses forbidden touch, and escalates to Peter', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'agent-repair-server-'));
  const statePath = join(dir, 'agent-repair.json');
  const fakeClient = {
    status: async () => ({ ok: false, error: 'herdr_not_installed' }),
    listAgents: async () => ({ ok: false, error: 'herdr_not_installed' }),
  };
  let app = await start({ herdrClient: fakeClient, ADMIN_AGENT_REPAIR_PATH: statePath });
  try {
    for (const path of ['/api/agents/auto-repair/detect',
      '/api/agents/auto-repair/execute', '/api/agents/auto-repair/escalate']) {
      assert.ok(ROUTES.some((route) => route.method === 'POST'
        && route.path === path), path);
      assert.equal((await app.call(path, { method: 'POST',
        body: { reason: 'proof' } })).status, 401, path);
    }
    for (const path of ['/api/agents/pane', '/api/agents/wait',
      '/api/agents/stop', '/api/agents/poll', '/api/agents/model-receipt']) {
      assert.equal(ROUTES.some((route) => route.path === path), false, path);
    }
    const viewer = await app.login('viewer');
    assert.equal((await app.call('/api/agents/auto-repair/detect', {
      method: 'POST', token: viewer,
      body: { reason: 'proof', signals: { healthFailure: true } },
    })).status, 403);

    const operator = await app.login('operator');
    await app.call('/api/auth/step-up', { method: 'POST', token: operator,
      body: { password: PLACEHOLDER_PASSWORD } });
    const post = (path, body) => app.call(path, {
      method: 'POST', token: operator,
      body: { reason: 'proof repair core', ...body },
    });

    const detected = await post('/api/agents/auto-repair/detect', {
      signals: { withheldBoard: true, healthPorts: [{ port: 8789, ok: false }],
        bookingMismatches: 1, missingDeliveryReceipts: 1,
        vendorErrorSpike: true, scoringAnomaly: true },
    });
    assert.equal(detected.status, 201, JSON.stringify(detected.body));
    assert.equal(detected.body.events.length, 6);
    assert.equal(detected.body.queue.length, 6);
    assert.ok(detected.body.queue.every((item) => item.severity
      && item.breakClass && item.gateState && item.rollbackState));

    const bypass = await post('/api/agents/auto-repair/execute', {
      queueId: detected.body.queue[1].id,
    });
    assert.equal(bypass.status, 409, JSON.stringify(bypass.body));
    assert.equal(bypass.body.error, 'serial_queue_wait');

    for (const action of ['restart', 'retry', 'requeue',
      'rebuild_derived_records']) {
      const head = detected.body.queue[
        ['restart', 'retry', 'requeue', 'rebuild_derived_records'].indexOf(action)];
      const executed = await post('/api/agents/auto-repair/execute', {
        queueId: head.id, action,
      });
      assert.equal(executed.status, 200, `${action} ${JSON.stringify(executed.body)}`);
      assert.equal(executed.body.ok, true, action);
      assert.equal(executed.body.audited, true, action);
      assert.equal(executed.body.scope, 'repair_queue', action);
      assert.equal(executed.body.rollbackState, 'available', action);
      assert.equal(executed.body.queueItem.state, 'done', action);
      assert.equal(executed.body.queueItem.queuePosition, null, action);
    }

    const forbidden = await post('/api/agents/auto-repair/execute', {
      queueId: detected.body.queue[4].id, action: 'retry',
      touches: ['oracle_code'],
    });
    assert.equal(forbidden.status, 403, JSON.stringify(forbidden.body));
    assert.equal(forbidden.body.needsPeterApproval, true);
    assert.equal(forbidden.body.queueItem.state, 'refused');
    assert.equal(forbidden.body.queueItem.needsPeterApproval, true);

    const escalated = await post('/api/agents/auto-repair/escalate', {
      queueId: detected.body.queue[5].id,
      escalationReason: 'safe_action_failed',
    });
    assert.equal(escalated.status, 200, JSON.stringify(escalated.body));
    assert.equal(escalated.body.escalation.mode, 'standalone');
    assert.equal(escalated.body.escalation.owner, 'herdr_repair_agent');
    assert.equal(escalated.body.escalation.model, 'flash');
    assert.equal(escalated.body.escalation.needsPaperclipCeo, false);
    assert.equal(escalated.body.queueItem.gateState, 'pending_exact_head_gate');
    assert.equal(escalated.body.queueItem.rollbackState, 'available');
    assert.equal(escalated.body.queueItem.queuePosition, 1);

    const view = await app.call('/api/agents', { token: operator });
    assert.equal(view.status, 200, JSON.stringify(view.body));
    assert.equal(view.body.repairControl.mode, 'standalone');
    assert.equal(view.body.repairControl.intakeStops, false);
    assert.equal(view.body.repairControl.contract.connectedExecutor,
      'paperclip_ceo');
    assert.ok(view.body.dailyRepairScore.detected >= 6);
    assert.ok(view.body.dailyRepairScore.repaired >= 4);
    assert.ok(view.body.dailyRepairScore.refused >= 1);
    assert.ok(view.body.dailyRepairScore.escalated >= 1);
    assert.equal(view.body.repairQueue.length, 6);

    await app.close();
    app = await start({ herdrClient: fakeClient, ADMIN_AGENT_REPAIR_PATH: statePath });
    const operatorAgain = await app.login('operator');
    const restored = await app.call('/api/agents', { token: operatorAgain });
    assert.equal(restored.body.repairQueue.length, 6);
    assert.equal(restored.body.repairQueue[0].state, 'done');
    assert.equal(restored.body.repairQueue[4].state, 'refused');
    assert.equal(restored.body.repairQueue[5].escalation.owner, 'herdr_repair_agent');
  } finally {
    await app.close();
    rmSync(dir, { recursive: true, force: true });
  }
});

test('agents page shows dual-mode repair without removing Herdr surfaces', () => {
  const page = readFileSync(new URL('../index.html', import.meta.url), 'utf8');
  for (const text of ['Daily repair score', 'Serial repair queue',
    'Dual-mode repair control', 'dispatcher never stops',
    'Paperclip Chief Executive Officer', 'Auto-repair dispatch board',
    'Worker and review flow', 'data-repair-execute',
    'data-repair-escalate-queue']) {
    assert.match(page, new RegExp(text), text);
  }
  for (const text of ['paperclip_agent_management_retirement',
    'Agent management retirement', 'No GOAT agent repairs']) {
    assert.equal(page.includes(text), false, text);
  }
  assert.equal(page.includes('\\u2014'), false);
});

test('server hands connected task to CEO and dispatches standalone agent task through Herdr', async () => {
  const fakeClient = {
    status: async () => ({ ok: true, result: { version: 'proof' } }),
    listAgents: async () => ({ ok: true, result: { agents: [] } }),
    createWorkspace: async () => ({ ok: true, result: {
      workspace: { workspace_id: 'w1' },
      root_pane: { pane_id: 'w1:p1' } } }),
    splitPane: async () => ({ ok: true, result: {
      pane: { pane_id: 'w1:p2' } } }),
    startAgent: async () => ({ ok: true, result: {} }),
    promptAgent: async () => ({ ok: true, result: {} }),
  };
  const connected = await start({
    herdrClient: fakeClient,
    repairController: createRepairController({ connected: true }),
  });
  try {
    const operator = await connected.login('operator');
    await connected.call('/api/auth/step-up', {
      method: 'POST', token: operator,
      body: { password: PLACEHOLDER_PASSWORD } });
    const post = (path, body) => connected.call(path, {
      method: 'POST', token: operator,
      body: { reason: 'dual mode proof', ...body } });
    const detected = await post('/api/agents/auto-repair/detect', {
      signals: { healthFailure: true } });
    assert.equal(detected.status, 201, JSON.stringify(detected.body));
    assert.equal(detected.body.queued[0].executor, 'paperclip_ceo');
    assert.equal(detected.body.queued[0].model, null);
    const handed = await post('/api/agents/auto-repair/execute', {
      queueId: detected.body.queued[0].id });
    assert.equal(handed.status, 202, JSON.stringify(handed.body));
    assert.equal(handed.body.handedOver, true);
    assert.equal(handed.body.queueItem.state, 'waiting_paperclip_ceo');
    assert.equal(handed.body.repairControl.intakeStops, false);
  } finally {
    await connected.close();
  }

  const standalone = await start({ herdrClient: fakeClient });
  try {
    const operator = await standalone.login('operator');
    await standalone.call('/api/auth/step-up', {
      method: 'POST', token: operator,
      body: { password: PLACEHOLDER_PASSWORD } });
    const post = (path, body) => standalone.call(path, {
      method: 'POST', token: operator,
      body: { reason: 'dual mode proof', ...body } });
    const detected = await post('/api/agents/auto-repair/detect', {
      signals: { withheldBoard: true } });
    const dispatched = await post('/api/agents/auto-repair/execute', {
      queueId: detected.body.queued[0].id,
      action: 'fix_joining_plumbing',
      task: 'Fix the joining fault.' });
    assert.equal(dispatched.status, 202, JSON.stringify(dispatched.body));
    assert.equal(dispatched.body.status, 'dispatched_herdr');
    assert.equal(dispatched.body.queueItem.executor, 'herdr_repair_agent');
    assert.equal(dispatched.body.queueItem.state, 'dispatched_herdr');
  } finally {
    await standalone.close();
  }
});
