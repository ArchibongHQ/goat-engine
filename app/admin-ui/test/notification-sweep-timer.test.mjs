// Lane 4546 slice 4: sweep timer and start sweep. Quiet release and
// escalation must run once at server start and on a named interval
// with no console request, the alert routing restriction still
// governs, every release or escalation is persisted, and a sweep
// failure is named in health, never silent.
import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createApp } from '../server.mjs';

const wiredSlack = () => ({
  slack: {
    channel: 'slack', tool: 'notify_slack', scope: 'notify:slack:send',
    consent: 'owner', destinationLabel: 'slack destination',
    destinationVerified: true, credentialRef: 'vault:notify/slack',
    state: 'wired', active: true,
  },
});
const alert = (overrides = {}) => ({
  id: 'alert-1', severity: 'board_blocking', source: 'board',
  title: 'Board blocking alert', detail: null,
  at: '2026-12-22T05:00:00.000Z', createdMs: Date.parse('2026-12-22T05:00:00.000Z'),
  dedupeKey: 'k1', occurrences: 1, section: 'operations', stage: null,
  incidentId: 'inc-1', stateChange: 'opened',
  firstSeenAt: '2026-12-22T05:00:00.000Z',
  lastSeenAt: '2026-12-22T05:00:00.000Z',
  soundUsers: [], acknowledgedAt: null, acknowledgedBy: null,
  ackDeadlineAt: '2026-12-22T05:15:00.000Z', escalations: 0,
  ...overrides,
});
function seedAccess(dir, notification, restrictions = {}) {
  const file = join(dir, 'access.json');
  writeFileSync(file, JSON.stringify({ version: 1,
    updatedAt: '2026-12-22T05:00:00.000Z', grants: [], deniedAttempts: [],
    exportRecords: [], restrictions,
    notification: { registry: wiredSlack(), ...notification } }));
  return file;
}
const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
async function boot({ accessPath, clock, tools, env = {}, seed = {} }) {
  const server = createApp({
    now: () => new Date(clock.value),
    seed,
    env: { ADMIN_UI_LOCAL_PASSWORD: 'local-admin-placeholder',
      ADMIN_ACCESS_PATH: accessPath, notificationTools: tools, ...env },
  });
  return server;
}
test('start sweep releases a due quiet alert with no console request and persists it', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'goat-sweep-'));
  const clock = { value: Date.parse('2026-12-22T05:06:00Z') };
  const accessPath = seedAccess(dir, {
    alerts: [alert({ quietReleaseAt: '2026-12-22T05:00:00.000Z', quiet: true })],
    receipts: [], deadLetters: [], suppressedEvents: [],
    quietQueue: [{ alertId: 'alert-1', releaseAt: '2026-12-22T05:00:00.000Z' }],
  });
  const calls = [];
  const tools = { slack: async (call) => { calls.push(call); return { receiptId: 'r-1' }; } };
  const server = await boot({ accessPath, clock, tools,
    env: { ADMIN_NOTIFICATION_SWEEP_MS: '60000' } });
  try {
    await wait(80);
    assert.equal(calls.length, 1, 'slack tool called once at start sweep');
    const saved = JSON.parse(readFileSync(accessPath, 'utf8'));
    assert.equal(saved.notification.quietQueue.length, 0);
    assert.equal(saved.notification.receipts.length, 1);
    assert.equal(saved.notification.receipts[0].state, 'delivered');
    const res = await fetch(`http://127.0.0.1:${await listen(server)}/health`);
    const health = await res.json();
    assert.equal(health.notificationSweep.lastSource, 'start');
    assert.deepEqual(health.notificationSweep.lastResult.released, ['alert-1']);
    assert.equal(health.notificationSweep.intervalMs, 60000);
    assert.equal(health.notificationSweep.lastFailure, null);
  } finally { server.close(); rmSync(dir, { recursive: true, force: true }); }
});

test('interval sweep escalates an overdue alert with no console request', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'goat-sweep-'));
  const clock = { value: Date.parse('2026-12-22T10:00:00Z') };
  const accessPath = seedAccess(dir, {
    alerts: [alert({ id: 'alert-1', at: '2026-12-22T10:00:00.000Z',
      createdMs: Date.parse('2026-12-22T10:00:00.000Z'),
      firstSeenAt: '2026-12-22T10:00:00.000Z',
      lastSeenAt: '2026-12-22T10:00:00.000Z',
      ackDeadlineAt: '2026-12-22T10:15:00.000Z' })],
    receipts: [], deadLetters: [], suppressedEvents: [], quietQueue: [],
  });
  const calls = [];
  const tools = { slack: async (call) => { calls.push(call); return { receiptId: `r-${calls.length}` }; } };
  const server = await boot({ accessPath, clock, tools,
    env: { ADMIN_NOTIFICATION_SWEEP_MS: '1000' } });
  try {
    await wait(80);
    assert.equal(calls.length, 0, 'nothing overdue at start');
    clock.value = Date.parse('2026-12-22T10:16:00Z');
    // Poll for the first interval tick, then read health before the
    // next tick overwrites the last result.
    for (let i = 0; i < 300 && calls.length === 0; i += 1) await wait(5);
    assert.ok(calls.length >= 1, 'timer escalated without a request');
    assert.equal(calls[0].escalation, 1);
    const res = await fetch(`http://127.0.0.1:${await listen(server)}/health`);
    const health = await res.json();
    assert.equal(health.notificationSweep.lastSource, 'interval');
    assert.deepEqual(health.notificationSweep.lastResult.escalated, ['alert-1']);
    const saved = JSON.parse(readFileSync(accessPath, 'utf8'));
    assert.ok(saved.notification.receipts.some((r) => r.state === 'escalated'));
  } finally { server.close(); rmSync(dir, { recursive: true, force: true }); }
});

