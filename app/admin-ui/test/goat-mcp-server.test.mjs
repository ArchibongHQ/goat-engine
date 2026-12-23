// Contract proof for the real Model Context Protocol server surface and
// the fake Paperclip simulator. The fake is proof only. It is never real
// Paperclip, opens no socket, holds no credential, and provisions nothing.
import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createMemoryAuditStore } from '../audit-store.mjs';
import {
  createIncidentDispatcher, createIncidentQueueStore,
} from '../incident-auto-caller.mjs';
import { createRepairController } from '../repair-controller.mjs';
import {
  createFakePaperclip, createGoatMcpServer,
} from '../goat-mcp-server.mjs';
import { createApp } from '../server.mjs';

const T0 = Date.parse('2026-12-23T17:00:00Z');
const ceo = { authenticated: true, agentId: 'fake-ceo-1', taskId: 'fake-task-1',
  role: 'ceo', scopes: [] };
const approval = { approvalId: 'fake-approval-1', approvedByRole: 'ceo' };

function harness({ mode = 'standalone', handover = null, notify = null,
  store = createIncidentQueueStore({}), herdrClient = null } = {}) {
  let clock = T0;
  const auditStore = createMemoryAuditStore();
  const notes = [];
  const dispatcher = createIncidentDispatcher({
    store, auditStore, herdrClient,
    paperclipHandover: handover, mode,
    notify: notify || (async (note) => { notes.push(note); }),
    now: () => clock,
  });
  const repairController = createRepairController({
    now: () => clock, auditStore, connected: mode === 'paperclip_connected',
  });
  const mcp = createGoatMcpServer({
    dispatcher, repairController, auditStore, herdrClient,
    now: () => clock,
    notify: async (note) => { notes.push(note); },
  });
  return { auditStore, dispatcher, repairController, mcp, notes,
    advance: (ms) => { clock += ms; }, now: () => clock };
}

const rpc = (method, params = {}, id = 1) => ({ jsonrpc: '2.0', id, method, params });
const callTool = (mcp, name, args, principal = ceo) => mcp.handle(
  rpc('tools/call', { name, arguments: args, _meta: { approval } }), principal);
const toolResult = (response) => (response.result.structuredContent.ok
  ? response.result.structuredContent.result
  : response.result.structuredContent);

test('protocol surface lists tools, resources and prompts for the Chief Executive Officer', async () => {
  const { mcp, auditStore } = harness();
  const init = await mcp.handle(rpc('initialize',
    { protocolVersion: '2025-06-18', capabilities: {},
      clientInfo: { name: 'fake-paperclip', version: '0.0.0' } }), ceo);
  assert.equal(init.result.protocolVersion, '2025-06-18');
  assert.equal(init.result.serverInfo.name, 'goat-repair-mcp');
  assert.ok(init.result.capabilities.tools);
  assert.ok(init.result.capabilities.resources);
  assert.ok(init.result.capabilities.prompts);

  const tools = await mcp.handle(rpc('tools/list'), ceo);
  const names = tools.result.tools.map((tool) => tool.name);
  for (const name of ['repair.queue.read', 'repair.assign',
    'repair.dispatch_worker_reviewer', 'repair.prompt', 'repair.pause',
    'repair.resume', 'repair.stop', 'repair.escalate', 'repair.retry',
    'repair.requeue', 'repair.tests_proof.run', 'repair.outcome.record',
    'repair.heartbeat', 'repair.handover.acknowledge',
    'changes.request_ship_deploy']) {
    assert.ok(names.includes(name), name);
  }
  for (const forbidden of ['shell.run', 'database.query', 'docker.control',
    'command.run', 'credentials.read', 'money.move', 'rules.change']) {
    assert.equal(names.includes(forbidden), false, forbidden);
  }
  const assign = tools.result.tools.find((tool) => tool.name === 'repair.assign');
  assert.equal(assign.inputSchema.type, 'object');
  assert.equal(assign.inputSchema.additionalProperties, false);

  const resources = await mcp.handle(rpc('resources/list'), ceo);
  const uris = resources.result.resources.map((resource) => resource.uri);
  for (const name of ['repair_queue', 'herdr_workspaces', 'herdr_panes',
    'herdr_sessions', 'worker_reviewer_activity', 'repair_attempts',
    'escalation_state', 'proof_records', 'evaluations', 'model_routes',
    'receipts', 'repair_audit_slice']) {
    assert.ok(uris.includes(`goat://repair/${name}`), name);
  }
  const read = await mcp.handle(rpc('resources/read',
    { uri: 'goat://repair/repair_queue' }), ceo);
  assert.equal(read.result.contents[0].mimeType, 'application/json');
  assert.deepEqual(JSON.parse(read.result.contents[0].text).queue, []);

  const prompts = await mcp.handle(rpc('prompts/list'), ceo);
  assert.deepEqual(prompts.result.prompts.map((prompt) => prompt.name).sort(),
    ['reviewer', 'simplicity_follow_up', 'worker']);
  const worker = await mcp.handle(rpc('prompts/get',
    { name: 'worker', arguments: { task: 'Fix the named gate.' } }), ceo);
  assert.match(worker.result.messages[0].content.text, /Fix the named gate/);
  assert.match(worker.result.messages[0].content.text, /as simple as it can be/);

  const audited = auditStore.entries()
    .filter((entry) => entry.action.startsWith('goat_mcp.'));
  assert.ok(audited.length >= 6, 'every protocol call audits');
});

