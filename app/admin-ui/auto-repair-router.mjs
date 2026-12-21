// Standing instant auto-repair router. Peter approved the design and this
// worktree on 21 December 2026. Detection assigns a model by break class
// automatically, repairs only inside safe boundaries, tests before any
// merge readiness, rolls back on failed tests, and writes every step to
// the God Mode audit trail. Repairs touching rules, money, credentials,
// Oracle, Arbiter, or bans refuse and wait for Peter approval. Model names
// here are routing assignments only. No model call, key, or spend happens
// in this module, so a capped or unpurchased model route can never block
// deterministic repair or invent a result.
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
});

export const ALLOWED_ACTIONS = Object.freeze(['restart', 'retry', 'requeue',
  'rebuild_derived_records', 'fix_joining_plumbing', 'add_regression_tests']);

export const FORBIDDEN_TOUCHES = Object.freeze(['oracle_code',
  'arbiter_behaviour', 'under_gg_no_ban', 'slip_fences', 'free_trial_value',
  'headline_odds_bands', 'money_movement', 'credentials', 'standing_rule']);

const MODEL_BY_CLASS = Object.freeze({
  deterministic: { model: 'deterministic_code', checker: null },
  joining_plumbing_code: { model: 'glm-5.3', checker: 'kimi-k3.1-pro' },
  analysis_failure: { model: 'failure_loop_maker', checker: 'glm-5.3' },
  presentation: { model: 'flash', checker: 'numeric_grounding' },
  subscriber_facing: { model: 'helium', checker: 'glm-5.3' },
});

export const ESCALATION_LADDER = Object.freeze(['flash', 'glm-5.3',
  'kimi-k3.1-pro', 'helium', 'peter']);

const nowIso = (now) => new Date(now ?? Date.now()).toISOString();

export function assignRepair(event = {}) {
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
  const route = MODEL_BY_CLASS[breakClass];
  if (!route) {
    return { ok: false, error: 'unknown_break_class', breakClass,
      needsPeterApproval: true, trigger: event.trigger };
  }
  return { ok: true, trigger: event.trigger, breakClass,
    severity: event.severity ?? trigger.severity,
    action: event.action ?? null, target: event.target ?? null,
    model: route.model, checker: route.checker,
    queueDiscipline: 'serial_named_order',
    mergeRule: 'exact_head_gate_pass_only',
    rollbackRule: 'roll_back_on_failed_tests_or_health',
    needsPeterApproval: false, rungsTried: [route.model] };
}

export function escalateRepair(assignment, reason) {
  if (!assignment?.ok) return assignment;
  const index = ESCALATION_LADDER.indexOf(assignment.model);
  const next = index >= 0 && index < ESCALATION_LADDER.length - 1
    ? ESCALATION_LADDER[index + 1] : 'peter';
  return { ...assignment, model: next,
    checker: next === 'glm-5.3' ? 'kimi-k3.1-pro' : assignment.checker,
    needsPeterApproval: next === 'peter',
    escalationReason: reason ?? 'escalated',
    rungsTried: [...(assignment.rungsTried ?? [assignment.model]), next] };
}

function audit(auditStore, action, assignment, detail, now) {
  if (!auditStore?.append) return null;
  return auditStore.append({ at: nowIso(now), actor: 'auto-repair-router',
    role: 'system', action, target: assignment?.target ?? assignment?.trigger ?? 'auto-repair',
    reason: 'Instant auto-repair router step recorded for God Mode.',
    detail: { trigger: assignment?.trigger ?? null,
      severity: assignment?.severity ?? null,
      breakClass: assignment?.breakClass ?? null,
      model: assignment?.model ?? null, checker: assignment?.checker ?? null,
      ...detail } });
}

export async function executeRepair(event = {}, { auditStore, handlers = {},
  runTests, now } = {}) {
  const started = Date.now();
  const assignment = assignRepair(event);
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
  const handler = handlers[assignment.action];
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
  cases.push({ name: 'joining plumbing defect assigns maker and checker',
    result: await executeRepair(
      { trigger: 'gate_failure', breakClass: 'joining_plumbing_code',
        action: 'fix_joining_plumbing', target: 'injected-joining' },
      { auditStore, handlers: { fix_joining_plumbing: async () => ({ ok: true }) },
        runTests: async () => ({ ok: true, passed: 1 }) }) });
  cases.push({ name: 'Oracle touching repair refuses for Peter',
    result: await executeRepair(
      { trigger: 'gate_failure', action: 'fix_joining_plumbing',
        touches: ['oracle_code'], target: 'injected-oracle' },
      { auditStore, handlers: { fix_joining_plumbing: async () => ({ ok: true }) },
        runTests: async () => ({ ok: true, passed: 1 }) }) });
  cases.push({ name: 'failed tests roll the repair back',
    result: await executeRepair(
      { trigger: 'dashboard_injected_failure', breakClass: 'presentation',
        action: 'rebuild_derived_records', target: 'injected-presentation' },
      { auditStore,
        handlers: { rebuild_derived_records: async () => ({ ok: true, rollback: async () => {} }) },
        runTests: async () => ({ ok: false, passed: 0, failed: 1 }) }) });
  const ok = cases[0].result.ok && cases[1].result.ok
    && cases[1].result.assignment.model === 'glm-5.3'
    && !cases[2].result.ok && cases[2].result.needsPeterApproval
    && !cases[3].result.ok && cases[3].result.rolledBack
    && auditStore.verify().ok;
  return { ok, cases: cases.map(({ name, result }) => ({ name,
      ok: result.ok, mergeReady: result.mergeReady,
      model: result.assignment?.model ?? null,
      needsPeterApproval: Boolean(result.needsPeterApproval),
      rolledBack: Boolean(result.rolledBack) })),
    auditEntries: auditStore.entries() };
}

export function repairDailyScore(auditEntries = []) {
  const count = (action) => auditEntries.filter((e) => e.action === action).length;
  return { detected: count('auto_repair.detected'),
    assigned: count('auto_repair.assigned'),
    repaired: count('auto_repair.repaired'),
    testsPassed: count('auto_repair.tests_passed'),
    refused: count('auto_repair.refused'),
    failed: count('auto_repair.failed'),
    rolledBack: count('auto_repair.rolled_back') };
}
