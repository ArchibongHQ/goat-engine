import test from 'node:test';
import assert from 'node:assert/strict';
import {
  CHANNELS, SECTIONS, ACTIVE_PUSH_CHANNELS, INACTIVE_CHANNELS,
  SEVERITY_ROUTES, defaultToolRegistry, registerChannel,
  createNotificationRouter, lockScreenPayload, checkPermission,
  soundEligibleUsers,
  requestElevation, assignPermission, revokePermission,
  recertificationState, attemptedMisuseMatrix,
  notificationAccessSummary, SECTIONS as ALL_SECTIONS, ACTIONS,
} from '../notification-rbac.mjs';

const wiredRegistry = () => {
  const result = registerChannel(defaultToolRegistry(), { channel: 'slack',
    consent: 'owner', destinationLabel: 'slack destination',
    destinationVerified: true, credentialRef: 'vault:notify/slack',
    actor: 'local-admin' });
  assert.equal(result.ok, true);
  return result.registry;
};
const fakeTools = (calls) => Object.fromEntries(CHANNELS.map((channel) => [
  channel, async (call) => { calls.push({ channel, call });
    return { receiptId: `receipt-${channel}` }; }]));

test('board blocking alert pushes to Slack only', async () => {
  const calls = [];
  const router = createNotificationRouter({ registry: wiredRegistry(),
    tools: fakeTools(calls), now: () => Date.parse('2026-12-21T10:00:00Z') });
  const result = await router.route({ severity: 'board_blocking',
    source: 'board', title: 'Board withheld' });
  assert.equal(result.ok, true);
  assert.deepEqual(calls.map((c) => c.channel), ['slack']);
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
  assert.equal(calls.length, 1);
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

test('unwired Slack dead letters by name, never pretend delivery', async () => {
  const router = createNotificationRouter({ now: () => Date.parse('2026-12-21T10:00:00Z') });
  const result = await router.route({ severity: 'board_blocking',
    source: 'board', title: 'Board withheld' });
  assert.equal(result.receipts.every((r) => r.state === 'dead_letter'
    && r.reason === 'channel_not_wired'), true);
  assert.equal(router.state().deadLetters.length, 1);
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
    action: 'export' }).error, 'permission_denied');
  assert.equal(checkPermission({ role: 'admin', section: 'access',
    action: 'administer' }).error, 'permission_denied');
  assert.equal(checkPermission({ role: 'owner', section: 'operations',
    action: 'export' }).ok, true);
  assert.equal(checkPermission({ role: 'owner', section: 'access',
    action: 'administer' }).ok, true);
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
  assert.equal(matrix.checked, 5 * SECTIONS.length * 4);
  assert.equal(matrix.unexpected.length, 0);
});

test('non Slack push channels are inactive and refused at registration', () => {
  assert.deepEqual(ACTIVE_PUSH_CHANNELS, ['slack']);
  for (const route of Object.values(SEVERITY_ROUTES)) {
    assert.deepEqual(route, ['slack']);
  }
  for (const channel of INACTIVE_CHANNELS) {
    const result = registerChannel(defaultToolRegistry(), { channel,
      consent: 'owner', destinationLabel: 'destination',
      destinationVerified: true, credentialRef: `vault:notify/${channel}`,
      actor: 'local-admin' });
    assert.equal(result.ok, false, channel);
    assert.equal(result.error, 'channel_inactive_slack_only', channel);
    assert.equal(defaultToolRegistry()[channel].state, 'inactive', channel);
    assert.equal(defaultToolRegistry()[channel].active, false, channel);
  }
  const sound = registerChannel(defaultToolRegistry(), { channel: 'sound',
    consent: 'owner', destinationLabel: 'global sound',
    destinationVerified: true, credentialRef: 'vault:notify/sound',
    actor: 'local-admin' });
  assert.equal(sound.ok, false);
  assert.equal(sound.error, 'sound_is_per_user_section_scoped');
});

test('injected non Slack tools are never called, even if hand wired', async () => {
  const calls = [];
  const registry = wiredRegistry();
  for (const channel of INACTIVE_CHANNELS) {
    registry[channel] = { ...registry[channel], state: 'wired',
      destinationVerified: true, credentialRef: `vault:notify/${channel}` };
  }
  const router = createNotificationRouter({ registry,
    tools: fakeTools(calls), now: () => Date.parse('2026-12-21T10:00:00Z') });
  await router.route({ severity: 'board_blocking', source: 'board',
    title: 'Board withheld' });
  assert.deepEqual(calls.map((c) => c.channel), ['slack']);
});

test('sound goes only to users permitted for the alert section', async () => {
  const calls = [];
  const router = createNotificationRouter({ registry: wiredRegistry(),
    tools: fakeTools(calls), now: () => Date.parse('2026-12-21T10:00:00Z') });
  const soundUsers = [
    { id: 'accounts-user', role: 'support', soundSections: ['accounts'] },
    { id: 'payments-user', grants: [{ permission: 'payments:view' }],
      soundSections: ['payments'] },
    { id: 'muted-accounts-user', role: 'support', soundEnabled: false,
      soundSections: ['accounts'] },
    { id: 'wrong-section-user', role: 'support',
      soundSections: ['payments'] },
    { id: 'no-permission-user', role: 'viewer',
      soundSections: ['accounts'] },
  ];
  const result = await router.route({ severity: 'money_or_account',
    source: 'accounts', section: 'accounts', title: 'Account alert',
    soundUsers });
  assert.equal(result.ok, true);
  assert.deepEqual(calls.map((c) => c.channel), ['slack', 'sound']);
  const soundCall = calls.find((c) => c.channel === 'sound');
  assert.equal(soundCall.call.recipient, 'accounts-user');
  assert.equal(soundCall.call.section, 'users');
  const soundReceipts = result.receipts.filter((r) => r.channel === 'sound');
  assert.deepEqual(soundReceipts.map((r) => r.recipient), ['accounts-user']);
});

test('sound is never global without a section and named users', async () => {
  const calls = [];
  const router = createNotificationRouter({ registry: wiredRegistry(),
    tools: fakeTools(calls), now: () => Date.parse('2026-12-21T10:00:00Z') });
  await router.route({ severity: 'board_blocking', source: 'board',
    title: 'Board withheld',
    soundUsers: [{ id: 'operator-user', role: 'operator' }] });
  await router.route({ severity: 'board_blocking', source: 'board',
    section: 'board', title: 'Second board alert' });
  assert.deepEqual(calls.map((c) => c.channel), ['slack', 'slack']);
});

test('escalation stays Slack only with section scoped sound', async () => {
  let clock = Date.parse('2026-12-21T10:00:00Z');
  const calls = [];
  const router = createNotificationRouter({ registry: wiredRegistry(),
    tools: fakeTools(calls), now: () => clock });
  await router.route({ severity: 'board_blocking', source: 'accounts',
    section: 'accounts', title: 'Account alert',
    soundUsers: [{ id: 'accounts-user', role: 'support',
      soundSections: ['accounts'] },
    { id: 'payments-user', grants: [{ permission: 'payments:view' }],
      soundSections: ['payments'] }] });
  calls.length = 0;
  clock += 16 * 60000;
  const escalated = await router.escalateOverdue();
  assert.equal(escalated.escalated.length, 1);
  assert.deepEqual(calls.map((c) => c.channel), ['slack', 'sound']);
  assert.equal(calls[1].call.recipient, 'accounts-user');
});

test('owner is unfettered in every section and action', () => {
  for (const section of ALL_SECTIONS) {
    for (const action of ACTIONS) {
      const result = checkPermission({ role: 'owner', section, action });
      assert.equal(result.ok, true, `${section}:${action}`);
      assert.equal(result.via, 'owner_unfettered');
    }
  }
});

test('owner assigns and revokes admin access with expiry', () => {
  const now = Date.parse('2026-12-21T10:00:00Z');
  assert.equal(assignPermission({ actorRole: 'admin',
    subject: 'local-admin', permission: 'payments:view', now }).error,
  'owner_assignment_only');
  const assigned = assignPermission({ actor: 'local-owner',
    actorRole: 'owner', subject: 'local-admin',
    permission: 'payments:administer', days: 7, now });
  assert.equal(assigned.ok, true);
  assert.equal(assigned.grant.expiresAt, '2026-12-28T10:00:00.000Z');
  assert.equal(checkPermission({ role: 'admin',
    grants: [assigned.grant], section: 'payments', action: 'administer',
    steppedUpAt: now, now }).ok, true);
  assert.equal(checkPermission({ role: 'admin',
    grants: [assigned.grant], section: 'payments', action: 'administer',
    steppedUpAt: now, now: now + 8 * 86400000 }).ok, false);
  const revoked = revokePermission({ actor: 'local-owner',
    actorRole: 'owner', grant: assigned.grant, now });
  assert.equal(revoked.ok, true);
  assert.equal(checkPermission({ role: 'admin',
    grants: [revoked.grant], section: 'payments', action: 'administer',
    steppedUpAt: now, now }).ok, false);
  assert.equal(revokePermission({ actorRole: 'admin',
    grant: assigned.grant, now }).error, 'owner_assignment_only');
});

test('unwired Slack route reads not delivered with dead letter state', async () => {
  const router = createNotificationRouter({ now: () => Date.parse('2026-12-21T10:00:00Z') });
  const result = await router.route({ severity: 'board_blocking', source: 'board' });
  assert.equal(result.delivered, false);
  assert.equal(result.state, 'dead_letter');
  assert.deepEqual(result.deadLetterReasons, ['channel_not_wired']);
});

test('unwired escalation dead letters and does not claim delivery', async () => {
  let at = Date.parse('2026-12-21T10:00:00Z');
  const router = createNotificationRouter({ now: () => at });
  const first = await router.route({ severity: 'board_blocking', source: 'board' });
  const before = router.state().deadLetters.length;
  at += 16 * 60000;
  const result = await router.escalateOverdue();
  assert.equal(result.delivered, false);
  assert.deepEqual(result.escalated, []);
  assert.deepEqual(result.deadLettered, [first.alert.id]);
  assert.equal(router.state().deadLetters.length, before + 1);
  assert.equal(router.state().deadLetters.at(-1).reason, 'channel_not_wired');
});

