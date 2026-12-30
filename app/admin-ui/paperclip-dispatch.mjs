// Paperclip dispatch mapping for God Mode dual-mode repair. Peter
// approved the Model Context Protocol server and fake Paperclip proof
// on 23 December 2026. Real connection proof is owed at provisioning,
// and standalone remains the default executor until it passes live.
//
// One server will host isolated Docker stacks with separate networks,
// volumes, databases, environment, secrets, resource limits, and domains.
// One shared private network joins only the God Mode server and the
// Paperclip server. No client stack joins it, no stack reaches another
// database, the Paperclip interface stays private, and the GOAT Model
// Context Protocol endpoint is reachable only from the Paperclip stack,
// never publicly. Runtime, model, adapter, org chart, budgets, and
// routines inside Paperclip are Paperclip decisions. God Mode names none
// of them for connected execution.
//
// Herdr and repair remain as built. The dispatcher never stops detecting,
// queueing, and forming tasks. Standalone, the repair agent executes
// itself. Connected, the dispatcher keeps passing each task and defined
// function to the Paperclip Chief Executive Officer to execute and manage,
// task by task with acknowledgement and one execution lease per task.
// The Chief Executive Officer is unfettered inside Herdr and repair,
// without operator role, step-up, or reason gates on subsystem functions.
// The tools still refuse forbidden touches and stop boundary, money,
// credential, and standing rule matters for Peter. Board-blocking silence
// escalates on Slack at two minutes, new and unacknowledged work fails
// back after five minutes without heartbeat, and acknowledged in-flight
// work reads unknown. Peter can force either mode.
//
// Task creation defaults off for every class. No public address is
// accepted. No credential is read, stored, logged, returned, or placed in
// a task body. A real client can only be injected server side after
// provisioning, secure capture, read-only sync proof, and then
// single-class dispatch proof, in that order. One incident gets one
// Paperclip task, even across retries and restarts.
import { classifyRepair, FORBIDDEN_TOUCHES } from './auto-repair-router.mjs';
import { loadControlsFile, saveControlsFile } from './controls-store.mjs';
import { SLIM_AGENT_INSTRUCTIONS } from './herdr-agents.mjs';
import { PAPERCLIP_GOAT_DEPLOYMENT_CONTRACT } from './goat-mcp-policy.mjs';

// Task creation opt-in only. Standalone execution is the repair agent
// itself, never a held driver. Connected execution passes to the Chief
// Executive Officer. No class creates a Paperclip task by default.
export const DISPATCH_DRIVERS = Object.freeze(['off', 'paperclip']);
export const PAPERCLIP_DEFAULT_DRIVER = 'off';

// Dual-mode ownership. Paperclip owns its internal registry, org chart,
// assignment, runtime, model, budgets, and routines when connected.
// Standalone Herdr surfaces remain God Mode surfaces as built. The
// dispatcher always belongs to God Mode and never stops.
export const PAPERCLIP_FUNCTION_OWNERS = Object.freeze({
  dispatcher: 'god_mode_always',
  repairExecution: 'dual_mode_single_lease',
  standaloneRepair: 'herdr_repair_agent',
  connectedRepair: 'paperclip_ceo',
  herdrDispatchBoard: 'god_mode_herdr_standalone_exposed_to_ceo_connected',
  workerReviewerPairing: 'god_mode_herdr_standalone_paperclip_internal_connected',
  modelRoutes: 'god_mode_standalone_paperclip_decision_connected',
  agentRegistry: 'paperclip_internal_connected',
  orgChart: 'paperclip_internal_connected',
  taskAssignment: 'paperclip_ceo_connected',
  agentWakeAndRun: 'paperclip_internal_connected',
  modelChoice: 'paperclip_decision_connected',
  agentBudgets: 'paperclip_decision_connected',
  agentRoutines: 'paperclip_decision_connected',
  taskReviewAndClosure: 'paperclip_ceo_connected',
  incidentDetection: 'god_mode',
  incidentBoundaries: 'god_mode',
  boundaryApproval: 'peter',
  productAccessAndPrivacy: 'god_mode',
  operatorAlerts: 'god_mode_slack',
  paperclipNotifications: 'off',
  incidentClosure: 'god_mode',
  evaluations: 'god_mode',
  bridge: 'translation_and_handover_only',
});

const SAFE_ID = /^[a-zA-Z0-9][a-zA-Z0-9._:-]{0,127}$/;
const SAFE_LABEL = /^[a-zA-Z0-9][a-zA-Z0-9._:-]{0,79}$/;

