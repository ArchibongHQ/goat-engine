import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, mkdirSync, utimesSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createMemoryAuditStore } from '../audit-store.mjs';
import {
  DETECTOR_TRIGGERS, detectIncidents, createIncidentQueueStore,
  createIncidentDispatcher,
} from '../incident-auto-caller.mjs';

const fakeHerdr = () => {
  const calls = [];
  return { calls,
    createWorkspace: async (args) => { calls.push(['workspace', args]);
      return { ok: true, result: { workspace: { workspace_id: 'w1' },
        root_pane: { pane_id: 'w1:p1' } } }; },
    splitPane: async (args) => { calls.push(['split', args]);
      return { ok: true, result: { pane: { pane_id: 'w1:p2' } } }; },
    startAgent: async (args) => { calls.push(['start', args]);
      return { ok: true, result: {} }; },
    promptAgent: async (args) => { calls.push(['prompt', args]);
      return { ok: true, result: {} }; } };
};

const fullSnapshot = () => ({
  withheld: { open: true, date: '2026-12-23', causes: ['VERIFIER_LOG_INVALID'],
    ref: 'withheld_2026-12-23.json' },
  preflight: { ok: false, ref: 'preflight.json' },
  healthPorts: [{ port: 8788, ok: false }, { port: 8789, ok: true }],
  sequencer: { alive: false, ref: 'sequencer-heartbeat.json' },
  gate: { passed: false, failedChecks: ['slip-build'], ref: 'checklist.json' },
  bookingJournal: { mismatch: true, ref: 'booking_journal.json' },
  delivery: { expected: 3, receipts: 2, missingRefs: ['telegram:board'] },
  coverage: { share: 0.2, floor: 0.25, ref: 'coverage.json' },
  vendor: { errors: 40, threshold: 20, windowMinutes: 15, ref: 'vendor-health' },
  model: { capped: true, ref: 'model-receipts' },
  scoring: { anomaly: true, detail: 'hit rate far below claimed confidence',
    ref: 'scoring.json' },
});

test('detectors cover every named trigger with evidence references', () => {
  const events = detectIncidents(fullSnapshot());
  assert.deepEqual(events.map((e) => e.trigger).sort(),
    [...DETECTOR_TRIGGERS].sort());
  for (const event of events) {
    assert.ok(event.target, event.trigger);
    assert.ok(event.task, event.trigger);
    assert.ok(Array.isArray(event.touches), event.trigger);
    assert.ok(event.evidenceRefs.length >= 1, event.trigger);
    assert.ok(event.idempotencyKey, event.trigger);
  }
  assert.deepEqual(detectIncidents({}), []);
  assert.deepEqual(detectIncidents({ withheld: { open: false },
    preflight: { ok: true }, healthPorts: [{ port: 8788, ok: true }],
    coverage: { share: 0.9, floor: 0.25 },
    vendor: { errors: 1, threshold: 20 } }), []);
});

test('sweep raises and dispatches without any operator call', async () => {
  const auditStore = createMemoryAuditStore();
  const herdr = fakeHerdr();
  const notes = [];
  const dispatcher = createIncidentDispatcher({
    store: createIncidentQueueStore({}),
    auditStore, herdrClient: herdr,
    notify: async (note) => { notes.push(note); },
    now: () => Date.parse('2026-12-23T17:40:00Z'),
  });
  const result = await dispatcher.sweep({
    withheld: { open: true, date: '2026-12-23',
      causes: ['VERIFIER_LOG_INVALID'], ref: 'withheld_2026-12-23.json' },
  });
  assert.equal(result.raised.length, 1);
  assert.equal(result.raised[0].item.state, 'dispatched');
  assert.equal(result.raised[0].item.lease.holder, 'standalone-herdr');
  assert.ok(herdr.calls.some(([name]) => name === 'start'));
  const actions = auditStore.entries().map((e) => e.action);
  assert.ok(actions.includes('incident.raised'));
  assert.ok(actions.includes('incident.queued'));
  assert.ok(actions.includes('incident.dispatched'));
  assert.ok(notes.every((n) => n.channel === 'slack'));
});

test('duplicate detector firing and retry raise one task one lease', async () => {
  const herdr = fakeHerdr();
  const dispatcher = createIncidentDispatcher({
    store: createIncidentQueueStore({}),
    auditStore: createMemoryAuditStore(), herdrClient: herdr,
    now: () => Date.parse('2026-12-23T17:40:00Z'),
  });
  const snap = { sequencer: { alive: false, ref: 'seq.json' } };
  const first = await dispatcher.sweep(snap);
  const second = await dispatcher.sweep(snap);
  assert.equal(first.raised[0].duplicate, false);
  assert.equal(second.raised[0].duplicate, true);
  assert.equal(second.raised[0].item.id, first.raised[0].item.id);
  assert.equal(dispatcher.queue().length, 1);
  assert.equal(herdr.calls.filter(([n]) => n === 'workspace').length, 1);
});