test('quiet held degraded alert does not escalate by sound at night', async () => {
  let at = Date.parse('2026-12-21T22:30:00Z');
  const calls = [];
  const router = createNotificationRouter({ registry: wiredRegistry(),
    tools: fakeTools(calls), now: () => at });
  const held = await router.route({ severity: 'degraded_quality', source: 'vendor',
    section: 'vendors', soundUsers: [{ id: 'u1', role: 'owner' }] });
  assert.equal(held.delivered, false);
  assert.equal(held.state, 'quiet_hours_held');
  at += 121 * 60000;
  const result = await router.escalateOverdue();
  assert.deepEqual(result.escalated, []);
  assert.deepEqual(result.held, [held.alert.id]);
  assert.equal(calls.length, 0);
});

test('distinct incidents from one source both alert', async () => {
  const calls = [];
  const router = createNotificationRouter({ registry: wiredRegistry(),
    tools: fakeTools(calls), now: () => Date.parse('2026-12-21T10:00:00Z') });
  const a = await router.route({ severity: 'board_blocking', source: 'board',
    section: 'board', incidentId: 'inc-1', stateChange: 'opened' });
  const b = await router.route({ severity: 'board_blocking', source: 'board',
    section: 'board', incidentId: 'inc-2', stateChange: 'opened' });
  assert.equal(a.deduplicated, false);
  assert.equal(b.deduplicated, false);
  assert.notEqual(a.alert.id, b.alert.id);
  assert.equal(calls.length, 2);
});

test('repeat opened event deduplicates with count and last seen rising', async () => {
  let at = Date.parse('2026-12-21T10:00:00Z');
  const calls = [];
  const router = createNotificationRouter({ registry: wiredRegistry(),
    tools: fakeTools(calls), now: () => at });
  const first = await router.route({ severity: 'board_blocking', source: 'board',
    incidentId: 'inc-1', stateChange: 'opened' });
  at += 60000;
  const again = await router.route({ severity: 'board_blocking', source: 'board',
    incidentId: 'inc-1', stateChange: 'opened' });
  assert.equal(again.deduplicated, true);
  assert.equal(again.alert.occurrences, 2);
  assert.equal(again.alert.lastSeenAt, '2026-12-21T10:01:00.000Z');
  assert.equal(first.alert.incidentId, 'inc-1');
  assert.equal(calls.length, 1);
  const worsened = await router.route({ severity: 'board_blocking', source: 'board',
    incidentId: 'inc-1', stateChange: 'worsened' });
  assert.equal(worsened.deduplicated, false);
  assert.equal(calls.length, 2);
});

test('resolved after delivered opening sends once', async () => {
  const calls = [];
  const router = createNotificationRouter({ registry: wiredRegistry(),
    tools: fakeTools(calls), now: () => Date.parse('2026-12-21T10:00:00Z') });
  await router.route({ severity: 'board_blocking', source: 'board',
    incidentId: 'inc-1', stateChange: 'opened' });
  const resolved = await router.route({ severity: 'board_blocking', source: 'board',
    incidentId: 'inc-1', stateChange: 'resolved' });
  assert.equal(resolved.delivered, true);
  const again = await router.route({ severity: 'board_blocking', source: 'board',
    incidentId: 'inc-1', stateChange: 'resolved' });
  assert.equal(again.deduplicated, true);
  assert.equal(calls.length, 2);
});

test('resolved with no opening sends nothing and records why', async () => {
  const calls = [];
  const router = createNotificationRouter({ registry: wiredRegistry(),
    tools: fakeTools(calls), now: () => Date.parse('2026-12-21T10:00:00Z') });
  const result = await router.route({ severity: 'board_blocking', source: 'board',
    incidentId: 'inc-missing', stateChange: 'resolved' });
  assert.equal(result.delivered, false);
  assert.equal(result.state, 'suppressed_no_opening');
  assert.equal(calls.length, 0);
  assert.equal(router.state().suppressedEvents.length, 1);
  assert.equal(router.state().suppressedEvents[0].reason,
    'no_delivered_or_dead_lettered_opening');
  const noIdentity = await router.route({ severity: 'board_blocking',
    source: 'board', stateChange: 'healed' });
  assert.equal(noIdentity.state, 'suppressed_no_opening');
  assert.equal(calls.length, 0);
});

test('healed after dead lettered opening routes by name', async () => {
  const router = createNotificationRouter({
    now: () => Date.parse('2026-12-21T10:00:00Z') });
  const opened = await router.route({ severity: 'board_blocking', source: 'board',
    incidentId: 'inc-1', stateChange: 'opened' });
  assert.equal(opened.state, 'dead_letter');
  const healed = await router.route({ severity: 'board_blocking', source: 'board',
    incidentId: 'inc-1', stateChange: 'healed' });
  assert.equal(healed.state, 'dead_letter');
  assert.deepEqual(healed.deadLetterReasons, ['channel_not_wired']);
});

test('invalid incident identity and state change refuse by name', async () => {
  const router = createNotificationRouter({
    now: () => Date.parse('2026-12-21T10:00:00Z') });
  assert.equal((await router.route({ severity: 'board_blocking', source: 'board',
    incidentId: 'bad id with spaces', stateChange: 'opened' })).error,
  'invalid_incident_identity');
  assert.equal((await router.route({ severity: 'board_blocking', source: 'board',
    incidentId: 'inc-1', stateChange: 'exploded' })).error,
  'unknown_state_change');
});

test('repeat suppressed closing notices dedupe with count and clean section', async () => {
  const calls = [];
  const router = createNotificationRouter({ registry: wiredRegistry(),
    tools: fakeTools(calls), now: () => Date.parse('2026-12-21T10:00:00Z') });
  const hostile = `https://evil.example/${'x'.repeat(100000)}`;
  for (let i = 0; i < 300; i += 1) {
    const result = await router.route({ severity: 'board_blocking',
      source: 'board', section: hostile,
      incidentId: 'inc-missing', stateChange: 'resolved' });
    assert.equal(result.state, 'suppressed_no_opening');
  }
  const suppressed = router.state().suppressedEvents;
  assert.equal(suppressed.length, 1);
  assert.equal(suppressed[0].count, 300);
  assert.equal(suppressed[0].section, null);
  assert.equal(JSON.stringify(suppressed).includes('evil.example'), false);
  assert.equal(calls.length, 0);

  const honest = createNotificationRouter({ registry: wiredRegistry(),
    tools: fakeTools([]), now: () => Date.parse('2026-12-21T10:00:00Z') });
  await honest.route({ severity: 'board_blocking', source: 'board',
    section: 'board', incidentId: 'inc-missing', stateChange: 'resolved' });
  assert.equal(honest.state().suppressedEvents[0].section, 'board');
  assert.equal(honest.state().suppressedEvents[0].count, 1);
});

test('closing routes when a later opening state alert was delivered', async () => {
  let at = Date.parse('2026-12-21T22:30:00Z');
  const calls = [];
  const router = createNotificationRouter({ registry: wiredRegistry(),
    tools: fakeTools(calls), now: () => at });
  const opened = await router.route({ severity: 'degraded_quality',
    source: 'vendor', section: 'vendors',
    incidentId: 'inc-1', stateChange: 'opened' });
  assert.equal(opened.state, 'quiet_hours_held');
  at = Date.parse('2026-12-22T05:00:00Z');
  const worsened = await router.route({ severity: 'degraded_quality',
    source: 'vendor', section: 'vendors',
    incidentId: 'inc-1', stateChange: 'worsened' });
  assert.equal(worsened.delivered, true);
  const resolved = await router.route({ severity: 'degraded_quality',
    source: 'vendor', section: 'vendors',
    incidentId: 'inc-1', stateChange: 'resolved' });
  assert.equal(resolved.delivered, true);
  assert.equal(calls.length, 2);
});

test('hostile stored collections and rows never crash routing', async () => {
  const calls = [];
  const router = createNotificationRouter({ registry: wiredRegistry(),
    tools: fakeTools(calls), now: () => Date.parse('2026-12-21T10:00:00Z'),
    initialState: { alerts: 'bad', receipts: [null, 42, 'bad'],
      deadLetters: [null], quietQueue: 'bad', suppressedEvents: 'bad' } });
  const missing = await router.route({ severity: 'board_blocking',
    source: 'board', incidentId: 'inc-missing', stateChange: 'resolved' });
  assert.equal(missing.state, 'suppressed_no_opening');
  assert.equal(router.state().suppressedEvents.length, 1);
  assert.equal(calls.length, 0);

  const stored = createNotificationRouter({ registry: wiredRegistry(),
    tools: fakeTools(calls), now: () => Date.parse('2026-12-21T10:00:00Z'),
    initialState: {
      alerts: [{ id: 'alert-9', severity: 'board_blocking', source: 'board',
        section: 'board', incidentId: 'inc-1', stateChange: 'opened',
        dedupeKey: 'opening-key', acknowledgedAt: null,
        createdMs: Date.parse('2026-12-21T09:00:00Z'), occurrences: 1,
        at: '2026-12-21T09:00:00.000Z', soundUsers: [], escalations: 0,
        ackDeadlineAt: '2026-12-21T09:15:00.000Z' }],
      receipts: [null, { alertId: 'alert-9', channel: 'slack',
        state: 'delivered' }],
      deadLetters: [null, 'bad'], quietQueue: [], suppressedEvents: [] } });
  const resolved = await stored.route({ severity: 'board_blocking',
    source: 'board', section: 'board',
    incidentId: 'inc-1', stateChange: 'resolved' });
  assert.equal(resolved.delivered, true);
  assert.equal(calls.length, 1);
});

test('lifecycle notices cannot invent an incident', async () => {
  const calls = [];
  const router = createNotificationRouter({ registry: wiredRegistry(),
    tools: fakeTools(calls), now: () => Date.parse('2026-12-21T10:00:00Z') });
  const fake = { id: 'alert-99', severity: 'board_blocking', source: 'board',
    section: 'board', incidentId: 'inc-missing', stateChange: 'opened',
    at: '2026-12-21T10:00:00.000Z', soundUsers: [], escalations: 0,
    ackDeadlineAt: '2026-12-21T10:15:00.000Z' };
  const closing = await router.route({ severity: 'board_blocking',
    source: 'board', section: 'board', existingAlert: fake,
    incidentId: 'inc-missing', stateChange: 'resolved' });
  assert.equal(closing.state, 'suppressed_no_opening');
  for (const stateChange of ['acknowledged', 'escalated']) {
    const result = await router.route({ severity: 'board_blocking',
      source: 'board', section: 'board',
      incidentId: 'inc-missing', stateChange });
    assert.equal(result.state, 'suppressed_no_opening');
  }
  assert.equal(calls.length, 0);
  const drill = await router.route({ severity: 'board_blocking',
    source: 'board', section: 'board',
    incidentId: 'inc-drill', stateChange: 'drill' });
  assert.equal(drill.delivered, true);
  assert.equal(calls.length, 1);
});

