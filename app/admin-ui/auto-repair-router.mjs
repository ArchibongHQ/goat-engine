// Standing auto-repair detection and dispatch router. The dispatcher
// never stops: it detects, names severity and break class, queues, and
// forms tasks in both modes. Standalone, the existing Herdr and repair
// build executes itself, including deterministic safe actions and agent
// repair through its connected agent or model. Connected, the dispatcher
// keeps passing each task to the Paperclip Chief Executive Officer to
// execute and manage. Paperclip chooses its own runtime and model, so
// connected assignments name neither. Repairs touching rules, money,
// credentials, Oracle, Arbiter, or bans refuse in both modes and wait
// for Peter approval.
import { createMemoryAuditStore } from './audit-store.mjs';

export const SEVERITIES = Object.freeze(['board_blocking',
  'money_or_account', 'data_corrupting', 'degraded_quality', 'cosmetic']);

export const TRIGGERS = Object.freeze({
  withheld_board: { breakClass: 'joining_plumbing_code', severity: 'board_blocking' },
  preflight_failure: { breakClass: 'deterministic', severity: 'board_blocking' },
  health_port_failure: { breakClass: 'deterministic', severity: 'board_blocking' },
  sequencer_death: { breakClass: 'deterministic', severity: 'board_blocking' },
  gate_failure: { breakClass: 'joining_plumbing_code', severity: 'degraded_quality' },
  booking_journal_mismatch: { breakClass: 'joining_plumbing_code', severity: 'data_corrupting' },
  delivery_receipt_missing: { breakClass: 'deterministic', severity: 'degraded_quality' },
  acquisition_coverage_collapse: { breakClass: 'analysis_failure', severity: 'degraded_quality' },
  vendor_error_spike: { breakClass: 'deterministic', severity: 'degraded_quality' },
  model_cap_or_timeout: { breakClass: 'deterministic', severity: 'degraded_quality' },
  dashboard_injected_failure: { breakClass: 'presentation', severity: 'cosmetic' },
  scoring_anomaly: { breakClass: 'analysis_failure', severity: 'degraded_quality' },
  health_failure: { breakClass: 'deterministic', severity: 'board_blocking' },
  booking_mismatch: { breakClass: 'joining_plumbing_code', severity: 'data_corrupting' },
  delivery_failure: { breakClass: 'deterministic', severity: 'degraded_quality' },
  vendor_spike: { breakClass: 'deterministic', severity: 'degraded_quality' },
});

export const DETERMINISTIC_ACTIONS = Object.freeze(['restart', 'retry',
  'requeue', 'rebuild_derived_records', 'rebuild']);
export const AGENT_REPAIR_ACTIONS = Object.freeze(['fix_joining_plumbing',
  'add_regression_tests']);
// Compatibility name for callers written during the superseded
// CEO-only draft. These are agent repair actions in both modes. The
// executor changes with the controller mode, never the action set.
export const PAPERCLIP_CEO_ACTIONS = AGENT_REPAIR_ACTIONS;
export const ALLOWED_ACTIONS = Object.freeze([...DETERMINISTIC_ACTIONS,
  ...AGENT_REPAIR_ACTIONS]);
export const REPAIR_MODES = Object.freeze(['standalone', 'connected']);

const MODEL_BY_CLASS = Object.freeze({
  deterministic: { model: 'deterministic_code', checker: null },
  joining_plumbing_code: { model: 'glm-5.3', checker: 'kimi-k3.1-pro' },
  analysis_failure: { model: 'failure_loop_maker', checker: 'glm-5.3' },
  presentation: { model: 'flash', checker: 'numeric_grounding' },
  subscriber_facing: { model: 'helium', checker: 'glm-5.3' },
});