const cleanId = (value) => {
  const text = typeof value === 'string' ? value.trim() : '';
  return SAFE_ID.test(text) ? text : null;
};
const cleanLabel = (value, fallback) => {
  const text = typeof value === 'string' ? value.trim() : '';
  return SAFE_LABEL.test(text) ? text : fallback;
};
const cleanCount = (value) => (Number.isSafeInteger(value) && value >= 0
  ? value : null);

export function resolveDispatchDriver(taskClass, config = {}) {
  const chosen = config && typeof config === 'object'
    ? config[taskClass] : null;
  return DISPATCH_DRIVERS.includes(chosen) ? chosen : PAPERCLIP_DEFAULT_DRIVER;
}

function isPrivateHostname(hostname) {
  const host = String(hostname || '').toLowerCase().replace(/^\[|\]$/g, '');
  if (host === 'localhost' || host === '::1') return true;
  if (!host.includes('.')) return /^[a-z0-9-]+$/.test(host);
  if (host.endsWith('.local') || host.endsWith('.internal')) return true;
  const parts = host.split('.');
  if (parts.length !== 4 || parts.some((part) => !/^\d+$/.test(part))) {
    return false;
  }
  const [a, b] = parts.map(Number);
  return a === 10 || a === 127
    || (a === 172 && b >= 16 && b <= 31)
    || (a === 192 && b === 168)
    || (a === 169 && b === 254);
}

function privateBaseUrl(baseUrl) {
  let url;
  try {
    url = new URL(String(baseUrl || ''));
  } catch {
    throw new Error('Paperclip address must be a private service address.');
  }
  if (!['http:', 'https:'].includes(url.protocol)
    || url.username || url.password || !isPrivateHostname(url.hostname)) {
    throw new Error('Paperclip address must be a private service address.');
  }
  url.pathname = url.pathname.replace(/\/+$/, '');
  url.search = '';
  url.hash = '';
  return url;
}

// Server-side client contract. The exact Paperclip version contract is read
// from its OpenAPI document during provisioning. Until then this client is
// exercised only with injected fetch functions and the fake client below.
// Safe reads retry once. Issue creation never retries inside the client,
// because the mapping store owns retry and duplicate refusal.
export function createPaperclipClient({
  baseUrl,
  companyId,
  token = null,
  fetchImpl = globalThis.fetch,
  timeoutMs = 8000,
  now = () => Date.now(),
  failureThreshold = 3,
  circuitCooldownMs = 30000,
} = {}) {
  const base = privateBaseUrl(baseUrl);
  const company = cleanId(companyId);
  if (!company) throw new Error('Paperclip company identifier is required.');
  if (typeof fetchImpl !== 'function') {
    throw new Error('Paperclip fetch implementation is required.');
  }
  let failures = 0;
  let circuitOpenedAt = null;

  const request = async (path, { method = 'GET', body = null } = {}) => {
    if (circuitOpenedAt !== null
      && now() - circuitOpenedAt < circuitCooldownMs) {
      return { ok: false, error: 'paperclip_circuit_open' };
    }
    const attempts = method === 'GET' ? 2 : 1;
    let last = { ok: false, error: 'paperclip_unavailable' };
    for (let attempt = 0; attempt < attempts; attempt += 1) {
      const controller = new AbortController();
      const timer = setTimeout(() => controller.abort(), timeoutMs);
      try {
        const response = await fetchImpl(new URL(path, `${base.origin}${base.pathname}/`), {
          method,
          headers: {
            accept: 'application/json',
            ...(body === null ? {} : { 'content-type': 'application/json' }),
            ...(token ? { authorization: `Bearer ${token}` } : {}),
          },
          ...(body === null ? {} : { body: JSON.stringify(body) }),
          signal: controller.signal,
        });
        const payload = await response.json().catch(() => null);
        if (!response.ok) {
          last = {
            ok: false,
            error: response.status === 401 || response.status === 403
              ? 'paperclip_auth_refused'
              : response.status === 402 || response.status === 429
                ? 'paperclip_budget_or_rate_paused'
                : 'paperclip_request_refused',
            status: response.status,
          };
          if (response.status < 500) break;
          continue;
        }
        failures = 0;
        circuitOpenedAt = null;
        return { ok: true, status: response.status, payload };
      } catch {
        last = { ok: false, error: 'paperclip_unavailable' };
      } finally {
        clearTimeout(timer);
      }
    }
    failures += 1;
    if (failures >= failureThreshold) circuitOpenedAt = now();
    return last;
  };

  const companyPath = `/api/companies/${encodeURIComponent(company)}`;
  return {
    async dashboard() {
      const result = await request(`${companyPath}/dashboard`);
      if (!result.ok) return result;
      const payload = result.payload || {};
      return {
        ok: true,
        agents: cleanCount(payload.agents ?? payload.agentCount),
        tasks: cleanCount(payload.tasks ?? payload.taskCount),
        pendingApprovals: cleanCount(
          payload.pendingApprovals ?? payload.pendingApprovalCount),
        budgetIncidents: cleanCount(
          payload.budgetIncidents ?? payload.budgetIncidentCount),
      };
    },
    async createIssue(issue) {
      const result = await request(`${companyPath}/issues`, {
        method: 'POST', body: issue,
      });
      if (!result.ok) return result;
      const payload = result.payload || {};
      const issueId = cleanId(payload.id ?? payload.issueId);
      if (!issueId) return { ok: false, error: 'paperclip_issue_id_missing' };
      return {
        ok: true,
        issueId,
        runId: cleanId(payload.runId ?? payload.run_id),
        status: cleanLabel(payload.status, 'queued'),
      };
    },
    async getIssue(issueId) {
      const id = cleanId(issueId);
      if (!id) return { ok: false, error: 'paperclip_issue_id_invalid' };
      const result = await request(
        `${companyPath}/issues/${encodeURIComponent(id)}`);
      if (!result.ok) return result;
      const payload = result.payload || {};
      return {
        ok: true,
        issueId: cleanId(payload.id ?? payload.issueId) || id,
        runId: cleanId(payload.runId ?? payload.run_id),
        status: cleanLabel(payload.status, 'unknown'),
      };
    },
    async approvals() {
      const result = await request(`${companyPath}/approvals`);
      if (!result.ok) return result;
      const items = Array.isArray(result.payload?.approvals)
        ? result.payload.approvals : [];
      return { ok: true, pending: items.filter(
        (item) => item?.status === 'pending').length };
    },
    async costs() {
      const result = await request(`${companyPath}/costs`);
      if (!result.ok) return result;
      return { ok: true,
        budgetIncidents: cleanCount(result.payload?.budgetIncidents) };
    },
    async activity(cursor = null) {
      const suffix = cursor ? `?updatedSince=${encodeURIComponent(cursor)}` : '';
      const result = await request(`${companyPath}/activity${suffix}`);
      if (!result.ok) return result;
      const items = Array.isArray(result.payload?.activity)
        ? result.payload.activity : [];
      return { ok: true, events: items.length,
        cursor: cleanId(result.payload?.cursor) };
    },
  };
}

