import test from 'node:test';
import assert from 'node:assert/strict';
import {
  CHANNELS, SECTIONS, ACTIVE_PUSH_CHANNELS, INACTIVE_CHANNELS,
  SEVERITY_ROUTES, defaultToolRegistry, registerChannel,
  createNotificationRouter, lockScreenPayload, checkPermission,
  canonicalSection, fixedAlertTitle,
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

test('operator payload carries section, stage, state, label, Nigerian time, count and deep link', async () => {
  const calls = [];
  const router = createNotificationRouter({ registry: wiredRegistry(),
    tools: fakeTools(calls), now: () => Date.parse('2026-12-28T07:00:00Z') });
  await router.route({ severity: 'board_blocking', source: 'board-pipeline',
    section: 'board', incidentId: 'inc-9', stateChange: 'worsened' });
  assert.equal(calls.length, 1);
  const payload = calls[0].call.payload;
  assert.equal(payload.section, 'board');
  assert.equal(payload.stage, 'board-pipeline');
  assert.equal(payload.stateChange, 'worsened');
  assert.equal(payload.severity, 'board_blocking');
  assert.equal(payload.severityLabel, 'Board blocking');
  assert.equal(payload.title, 'Board blocking alert');
  assert.equal(payload.at, '2026-12-28T07:00:00.000Z');
  assert.equal(payload.nigerianTime, '28 Dec 2026, 08:00 WAT');
  assert.equal(payload.occurrences, 1);
  assert.equal(payload.deepLink, '/#notifications');
});

test('hostile caller title, detail, identity, code, pick and secret never reach the payload', () => {
  const payload = lockScreenPayload({ id: 'alert-7', severity: 'money_or_account',
    title: 'Pay secret-user now', detail: 'slip ABC123 pick Over 2.5',
    section: 'payments', source: 'Payments Stage!', stateChange: 'opened',
    at: '2026-12-28T07:00:00Z', occurrences: 3,
    subscriberId: 'secret-user', slipCode: 'ABC123', pick: 'Over 2.5',
    odds: 2.5, credentialRef: 'vault:notify/slack', token: 'tok-secret' });
  const text = JSON.stringify(payload);
  for (const banned of ['secret-user', 'ABC123', 'Over 2.5', 'tok-secret',
    'vault:notify/slack', 'Pay secret-user now']) {
    assert.equal(text.includes(banned), false, banned);
  }
  assert.equal(payload.title, 'Money or account alert');
  assert.equal(payload.section, 'payments');
  assert.equal(payload.stage, 'payments-stage');
  assert.equal(payload.occurrences, 3);
});

test('deep link is a fixed path with no query secret, hostile fields read null or bounded', () => {
  const payload = lockScreenPayload({ id: 'x?token=tok-secret',
    severity: 'cosmetic', section: 'not-a-section', source: '',
    stateChange: 'exploded', at: 'not-a-date', occurrences: -4,
    deepLink: 'https://evil.example/?token=tok-secret' });
  assert.equal(payload.deepLink, '/#notifications');
  assert.equal(payload.deepLink.includes('?'), false);
  assert.equal(payload.alertId, null);
  assert.equal(payload.section, null);
  assert.equal(payload.stateChange, null);
  assert.equal(payload.at, null);
  assert.equal(payload.nigerianTime, null);
  assert.equal(payload.occurrences, 1);
  assert.equal(JSON.stringify(payload).includes('tok-secret'), false);
  assert.equal(JSON.stringify(payload).includes('evil.example'), false);
});

test('object alert id and source with crafted toString never ride the payload', () => {
  const payload = lockScreenPayload({
    id: { toString: () => 'alert-7', secret: 'tok-secret' },
    severity: 'cosmetic', section: 'payments',
    source: { toString: () => 'payments-stage', secret: 'tok-secret' },
    stateChange: 'opened', at: '2026-12-28T07:00:00Z' });
  assert.equal(payload.alertId, null);
  assert.equal(payload.stage, 'operations');
  assert.equal(JSON.stringify(payload).includes('tok-secret'), false);
});

test('sound payload section is the canonical validated section, alias included', async () => {
  const calls = [];
  const router = createNotificationRouter({ registry: wiredRegistry(),
    tools: fakeTools(calls), now: () => Date.parse('2026-12-21T10:00:00Z') });
  const existingAlert = { id: 'alert-9', severity: 'money_or_account',
    source: 'accounts', section: 'accounts', stateChange: 'opened',
    at: '2026-12-21T10:00:00.000Z', occurrences: 1,
    soundUsers: [{ id: 'accounts-user', role: 'support',
      soundSections: ['accounts'] }] };
  await router.route({ severity: 'money_or_account', source: 'accounts',
    existingAlert });
  const soundCall = calls.find((c) => c.channel === 'sound');
  assert.equal(soundCall.call.payload.section, 'users');
  const slackCall = calls.find((c) => c.channel === 'slack');
  assert.equal(slackCall.call.payload.section, 'users');
});

test('escalation sound payload section is canonical, never the raw stored alias', async () => {
  let clock = Date.parse('2026-12-21T10:00:00Z');
  const calls = [];
  const router = createNotificationRouter({ registry: wiredRegistry(),
    tools: fakeTools(calls), now: () => clock });
  await router.route({ severity: 'board_blocking', source: 'accounts',
    section: 'accounts',
    soundUsers: [{ id: 'accounts-user', role: 'support',
      soundSections: ['accounts'] }] });
  router.state().alerts[0].section = 'accounts';
  calls.length = 0;
  clock += 16 * 60000;
  await router.escalateOverdue();
  const soundCall = calls.find((c) => c.channel === 'sound');
  assert.equal(soundCall.call.payload.section, 'users');
});

test('symbol and throwing toString at values read null time, never crash', () => {
  for (const at of [Symbol('at'), { toString: () => { throw new Error('boom'); } },
    1750000000000, null]) {
    const payload = lockScreenPayload({ id: 'alert-3', severity: 'cosmetic',
      section: 'payments', source: 'payments', stateChange: 'opened', at });
    assert.equal(payload.at, null);
    assert.equal(payload.nigerianTime, null);
    assert.equal(payload.section, 'payments');
  }
});

test('object section never coerces through toString, throwing section never crashes', () => {
  const coerced = lockScreenPayload({ id: 'alert-4', severity: 'cosmetic',
    section: { toString: () => 'accounts', secret: 'tok-secret' },
    source: 'payments', stateChange: 'opened', at: '2026-12-28T07:00:00Z' });
  assert.equal(coerced.section, null);
  assert.equal(JSON.stringify(coerced).includes('tok-secret'), false);
  const throwing = lockScreenPayload({ id: 'alert-5', severity: 'cosmetic',
    section: { toString: () => { throw new Error('boom'); } },
    source: 'payments', stateChange: 'opened', at: '2026-12-28T07:00:00Z' });
  assert.equal(throwing.section, null);
  assert.equal(canonicalSection('accounts'), 'users');
  assert.equal(canonicalSection('payments'), 'payments');
  assert.equal(canonicalSection({ toString: () => 'accounts' }), null);
  assert.equal(canonicalSection(Symbol('section')), null);
});

test('inherited keys never return object or function values from lookups', () => {
  for (const key of ['__proto__', 'constructor', 'toString', 'hasOwnProperty']) {
    assert.equal(canonicalSection(key), key);
    assert.equal(fixedAlertTitle(key), 'Operations alert');
  }
  assert.equal(fixedAlertTitle('board_blocking'), 'Board blocking alert');
  assert.equal(fixedAlertTitle(Symbol('severity')), 'Operations alert');
  assert.equal(fixedAlertTitle({ toString: () => { throw new Error('boom'); } }),
    'Operations alert');
  const payload = lockScreenPayload({ id: 'alert-6', severity: '__proto__',
    section: '__proto__', source: 'payments', stateChange: 'opened',
    at: '2026-12-28T07:00:00Z' });
  assert.equal(payload.severity, null);
  assert.equal(payload.title, 'Operations alert');
  assert.equal(payload.section, null);
});