test('anonymous and wrong identity calls are refused and audited', async () => {
  const { mcp, auditStore, dispatcher } = harness();
  await dispatcher.raise({ trigger: 'gate_failure', target: 'board-gate',
    task: 'Fix the gate.', touches: [] });
  const anon = await mcp.handle(rpc('tools/list'), null);
  assert.equal(anon.error.code, -32001);
  const anonCall = await callTool(mcp, 'repair.queue.read', {}, null);
  assert.equal(anonCall.error.code, -32001);
  const worker = { authenticated: true, agentId: 'worker-1',
    taskId: 'task-1', role: 'worker', scopes: ['goat:read:repair_queue'] };
  const refused = await callTool(mcp, 'repair.assign',
    { incidentId: 'incident-1', touches: [] }, worker);
  assert.equal(refused.result.isError, true);
  assert.equal(toolResult(refused).error, 'goat_mcp_scope_refused');
  const shell = await callTool(mcp, 'shell.run', {});
  assert.equal(toolResult(shell).error, 'goat_mcp_tool_forbidden');
  const actions = auditStore.entries().map((entry) => entry.action);
  assert.ok(actions.filter((action) => action.startsWith('goat_mcp.')).length >= 4);
});

test('boundary refusal happens inside the tools, not only at dispatch', async () => {
  const { mcp, dispatcher } = harness();
  const raised = await dispatcher.raise({ trigger: 'gate_failure',
    target: 'board-gate', task: 'Fix the gate.', touches: [] });
  const id = raised.item.id;
  for (const touch of ['oracle_code', 'arbiter_behaviour', 'under_gg_no_ban',
    'slip_fences', 'free_trial_value', 'headline_odds_bands',
    'money_movement', 'credentials', 'standing_rule',
    'subscriber_identity', 'legal_commitment']) {
    const refused = await callTool(mcp, 'repair.assign',
      { incidentId: id, touches: [touch] });
    assert.equal(refused.result.isError, true, touch);
    assert.equal(toolResult(refused).error, 'goat_mcp_forbidden_touch', touch);
  }
  const rawShell = await callTool(mcp, 'repair.prompt',
    { incidentId: id, planSummary: 'run it', command: 'rm -rf /' });
  assert.equal(toolResult(rawShell).error, 'goat_mcp_forbidden_argument');
  assert.equal(dispatcher.queue()[0].state, 'queued');
});

test('fake Paperclip connects, acknowledges handover once, and assigns back through tools', async () => {
  let fake;
  const { mcp, dispatcher, auditStore } = harness({
    mode: 'paperclip_connected',
    handover: (task) => fake.receiveTask(task),
  });
  fake = createFakePaperclip({ server: mcp });
  assert.equal(fake.isFake, true);
  const connected = await fake.connect();
  assert.equal(connected.ok, true);
  assert.equal(dispatcher.mode(), 'paperclip_connected');

  await dispatcher.raise({ trigger: 'withheld_board', target: 'board-2026-12-23',
    task: 'Fix the withheld board gate.', touches: [] });
  const dispatch = await dispatcher.dispatchQueued();
  assert.equal(dispatch.dispatched.state, 'acknowledged');
  assert.equal(dispatch.dispatched.lease.holder, 'paperclip-ceo');
  assert.equal(fake.executions, 1);

  // Duplicate delivery of the same task and lease executes nothing twice.
  const duplicate = await fake.receiveTask({
    id: dispatch.dispatched.id, leaseId: dispatch.dispatched.lease.id,
    trigger: 'withheld_board', target: 'board-2026-12-23',
    task: 'Fix the withheld board gate.', touches: [] });
  assert.equal(duplicate.ok, true);
  assert.equal(duplicate.duplicate, true);
  assert.equal(fake.executions, 1);

  const assigned = await fake.assignBack(dispatch.dispatched.id,
    { assigneeAgentId: 'fake-worker-1' });
  assert.equal(assigned.ok, true);
  assert.equal(dispatcher.queue()[0].executor, 'paperclip_ceo');

  const queue = await fake.callTool('repair.queue.read', {});
  assert.equal(queue.ok, true);
  assert.equal(queue.result.queue.length, 1);
  assert.equal(JSON.stringify(queue.result).includes('fake-approval'), false);
  const actions = auditStore.entries().map((entry) => entry.action);
  assert.ok(actions.includes('incident.handover_acknowledged'));
  assert.ok(actions.includes('goat_mcp.repair.assign'));
});

