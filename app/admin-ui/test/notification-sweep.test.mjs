// Monitoring slice 4: quiet release and escalation sweep on a
// named interval and once at start, without any console request.
// The restriction toggle still governs, state persists after a
// release or escalation, and a sweep failure is named in health.
import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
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
  intervalMs = 60000, intervalRaw = null, clock = () => DAY, slack = null } = {}) {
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
      ADMIN_NOTIFICATION_SWEEP_MS: intervalRaw ?? String(intervalMs),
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
const health = async (server) => {
  if (!server.listening) {
    await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  }
  const res = await fetch(`http://127.0.0.1:${server.address().port}/health`);
  return (await res.json()).notificationSweep;
};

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

test('partial failure still persists the release that already sent', async () => {
  const { server, calls, accessPath } = startApp({
    alerts: [
      alertRow({ quietReleaseAt: new Date(DAY - 60000).toISOString() }),
      alertRow({ id: 'alert-2', severity: 'not_a_severity',
        dedupeKey: 'not_a_severity:vendor::Degraded quality',
        ackDeadlineAt: new Date(DAY - 60000).toISOString() }),
    ],
    quietQueue: [{ alertId: 'alert-1',
      releaseAt: new Date(DAY - 60000).toISOString() }],
  });
  try {
    await waitFor(() => calls.length === 1, 'release before escalation throw');
    await settle();
    const saved = JSON.parse(readFileSync(accessPath, 'utf8'));
    assert.deepEqual(saved.notification.quietQueue, [],
      'released queue entry reaches disk, restart cannot resend');
    assert.equal(saved.notification.receipts.length, 1);
    const sweep = await health(server);
    assert.equal(sweep.state, 'failed');
    assert.equal(sweep.lastReleased, 1, 'count recorded before the throw');
  } finally { stop(server); }
});

test('persist failure keeps failed health and retries without resending', async () => {
  let clock = DAY;
  const { server, calls, accessPath } = startApp({
    alerts: [alertRow({ severity: 'board_blocking',
      ackDeadlineAt: new Date(DAY + 60000).toISOString() })],
    // Interval wider than the health poll below, so the retry
    // tick count is still in health when the poll reads it and
    // an empty ok tick cannot race past the assertion.
    intervalMs: 50, clock: () => clock,
  });
  try {
    await settle();
    assert.equal(calls.length, 0);
    // Store write now fails: the access file path is a directory,
    // so the atomic rename onto it cannot land.
    rmSync(accessPath);
    mkdirSync(accessPath);
    clock = DAY + 120000;
    await waitFor(() => calls.length === 1, 'escalation sends once');
    await settle();
    let sweep = await health(server);
    assert.equal(sweep.state, 'failed', 'empty ticks must not overwrite failed');
    assert.equal(sweep.lastEscalated, 1, 'count recorded before persist');
    rmSync(accessPath, { recursive: true });
    const deadline = Date.now() + 3000;
    while (Date.now() < deadline) {
      sweep = await health(server);
      if (sweep.state === 'ok') break;
      await new Promise((resolve) => { setTimeout(resolve, 20); });
    }
    assert.equal(sweep.state, 'ok', 'later tick retries persist and lands it');
    assert.equal(sweep.lastEscalated, 1, 'retry tick keeps the landed count');
    assert.equal(calls.length, 1, 'retry saves state, never resends');
    const saved = JSON.parse(readFileSync(accessPath, 'utf8'));
    assert.equal(saved.notification.receipts.length, 1);
    assert.equal(saved.notification.alerts[0].escalations, 1);
  } finally { stop(server); }
});

test('blank interval falls back to the default, explicit zero disables', async () => {
  for (const [raw, expected] of [['', 60000], ['   ', 60000], ['0', 0]]) {
    const { server } = startApp({ intervalRaw: raw });
    try {
      const sweep = await health(server);
      assert.equal(sweep.intervalMs, expected,
        `interval ${JSON.stringify(raw)} reads ${expected}`);
    } finally { stop(server); }
  }
});

test('repeat failed ticks do not overwrite an operator repair edit', async () => {
  const { server, accessPath } = startApp({
    alerts: [alertRow({ severity: 'not_a_severity',
      ackDeadlineAt: new Date(DAY - 60000).toISOString() })],
    intervalMs: 10,
  });
  try {
    await settle();
    let sweep = await health(server);
    assert.equal(sweep.state, 'failed');
    // Operator repairs the store on disk while the server runs.
    // Repeat failed ticks with no new delivered work must not
    // rewrite the whole store over that edit.
    const repaired = JSON.parse(readFileSync(accessPath, 'utf8'));
    repaired.operatorRepair = 'keep-me';
    writeFileSync(accessPath, JSON.stringify(repaired));
    await settle();
    const saved = JSON.parse(readFileSync(accessPath, 'utf8'));
    assert.equal(saved.operatorRepair, 'keep-me',
      'operator edit survives repeat failed ticks');
    sweep = await health(server);
    assert.equal(sweep.state, 'failed', 'failed health is kept');
    assert.ok(sweep.lastError, 'error still named by class');
  } finally { stop(server); }
});

test('escalation delivered before a later throw persists after a prior catch save', async () => {
  let clock = DAY;
  const { server, calls, accessPath } = startApp({
    alerts: [
      alertRow({ id: 'valid', severity: 'board_blocking',
        ackDeadlineAt: new Date(DAY + 60000).toISOString() }),
      alertRow({ id: 'invalid', severity: 'not_a_severity',
        dedupeKey: 'not_a_severity:vendor::Degraded quality',
        ackDeadlineAt: new Date(DAY - 60000).toISOString() }),
    ],
    intervalMs: 10, clock: () => clock,
  });
  try {
    await settle();
    assert.equal(calls.length, 0, 'prior failure sends nothing');
    const edited = JSON.parse(readFileSync(accessPath, 'utf8'));
    edited.operatorRepair = 'keep-me';
    writeFileSync(accessPath, JSON.stringify(edited));
    clock = DAY + 120000;
    await waitFor(() => calls.length === 1, 'valid escalation sends once');
    await settle();
    const saved = JSON.parse(readFileSync(accessPath, 'utf8'));
    assert.equal(saved.notification.receipts.length, 1,
      'delivered escalation receipt reaches disk, restart cannot resend');
    const valid = saved.notification.alerts.find((a) => a.id === 'valid');
    assert.equal(valid.escalations, 1);
    assert.ok(Date.parse(valid.ackDeadlineAt) > clock,
      'escalation deadline reaches disk');
    const sweep = await health(server);
    assert.equal(sweep.state, 'failed');
    assert.equal(sweep.lastEscalated, 1,
      'health counts work delivered inside the throwing phase');
    assert.equal(calls.length, 1, 'repeat ticks never resend');
  } finally { stop(server); }
});

test('release delivered before a later throw persists after a prior catch save', async () => {
  let clock = DAY;
  const { server, calls, accessPath } = startApp({
    alerts: [
      alertRow({ id: 'invalid-escalation', severity: 'not_a_severity',
        dedupeKey: 'not_a_severity:vendor::Degraded quality',
        ackDeadlineAt: new Date(DAY - 60000).toISOString() }),
      alertRow({ id: 'valid-quiet',
        quietReleaseAt: new Date(DAY + 60000).toISOString() }),
      alertRow({ id: 'invalid-quiet', severity: 'not_a_severity',
        dedupeKey: 'not_a_severity:vendor::Quiet',
        quietReleaseAt: new Date(DAY + 60000).toISOString() }),
    ],
    quietQueue: [
      { alertId: 'valid-quiet', releaseAt: new Date(DAY + 60000).toISOString() },
      { alertId: 'invalid-quiet', releaseAt: new Date(DAY + 60000).toISOString() },
    ],
    intervalMs: 10, clock: () => clock,
  });
  try {
    await settle();
    assert.equal(calls.length, 0, 'prior failure sends nothing');
    const edited = JSON.parse(readFileSync(accessPath, 'utf8'));
    edited.operatorRepair = 'keep-me';
    writeFileSync(accessPath, JSON.stringify(edited));
    clock = DAY + 120000;
    await waitFor(() => calls.length === 1, 'valid release sends once');
    await settle();
    const saved = JSON.parse(readFileSync(accessPath, 'utf8'));
    assert.equal(saved.notification.receipts.length, 1,
      'delivered release receipt reaches disk, restart cannot resend');
    assert.deepEqual(saved.notification.quietQueue, [],
      'queue removals inside the throwing phase reach disk');
    const sweep = await health(server);
    assert.equal(sweep.state, 'failed');
    assert.equal(sweep.lastReleased, 1,
      'health counts work delivered inside the throwing phase');
    assert.equal(calls.length, 1, 'repeat ticks never resend');
  } finally { stop(server); }
});
