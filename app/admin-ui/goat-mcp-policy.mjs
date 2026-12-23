// Narrow GOAT Model Context Protocol contract for Paperclip agents.
//
// Nothing here opens a socket, reads a credential, installs a runtime, or
// deploys anything. At provisioning, the GOAT server exposes this gateway
// only on the shared private network between the God Mode server container
// and the Paperclip server container. It is never public and no client
// stack joins that network. Server authentication builds the principal;
// a caller supplied role is never trusted on its own.
//
// Paperclip policy is one lock and this gateway is the second. Read tools
// may be Allowed in Paperclip. Every write starts Ask first and every
// destructive tool starts Off, set before any agent receives the
// connection. Overrides here can only tighten policy, never loosen it.
// Peter decided the Chief Executive Officer may ship and deploy an
// allowed repair automatically after independent review, exact head gate,
// tests, and health proof, with a Slack notice to Peter. Boundary, money,
// credential, and standing rule work stops and waits for Peter. The tool
// still starts Off here and only a server-side provisioning policy can
// enable that narrow path. Agent runtime choice remains pending. No tool accepts a raw shell command, raw
// database access, raw Docker access, an arbitrary command, an arbitrary
// file path, a credential, a money movement, or a standing rule change.
import { FORBIDDEN_TOUCHES } from './auto-repair-router.mjs';

export const PAPERCLIP_GOAT_DEPLOYMENT_CONTRACT = Object.freeze({
  hosting: 'one_vps_isolated_docker_stacks',
  separate: Object.freeze(['networks', 'volumes', 'databases',
    'environment', 'secrets', 'resource_limits', 'domains']),
  sharedPrivateNetworkMembers: Object.freeze([
    'god_mode_server', 'paperclip_server']),
  clientStacksOnSharedNetwork: false,
  crossStackDatabaseAccess: false,
  paperclipUi: 'private_only',
  goatMcpReachability: 'paperclip_stack_only_never_public',
  paperclipNotifications: 'off',
  directiveAssignee: 'paperclip_ceo_only',
  taskCreationDefault: 'off',
  writePolicyDefault: 'ask_first',
  destructivePolicyDefault: 'off',
  shipDeployAuthority: 'ceo_allowed_repairs_after_review_gate_tests_health_slack_notice',
});

const tool = (name, kind, scope, roles, args) => Object.freeze({
  name,
  kind,
  scope,
  roles: Object.freeze(roles),
  args: Object.freeze(args),
  paperclipPolicy: kind === 'read' ? 'allowed'
    : kind === 'action' ? 'ask_first' : 'off',
});

export const GOAT_MCP_TOOLS = Object.freeze([
  tool('operations.stages.read', 'read', 'goat:read:operations',
    ['ceo', 'worker', 'reviewer', 'quality'], []),
  tool('incidents.read', 'read', 'goat:read:incidents',
    ['ceo', 'worker', 'reviewer', 'quality', 'support'], ['incidentId']),
  tool('board_runs.read', 'read', 'goat:read:board_runs',
    ['ceo', 'worker', 'reviewer', 'quality'], ['runId']),
  tool('delivery_receipts.read', 'read', 'goat:read:delivery',
    ['ceo', 'worker', 'reviewer', 'quality', 'support'], ['runId']),
  tool('evaluations.read', 'read', 'goat:read:evaluations',
    ['ceo', 'reviewer', 'quality'], []),
  tool('vendor_health.read', 'read', 'goat:read:vendor_health',
    ['ceo', 'worker', 'quality'], []),
  tool('product_costs.read', 'read', 'goat:read:product_costs',
    ['ceo', 'quality'], []),
  tool('incidents.acknowledge', 'action', 'goat:action:incidents',
    ['ceo'], ['incidentId']),
  tool('incidents.record_repair_plan', 'action', 'goat:action:incidents',
    ['ceo', 'worker'], ['incidentId', 'planSummary', 'touches']),
  tool('jobs.request_rerun', 'action', 'goat:action:jobs',
    ['ceo'], ['jobName', 'incidentId']),
  tool('changes.request', 'action', 'goat:action:changes',
    ['ceo', 'worker'], ['area', 'incidentId', 'touches']),
  tool('tests.run_named', 'action', 'goat:action:tests',
    ['ceo', 'worker', 'reviewer', 'quality'], ['suiteName', 'incidentId']),
  tool('changes.request_ship_deploy', 'destructive',
    'goat:action:ship_deploy', ['ceo'],
    ['changeRef', 'incidentId', 'touches', 'proof']),
]);