// Fake Paperclip for contract proof. It records calls in memory only and
// creates deterministic fake identifiers. It opens no socket and holds no
// credential.
export function createFakePaperclipClient({ mode = 'up' } = {}) {
  const calls = [];
  let issues = 0;
  return {
    calls,
    async dashboard() {
      calls.push({ method: 'dashboard' });
      if (mode === 'down') return { ok: false, error: 'paperclip_unavailable' };
      if (mode === 'auth_refused') {
        return { ok: false, error: 'paperclip_auth_refused', status: 401 };
      }
      return { ok: true, agents: 2, tasks: issues,
        pendingApprovals: mode === 'pending_approval' ? 1 : 0,
        budgetIncidents: mode === 'budget_paused' ? 1 : 0 };
    },
    async createIssue(issue) {
      calls.push({ method: 'createIssue', issue });
      if (mode === 'down') return { ok: false, error: 'paperclip_unavailable' };
      if (mode === 'auth_refused') {
        return { ok: false, error: 'paperclip_auth_refused', status: 401 };
      }
      if (mode === 'budget_paused') {
        return { ok: false, error: 'paperclip_budget_or_rate_paused', status: 429 };
      }
      issues += 1;
      return { ok: true, issueId: `fake-issue-${issues}`,
        runId: `fake-run-${issues}`,
        status: mode === 'pending_approval' ? 'pending_approval' : 'queued' };
    },
    async getIssue(issueId) {
      calls.push({ method: 'getIssue', issueId });
      if (mode === 'down') return { ok: false, error: 'paperclip_unavailable' };
      return { ok: true, issueId, runId: 'fake-run-1', status: 'in_review' };
    },
    async approvals() {
      calls.push({ method: 'approvals' });
      if (mode === 'down') return { ok: false, error: 'paperclip_unavailable' };
      return { ok: true, pending: mode === 'pending_approval' ? 1 : 0 };
    },
    async costs() {
      calls.push({ method: 'costs' });
      if (mode === 'down') return { ok: false, error: 'paperclip_unavailable' };
      return { ok: true, budgetIncidents: mode === 'budget_paused' ? 1 : 0 };
    },
    async activity() {
      calls.push({ method: 'activity' });
      if (mode === 'down') return { ok: false, error: 'paperclip_unavailable' };
      return { ok: true, events: issues, cursor: 'fake-cursor-1' };
    },
  };
}

