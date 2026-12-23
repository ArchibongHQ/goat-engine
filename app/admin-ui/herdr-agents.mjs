// Herdr managed agents console for the God Mode dashboard.
//
// Peter ordered this section on 21 December 2026 from two
// screenshots. The first screenshot showed an agents panel with
// tokens used today, one row per agent with its plan, and session
// and weekly allowance bars with reset times. The second showed a
// working flow built on a terminal agent manager with the agent
// kinds named agy, codex, and claude, slim agent instructions,
// child-like prompts, a simplicity follow-up on everything,
// independent review on most things, and maximum ambition.
//
// Herdr is the session manager. Official documentation read on
// 21 December 2026 says the Herdr terminal program keeps real
// agent terminals in a background server, detects whether each
// agent is working, blocked, done, idle, or unknown, and exposes
// a command line interface and a local socket application
// programming interface over the same control surface. Supported
// agent kinds include agy, claude, codex, gemini, kimi, and
// muse. The app, the core runtime, and the terminal program are
// open source under the Apache licence version two. The socket
// is local to the machine and the current user account, which is
// why this dashboard never exposes it directly. The dashboard
// server calls the Herdr command line program with argument
// arrays and no shell, checks role based access first, and
// writes an audit entry for every view and action.
//
// Nothing here buys anything, holds a credential, or calls a
// model. Token Pass figures come from model receipts joined by
// the caller. Until Peter approves the Token Pass purchase, the
// allowance view reads not purchased with the planned shares
// shown, never invented usage.
import { execFile } from 'node:child_process';
import { assignRepair, escalateRepair } from './auto-repair-router.mjs';
import { REPAIR_DUAL_MODE } from './repair-controller.mjs';

export const SUPPORTED_AGENT_KINDS = Object.freeze([
  'agy', 'claude', 'codex', 'gemini', 'kimi', 'muse', 'pi',
  'cursor', 'devin', 'cline', 'opencode', 'copilot', 'grok',
  'hermes', 'qwen', 'amp', 'droid', 'kilo', 'kiro', 'letta',
  'maki', 'mastracode', 'omp', 'qodercli',
]);

export { REPAIR_DUAL_MODE };

export const AGENT_STATES = Object.freeze([
  'working', 'blocked', 'done', 'idle', 'unknown',
]);

// Slim agent instructions. Every worker and reviewer prompt
// carries this short block instead of a long instruction file,
// exactly as the flow Peter showed prescribes.
export const SLIM_AGENT_INSTRUCTIONS = Object.freeze([
  'Read the task. Do the smallest thing that fully solves it.',
  'Use maximum ambition on the outcome and minimum complexity in the method.',
  'Never invent data, prices, picks, or proof. Name missing facts as missing.',
  'Never touch Oracle code, Arbiter behaviour, bans, slip fences, Free Trial value, money, or credentials.',
  'Write failing tests first, fix at cause, and never weaken a test to get green.',
  'Report recorded, built, merged, live, delivered, and proven separately.',
  'Finish by asking yourself whether this is as simple as it can be, then simplify once more.',
]);

// Child-like prompt templates. Short plain sentences, one job
// per prompt, with the simplicity follow-up built in.
export const PROMPT_TEMPLATES = Object.freeze({
  worker: 'Please fix this one thing. {task} '
    + 'First show me the test that fails. Then fix the cause. '
    + 'Then show me the test passing. '
    + 'Is this as simple as it can be? Make it simpler if you can.',
  reviewer: 'Please review this work like a careful friend. {task} '
    + 'Check the tests yourself. Look for anything invented, '
    + 'anything too complex, and anything that breaks a standing rule. '
    + 'Is this as simple as it can be? Say plainly what must change.',
  repair: 'Something broke. {task} '
    + 'Find why it broke. Fix only the cause. Add a test so it cannot break the same way again. '
    + 'Is this as simple as it can be?',
  simplicity: 'Is this as simple as it can be? '
    + 'Remove anything that is not needed. Keep every safety check.',
});