export const GOAT_MCP_FORBIDDEN_TOOLS = Object.freeze([
  'shell.run', 'database.query', 'docker.control', 'command.run',
  'credentials.read', 'money.move', 'rules.change',
]);

export const GOAT_MCP_NAMED_JOBS = Object.freeze([
  'board_early_pass', 'board_main_pipeline', 'delivery_receipt_check',
  'scoring_previous_day', 'closing_price_capture',
]);
export const GOAT_MCP_NAMED_TEST_SUITES = Object.freeze([
  'admin_affected', 'board_acceptance', 'exact_head_gate',
]);
export const GOAT_MCP_CHANGE_AREAS = Object.freeze([
  'admin_ui', 'board_pipeline', 'public_app', 'evaluations', 'delivery',
]);

// Paperclip routines inspect and report to its Chief Executive Officer.
// They never duplicate a GOAT production schedule: the backend still
// produces, delivers, and scores the board on its own schedules.
export const PAPERCLIP_READ_ROUTINES = Object.freeze([
  Object.freeze({ name: 'board_health_check', cadence: 'daily_before_board',
    role: 'quality', tools: Object.freeze(['operations.stages.read',
      'board_runs.read']), anomalyRoute: 'paperclip_ceo',
    duplicatesProductionSchedule: false }),
  Object.freeze({ name: 'delivery_receipt_check', cadence: 'daily_after_board',
    role: 'quality', tools: Object.freeze(['delivery_receipts.read']),
    anomalyRoute: 'paperclip_ceo', duplicatesProductionSchedule: false }),
  Object.freeze({ name: 'scoring_and_evaluation_check', cadence: 'daily',
    role: 'quality', tools: Object.freeze(['evaluations.read',
      'vendor_health.read']), anomalyRoute: 'paperclip_ceo',
    duplicatesProductionSchedule: false }),
]);

const SAFE_ID = /^[a-zA-Z0-9][a-zA-Z0-9._:-]{0,127}$/;
const FORBIDDEN_ARG_KEYS = new Set(['command', 'shell', 'sql', 'database',
  'databaseUrl', 'docker', 'path', 'filePath', 'credential', 'credentials',
  'password', 'token', 'secret', 'money', 'amount', 'standingRule',
  'subscriberEmail', 'email', 'pick', 'code']);
const POLICY_RANK = { allowed: 0, ask_first: 1, off: 2 };

const safeId = (value) => (typeof value === 'string' && SAFE_ID.test(value)
  ? value : null);

function findForbiddenKey(value) {
  if (!value || typeof value !== 'object') return null;
  for (const [key, child] of Object.entries(value)) {
    if (FORBIDDEN_ARG_KEYS.has(key)) return key;
    const nested = findForbiddenKey(child);
    if (nested) return nested;
  }
  return null;
}

