import test from 'node:test';
import assert from 'node:assert/strict';
import { createMemoryAuditStore } from '../audit-store.mjs';
import {
  assignRepair, escalateRepair, executeRepair, injectedBreakProof,
  repairDailyScore, TRIGGERS, SEVERITIES,
} from '../auto-repair-router.mjs';

test('every approved detection trigger and severity class exists', () => {
  for (const trigger of ['withheld_board', 'preflight_failure',
    'health_port_failure', 'sequencer_death', 'gate_failure',
    'booking_journal_mismatch', 'delivery_receipt_missing',
    'acquisition_coverage_collapse', 'vendor_error_spike',
    'model_cap_or_timeout', 'dashboard_injected_failure',
    'scoring_anomaly']) assert.ok(TRIGGERS[trigger], trigger);
  assert.deepEqual(SEVERITIES, ['board_blocking', 'money_or_account',
    'data_corrupting', 'degraded_quality', 'cosmetic']);
});

test('dual mode assignment: standalone executes, connected passes to CEO runtime-neutral', () => {
  const det = assignRepair({ trigger: 'sequencer_death', action: 'restart' });
  assert.equal(det.mode, 'standalone');
  assert.equal(det.owner, 'god_mode_deterministic');
  assert.equal(det.model, 'deterministic_code');
  assert.equal(det.dispatcherContinues, true);
  assert.equal(det.intakeStops, false);
  const code = assignRepair({ trigger: 'gate_failure',
    breakClass: 'joining_plumbing_code', action: 'fix_joining_plumbing' });
  assert.equal(code.owner, 'herdr_repair_agent');
  assert.equal(code.model, 'glm-5.3');
  assert.equal(code.checker, 'kimi-k3.1-pro');
  assert.equal(code.needsPaperclipCeo, false);
  const connected = assignRepair({ trigger: 'gate_failure',
    breakClass: 'joining_plumbing_code', action: 'fix_joining_plumbing' },
  { mode: 'connected' });
  assert.equal(connected.owner, 'paperclip_ceo');
  assert.equal(connected.executor, 'paperclip_ceo');
  assert.equal(connected.model, null);
  assert.equal(connected.checker, null);
  assert.equal(connected.needsPaperclipCeo, true);
  assert.equal(connected.dispatcherContinues, true);
  assert.equal(assignRepair({ trigger: 'sequencer_death' }).model,
    'deterministic_code');
  assert.equal(assignRepair({ trigger: 'scoring_anomaly' }).model,
    'failure_loop_maker');
  assert.equal(assignRepair({ trigger: 'dashboard_injected_failure',
    breakClass: 'presentation' }).model, 'flash');
  assert.equal(assignRepair({ trigger: 'health_port_failure',
    breakClass: 'subscriber_facing' }).model, 'helium');
  const connectedDet = assignRepair(
    { trigger: 'sequencer_death', action: 'restart' }, { mode: 'connected' });
  assert.equal(connectedDet.owner, 'paperclip_ceo');
  assert.equal(connectedDet.model, null);
});

test('forbidden touches refuse and wait for Peter', () => {
  for (const touch of ['oracle_code', 'arbiter_behaviour', 'under_gg_no_ban',
    'slip_fences', 'free_trial_value', 'headline_odds_bands',
    'money_movement', 'credentials', 'standing_rule']) {
    for (const mode of ['standalone', 'connected']) {
      const result = assignRepair(
        { trigger: 'gate_failure', touches: [touch] }, { mode });
      assert.equal(result.ok, false, `${mode} ${touch}`);
      assert.equal(result.needsPeterApproval, true, `${mode} ${touch}`);
      assert.equal(result.refusedTouch, touch);
    }
  }
});

test('escalation keeps standalone ladder and connected CEO then Peter', () => {
  let assignment = assignRepair({ trigger: 'dashboard_injected_failure', breakClass: 'presentation' });
  assignment = escalateRepair(assignment, 'low_confidence');
  assert.equal(assignment.owner, 'herdr_repair_agent');
  assert.equal(assignment.model, 'glm-5.3');
  assignment = escalateRepair(assignment, 'checker_disagreement');
  assert.equal(assignment.model, 'kimi-k3.1-pro');
  assignment = escalateRepair(assignment, 'repeated_failure');
  assert.equal(assignment.model, 'helium');
  assignment = escalateRepair(assignment, 'authority_exhausted');
  assert.equal(assignment.owner, 'peter');
  assert.equal(assignment.needsPeterApproval, true);

  let connected = assignRepair({ trigger: 'gate_failure',
    action: 'fix_joining_plumbing' }, { mode: 'connected' });
  connected = escalateRepair(connected, 'authority_exhausted');
  assert.equal(connected.owner, 'peter');
  assert.equal(connected.model, null);
  assert.equal(connected.needsPeterApproval, true);
});