test('forbidden touch refuses before dispatch and waits for Peter', async () => {
  const herdr = fakeHerdr();
  const auditStore = createMemoryAuditStore();
  const notes = [];
  const dispatcher = createIncidentDispatcher({
    store: createIncidentQueueStore({}), auditStore, herdrClient: herdr,
    notify: async (note) => { notes.push(note); },
    now: () => Date.parse('2026-12-23T17:40:00Z'),
  });
  const raised = await dispatcher.raise({
    trigger: 'gate_failure', target: 'arbiter-fence',
    task: 'Change Arbiter behaviour.', touches: ['arbiter_behaviour'],
    evidenceRefs: ['checklist.json'], idempotencyKey: 'gate:arbiter:1',
  });
  assert.equal(raised.item.state, 'refused');
  assert.equal(raised.item.needsPeterApproval, true);
  assert.equal(herdr.calls.length, 0);
  assert.ok(auditStore.entries()
    .some((e) => e.action === 'incident.refused'));
  assert.ok(notes.some((n) => n.channel === 'slack'));
});

test('connected mode passes the formed task to the CEO seam under one lease', async () => {
  const handed = [];
  const dispatcher = createIncidentDispatcher({
    store: createIncidentQueueStore({}),
    auditStore: createMemoryAuditStore(), herdrClient: fakeHerdr(),
    mode: 'paperclip_connected',
    paperclipHandover: async (task) => { handed.push(task);
      return { ok: true, ackId: 'ceo-ack-1' }; },
    now: () => Date.parse('2026-12-23T17:40:00Z'),
  });
  const result = await dispatcher.sweep({
    bookingJournal: { mismatch: true, ref: 'booking_journal.json' },
  });
  assert.equal(handed.length, 1);
  assert.equal(handed[0].trigger, 'booking_journal_mismatch');
  assert.deepEqual(handed[0].evidenceRefs, ['booking_journal.json']);
  assert.ok(handed[0].leaseId);
  assert.equal(result.raised[0].item.state, 'acknowledged');
  assert.equal(result.raised[0].item.lease.holder, 'paperclip-ceo');
  // A second sweep of the same evidence hands nothing over twice.
  await dispatcher.sweep({
    bookingJournal: { mismatch: true, ref: 'booking_journal.json' } });
  assert.equal(handed.length, 1);
});

test('connected mode without an approved seam queues honestly, never fakes handover', async () => {
  const herdr = fakeHerdr();
  const dispatcher = createIncidentDispatcher({
    store: createIncidentQueueStore({}),
    auditStore: createMemoryAuditStore(), herdrClient: herdr,
    mode: 'paperclip_connected', paperclipHandover: null,
    now: () => Date.parse('2026-12-23T17:40:00Z'),
  });
  const result = await dispatcher.sweep({
    gate: { passed: false, failedChecks: ['slip-build'], ref: 'checklist.json' },
  });
  assert.equal(result.raised[0].item.state, 'queued');
  assert.equal(result.raised[0].item.seamState,
    'paperclip_seam_pending_peter_answer');
  assert.equal(herdr.calls.length, 0);
});

test('failback: board blocking escalates at two minutes, standalone resumes at five', async () => {
  let clock = Date.parse('2026-12-23T17:40:00Z');
  const notes = [];
  const herdr = fakeHerdr();
  const dispatcher = createIncidentDispatcher({
    store: createIncidentQueueStore({}),
    auditStore: createMemoryAuditStore(), herdrClient: herdr,
    mode: 'paperclip_connected', paperclipHandover: null,
    notify: async (note) => { notes.push(note); },
    now: () => clock,
  });
  dispatcher.notePaperclipHeartbeat(clock);
  await dispatcher.sweep({
    withheld: { open: true, date: '2026-12-23', causes: ['X'],
      ref: 'withheld_2026-12-23.json' } });
  clock += 2 * 60000 + 1000;
  let tick = await dispatcher.tick();
  assert.equal(tick.escalated.length, 1);
  assert.ok(notes.some((n) => n.channel === 'slack'
    && n.kind === 'paperclip_failback_escalation'));
  assert.equal(dispatcher.mode(), 'paperclip_connected');
  clock += 3 * 60000;
  tick = await dispatcher.tick();
  assert.equal(tick.failedBack, true);
  assert.equal(dispatcher.mode(), 'standalone');
  const item = dispatcher.queue()[0];
  assert.equal(item.state, 'dispatched');
  assert.equal(item.lease.holder, 'standalone-herdr');
});