function validateArgs(definition, args) {
  if (!args || typeof args !== 'object' || Array.isArray(args)) {
    return 'goat_mcp_args_invalid';
  }
  const forbiddenKey = findForbiddenKey(args);
  if (forbiddenKey) return 'goat_mcp_forbidden_argument';
  for (const key of Object.keys(args)) {
    if (!definition.args.includes(key)) return 'goat_mcp_argument_not_allowed';
  }
  for (const key of ['incidentId', 'runId', 'changeRef']) {
    if (args[key] !== undefined && !safeId(args[key])) {
      return 'goat_mcp_identifier_invalid';
    }
  }
  if (args.jobName !== undefined
    && !GOAT_MCP_NAMED_JOBS.includes(args.jobName)) {
    return 'goat_mcp_named_job_required';
  }
  if (args.suiteName !== undefined
    && !GOAT_MCP_NAMED_TEST_SUITES.includes(args.suiteName)) {
    return 'goat_mcp_named_suite_required';
  }
  if (args.area !== undefined && !GOAT_MCP_CHANGE_AREAS.includes(args.area)) {
    return 'goat_mcp_named_area_required';
  }
  if (args.planSummary !== undefined
    && (typeof args.planSummary !== 'string'
      || args.planSummary.length === 0 || args.planSummary.length > 1000)) {
    return 'goat_mcp_plan_summary_invalid';
  }
  if (args.touches !== undefined) {
    if (!Array.isArray(args.touches)
      || args.touches.some((touch) => typeof touch !== 'string')) {
      return 'goat_mcp_touches_invalid';
    }
    if (args.touches.some((touch) => FORBIDDEN_TOUCHES.includes(touch))) {
      return 'goat_mcp_forbidden_touch';
    }
  }
  if (definition.name === 'changes.request_ship_deploy') {
    const proof = args.proof;
    if (!safeId(args.changeRef) || !safeId(args.incidentId)
      || !proof || typeof proof !== 'object' || Array.isArray(proof)) {
      return 'goat_mcp_ship_deploy_proof_required';
    }
    const review = proof.independentReview;
    if (!review || review.approved !== true
      || !safeId(review.reviewerAgentId)
      || !safeId(review.workerAgentId)
      || review.reviewerAgentId === review.workerAgentId) {
      return 'goat_mcp_independent_review_required';
    }
    if (!proof.exactHeadGate || proof.exactHeadGate.status !== 'pass'
      || !safeId(proof.exactHeadGate.head)) {
      return 'goat_mcp_exact_head_gate_required';
    }
    if (!proof.tests || proof.tests.status !== 'pass') {
      return 'goat_mcp_tests_required';
    }
    if (!proof.healthProof || proof.healthProof.status !== 'pass') {
      return 'goat_mcp_health_proof_required';
    }
    if (!proof.slackNotice || proof.slackNotice.sent !== true
      || proof.slackNotice.channel !== 'slack') {
      return 'goat_mcp_slack_notice_required';
    }
  }
  return null;
}

function sanitise(value) {
  if (Array.isArray(value)) return value.map(sanitise);
  if (!value || typeof value !== 'object') return value;
  const clean = {};
  for (const [key, child] of Object.entries(value)) {
    if (FORBIDDEN_ARG_KEYS.has(key)) continue;
    clean[key] = sanitise(child);
  }
  return clean;
}