// Detection is deliberately plain. A caller supplies observed signals,
// and only a true signal or a positive count creates an event. Missing
// signal fields create nothing, so unknown health never becomes a
// repair claim and a healthy board never fills the queue.
export function detectRepairTriggers(signals = {}) {
  const events = [];
  const add = (trigger, target, detail = {}) => events.push({
    trigger, target, severity: TRIGGERS[trigger].severity,
    breakClass: TRIGGERS[trigger].breakClass, ...detail,
  });
  if (signals.withheldBoard || signals.withheld_board) {
    add('withheld_board', signals.boardTarget || 'daily-board');
  }
  const failedPorts = Array.isArray(signals.healthPorts)
    ? signals.healthPorts.filter((port) => port && port.ok === false) : [];
  if (signals.healthFailure || failedPorts.length) {
    add('health_failure', failedPorts.length
      ? `health-port-${failedPorts.map((port) => port.port).join('-')}`
      : 'health', { failedPorts: failedPorts.map((port) => port.port) });
  }
  const booking = Number(signals.bookingMismatches || 0);
  if (signals.bookingMismatch || booking > 0) {
    add('booking_mismatch', signals.bookingTarget || 'booking-journal',
      { count: booking || null });
  }
  const delivery = Number(signals.missingDeliveryReceipts || 0);
  if (signals.deliveryFailure || delivery > 0) {
    add('delivery_failure', signals.deliveryTarget || 'delivery-receipts',
      { count: delivery || null });
  }
  if (signals.vendorErrorSpike || signals.vendorSpike) {
    add('vendor_spike', signals.vendorTarget || 'vendor-health');
  }
  if (signals.scoringAnomaly) {
    add('scoring_anomaly', signals.scoringTarget || 'scoring');
  }
  return events;
}

export const FORBIDDEN_TOUCHES = Object.freeze(['oracle_code',
  'arbiter_behaviour', 'under_gg_no_ban', 'slip_fences', 'free_trial_value',
  'headline_odds_bands', 'money_movement', 'credentials', 'standing_rule',
  'subscriber_identity', 'legal_commitment']);

const BREAK_CLASSES = Object.freeze(['deterministic',
  'joining_plumbing_code', 'analysis_failure', 'presentation',
  'subscriber_facing']);

// Standalone escalation keeps the existing model ladder and ends with
// Peter. Connected escalation goes from the Paperclip Chief Executive
// Officer to Peter. The dispatcher keeps queueing in both modes.
export const ESCALATION_LADDER = Object.freeze(['flash', 'glm-5.3',
  'kimi-k3.1-pro', 'helium', 'peter']);
export const CONNECTED_ESCALATION_LADDER = Object.freeze([
  'paperclip_ceo', 'peter']);

const nowIso = (now) => new Date(now ?? Date.now()).toISOString();

export function assignRepair(event = {}, { mode = 'standalone' } = {}) {
  const trigger = TRIGGERS[event.trigger];
  if (!trigger) {
    return { ok: false, error: 'unknown_trigger', needsPeterApproval: true,
      trigger: event.trigger ?? null };
  }
  const touches = Array.isArray(event.touches) ? event.touches : [];
  const refusedTouch = touches.find((touch) => FORBIDDEN_TOUCHES.includes(touch));
  if (refusedTouch) {
    return { ok: false, error: 'outside_safe_boundary', refusedTouch,
      needsPeterApproval: true, trigger: event.trigger,
      severity: event.severity ?? trigger.severity,
      reason: 'This repair touches an area only Peter may approve.' };
  }
  if (event.action && !ALLOWED_ACTIONS.includes(event.action)) {
    return { ok: false, error: 'action_outside_safe_boundary',
      refusedAction: event.action, needsPeterApproval: true,
      trigger: event.trigger, severity: event.severity ?? trigger.severity };
  }
  const breakClass = event.breakClass ?? trigger.breakClass;
  if (!BREAK_CLASSES.includes(breakClass)) {
    return { ok: false, error: 'unknown_break_class', breakClass,
      needsPeterApproval: true, trigger: event.trigger };
  }
  const repairMode = REPAIR_MODES.includes(mode) ? mode : 'standalone';
  const deterministic = DETERMINISTIC_ACTIONS.includes(event.action)
    || (!event.action && breakClass === 'deterministic');
  const route = MODEL_BY_CLASS[breakClass];
  const connected = repairMode === 'connected';
  const owner = connected ? 'paperclip_ceo'
    : deterministic ? 'god_mode_deterministic' : 'herdr_repair_agent';
  return { ok: true, trigger: event.trigger, breakClass,
    severity: event.severity ?? trigger.severity,
    action: event.action ?? null, target: event.target ?? null,
    mode: repairMode, dispatcherContinues: true, intakeStops: false,
    owner, executor: owner, directiveTarget: owner,
    executionScope: connected ? 'paperclip_ceo_execution'
      : deterministic ? 'deterministic_safe_internal'
        : 'standalone_herdr_repair',
    // Connected mode is runtime neutral. Paperclip chooses runtime,
    // model, adapter, budgets, and routines inside Paperclip.
    model: connected ? null
      : deterministic ? 'deterministic_code' : route.model,
    checker: connected ? null : deterministic ? null : route.checker,
    queueDiscipline: 'serial_named_order',
    lease: 'single_execution_lease_per_task',
    mergeRule: 'exact_head_gate_pass_only',
    rollbackRule: 'roll_back_on_failed_tests_or_health',
    needsPeterApproval: false, needsPaperclipCeo: connected,
    rungsTried: [connected ? owner
      : deterministic ? 'deterministic_code' : route.model] };
}