// Default model routing per job class, from the approved
// routing policy. The router changes models automatically on
// low confidence, checker disagreement, allowance pressure, cap,
// error, or timeout. No human chooses a model per call.
export const MODEL_ROUTES = Object.freeze({
  subscriber_chat: { model: 'helium', checker: null,
    fallback: ['flash', 'template', 'flash-lite-labelled'] },
  arbiter_fact_check: { model: 'glm-5.3', checker: 'kimi-k3.1-pro',
    fallback: ['deterministic_scorecard'] },
  verifier_reshaping: { model: 'ergo', checker: 'numeric_grounding',
    fallback: ['deepseek-v4.1-flash', 'deterministic'] },
  gap_filling: { model: 'glm-5.3', checker: 'provenance_gate',
    fallback: ['deepseek-v4.1-flash', 'honest_missing'] },
  news_reshaping: { model: 'glm-5.3-flash', checker: 'freshness_gate',
    fallback: ['deepseek-v4.1-flash', 'unclassified'] },
  failure_loop_maker: { model: 'glm-5.3', checker: 'kimi-k3.1-pro',
    fallback: ['defer_next_window'] },
  report_writing: { model: 'deepseek-v4.1-flash',
    checker: 'numeric_grounding', fallback: ['template_prose'] },
  coding: { model: 'glm-5.3', checker: 'independent_reviewer',
    fallback: ['defer_next_window'] },
  auto_repair: { model: 'glm-5.3', checker: 'kimi-k3.1-pro',
    fallback: ['deterministic_code', 'peter'] },
});

// Window budget shares protecting board path work. Coding takes
// only leftover allowance. Shares are starting values from the
// routing plan and change only with Peter approval.
export const WINDOW_BUDGET_SHARES = Object.freeze({
  board_path: 50, chat_overflow: 20, failure_loop: 20,
  report_writing: 10, coding: 0,
});

const num = (v) => (typeof v === 'number' && Number.isFinite(v) ? v : null);
const clampPercent = (v) => {
  const n = num(v);
  return n === null ? null : Math.max(0, Math.min(100, Math.round(n)));
};

export function allowanceBar({ used = null, limit = null,
  percentUsed = null, resetsAt = null, now = Date.now() } = {}) {
  const usedNumber = num(used);
  const limitNumber = num(limit);
  const percent = percentUsed !== null && percentUsed !== undefined
    ? clampPercent(percentUsed)
    : (usedNumber !== null && limitNumber > 0
      ? clampPercent((usedNumber / limitNumber) * 100) : null);
  const resetMs = resetsAt ? Date.parse(resetsAt) : NaN;
  const resetInMinutes = Number.isFinite(resetMs)
    ? Math.max(0, Math.round((resetMs - now) / 60000)) : null;
  return {
    used: usedNumber, limit: limitNumber, percentUsed: percent,
    percentRemaining: percent === null ? null : 100 - percent,
    resetsAt: Number.isFinite(resetMs) ? new Date(resetMs).toISOString() : null,
    resetInMinutes,
    resetLabel: resetInMinutes === null ? 'unknown'
      : resetInMinutes >= 1440
        ? `${Math.floor(resetInMinutes / 1440)}d ${Math.floor((resetInMinutes % 1440) / 60)}h`
        : resetInMinutes >= 60
          ? `${Math.floor(resetInMinutes / 60)}h ${resetInMinutes % 60}m`
          : `${resetInMinutes}m`,
    state: percent === null ? 'unknown'
      : percent >= 100 ? 'exhausted' : percent >= 80 ? 'tight' : 'available',
  };
}

function normaliseAgent(agent = {}, receipts = [], now = Date.now()) {
  const name = String(agent.name || agent.paneId || agent.pane_id || 'unnamed')
    .slice(0, 64);
  const kind = String(agent.kind || agent.agent || agent.label || 'unknown')
    .toLowerCase().slice(0, 32);
  const state = AGENT_STATES.includes(agent.state || agent.status)
    ? (agent.state || agent.status) : 'unknown';
  const mine = receipts.filter((r) => r?.agent === name || r?.model === kind);
  const tokensToday = mine.reduce((sum, r) => sum + (num(r?.tokens) || 0), 0);
  return {
    name, kind, state,
    role: agent.role || null,
    plan: agent.plan || null,
    paneId: agent.paneId || agent.pane_id || null,
    workspaceId: agent.workspaceId || agent.workspace_id || null,
    task: agent.task ? String(agent.task).slice(0, 160) : null,
    tokensToday: mine.length ? tokensToday : num(agent.tokensToday),
    session: allowanceBar({ ...(agent.session || {}), now }),
    weekly: allowanceBar({ ...(agent.weekly || {}), now }),
    needsPeter: state === 'blocked',
  };
}