export function createGoatMcpGateway({
  handlers = {},
  auditStore = null,
  policyOverrides = {},
  shipDeployPolicy = 'off',
  approvalVerifier = null,
  now = () => Date.now(),
} = {}) {
  const effectivePolicy = (definition) => {
    const override = policyOverrides[definition.name];
    // Overrides tighten only. A write can never be loosened to Allowed
    // here. Ship and deploy is the one named exception, and only the
    // server-side provisioning policy below can enable it, never a
    // Paperclip policy override and never an agent.
    if (definition.name === 'changes.request_ship_deploy'
      && shipDeployPolicy === 'ceo_allowed_repair_auto') {
      return override === 'off' ? 'off' : 'allowed';
    }
    if (!Object.hasOwn(POLICY_RANK, override)) {
      return definition.paperclipPolicy;
    }
    return POLICY_RANK[override] >= POLICY_RANK[definition.paperclipPolicy]
      ? override : definition.paperclipPolicy;
  };

  const audit = (principal, definition, args, outcome, error = null) => {
    auditStore?.append?.({
      at: new Date(now()).toISOString(),
      actor: principal?.agentId
        ? `${principal.role || 'unknown'}:${principal.agentId}` : 'unknown',
      role: principal?.role || 'unknown',
      action: `goat_mcp.${definition?.name || 'unknown_tool'}`,
      target: safeId(args?.incidentId) || safeId(args?.runId)
        || args?.area || args?.jobName || args?.suiteName
        || definition?.name || 'goat_mcp',
      reason: 'Paperclip Model Context Protocol call recorded for God Mode.',
      detail: {
        taskId: safeId(principal?.taskId),
        outcome,
        error,
        policy: definition ? effectivePolicy(definition) : 'off',
      },
    });
  };

  const refuse = (principal, definition, args, error, extra = {}) => {
    audit(principal, definition, args, 'refused', error);
    return { ok: false, error, tool: definition?.name || null, ...extra };
  };

  return {
    deployment: PAPERCLIP_GOAT_DEPLOYMENT_CONTRACT,
    routines: PAPERCLIP_READ_ROUTINES,
    listTools() {
      return GOAT_MCP_TOOLS.map((definition) => ({
        name: definition.name,
        kind: definition.kind,
        scope: definition.scope,
        roles: [...definition.roles],
        args: [...definition.args],
        paperclipPolicy: effectivePolicy(definition),
      }));
    },
    async call({ principal = null, tool: toolName, args = {},
      approval = null } = {}) {
      const definition = GOAT_MCP_TOOLS.find(
        (item) => item.name === toolName) || null;
      if (!definition) {
        return refuse(principal, null, args,
          GOAT_MCP_FORBIDDEN_TOOLS.includes(toolName)
            ? 'goat_mcp_tool_forbidden' : 'goat_mcp_tool_unknown');
      }
      if (!principal || principal.authenticated !== true
        || !safeId(principal.agentId) || !safeId(principal.taskId)) {
        return refuse(principal, definition, args,
          'goat_mcp_authentication_required');
      }
      if (!definition.roles.includes(principal.role)
        || !Array.isArray(principal.scopes)
        || !principal.scopes.includes(definition.scope)) {
        return refuse(principal, definition, args, 'goat_mcp_scope_refused');
      }
      const argError = validateArgs(definition, args);
      if (argError) return refuse(principal, definition, args, argError);

      const policy = effectivePolicy(definition);
      if (policy === 'off') {
        return refuse(principal, definition, args, 'goat_mcp_policy_off', {
          needsPeterApproval: false,
          authority: definition.name === 'changes.request_ship_deploy'
            ? 'ceo_allowed_repairs_after_proof_policy_off_until_provisioning'
            : null,
        });
      }
      if (policy === 'ask_first') {
        const approvalId = safeId(approval?.approvalId);
        const approvedByRole = approval?.approvedByRole;
        let approved = Boolean(approvalId)
          && ['ceo', 'peter'].includes(approvedByRole);
        if (approved && typeof approvalVerifier === 'function') {
          approved = await approvalVerifier({
            approvalId, approvedByRole, tool: definition.name,
            principal, args,
          }) === true;
        }
        if (!approved) {
          return refuse(principal, definition, args,
            'goat_mcp_approval_required', { policy });
        }
      }
      const handler = handlers[definition.name];
      if (typeof handler !== 'function') {
        return refuse(principal, definition, args,
          'goat_mcp_handler_not_configured', { policy });
      }
      try {
        const result = await handler({ principal, args: { ...args } });
        audit(principal, definition, args, 'completed');
        return { ok: true, tool: definition.name, policy,
          result: sanitise(result ?? null) };
      } catch {
        return refuse(principal, definition, args, 'goat_mcp_handler_failed');
      }
    },
  };
}