test('throwing getters in stored state never crash routing', async () => {
  const calls = [];
  const now = () => Date.parse('2026-12-21T10:00:00Z');
  const throwing = (row, key) => {
    Object.defineProperty(row, key, { enumerable: true,
      get() { throw new Error('boom'); } });
    return row;
  };
  // A throwing collection getter reads as an absent collection.
  const evilState = throwing({}, 'alerts');
  const fromState = createNotificationRouter({ registry: wiredRegistry(),
    tools: fakeTools(calls), now, initialState: evilState });
  const missing = await fromState.route({ severity: 'board_blocking',
    source: 'board', incidentId: 'inc-missing', stateChange: 'resolved' });
  assert.equal(missing.state, 'suppressed_no_opening');
  // Throwing row fields drop the row, honest rows beside them survive.
  const router = createNotificationRouter({ registry: wiredRegistry(),
    tools: fakeTools(calls), now,
    initialState: {
      alerts: [throwing({ id: 'alert-8' }, 'incidentId'),
        throwing({}, 'id'),
        { id: 'alert-9', severity: 'board_blocking', source: 'board',
          section: 'board', incidentId: 'inc-1', stateChange: 'opened',
          dedupeKey: 'opening-key', acknowledgedAt: null,
          createdMs: Date.parse('2026-12-21T09:00:00Z'), occurrences: 1,
          at: '2026-12-21T09:00:00.000Z', soundUsers: [], escalations: 0,
          ackDeadlineAt: '2026-12-21T09:15:00.000Z' }],
      receipts: [throwing({}, 'alertId'),
        { alertId: 'alert-9', channel: 'slack', state: 'delivered' }],
      deadLetters: [throwing({}, 'alertId')],
      quietQueue: [throwing({}, 'releaseAt')],
      suppressedEvents: [throwing({}, 'incidentId')] } });
  const resolved = await router.route({ severity: 'board_blocking',
    source: 'board', section: 'board',
    incidentId: 'inc-1', stateChange: 'resolved' });
  assert.equal(resolved.delivered, true);
  assert.equal(router.state().alerts.length, 2);
  assert.equal(JSON.stringify(router.state()).includes('alert-8'), false);
});

test('hostile caller section and existingAlert shapes never crash', async () => {
  const calls = [];
  const router = createNotificationRouter({ registry: wiredRegistry(),
    tools: fakeTools(calls), now: () => Date.parse('2026-12-21T10:00:00Z') });
  for (const section of [Object.create(null),
    { toString() { throw new Error('boom'); } }]) {
    const result = await router.route({ severity: 'board_blocking',
      source: 'board', section,
      incidentId: 'inc-missing', stateChange: 'resolved' });
    assert.equal(result.state, 'suppressed_no_opening');
    assert.equal(result.suppressed.section, null);
  }
  const fake = {};
  Object.defineProperty(fake, 'id', { enumerable: true,
    get() { throw new Error('boom'); } });
  const opened = await router.route({ severity: 'board_blocking',
    source: 'board', section: 'board', existingAlert: fake,
    incidentId: 'inc-1', stateChange: 'opened' });
  assert.equal(opened.delivered, true);
  assert.equal(opened.alert.incidentId, 'inc-1');
  // Honest section aliases still read canonical.
  const honest = await router.route({ severity: 'board_blocking',
    source: 'board', section: 'accounts',
    incidentId: 'inc-missing-2', stateChange: 'resolved' });
  assert.equal(honest.suppressed.section, 'users');
});

test('stored suppressed at keeps only a real stored date', () => {
  const router = createNotificationRouter({
    now: () => Date.parse('2026-12-21T10:00:00Z'),
    initialState: { suppressedEvents: [
      { incidentId: 'inc-1', stateChange: 'resolved', source: 'board',
        section: 'board', reason: 'no_delivered_or_dead_lettered_opening',
        at: 'https://evil.example/x', count: 2 },
      { incidentId: 'inc-2', stateChange: 'healed', source: 'board',
        section: 'board', reason: 'no_delivered_or_dead_lettered_opening',
        at: '2026-12-21T09:00:00.000Z', count: 3 },
      { incidentId: 'inc-3', stateChange: 'resolved', source: 'board',
        section: 'board', reason: 'no_delivered_or_dead_lettered_opening',
        at: '2026-13-40T99:99:99.000Z', count: 1 }] } });
  const suppressed = router.state().suppressedEvents;
  assert.equal(JSON.stringify(suppressed).includes('evil.example'), false);
  assert.equal(suppressed.find((row) => row.incidentId === 'inc-1').at, null);
  assert.equal(suppressed.find((row) => row.incidentId === 'inc-2').at,
    '2026-12-21T09:00:00.000Z');
  assert.equal(suppressed.find((row) => row.incidentId === 'inc-3').at, null);
});

test('hostile nested stored fields never crash later paths', async () => {
  const calls = [];
  const now = () => Date.parse('2026-12-21T10:00:00Z');
  const throwingToString = { toString() { throw new Error('boom'); } };
  const honest = { id: 'alert-9', severity: 'board_blocking', source: 'board',
    section: 'board', incidentId: 'inc-1', stateChange: 'opened',
    dedupeKey: 'opening-key', acknowledgedAt: null,
    createdMs: Date.parse('2026-12-21T09:00:00Z'), occurrences: 1,
    at: '2026-12-21T09:00:00.000Z', soundUsers: [], escalations: 0,
    ackDeadlineAt: '2026-12-21T09:15:00.000Z' };
  const router = createNotificationRouter({ registry: wiredRegistry(),
    tools: fakeTools(calls), now,
    initialState: {
      alerts: [{ ...honest, id: 'alert-8', severity: throwingToString },
        { ...honest, id: 'alert-7',
          title: { toJSON() { throw new Error('boom'); } } },
        honest],
      receipts: [{ alertId: 'alert-9', channel: 'slack', state: 'delivered',
        note: { toJSON() { throw new Error('boom'); } } }],
      quietQueue: [{ alertId: 'alert-9', releaseAt: throwingToString },
        { alertId: 'alert-9', releaseAt: '2026-12-21T09:30:00.000Z' }] } });
  // Stored state must stay plain data the caller can persist.
  assert.equal(typeof JSON.stringify(router.state()), 'string');
  // The corrupt severity row drops, honest rows survive unchanged.
  assert.deepEqual(router.state().alerts.map((a) => a.id).sort(),
    ['alert-7', 'alert-9']);
  assert.equal(router.state().alerts.find((a) => a.id === 'alert-9')
    .ackDeadlineAt, '2026-12-21T09:15:00.000Z');
  // A corrupt quiet release time drops its row, the honest row releases.
  assert.equal(router.state().quietQueue.length, 1);
  const released = await router.releaseQuietQueue();
  assert.deepEqual(released.released, ['alert-9']);
  const escalated = await router.escalateOverdue();
  assert.equal(escalated.ok, true);
});

test('frozen handed back rows never crash route acknowledge or escalate', async () => {
  const calls = [];
  let at = Date.parse('2026-12-21T10:00:00Z');
  const router = createNotificationRouter({ registry: wiredRegistry(),
    tools: fakeTools(calls), now: () => at });
  const opened = await router.route({ severity: 'board_blocking',
    source: 'board', section: 'board', incidentId: 'inc-1',
    stateChange: 'opened' });
  // Handed back rows are copies: freezing or editing one cannot
  // freeze or rewrite the stored alert.
  Object.freeze(opened.alert);
  Object.freeze(router.state().alerts[0]);
  try { opened.alert.acknowledgedAt = 'forged'; } catch { /* frozen copy */ }
  assert.equal(router.state().alerts[0].acknowledgedAt, null);
  const again = await router.route({ severity: 'board_blocking',
    source: 'board', section: 'board', existingAlert: opened.alert,
    incidentId: 'inc-1', stateChange: 'opened' });
  assert.equal(again.ok, true);
  const acked = router.acknowledge(opened.alert.id, 'local-admin');
  assert.equal(acked.ok, true);
  Object.freeze(acked.alert);
  at += 3600000;
  const escalated = await router.escalateOverdue();
  assert.equal(escalated.ok, true);
  // A frozen suppressed copy cannot stop the count rising.
  const missing = await router.route({ severity: 'board_blocking',
    source: 'board', incidentId: 'inc-missing', stateChange: 'resolved' });
  Object.freeze(missing.suppressed);
  Object.freeze(router.state().suppressedEvents[0]);
  const missingAgain = await router.route({ severity: 'board_blocking',
    source: 'board', incidentId: 'inc-missing', stateChange: 'resolved' });
  assert.equal(missingAgain.suppressed.count, 2);
});

test('corrupt stored createdMs never crashes or suppresses delivery', async () => {
  const calls = [];
  const nowMs = Date.parse('2026-12-21T10:00:00Z');
  const now = () => nowMs;
  // Learn the dedupe key a fresh board alert carries.
  const learner = createNotificationRouter({ registry: wiredRegistry(),
    tools: fakeTools([]), now });
  const learned = await learner.route({ severity: 'board_blocking',
    source: 'board', section: 'board' });
  const honest = { id: 'alert-9', severity: 'board_blocking', source: 'board',
    section: 'board', incidentId: 'inc-1', stateChange: 'opened',
    dedupeKey: 'opening-key', acknowledgedAt: null,
    createdMs: nowMs - 3600000, occurrences: 1,
    at: '2026-12-21T09:00:00.000Z', soundUsers: [], escalations: 0,
    ackDeadlineAt: '2026-12-21T09:15:00.000Z' };
  const corrupt = [1e20, -1e20, 8640000000000000].map((createdMs, i) => ({
    ...honest, id: `alert-2${i}`, incidentId: null, stateChange: null,
    dedupeKey: `corrupt-${i}`, createdMs, at: null, ackDeadlineAt: null }));
  const future = { ...honest, id: 'alert-30', incidentId: null,
    stateChange: null, dedupeKey: learned.alert.dedupeKey,
    createdMs: nowMs + 10 * 365 * 86400000,
    at: new Date(nowMs + 10 * 365 * 86400000).toISOString(),
    ackDeadlineAt: new Date(nowMs + 10 * 365 * 86400000).toISOString() };
  const router = createNotificationRouter({ registry: wiredRegistry(),
    tools: fakeTools(calls), now,
    initialState: { alerts: [...corrupt, future, honest] } });
  assert.equal(router.state().alerts.some((a) => a.id === 'alert-9'), true);
  assert.equal(router.state().alerts.some((a) => a.id === 'alert-30'), false);
  for (const alert of router.state().alerts) {
    assert.equal(Number.isFinite(Date.parse(alert.ackDeadlineAt)), true);
    assert.equal(alert.createdMs <= nowMs + 300000, true);
  }
  const routed = await router.route({ severity: 'board_blocking',
    source: 'board', section: 'board' });
  assert.equal(routed.delivered, true);
  assert.equal(routed.deduplicated, false);
  assert.equal(calls.length, 1);
});