// The dedicated agents section payload. Every figure names its
// source. Missing Herdr, missing receipts, and an unpurchased
// Token Pass read as missing or not purchased, never green and
// never invented.
export function buildAgentsConsole({
  herdr = null, agents = [], receipts = [], tokenPass = null,
  repairQueue = [], dailyRepairScore = null, repairState = null,
  repairControl = null,
  evaluations = null, now = Date.now(),
} = {}) {
  const rows = (Array.isArray(agents) ? agents : [])
    .map((agent) => normaliseAgent(agent, receipts, now));
  const tokensFromReceipts = receipts.reduce(
    (sum, r) => sum + (num(r?.tokens) || 0), 0);
  const tokensFromAgents = rows.reduce(
    (sum, r) => sum + (num(r.tokensToday) || 0), 0);
  const pass = tokenPass || { state: 'not_purchased' };
  return {
    section: 'agents',
    herdr: herdr ? {
      state: herdr.state || 'unknown',
      version: herdr.version || null,
      session: herdr.session || 'default',
      socket: 'local user socket, never exposed by the dashboard',
      licence: 'Apache licence version two',
      note: herdr.note || 'Herdr manages every worker and reviewer session.',
    } : {
      state: 'not_installed_or_not_running', version: null,
      session: 'default',
      socket: 'local user socket, never exposed by the dashboard',
      licence: 'Apache licence version two',
      note: 'Herdr is not answering on this machine yet. '
        + 'Install and start it, then this section manages live sessions. '
        + 'Nothing here pretends an agent is running.',
    },
    tokensToday: receipts.length ? tokensFromReceipts
      : (rows.some((r) => r.tokensToday !== null) ? tokensFromAgents : null),
    tokensSource: receipts.length ? 'model receipts'
      : rows.some((r) => r.tokensToday !== null) ? 'agent reports' : 'missing',
    agents: rows,
    counts: {
      total: rows.length,
      working: rows.filter((r) => r.state === 'working').length,
      blocked: rows.filter((r) => r.state === 'blocked').length,
      done: rows.filter((r) => r.state === 'done').length,
      idle: rows.filter((r) => r.state === 'idle').length,
      unknown: rows.filter((r) => r.state === 'unknown').length,
    },
    tokenPass: {
      state: pass.state || 'unknown',
      plan: pass.plan || 'Token Pass alone, five dollars per month, '
        + 'awaiting Peter purchase decision',
      sessionWindow: allowanceBar({
        used: pass.windowUsed, limit: pass.windowLimit,
        percentUsed: pass.windowPercentUsed,
        resetsAt: pass.windowResetsAt, now }),
      monthly: allowanceBar({
        used: pass.monthlyUsed, limit: pass.monthlyLimit,
        percentUsed: pass.monthlyPercentUsed,
        resetsAt: pass.monthlyResetsAt, now }),
      windowCapPercent: 20,
      budgetShares: WINDOW_BUDGET_SHARES,
      burnRatePerHour: num(pass.burnRatePerHour),
      cappedFallbacks: num(pass.cappedFallbacks),
      credentialRule: 'Token Pass scoped key in Secure Vault only. '
        + 'A capped key stops with no paid fallback and no overage.',
      note: pass.state === 'active'
        ? 'Allowance joined from model receipts.'
        : 'Not purchased yet. Monitoring is ready before purchase, '
          + 'and no spend happens from this section.',
    },
    repairControl: repairControl || {
      mode: 'standalone', dispatcher: REPAIR_DUAL_MODE.dispatcher,
      intakeStops: false, contract: REPAIR_DUAL_MODE,
    },
    // Compatibility field for older readers. The value is the dual-mode
    // contract.
    agentManagement: repairControl || {
      mode: 'standalone', dispatcher: REPAIR_DUAL_MODE.dispatcher,
      intakeStops: false, contract: REPAIR_DUAL_MODE,
    },
    dailyRepairScore: dailyRepairScore || {
      day: null, timeZone: 'Africa/Lagos', detected: null,
      assigned: null, repaired: null, testsPassed: null,
      refused: null, failed: null, rolledBack: null, escalated: null,
      note: 'Daily repair score is unknown until the audit record joins.',
    },
    repairState: repairState || { status: 'memory', durable: false },
    repairQueue: (Array.isArray(repairQueue) ? repairQueue : []).map((item) => ({
      id: item.id || null,
      queuePosition: item.queuePosition ?? null,
      trigger: item.trigger || null,
      severity: item.severity || null,
      breakClass: item.breakClass || null,
      action: item.action || null,
      target: item.target ? String(item.target).slice(0, 160) : null,
      state: item.state || 'queued',
      gateState: item.gateState || 'pending_exact_head_gate',
      rollbackState: item.rollbackState || 'available',
      needsPeterApproval: Boolean(item.needsPeterApproval),
      mode: item.mode || null, executor: item.executor || item.owner || null,
      leaseState: item.leaseState || null,
      acknowledgedAt: item.acknowledgedAt || null,
      escalation: item.escalation || null,
      attempts: item.attempts || 0,
      createdAt: item.createdAt || null,
      updatedAt: item.updatedAt || null,
    })),
    modelRoutes: MODEL_ROUTES,
    dispatchBoard: repairQueue.map((item) => ({
      trigger: item.trigger || null,
      severity: item.severity || null,
      breakClass: item.breakClass || null,
      worker: item.worker || item.model || null,
      reviewer: item.reviewer || item.checker || null,
      state: item.state || 'queued',
      target: item.target ? String(item.target).slice(0, 120) : null,
      needsPeterApproval: Boolean(item.needsPeterApproval),
    })),
    flow: {
      instructions: SLIM_AGENT_INSTRUCTIONS,
      templates: PROMPT_TEMPLATES,
      simplicityFollowUp: 'asked on everything',
      independentReview: 'required on most things, always for code, '
        + 'repair, money facing, and rule touching work',
      ambition: 'maximum ambition on outcome, minimum complexity in method',
    },
    notifications: {
      pushChannel: 'slack_only',
      sound: 'per individual user and per section under role based '
        + 'access control, never global',
      section: 'agents',
    },
    evaluations: evaluations ? {
      state: evaluations.state || 'joined',
      note: evaluations.note
        || 'Worker and reviewer outcomes score in the evaluations section.',
    } : {
      state: 'joined_by_dashboard',
      note: 'Worker and reviewer outcomes score in the evaluations section.',
    },
    identityHiddenByDefault: true,
    access: {
      owner: 'The Owner, also called Master Admin, has unfettered '
        + 'access to the agents section and every audience view, '
        + 'assigns what an admin sees and does, and every owner '
        + 'view and action still writes an audit trail entry.',
      nonOwner: 'Viewer and support are refused. Operator may view '
        + 'and operate. Admin administer and export need an owner '
        + 'assignment with automatic expiry and recertification.',
    },
  };
}

