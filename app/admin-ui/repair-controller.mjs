// Dual-mode controller for the Herdr and repair subsystem.
//
// The dispatcher never stops. It detects, queues, and forms tasks in
// both modes. Standalone, the existing Herdr and repair build executes
// those tasks itself. Connected, the dispatcher keeps passing each
// task to the Paperclip Chief Executive Officer to execute and manage,
// with task-by-task acknowledgement. One execution lease per task
// prevents double execution. Runtime, model, adapter, budgets, and
// routines inside Paperclip are Paperclip decisions, so this module
// names none of them.
import { FORBIDDEN_TOUCHES } from './auto-repair-router.mjs';

export const REPAIR_MODES = Object.freeze(['standalone', 'connected']);
export const FAILBACK_AFTER_MS = 5 * 60 * 1000;
export const BOARD_BLOCKING_SLACK_AFTER_MS = 2 * 60 * 1000;

export const REPAIR_DUAL_MODE = Object.freeze({
  dispatcher: 'always_detects_queues_and_forms_tasks',
  standaloneExecutor: 'herdr_repair_agent',
  connectedExecutor: 'paperclip_ceo',
  handover: 'execution_handover_task_by_task_acknowledgement',
  intakeStops: false,
  lease: 'single_execution_lease_per_task',
  ceoScope: 'unfettered_inside_herdr_repair_subsystem',
  ceoGates: 'no_operator_role_step_up_or_reason_gate_inside_subsystem',
  protections: 'forbidden_touches_and_peter_approval_enforced_by_tools',
  failbackAfterMs: FAILBACK_AFTER_MS,
  boardBlockingSlackAfterMs: BOARD_BLOCKING_SLACK_AFTER_MS,
  acknowledgedInFlightOnDisconnect: 'unknown_not_yanked_back',
  runtimeNeutral: true,
  note: 'Herdr and repair remain as built. The dispatcher never stops. '
    + 'Standalone, the repair agent executes itself. Connected, it keeps '
    + 'passing tasks to the Paperclip Chief Executive Officer to execute. '
    + 'The Chief Executive Officer is unfettered inside this subsystem, '
    + 'while the tools still refuse forbidden touches and stop boundary, '
    + 'money, credential, and standing rule matters for Peter.',
});

const cleanId = (value) => (typeof value === 'string'
  ? value.trim().slice(0, 160) || null : null);

export function authorizeRepairSubsystem({
  identity = null, touches = [], action = null,
} = {}) {
  const refusedTouch = (Array.isArray(touches) ? touches : [])
    .find((touch) => FORBIDDEN_TOUCHES.includes(touch));
  if (refusedTouch) {
    return { ok: false, error: 'outside_safe_boundary', refusedTouch,
      needsPeterApproval: true, identity,
      reason: 'This repair touches an area only Peter may approve.' };
  }
  if (identity === 'paperclip_ceo') {
    return { ok: true, identity, action, scope: 'herdr_repair_subsystem',
      unfetteredInsideSubsystem: true, operatorRoleRequired: false,
      stepUpRequired: false, reasonRequired: false,
      protectionsEnforcedByTools: true };
  }
  return { ok: true, identity, action, scope: 'herdr_repair_subsystem',
    unfetteredInsideSubsystem: false,
    protectionsEnforcedByTools: true };
}