test('heartbeat loss escalates board blocking work at two minutes and fails back at five', async () => {
  let fake;
  const notes = [];
  const { mcp, dispatcher, advance, auditStore } = harness({
    mode: 'paperclip_connected',
    handover: (task) => fake.receiveTask(task),
    notify: async (note) => { notes.push(note); },
  });
  fake = createFakePaperclip({ server: mcp });
  await fake.connect();
  await fake.heartbeat();
  // Acknowledged in-flight work reads unknown after failback.
  await dispatcher.raise({ trigger: 'withheld_board', target: 'board-a',
    task: 'Fix board A.', touches: [] });
  await dispatcher.dispatchQueued();
  assert.equal(dispatcher.queue()[0].state, 'acknowledged');
  // New board blocking work queues behind it and never gets acknowledged.
  await dispatcher.raise({ trigger: 'preflight_failure',
    target: 'board-preflight', task: 'Fix preflight.', touches: [] });

  fake.disconnect();
  advance(2 * 60000);
  const escalated = await dispatcher.tick();
  assert.equal(escalated.escalated.length, 1);
  assert.equal(dispatcher.mode(), 'paperclip_connected');
  assert.ok(notes.some((note) => note.kind === 'paperclip_failback_escalation'
    && note.channel === 'slack'));

  advance(3 * 60000);
  const failedBack = await dispatcher.tick();
  assert.equal(failedBack.failedBack, true);
  assert.equal(dispatcher.mode(), 'standalone');
  const queue = dispatcher.queue();
  assert.equal(queue[0].state, 'unknown',
    'acknowledged work is not yanked back mid-flight');
  assert.notEqual(queue[1].lease?.holder, 'paperclip-ceo');
  const actions = auditStore.entries().map((entry) => entry.action);
  assert.ok(actions.includes('incident.failback_escalated'));
  assert.ok(actions.includes('incident.failback_unknown'));

  // Reconnection resumes handover for new work. Dispatcher never stopped.
  await fake.connect();
  assert.equal(dispatcher.mode(), 'paperclip_connected');
});

test('standalone stays default and Peter can force either mode', async () => {
  const { mcp, dispatcher, auditStore } = harness();
  assert.equal(dispatcher.mode(), 'standalone');
  const ceoForce = await callTool(mcp, 'repair.mode.force',
    { mode: 'connected' });
  assert.equal(ceoForce.result.isError, true,
    'the Chief Executive Officer cannot force the mode');
  const peter = { authenticated: true, agentId: 'peter', taskId: 'force-1',
    role: 'peter', scopes: ['goat:action:repair_mode_force'] };
  const forced = await mcp.handle(rpc('tools/call',
    { name: 'repair.mode.force', arguments: { mode: 'connected' },
      _meta: { approval: { approvalId: 'peter-1', approvedByRole: 'peter' } } }),
  peter);
  assert.equal(toolResult(forced).mode, 'paperclip_connected');
  const back = await mcp.handle(rpc('tools/call',
    { name: 'repair.mode.force', arguments: { mode: 'standalone' },
      _meta: { approval: { approvalId: 'peter-2', approvedByRole: 'peter' } } }),
  peter);
  assert.equal(toolResult(back).mode, 'standalone');
  assert.ok(auditStore.entries()
    .some((entry) => entry.action === 'incident.mode_forced'));
});

test('restart recovery never double dispatches acknowledged or unacknowledged work', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'goat-mcp-queue-'));
  const path = join(dir, 'incident-queue.json');
  try {
    let fake;
    const first = harness({ mode: 'paperclip_connected',
      store: createIncidentQueueStore({ path }),
      handover: (task) => fake.receiveTask(task) });
    fake = createFakePaperclip({ server: first.mcp });
    await fake.connect();
    await first.dispatcher.raise({ trigger: 'withheld_board',
      target: 'board-a', task: 'Fix board A.', touches: [] });
    await first.dispatcher.dispatchQueued();
    assert.equal(first.dispatcher.queue()[0].state, 'acknowledged');
    assert.equal(fake.executions, 1);

    // Process restart: fresh dispatcher over the same durable queue.
    const second = harness({ mode: 'standalone',
      store: createIncidentQueueStore({ path }) });
    const recovered = await second.dispatcher.recover();
    assert.deepEqual(recovered.unknown, ['incident-1']);
    assert.equal(second.dispatcher.queue()[0].state, 'unknown');
    assert.equal(fake.executions, 1, 'acknowledged work did not run twice');
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});

