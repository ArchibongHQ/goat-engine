// Monitoring slice 4: quiet release and escalation sweep on a
// named interval and once at start, without any console request.
// The restriction toggle still governs, state persists after a
// release or escalation, and a sweep failure is named in health.
import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createApp } from '../server.mjs';
import { defaultToolRegistry, registerChannel } from '../notification-rbac.mjs';

// 11:00 Nigerian time, outside quiet hours.
const DAY = Date.parse('2026-12-28T10:00:00Z');

const wiredRegistry = () => {
  const result = registerChannel(defaultToolRegistry(), { channel: 'slack',
    consent: 'owner', destinationLabel: 'slack destination',
    destinationVerified: true, credentialRef: 'vault:notify/slack',
    actor: 'local-admin' });
  assert.equal(result.ok, true);
  return result.registry;
};

const alertRow = (overrides = {}) => ({
  id: 'alert-1', severity: 'degraded_quality', source: 'vendor',
  title: 'Degraded quality', detail: null,
  at: new Date(DAY - 3600000).toISOString(), createdMs: DAY - 3600000,
  dedupeKey: 'degraded_quality:vendor::Degraded quality', occurrences: 1,
  section: null, incidentId: null, stateChange: 'opened',
  firstSeenAt: new Date(DAY - 3600000).toISOString(),
  lastSeenAt: new Date(DAY - 3600000).toISOString(), soundUsers: [],
  acknowledgedAt: null, acknowledgedBy: null,
  ackDeadlineAt: new Date(DAY + 3600000).toISOString(), escalations: 0,
  ...overrides,
});

function startApp({ alerts = [], quietQueue = [], restrictions = null,
  intervalMs = 60000, clock = () => DAY, slack = null } = {}) {
  const dir = mkdtempSync(join(tmpdir(), 'notification-sweep-'));
  const accessPath = join(dir, 'access.json');
  writeFileSync(accessPath, JSON.stringify({ version: 1, grants: [],
    deniedAttempts: [], exportRecords: [], restrictions: {},
    notification: { registry: wiredRegistry(), alerts, receipts: [],
      deadLetters: [], quietQueue } }));
  const calls = [];
  const server = createApp({
    now: () => new Date(clock()),
    seed: restrictions ? { restrictions } : {},
    env: {
      ADMIN_UI_LOCAL_PASSWORD: 'local-admin-placeholder',
      GOAT_DAILY_RUNS_DIR: dir,
      ADMIN_ACCESS_PATH: accessPath,
      ADMIN_NOTIFICATION_SWEEP_MS: String(intervalMs),
      notificationTools: { slack: slack || (async (call) => {
        calls.push(call); return { receiptId: 'receipt-slack' }; }) },
    },
  });
  return { server, calls, accessPath };
}

const waitFor = async (check, label) => {
  const deadline = Date.now() + 3000;
  while (Date.now() < deadline) {
    if (check()) return;
    await new Promise((resolve) => { setTimeout(resolve, 10); });
  }
  assert.fail(`timed out waiting for ${label}`);
};
const settle = () => new Promise((resolve) => { setTimeout(resolve, 80); });
const stop = (server) => { server.stopNotificationSweep?.(); server.close?.(() => {}); };

test('quiet alert releases at start without any console request', async () => {
  const { server, calls, accessPath } = startApp({
    alerts: [alertRow({ quietReleaseAt: new Date(DAY - 60000).toISOString() })],
    quietQueue: [{ alertId: 'alert-1',
      releaseAt: new Date(DAY - 60000).toISOString() }],
  });
  try {
    await waitFor(() => calls.length === 1, 'start sweep release');
    assert.equal(calls[0].payload.severity, 'degraded_quality');
    const saved = JSON.parse(readFileSync(accessPath, 'utf8'));
    assert.deepEqual(saved.notification.quietQueue, []);
    assert.equal(saved.notification.receipts.length, 1);
  } finally { stop(server); }
});

test('overdue alert escalates on the interval without any console request', async () => {
  let clock = DAY;
  const { server, calls } = startApp({
    alerts: [alertRow({ severity: 'board_blocking',
      ackDeadlineAt: new Date(DAY + 60000).toISOString() })],
    intervalMs: 10, clock: () => clock,
  });
  try {
    await settle();
    assert.equal(calls.length, 0, 'not overdue yet, start sweep sends nothing');
    clock = DAY + 120000;
    await waitFor(() => calls.length === 1, 'interval sweep escalation');
    assert.equal(calls[0].escalation, 1);
  } finally { stop(server); }
});

test('disabled alert routing sweeps nothing and health names it', async () => {
  const { server, calls } = startApp({
    alerts: [alertRow({ severity: 'board_blocking',
      ackDeadlineAt: new Date(DAY - 60000).toISOString() })],
    restrictions: { alert_routing: false }, intervalMs: 10,
  });
  try {
    await settle();
    assert.equal(calls.length, 0);
    await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
    const res = await fetch(`http://127.0.0.1:${server.address().port}/health`);
    const body = await res.json();
    assert.equal(body.notificationSweep.state, 'disabled');
    assert.equal(body.notificationSweep.intervalMs, 10);
  } finally { stop(server); }
});

test('sweep failure is named in health, never silent', async () => {
  const { server } = startApp({
    alerts: [alertRow({ severity: 'not_a_severity',
      ackDeadlineAt: new Date(DAY - 60000).toISOString() })],
  });
  try {
    await settle();
    await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
    const res = await fetch(`http://127.0.0.1:${server.address().port}/health`);
    const body = await res.json();
    assert.equal(body.notificationSweep.state, 'failed');
    assert.ok(body.notificationSweep.lastError, 'error named by class');
    assert.equal(JSON.stringify(body.notificationSweep).includes('Invalid time'), false,
      'error message text never echoes into health');
  } finally { stop(server); }
});