// Worker and reviewer pairing. The worker kind and reviewer kind
// differ so review is independent. Simplicity follow-up is
// always asked. Independent review is required on most things
// and always where code, repair, money, or rules are touched.
const PAIRINGS = Object.freeze({
  coding: { workerKind: 'agy', reviewerKind: 'codex' },
  joining_plumbing_code: { workerKind: 'agy', reviewerKind: 'codex' },
  analysis_failure: { workerKind: 'claude', reviewerKind: 'codex' },
  presentation: { workerKind: 'agy', reviewerKind: 'claude' },
  subscriber_facing: { workerKind: 'claude', reviewerKind: 'codex' },
  deterministic: { workerKind: 'deterministic_code', reviewerKind: 'codex' },
});

export function assignWorkerReview({ taskClass = 'coding',
  task = '', touches = [] } = {}) {
  const pairing = PAIRINGS[taskClass] || PAIRINGS.coding;
  const ruleTouching = touches.some((t) => [
    'oracle_code', 'arbiter_behaviour', 'money_movement',
    'credentials', 'standing_rule',
  ].includes(t));
  const reviewRequired = taskClass !== 'deterministic' || ruleTouching;
  const fill = (template) => template.replace('{task}',
    String(task).slice(0, 2000));
  return {
    taskClass,
    workerKind: pairing.workerKind,
    reviewerKind: pairing.reviewerKind,
    independent: pairing.workerKind !== pairing.reviewerKind,
    simplicityFollowUp: true,
    reviewRequired,
    needsPeterApproval: ruleTouching,
    instructions: SLIM_AGENT_INSTRUCTIONS,
    workerPrompt: fill(PROMPT_TEMPLATES.worker),
    reviewerPrompt: fill(PROMPT_TEMPLATES.reviewer),
    simplicityPrompt: PROMPT_TEMPLATES.simplicity,
  };
}