function normaliseMappings(data) {
  if (!data) return [];
  // Strict shape. Coercing a poisoned mapping, for example an
  // unknown status becoming failed, would reopen the duplicate
  // dispatch path the pending claim exists to block. Any malformed
  // field makes the whole store corrupt and blocks dispatch.
  if (typeof data !== 'object' || Array.isArray(data)) return null;
  if (data.version !== 1) return null;
  if (!Array.isArray(data.mappings)) return null;
  const allowedKeys = new Set(['incidentId', 'status', 'issueId',
    'runId', 'attempts', 'trigger', 'breakClass', 'createdAt',
    'updatedAt', 'lastError', 'taskStatus']);
  const mappings = [];
  const seen = new Set();
  for (const item of data.mappings) {
    if (!item || typeof item !== 'object' || Array.isArray(item)) {
      return null;
    }
    if (Object.keys(item).some((key) => !allowedKeys.has(key))) {
      return null;
    }
    const incidentId = cleanId(item.incidentId);
    if (!incidentId || incidentId !== item.incidentId
      || seen.has(incidentId)) return null;
    seen.add(incidentId);
    if (!['pending', 'dispatched', 'failed'].includes(item.status)) {
      return null;
    }
    if (!Number.isSafeInteger(item.attempts) || item.attempts < 1
      || item.attempts >= Number.MAX_SAFE_INTEGER) {
      return null;
    }
    for (const key of ['issueId', 'runId']) {
      if (item[key] !== null && item[key] !== undefined
        && cleanId(item[key]) !== item[key]) return null;
    }
    for (const key of ['trigger', 'breakClass']) {
      if (typeof item[key] !== 'string' || !item[key]
        || item[key].length > 80) return null;
    }
    for (const key of ['createdAt', 'updatedAt']) {
      if (item[key] !== null && item[key] !== undefined
        && (typeof item[key] !== 'string'
          || Number.isNaN(Date.parse(item[key])))) return null;
    }
    for (const key of ['lastError', 'taskStatus']) {
      if (item[key] !== null && item[key] !== undefined
        && (typeof item[key] !== 'string' || item[key].length > 200)) {
        return null;
      }
    }
    mappings.push({
      incidentId,
      status: item.status,
      issueId: item.issueId ?? null,
      runId: item.runId ?? null,
      attempts: item.attempts,
      trigger: item.trigger,
      breakClass: item.breakClass,
      createdAt: item.createdAt ?? null,
      updatedAt: item.updatedAt ?? null,
      lastError: item.lastError ?? null,
      taskStatus: item.taskStatus ?? null,
    });
  }
  return mappings;
}