test('acknowledged in-flight work reads unknown on failback, never yanked', async () => {
  let clock = Date.parse('2026-12-23T17:40:00Z');
  const dispatcher = createIncidentDispatcher({
    store: createIncidentQueueStore({}),
    auditStore: createMemoryAuditStore(), herdrClient: fakeHerdr(),
    mode: 'paperclip_connected',
    paperclipHandover: async () => ({ ok: true, ackId: 'ack-9' }),
    now: () => clock,
  });
  dispatcher.notePaperclipHeartbeat(clock);
  await dispatcher.sweep({
    vendor: { errors: 50, threshold: 20, ref: 'vendor-health' } });
  assert.equal(dispatcher.queue()[0].state, 'acknowledged');
  clock += 6 * 60000;
  await dispatcher.tick();
  assert.equal(dispatcher.queue()[0].state, 'unknown');
});

test('restart recovers the queue with no double dispatch', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'incident-queue-'));
  const path = join(dir, 'queue.json');
  const clock = () => Date.parse('2026-12-23T17:40:00Z');
  const first = createIncidentDispatcher({
    store: createIncidentQueueStore({ path, now: clock }),
    auditStore: createMemoryAuditStore(), herdrClient: fakeHerdr(),
    mode: 'paperclip_connected',
    paperclipHandover: async () => ({ ok: true, ackId: 'ack-1' }),
    now: clock,
  });
  await first.sweep({
    scoring: { anomaly: true, detail: 'drift', ref: 'scoring.json' } });
  // Simulate a second item left dispatched but unacknowledged at crash.
  const store = createIncidentQueueStore({ path, now: clock });
  const crashed = store.enqueue({
    trigger: 'gate_failure', target: 'checklist', task: 'Fix gate.',
    touches: [], severity: 'degraded_quality',
    evidenceRefs: ['checklist.json'], idempotencyKey: 'gate:crash:1',
    state: 'dispatched',
    lease: { id: 'lease-old', holder: 'standalone-herdr',
      acquiredAt: '2026-12-23T17:39:00.000Z', acknowledgedAt: null },
  }).item;
  const herdr = fakeHerdr();
  const second = createIncidentDispatcher({
    store: createIncidentQueueStore({ path, now: clock }),
    auditStore: createMemoryAuditStore(), herdrClient: herdr, now: clock,
  });
  const recovered = await second.recover();
  const byId = Object.fromEntries(second.queue().map((i) => [i.id, i]));
  assert.equal(Object.values(byId).find((i) => i.trigger === 'scoring_anomaly').state,
    'unknown');
  // Dispatched but unacknowledged work may already be executing,
  // because acknowledgement is recorded only after the external
  // call returns. Recovery reads it unknown and never dispatches
  // the same external work a second time.
  assert.equal(byId[crashed.id].state, 'unknown');
  assert.equal(herdr.calls.filter(([n]) => n === 'workspace').length, 0);
  assert.ok(recovered.unknown.includes(crashed.id));
  assert.equal(recovered.requeued.length, 0);
  // Re-firing the same detectors after restart creates nothing new.
  await second.sweep({
    scoring: { anomaly: true, detail: 'drift', ref: 'scoring.json' } });
  assert.equal(second.queue().length, 2);
});

test('outcome recording closes the task and frees the serial queue', async () => {
  const herdr = fakeHerdr();
  const dispatcher = createIncidentDispatcher({
    store: createIncidentQueueStore({}),
    auditStore: createMemoryAuditStore(), herdrClient: herdr,
    now: () => Date.parse('2026-12-23T17:40:00Z'),
  });
  await dispatcher.sweep({
    preflight: { ok: false, ref: 'preflight.json' },
    sequencer: { alive: false, ref: 'seq.json' },
  });
  // Serial discipline: only the head dispatched.
  assert.equal(herdr.calls.filter(([n]) => n === 'workspace').length, 1);
  const head = dispatcher.queue()[0];
  const done = await dispatcher.recordOutcome(head.id, { ok: true });
  assert.equal(done.item.state, 'done');
  assert.equal(herdr.calls.filter(([n]) => n === 'workspace').length, 2);
});