test('huge stored alert id never collides with a minted id', async () => {
  const calls = [];
  const nowMs = Date.parse('2026-12-21T10:00:00Z');
  const router = createNotificationRouter({ registry: wiredRegistry(),
    tools: fakeTools(calls), now: () => nowMs,
    initialState: { alerts: [{ id: 'alert-100000000000000000000',
      severity: 'cosmetic', source: 'board', section: 'board',
      dedupeKey: 'old-key', acknowledgedAt: null,
      createdMs: nowMs - 7200000, occurrences: 1,
      at: '2026-12-21T08:00:00.000Z', soundUsers: [], escalations: 0,
      ackDeadlineAt: '2026-12-21T09:00:00.000Z' }] } });
  const routed = await router.route({ severity: 'board_blocking',
    source: 'board', section: 'board' });
  assert.equal(routed.delivered, true);
  assert.notEqual(routed.alert.id, 'alert-100000000000000000000');
  assert.equal(router.state().alerts.length, 2);
  assert.equal(router.state().alerts.some(
    (a) => a.id === 'alert-100000000000000000000'), true);
});

test('shared reference copy stays inside one total budget', () => {
  const shared = (depth) => {
    let node = { v: 'x' };
    for (let i = 0; i < depth; i += 1) {
      node = { a: node, b: node, c: node, d: node };
    }
    return node;
  };
  for (const depth of [5, 7]) {
    const router = createNotificationRouter({
      now: () => Date.parse('2026-12-21T10:00:00Z'),
      initialState: { receipts: [{ alertId: 'alert-9', channel: 'slack',
        state: 'delivered', note: shared(depth) }] } });
    const text = JSON.stringify(router.state());
    assert.equal(text.length < 200000, true, `depth ${depth}: ${text.length}`);
  }
  // An honest nested receipt survives whole.
  const honest = createNotificationRouter({
    now: () => Date.parse('2026-12-21T10:00:00Z'),
    initialState: { receipts: [{ alertId: 'alert-9', channel: 'slack',
      state: 'delivered', note: { a: { b: { c: 'kept' } } } }] } });
  assert.equal(honest.state().receipts[0].note.a.b.c, 'kept');
});

test('sound recipient is bounded plain text or no sound', async () => {
  const calls = [];
  const router = createNotificationRouter({ registry: wiredRegistry(),
    tools: fakeTools(calls),
    now: () => Date.parse('2026-12-21T10:00:00Z') });
  const routed = await router.route({ severity: 'board_blocking',
    source: 'board', section: 'board',
    soundUsers: [{ id: { evil: true }, role: 'owner' },
      { id: 'x'.repeat(5000), role: 'owner' },
      { id: 'good-user', role: 'owner' }] });
  assert.equal(routed.delivered, true);
  const soundCalls = calls.filter((c) => c.channel === 'sound');
  assert.deepEqual(soundCalls.map((c) => c.call.recipient), ['good-user']);
});

test('hostile registry and receiptId never rewrite delivery', async () => {
  const registry = new Proxy(wiredRegistry(), {
    ownKeys() { throw new Error('boom'); },
  });
  const tools = fakeTools([]);
  tools.slack = async () => {
    const result = {};
    Object.defineProperty(result, 'receiptId', { enumerable: true,
      get() { throw new Error('boom'); } });
    return result;
  };
  const router = createNotificationRouter({ registry, tools,
    now: () => Date.parse('2026-12-21T10:00:00Z') });
  assert.deepEqual(router.state().registry, {});
  assert.equal(typeof JSON.stringify(router.state()), 'string');
  const routed = await router.route({ severity: 'board_blocking',
    source: 'board', section: 'board' });
  assert.equal(routed.delivered, true);
  assert.equal(router.state().receipts.length, 1);
  assert.equal(router.state().receipts[0].state, 'delivered');
  assert.equal(router.state().receipts[0].receiptId, null);
  assert.equal(router.state().deadLetters.length, 0);
});

test('shared long object keys stay inside the copy budget', () => {
  const keys = Array.from({ length: 8 }, (_, i) => `k${i}${'x'.repeat(10000)}`);
  let node = { v: 'x' };
  for (let i = 0; i < 7; i += 1) {
    const next = {};
    for (const key of keys) next[key] = node;
    node = next;
  }
  const router = createNotificationRouter({
    now: () => Date.parse('2026-12-21T10:00:00Z'),
    initialState: { receipts: [{ alertId: 'alert-9', channel: 'slack',
      state: 'delivered', note: node }] } });
  const text = JSON.stringify(router.state());
  assert.equal(text.length < 500000, true, `length ${text.length}`);
  // Honest keys survive unchanged.
  const honest = createNotificationRouter({
    now: () => Date.parse('2026-12-21T10:00:00Z'),
    initialState: { receipts: [{ alertId: 'alert-9', channel: 'slack',
      state: 'delivered', note: { alpha: { beta: 'kept' } } }] } });
  assert.deepEqual(honest.state().receipts[0].note, { alpha: { beta: 'kept' } });
});

test('clock failing after the send never rewrites delivery', async () => {
  const nowMs = Date.parse('2026-12-21T10:00:00Z');
  // Deliver path: construction and route read a valid time, the
  // receipt read returns an out of range time after the send.
  let tick = 0;
  const calls = [];
  const router = createNotificationRouter({ registry: wiredRegistry(),
    tools: { slack: async (call) => { calls.push(call);
      return { receiptId: 'r1' }; } },
    now: () => { tick += 1; return tick <= 2 ? nowMs : 1e20; } });
  const routed = await router.route({ severity: 'board_blocking',
    source: 'board', section: 'board' });
  assert.equal(routed.delivered, true);
  assert.equal(calls.length, 1);
  assert.equal(router.state().receipts.length, 1);
  assert.equal(router.state().receipts[0].at, '2026-12-21T10:00:00.000Z');
  assert.equal(router.state().deadLetters.length, 0);
  // Escalate path: the receipt clock fails after the escalation
  // send, so the escalated call must stay a receipt, never a
  // dead letter a retry could send twice.
  let clock = nowMs;
  let failReceiptClock = false;
  let escalateReads = 0;
  const escalateCalls = [];
  const escalating = createNotificationRouter({ registry: wiredRegistry(),
    tools: { slack: async (call) => { escalateCalls.push(call);
      return { receiptId: 'r2' }; } },
    now: () => {
      if (!failReceiptClock) return clock;
      escalateReads += 1;
      return escalateReads === 1 ? clock : -1e20;
    } });
  const opened = await escalating.route({ severity: 'board_blocking',
    source: 'board', section: 'board' });
  assert.equal(opened.delivered, true);
  clock = nowMs + 16 * 60000;
  failReceiptClock = true;
  const escalated = await escalating.escalateOverdue();
  assert.equal(escalated.delivered, true);
  assert.equal(escalateCalls.length, 2);
  const escalatedReceipts = escalating.state().receipts
    .filter((row) => row.state === 'escalated');
  assert.equal(escalatedReceipts.length, 1);
  assert.equal(escalatedReceipts[0].at, '2026-12-21T10:00:00.000Z');
  assert.equal(escalating.state().deadLetters.length, 0);
  // An honest advancing clock still stamps the receipt time.
  let honestTick = 0;
  const honest = createNotificationRouter({ registry: wiredRegistry(),
    tools: { slack: async () => ({ receiptId: 'r3' }) },
    now: () => { honestTick += 1; return nowMs + honestTick * 1000; } });
  const honestRouted = await honest.route({ severity: 'board_blocking',
    source: 'board', section: 'board' });
  assert.equal(honestRouted.delivered, true);
  assert.equal(Date.parse(honest.state().receipts[0].at) > nowMs, true);
});

test('finite out of range clock at construction never crashes', () => {
  const nowMs = Date.parse('2026-12-21T10:00:00Z');
  const honest = { id: 'alert-9', severity: 'board_blocking', source: 'board',
    section: 'board', incidentId: 'inc-1', stateChange: 'opened',
    dedupeKey: 'opening-key', acknowledgedAt: null,
    createdMs: nowMs - 3600000, occurrences: 1,
    at: '2026-12-21T09:00:00.000Z', soundUsers: [], escalations: 0,
    ackDeadlineAt: '2026-12-21T09:15:00.000Z' };
  for (const clock of [8640000000000000, 1e20, -1e20]) {
    const router = createNotificationRouter({ registry: wiredRegistry(),
      tools: { slack: async () => ({ receiptId: 'r' }) },
      now: () => clock,
      initialState: { alerts: [{ ...honest, createdMs: undefined,
        at: null, ackDeadlineAt: null }] } });
    assert.equal(typeof JSON.stringify(router.state()), 'string');
    for (const alert of router.state().alerts) {
      assert.equal(Number.isFinite(Date.parse(alert.at)), true);
      assert.equal(Number.isFinite(Date.parse(alert.ackDeadlineAt)), true);
    }
  }
});