// Durable incident to issue to run mapping. A pending claim is written
// before Paperclip is called. If the process stops after Paperclip creates
// an issue but before completion is recorded, the pending claim blocks a
// duplicate and waits for reconciliation against the external reference.
export function createPaperclipMappingStore({
  path = null, initialState = null, onChange = null,
  snapshotStatus = null,
} = {}) {
  // Snapshot backing works as in the agent repair store: load once
  // through the seam, mark dirty on mutation, corrupt blocks all.
  // This proves mapping durability only. It is not a real Paperclip
  // connection and claims none.
  const snapshotBacked = typeof onChange === 'function';
  const loaded = snapshotBacked ? { status: 'empty', data: null }
    : loadControlsFile(path);
  const initial = snapshotBacked ? initialState : loaded.data;
  let mappings = loaded.status === 'corrupt'
    ? null : normaliseMappings(initial);
  if (initial && mappings === null) mappings = null;
  if (!initial && loaded.status !== 'corrupt') mappings = [];
  const status = mappings === null ? 'corrupt'
    : snapshotBacked ? (snapshotStatus || 'snapshot')
      : path ? 'durable' : 'memory';

  const persist = () => {
    if (snapshotBacked) {
      onChange(structuredClone({ version: 1, mappings }));
      return;
    }
    if (path) saveControlsFile(path, { version: 1, mappings });
  };
  const copy = (mapping) => (mapping ? { ...mapping } : null);

  return {
    get corrupt() { return mappings === null; },
    get status() { return status; },
    snapshot() {
      return mappings === null ? null
        : structuredClone({ version: 1, mappings });
    },
    get(incidentId) {
      if (mappings === null) return null;
      return copy(mappings.find((item) => item.incidentId === incidentId));
    },
    list() {
      return mappings === null ? [] : mappings.map(copy);
    },
    claim(incidentId, { trigger, breakClass, now = Date.now() } = {}) {
      if (mappings === null) {
        return { ok: false, error: 'paperclip_mapping_store_corrupt' };
      }
      const id = cleanId(incidentId);
      if (!id) return { ok: false, error: 'paperclip_incident_id_required' };
      const at = new Date(now).toISOString();
      const existing = mappings.find((item) => item.incidentId === id);
      if (existing && existing.status !== 'failed') {
        return { ok: true, claimed: false, mapping: copy(existing) };
      }
      if (existing) {
        if (existing.attempts >= Number.MAX_SAFE_INTEGER - 1) {
          return { ok: false,
            error: 'paperclip_mapping_attempts_exhausted' };
        }
        existing.status = 'pending';
        existing.issueId = null;
        existing.runId = null;
        existing.attempts += 1;
        existing.trigger = cleanLabel(trigger, existing.trigger);
        existing.breakClass = cleanLabel(breakClass, existing.breakClass);
        existing.updatedAt = at;
        existing.lastError = null;
        persist();
        return { ok: true, claimed: true, mapping: copy(existing) };
      }
      const mapping = {
        incidentId: id, status: 'pending', issueId: null, runId: null,
        attempts: 1, trigger: cleanLabel(trigger, 'unknown'),
        breakClass: cleanLabel(breakClass, 'unknown'),
        createdAt: at, updatedAt: at, lastError: null, taskStatus: null,
      };
      mappings.push(mapping);
      persist();
      return { ok: true, claimed: true, mapping: copy(mapping) };
    },
    complete(incidentId, { issueId, runId = null, now = Date.now() } = {}) {
      if (mappings === null) {
        return { ok: false, error: 'paperclip_mapping_store_corrupt' };
      }
      const mapping = mappings.find((item) => item.incidentId === incidentId);
      if (!mapping) return { ok: false, error: 'paperclip_mapping_missing' };
      mapping.status = 'dispatched';
      mapping.issueId = cleanId(issueId);
      mapping.runId = cleanId(runId);
      mapping.updatedAt = new Date(now).toISOString();
      mapping.lastError = null;
      mapping.taskStatus = 'queued';
      persist();
      return { ok: true, mapping: copy(mapping) };
    },
    updateTask(incidentId, { runId = null, taskStatus, now = Date.now() } = {}) {
      if (mappings === null) return { ok: false, error: 'paperclip_mapping_store_corrupt' };
      const mapping = mappings.find((item) => item.incidentId === incidentId);
      if (!mapping) return { ok: false, error: 'paperclip_mapping_missing' };
      if (runId) mapping.runId = cleanId(runId);
      mapping.taskStatus = cleanLabel(taskStatus, mapping.taskStatus || 'unknown');
      mapping.updatedAt = new Date(now).toISOString();
      persist();
      return { ok: true, mapping: copy(mapping) };
    },
    fail(incidentId, { error, now = Date.now() } = {}) {
      if (mappings === null) {
        return { ok: false, error: 'paperclip_mapping_store_corrupt' };
      }
      const mapping = mappings.find((item) => item.incidentId === incidentId);
      if (!mapping) return { ok: false, error: 'paperclip_mapping_missing' };
      mapping.status = 'failed';
      mapping.updatedAt = new Date(now).toISOString();
      mapping.lastError = cleanLabel(error, 'paperclip_unavailable');
      persist();
      return { ok: true, mapping: copy(mapping) };
    },
  };
}