export function createRepairController({
  now = () => Date.now(), auditStore = null, notifySlack = null,
  connected = false,
} = {}) {
  let forcedMode = null;
  let isConnected = Boolean(connected);
  let lastHeartbeatAt = isConnected ? now() : null;
  let disconnectedSince = null;
  const tasks = new Map();

  const audit = (action, detail = {}) => {
    if (!auditStore?.append) return null;
    return auditStore.append({
      at: new Date(now()).toISOString(), actor: 'repair-controller',
      role: 'system', action,
      target: detail.taskId || 'herdr-repair-subsystem',
      reason: 'Dual-mode repair controller step recorded for God Mode.',
      detail,
    });
  };
  const notify = (kind, detail = {}) => {
    if (typeof notifySlack !== 'function') return false;
    try {
      notifySlack({ kind, channel: 'slack_only', ...detail });
      return true;
    } catch {
      return false;
    }
  };
  const effectiveMode = () => forcedMode
    || (isConnected ? 'connected' : 'standalone');
  const publicTask = (task) => ({ ...task });

  function snapshot() {
    return {
      mode: effectiveMode(),
      forcedMode,
      connected: isConnected,
      dispatcher: REPAIR_DUAL_MODE.dispatcher,
      intakeStops: false,
      lastHeartbeatAt: lastHeartbeatAt
        ? new Date(lastHeartbeatAt).toISOString() : null,
      disconnectedSince: disconnectedSince
        ? new Date(disconnectedSince).toISOString() : null,
      failbackAfterMs: FAILBACK_AFTER_MS,
      boardBlockingSlackAfterMs: BOARD_BLOCKING_SLACK_AFTER_MS,
      tasks: [...tasks.values()].map(publicTask),
      contract: REPAIR_DUAL_MODE,
    };
  }

  function heartbeat(at = now()) {
    const wasConnected = isConnected;
    isConnected = true;
    lastHeartbeatAt = at;
    disconnectedSince = null;
    if (!wasConnected) {
      audit('repair_controller.connected', { mode: effectiveMode() });
      notify('repair_controller_connected', { mode: effectiveMode() });
    }
    return snapshot();
  }

  function disconnect(at = now()) {
    if (isConnected && disconnectedSince === null) {
      disconnectedSince = lastHeartbeatAt ?? at;
      audit('repair_controller.heartbeat_lost', {
        disconnectedSince: new Date(disconnectedSince).toISOString(),
      });
    }
    return tick(at);
  }

  function enqueue(input = {}) {
    const id = cleanId(input.id || input.taskId);
    if (!id) return { ok: false, error: 'repair_task_id_required' };
    const existing = tasks.get(id);
    if (existing) return { ok: true, task: publicTask(existing), duplicate: true };
    const mode = effectiveMode();
    const task = {
      id,
      severity: cleanId(input.severity) || 'degraded_quality',
      trigger: cleanId(input.trigger),
      action: cleanId(input.action),
      target: cleanId(input.target),
      mode,
      executor: mode === 'connected' ? 'paperclip_ceo' : 'herdr_repair_agent',
      leaseState: mode === 'connected' ? 'awaiting_ceo_acknowledgement' : 'leased',
      state: 'queued',
      acknowledgedAt: null,
      boardBlockingSlackSent: false,
      createdAt: new Date(now()).toISOString(),
      updatedAt: new Date(now()).toISOString(),
    };
    tasks.set(id, task);
    audit(mode === 'connected'
      ? 'repair_controller.task_passed_to_ceo'
      : 'repair_controller.task_leased_standalone', {
      taskId: id, executor: task.executor, severity: task.severity,
    });
    return { ok: true, task: publicTask(task), duplicate: false };
  }

  function acknowledge(taskId, { identity = 'paperclip_ceo' } = {}) {
    const task = tasks.get(cleanId(taskId));
    if (!task) return { ok: false, error: 'repair_task_not_found' };
    if (identity !== 'paperclip_ceo' || task.executor !== 'paperclip_ceo') {
      return { ok: false, error: 'repair_lease_not_held_by_ceo',
        task: publicTask(task) };
    }
    if (task.state === 'done') {
      return { ok: false, error: 'repair_task_already_done', task: publicTask(task) };
    }
    task.state = 'in_flight';
    task.leaseState = 'acknowledged';
    task.acknowledgedAt = task.acknowledgedAt || new Date(now()).toISOString();
    task.updatedAt = new Date(now()).toISOString();
    audit('repair_controller.task_acknowledged', {
      taskId: task.id, executor: task.executor,
    });
    return { ok: true, task: publicTask(task) };
  }

  function complete(taskId, { executor = null, outcome = 'done' } = {}) {
    const task = tasks.get(cleanId(taskId));
    if (!task) return { ok: false, error: 'repair_task_not_found' };
    if (executor !== task.executor) {
      return { ok: false, error: 'repair_lease_held_by_other_executor',
        task: publicTask(task) };
    }
    if (task.state === 'done') {
      return { ok: false, error: 'repair_task_already_done', task: publicTask(task) };
    }
    task.state = 'done';
    task.leaseState = 'released';
    task.outcome = cleanId(outcome) || 'done';
    task.updatedAt = new Date(now()).toISOString();
    audit('repair_controller.task_completed', {
      taskId: task.id, executor, outcome: task.outcome,
    });
    return { ok: true, task: publicTask(task) };
  }

  function tick(at = now()) {
    const actions = [];
    if (!isConnected || lastHeartbeatAt === null || forcedMode === 'connected') {
      return { ...snapshot(), actions };
    }
    const silentForMs = Math.max(0, at - lastHeartbeatAt);
    if (silentForMs >= BOARD_BLOCKING_SLACK_AFTER_MS) {
      for (const task of tasks.values()) {
        if (task.severity !== 'board_blocking'
          || task.executor !== 'paperclip_ceo'
          || task.acknowledgedAt || task.state === 'done'
          || task.boardBlockingSlackSent) continue;
        task.boardBlockingSlackSent = true;
        task.updatedAt = new Date(at).toISOString();
        const slackSent = notify('repair_board_blocking_heartbeat_lost', {
          taskId: task.id, silentForMs,
          note: 'Paperclip heartbeat lost. Peter may force failback before five minutes.',
        });
        audit('repair_controller.board_blocking_escalated', {
          taskId: task.id, silentForMs, slackSent,
        });
        actions.push({ type: 'board_blocking_slack', taskId: task.id, slackSent });
      }
    }
    if (silentForMs >= FAILBACK_AFTER_MS) {
      isConnected = false;
      disconnectedSince = lastHeartbeatAt;
      for (const task of tasks.values()) {
        if (task.executor !== 'paperclip_ceo' || task.state === 'done') continue;
        if (task.acknowledgedAt) {
          task.state = 'unknown';
          task.leaseState = 'acknowledged_in_flight_unknown';
          actions.push({ type: 'acknowledged_task_unknown', taskId: task.id });
        } else {
          task.executor = 'herdr_repair_agent';
          task.mode = 'standalone';
          task.state = 'queued';
          task.leaseState = 'leased_after_failback';
          actions.push({ type: 'failed_back_to_repair_agent', taskId: task.id });
        }
        task.updatedAt = new Date(at).toISOString();
      }
      audit('repair_controller.failed_back', { silentForMs, actions });
      notify('repair_controller_failed_back', { silentForMs, actions });
    }
    return { ...snapshot(), actions };
  }

  function forceMode(mode, { actor = 'peter' } = {}) {
    if (mode !== null && !REPAIR_MODES.includes(mode)) {
      return { ok: false, error: 'unknown_repair_mode', mode };
    }
    forcedMode = mode;
    if (mode === 'connected') {
      isConnected = true;
      lastHeartbeatAt = now();
      disconnectedSince = null;
    }
    if (mode === 'standalone') {
      for (const task of tasks.values()) {
        if (task.executor !== 'paperclip_ceo' || task.state === 'done') continue;
        if (task.acknowledgedAt) {
          task.state = 'unknown';
          task.leaseState = 'acknowledged_in_flight_unknown';
        } else {
          task.executor = 'herdr_repair_agent';
          task.mode = 'standalone';
          task.state = 'queued';
          task.leaseState = 'leased_after_forced_failback';
        }
        task.updatedAt = new Date(now()).toISOString();
      }
      isConnected = false;
    }
    audit('repair_controller.mode_forced', { actor, forcedMode });
    notify('repair_controller_mode_forced', { actor, forcedMode });
    return { ok: true, ...snapshot() };
  }

  return {
    snapshot, heartbeat, disconnect, enqueue, acknowledge, complete,
    tick, forceMode, effectiveMode,
  };
}