test('throwing sound user fields drop only that user', () => {
  const nowMs = Date.parse('2026-12-21T10:00:00Z');
  for (const field of ['soundEnabled', 'soundSections', 'role', 'grants']) {
    const hostile = { id: 'hostile-user', role: 'owner' };
    Object.defineProperty(hostile, field, { enumerable: true,
      get() { throw new Error('boom'); } });
    const out = soundEligibleUsers('board',
      [hostile, { id: 'other-user', role: 'owner' }], nowMs);
    assert.deepEqual(out.map((user) => user.id), ['other-user'], field);
  }
  // Hostile elements inside the section and grant lists drop
  // only that user too.
  for (const field of ['soundSections', 'grants']) {
    const hostileList = [];
    Object.defineProperty(hostileList, '0', { enumerable: true,
      get() { throw new Error('boom'); } });
    hostileList.length = 1;
    const hostile = { id: 'hostile-user', role: 'viewer',
      [field]: hostileList };
    const out = soundEligibleUsers('board',
      [hostile, { id: 'other-user', role: 'owner' }], nowMs);
    assert.deepEqual(out.map((user) => user.id), ['other-user'], field);
  }
  // Honest eligibility is unchanged.
  const honest = soundEligibleUsers('board', [
    { id: 'owner-user', role: 'owner', soundEnabled: true,
      soundSections: ['board'] },
    { id: 'muted-user', role: 'owner', soundEnabled: false },
    { id: 'other-section-user', role: 'owner',
      soundSections: ['payments'] },
  ], nowMs);
  assert.deepEqual(honest.map((user) => user.id), ['owner-user']);
});

test('hostile users collection reads drop only the refused element', async () => {
  const nowMs = Date.parse('2026-12-21T10:00:00Z');
  // Element getter throws: honest user beside it survives.
  const users = [{ id: 'other-user', role: 'owner' }];
  Object.defineProperty(users, '0', { enumerable: true,
    get() { throw new Error('boom'); } });
  users.length = 2; users[1] = { id: 'other-user', role: 'owner' };
  assert.deepEqual(soundEligibleUsers('board', users, nowMs)
    .map((user) => user.id), ['other-user']);
  // Proxy array whose length get throws: no crash, no sound.
  const proxyUsers = new Proxy([{ id: 'other-user', role: 'owner' }], {
    get(target, key, receiver) {
      if (key === 'length') throw new Error('boom');
      return Reflect.get(target, key, receiver);
    } });
  assert.deepEqual(soundEligibleUsers('board', proxyUsers, nowMs), []);
  // Route soundUsers element getter throws: alert still stored,
  // honest user still copied and still hears sound.
  const soundUsers = [];
  Object.defineProperty(soundUsers, '0', { enumerable: true,
    get() { throw new Error('boom'); } });
  soundUsers.length = 2;
  soundUsers[1] = { id: 'owner-user', role: 'owner' };
  const soundCalls = [];
  const router = createNotificationRouter({ registry: wiredRegistry(),
    tools: { slack: async () => ({ receiptId: 'r' }),
      sound: async (call) => { soundCalls.push(call);
        return { receiptId: 's' }; } },
    now: () => nowMs });
  const routed = await router.route({ severity: 'board_blocking',
    source: 'board', section: 'board', soundUsers });
  assert.equal(routed.ok, true);
  assert.equal(routed.delivered, true);
  assert.deepEqual(routed.alert.soundUsers.map((user) => user.id),
    ['owner-user']);
  assert.deepEqual(soundCalls.map((call) => call.recipient),
    ['owner-user']);
  // Route soundUsers proxy length throws: alert still routes.
  const proxySoundUsers = new Proxy([{ id: 'owner-user', role: 'owner' }], {
    get(target, key, receiver) {
      if (key === 'length') throw new Error('boom');
      return Reflect.get(target, key, receiver);
    } });
  const proxyRouter = createNotificationRouter({ registry: wiredRegistry(),
    tools: { slack: async () => ({ receiptId: 'r' }) },
    now: () => nowMs });
  const proxyRouted = await proxyRouter.route({ severity: 'board_blocking',
    source: 'board', section: 'board', soundUsers: proxySoundUsers });
  assert.equal(proxyRouted.ok, true);
  assert.equal(proxyRouted.delivered, true);
  assert.deepEqual(proxyRouted.alert.soundUsers, []);
});

test('echoed identity and error text is cleaned, honest text unchanged', async () => {
  const nowMs = Date.parse('2026-12-21T10:00:00Z');
  const honestStored = { id: 'alert-9', severity: 'board_blocking',
    source: 'board', section: 'board', incidentId: 'inc-1',
    stateChange: 'opened', dedupeKey: 'opening-key',
    acknowledgedAt: null, createdMs: nowMs - 3600000, occurrences: 1,
    at: '2026-12-21T09:00:00.000Z', soundUsers: [], escalations: 0,
    ackDeadlineAt: '2026-12-21T09:15:00.000Z' };
  // Stored alert id with ANSI escape and bidi override: the row
  // drops by name, the honest row beside it survives whole.
  const evilId = 'alert-\u001b[31m\u202eevil';
  const stored = createNotificationRouter({ registry: wiredRegistry(),
    tools: { slack: async () => ({ receiptId: 'r' }) },
    now: () => nowMs,
    initialState: { alerts: [{ ...honestStored, id: evilId },
      honestStored] } });
  assert.deepEqual(stored.state().alerts.map((alert) => alert.id),
    ['alert-9']);
  assert.equal(JSON.stringify(stored.state()).includes('\u001b'), false);
  assert.equal(JSON.stringify(stored.state()).includes('\u202e'), false);
  // Stored acknowledgedBy with control and bidi characters reads
  // back cleaned, honest actor text unchanged.
  const acked = createNotificationRouter({ registry: wiredRegistry(),
    tools: { slack: async () => ({ receiptId: 'r' }) },
    now: () => nowMs,
    initialState: { alerts: [{ ...honestStored,
      acknowledgedAt: '2026-12-21T09:30:00.000Z',
      acknowledgedBy: 'ops\u001b[31m\u202elead' }] } });
  assert.equal(acked.state().alerts[0].acknowledgedBy, 'ops[31mlead');
  // Recipient with bidi or format characters hears no sound.
  for (const id of ['user\u202ename', 'user\u200bname', 'user\u00adname']) {
    assert.deepEqual(soundEligibleUsers('board',
      [{ id, role: 'owner' }], nowMs), [], JSON.stringify(id));
  }
  // Honest recipient still hears sound.
  assert.deepEqual(soundEligibleUsers('board',
    [{ id: 'owner-user', role: 'owner' }], nowMs)
    .map((user) => user.id), ['owner-user']);
  // Tool error text with control and bidi characters dead-letters
  // cleaned, honest error text unchanged.
  const failing = createNotificationRouter({ registry: wiredRegistry(),
    tools: { slack: async () => {
      throw new Error('down\u001b[31m\u202estream'); } },
    now: () => nowMs });
  const failed = await failing.route({ severity: 'board_blocking',
    source: 'board', section: 'board' });
  assert.deepEqual(failed.deadLetterReasons,
    ['tool_failed:down[31mstream']);
  assert.equal(JSON.stringify(failing.state()).includes('\u001b'), false);
  assert.equal(JSON.stringify(failing.state()).includes('\u202e'), false);
  const honestFailing = createNotificationRouter({ registry: wiredRegistry(),
    tools: { slack: async () => { throw new Error('plain failure'); } },
    now: () => nowMs });
  const honestFailed = await honestFailing.route({
    severity: 'board_blocking', source: 'board', section: 'board' });
  assert.deepEqual(honestFailed.deadLetterReasons,
    ['tool_failed:plain failure']);
  // Acknowledge actor echo is cleaned, honest actor unchanged.
  const router = createNotificationRouter({ registry: wiredRegistry(),
    tools: { slack: async () => ({ receiptId: 'r' }) },
    now: () => nowMs });
  const routed = await router.route({ severity: 'board_blocking',
    source: 'board', section: 'board' });
  const acknowledged = router.acknowledge(routed.alert.id,
    'ops\u001b[31m\u202elead');
  assert.equal(acknowledged.alert.acknowledgedBy, 'ops[31mlead');
  const honestAck = router.acknowledge(routed.alert.id, 'ops lead');
  assert.equal(honestAck.alert.acknowledgedBy, 'ops lead');
});

test('fix7 clean class covers separators and default ignorables', async () => {
  const nowMs = Date.parse('2026-12-21T10:00:00Z');
  const UNSAFE = /[\u0000-\u001f\u007f-\u009f\u00ad\u034f\u061c\u115f\u1160\u17b4\u17b5\u180e\u200b-\u200f\u2028\u2029\u202a-\u202e\u2060-\u206f\u2800\u3164\ufe00-\ufe0f\ufeff\uffa0\ufff9-\ufffb]|\u{e0001}|\u{e0020}-\u{e007f}|\u{e0100}-\u{e01ef}/u;
  for (const ch of ['\u2028', '\u2029', '\u034f', '\ufe0f', '\u115f',
    '\u2800', '\u{e0041}', '\u2065', '\u{e0061}']) {
    assert.equal(soundEligibleUsers('board',
      [{ id: `user${ch}name`, role: 'owner' }], nowMs).length, 0);
  }
  // Honest accented and emoji text unchanged.
  assert.equal(soundEligibleUsers('board',
    [{ id: 'renée-\u{1f514}', role: 'owner' }], nowMs).length, 1);
  const failing = createNotificationRouter({ registry: wiredRegistry(),
    tools: { slack: async () => {
      throw new Error('down\u2028stream\u034f\ufe0f'); } },
    now: () => nowMs });
  const failed = await failing.route({ severity: 'board_blocking',
    source: 'board', section: 'board' });
  assert.equal(UNSAFE.test(JSON.stringify(failed.deadLetterReasons)), false);
  assert.equal(UNSAFE.test(JSON.stringify(failing.state())), false);
  const router = createNotificationRouter({ registry: wiredRegistry(),
    tools: { slack: async () => ({ receiptId: 'r' }) },
    now: () => nowMs });
  const routed = await router.route({ severity: 'board_blocking',
    source: 'board', section: 'board' });
  const ack = router.acknowledge(routed.alert.id, 'ops\u2028lead\ufe0f');
  assert.equal(UNSAFE.test(ack.alert.acknowledgedBy), false);
  assert.equal(router.acknowledge(routed.alert.id,
    'renée \u{1f514}').alert.acknowledgedBy, 'renée \u{1f514}');
});