// Fixed issue template. Only allowlisted evidence references enter the body.
// Free text task detail, subscriber identity, picks, codes, and secrets have
// no path into Paperclip task text.
export function buildPaperclipIssue(event = {}, {
  assignment,
  ceoAgentId = null,
} = {}) {
  const incidentId = cleanId(event.incidentId);
  if (!incidentId) throw new Error('Paperclip incident identifier is required.');
  const trigger = cleanLabel(assignment?.trigger || event.trigger, 'unknown');
  const severity = cleanLabel(assignment?.severity || event.severity, 'unknown');
  const breakClass = cleanLabel(
    assignment?.breakClass || event.breakClass, 'unknown');
  const stage = cleanLabel(event.stage, 'unknown');
  const gateResult = cleanLabel(event.gateResult, 'unknown');
  const affected = cleanCount(event.affectedFixtureCount);
  const directiveKind = ['notification', 'task', 'directive', 'incident']
    .includes(event.directiveKind) ? event.directiveKind : 'incident';
  const lines = [
    'God Mode ' + directiveKind + ' reference: ' + incidentId,
    'Assignee: Paperclip Chief Executive Officer when connected. Triage and delegate '
      + 'inside Paperclip. God Mode assigns no worker directly.',
    'God Mode evidence path: /operations/incidents/' + incidentId,
    'Trigger: ' + trigger,
    'Severity: ' + severity,
    'Break class: ' + breakClass,
    'Failed stage: ' + stage,
    'Gate result: ' + gateResult,
    'Affected fixture count: ' + (affected === null ? 'unknown' : affected),
    '',
    'Safe boundary: repair only the named break class. Stop and escalate '
      + 'to Peter if the work crosses a boundary.',
    'Forbidden touches: ' + FORBIDDEN_TOUCHES.join(', ') + '.',
    'Required proof: add a regression test that fails before the fix, '
      + 'fix at cause, pass the exact head gate, merge, deploy merged code, '
      + 'and prove health before God Mode closes the incident.',
    'Review: the Chief Executive Officer assigns an independent reviewer. '
      + 'Ask whether this is as simple as it can be, then simplify once '
      + 'more if it can.',
    'Backend access: named GOAT Model Context Protocol tools only. No raw '
      + 'shell, database, Docker, arbitrary command, credential, money '
      + 'movement, or standing rule change. The Chief Executive Officer '
      + 'may ship and deploy an allowed repair automatically only after '
      + 'independent review, exact head gate, tests, and health proof, '
      + 'with a Slack notice to Peter. Boundary, money, credential, and '
      + 'standing rule work stops and waits for Peter.',
    'Data rule: evidence by reference only. Do not request or record '
      + 'subscriber identity, picks, codes, credentials, or secrets.',
    '',
    'Slim instructions:',
    ...SLIM_AGENT_INSTRUCTIONS.map((line) => '- ' + line),
  ];
  return {
    title: `God Mode ${directiveKind} ${incidentId}`,
    description: lines.join('\n'),
    externalRef: incidentId,
    labels: ['god-mode', `kind:${directiveKind}`, `trigger:${trigger}`,
      `severity:${severity}`, `break-class:${breakClass}`],
    assigneeAgentId: cleanId(ceoAgentId),
    assigneeRole: 'ceo',
    triage: {
      owner: 'paperclip_ceo',
      delegateInsidePaperclip: true,
      independentReviewRequired: true,
      simplicityFollowUp: true,
    },
  };
}

export function buildPaperclipStatus({
  configured = false,
  dashboard = null,
  lastSyncAt = null,
  now = Date.now(),
  staleAfterMs = 5 * 60 * 1000,
  mappingCount = 0,
  companyId = 'goat-company',
  tasks = [],
} = {}) {
  const company = cleanId(companyId) || 'goat-company';
  const syncMs = lastSyncAt ? Date.parse(lastSyncAt) : NaN;
  const fresh = Number.isFinite(syncMs) && now - syncMs <= staleAfterMs;
  const state = !configured ? 'not_configured'
    : !dashboard?.ok ? 'unknown'
      : fresh ? 'available' : 'stale';
  return {
    state,
    configured: Boolean(configured),
    defaultDriver: PAPERCLIP_DEFAULT_DRIVER,
    dispatchEnabled: false,
    readOnly: true,
    source: 'paperclip',
    notifications: 'off',
    directiveAssignee: 'paperclip_ceo_when_connected',
    dispatcherContinues: true,
    intakeStops: false,
    standaloneExecutor: 'herdr_repair_agent',
    connectedExecutor: 'paperclip_ceo',
    lease: 'single_execution_lease_per_task',
    taskCreationDefault: 'off',
    deployment: PAPERCLIP_GOAT_DEPLOYMENT_CONTRACT,
    goatMcp: {
      reachability: 'paperclip_stack_only_never_public',
      writePolicyDefault: 'ask_first',
      destructivePolicyDefault: 'off',
      shipDeployAuthority: 'ceo_allowed_repairs_after_review_gate_tests_health_slack_notice',
    },
    owners: PAPERCLIP_FUNCTION_OWNERS,
    deepLinks: {
      company: `/companies/${company}`,
      tasks: `/companies/${company}/issues`,
      approvals: `/companies/${company}/approvals`,
      budgets: `/companies/${company}/budgets`,
    },
    tasks,
    mappingCount: cleanCount(mappingCount) ?? 0,
    agents: dashboard?.ok ? cleanCount(dashboard.agents) : null,
    taskCount: dashboard?.ok ? cleanCount(dashboard.tasks) : null,
    pendingApprovals: dashboard?.ok
      ? cleanCount(dashboard.pendingApprovals) : null,
    budgetIncidents: dashboard?.ok
      ? cleanCount(dashboard.budgetIncidents) : null,
    lastSyncAt: Number.isFinite(syncMs)
      ? new Date(syncMs).toISOString() : null,
    note: !configured
      ? 'Paperclip is not set up yet. Standalone Herdr repair executes itself and Paperclip task creation defaults off.'
      : state === 'available'
        ? 'Read-only Paperclip sync is fresh. Dispatch still needs its own proof.'
        : 'Paperclip state is unknown or stale, never healthy by assumption.',
  };
}

