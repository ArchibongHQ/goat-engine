// Real Model Context Protocol server surface for the Herdr and repair
// subsystem, built against a fake Paperclip under Peter approval of
// 23 December 2026. The fake is proof only. It is never real Paperclip,
// never provisioned, opens no public port, and holds no token or secret.
//
// Standalone execution is the default and executes itself. Connected
// mode keeps passing formed tasks to the Paperclip Chief Executive
// Officer, who holds full scope inside this subsystem with no operator
// role, step-up, or reason gate. Forbidden touches and Peter approval
// protections are enforced inside the tools themselves. Raw shell,
// database, Docker, and arbitrary commands are not exposed at all.
//
// Transport here is one JSON-RPC message in, one response out. The
// admin server mounts it on POST /api/mcp behind a server-side
// principal resolver. No principal resolver is configured by default,
// so every anonymous call is refused and audited, and standalone
// repair keeps executing itself until real Paperclip connects and
// handover proof passes live at provisioning.
import { FORBIDDEN_TOUCHES } from './auto-repair-router.mjs';
import {
  createGoatMcpGateway, GOAT_MCP_PROMPT_TEMPLATES, GOAT_MCP_RESOURCES,
} from './goat-mcp-policy.mjs';
import {
  dispatchRepairViaHerdr, MODEL_ROUTES, PROMPT_TEMPLATES,
} from './herdr-agents.mjs';

export const MCP_PROTOCOL_VERSIONS = Object.freeze([
  '2025-06-18', '2025-03-26', '2024-11-05',
]);

const RESOURCE_TOOLS = Object.freeze({
  repair_queue: 'repair.queue.read',
  repair_incidents: 'repair.incidents.read',
  herdr_workspaces: 'repair.herdr_sessions.read',
  herdr_panes: 'repair.herdr_sessions.read',
  herdr_sessions: 'repair.herdr_sessions.read',
  worker_reviewer_activity: 'repair.worker_reviewer.read',
  repair_attempts: 'repair.attempts.read',
  escalation_state: 'repair.escalation.read',
  proof_records: 'repair.proof.read',
  evaluations: 'repair.evaluations.read',
  model_routes: 'repair.model_routes.read',
  receipts: 'repair.receipts.read',
  repair_audit_slice: 'repair.audit_slice.read',
  repair_mode_and_lease: 'repair.mode.read',
});

const PROMPT_TEXT = Object.freeze({
  worker: PROMPT_TEMPLATES.worker,
  reviewer: PROMPT_TEMPLATES.reviewer,
  simplicity_follow_up: PROMPT_TEMPLATES.simplicity,
});

const cleanItem = (item) => (item ? {
  id: item.id, trigger: item.trigger, target: item.target,
  severity: item.severity, breakClass: item.breakClass, state: item.state,
  mode: item.mode, executor: item.executor, leaseState: item.leaseState,
  seamState: item.seamState, attempts: item.attempts,
  needsPeterApproval: item.needsPeterApproval,
  refusedTouch: item.refusedTouch, dispatchError: item.dispatchError,
  escalatedAt: item.escalatedAt, outcome: item.outcome,
  evidenceRefs: item.evidenceRefs,
  lease: item.lease ? { id: item.lease.id, holder: item.lease.holder,
    acquiredAt: item.lease.acquiredAt,
    acknowledgedAt: item.lease.acknowledgedAt } : null,
  createdAt: item.createdAt, updatedAt: item.updatedAt,
} : null);