const SAFE_NAME = /^[a-z][a-z0-9_-]{0,31}$/;
export function agentName(prefix, seed) {
  const clean = `${prefix}-${String(seed || 'task')}`
    .toLowerCase().replace(/[^a-z0-9_-]+/g, '-')
    .replace(/^-+|-+$/g, '').slice(0, 32);
  const name = /^[a-z]/.test(clean) ? clean : `a-${clean}`.slice(0, 32);
  return SAFE_NAME.test(name) ? name : 'agent-task';
}

function parseJson(text) {
  try { return JSON.parse(text); } catch { return null; }
}

// Herdr command line client. Argument arrays only, never a
// shell, so a task title can never become a command. Every
// method names its failure instead of inventing success.
export function createHerdrClient({
  binary = process.env.HERDR_BIN || 'herdr',
  session = process.env.HERDR_SESSION || null,
  timeoutMs = 30000,
  execFileImpl = execFile,
} = {}) {
  const run = (args) => new Promise((resolve) => {
    const full = session ? ['--session', session, ...args] : args;
    execFileImpl(binary, full, { timeout: timeoutMs, shell: false },
      (error, stdout, stderr) => {
        if (error) {
          resolve({ ok: false,
            error: error.code === 'ENOENT' ? 'herdr_not_installed'
              : 'herdr_command_failed',
            detail: String(stderr || error.message || '').slice(0, 300),
            args: full });
          return;
        }
        const parsed = parseJson(String(stdout || '').trim());
        resolve({ ok: true, result: parsed?.result ?? parsed,
          raw: parsed ? null : String(stdout || '').slice(0, 500) });
      });
  });
  return {
    status: () => run(['status', 'server']),
    version: () => run(['--version']),
    snapshot: () => run(['api', 'snapshot']),
    listAgents: () => run(['agent', 'list']),
    listWorkspaces: () => run(['workspace', 'list']),
    createWorkspace: ({ cwd, label }) => run([
      'workspace', 'create', ...(cwd ? ['--cwd', cwd] : []),
      ...(label ? ['--label', label] : []), '--no-focus']),
    createTab: ({ workspaceId, cwd, label }) => run([
      'tab', 'create', ...(workspaceId ? ['--workspace', workspaceId] : []),
      ...(cwd ? ['--cwd', cwd] : []),
      ...(label ? ['--label', label] : []), '--no-focus']),
    splitPane: ({ paneId, direction = 'right', cwd }) => run([
      'pane', 'split', paneId, '--direction', direction,
      ...(cwd ? ['--cwd', cwd] : []), '--no-focus']),
    startAgent: ({ name, kind, paneId }) => {
      if (!SAFE_NAME.test(name)) {
        return Promise.resolve({ ok: false, error: 'invalid_agent_name' });
      }
      if (!SUPPORTED_AGENT_KINDS.includes(kind)) {
        return Promise.resolve({ ok: false, error: 'unsupported_agent_kind', kind });
      }
      return run(['agent', 'start', name, '--kind', kind, '--pane', paneId]);
    },
    promptAgent: ({ target, text }) => run(['agent', 'prompt', target, text]),
    waitAgent: ({ target, until = ['idle', 'done', 'blocked'],
      timeoutMs: waitMs } = {}) => run([
      'agent', 'wait', target,
      ...until.flatMap((state) => ['--until', state]),
      ...(waitMs ? ['--timeout', String(waitMs)] : [])]),
    readAgent: ({ target, lines = 80 }) => run([
      'agent', 'read', target, '--source', 'recent',
      '--lines', String(lines)]),
    integrationStatus: () => run(['integration', 'status']),
  };
}