test('fix7 echoed identity surfaces carry no control or bidi text', async () => {
  const nowMs = Date.parse('2026-12-21T10:00:00Z');
  const UNSAFE = /[\u001b\u202e\u2028]/u;
  // Tool receipt identity.
  const router = createNotificationRouter({ registry: wiredRegistry(),
    tools: { slack: async () => ({ receiptId: 'rcpt\u001b[31m\u202eevil' }) },
    now: () => nowMs });
  const routed = await router.route({ severity: 'board_blocking',
    source: 'board', section: 'board' });
  assert.equal(routed.delivered, true);
  assert.equal(UNSAFE.test(JSON.stringify(routed.receipts)), false);
  assert.equal(UNSAFE.test(JSON.stringify(router.state())), false);
  // Stored dedupe key and stored sound user identity.
  const stored = { id: 'alert-9', severity: 'board_blocking',
    source: 'board', section: 'board', incidentId: 'inc-1',
    stateChange: 'opened', dedupeKey: 'key\u001b[31m\u202eevil',
    acknowledgedAt: null, createdMs: nowMs - 3600000, occurrences: 1,
    at: '2026-12-21T09:00:00.000Z',
    soundUsers: [{ id: 'user\u001b[31m\u202eevil', role: 'owner',
      note: 'x\u001b[31m\u202eevil' }],
    escalations: 0, ackDeadlineAt: '2026-12-21T09:15:00.000Z' };
  const storedRouter = createNotificationRouter({
    registry: wiredRegistry(),
    tools: { slack: async () => ({ receiptId: 'r' }) },
    now: () => nowMs, initialState: { alerts: [stored] } });
  assert.equal(UNSAFE.test(JSON.stringify(storedRouter.state())), false);
  // Honest stored sound user survives with eligibility fields.
  const honestStored = createNotificationRouter({
    registry: wiredRegistry(),
    tools: { slack: async () => ({ receiptId: 'r' }) },
    now: () => nowMs,
    initialState: { alerts: [{ ...stored, dedupeKey: 'opening-key',
      soundUsers: [{ id: 'owner-user', role: 'owner' }] }] } });
  assert.equal(honestStored.state().alerts[0].dedupeKey, 'opening-key');
  assert.equal(honestStored.state().alerts[0].soundUsers[0].id,
    'owner-user');
  // Direct lock screen payload.
  const payload = lockScreenPayload({ id: 'alert\u001b[31m\u202eevil',
    severity: 'board_blocking', at: 'now\u2028evil' });
  assert.equal(UNSAFE.test(JSON.stringify(payload)), false);
  const honestPayload = lockScreenPayload({ id: 'alert-1',
    severity: 'board_blocking', at: '2026-12-21T10:00:00.000Z' });
  assert.equal(honestPayload.alertId, 'alert-1');
  assert.equal(honestPayload.at, '2026-12-21T10:00:00.000Z');
  // Channel registration echo.
  const reg = registerChannel(defaultToolRegistry(), { channel: 'slack',
    consent: 'yes\u202eevil', destinationLabel: 'dest\u001b[31m\u202eevil',
    destinationVerified: true, credentialRef: 'vault:notify/slack',
    actor: 'ops\u001b[31m\u202elead' });
  assert.equal(reg.ok, true);
  assert.equal(UNSAFE.test(JSON.stringify(reg.registry)), false);
  const honestReg = registerChannel(defaultToolRegistry(),
    { channel: 'slack', consent: 'owner',
      destinationLabel: 'slack destination', destinationVerified: true,
      credentialRef: 'vault:notify/slack', actor: 'local-admin' });
  assert.equal(honestReg.registry.slack.destinationLabel,
    'slack destination');
  assert.equal(honestReg.registry.slack.registeredBy, 'local-admin');
});

test('fix7 caller collection and text work bounded before the bound', async () => {
  const nowMs = Date.parse('2026-12-21T10:00:00Z');
  // Sparse eligibility collection: holes never materialise and
  // the honest row at the end is still found.
  const sparse = []; sparse.length = 20000000;
  sparse[19999999] = { id: 'owner-user', role: 'owner' };
  const started = Date.now();
  const eligible = soundEligibleUsers('board', sparse, nowMs);
  assert.equal(Date.now() - started < 1000, true);
  assert.equal(eligible.length, 1);
  assert.equal(soundEligibleUsers('board',
    [{ id: 'owner-user', role: 'owner' }], nowMs).length, 1);
  // Direct permission grants element getter drops only that grant.
  const grants = [{ permission: 'payments:view' }];
  Object.defineProperty(grants, '0', { enumerable: true,
    get() { throw new Error('boom'); } });
  const denied = checkPermission({ role: 'viewer', grants,
    section: 'payments', action: 'view', now: nowMs });
  assert.equal(denied.ok, false);
  const granted = checkPermission({ role: 'viewer',
    grants: [{ permission: 'payments:view' }],
    section: 'payments', action: 'view', now: nowMs });
  assert.equal(granted.ok, true);
  // Huge error and actor text bounded before cleaning.
  const huge = 'x'.repeat(20000000);
  const router = createNotificationRouter({ registry: wiredRegistry(),
    tools: { slack: async () => { throw new Error(huge); } },
    now: () => nowMs });
  const errorStarted = Date.now();
  const routed = await router.route({ severity: 'board_blocking',
    source: 'board', section: 'board' });
  assert.equal(Date.now() - errorStarted < 1000, true);
  assert.equal(routed.deadLetterReasons[0].length <= 95, true);
  const ackRouter = createNotificationRouter({
    registry: wiredRegistry(),
    tools: { slack: async () => ({ receiptId: 'r' }) },
    now: () => nowMs });
  const ackRouted = await ackRouter.route({ severity: 'board_blocking',
    source: 'board', section: 'board' });
  const ackStarted = Date.now();
  const ack = ackRouter.acknowledge(ackRouted.alert.id, huge);
  assert.equal(Date.now() - ackStarted < 1000, true);
  assert.equal(ack.alert.acknowledgedBy.length <= 128, true);
});

test('fix8 clean class is the full default ignorable set plus blanks', async () => {
  const nowMs = Date.parse('2026-12-21T10:00:00Z');
  for (const cp of [0x180b, 0x180c, 0x180d, 0x180f, 0xfff0, 0xfff8,
    0x1bca0, 0x1bca3, 0x1d173, 0x1d17a, 0xfffc, 0xfffd]) {
    const ch = String.fromCodePoint(cp);
    assert.equal(soundEligibleUsers('board',
      [{ id: `user${ch}name`, role: 'owner' }], nowMs).length, 0,
    `U+${cp.toString(16)}`);
  }
  // Ill formed identity hears no sound, honest text unchanged.
  assert.equal(soundEligibleUsers('board',
    [{ id: 'user\ud800name', role: 'owner' }], nowMs).length, 0);
  assert.equal(soundEligibleUsers('board',
    [{ id: 'renée-\u{1f514}', role: 'owner' }], nowMs).length, 1);
  // Receipt and actor echo carry none of the shapes, and actor
  // truncation never splits a surrogate pair.
  const router = createNotificationRouter({ registry: wiredRegistry(),
    tools: { slack: async () => ({ receiptId: 'r\u180bx\u{1d173}y' }) },
    now: () => nowMs });
  const routed = await router.route({ severity: 'board_blocking',
    source: 'board', section: 'board' });
  assert.equal(routed.receipts[0].receiptId, null);
  const ack = router.acknowledge(routed.alert.id,
    `ops\u180blead${'a'.repeat(511)}\u{1f514}`);
  assert.equal(ack.alert.acknowledgedBy.includes('\u180b'), false);
  assert.equal(ack.alert.acknowledgedBy.isWellFormed(), true);
  assert.equal(router.acknowledge(routed.alert.id,
    'renée \u{1f514}').alert.acknowledgedBy, 'renée \u{1f514}');
});

test('fix8 refused reads never revive sound in rebuild or eligibility', async () => {
  const nowMs = Date.parse('2026-12-21T10:00:00Z');
  const routeSound = async (user, section = 'board') => {
    const calls = [];
    const router = createNotificationRouter({ registry: wiredRegistry(),
      tools: { slack: async () => ({ receiptId: 'r' }),
        sound: async (call) => { calls.push(call);
          return { receiptId: 's' }; } },
      now: () => nowMs });
    await router.route({ severity: 'board_blocking', source: 'board',
      section, soundUsers: [user] });
    return calls.length;
  };
  const throwing = (object, key) => {
    Object.defineProperty(object, key, { enumerable: true,
      get() { throw new Error('boom'); } });
    return object;
  };
  // Throwing grant date, soundEnabled and soundSections getters.
  for (const key of ['revokedAt', 'expiresAt', 'suspendedAt',
    'recertifyBy']) {
    const grant = throwing({ permission: 'payments:view' }, key);
    assert.equal(await routeSound({ id: 'viewer-user', role: 'viewer',
      grants: [grant] }, 'payments'), 0, key);
  }
  assert.equal(await routeSound(throwing(
    { id: 'owner-user', role: 'owner' }, 'soundEnabled')), 0);
  assert.equal(await routeSound(throwing(
    { id: 'owner-user', role: 'owner' }, 'soundSections')), 0);
  // Throwing grants, grant element and role getters beside a
  // role pass or a live grant.
  assert.equal(await routeSound(throwing(
    { id: 'viewer-user', role: 'viewer' }, 'grants')), 0);
  const elementGrants = [{ permission: 'board:view' }];
  throwing(elementGrants, '0');
  assert.equal(await routeSound({ id: 'viewer-user', role: 'viewer',
    grants: elementGrants }), 0);
  assert.equal(await routeSound(throwing(
    { id: 'viewer-user', grants: [{ permission: 'payments:view' }] },
    'role'), 'payments'), 0);
  // Grants length throw drops the user beside a role pass.
  const lengthGrants = new Proxy([], {
    get(target, property, receiver) {
      if (property === 'length') throw new Error('boom');
      return Reflect.get(target, property, receiver);
    },
    ownKeys() { return ['length']; },
  });
  assert.equal(soundEligibleUsers('board',
    [{ id: 'viewer-user', role: 'viewer', grants: lengthGrants }],
    nowMs).length, 0);
  assert.equal(await routeSound({ id: 'viewer-user', role: 'viewer',
    grants: lengthGrants }), 0);
  // Owner is unfettered: a throwing grants element never mutes
  // the owner, in eligibility or through route rebuild.
  const ownerGrants = [{ permission: 'board:view' }];
  throwing(ownerGrants, '0');
  assert.equal(soundEligibleUsers('board',
    [{ id: 'owner-user', role: 'owner', grants: ownerGrants }],
    nowMs).length, 1);
  assert.equal(await routeSound({ id: 'owner-user', role: 'owner',
    grants: ownerGrants }), 1);
  // A refused grants field itself still drops the owner.
  assert.equal(await routeSound(throwing(
    { id: 'owner-user', role: 'owner' }, 'grants')), 0);
  // Honest users unchanged.
  assert.equal(await routeSound({ id: 'owner-user', role: 'owner' }), 1);
  assert.equal(await routeSound({ id: 'viewer-user', role: 'viewer',
    grants: [{ permission: 'payments:view' }] }, 'payments'), 1);
});

