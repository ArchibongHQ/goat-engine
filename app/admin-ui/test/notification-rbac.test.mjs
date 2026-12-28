import test from 'node:test';
import assert from 'node:assert/strict';
import {
  CHANNELS, SECTIONS, ACTIVE_PUSH_CHANNELS, INACTIVE_CHANNELS,
  SEVERITY_ROUTES, defaultToolRegistry, registerChannel,
  createNotificationRouter, lockScreenPayload, checkPermission,
  requestElevation, assignPermission, revokePermission,
  recertificationState, attemptedMisuseMatrix,
  notificationAccessSummary, SECTIONS as ALL_SECTIONS, ACTIONS,
  soundEligibleUsers,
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

test('throwing Slack tool leaks no error text into result or dead letters', async () => {
  const router = createNotificationRouter({ registry: wiredRegistry(),
    tools: { slack: async () => { throw new Error('SECRETVALUE code ABC123'); } },
    now: () => Date.parse('2026-12-21T10:00:00Z') });
  const result = await router.route({ severity: 'board_blocking', source: 'board' });
  assert.equal(result.delivered, false);
  assert.deepEqual(result.deadLetterReasons, ['tool_failed']);
  assert.equal(JSON.stringify(router.state().deadLetters).includes('SECRETVALUE'), false);
  assert.equal(JSON.stringify(result).includes('ABC123'), false);
});

test('throwing sound tool leaks no error text into result or dead letters', async () => {
  const router = createNotificationRouter({ registry: wiredRegistry(),
    tools: { slack: async () => ({ receiptId: 'r1' }),
      sound: async () => { throw new Error('SECRETVALUE code ABC123'); } },
    now: () => Date.parse('2026-12-21T10:00:00Z') });
  const result = await router.route({ severity: 'money_or_account', source: 'accounts',
    section: 'users', soundUsers: [{ id: 'u1', role: 'owner' }] });
  assert.deepEqual(result.deadLetterReasons, ['tool_failed']);
  assert.equal(JSON.stringify(router.state().deadLetters).includes('SECRETVALUE'), false);
});

test('stored unknown severity dead letters by name and valid alert still escalates', async () => {
  const at = Date.parse('2026-12-21T10:00:00Z');
  const stored = (id, severity) => ({ id, severity, source: 'x', section: 'users',
    soundUsers: [], acknowledgedAt: null,
    ackDeadlineAt: new Date(at - 1000).toISOString(), escalations: 0,
    at: new Date(at).toISOString() });
  const router = createNotificationRouter({ registry: wiredRegistry(),
    tools: { slack: async () => ({ receiptId: 'r1' }) }, now: () => at,
    initialState: { alerts: [stored('alert-9', '__proto__'),
      stored('alert-10', 'board_blocking')] } });
  const result = await router.escalateOverdue();
  assert.equal(result.ok, true);
  assert.deepEqual(result.deadLettered, ['alert-9']);
  assert.deepEqual(result.escalated, ['alert-10']);
  assert.equal(router.state().deadLetters.at(-1).reason, 'invalid_stored_alert');
  const invalid = router.state().alerts.find((a) => a.id === 'alert-9');
  assert.equal(invalid.escalations, 0);
  assert.equal(invalid.ackDeadlineAt, new Date(at - 1000).toISOString());
});

test('stored non-array soundUsers escalates Slack without crashing', async () => {
  const at = Date.parse('2026-12-21T10:00:00Z');
  const router = createNotificationRouter({ registry: wiredRegistry(),
    tools: { slack: async () => ({ receiptId: 'r1' }) }, now: () => at,
    initialState: { alerts: [{ id: 'alert-9', severity: 'board_blocking',
      source: 'x', section: 'users', soundUsers: 'u1', acknowledgedAt: null,
      ackDeadlineAt: new Date(at - 1000).toISOString(), escalations: 0,
      at: new Date(at).toISOString() }] } });
  const result = await router.escalateOverdue();
  assert.equal(result.ok, true);
  assert.deepEqual(result.escalated, ['alert-9']);
  assert.deepEqual(result.deadLettered, []);
});

test('invalid stored severity payload never echoes raw severity', async () => {
  const at = Date.parse('2026-12-21T10:00:00Z');
  const severity = `SECRETVALUE\nhttps://evil.example/${'x'.repeat(100000)}`;
  const router = createNotificationRouter({ registry: wiredRegistry(),
    tools: { slack: async () => ({ receiptId: 'r1' }) }, now: () => at,
    initialState: { alerts: [{ id: 'alert-9', severity, source: 'x',
      section: 'users', soundUsers: [], acknowledgedAt: null,
      ackDeadlineAt: new Date(at - 1000).toISOString(), escalations: 0,
      at: new Date(at).toISOString() }] } });
  const result = await router.escalateOverdue();
  assert.deepEqual(result.deadLettered, ['alert-9']);
  const dead = router.state().deadLetters.at(-1);
  assert.equal(dead.reason, 'invalid_stored_alert');
  assert.equal(dead.payload.severity, 'unknown');
  assert.equal(JSON.stringify(dead).includes('SECRETVALUE'), false);
  assert.equal(JSON.stringify(dead).includes('evil.example'), false);
  assert.ok(JSON.stringify(dead).length < 1000);
});

test('repeat sweeps keep one invalid stored alert dead letter', async () => {
  const at = Date.parse('2026-12-21T10:00:00Z');
  const router = createNotificationRouter({ registry: wiredRegistry(),
    tools: { slack: async () => ({ receiptId: 'r1' }) }, now: () => at,
    initialState: { alerts: [{ id: 'alert-9', severity: 'bogus', source: 'x',
      section: 'users', soundUsers: [], acknowledgedAt: null,
      ackDeadlineAt: new Date(at - 1000).toISOString(), escalations: 0,
      at: new Date(at).toISOString() }] } });
  for (let sweep = 0; sweep < 5; sweep += 1) {
    const result = await router.escalateOverdue();
    assert.deepEqual(result.deadLettered, ['alert-9']);
  }
  assert.equal(router.state().deadLetters
    .filter((d) => d.reason === 'invalid_stored_alert').length, 1);
});

test('hostile grant entries never crash sound eligibility', async () => {
  const at = Date.parse('2026-12-21T10:00:00Z');
  assert.equal(checkPermission({ role: 'viewer',
    grants: [null, 42, 'x'], section: 'users', action: 'view',
    now: at }).ok, false);
  const stored = (id, soundUsers) => ({ id, severity: 'board_blocking',
    source: 'x', section: 'users', soundUsers, acknowledgedAt: null,
    ackDeadlineAt: new Date(at - 1000).toISOString(), escalations: 0,
    at: new Date(at).toISOString() });
  const router = createNotificationRouter({ registry: wiredRegistry(),
    tools: { slack: async () => ({ receiptId: 'r1' }),
      sound: async () => ({ receiptId: 's1' }) }, now: () => at,
    initialState: { alerts: [
      stored('alert-9', [{ id: 'u1', role: 'viewer',
        grants: [null, 42, 'x'] }]),
      stored('alert-10', [{ id: 'u2', role: 'owner' }])] } });
  const result = await router.escalateOverdue();
  assert.equal(result.ok, true);
  assert.deepEqual(result.escalated, ['alert-9', 'alert-10']);
});

test('payload alert id and time never echo raw stored text', async () => {
  const at = Date.parse('2026-12-21T10:00:00Z');
  const evil = `SECRETVALUE\nhttps://evil.example/${'x'.repeat(100000)}`;
  for (const severity of ['bogus', 'board_blocking']) {
    const payload = lockScreenPayload({ id: evil, severity, at: evil });
    assert.equal(JSON.stringify(payload).includes('SECRETVALUE'), false);
    assert.equal(JSON.stringify(payload).includes('evil.example'), false);
    assert.ok(JSON.stringify(payload).length < 1000);
    assert.match(payload.alertId, /^unknown-[0-9a-f]{16}$/);
    assert.equal(payload.at, 'unknown');
  }
  const honest = lockScreenPayload({ id: 'alert-9',
    severity: 'board_blocking', at: '2026-12-21T11:00:00+01:00' });
  assert.equal(honest.alertId, 'alert-9');
  assert.equal(honest.at, '2026-12-21T10:00:00.000Z');
  const stored = (id, severity, storedAt) => ({ id, severity, source: 'x',
    section: 'users', soundUsers: [], acknowledgedAt: null,
    ackDeadlineAt: new Date(at - 1000).toISOString(), escalations: 0,
    at: storedAt });
  const calls = [];
  const router = createNotificationRouter({ registry: wiredRegistry(),
    tools: { slack: async (call) => { calls.push(call);
      return { receiptId: 'r1' }; } }, now: () => at,
    initialState: { alerts: [stored(evil, 'bogus', evil),
      stored(`${evil}-2`, 'board_blocking', evil)] } });
  const result = await router.escalateOverdue();
  assert.equal(result.deadLettered.length, 1);
  assert.match(result.deadLettered[0], /^unknown-[0-9a-f]{16}$/);
  assert.equal(result.escalated.length, 1);
  assert.match(result.escalated[0], /^unknown-[0-9a-f]{16}$/);
  assert.notEqual(result.deadLettered[0], result.escalated[0]);
  const dead = router.state().deadLetters.at(-1);
  assert.equal(dead.alertId, result.deadLettered[0]);
  assert.equal(JSON.stringify(dead).includes('SECRETVALUE'), false);
  assert.ok(JSON.stringify(dead).length < 1000);
  assert.equal(JSON.stringify(calls).includes('SECRETVALUE'), false);
  assert.ok(JSON.stringify(calls).length < 1000);
  const again = await router.escalateOverdue();
  assert.deepEqual(again.deadLettered, result.deadLettered);
  assert.equal(router.state().deadLetters
    .filter((d) => d.reason === 'invalid_stored_alert').length, 1);
});

test('throwing getter grant row drops by shape and valid alert escalates', async () => {
  const at = Date.parse('2026-12-21T10:00:00Z');
  const getter = {};
  Object.defineProperty(getter, 'permission', {
    get() { throw new Error('boom SECRETVALUE'); } });
  assert.equal(checkPermission({ role: 'viewer', grants: [getter],
    section: 'users', action: 'view', now: at }).ok, false);
  assert.equal(checkPermission({ role: 'viewer',
    grants: [getter, { permission: 'users:view' }],
    section: 'users', action: 'view', now: at }).ok, true);
  const stored = (id, soundUsers) => ({ id, severity: 'board_blocking',
    source: 'x', section: 'users', soundUsers, acknowledgedAt: null,
    ackDeadlineAt: new Date(at - 1000).toISOString(), escalations: 0,
    at: new Date(at).toISOString() });
  const router = createNotificationRouter({ registry: wiredRegistry(),
    tools: { slack: async () => ({ receiptId: 'r1' }),
      sound: async () => ({ receiptId: 's1' }) }, now: () => at,
    initialState: { alerts: [
      stored('alert-9', [{ id: 'u1', role: 'viewer', grants: [getter] }]),
      stored('alert-10', [{ id: 'u2', role: 'owner' }])] } });
  const result = await router.escalateOverdue();
  assert.equal(result.ok, true);
  assert.deepEqual(result.escalated, ['alert-9', 'alert-10']);
});

test('non-string alert ids stay distinct and each invalid row is named', async () => {
  const at = Date.parse('2026-12-21T10:00:00Z');
  const past = new Date(at - 1000).toISOString();
  const ids = [111, 222, { x: 1 }, { y: 2 }, true, 'true', null]
    .map((id) => lockScreenPayload({ id, severity: 'cosmetic', at: past }).alertId);
  assert.equal(new Set(ids).size, ids.length);
  for (const id of ids) assert.match(id, /^unknown-[0-9a-f]{16}$/);
  const stored = (id) => ({ id, severity: 'bogus', source: 'x',
    section: 'users', soundUsers: [], acknowledgedAt: null,
    ackDeadlineAt: past, escalations: 0, at: past });
  const router = createNotificationRouter({ registry: wiredRegistry(),
    tools: { slack: async () => ({ receiptId: 'r1' }) }, now: () => at,
    initialState: { alerts: [stored(111), stored(222)] } });
  const first = await router.escalateOverdue();
  assert.equal(first.deadLettered.length, 2);
  assert.notEqual(first.deadLettered[0], first.deadLettered[1]);
  await router.escalateOverdue();
  assert.equal(router.state().deadLetters
    .filter((d) => d.reason === 'invalid_stored_alert').length, 2);
});

test('sound recipient never echoes raw stored user id', async () => {
  const at = Date.parse('2026-12-21T10:00:00Z');
  const evil = `SECRETVALUE\nhttps://evil.example/${'x'.repeat(100000)}`;
  const stored = (soundUsers) => ({ id: 'alert-9',
    severity: 'board_blocking', source: 'x', section: 'users',
    soundUsers, acknowledgedAt: null,
    ackDeadlineAt: new Date(at - 1000).toISOString(), escalations: 0,
    at: new Date(at).toISOString() });
  const deadRouter = createNotificationRouter({ registry: wiredRegistry(),
    tools: { slack: async () => ({ receiptId: 'r1' }) }, now: () => at,
    initialState: { alerts: [stored([{ id: evil, role: 'owner' }])] } });
  await deadRouter.escalateOverdue();
  const dead = deadRouter.state().deadLetters
    .find((d) => d.channel === 'sound');
  assert.match(dead.recipient, /^unknown-[0-9a-f]{16}$/);
  assert.equal(JSON.stringify(dead).includes('SECRETVALUE'), false);
  assert.ok(JSON.stringify(dead).length < 1000);
  const calls = [];
  const liveRouter = createNotificationRouter({ registry: wiredRegistry(),
    tools: { slack: async () => ({ receiptId: 'r1' }),
      sound: async (call) => { calls.push(call);
        return { receiptId: 's1' }; } }, now: () => at,
    initialState: { alerts: [stored([{ id: evil, role: 'owner' },
      { id: 'accounts-user', role: 'owner' }])] } });
  await liveRouter.escalateOverdue();
  const recipients = liveRouter.state().receipts
    .filter((r) => r.channel === 'sound').map((r) => r.recipient);
  assert.match(recipients[0], /^unknown-[0-9a-f]{16}$/);
  assert.equal(recipients[1], 'accounts-user');
  assert.equal(JSON.stringify(calls).includes('SECRETVALUE'), false);
  assert.ok(JSON.stringify(calls).length < 2000);
});

test('tool receipt id reads bounded clean text or null', async () => {
  const at = Date.parse('2026-12-21T10:00:00Z');
  const evil = `SECRETVALUE https://evil.example/${'x'.repeat(100000)}`;
  const router = createNotificationRouter({ registry: wiredRegistry(),
    tools: { slack: async () => ({ receiptId: evil }),
      sound: async () => ({ receiptId: evil }) }, now: () => at });
  const result = await router.route({ severity: 'board_blocking',
    source: 'board', section: 'users',
    soundUsers: [{ id: 'accounts-user', role: 'owner' }] });
  assert.equal(result.delivered, true);
  assert.deepEqual(result.receipts.map((r) => r.receiptId), [null, null]);
  assert.equal(JSON.stringify(router.state().receipts)
    .includes('SECRETVALUE'), false);
  const honest = createNotificationRouter({ registry: wiredRegistry(),
    tools: { slack: async () => ({ receiptId: 'receipt-slack.1' }) },
    now: () => at });
  const honestResult = await honest.route({ severity: 'board_blocking',
    source: 'board' });
  assert.equal(honestResult.receipts[0].receiptId, 'receipt-slack.1');
});

test('throwing sound user row drops by shape and valid alert escalates', async () => {
  const at = Date.parse('2026-12-21T10:00:00Z');
  const hostile = (field) => {
    const user = { id: 'hostile-user', role: 'owner' };
    if (field === 'userId') delete user.id;
    Object.defineProperty(user, field, {
      get() { throw new Error('boom SECRETVALUE'); } });
    return user;
  };
  const sectionGetter = { id: 'section-user', role: 'owner',
    soundSections: [] };
  Object.defineProperty(sectionGetter.soundSections, '0', {
    get() { throw new Error('boom SECRETVALUE'); } });
  sectionGetter.soundSections.length = 1;
  const elementGetter = [];
  Object.defineProperty(elementGetter, '0', {
    get() { throw new Error('boom SECRETVALUE'); } });
  elementGetter.length = 2;
  elementGetter[1] = { id: 'element-user', role: 'owner' };
  const stored = (id, soundUsers) => ({ id, severity: 'board_blocking',
    source: 'x', section: 'users', soundUsers, acknowledgedAt: null,
    ackDeadlineAt: new Date(at - 1000).toISOString(), escalations: 0,
    at: new Date(at).toISOString() });
  const calls = [];
  const router = createNotificationRouter({ registry: wiredRegistry(),
    tools: { slack: async () => ({ receiptId: 'r1' }),
      sound: async (call) => { calls.push(call);
        return { receiptId: 's1' }; } }, now: () => at,
    initialState: { alerts: [
      stored('alert-9', [hostile('id'), hostile('userId'),
        hostile('role'), hostile('soundEnabled'),
        hostile('soundSections'), hostile('grants'), sectionGetter,
        { id: 'valid-user', role: 'owner' }]),
      stored('alert-10', elementGetter)] } });
  const result = await router.escalateOverdue();
  assert.equal(result.ok, true);
  assert.deepEqual(result.escalated, ['alert-9', 'alert-10']);
  assert.deepEqual(calls.map((call) => call.recipient),
    ['valid-user', 'element-user']);
  assert.equal(JSON.stringify([calls, router.state().receipts,
    router.state().deadLetters]).includes('SECRETVALUE'), false);
});

test('canonical corrupt ids stay distinct past every bound', async () => {
  const at = Date.parse('2026-12-21T10:00:00Z');
  const past = new Date(at - 1000).toISOString();
  const name = (id) => lockScreenPayload({ id, severity: 'cosmetic',
    at: past }).alertId;
  const pairs = [
    [{ x: { y: { z: 1 } } }, { x: { y: { z: 2 } } }],
    [{ x: `${'a'.repeat(600)}1` }, { x: `${'a'.repeat(600)}2` }],
    [Array.from({ length: 17 }, (_, i) => i),
      Array.from({ length: 17 }, (_, i) => (i === 16 ? 99 : i))],
    [Object.fromEntries(Array.from({ length: 17 },
      (_, i) => [`k${i}`, i])),
    Object.fromEntries(Array.from({ length: 17 },
      (_, i) => [`k${i}`, i === 16 ? 99 : i]))],
    [-0, 0], [111n, 111], [NaN, 'NaN'],
  ];
  for (const [left, right] of pairs) assert.notEqual(name(left), name(right));
  const circular = {}; circular.self = circular;
  assert.match(name(circular), /^unknown-[0-9a-f]{16}$/);
  const getter = {};
  Object.defineProperty(getter, 'x', { enumerable: true,
    get() { throw new Error('boom SECRETVALUE'); } });
  assert.match(name(getter), /^unknown-[0-9a-f]{16}$/);
  const stored = (id) => ({ id, severity: 'bogus', source: 'x',
    section: 'users', soundUsers: [], acknowledgedAt: null,
    ackDeadlineAt: past, escalations: 0, at: past });
  const router = createNotificationRouter({ registry: wiredRegistry(),
    tools: { slack: async () => ({ receiptId: 'r1' }) }, now: () => at,
    initialState: { alerts: [stored({ x: { y: { z: 1 } } }),
      stored({ x: { y: { z: 2 } } })] } });
  const first = await router.escalateOverdue();
  assert.equal(first.deadLettered.length, 2);
  assert.notEqual(first.deadLettered[0], first.deadLettered[1]);
  await router.escalateOverdue();
  assert.equal(router.state().deadLetters
    .filter((d) => d.reason === 'invalid_stored_alert').length, 2);
});

test('container level throwing reads keep corrupt ids distinct', async () => {
  const at = Date.parse('2026-12-21T10:00:00Z');
  const past = new Date(at - 1000).toISOString();
  const name = (id) => lockScreenPayload({ id, severity: 'cosmetic',
    at: past }).alertId;
  const shadow = (obj, key) => Object.defineProperty(obj, key,
    { get() { throw new Error('boom SECRETVALUE'); } });
  const tagged = (v) => shadow({ v }, Symbol.toStringTag);
  const dated = (ms) => shadow(new Date(ms), 'getTime');
  const mapped = (v) => shadow(new Map([['k', v]]), 'entries');
  const setOf = (v) => shadow(new Set([v]), 'entries');
  const regexed = (src) => shadow(new RegExp(src, 'g'), 'source');
  const viewed = (v) => shadow(new Uint8Array([v]), 'buffer');
  const proxied = (v) => new Proxy([v], { get(target, key) {
    if (key === 'length') throw new Error('boom SECRETVALUE');
    return target[key];
  } });
  const pairs = [
    [tagged(1), tagged(2)], [dated(1000), dated(2000)],
    [mapped(1), mapped(2)], [setOf(1), setOf(2)],
    [regexed('a'), regexed('b')], [viewed(1), viewed(2)],
    [proxied(1), proxied(2)],
  ];
  for (const [left, right] of pairs) {
    assert.match(name(left), /^unknown-[0-9a-f]{16}$/);
    assert.notEqual(name(left), name(right));
  }
  assert.equal(JSON.stringify(pairs.map(([left]) => name(left)))
    .includes('SECRETVALUE'), false);
  const stored = (id) => ({ id, severity: 'bogus', source: 'x',
    section: 'users', soundUsers: [], acknowledgedAt: null,
    ackDeadlineAt: past, escalations: 0, at: past });
  const router = createNotificationRouter({ registry: wiredRegistry(),
    tools: { slack: async () => ({ receiptId: 'r1' }) }, now: () => at,
    initialState: { alerts: [stored(tagged(1)), stored(tagged(2))] } });
  const first = await router.escalateOverdue();
  assert.equal(first.deadLettered.length, 2);
  assert.notEqual(first.deadLettered[0], first.deadLettered[1]);
  await router.escalateOverdue();
  assert.equal(router.state().deadLetters
    .filter((d) => d.reason === 'invalid_stored_alert').length, 2);
});

test('fake huge sparse lists never hang sound eligibility', () => {
  const honest = { id: 'valid-user', role: 'owner' };
  const sparseUsers = [];
  sparseUsers.length = 20000000;
  sparseUsers[19999999] = honest;
  let started = Date.now();
  assert.deepEqual(soundEligibleUsers('users', sparseUsers), [honest]);
  assert.ok(Date.now() - started < 1000, 'sparse users list hung');
  const sparseSections = [];
  sparseSections.length = 20000000;
  sparseSections[19999999] = 'users';
  started = Date.now();
  assert.deepEqual(soundEligibleUsers('users',
    [{ id: 'valid-user', role: 'owner', soundSections: sparseSections }])
    .map((user) => user.id), ['valid-user']);
  assert.ok(Date.now() - started < 1000, 'sparse soundSections hung');
  const sparseGrants = [];
  sparseGrants.length = 20000000;
  sparseGrants[19999999] = { permission: 'users:view' };
  started = Date.now();
  assert.equal(checkPermission({ role: 'viewer', grants: sparseGrants,
    section: 'users', action: 'view' }).ok, true);
  assert.ok(Date.now() - started < 1000, 'sparse grants list hung');
  assert.deepEqual(soundEligibleUsers('users',
    [{ id: 'valid-user', role: 'owner', soundSections: ['board'] }]), []);
});

test('one throwing descriptor drops only its own key or entry', async () => {
  const at = Date.parse('2026-12-21T10:00:00Z');
  const past = new Date(at - 1000).toISOString();
  const name = (id) => lockScreenPayload({ id, severity: 'cosmetic',
    at: past }).alertId;
  const descThrow = (target, badKey) => new Proxy(target, {
    getOwnPropertyDescriptor(t, key) {
      if (key === badKey) throw new Error('boom SECRETVALUE');
      return Object.getOwnPropertyDescriptor(t, key);
    } });
  const symA = Symbol('a'); const symB = Symbol('b');
  const pairs = [
    [descThrow([1], '0'), descThrow([2], '0')],
    [descThrow({ v: 1, w: 9 }, 'w'), descThrow({ v: 2, w: 9 }, 'w')],
    [descThrow({ [symA]: 1, [symB]: 9 }, symB),
      descThrow({ [symA]: 2, [symB]: 9 }, symB)],
  ];
  for (const [left, right] of pairs) {
    assert.match(name(left), /^unknown-[0-9a-f]{16}$/);
    assert.notEqual(name(left), name(right));
  }
  assert.equal(name(descThrow({ v: 1, w: 9 }, 'w'))
    .includes('SECRETVALUE'), false);
  const honest = { id: 'valid-user', role: 'owner' };
  assert.deepEqual(soundEligibleUsers('users',
    descThrow([{ id: 'bad' }, honest], '0')), [honest]);
  assert.deepEqual(soundEligibleUsers('users',
    [{ ...honest, soundSections: descThrow(['board', 'users'], '0') }])
    .map((user) => user.id), ['valid-user']);
  assert.equal(checkPermission({ role: 'viewer',
    grants: descThrow([{ permission: 'board:view' },
      { permission: 'users:view' }], '0'),
    section: 'users', action: 'view' }).ok, true);
  // Honest shapes unchanged.
  assert.equal(name('alert-123'), 'alert-123');
  assert.deepEqual(soundEligibleUsers('users', [honest]), [honest]);
  assert.deepEqual(soundEligibleUsers('users',
    [{ ...honest, soundEnabled: false }]), []);
  assert.deepEqual(soundEligibleUsers('users',
    [{ ...honest, soundSections: ['board'] }]), []);
  const stored = (id) => ({ id, severity: 'bogus', source: 'x',
    section: 'users', soundUsers: [], acknowledgedAt: null,
    ackDeadlineAt: past, escalations: 0, at: past });
  const router = createNotificationRouter({ registry: wiredRegistry(),
    tools: { slack: async () => ({ receiptId: 'r1' }) }, now: () => at,
    initialState: { alerts: [stored(descThrow({ v: 1, w: 9 }, 'w')),
      stored(descThrow({ v: 2, w: 9 }, 'w'))] } });
  const first = await router.escalateOverdue();
  assert.equal(first.deadLettered.length, 2);
  assert.notEqual(first.deadLettered[0], first.deadLettered[1]);
  await router.escalateOverdue();
  assert.equal(router.state().deadLetters
    .filter((d) => d.reason === 'invalid_stored_alert').length, 2);
});

test('throwing descriptor markers hash in sorted order', async () => {
  const at = Date.parse('2026-12-21T10:00:00Z');
  const past = new Date(at - 1000).toISOString();
  const name = (id) => lockScreenPayload({ id, severity: 'cosmetic',
    at: past }).alertId;
  // Two throwing descriptors, ownKeys order flips every read, so
  // unsorted markers would give one stored row two unknown names
  // and two dead letters on repeat sweep.
  let flipped = false;
  const flippingId = new Proxy({ a: 1, b: 2, v: 3 }, {
    ownKeys() {
      flipped = !flipped;
      return flipped ? ['a', 'b', 'v'] : ['b', 'a', 'v'];
    },
    getOwnPropertyDescriptor(t, key) {
      if (key === 'a' || key === 'b') throw new Error('boom SECRETVALUE');
      return Object.getOwnPropertyDescriptor(t, key);
    } });
  assert.match(name(flippingId), /^unknown-[0-9a-f]{16}$/);
  assert.equal(name(flippingId), name(flippingId));
  assert.equal(name(flippingId).includes('SECRETVALUE'), false);
  const stored = (id) => ({ id, severity: 'bogus', source: 'x',
    section: 'users', soundUsers: [], acknowledgedAt: null,
    ackDeadlineAt: past, escalations: 0, at: past });
  const router = createNotificationRouter({ registry: wiredRegistry(),
    tools: { slack: async () => ({ receiptId: 'r1' }) }, now: () => at,
    initialState: { alerts: [stored(flippingId)] } });
  const first = await router.escalateOverdue();
  assert.equal(first.deadLettered.length, 1);
  await router.escalateOverdue();
  assert.equal(router.state().deadLetters
    .filter((d) => d.reason === 'invalid_stored_alert').length, 1);
  // Honest shapes unchanged.
  assert.equal(name('alert-123'), 'alert-123');
});
