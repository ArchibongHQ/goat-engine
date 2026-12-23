import assert from 'node:assert/strict';
import test from 'node:test';
import {
  createGoatMcpGateway,
  GOAT_MCP_FORBIDDEN_TOOLS,
  GOAT_MCP_TOOLS,
  PAPERCLIP_GOAT_DEPLOYMENT_CONTRACT,
  PAPERCLIP_READ_ROUTINES,
} from '../goat-mcp-policy.mjs';

const principal = (role, scopes) => ({
  authenticated: true,
  role,
  scopes,
  agentId: `${role}-agent`,
  taskId: 'task-1',
});
const ceo = principal('ceo', GOAT_MCP_TOOLS.map((item) => item.scope));

test('deployment contract isolates stacks and keeps Paperclip private', () => {
  const contract = PAPERCLIP_GOAT_DEPLOYMENT_CONTRACT;
  assert.equal(contract.hosting, 'one_vps_isolated_docker_stacks');
  assert.deepEqual(contract.sharedPrivateNetworkMembers,
    ['god_mode_server', 'paperclip_server']);
  assert.equal(contract.clientStacksOnSharedNetwork, false);
  assert.equal(contract.crossStackDatabaseAccess, false);
  assert.equal(contract.paperclipUi, 'private_only');
  assert.equal(contract.goatMcpReachability,
    'paperclip_stack_only_never_public');
  assert.equal(contract.directiveAssignee, 'paperclip_ceo_only');
  assert.equal(contract.taskCreationDefault, 'off');
  assert.equal(contract.writePolicyDefault, 'ask_first');
  assert.equal(contract.destructivePolicyDefault, 'off');
  assert.equal(contract.shipDeployAuthority, 'peter_decision_pending');
  for (const separate of ['networks', 'volumes', 'databases',
    'environment', 'secrets', 'resource_limits', 'domains']) {
    assert.ok(contract.separate.includes(separate), separate);
  }
});

test('tool surface is narrow, named, and policy defaults are safe', () => {
  const gateway = createGoatMcpGateway();
  const tools = gateway.listTools();
  for (const item of tools) {
    if (item.kind === 'read') assert.equal(item.paperclipPolicy, 'allowed');
    if (item.kind === 'action') {
      assert.equal(item.paperclipPolicy, 'ask_first', item.name);
    }
    if (item.kind === 'destructive') {
      assert.equal(item.paperclipPolicy, 'off', item.name);
    }
    assert.equal(GOAT_MCP_FORBIDDEN_TOOLS.includes(item.name), false);
  }
  assert.equal(tools.some((item) => /shell|database|docker|command|credential|money|rules/.test(item.name)), false);

  const loosened = createGoatMcpGateway({
    policyOverrides: {
      'incidents.acknowledge': 'allowed',
      'changes.request_ship_deploy': 'allowed',
      'operations.stages.read': 'off',
    },
  }).listTools();
  assert.equal(loosened.find((item) => item.name === 'incidents.acknowledge')
    .paperclipPolicy, 'ask_first');
  assert.equal(loosened.find(
    (item) => item.name === 'changes.request_ship_deploy')
    .paperclipPolicy, 'off');
  assert.equal(loosened.find((item) => item.name === 'operations.stages.read')
    .paperclipPolicy, 'off');
});

test('server authentication, role, and scope are all required', async () => {
  let calls = 0;
  const audit = [];
  const gateway = createGoatMcpGateway({
    handlers: { 'operations.stages.read': async () => { calls += 1; return { stages: [] }; } },
    auditStore: { append: (entry) => audit.push(entry) },
  });
  const anonymous = await gateway.call({
    principal: { role: 'ceo', scopes: ['goat:read:operations'],
      agentId: 'ceo-agent', taskId: 'task-1' },
    tool: 'operations.stages.read',
  });
  assert.equal(anonymous.error, 'goat_mcp_authentication_required');

  const wrongScope = await gateway.call({
    principal: principal('worker', []),
    tool: 'operations.stages.read',
  });
  assert.equal(wrongScope.error, 'goat_mcp_scope_refused');

  const support = await gateway.call({
    principal: principal('support', ['goat:read:operations']),
    tool: 'operations.stages.read',
  });
  assert.equal(support.error, 'goat_mcp_scope_refused');
  assert.equal(calls, 0);
  assert.equal(audit.length, 3);
  assert.ok(audit.every((entry) => entry.detail.outcome === 'refused'));
});

