import assert from 'node:assert/strict';
import test from 'node:test';
import { createMemoryAuditStore } from '../audit-store.mjs';
import {
  authorizeRepairSubsystem, createRepairController,
  FAILBACK_AFTER_MS, BOARD_BLOCKING_SLACK_AFTER_MS,
} from '../repair-controller.mjs';

test('dispatcher never stops: standalone executes, connected passes to CEO', () => {
  let at = Date.parse('2026-12-23T16:00:00Z');
  const auditStore = createMemoryAuditStore();
  const notices = [];
  const controller = createRepairController({
    now: () => at, auditStore,
    notifySlack: (notice) => notices.push(notice),
  });
  const standalone = controller.enqueue({
    id: 'repair-1', severity: 'board_blocking', trigger: 'withheld_board',
  });
  assert.equal(standalone.task.executor, 'herdr_repair_agent');
  assert.equal(controller.snapshot().intakeStops, false);

  controller.heartbeat(at);
  const connected = controller.enqueue({
    id: 'repair-2', severity: 'board_blocking', trigger: 'withheld_board',
  });
  assert.equal(connected.task.executor, 'paperclip_ceo');
  assert.equal(connected.task.leaseState, 'awaiting_ceo_acknowledgement');
  assert.equal(controller.enqueue({ id: 'repair-2' }).duplicate, true);
  assert.equal(controller.complete('repair-2', {
    executor: 'herdr_repair_agent',
  }).error, 'repair_lease_held_by_other_executor');
  assert.equal(controller.acknowledge('repair-2').task.state, 'in_flight');
  assert.equal(controller.complete('repair-2', {
    executor: 'paperclip_ceo',
  }).task.state, 'done');
  assert.ok(auditStore.verify().ok);
  assert.ok(notices.some((notice) => notice.kind
    === 'repair_controller_connected'));
});

test('failback: Slack at two minutes, unacknowledged back at five, in-flight unknown', () => {
  let at = Date.parse('2026-12-23T16:00:00Z');
  const notices = [];
  const controller = createRepairController({
    now: () => at, connected: true,
    notifySlack: (notice) => notices.push(notice),
  });
  controller.enqueue({ id: 'waiting', severity: 'board_blocking' });
  controller.enqueue({ id: 'running', severity: 'board_blocking' });
  controller.acknowledge('running');

  at += BOARD_BLOCKING_SLACK_AFTER_MS;
  let result = controller.tick(at);
  assert.equal(result.mode, 'connected');
  assert.deepEqual(result.actions.map((action) => action.taskId), ['waiting']);
  assert.ok(notices.some((notice) => notice.kind
    === 'repair_board_blocking_heartbeat_lost'));

  at += FAILBACK_AFTER_MS - BOARD_BLOCKING_SLACK_AFTER_MS;
  result = controller.tick(at);
  assert.equal(result.mode, 'standalone');
  const waiting = result.tasks.find((task) => task.id === 'waiting');
  const running = result.tasks.find((task) => task.id === 'running');
  assert.equal(waiting.executor, 'herdr_repair_agent');
  assert.equal(waiting.state, 'queued');
  assert.equal(running.executor, 'paperclip_ceo');
  assert.equal(running.state, 'unknown');
  assert.ok(notices.some((notice) => notice.kind
    === 'repair_controller_failed_back'));

  const after = controller.enqueue({ id: 'after-failback' });
  assert.equal(after.task.executor, 'herdr_repair_agent');
});

test('Peter can force either mode and CEO scope keeps tool protections', () => {
  const controller = createRepairController({ connected: true });
  controller.enqueue({ id: 'queued' });
  const forced = controller.forceMode('standalone');
  assert.equal(forced.mode, 'standalone');
  assert.equal(forced.tasks[0].executor, 'herdr_repair_agent');
  assert.equal(controller.forceMode('connected').mode, 'connected');
  assert.equal(controller.forceMode(null).mode, 'connected');

  const allowed = authorizeRepairSubsystem({
    identity: 'paperclip_ceo', action: 'dispatch_repair', touches: [],
  });
  assert.equal(allowed.ok, true);
  assert.equal(allowed.unfetteredInsideSubsystem, true);
  assert.equal(allowed.operatorRoleRequired, false);
  assert.equal(allowed.stepUpRequired, false);
  assert.equal(allowed.reasonRequired, false);
  for (const touch of ['oracle_code', 'money_movement', 'credentials',
    'standing_rule']) {
    const refused = authorizeRepairSubsystem({
      identity: 'paperclip_ceo', touches: [touch],
    });
    assert.equal(refused.ok, false, touch);
    assert.equal(refused.needsPeterApproval, true, touch);
  }
});
