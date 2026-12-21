import test from 'node:test';
import assert from 'node:assert/strict';
import {
  CHANNELS, SECTIONS, defaultToolRegistry, registerChannel,
  createNotificationRouter, lockScreenPayload, checkPermission,
  requestElevation, recertificationState, attemptedMisuseMatrix,
  notificationAccessSummary,
} from '../notification-rbac.mjs';

const wiredRegistry = () => {
  let registry = defaultToolRegistry();
  for (const channel of CHANNELS) {
    const result = registerChannel(registry, { channel, consent: 'owner',
      destinationLabel: `${channel} destination`, destinationVerified: true,
      credentialRef: `vault:notify/${channel}`, actor: 'local-admin' });
    assert.equal(result.ok, true);
    registry = result.registry;
  }
  return registry;
};
const fakeTools = (calls) => Object.fromEntries(CHANNELS.map((channel) => [
  channel, async (call) => { calls.push({ channel, call });
    return { receiptId: `receipt-${channel}` }; }]));

test('board blocking alert reaches phone, sound, Slack, Telegram, WhatsApp', async () => {
  const calls = [];
  const router = createNotificationRouter({ registry: wiredRegistry(),
    tools: fakeTools(calls), now: () => Date.parse('2026-12-21T10:00:00Z') });
  const result = await router.route({ severity: 'board_blocking',
    source: 'board', title: 'Board withheld' });
  assert.equal(result.ok, true);
  assert.deepEqual(calls.map((c) => c.channel),
    ['phone', 'sound', 'slack', 'telegram', 'whatsapp']);
  assert.equal(result.receipts.every((r) => r.state === 'delivered'), true);
  assert.equal(result.alert.ackDeadlineAt, '2026-12-21T10:15:00.000Z');
});

test('lock screen payload strips identity, slip code, and pick', () => {
  const payload = lockScreenPayload({ id: 'alert-1', severity: 'board_blocking',
    title: 'Board withheld', at: '2026-12-21T10:00:00Z',
    subscriberId: 'secret-user', slipCode: 'ABC123', pick: 'Over 2.5' });
  assert.equal(JSON.stringify(payload).includes('secret-user'), false);
  assert.equal(JSON.stringify(payload).includes('ABC123'), false);
  assert.equal(JSON.stringify(payload).includes('Over 2.5'), false);
});

test('quiet hours hold non blocking alerts and never board blocking', async () => {
  const calls = [];
  // 23:30 West Africa Time is 22:30 UTC.
  const router = createNotificationRouter({ registry: wiredRegistry(),
    tools: fakeTools(calls), now: () => Date.parse('2026-12-21T22:30:00Z') });
  const held = await router.route({ severity: 'degraded_quality',
    source: 'vendor', title: 'Vendor slow' });
  assert.equal(held.quietHoursHeld, true);
  assert.equal(calls.length, 0);
  const urgent = await router.route({ severity: 'board_blocking',
    source: 'board', title: 'Board withheld' });
  assert.equal(urgent.quietHoursHeld, false);
  assert.equal(calls.length, 5);
});

test('duplicate alerts deduplicate and acknowledgement stops escalation', async () => {
  let clock = Date.parse('2026-12-21T10:00:00Z');
  const calls = [];
  const router = createNotificationRouter({ registry: wiredRegistry(),
    tools: fakeTools(calls), now: () => clock });
  const first = await router.route({ severity: 'board_blocking',
    source: 'board', title: 'Board withheld' });
  const again = await router.route({ severity: 'board_blocking',
    source: 'board', title: 'Board withheld' });
  assert.equal(again.deduplicated, true);
  assert.equal(again.alert.occurrences, 2);
  clock += 16 * 60000;
  const escalated = await router.escalateOverdue();
  assert.deepEqual(escalated.escalated, [first.alert.id]);
  router.acknowledge(first.alert.id, 'local-admin');
  clock += 60 * 60000;
  assert.deepEqual((await router.escalateOverdue()).escalated, []);
});

test('unwired channels dead letter by name, never pretend delivery', async () => {
  const router = createNotificationRouter({ now: () => Date.parse('2026-12-21T10:00:00Z') });
  const result = await router.route({ severity: 'board_blocking',
    source: 'board', title: 'Board withheld' });
  assert.equal(result.receipts.every((r) => r.state === 'dead_letter'
    && r.reason === 'channel_not_wired'), true);
  assert.equal(router.state().deadLetters.length, 5);
});

test('credential values are refused, vault references accepted', () => {
  const refused = registerChannel(defaultToolRegistry(), { channel: 'slack',
    consent: 'owner', destinationLabel: 'alerts', destinationVerified: true,
    credentialRef: ['xox', 'b-placeholder'].join(''), actor: 'local-admin' });
  assert.equal(refused.ok, false);
  assert.equal(refused.error, 'credential_must_be_vault_reference');
});

test('permission catalogue covers every section and action', () => {
  const summary = notificationAccessSummary();
  assert.equal(summary.permissionCount, SECTIONS.length * 4);
  assert.equal(summary.sections.includes('notifications'), true);
  assert.equal(summary.sections.includes('access'), true);
  assert.equal(checkPermission({ role: 'viewer', section: 'payments',
    action: 'view' }).ok, false);
  assert.equal(checkPermission({ role: 'support', section: 'support',
    action: 'operate' }).ok, true);
  assert.equal(checkPermission({ role: 'support', section: 'payments',
    action: 'view' }).ok, false);
  assert.equal(checkPermission({ role: 'operator', section: 'operations',
    action: 'export' }).error, 'permission_denied');
  assert.equal(checkPermission({ role: 'admin', section: 'operations',
    action: 'export' }).error, 'purpose_and_case_required');
  assert.equal(checkPermission({ role: 'admin', section: 'access',
    action: 'administer' }).error, 'step_up_required');
});

test('elevation needs second approver, expiry bound, separation of duties', () => {
  assert.equal(requestElevation({ requester: 'a', permission: 'payments:administer',
    reason: 'reconcile', approver: 'a' }).error, 'second_approver_required');
  assert.equal(requestElevation({ requester: 'a', permission: 'payments:administer',
    reason: 'reconcile', approver: 'b', hours: 9 }).error, 'expiry_out_of_bounds');
  assert.equal(requestElevation({ requester: 'a',
    requesterPermissions: ['audit:administer'], permission: 'payments:administer',
    reason: 'reconcile', approver: 'b' }).error, 'separation_of_duties');
  const granted = requestElevation({ requester: 'a',
    permission: 'notifications:operate', reason: 'wire Slack', approver: 'b',
    hours: 2, now: Date.parse('2026-12-21T10:00:00Z') });
  assert.equal(granted.ok, true);
  assert.equal(granted.grant.expiresAt, '2026-12-21T12:00:00.000Z');
});

test('monthly recertification names overdue records', () => {
  const state = recertificationState([
    { id: 'fresh', grantedAt: '2026-12-01T00:00:00Z' },
    { id: 'stale', grantedAt: '2026-10-01T00:00:00Z' },
  ], Date.parse('2026-12-21T10:00:00Z'));
  assert.equal(state[0].recertification, 'current');
  assert.equal(state[1].recertification, 'overdue');
});

test('attempted misuse matrix covers every role, section, and action', () => {
  const matrix = attemptedMisuseMatrix();
  assert.equal(matrix.ok, true);
  assert.equal(matrix.checked, 4 * SECTIONS.length * 4);
  assert.equal(matrix.unexpected.length, 0);
});