test('read handler result is sanitised and audited', async () => {
  const audit = [];
  const gateway = createGoatMcpGateway({
    handlers: {
      'incidents.read': async () => ({
        incidentId: 'incident-1', state: 'open',
        subscriberEmail: 'person@example.com', code: 'ABC123',
      }),
    },
    auditStore: { append: (entry) => audit.push(entry) },
  });
  const result = await gateway.call({
    principal: ceo, tool: 'incidents.read',
    args: { incidentId: 'incident-1' },
  });
  assert.equal(result.ok, true);
  assert.deepEqual(result.result,
    { incidentId: 'incident-1', state: 'open' });
  assert.equal(audit.length, 1);
  assert.equal(audit[0].action, 'goat_mcp.incidents.read');
  assert.equal(audit[0].detail.taskId, 'task-1');
  assert.equal(JSON.stringify(audit).includes('person@example.com'), false);
});

test('writes need approval and forbidden arguments never reach handlers', async () => {
  let calls = 0;
  const gateway = createGoatMcpGateway({
    handlers: {
      'incidents.record_repair_plan': async () => { calls += 1; return { recorded: true }; },
      'changes.request': async () => { calls += 1; return { requested: true }; },
      'jobs.request_rerun': async () => { calls += 1; return { requested: true }; },
    },
  });
  const noApproval = await gateway.call({
    principal: ceo, tool: 'incidents.record_repair_plan',
    args: { incidentId: 'incident-1', planSummary: 'Fix the join.',
      touches: ['joining_plumbing_code'] },
  });
  assert.equal(noApproval.error, 'goat_mcp_approval_required');

  const approved = await gateway.call({
    principal: ceo, tool: 'incidents.record_repair_plan',
    args: { incidentId: 'incident-1', planSummary: 'Fix the join.',
      touches: ['joining_plumbing_code'] },
    approval: { approvalId: 'approval-1', approvedByRole: 'ceo' },
  });
  assert.equal(approved.ok, true);
  assert.equal(calls, 1);

  for (const args of [
    { area: 'admin_ui', command: 'rm -rf /' },
    { area: '../../etc' },
    { area: 'admin_ui', touches: ['oracle_code'] },
    { area: 'admin_ui', credential: 'secret' },
    { area: 'admin_ui', amount: 10 },
  ]) {
    const refused = await gateway.call({
      principal: ceo, tool: 'changes.request', args,
      approval: { approvalId: 'approval-2', approvedByRole: 'peter' },
    });
    assert.equal(refused.ok, false, JSON.stringify(args));
  }
  const arbitraryJob = await gateway.call({
    principal: ceo, tool: 'jobs.request_rerun',
    args: { jobName: 'anything_i_want' },
    approval: { approvalId: 'approval-3', approvedByRole: 'ceo' },
  });
  assert.equal(arbitraryJob.error, 'goat_mcp_named_job_required');
  assert.equal(calls, 1);
});

test('ship and deploy stays off while Peter authority is unanswered', async () => {
  let calls = 0;
  const gateway = createGoatMcpGateway({
    handlers: {
      'changes.request_ship_deploy': async () => { calls += 1; return {}; },
    },
    policyOverrides: { 'changes.request_ship_deploy': 'allowed' },
  });
  const result = await gateway.call({
    principal: ceo, tool: 'changes.request_ship_deploy',
    args: { changeRef: 'change-1' },
    approval: { approvalId: 'approval-1', approvedByRole: 'ceo' },
  });
  assert.equal(result.ok, false);
  assert.equal(result.error, 'goat_mcp_policy_off');
  assert.equal(result.needsPeterApproval, true);
  assert.equal(result.authority, 'peter_decision_pending');
  assert.equal(calls, 0);
});

test('missing handlers default off and raw tools refuse by name', async () => {
  const gateway = createGoatMcpGateway();
  const missing = await gateway.call({
    principal: ceo, tool: 'operations.stages.read',
  });
  assert.equal(missing.error, 'goat_mcp_handler_not_configured');
  for (const name of GOAT_MCP_FORBIDDEN_TOOLS) {
    const refused = await gateway.call({ principal: ceo, tool: name });
    assert.equal(refused.error, 'goat_mcp_tool_forbidden', name);
  }
});

test('routines are read only, report anomalies to the CEO, and duplicate nothing', () => {
  const readTools = new Set(GOAT_MCP_TOOLS
    .filter((item) => item.kind === 'read').map((item) => item.name));
  assert.ok(PAPERCLIP_READ_ROUTINES.length > 0);
  for (const routine of PAPERCLIP_READ_ROUTINES) {
    assert.equal(routine.anomalyRoute, 'paperclip_ceo');
    assert.equal(routine.duplicatesProductionSchedule, false);
    assert.ok(routine.tools.every((name) => readTools.has(name)),
      routine.name);
  }
});