export async function dispatchRepairViaPaperclip(event = {}, {
  client = null,
  mappingStore = createPaperclipMappingStore(),
  driverConfig = {},
  ceoAgentId = null,
  auditStore = null,
  notify = null,
  claimBarrier = null,
  now = Date.now(),
} = {}) {
  const assignment = classifyRepair(event);
  const taskClass = assignment.ok
    ? assignment.breakClass : (event.breakClass || 'unknown');
  const driver = resolveDispatchDriver(taskClass, driverConfig);
  const audit = (action, detail) => auditStore?.append?.({
    at: new Date(now).toISOString(),
    actor: 'paperclip-dispatch',
    role: 'system',
    action,
    target: cleanId(event.incidentId) || 'paperclip',
    reason: 'Paperclip dispatch decision recorded for God Mode.',
    detail,
  });

  if (driver !== 'paperclip') {
    audit('agents.paperclip_dispatch_held', { driver, taskClass });
    return { ok: false, driver, assignment,
      stage: 'task_creation_held_seam',
      error: 'paperclip_dispatch_not_enabled' };
  }
  if (!assignment.ok) {
    audit('agents.paperclip_dispatch_refused', {
      error: assignment.error,
      refusedTouch: assignment.refusedTouch || null,
    });
    return { ok: false, driver, assignment, needsPeterApproval: true,
      stage: 'refused_before_dispatch' };
  }
  const incidentId = cleanId(event.incidentId);
  if (!incidentId) {
    return { ok: false, driver, assignment,
      error: 'paperclip_incident_id_required',
      stage: 'incident_id_required' };
  }
  if (!client || typeof client.createIssue !== 'function') {
    return { ok: false, driver, assignment,
      error: 'paperclip_client_not_configured',
      stage: 'not_configured' };
  }

  const claim = mappingStore.claim(incidentId, {
    trigger: assignment.trigger,
    breakClass: assignment.breakClass,
    now,
  });
  if (!claim.ok) {
    audit('agents.paperclip_dispatch_refused', { error: claim.error });
    return { ok: false, driver, assignment, error: claim.error,
      stage: 'mapping_store_blocked' };
  }
  if (!claim.claimed) {
    audit('agents.paperclip_duplicate_refused', {
      issueId: claim.mapping.issueId,
      status: claim.mapping.status,
    });
    return { ok: claim.mapping.status === 'dispatched', driver, assignment,
      mapping: claim.mapping, stage: 'duplicate_refused' };
  }

  // Durable claim barrier. In snapshot mode the claim only marks
  // the snapshot dirty, so the caller awaits the version guarded
  // commit here, before any external call. A failed commit refuses
  // dispatch and the client is never called, because an external
  // issue without a durable pending claim could dispatch twice
  // after a crash. The pending claim stays in memory and blocks a
  // duplicate in this process.
  if (typeof claimBarrier === 'function') {
    try {
      await claimBarrier(claim.mapping);
    } catch (error) {
      audit('agents.paperclip_dispatch_refused',
        { error: 'paperclip_claim_commit_failed' });
      return { ok: false, driver, assignment,
        error: 'paperclip_claim_commit_failed',
        mapping: claim.mapping, stage: 'claim_commit_failed' };
    }
  }
  const issue = buildPaperclipIssue(event, { assignment, ceoAgentId });
  const created = await client.createIssue(issue);
  if (!created?.ok) {
    const error = cleanLabel(created?.error, 'paperclip_unavailable');
    const failed = mappingStore.fail(incidentId, { error, now });
    audit('agents.paperclip_dispatch_failed', { error });
    return { ok: false, driver, assignment, error,
      mapping: failed.mapping || claim.mapping,
      stage: error === 'paperclip_auth_refused'
        ? 'auth_refused' : 'paperclip_unavailable' };
  }

  const completed = mappingStore.complete(incidentId, {
    issueId: created.issueId, runId: created.runId, now,
  });
  audit('agents.paperclip_dispatched', {
    issueId: created.issueId,
    runId: created.runId || null,
    status: created.status || 'queued',
    assigneeRole: issue.assigneeRole,
  });
  if (typeof notify === 'function') {
    await notify({
      section: 'agents', channel: 'slack', severity: assignment.severity,
      summary: 'Directive sent to the Paperclip Chief Executive Officer for triage.',
      soundSection: 'agents',
    });
  }
  return { ok: true, driver, assignment,
    mapping: completed.mapping, issueId: created.issueId,
    runId: created.runId || null, status: created.status || 'queued',
    stage: 'dispatched', mergeRule: 'exact_head_gate_pass_only',
    queueDiscipline: 'serial_named_order' };
}