// Tool handlers wired to the real subsystem. Every handler reads or
// moves the durable incident queue through the dispatcher, so the
// Chief Executive Officer and standalone repair share one queue, one
// lease per task, and one audit record. Missing proof, missing Herdr,
// and missing test runners are named honestly, never dressed as pass.
export function createRepairMcpHandlers({
  dispatcher, repairController = null, auditStore = null,
  herdrClient = null, herdrSnapshot = null, evaluations = null,
  modelRoutes = null, runNamedTests = null, shipDeploy = null,
  notify = null, cwd = null, now = () => Date.now(),
} = {}) {
  if (!dispatcher) throw new Error('repair MCP handlers need the dispatcher');
  const items = (incidentId) => dispatcher.queue()
    .filter((item) => !incidentId || item.id === incidentId)
    .map(cleanItem);
  const one = (incidentId) => dispatcher.queue()
    .find((item) => item.id === incidentId) || null;
  const requireItem = (incidentId) => {
    const item = one(incidentId);
    if (!item) throw new Error('incident_not_found');
    const refusedTouch = (item.touches || [])
      .find((touch) => FORBIDDEN_TOUCHES.includes(touch));
    if (refusedTouch) throw new Error(`forbidden_touch:${refusedTouch}`);
    return item;
  };
  // In-flight and unknown work may still be executing under its
  // lease. Pausing, retrying, or requeueing it from a tool could run
  // it twice, so those moves refuse by name. Stop and escalate stay
  // available because they close or hand the record to Peter without
  // starting a second execution.
  const requireNotInFlight = (incidentId) => {
    const item = requireItem(incidentId);
    if (['acknowledged', 'dispatched', 'unknown'].includes(item.state)) {
      throw new Error(`task_in_flight_${item.state}`);
    }
    return item;
  };
  const herdr = async () => {
    if (typeof herdrSnapshot === 'function') return herdrSnapshot();
    if (!herdrClient) {
      return { state: 'unknown', error: 'herdr_not_configured',
        workspaces: null, panes: null, sessions: null,
        note: 'Herdr is not wired here. Sessions read unknown, never running by assumption.' };
    }
    const [workspaces, agents] = await Promise.all([
      herdrClient.listWorkspaces?.() ?? { ok: false, error: 'herdr_unavailable' },
      herdrClient.listAgents?.() ?? { ok: false, error: 'herdr_unavailable' },
    ]);
    if (!workspaces.ok && !agents.ok) {
      return { state: 'unknown',
        error: workspaces.error || agents.error || 'herdr_unavailable',
        workspaces: null, panes: null, sessions: null,
        note: 'Herdr did not answer. Sessions read unknown, never running by assumption.' };
    }
    return { state: 'joined',
      workspaces: workspaces.ok ? workspaces.result ?? null : null,
      panes: null,
      sessions: agents.ok ? agents.result ?? null : null };
  };
  const auditSlice = (incidentId) => {
    let entries = [];
    try { entries = auditStore?.entries?.() || []; } catch { entries = []; }
    return entries
      .filter((entry) => !incidentId
        || entry.detail?.queueId === incidentId
        || entry.target === incidentId)
      .slice(-100)
      .map((entry) => ({ at: entry.at, actor: entry.actor,
        role: entry.role, action: entry.action, target: entry.target,
        outcome: entry.detail?.outcome || null,
        error: entry.detail?.error || null }));
  };
  const move = async (incidentId, patch, action, detail = {}, extra = {}) => {
    requireItem(incidentId);
    const result = await dispatcher.transition(incidentId, patch,
      { action, detail, ...extra });
    if (!result.ok) throw new Error(result.error);
    return cleanItem(result.item);
  };

  return {
    'repair.queue.read': async ({ args }) => ({
      mode: dispatcher.mode(), queue: items(args.incidentId) }),
    'repair.incidents.read': async ({ args }) => ({
      incidents: items(args.incidentId) }),
    'repair.herdr_sessions.read': async () => herdr(),
    'repair.worker_reviewer.read': async ({ args }) => ({
      activity: items(args.incidentId).map((item) => ({
        id: item.id, state: item.state, executor: item.executor,
        outcome: item.outcome, lease: item.lease })),
      herdr: await herdr() }),
    'repair.attempts.read': async ({ args }) => ({
      attempts: items(args.incidentId).map((item) => ({
        id: item.id, attempts: item.attempts, state: item.state,
        dispatchError: item.dispatchError, updatedAt: item.updatedAt })) }),
    'repair.escalation.read': async ({ args }) => ({
      escalation: items(args.incidentId).map((item) => ({
        id: item.id, severity: item.severity, state: item.state,
        escalatedAt: item.escalatedAt,
        needsPeterApproval: item.needsPeterApproval,
        refusedTouch: item.refusedTouch })),
      heartbeat: dispatcher.heartbeatInfo() }),
    'repair.proof.read': async ({ args }) => ({
      proof: items(args.incidentId).map((item) => ({
        id: item.id, state: item.state, outcome: item.outcome,
        proofState: item.state === 'done' ? 'recorded_done'
          : item.state === 'unknown' ? 'unknown_not_proven'
            : 'not_yet_proven' })) }),
    'repair.evaluations.read': async () => (typeof evaluations === 'function'
      ? evaluations()
      : { state: 'unknown', note: 'Evaluations are not joined here. Nothing is invented.' }),
    'repair.model_routes.read': async () => ({
      mode: dispatcher.mode(),
      routes: dispatcher.mode() === 'paperclip_connected'
        ? null : (modelRoutes || MODEL_ROUTES),
      note: dispatcher.mode() === 'paperclip_connected'
        ? 'Runtime and model are Paperclip decisions when connected. God Mode names none.'
        : 'Standalone model routes as built.' }),
    'repair.receipts.read': async ({ args }) => ({
      receipts: items(args.incidentId).map((item) => ({
        id: item.id, state: item.state, outcome: item.outcome,
        seamState: item.seamState, updatedAt: item.updatedAt })),
      audit: auditSlice(args.incidentId).slice(-20) }),
    'repair.audit_slice.read': async ({ args }) => ({
      entries: auditSlice(args.incidentId) }),
    'repair.mode.read': async () => ({
      ...dispatcher.heartbeatInfo(),
      dispatcherContinues: true, intakeStops: false,
      standaloneIsDefault: true,
      repairControl: repairController?.snapshot?.() || null }),

    'repair.heartbeat': async () => {
      dispatcher.notePaperclipHeartbeat(now());
      repairController?.heartbeat?.(now());
      return { ok: true, ...dispatcher.heartbeatInfo() };
    },
    'repair.handover.acknowledge': async ({ args }) => {
      const item = requireItem(args.incidentId);
      if (item.state === 'acknowledged'
        && item.lease?.holder === 'paperclip-ceo') {
        return { ...cleanItem(item), duplicate: true };
      }
      if (item.lease?.holder && item.lease.holder !== 'paperclip-ceo') {
        throw new Error('lease_held_by_standalone');
      }
      const lease = { ...(item.lease || { id: `lease-${item.id}`,
        holder: 'paperclip-ceo', acquiredAt: new Date(now()).toISOString() }),
        holder: 'paperclip-ceo',
        acknowledgedAt: item.lease?.acknowledgedAt
          || new Date(now()).toISOString() };
      return move(args.incidentId,
        { state: 'acknowledged', lease, seamState: 'acknowledged_by_ceo',
          executor: 'paperclip_ceo', leaseState: 'acknowledged' },
        'incident.handover_acknowledged_tool', { leaseId: lease.id });
    },
    'repair.assign': async ({ args }) => move(args.incidentId,
      { executor: 'paperclip_ceo', mode: 'connected',
        leaseState: 'assigned_by_ceo', seamState: 'assigned_by_ceo' },
      'incident.assigned_by_ceo',
      { assigneeAgentId: args.assigneeAgentId || null }),
    'repair.mode.force': async ({ args, principal }) => {
      const result = await dispatcher.forceMode(args.mode,
        { actor: principal.agentId });
      if (!result.ok) throw new Error(result.error);
      repairController?.forceMode?.(
        args.mode === 'connected' ? 'connected' : 'standalone',
        { actor: principal.agentId });
      return { ok: true, mode: result.mode, previous: result.previous };
    },
    'repair.dispatch_worker_reviewer': async ({ args }) => {
      const item = requireItem(args.incidentId);
      if (['acknowledged', 'dispatched'].includes(item.state)
        && /worker:/.test(item.outcome || '')) {
        return { dispatched: false, stage: 'already_dispatched',
          error: 'worker_reviewer_already_dispatched',
          workerName: /worker:([A-Za-z0-9._:-]+)/.exec(item.outcome)?.[1]
            || null,
          reviewerName: /reviewer:([A-Za-z0-9._:-]+)/.exec(item.outcome)?.[1]
            || null,
          needsPeterApproval: false };
      }
      const result = await dispatchRepairViaHerdr(
        { trigger: item.trigger, target: item.target, task: item.task,
          touches: item.touches, action: item.action,
          breakClass: item.breakClass, severity: item.severity },
        { client: herdrClient, auditStore, cwd, now: now(),
          notify: typeof notify === 'function'
            ? async (note) => notify({ channel: 'slack', section: 'agents',
              kind: 'incident_dispatched', severity: item.severity,
              summary: note.summary
                || 'Repair dispatched to the worker and reviewer.',
              soundSection: 'agents' })
            : null });
      if (result.ok) {
        await dispatcher.transition(args.incidentId,
          { state: 'dispatched', seamState: 'worker_reviewer_dispatched',
            outcome: `worker:${result.workerName || 'deterministic'}`
              + ` reviewer:${result.reviewerName || 'none'}` },
          { action: 'incident.worker_reviewer_dispatched_by_ceo',
            detail: { workerName: result.workerName || null,
              reviewerName: result.reviewerName || null } });
      }
      return { dispatched: result.ok === true,
        stage: result.stage || null,
        error: result.ok ? null : result.error || 'dispatch_failed',
        workerName: result.workerName || null,
        reviewerName: result.reviewerName || null,
        needsPeterApproval: result.needsPeterApproval === true };
    },
    'repair.prompt': async ({ args }) => {
      const item = requireItem(args.incidentId);
      const worker = /worker:([A-Za-z0-9._:-]+)/.exec(item.outcome || '')?.[1];
      if (!herdrClient?.promptAgent || !worker) {
        return { prompted: false, error: 'no_worker_session_joined',
          note: 'No live worker session is joined to this task. Nothing was prompted.' };
      }
      const result = await herdrClient.promptAgent(
        { target: worker, text: args.planSummary });
      return { prompted: result.ok === true, worker,
        error: result.ok ? null : result.error || 'prompt_failed' };
    },
    'repair.pause': async ({ args }) => {
      requireNotInFlight(args.incidentId);
      return move(args.incidentId,
        { state: 'paused', seamState: 'paused_by_ceo' },
        'incident.paused_by_ceo');
    },
    'repair.resume': async ({ args }) => {
      const item = await move(args.incidentId,
        { state: 'queued', seamState: 'resumed_by_ceo', nextRetryAt: null },
        'incident.resumed_by_ceo');
      const dispatch = await dispatcher.dispatchQueued();
      return { ...item, dispatchState: dispatch.dispatched?.state || null,
        dispatchReason: dispatch.reason || null };
    },
    'repair.stop': async ({ args }) => {
      const item = requireItem(args.incidentId);
      return move(args.incidentId,
        { state: 'failed', outcome: 'stopped_by_ceo',
          seamState: 'stopped_by_ceo',
          lease: item.lease
            ? { ...item.lease, releasedAt: new Date(now()).toISOString() }
            : null },
        'incident.stopped_by_ceo');
    },
    'repair.escalate': async ({ args }) => move(args.incidentId,
      { escalatedAt: new Date(now()).toISOString(),
        seamState: 'escalated_to_peter', needsPeterApproval: true },
      'incident.escalated_by_ceo', {},
      { notifyKind: 'incident_escalated_to_peter',
        notifySummary: 'A repair task was escalated to Peter and waits '
          + 'for his decision.' }),
    'repair.retry': async ({ args }) => {
      const item = requireNotInFlight(args.incidentId);
      const moved = await move(args.incidentId,
        { state: 'queued', seamState: 'retry_by_ceo', nextRetryAt: null,
          lease: null, attempts: item.attempts + 1 },
        'incident.retry_by_ceo');
      const dispatch = await dispatcher.dispatchQueued();
      return { ...moved, dispatchState: dispatch.dispatched?.state || null };
    },
    'repair.requeue': async ({ args }) => {
      requireNotInFlight(args.incidentId);
      const moved = await move(args.incidentId,
        { state: 'queued', seamState: 'requeued_by_ceo',
          nextRetryAt: null, lease: null },
        'incident.requeued_by_ceo');
      const dispatch = await dispatcher.dispatchQueued();
      return { ...moved, dispatchState: dispatch.dispatched?.state || null };
    },
    'repair.tests_proof.run': async ({ args }) => {
      requireItem(args.incidentId);
      if (typeof runNamedTests !== 'function') {
        return { status: 'not_configured', suiteName: args.suiteName,
          incidentId: args.incidentId,
          note: 'No named test runner is wired here. This is not a pass.' };
      }
      const result = await runNamedTests(
        { suiteName: args.suiteName, incidentId: args.incidentId });
      return { status: result?.status === 'pass' ? 'pass' : 'fail',
        suiteName: args.suiteName, incidentId: args.incidentId,
        detail: result?.detail || null };
    },
    'repair.outcome.record': async ({ args }) => {
      requireItem(args.incidentId);
      const result = await dispatcher.recordOutcome(args.incidentId,
        { ok: args.outcome === 'done',
          error: args.outcome === 'done' ? null : args.planSummary });
      if (!result.ok) throw new Error(result.error);
      return cleanItem(result.item);
    },
    'changes.request_ship_deploy': async ({ args }) => {
      if (typeof shipDeploy !== 'function') {
        return { status: 'not_configured', changeRef: args.changeRef,
          note: 'Ship and deploy pipeline is not wired here. Nothing shipped.' };
      }
      return shipDeploy({ changeRef: args.changeRef,
        incidentId: args.incidentId, proof: args.proof });
    },
  };
}