test('server sweep raises with no operator call and manual endpoint still works', async () => {
  const { createApp } = await import('../server.mjs');
  const herdr = fakeHerdr();
  const server = createApp({ env: {
    ADMIN_UI_LOCAL_PASSWORD: 'local-admin-placeholder',
    herdrClient: herdr,
    incidentSnapshot: {
      withheld: { open: true, date: '2026-12-23',
        causes: ['VERIFIER_LOG_INVALID'], ref: 'withheld_2026-12-23.json' },
    },
  } });
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  const base = `http://127.0.0.1:${server.address().port}`;
  const call = async (path, { method = 'GET', token, body } = {}) => {
    const response = await fetch(base + path, { method,
      headers: { 'content-type': 'application/json',
        ...(token ? { authorization: `Bearer ${token}` } : {}) },
      body: body === undefined ? undefined : JSON.stringify(body) });
    return { status: response.status,
      body: await response.json().catch(() => ({})) };
  };
  try {
    assert.equal((await call('/api/operations/incident-queue')).status, 401);
    const operator = await call('/api/auth/login', { method: 'POST',
      body: { password: 'local-admin-placeholder', username: 'operator' } });
    const token = operator.body.token;
    await call('/api/auth/step-up', { method: 'POST', token,
      body: { password: 'local-admin-placeholder' } });
    const swept = await call('/api/operations/incident-sweep', {
      method: 'POST', token, body: { reason: 'detector sweep proof' } });
    assert.equal(swept.status, 200);
    assert.equal(swept.body.raised.length, 1);
    assert.equal(swept.body.raised[0].trigger, 'withheld_board');
    assert.equal(swept.body.raised[0].state, 'dispatched');
    const again = await call('/api/operations/incident-sweep', {
      method: 'POST', token, body: { reason: 'detector sweep proof' } });
    assert.equal(again.body.raised[0].duplicate, true);
    assert.equal(again.body.queue.length, 1);
    const manual = await call('/api/operations/auto-repair', {
      method: 'POST', token,
      body: { trigger: 'gate_failure', target: 'manual-proof',
        task: 'Fix the manual proof fault.',
        reason: 'manual endpoint still works' } });
    assert.equal(manual.status, 200);
    assert.equal(manual.body.assignment.ok, true);
    assert.ok(manual.body.queueItem.id);
    const refused = await call('/api/operations/auto-repair', {
      method: 'POST', token,
      body: { trigger: 'gate_failure', target: 'oracle-proof',
        task: 'Touch Oracle.', touches: ['oracle_code'],
        reason: 'boundary refusal proof' } });
    assert.equal(refused.status, 403);
    assert.equal(refused.body.queueItem.state, 'refused');
    const queue = await call('/api/operations/incident-queue', { token });
    assert.equal(queue.status, 200);
    assert.equal(queue.body.queue.length, 3);
    const health = await call('/health');
    assert.equal(health.body.incidentQueue.mode, 'standalone');
  } finally {
    server.close();
  }
});


test('server detector reads latest suffixed withheld folder, no false green', async () => {
  const { createApp } = await import('../server.mjs');
  const root = mkdtempSync(join(tmpdir(), 'incident-withheld-'));
  const plain = join(root, '2026-12-23');
  const revised = join(root, '2026-12-23-revised');
  mkdirSync(plain); mkdirSync(revised);
  const earlier = new Date('2026-12-23T10:00:00Z');
  const withheldAt = new Date('2026-12-23T16:00:00Z');
  const touchedLater = new Date('2026-12-23T17:00:00Z');
  writeFileSync(join(plain, 'verdicts.json'),
    JSON.stringify({ verdicts: [] }));
  utimesSync(join(plain, 'verdicts.json'), earlier, earlier);
  utimesSync(plain, touchedLater, touchedLater);
  const withheldPath = join(revised, 'withheld_2026-12-23-revised.json');
  writeFileSync(withheldPath, JSON.stringify({
    fixed: false, status: 'withheld',
    failing_checks: [{ id: 'slip-build' }],
  }));
  utimesSync(withheldPath, withheldAt, withheldAt);
  const herdr = fakeHerdr();
  const server = createApp({ env: {
    ADMIN_UI_LOCAL_PASSWORD: 'local-admin-placeholder',
    GOAT_DAILY_RUNS_DIR: root,
    herdrClient: herdr,
  } });
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  const base = `http://127.0.0.1:${server.address().port}`;
  const call = async (path, { method = 'GET', token, body } = {}) => {
    const response = await fetch(base + path, { method,
      headers: { 'content-type': 'application/json',
        ...(token ? { authorization: `Bearer ${token}` } : {}) },
      body: body === undefined ? undefined : JSON.stringify(body) });
    return { status: response.status,
      body: await response.json().catch(() => ({})) };
  };
  try {
    const operator = await call('/api/auth/login', { method: 'POST',
      body: { password: 'local-admin-placeholder', username: 'operator' } });
    const token = operator.body.token;
    await call('/api/auth/step-up', { method: 'POST', token,
      body: { password: 'local-admin-placeholder' } });
    const swept = await call('/api/operations/incident-sweep', {
      method: 'POST', token, body: { reason: 'suffixed withheld proof' } });
    assert.equal(swept.status, 200, JSON.stringify(swept.body));
    const withheld = swept.body.queue
      .find((item) => item.trigger === 'withheld_board');
    assert.ok(withheld, JSON.stringify(swept.body.raised));
    assert.equal(withheld.target, 'board-2026-12-23');
    assert.deepEqual(withheld.evidenceRefs,
      ['2026-12-23-revised/withheld_2026-12-23-revised.json']);
  } finally {
    server.close();
  }
});