test('repair tools pause, resume, retry, escalate, record outcome and name missing proof honestly', async () => {
  const { mcp, dispatcher } = harness();
  const raised = await dispatcher.raise({ trigger: 'vendor_error_spike',
    target: 'vendor', task: 'Restore the vendor route.', touches: [] });
  const id = raised.item.id;
  assert.equal(toolResult(await callTool(mcp, 'repair.pause',
    { incidentId: id })).state, 'paused');
  assert.equal(toolResult(await callTool(mcp, 'repair.resume',
    { incidentId: id })).state, 'queued');
  const proof = toolResult(await callTool(mcp, 'repair.tests_proof.run',
    { incidentId: id, suiteName: 'admin_affected' }));
  assert.equal(proof.status, 'not_configured',
    'missing test runner is named, never a fake pass');
  const escalated = toolResult(await callTool(mcp, 'repair.escalate',
    { incidentId: id, touches: [] }));
  assert.equal(escalated.needsPeterApproval, true);
  const outcome = toolResult(await callTool(mcp, 'repair.outcome.record',
    { incidentId: id, outcome: 'done', planSummary: 'Vendor route restored.' }));
  assert.equal(outcome.state, 'done');
  const auditSlice = toolResult(await callTool(mcp, 'repair.audit_slice.read',
    { incidentId: id }));
  assert.ok(auditSlice.entries.length >= 4);
  assert.equal(JSON.stringify(auditSlice).includes('approvalId'), false);
});

test('live admin route refuses anonymous Model Context Protocol calls', async () => {
  const passwordEnvName = ['ADMIN_UI_LOCAL', 'PASSWORD'].join('_');
  const server = createApp({ env: {
    [passwordEnvName]: 'placeholder-password-for-tests-only',
    ADMIN_INCIDENT_SWEEP_MS: '0',
  } });
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  try {
    const base = `http://127.0.0.1:${server.address().port}`;
    const response = await fetch(`${base}/api/mcp`, { method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify(rpc('tools/list')) });
    assert.equal(response.status, 401);
    const body = await response.json();
    assert.equal(body.error.code, -32001);
    const health = await (await fetch(`${base}/health`)).json();
    assert.equal(health.ok, true);
    assert.equal(health.mcp.fakePaperclip, false);
    assert.equal(health.mcp.mode, 'standalone');
  } finally {
    await new Promise((resolve) => server.close(resolve));
  }
});

test('in-flight work cannot be paused, retried, requeued, or dispatched twice through tools', async () => {
  const herdrCalls = [];
  const herdrClient = {
    createWorkspace: async () => ({ ok: true, result: {
      workspace: { workspace_id: 'w1' }, root_pane: { pane_id: 'w1:p1' } } }),
    splitPane: async () => ({ ok: true, result: { pane: { pane_id: 'w1:p2' } } }),
    startAgent: async (args) => { herdrCalls.push(['start', args.name]);
      return { ok: true, result: {} }; },
    promptAgent: async (args) => { herdrCalls.push(['prompt', args.target]);
      return { ok: true, result: {} }; },
    listWorkspaces: async () => ({ ok: true, result: [] }),
    listAgents: async () => ({ ok: true, result: [] }),
  };
  const { mcp, dispatcher } = harness({ herdrClient });
  const raised = await dispatcher.raise({ trigger: 'gate_failure',
    target: 'board-gate', task: 'Fix the gate.', touches: [] });
  const id = raised.item.id;
  const first = toolResult(await callTool(mcp,
    'repair.dispatch_worker_reviewer', { incidentId: id, touches: [] }));
  assert.equal(first.dispatched, true);
  const startsAfterFirst = herdrCalls.filter(([kind]) => kind === 'start').length;
  const second = toolResult(await callTool(mcp,
    'repair.dispatch_worker_reviewer', { incidentId: id, touches: [] }));
  assert.equal(second.dispatched, false);
  assert.equal(second.error, 'worker_reviewer_already_dispatched');
  assert.equal(herdrCalls.filter(([kind]) => kind === 'start').length,
    startsAfterFirst, 'no second worker or reviewer started');
  for (const tool of ['repair.pause', 'repair.retry', 'repair.requeue']) {
    const refused = await callTool(mcp, tool,
      { incidentId: id, touches: [] });
    assert.equal(refused.result.isError, true, tool);
  }
  assert.equal(dispatcher.queue()[0].state, 'dispatched');
});