const inputSchema = (definition) => ({
  type: 'object',
  properties: Object.fromEntries(definition.args.map((arg) => [arg,
    arg === 'touches' ? { type: 'array', items: { type: 'string' } }
      : arg === 'proof' ? { type: 'object' }
        : { type: 'string' }])),
  additionalProperties: false,
});

// One JSON-RPC message in, one response out. Notifications return
// null. Every call audits, including anonymous refusals, unknown
// methods, and malformed requests. Tool calls audit through the
// gateway so policy, scope, boundary, and outcome share one record.
export function createGoatMcpServer({
  dispatcher, repairController = null, auditStore = null,
  herdrClient = null, herdrSnapshot = null, evaluations = null,
  modelRoutes = null, runNamedTests = null, shipDeploy = null,
  notify = null, cwd = null, now = () => Date.now(),
  approvalVerifier = null, shipDeployPolicy = 'off',
} = {}) {
  const handlers = createRepairMcpHandlers({
    dispatcher, repairController, auditStore, herdrClient, herdrSnapshot,
    evaluations, modelRoutes, runNamedTests, shipDeploy, notify, cwd, now,
  });
  const gateway = createGoatMcpGateway({
    handlers, auditStore, approvalVerifier, shipDeployPolicy, now,
  });
  const audit = (principal, method, outcome, error = null) => {
    try {
      auditStore?.append?.({
        at: new Date(now()).toISOString(),
        actor: principal?.agentId
          ? `${principal.role || 'unknown'}:${principal.agentId}` : 'unknown',
        role: principal?.role || 'unknown',
        action: `goat_mcp.protocol.${method}`,
        target: 'goat-repair-mcp',
        reason: 'Model Context Protocol call recorded for God Mode.',
        detail: { taskId: principal?.taskId || null, outcome, error },
      });
    } catch { /* corrupt audit store is named in health, never hidden */ }
  };
  const reply = (id, result) => ({ jsonrpc: '2.0', id, result });
  const fail = (id, code, message, data = null) => ({
    jsonrpc: '2.0', id, error: { code, message, ...(data ? { data } : {}) },
  });
  const authenticated = (principal) => principal?.authenticated === true
    && typeof principal.agentId === 'string' && principal.agentId.length > 0
    && typeof principal.taskId === 'string' && principal.taskId.length > 0;

  async function handle(message, principal = null) {
    if (!message || typeof message !== 'object' || Array.isArray(message)
      || message.jsonrpc !== '2.0' || typeof message.method !== 'string') {
      audit(principal, 'invalid_request', 'refused', 'invalid_request');
      return fail(message?.id ?? null, -32600,
        'Invalid Request. One JSON-RPC 2.0 message per call.');
    }
    const { id = null, method, params = {} } = message;
    if (id === null && method.startsWith('notifications/')) {
      audit(principal, method, authenticated(principal)
        ? 'completed' : 'refused',
      authenticated(principal) ? null : 'authentication_required');
      return null;
    }
    if (!authenticated(principal)) {
      audit(principal, method, 'refused', 'authentication_required');
      return fail(id, -32001,
        'Authentication required. Standalone repair remains the default '
        + 'until real Paperclip connects with a server-side principal.');
    }
    try {
      if (method === 'initialize') {
        const requested = params?.protocolVersion;
        const protocolVersion = MCP_PROTOCOL_VERSIONS.includes(requested)
          ? requested : MCP_PROTOCOL_VERSIONS[0];
        audit(principal, method, 'completed');
        return reply(id, {
          protocolVersion,
          capabilities: { tools: {}, resources: {}, prompts: {} },
          serverInfo: { name: 'goat-repair-mcp', version: '1.0.0' },
          instructions: 'Herdr and repair subsystem only. The dispatcher '
            + 'never stops. Forbidden touches refuse inside the tools. '
            + 'Raw shell, database, Docker, and arbitrary commands are '
            + 'not exposed.',
        });
      }
      if (method === 'ping') {
        audit(principal, method, 'completed');
        return reply(id, {});
      }
      if (method === 'tools/list') {
        audit(principal, method, 'completed');
        return reply(id, { tools: gateway.listTools().map((definition) => ({
          name: definition.name,
          description: `${definition.kind} tool in scope ${definition.scope}. `
            + `Paperclip policy starts ${definition.paperclipPolicy}.`,
          inputSchema: inputSchema(definition),
          annotations: { readOnlyHint: definition.kind === 'read',
            destructiveHint: definition.kind === 'destructive' },
        })) });
      }
      if (method === 'tools/call') {
        const result = await gateway.call({
          principal, tool: params?.name, args: params?.arguments || {},
          approval: params?._meta?.approval || null,
        });
        return reply(id, {
          content: [{ type: 'text', text: JSON.stringify(result) }],
          structuredContent: result,
          isError: result.ok !== true,
        });
      }
      if (method === 'resources/list') {
        audit(principal, method, 'completed');
        return reply(id, { resources: GOAT_MCP_RESOURCES.map((name) => ({
          uri: `goat://repair/${name}`, name,
          description: `Repair subsystem resource ${name}.`,
          mimeType: 'application/json',
        })) });
      }
      if (method === 'resources/read') {
        const name = String(params?.uri || '').replace('goat://repair/', '');
        const tool = RESOURCE_TOOLS[name];
        if (!tool) {
          audit(principal, method, 'refused', 'resource_unknown');
          return fail(id, -32002, 'Resource not found.');
        }
        const result = await gateway.call(
          { principal, tool, args: {}, approval: params?._meta?.approval || null });
        if (!result.ok) {
          return fail(id, -32001,
            `Resource read refused: ${result.error}.`);
        }
        return reply(id, { contents: [{ uri: params.uri,
          mimeType: 'application/json',
          text: JSON.stringify(result.result) }] });
      }
      if (method === 'prompts/list') {
        audit(principal, method, 'completed');
        return reply(id, { prompts: GOAT_MCP_PROMPT_TEMPLATES.map((name) => ({
          name, description: `Defined ${name} prompt function.`,
          arguments: [{ name: 'task', required: false }],
        })) });
      }
      if (method === 'prompts/get') {
        const template = PROMPT_TEXT[params?.name];
        if (!template) {
          audit(principal, method, 'refused', 'prompt_unknown');
          return fail(id, -32602, 'Unknown prompt template.');
        }
        const task = typeof params?.arguments?.task === 'string'
          ? params.arguments.task.slice(0, 1000) : 'the named repair task';
        audit(principal, method, 'completed');
        return reply(id, {
          description: `Defined ${params.name} prompt function.`,
          messages: [{ role: 'user', content: { type: 'text',
            text: template.replace('{task}', task) } }],
        });
      }
      audit(principal, method, 'refused', 'method_not_found');
      return fail(id, -32601, 'Method not found.');
    } catch (error) {
      audit(principal, method, 'failed', 'internal_error');
      return fail(id, -32603,
        `Internal error: ${String(error?.message || error).slice(0, 200)}`);
    }
  }

  return { handle, gateway, handlers };
}