test('fix8 direct permission reads are guarded, single and bounded', () => {
  const nowMs = Date.parse('2026-12-21T10:00:00Z');
  for (const grant of [
    { permission: 'payments:view',
      expiresAt: { toString() { throw new Error('boom'); } } },
    { permission: 'payments:view',
      recertifyBy: { toString() { throw new Error('boom'); } } },
    { permission: 'payments:view', expiresAt: Symbol('x') },
    { permission: 'payments:view', expiresAt: '2026-02-30T10:00:00.000Z' },
  ]) {
    assert.equal(checkPermission({ role: 'viewer', grants: [grant],
      section: 'payments', action: 'view', now: nowMs }).ok, false);
  }
  // A revokedAt getter that changes its answer cannot flip a
  // revoked grant into a live one.
  let reads = 0;
  const flipGrant = { permission: 'payments:view' };
  Object.defineProperty(flipGrant, 'revokedAt', { enumerable: true,
    get() { reads += 1;
      return reads === 1 ? null : '2026-12-20T00:00:00.000Z'; } });
  assert.equal(checkPermission({ role: 'viewer', grants: [flipGrant],
    section: 'payments', action: 'view', now: nowMs }).ok, false);
  // Honest grant unchanged.
  assert.equal(checkPermission({ role: 'viewer',
    grants: [{ permission: 'payments:view',
      expiresAt: '2027-01-21T10:00:00.000Z' }],
    section: 'payments', action: 'view', now: nowMs }).ok, true);
  // Caller section, action and role echo is bounded.
  const huge = 'x'.repeat(1000000);
  const denied = checkPermission({ role: huge, grants: [],
    section: huge, action: huge, now: nowMs });
  assert.equal(denied.ok, false);
  assert.equal(JSON.stringify(denied).length < 1000, true);
});

test('fix8 direct surfaces refuse hostile shapes by name', async () => {
  const nowMs = Date.parse('2026-12-21T10:00:00Z');
  // Lock payload: throwing getters, inconsistent getters and an
  // invalid calendar date.
  const throwingSeverity = lockScreenPayload({
    get severity() { throw new Error('boom'); },
    id: 'alert-1', at: '2026-12-21T10:00:00.000Z' });
  assert.equal(throwingSeverity.severity, null);
  assert.equal(throwingSeverity.alertId, 'alert-1');
  const throwingId = lockScreenPayload({ severity: 'board_blocking',
    get id() { throw new Error('boom'); },
    at: '2026-12-21T10:00:00.000Z' });
  assert.equal(throwingId.alertId, null);
  let severityReads = 0;
  const flipSeverity = lockScreenPayload({
    get severity() { severityReads += 1;
      return severityReads === 1 ? 'board_blocking' : 'cosmetic'; },
    id: 'alert-1', at: '2026-12-21T10:00:00.000Z' });
  assert.equal(flipSeverity.severity, null);
  assert.equal(flipSeverity.title, 'Operations alert');
  assert.equal(lockScreenPayload({ id: 'alert-1',
    severity: 'board_blocking',
    at: '2026-02-30T10:00:00.000Z' }).at, null);
  assert.equal(lockScreenPayload({ id: 'alert-1',
    severity: 'board_blocking', at: '2026-12-21T10:00:00Z' }).at,
  '2026-12-21T10:00:00Z');
  // Registration: null registry, throwing registry entry and
  // throwing argument fields refuse by name, never crash.
  assert.equal(registerChannel(null, { channel: 'slack',
    consent: 'owner', destinationLabel: 'dest' }).ok, false);
  const throwingRegistry = {};
  Object.defineProperty(throwingRegistry, 'slack', { enumerable: true,
    get() { throw new Error('boom'); } });
  assert.equal(registerChannel(throwingRegistry, { channel: 'slack',
    consent: 'owner', destinationLabel: 'dest' }).ok, false);
  const throwingConsent = { channel: 'slack', destinationLabel: 'dest' };
  Object.defineProperty(throwingConsent, 'consent', { enumerable: true,
    get() { throw new Error('boom'); } });
  assert.equal(registerChannel(defaultToolRegistry(),
    throwingConsent).ok, false);
  // Credential reference dot segments refuse.
  assert.equal(registerChannel(defaultToolRegistry(),
    { channel: 'slack', consent: 'owner', destinationLabel: 'dest',
      destinationVerified: true, credentialRef: 'vault:a/../../etc',
      actor: 'ops' }).ok, false);
  // Hand built registry: state echo cleaned, bad credential
  // never reaches the tool.
  const registry = wiredRegistry();
  registry.slack.consent = 'yes\u001b[31m\u202eevil';
  registry.slack.destinationLabel = 'dest\u001b[31m\u202eevil';
  registry.slack.registeredBy = 'ops\u001b[31m\u202eevil';
  registry.slack.credentialRef = 'vault:x\u001b[31m\u202eevil';
  const calls = [];
  const router = createNotificationRouter({ registry,
    tools: { slack: async (call) => { calls.push(call);
      return { receiptId: 'r' }; } },
    now: () => nowMs });
  const stateText = JSON.stringify(router.state().registry);
  assert.equal(stateText.includes('\u001b'), false);
  assert.equal(stateText.includes('\u202e'), false);
  const routed = await router.route({ severity: 'board_blocking',
    source: 'board', section: 'board' });
  assert.equal(routed.delivered, false);
  assert.equal(calls.length, 0);
  // Route source coercion is guarded and bounded.
  const honest = createNotificationRouter({ registry: wiredRegistry(),
    tools: { slack: async () => ({ receiptId: 'r' }) },
    now: () => nowMs });
  const badSource = await honest.route({ severity: 'board_blocking',
    section: 'board',
    source: { toString() { throw new Error('boom'); } } });
  assert.equal(badSource.ok, true);
  assert.equal(badSource.alert.source, 'operations');
  const hugeStarted = Date.now();
  const hugeSource = await honest.route({ severity: 'degraded_quality',
    section: 'board', source: 'x'.repeat(5000000) });
  assert.equal(Date.now() - hugeStarted < 1000, true);
  assert.equal(hugeSource.alert.source.length <= 48, true);
});

test('fix8 stored sound user mute shape and honest fields past 100', async () => {
  const nowMs = Date.parse('2026-12-21T10:00:00Z');
  const storedBase = { id: 'alert-9', severity: 'board_blocking',
    source: 'board', section: 'board', incidentId: 'inc-1',
    stateChange: 'opened', dedupeKey: 'opening-key',
    acknowledgedAt: null, createdMs: nowMs - 3600000, occurrences: 1,
    at: '2026-12-21T09:00:00.000Z', escalations: 0,
    ackDeadlineAt: '2026-12-21T09:15:00.000Z' };
  const storedRouter = (soundUsers) => createNotificationRouter({
    registry: wiredRegistry(),
    tools: { slack: async () => ({ receiptId: 'r' }) },
    now: () => nowMs,
    initialState: { alerts: [{ ...storedBase, soundUsers }] } });
  // A stored mute in a non-boolean shape stays muted.
  const muted = storedRouter([{ id: 'owner-user', role: 'owner',
    soundEnabled: 'false' }]);
  assert.equal(muted.state().alerts[0].soundUsers[0].soundEnabled, false);
  assert.equal(soundEligibleUsers('board',
    [{ id: 'owner-user', role: 'owner', soundEnabled: 'false' }],
    nowMs).length, 0);
  // Honest grant and section at position 101 survive. The named
  // stored limit is the first 1000 grants and sections, the same
  // limit eligibility applies to caller rows.
  const manyGrants = Array.from({ length: 100 },
    () => ({ permission: 'overview:view' }));
  manyGrants.push({ permission: 'board:view' });
  const grantRouter = storedRouter([{ id: 'viewer-user', role: 'viewer',
    grants: manyGrants }]);
  assert.equal(grantRouter.state().alerts[0].soundUsers[0].grants
    .some((grant) => grant.permission === 'board:view'), true);
  const manySections = Array.from({ length: 100 }, () => 'overview');
  manySections.push('board');
  assert.equal(soundEligibleUsers('board',
    [{ id: 'owner-user', role: 'owner', soundSections: manySections }],
    nowMs).length, 1);
  const sectionRouter = storedRouter([{ id: 'owner-user', role: 'owner',
    soundSections: manySections }]);
  assert.equal(sectionRouter.state().alerts[0].soundUsers[0]
    .soundSections.includes('board'), true);
});

test('fix8 dense caller collections stop at the present row limit', () => {
  const nowMs = Date.parse('2026-12-21T10:00:00Z');
  const dense = Array.from({ length: 2000000 },
    () => ({ id: 'owner-user', role: 'owner' }));
  const started = Date.now();
  const eligible = soundEligibleUsers('board', dense, nowMs);
  assert.equal(eligible.length, 1000);
  assert.equal(Date.now() - started < 1000, true,
    `elapsed=${Date.now() - started}`);
  const denseGrants = Array.from({ length: 2000000 },
    () => ({ permission: 'payments:view' }));
  const grantStarted = Date.now();
  assert.equal(checkPermission({ role: 'viewer', grants: denseGrants,
    section: 'payments', action: 'view', now: nowMs }).ok, true);
  assert.equal(Date.now() - grantStarted < 1000, true,
    `elapsed=${Date.now() - grantStarted}`);
});