const pickId = (result, paths) => {
  for (const path of paths) {
    let value = result;
    for (const key of path) value = value?.[key];
    if (typeof value === 'string' && value) return value;
  }
  return null;
};

// Auto-repair dispatch through Herdr. The repair router decides
// whether the break may be repaired automatically and which
// model class owns it. Herdr then manages the real worker and
// reviewer sessions in panes. A forbidden touch refuses before
// any pane opens and waits for Peter. Slack is the only push
// channel and sound stays section scoped through the caller
// notification router.
export async function dispatchRepairViaHerdr(event = {}, {
  client, auditStore = null, notify = null, cwd = null, now = Date.now(),
} = {}) {
  const assignment = assignRepair(event);
  const audit = (action, detail) => auditStore?.append?.({
    at: new Date(now).toISOString(), actor: 'herdr-agents',
    role: 'system', action,
    target: assignment?.target || event.target || 'agents',
    reason: 'Herdr managed worker and reviewer dispatch recorded.',
    detail,
  });
  if (!assignment.ok) {
    audit('agents.dispatch_refused', { error: assignment.error,
      refusedTouch: assignment.refusedTouch || null });
    return { ok: false, assignment, needsPeterApproval: true,
      stage: 'refused_before_dispatch' };
  }
  const pairing = assignWorkerReview({
    taskClass: assignment.breakClass,
    task: event.task || `${event.trigger} on ${event.target || 'GOAT'}`,
    touches: event.touches || [],
  });
  audit('agents.dispatch_assigned', { trigger: assignment.trigger,
    severity: assignment.severity, model: assignment.model,
    checker: assignment.checker, workerKind: pairing.workerKind,
    reviewerKind: pairing.reviewerKind });
  if (!client) {
    return { ok: false, error: 'herdr_client_not_supplied',
      assignment, pairing, stage: 'assigned_not_dispatched' };
  }
  const label = agentName('repair', event.target || event.trigger);
  const workspace = await client.createWorkspace({ cwd, label });
  if (!workspace.ok) {
    audit('agents.dispatch_failed', { error: workspace.error });
    return { ok: false, error: workspace.error, assignment, pairing,
      stage: 'workspace_failed' };
  }
  const workspaceId = pickId(workspace.result, [
    ['workspace', 'workspace_id'], ['workspace_id']]);
  const rootPaneId = pickId(workspace.result, [
    ['root_pane', 'pane_id'], ['rootPane', 'pane_id'], ['pane_id']]);
  if (!rootPaneId) {
    return { ok: false, error: 'herdr_root_pane_missing',
      assignment, pairing, workspaceId, stage: 'workspace_failed' };
  }
  let reviewerPaneId = null;
  if (pairing.reviewRequired
    && pairing.reviewerKind !== 'deterministic_code') {
    const split = await client.splitPane({ paneId: rootPaneId, cwd });
    if (!split.ok) {
      return { ok: false, error: split.error, assignment, pairing,
        workspaceId, stage: 'reviewer_pane_failed' };
    }
    reviewerPaneId = pickId(split.result, [
      ['pane', 'pane_id'], ['pane_id'], ['result', 'pane', 'pane_id']]);
  }
  const workerName = agentName('worker', event.target || event.trigger);
  const reviewerName = agentName('reviewer', event.target || event.trigger);
  if (pairing.workerKind !== 'deterministic_code') {
    const started = await client.startAgent({
      name: workerName, kind: pairing.workerKind, paneId: rootPaneId });
    if (!started.ok) {
      audit('agents.dispatch_failed', { error: started.error,
        workerKind: pairing.workerKind });
      return { ok: false, error: started.error, assignment, pairing,
        workspaceId, stage: 'worker_start_failed' };
    }
    const prompted = await client.promptAgent({
      target: workerName, text: pairing.workerPrompt });
    if (!prompted.ok) {
      return { ok: false, error: prompted.error, assignment, pairing,
        workspaceId, workerName, stage: 'worker_prompt_failed' };
    }
  }
  if (reviewerPaneId) {
    const started = await client.startAgent({
      name: reviewerName, kind: pairing.reviewerKind,
      paneId: reviewerPaneId });
    if (!started.ok) {
      return { ok: false, error: started.error, assignment, pairing,
        workspaceId, workerName, stage: 'reviewer_start_failed' };
    }
    const prompted = await client.promptAgent({
      target: reviewerName, text: pairing.reviewerPrompt });
    if (!prompted.ok) {
      return { ok: false, error: prompted.error, assignment, pairing,
        workspaceId, workerName, reviewerName,
        stage: 'reviewer_prompt_failed' };
    }
  }
  audit('agents.dispatched', { workspaceId, workerName,
    reviewerName: reviewerPaneId ? reviewerName : null,
    workerKind: pairing.workerKind, reviewerKind: pairing.reviewerKind,
    simplicityFollowUp: true, reviewRequired: pairing.reviewRequired });
  if (typeof notify === 'function') {
    await notify({ section: 'agents', channel: 'slack',
      severity: assignment.severity,
      summary: `Repair dispatched to ${pairing.workerKind} worker `
        + `with ${pairing.reviewerKind} reviewer.`,
      soundSection: 'agents' });
  }
  return { ok: true, assignment, pairing, workspaceId,
    workerName: pairing.workerKind === 'deterministic_code' ? null : workerName,
    reviewerName: reviewerPaneId ? reviewerName : null,
    stage: 'dispatched', mergeRule: 'exact_head_gate_pass_only',
    queueDiscipline: 'serial_named_order' };
}