// Fake Paperclip simulator for proof only. It connects as the Chief
// Executive Officer principal, heartbeats, acknowledges each handed
// task exactly once per lease, assigns work back through the tools,
// and can drop and restore its heartbeat. Duplicate delivery returns
// the first acknowledgement and executes nothing twice. It opens no
// socket, holds no credential, and is never presented as real.
export function createFakePaperclip({
  server, ceoAgentId = 'fake-ceo-1', taskId = 'fake-task-1',
} = {}) {
  if (!server?.handle) throw new Error('fake Paperclip needs the MCP server');
  const principal = { authenticated: true, agentId: ceoAgentId,
    taskId, role: 'ceo', scopes: [] };
  const received = new Map();
  let executions = 0;
  let connected = false;
  let sequence = 0;
  const rpc = (method, params = {}) => server.handle(
    { jsonrpc: '2.0', id: ++sequence, method, params }, principal);
  const callTool = async (name, args = {}) => {
    const response = await rpc('tools/call', { name, arguments: args,
      _meta: { approval: { approvalId: `fake-approval-${sequence + 1}`,
        approvedByRole: 'ceo' } } });
    return response.result?.structuredContent
      || { ok: false, error: response.error?.message || 'mcp_call_failed' };
  };
  return {
    isFake: true,
    principal,
    get connected() { return connected; },
    get executions() { return executions; },
    receivedTasks: () => [...received.values()],
    callTool,
    async connect() {
      const init = await rpc('initialize', {
        protocolVersion: '2025-06-18', capabilities: {},
        clientInfo: { name: 'fake-paperclip-simulator', version: '0.0.0' },
      });
      if (!init.result) return { ok: false, error: 'fake_connect_refused' };
      connected = true;
      const beat = await callTool('repair.heartbeat', {});
      return { ok: beat.ok === true, fake: true,
        protocolVersion: init.result.protocolVersion,
        mode: beat.result?.mode || null };
    },
    async heartbeat() {
      if (!connected) return { ok: false, error: 'fake_not_connected' };
      const beat = await callTool('repair.heartbeat', {});
      return { ok: beat.ok === true, fake: true };
    },
    disconnect() {
      connected = false;
      return { ok: true, fake: true, connected: false,
        note: 'Heartbeat stopped. Failback timing now runs from the '
          + 'last heartbeat the server recorded.' };
    },
    async receiveTask(task = {}) {
      const key = `${task.id}:${task.leaseId || 'no-lease'}`;
      if (received.has(key)) {
        return { ...received.get(key), duplicate: true };
      }
      if (!connected) return { ok: false, error: 'fake_not_connected' };
      executions += 1;
      const ack = await callTool('repair.handover.acknowledge',
        { incidentId: task.id });
      const result = ack.ok
        ? { ok: true, ackId: `fake-ack-${executions}`, fake: true }
        : { ok: false, error: ack.error || 'fake_ack_refused', fake: true };
      received.set(key, result);
      return result;
    },
    async assignBack(incidentId, { assigneeAgentId = 'fake-worker-1' } = {}) {
      return callTool('repair.assign',
        { incidentId, touches: [], assigneeAgentId });
    },
  };
}