// Read-only window sync. Paperclip owns task state. God Mode stores only the
// incident mapping and the last synced task status, never the task thread.
// A failed sync keeps the last mapping visible and marks it stale.
export async function syncPaperclipWindow({
  client = null,
  mappingStore = createPaperclipMappingStore(),
  companyId = 'goat-company',
  now = Date.now(),
  cursor = null,
} = {}) {
  const company = cleanId(companyId) || 'goat-company';
  const taskRows = (freshness) => mappingStore.list()
    .filter((mapping) => mapping.issueId)
    .map((mapping) => ({
      incidentId: mapping.incidentId,
      issueId: mapping.issueId,
      runId: mapping.runId,
      status: mapping.taskStatus || mapping.status,
      freshness,
      updatedAt: mapping.updatedAt,
      deepLink: `/companies/${company}/issues/${mapping.issueId}`,
    }));
  if (!client) {
    return { ...buildPaperclipStatus({ configured: false, companyId: company,
      mappingCount: mappingStore.list().length, tasks: taskRows('stale'), now }),
      cursor };
  }
  const dashboard = await client.dashboard();
  if (!dashboard?.ok) {
    return { ...buildPaperclipStatus({ configured: true, dashboard,
      companyId: company, mappingCount: mappingStore.list().length,
      tasks: taskRows('stale'), now }), cursor,
      error: dashboard?.error || 'paperclip_unavailable' };
  }
  const [approvals, costs, activity] = await Promise.all([
    typeof client.approvals === 'function' ? client.approvals() : { ok: false },
    typeof client.costs === 'function' ? client.costs() : { ok: false },
    typeof client.activity === 'function' ? client.activity(cursor) : { ok: false },
  ]);
  for (const mapping of mappingStore.list()) {
    if (!mapping.issueId || typeof client.getIssue !== 'function') continue;
    const issue = await client.getIssue(mapping.issueId);
    if (issue?.ok) {
      mappingStore.updateTask(mapping.incidentId, {
        runId: issue.runId, taskStatus: issue.status, now,
      });
    }
  }
  const lastSyncAt = new Date(now).toISOString();
  return { ...buildPaperclipStatus({
      configured: true,
      dashboard: { ...dashboard,
        pendingApprovals: approvals?.ok ? approvals.pending : dashboard.pendingApprovals,
        budgetIncidents: costs?.ok ? costs.budgetIncidents : dashboard.budgetIncidents },
      lastSyncAt, now, companyId: company,
      mappingCount: mappingStore.list().length,
      tasks: taskRows('fresh'),
    }),
    activityEvents: activity?.ok ? activity.events : null,
    cursor: activity?.ok ? activity.cursor : cursor };
}

export async function injectedPaperclipProof() {
  const client = createFakePaperclipClient();
  const store = createPaperclipMappingStore();
  const baseEvent = {
    incidentId: 'incident-proof-presentation',
    trigger: 'dashboard_injected_failure',
    breakClass: 'presentation',
    action: 'fix_joining_plumbing',
    stage: 'report',
    affectedFixtureCount: 1,
    gateResult: 'failed',
  };
  const held = await dispatchRepairViaPaperclip(baseEvent, {
    client, mappingStore: store,
  });
  const dispatched = await dispatchRepairViaPaperclip(baseEvent, {
    client, mappingStore: store,
    driverConfig: { presentation: 'paperclip' },
  });
  const duplicate = await dispatchRepairViaPaperclip(baseEvent, {
    client, mappingStore: store,
    driverConfig: { presentation: 'paperclip' },
  });
  const refused = await dispatchRepairViaPaperclip(
    { ...baseEvent, incidentId: 'incident-proof-oracle',
      touches: ['oracle_code'] },
    { client, mappingStore: store,
      driverConfig: { presentation: 'paperclip' } });
  const down = await dispatchRepairViaPaperclip(
    { ...baseEvent, incidentId: 'incident-proof-down' },
    { client: createFakePaperclipClient({ mode: 'down' }),
      mappingStore: createPaperclipMappingStore(),
      driverConfig: { presentation: 'paperclip' } });
  const issuesCreated = client.calls
    .filter((call) => call.method === 'createIssue').length;
  return {
    ok: held.stage === 'task_creation_held_seam'
      && dispatched.ok && duplicate.stage === 'duplicate_refused'
      && !refused.ok && issuesCreated === 1
      && down.error === 'paperclip_unavailable',
    defaultDriver: PAPERCLIP_DEFAULT_DRIVER,
    heldStage: held.stage,
    dispatchedStage: dispatched.stage,
    duplicateStage: duplicate.stage,
    forbiddenCreatedIssue: issuesCreated !== 1,
    downState: down.error,
    issuesCreated,
  };
}