test('disabled alert routing sweeps nothing on start or interval', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'goat-sweep-'));
  const clock = { value: Date.parse('2026-12-22T05:06:00Z') };
  const accessPath = seedAccess(dir, {
    alerts: [alert({ quietReleaseAt: '2026-12-22T05:00:00.000Z' })],
    receipts: [], deadLetters: [], suppressedEvents: [],
    quietQueue: [{ alertId: 'alert-1', releaseAt: '2026-12-22T05:00:00.000Z' }],
  }, { alert_routing: { name: 'alert_routing', enabled: false,
    changedBy: 'local-owner', changedAt: '2026-12-22T05:00:00.000Z' } });
  const calls = [];
  const tools = { slack: async (call) => { calls.push(call); return { receiptId: 'r-1' }; } };
  const server = await boot({ accessPath, clock, tools,
    env: { ADMIN_NOTIFICATION_SWEEP_MS: '30' } });
  try {
    await wait(150);
    assert.equal(calls.length, 0);
    const res = await fetch(`http://127.0.0.1:${await listen(server)}/health`);
    const health = await res.json();
    assert.equal(health.notificationSweep.lastResult.skipped, 'alert_routing_disabled');
    assert.deepEqual(health.notificationSweep.lastResult.released, []);
    const saved = JSON.parse(readFileSync(accessPath, 'utf8'));
    assert.equal(saved.notification.quietQueue.length, 1);
  } finally { server.close(); rmSync(dir, { recursive: true, force: true }); }
});

test('invalid sweep interval refuses by name and never starts a timer', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'goat-sweep-'));
  const clock = { value: Date.parse('2026-12-22T10:00:00Z') };
  const accessPath = seedAccess(dir, { alerts: [], receipts: [],
    deadLetters: [], suppressedEvents: [], quietQueue: [] });
  const server = await boot({ accessPath, clock, tools: {},
    env: { ADMIN_NOTIFICATION_SWEEP_MS: 'soon' } });
  try {
    await wait(60);
    const res = await fetch(`http://127.0.0.1:${await listen(server)}/health`);
    const health = await res.json();
    assert.equal(health.notificationSweep.timerState, 'invalid_config');
    assert.equal(health.notificationSweep.configError, 'invalid_sweep_interval');
    assert.equal(health.notificationSweep.runs, 0);
  } finally { server.close(); rmSync(dir, { recursive: true, force: true }); }
});

test('a sweep persistence failure is named in health and never silent', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'goat-sweep-'));
  const clock = { value: Date.parse('2026-12-22T10:00:00Z') };
  const accessPath = seedAccess(dir, {
    alerts: [alert({ id: 'alert-1', at: '2026-12-22T10:00:00.000Z',
      createdMs: Date.parse('2026-12-22T10:00:00.000Z'),
      firstSeenAt: '2026-12-22T10:00:00.000Z',
      lastSeenAt: '2026-12-22T10:00:00.000Z',
      ackDeadlineAt: '2026-12-22T10:15:00.000Z' })],
    receipts: [], deadLetters: [], suppressedEvents: [], quietQueue: [],
  });
  const tools = { slack: async () => ({ receiptId: 'r-1' }) };
  const server = await boot({ accessPath, clock, tools,
    env: { ADMIN_NOTIFICATION_SWEEP_MS: '40' } });
  try {
    await wait(80);
    // Replace the access folder with a file so persistence must fail.
    rmSync(dir, { recursive: true, force: true });
    writeFileSync(dir, 'not a directory');
    clock.value = Date.parse('2026-12-22T10:16:00Z');
    await wait(160);
    const res = await fetch(`http://127.0.0.1:${await listen(server)}/health`);
    const health = await res.json();
    assert.ok(health.notificationSweep.lastFailure, 'failure named');
    assert.ok(health.notificationSweep.lastFailure.name.length > 3);
    assert.equal(health.notificationSweep.lastFailure.name.includes('/'), false, 'no filesystem path in unauthenticated health');
    assert.equal(health.notificationSweep.lastFailure.source, 'interval');
    assert.ok(health.notificationSweep.failureCount >= 1);
  } finally {
    server.close();
    rmSync(dir, { recursive: true, force: true });
  }
});

function listen(server) {
  if (server.listening) return Promise.resolve(server.address().port);
  return new Promise((resolve) => server.listen(0, '127.0.0.1',
    () => resolve(server.address().port)));
}