test('injected break repairs inside boundaries, tests, and audits', async () => {
  const auditStore = createMemoryAuditStore();
  let restarted = false;
  const result = await executeRepair(
    { trigger: 'sequencer_death', action: 'restart', target: 'queue-sequencer' },
    { auditStore, handlers: { restart: async () => { restarted = true; return { ok: true }; } },
      runTests: async () => ({ ok: true, passed: 3 }) });
  assert.equal(result.ok, true);
  assert.equal(restarted, true);
  assert.equal(result.mergeReady, true);
  const actions = auditStore.entries().map((entry) => entry.action);
  assert.deepEqual(actions, ['auto_repair.detected', 'auto_repair.assigned',
    'auto_repair.repaired', 'auto_repair.tests_passed']);
  assert.equal(auditStore.verify().ok, true);
});

test('agent repair executes standalone and hands over connected without double execution', async () => {
  const auditStore = createMemoryAuditStore();
  let runs = 0;
  const handlers = { fix_joining_plumbing: async () => {
    runs += 1; return { ok: true }; } };
  const standalone = await executeRepair(
    { trigger: 'gate_failure', breakClass: 'joining_plumbing_code', action: 'fix_joining_plumbing' },
    { auditStore, handlers, runTests: async () => ({ ok: true }) });
  assert.equal(standalone.ok, true);
  assert.equal(standalone.assignment.owner, 'herdr_repair_agent');
  assert.equal(runs, 1);
  const connected = await executeRepair(
    { trigger: 'gate_failure', breakClass: 'joining_plumbing_code', action: 'fix_joining_plumbing' },
    { auditStore, handlers, mode: 'connected',
      runTests: async () => ({ ok: true }) });
  assert.equal(connected.ok, false);
  assert.equal(connected.handedOver, true);
  assert.equal(connected.status, 'handed_to_paperclip_ceo');
  assert.equal(connected.assignment.owner, 'paperclip_ceo');
  assert.equal(runs, 1);
});

test('failed tests roll back and never become merge ready', async () => {
  const auditStore = createMemoryAuditStore();
  let rolledBack = false;
  const result = await executeRepair(
    { trigger: 'sequencer_death', action: 'rebuild_derived_records' },
    { auditStore,
      handlers: { rebuild_derived_records: async () => ({ ok: true, rollback: async () => { rolledBack = true; } }) },
      runTests: async () => ({ ok: false, passed: 1, failed: 2 }) });
  assert.equal(result.ok, false);
  assert.equal(result.mergeReady, false);
  assert.equal(rolledBack, true);
  assert.ok(auditStore.entries().some((entry) => entry.action === 'auto_repair.rolled_back'));
});

test('outside boundary repair refuses, runs nothing, and audits refusal', async () => {
  const auditStore = createMemoryAuditStore();
  let ran = false;
  const result = await executeRepair(
    { trigger: 'gate_failure', action: 'fix_joining_plumbing', touches: ['oracle_code'] },
    { auditStore, handlers: { fix_joining_plumbing: async () => { ran = true; return { ok: true }; } },
      runTests: async () => ({ ok: true }) });
  assert.equal(result.ok, false);
  assert.equal(ran, false);
  assert.equal(result.needsPeterApproval, true);
  assert.ok(auditStore.entries().some((entry) => entry.action === 'auto_repair.refused'));
});

test('injected break proof and daily score name outcomes', async () => {
  const proof = await injectedBreakProof();
  assert.equal(proof.ok, true);
  assert.ok(proof.cases.length >= 4);
  const score = repairDailyScore(proof.auditEntries);
  assert.ok(score.repaired >= 1);
  assert.ok(score.refused >= 1);
  assert.ok(score.rolledBack >= 1);
});