// Classification for the Paperclip seam. The dispatcher keeps forming
// tasks in both modes. Connected classification names no runtime or
// model, because Paperclip chooses those inside Paperclip. Forbidden
// touches refuse here and in every tool, whatever the mode.
export function classifyRepair(event = {}, { mode = 'connected' } = {}) {
  const assignment = assignRepair(event, { mode });
  if (!assignment.ok) {
    return { ok: false, error: assignment.error,
      refusedTouch: assignment.refusedTouch ?? null,
      refusedAction: assignment.refusedAction ?? null,
      needsPeterApproval: true, trigger: assignment.trigger ?? null,
      severity: assignment.severity ?? null, mode,
      dispatcherContinues: true, escalation: 'peter' };
  }
  return { ok: true, trigger: assignment.trigger,
    severity: assignment.severity, breakClass: assignment.breakClass,
    action: assignment.action, target: assignment.target, mode,
    executor: assignment.executor, dispatcherContinues: true,
    intakeStops: false, lease: assignment.lease,
    allowedActions: ALLOWED_ACTIONS,
    forbiddenTouches: FORBIDDEN_TOUCHES,
    needsPeterApproval: false,
    escalation: mode === 'connected' ? 'paperclip_ceo_then_peter'
      : 'standalone_ladder_then_peter' };
}

export function escalateRepair(assignment, reason, { mode } = {}) {
  if (!assignment?.ok) return assignment;
  const repairMode = mode || assignment.mode || 'standalone';
  if (repairMode === 'connected') {
    const current = assignment.owner || 'paperclip_ceo';
    const next = current === 'paperclip_ceo' ? 'peter' : 'peter';
    return { ...assignment, mode: 'connected', owner: next,
      executor: next, directiveTarget: next,
      executionScope: next === 'paperclip_ceo'
        ? 'paperclip_ceo_execution' : 'peter_approval',
      model: null, checker: null, dispatcherContinues: true,
      needsPaperclipCeo: next === 'paperclip_ceo',
      needsPeterApproval: next === 'peter',
      escalationReason: reason ?? 'escalated',
      rungsTried: [...(assignment.rungsTried ?? [current]), next] };
  }
  const current = assignment.model
    || (assignment.owner === 'god_mode_deterministic'
      ? 'deterministic_code' : 'flash');
  const ladder = ['deterministic_code', ...ESCALATION_LADDER];
  const index = ladder.indexOf(current);
  const next = index >= 0 && index < ladder.length - 1
    ? ladder[index + 1] : 'peter';
  const owner = next === 'peter' ? 'peter'
    : next === 'deterministic_code' ? 'god_mode_deterministic'
      : 'herdr_repair_agent';
  return { ...assignment, mode: 'standalone', owner, executor: owner,
    directiveTarget: owner,
    executionScope: next === 'peter' ? 'peter_approval'
      : next === 'deterministic_code' ? 'deterministic_safe_internal'
        : 'standalone_herdr_repair',
    model: next, checker: next === 'glm-5.3'
      ? 'kimi-k3.1-pro' : assignment.checker,
    dispatcherContinues: true, needsPaperclipCeo: false,
    needsPeterApproval: next === 'peter',
    escalationReason: reason ?? 'escalated',
    rungsTried: [...(assignment.rungsTried ?? [current]), next] };
}