test('fix9 sparse caller collections read present rows only', () => {
  const nowMs = Date.parse('2026-12-21T10:00:00Z');
  // Sparse claimed lengths past any bounded index scan: work is
  // proportional to present rows, never to the claimed length,
  // and the honest row at the end is still found.
  for (const claimed of [20000000, 100000000]) {
    const sparse = []; sparse.length = claimed;
    sparse[claimed - 1] = { id: 'owner-user', role: 'owner' };
    const started = Date.now();
    const eligible = soundEligibleUsers('board', sparse, nowMs);
    assert.equal(eligible.length, 1);
    assert.equal(Date.now() - started < 1000, true,
      `claimed=${claimed} elapsed=${Date.now() - started}`);
  }
  // A non-enumerable present row at the end of a sparse claimed
  // length is still a present row and is still found.
  const hidden = []; hidden.length = 50000000;
  Object.defineProperty(hidden, '49999999', { enumerable: false,
    value: { id: 'owner-user', role: 'owner' } });
  const hiddenStarted = Date.now();
  assert.equal(soundEligibleUsers('board', hidden, nowMs).length, 1);
  assert.equal(Date.now() - hiddenStarted < 1000, true,
    `elapsed=${Date.now() - hiddenStarted}`);
  // A refused element read in a sparse grants collection is
  // named, so the user drops instead of reading as no grants.
  const sparseGrants = []; sparseGrants.length = 50000000;
  Object.defineProperty(sparseGrants, '49999999', { enumerable: true,
    get() { throw new Error('boom'); } });
  const refusedStarted = Date.now();
  assert.equal(soundEligibleUsers('board',
    [{ id: 'viewer-user', role: 'viewer', grants: sparseGrants }],
    nowMs).length, 0);
  assert.equal(Date.now() - refusedStarted < 1000, true,
    `elapsed=${Date.now() - refusedStarted}`);
  // Honest sparse grants at the end still grant, unchanged.
  const honestGrants = []; honestGrants.length = 50000000;
  honestGrants[49999999] = { permission: 'board:view' };
  assert.equal(soundEligibleUsers('board',
    [{ id: 'viewer-user', role: 'viewer', grants: honestGrants }],
    nowMs).length, 1);
  // Dense collections still stop at the first 1000 present rows.
  const dense = Array.from({ length: 2000000 },
    () => ({ id: 'owner-user', role: 'owner' }));
  const denseStarted = Date.now();
  assert.equal(soundEligibleUsers('board', dense, nowMs).length, 1000);
  assert.equal(Date.now() - denseStarted < 1000, true,
    `elapsed=${Date.now() - denseStarted}`);
});

test('fix10 sparse head dense tail fills from early past-scan rows', () => {
  const nowMs = Date.parse('2026-12-21T10:00:00Z');
  // A sparse head with a dense tail: the limit fills from the
  // first past-scan rows, so work is proportional to the limit
  // and the sparse head, never to the whole present tail. No
  // own key enumeration of the tail may run before those rows
  // are read.
  const tail = []; tail.length = 2000000;
  for (let i = 8000; i < 2000000; i++) {
    tail[i] = { id: 'owner-user', role: 'owner' };
  }
  const tailStarted = Date.now();
  assert.equal(soundEligibleUsers('board', tail, nowMs).length, 1000);
  assert.equal(Date.now() - tailStarted < 1000, true,
    `elapsed=${Date.now() - tailStarted}`);
  // The sparse single row at a huge claimed length stays fast
  // and is still found, including in non-enumerable shape.
  const sparse = []; sparse.length = 100000000;
  sparse[99999999] = { id: 'owner-user', role: 'owner' };
  const sparseStarted = Date.now();
  assert.equal(soundEligibleUsers('board', sparse, nowMs).length, 1);
  assert.equal(Date.now() - sparseStarted < 1000, true,
    `elapsed=${Date.now() - sparseStarted}`);
  const hidden = []; hidden.length = 100000000;
  Object.defineProperty(hidden, '99999999', { enumerable: false,
    value: { id: 'owner-user', role: 'owner' } });
  const hiddenStarted = Date.now();
  assert.equal(soundEligibleUsers('board', hidden, nowMs).length, 1);
  assert.equal(Date.now() - hiddenStarted < 1000, true,
    `elapsed=${Date.now() - hiddenStarted}`);
  // Dense head collections still stop at the first 1000
  // present rows, unchanged.
  const dense = Array.from({ length: 2000000 },
    () => ({ id: 'owner-user', role: 'owner' }));
  const denseStarted = Date.now();
  assert.equal(soundEligibleUsers('board', dense, nowMs).length, 1000);
  assert.equal(Date.now() - denseStarted < 1000, true,
    `elapsed=${Date.now() - denseStarted}`);
  // A sparse row beside a mass of non-index own keys is found
  // without enumerating those keys first.
  const keyed = []; keyed.length = 50000;
  keyed[49999] = { id: 'owner-user', role: 'owner' };
  for (let i = 0; i < 200000; i++) keyed['k' + i] = 1;
  const keyedStarted = Date.now();
  assert.equal(soundEligibleUsers('board', keyed, nowMs).length, 1);
  assert.equal(Date.now() - keyedStarted < 1000, true,
    `elapsed=${Date.now() - keyedStarted}`);
  // An inherited row past the first window is not read, the
  // named limit carried from the earlier segment.
  const proto = []; proto[49999] = { id: 'owner-user', role: 'owner' };
  const inherited = []; inherited.length = 50000;
  Object.setPrototypeOf(inherited, proto);
  assert.equal(soundEligibleUsers('board', inherited, nowMs).length, 0);
  // A refused element read past the first window in a grants
  // collection is still named, so the user drops.
  const refusedGrants = []; refusedGrants.length = 50000;
  Object.defineProperty(refusedGrants, '49999', { enumerable: true,
    get() { throw new Error('boom'); } });
  assert.equal(soundEligibleUsers('board',
    [{ id: 'viewer-user', role: 'viewer', grants: refusedGrants }],
    nowMs).length, 0);
});

test('fix11 sparse nested scan budget and refused present limit', () => {
  const nowMs = Date.parse('2026-12-21T10:00:00Z');
  // Sparse nested grants collections: hole scanning is bounded
  // by a named small multiple of the limit, so one and many
  // such collections cost work near the limit scale per scan,
  // never the claimed length, and the honest grant at the end
  // is still found by enumeration.
  let traps = 0;
  const sparseGrants = () => new Proxy([], {
    has: (target, key) => { traps += 1;
      return key === '1999999' || key === 'length'; },
    getOwnPropertyDescriptor: (target, key) => { traps += 1;
      if (key === '1999999') return { enumerable: true,
        configurable: true, writable: true,
        value: { permission: 'payments:view' } };
      if (key === 'length') return { value: 2000000,
        writable: true, enumerable: false, configurable: false };
      return undefined; },
    get: (target, key) => {
      if (key === 'length') return 2000000;
      if (key === '1999999') return { permission: 'payments:view' };
      return Reflect.get(target, key); },
    ownKeys: () => ['1999999', 'length'] });
  const oneStarted = Date.now();
  assert.equal(soundEligibleUsers('payments',
    [{ id: 'viewer-0', role: 'viewer', grants: sparseGrants() }],
    nowMs).length, 1);
  assert.equal(traps < 100000, true, `traps=${traps}`);
  assert.equal(Date.now() - oneStarted < 1000, true,
    `elapsed=${Date.now() - oneStarted}`);
  traps = 0;
  const many = Array.from({ length: 5 }, (unused, index) => ({
    id: `viewer-${index}`, role: 'viewer', grants: sparseGrants() }));
  const manyStarted = Date.now();
  assert.equal(soundEligibleUsers('payments', many, nowMs).length, 5);
  assert.equal(traps < 500000, true, `traps=${traps}`);
  assert.equal(Date.now() - manyStarted < 1000, true,
    `elapsed=${Date.now() - manyStarted}`);
  // One refused element before a dense tail: the refused row
  // counts toward the present row limit and does not end the
  // scan, so the tail fills from early rows with no full
  // enumeration of the tail.
  const refusedTail = []; refusedTail.length = 2000000;
  Object.defineProperty(refusedTail, '0', { enumerable: true,
    get() { throw new Error('boom'); } });
  for (let i = 8000; i < 2000000; i++) {
    refusedTail[i] = { id: 'owner-user', role: 'owner' };
  }
  const refusedTailStarted = Date.now();
  assert.equal(soundEligibleUsers('board', refusedTail, nowMs).length,
    999);
  assert.equal(Date.now() - refusedTailStarted < 1000, true,
    `elapsed=${Date.now() - refusedTailStarted}`);
  // A dense all refused collection stops at the present row
  // limit, in the window scan and the enumeration alike.
  let refusedTraps = 0;
  const allRefused = new Proxy([], {
    has: () => { refusedTraps += 1; return true; },
    getOwnPropertyDescriptor: (target, key) => {
      refusedTraps += 1;
      if (key === 'length') return { value: 2000000,
        writable: true, enumerable: false, configurable: false };
      return { enumerable: true, configurable: true }; },
    get: (target, key) => {
      if (key === 'length') return 2000000;
      throw new Error('boom'); },
    ownKeys: () => ['length'] });
  const allRefusedStarted = Date.now();
  assert.equal(soundEligibleUsers('board', allRefused, nowMs).length, 0);
  assert.equal(refusedTraps < 10000, true, `traps=${refusedTraps}`);
  assert.equal(Date.now() - allRefusedStarted < 1000, true,
    `elapsed=${Date.now() - allRefusedStarted}`);
  // The sparse single row at a huge claimed length, the
  // non-enumerable row, and a refused sparse element keep
  // their earlier readings, unchanged.
  const sparse = []; sparse.length = 100000000;
  sparse[99999999] = { id: 'owner-user', role: 'owner' };
  const sparseStarted = Date.now();
  assert.equal(soundEligibleUsers('board', sparse, nowMs).length, 1);
  assert.equal(Date.now() - sparseStarted < 1000, true,
    `elapsed=${Date.now() - sparseStarted}`);
  const hidden = []; hidden.length = 100000000;
  Object.defineProperty(hidden, '99999999', { enumerable: false,
    value: { id: 'owner-user', role: 'owner' } });
  assert.equal(soundEligibleUsers('board', hidden, nowMs).length, 1);
  const refusedGrants = []; refusedGrants.length = 50000000;
  Object.defineProperty(refusedGrants, '49999999',
    { enumerable: true, get() { throw new Error('boom'); } });
  assert.equal(soundEligibleUsers('board',
    [{ id: 'viewer-user', role: 'viewer', grants: refusedGrants }],
    nowMs).length, 0);
  // Dense head and honest small shapes stay unchanged.
  const dense = Array.from({ length: 2000000 },
    () => ({ id: 'owner-user', role: 'owner' }));
  const denseStarted = Date.now();
  assert.equal(soundEligibleUsers('board', dense, nowMs).length, 1000);
  assert.equal(Date.now() - denseStarted < 1000, true,
    `elapsed=${Date.now() - denseStarted}`);
  const honest = soundEligibleUsers('payments',
    [{ id: 'a', role: 'owner' }, { id: 'b', role: 'viewer' }], nowMs);
  assert.equal(honest.length, 1);
  assert.equal(honest[0].id, 'a');
});