export { escalateRepair };

// Injected failure proof. A fake Herdr client records every
// command, so the proof shows dispatch, pairing, refusal, and
// missing Herdr handling without claiming a live session ran.
export async function injectedAgentsProof() {
  const calls = [];
  const fakeClient = {
    createWorkspace: async (args) => { calls.push(['workspace', args]);
      return { ok: true, result: { workspace: { workspace_id: 'w1' },
        root_pane: { pane_id: 'w1:p1' } } }; },
    splitPane: async (args) => { calls.push(['split', args]);
      return { ok: true, result: { pane: { pane_id: 'w1:p2' } } }; },
    startAgent: async (args) => { calls.push(['start', args]);
      return { ok: true, result: {} }; },
    promptAgent: async (args) => { calls.push(['prompt', args]);
      return { ok: true, result: {} }; },
  };
  const dispatched = await dispatchRepairViaHerdr(
    { trigger: 'gate_failure', breakClass: 'joining_plumbing_code',
      action: 'fix_joining_plumbing', target: 'injected-joining',
      task: 'Fix the injected joining fault.' },
    { client: fakeClient, cwd: '/tmp' });
  const refused = await dispatchRepairViaHerdr(
    { trigger: 'gate_failure', action: 'fix_joining_plumbing',
      touches: ['oracle_code'], target: 'injected-oracle' },
    { client: fakeClient, cwd: '/tmp' });
  const missing = buildAgentsConsole({});
  const consoleView = buildAgentsConsole({
    herdr: { state: 'running', version: 'proof' },
    agents: [{ name: 'worker-proof', kind: 'agy', state: 'working',
      plan: 'proof plan', tokensToday: 1200,
      session: { percentUsed: 40, resetsAt: '2026-12-21T12:00:00Z' },
      weekly: { percentUsed: 65, resetsAt: '2026-12-25T12:00:00Z' } }],
    now: Date.parse('2026-12-21T08:42:00Z'),
  });
  const ok = dispatched.ok && dispatched.pairing.independent
    && dispatched.pairing.simplicityFollowUp
    && dispatched.pairing.reviewRequired
    && !refused.ok && refused.needsPeterApproval
    && missing.herdr.state === 'not_installed_or_not_running'
    && missing.tokenPass.state === 'not_purchased'
    && consoleView.agents[0].session.percentUsed === 40
    && consoleView.agents[0].weekly.resetLabel !== 'unknown'
    && calls.filter(([name]) => name === 'start').length === 2;
  return { ok, dispatched: { ok: dispatched.ok,
      workerName: dispatched.workerName,
      reviewerName: dispatched.reviewerName, stage: dispatched.stage },
    refused: { ok: refused.ok,
      needsPeterApproval: refused.needsPeterApproval },
    missingHerdrState: missing.herdr.state,
    tokenPassState: missing.tokenPass.state, calls: calls.length };
}