function audit(auditStore, action, assignment, detail, now) {
  if (!auditStore?.append) return null;
  return auditStore.append({ at: nowIso(now), actor: 'auto-repair-router',
    role: 'system', action, target: assignment?.target ?? assignment?.trigger ?? 'auto-repair',
    reason: 'Instant auto-repair router step recorded for God Mode.',
    detail: { trigger: assignment?.trigger ?? null,
      severity: assignment?.severity ?? null,
      breakClass: assignment?.breakClass ?? null,
      owner: assignment?.owner ?? null,
      model: assignment?.model ?? null, checker: assignment?.checker ?? null,
      ...detail } });
}

export async function executeRepair(event = {}, { auditStore, handlers = {},
  runTests, now, mode = 'standalone' } = {}) {
  const started = Date.now();
  const assignment = assignRepair(event, { mode });
  audit(auditStore, 'auto_repair.detected', assignment.ok ? assignment : event,
    { outcome: 'detected' }, now);
  if (!assignment.ok) {
    audit(auditStore, 'auto_repair.refused', assignment,
      { outcome: 'refused', error: assignment.error,
        refusedTouch: assignment.refusedTouch ?? null }, now);
    return { ...assignment, mergeReady: false,
      latencyMs: Date.now() - started };
  }
  audit(auditStore, 'auto_repair.assigned', assignment,
    { outcome: 'assigned', action: assignment.action }, now);
  if (assignment.mode === 'connected') {
    // The dispatcher has formed and passed the task. Execution belongs
    // to the Paperclip Chief Executive Officer under the task lease.
    // A standalone handler must not also run it.
    audit(auditStore, 'auto_repair.handed_to_paperclip_ceo', assignment,
      { outcome: 'awaiting_ceo_acknowledgement' }, now);
    return { ok: false, status: 'handed_to_paperclip_ceo',
      error: 'awaiting_ceo_acknowledgement', assignment,
      mergeReady: false, handedOver: true, needsPaperclipCeo: true,
      needsPeterApproval: false, latencyMs: Date.now() - started };
  }
  const handler = handlers[assignment.action]
    || (assignment.action === 'rebuild'
      ? handlers.rebuild_derived_records : null)
    || (assignment.action === 'rebuild_derived_records'
      ? handlers.rebuild : null);
  if (typeof handler !== 'function') {
    audit(auditStore, 'auto_repair.refused', assignment,
      { outcome: 'refused', error: 'no_handler_for_action' }, now);
    return { ok: false, error: 'no_handler_for_action', assignment,
      mergeReady: false, needsPeterApproval: false,
      latencyMs: Date.now() - started };
  }
  let repair;
  try {
    repair = await handler(assignment, event);
  } catch (error) {
    audit(auditStore, 'auto_repair.failed', assignment,
      { outcome: 'failed', error: String(error?.message ?? error) }, now);
    return { ok: false, error: 'repair_handler_failed', assignment,
      mergeReady: false, latencyMs: Date.now() - started };
  }
  if (!repair?.ok) {
    audit(auditStore, 'auto_repair.failed', assignment,
      { outcome: 'failed', error: repair?.error ?? 'repair_not_ok' }, now);
    return { ok: false, error: repair?.error ?? 'repair_not_ok', assignment,
      mergeReady: false, latencyMs: Date.now() - started };
  }
  audit(auditStore, 'auto_repair.repaired', assignment,
    { outcome: 'repaired', action: assignment.action }, now);
  const tests = typeof runTests === 'function'
    ? await runTests(assignment, event) : { ok: false, error: 'tests_not_supplied' };
  if (!tests?.ok) {
    let rolledBack = false;
    if (typeof repair.rollback === 'function') {
      await repair.rollback(assignment, event);
      rolledBack = true;
    }
    audit(auditStore, 'auto_repair.rolled_back', assignment,
      { outcome: 'rolled_back', rolledBack,
        testsPassed: tests?.passed ?? 0, testsFailed: tests?.failed ?? null }, now);
    return { ok: false, error: 'tests_failed_rolled_back', assignment,
      tests, rolledBack, mergeReady: false,
      latencyMs: Date.now() - started };
  }
  audit(auditStore, 'auto_repair.tests_passed', assignment,
    { outcome: 'tests_passed', testsPassed: tests.passed ?? null,
      queueDiscipline: assignment.queueDiscipline,
      mergeRule: assignment.mergeRule }, now);
  return { ok: true, assignment, tests, mergeReady: true,
    latencyMs: Date.now() - started };
}

export async function injectedBreakProof() {
  const auditStore = createMemoryAuditStore();
  const cases = [];
  cases.push({ name: 'dead sequencer restarts by deterministic code',
    result: await executeRepair(
      { trigger: 'sequencer_death', action: 'restart', target: 'injected-sequencer' },
      { auditStore, handlers: { restart: async () => ({ ok: true }) },
        runTests: async () => ({ ok: true, passed: 1 }) }) });
  cases.push({ name: 'standalone joining plumbing defect executes through repair agent',
    result: await executeRepair(
      { trigger: 'gate_failure', breakClass: 'joining_plumbing_code',
        action: 'fix_joining_plumbing', target: 'injected-joining' },
      { auditStore, handlers: { fix_joining_plumbing: async () => ({ ok: true }) },
        runTests: async () => ({ ok: true, passed: 1 }) }) });
  let connectedHandlerRan = false;
  cases.push({ name: 'connected task passes to Paperclip CEO and standalone handler does not run',
    result: await executeRepair(
      { trigger: 'gate_failure', breakClass: 'joining_plumbing_code',
        action: 'fix_joining_plumbing', target: 'injected-connected' },
      { auditStore, mode: 'connected',
        handlers: { fix_joining_plumbing: async () => {
          connectedHandlerRan = true; return { ok: true }; } },
        runTests: async () => ({ ok: true, passed: 1 }) }) });
  cases.push({ name: 'Oracle touching repair refuses for Peter',
    result: await executeRepair(
      { trigger: 'gate_failure', action: 'fix_joining_plumbing',
        touches: ['oracle_code'], target: 'injected-oracle' },
      { auditStore, handlers: { fix_joining_plumbing: async () => ({ ok: true }) },
        runTests: async () => ({ ok: true, passed: 1 }) }) });
  cases.push({ name: 'failed tests roll the repair back',
    result: await executeRepair(
      { trigger: 'sequencer_death',
        action: 'rebuild_derived_records', target: 'injected-rebuild' },
      { auditStore,
        handlers: { rebuild_derived_records: async () => ({ ok: true, rollback: async () => {} }) },
        runTests: async () => ({ ok: false, passed: 0, failed: 1 }) }) });
  const ok = cases[0].result.ok && cases[1].result.ok
    && cases[1].result.assignment.owner === 'herdr_repair_agent'
    && cases[1].result.assignment.model === 'glm-5.3'
    && !cases[2].result.ok && cases[2].result.handedOver
    && cases[2].result.assignment.owner === 'paperclip_ceo'
    && cases[2].result.assignment.model === null
    && !connectedHandlerRan
    && !cases[3].result.ok && cases[3].result.needsPeterApproval
    && !cases[4].result.ok && cases[4].result.rolledBack
    && auditStore.verify().ok;
  return { ok, cases: cases.map(({ name, result }) => ({ name,
      ok: result.ok, mergeReady: result.mergeReady,
      owner: result.assignment?.owner ?? null,
      model: result.assignment?.model ?? null,
      needsPeterApproval: Boolean(result.needsPeterApproval),
      rolledBack: Boolean(result.rolledBack) })),
    auditEntries: auditStore.entries() };
}

export function repairDailyScore(auditEntries = [], {
  day = null, timeZone = 'Africa/Lagos',
} = {}) {
  const dayOf = (entry) => {
    const at = entry?.at ? new Date(entry.at) : null;
    if (!at || Number.isNaN(at.getTime())) return null;
    const parts = new Intl.DateTimeFormat('en-CA', {
      timeZone, year: 'numeric', month: '2-digit', day: '2-digit',
    }).formatToParts(at);
    const value = Object.fromEntries(parts.map((part) => [part.type, part.value]));
    return `${value.year}-${value.month}-${value.day}`;
  };
  const rows = day ? auditEntries.filter((entry) => dayOf(entry) === day)
    : auditEntries;
  const count = (action) => rows.filter((e) => e.action === action).length;
  return { day, timeZone,
    detected: count('auto_repair.detected'),
    assigned: count('auto_repair.assigned'),
    repaired: count('auto_repair.repaired'),
    testsPassed: count('auto_repair.tests_passed'),
    refused: count('auto_repair.refused'),
    failed: count('auto_repair.failed'),
    rolledBack: count('auto_repair.rolled_back'),
    escalated: count('auto_repair.escalated') };
}
