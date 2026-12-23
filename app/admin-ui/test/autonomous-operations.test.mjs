// Autonomous operations phase one, operations core only.
// The morning sweep turns joined God Mode records into deduplicated
// tasks with evidence references only. No slip code, pick, subscriber
// identity or secret may enter a task, a quality note or a digest.
import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import {
  classifyAutonomy, boardPauseState, buildMorningSweep,
  createAutonomousTaskStore, runAutonomousSweep,
  AUTONOMOUS_SCHEDULE, autonomousSlotDue,
} from '../autonomous-operations.mjs';

// 07:30 Nigerian time on 24 December 2026, after board delivery.
const MORNING = Date.parse('2026-12-24T06:30:00.000Z');

function operationsFixture() {
  return {
    runs: [{
      date: '2026-12-23', runId: '2026-12-23',
      withheld: { open: true, causes: ['slip_build_empty_majority'],
        source: 'withheld_2026-12-23.json' },
      stages: [
        { name: 'acquisition', state: 'passed', detail: {} },
        { name: 'identity_matching', state: 'failed',
          detail: { deadSources: ['weather-source'] } },
        { name: 'delivery', state: 'failed',
          detail: { receipts: 1, failures: 2 } },
        { name: 'scoring', state: 'passed', detail: { accuracy: {
          hitRate: 0.4, claimedConfidence: 0.7, closingLineValue: -0.02,
          decidedLegs: 40, separateBoards: 1,
          coverage: { closing: 0.9 }, calibration: { state: 'collecting' },
        } } },
        { name: 'booking', state: 'unknown', detail: {} },
      ],
    }],
    internal: { tokenPass: { state: 'not_purchased' },
      accuracyTrend: [{ date: '2026-12-23', hitRate: 0.4,
        claimedConfidence: 0.7, closingLineValue: -0.02,
        decidedLegs: 40, separateBoards: 1, coverage: { closing: 0.9 } }] },
    external: { vendorHealth: [
      { name: 'mail-vendor', state: 'failed', errors: 9, threshold: 3,
        ref: 'vendor-health' },
      { name: 'quiet-vendor', state: 'unknown' },
    ] },
  };
}

function sweepInput(overrides = {}) {
  return {
    now: MORNING, load1m: 1.2,
    operations: operationsFixture(),
    supportCases: [
      { reference: 'SUP-1', tag: 'billing', status: 'pending',
        createdAt: '2026-12-22T00:00:00.000Z',
        userId: 'user-secret-id', email: 'person@example.com',
        title: 'Help person@example.com code ABC123 pick Home Win' },
      { reference: 'SUP-2', tag: 'billing', status: 'pending',
        createdAt: '2026-12-23T00:00:00.000Z' },
      { reference: 'SUP-3', tag: 'account', status: 'closed',
        createdAt: '2026-12-20T00:00:00.000Z' },
    ],
    incidentQueue: [],
    manifests: [
      { ref: 'app/package.json', kind: 'npm',
        text: JSON.stringify({ dependencies: { leftpad: '^1.0.0' } }) },
      { ref: 'requirements.txt', kind: 'python',
        text: 'requests==2.30.0\n' },
    ],
    advisories: [
      { id: 'ADV-1', package: 'requests', fixedIn: '2.32.0',
        severity: 'high', ref: 'recorded-advisories' },
      { id: 'ADV-2', package: 'not-installed', fixedIn: '9.9.9',
        severity: 'low', ref: 'recorded-advisories' },
    ],
    docChecks: [
      { behaviour: 'incident queue route', marker: '/api/operations/incident-queue',
        docRef: 'app/admin-ui/README.md', docText: 'Routes are listed elsewhere.' },
      { behaviour: 'home route', marker: '/api/home',
        docRef: 'app/admin-ui/README.md', docText: 'See /api/home for the home record.' },
    ],
    spend: { tokenPass: { state: 'not_purchased' }, vendorFeed: null },
    blockedOnPeter: ['Slack destination naming'],
    paperclip: { configured: false },
    ...overrides,
  };
}

test('autonomy levels are enforced by action name', () => {
  for (const action of ['read_records', 'create_task', 'quality_note',
    'documentation_task', 'digest_record']) {
    assert.equal(classifyAutonomy(action).level, 'automatic', action);
  }
  for (const action of ['price_change', 'public_post_in_peter_name',
    'partnership_outreach', 'user_offer', 'ad_spend', 'contract_change']) {
    assert.equal(classifyAutonomy(action).level, 'ask_first', action);
  }
  for (const action of ['money_movement', 'credentials', 'standing_rules',
    'oracle_code', 'arbiter_behaviour', 'subscriber_identity',
    'legal_commitments']) {
    assert.equal(classifyAutonomy(action).level, 'peter_only', action);
  }
  assert.equal(classifyAutonomy('something_unlisted').level, 'peter_only');
});

test('board window and high load pause the sweep explicitly', () => {
  const early = boardPauseState(Date.parse('2026-12-23T21:00:00.000Z'), 1);
  assert.equal(early.paused, true);
  assert.equal(early.window, 'early_pass');
  const pipeline = boardPauseState(Date.parse('2026-12-24T00:00:00.000Z'), 1);
  assert.equal(pipeline.paused, true);
  assert.equal(pipeline.window, 'main_pipeline_and_delivery');
  assert.equal(boardPauseState(MORNING, 9).paused, true);
  assert.equal(boardPauseState(MORNING, 9).window, 'machine_load');
  assert.equal(boardPauseState(MORNING, 1).paused, false);
});

test('morning sweep forms deduplicated tasks from every named source', () => {
  const sweep = buildMorningSweep(sweepInput());
  const kinds = sweep.tasks.map((task) => task.kind).sort();
  assert.deepEqual(kinds, [
    'analytics_anomaly', 'board_withheld', 'delivery_receipts_missing',
    'dependency_advisory', 'dependency_unpinned', 'documentation_stale',
    'support_open', 'vendor_unhealthy', 'vendor_unhealthy',
  ]);
  const support = sweep.tasks.find((task) => task.kind === 'support_open');
  assert.equal(support.count, 2);
  assert.deepEqual(support.evidenceRefs, ['SUP-1', 'SUP-2']);
  const advisory = sweep.tasks.find(
    (task) => task.kind === 'dependency_advisory');
  assert.match(advisory.title, /requests/);
  assert.match(advisory.title, /ADV-1/);
  assert.equal(sweep.sources.advisories, 'joined');
  assert.equal(sweep.sources.vendorHealth, 'joined');
  assert.deepEqual(sweep.unknownStages, ['booking']);
  for (const task of sweep.tasks) {
    assert.equal(task.autonomy, 'automatic');
    assert.equal(task.state, 'open');
    assert.ok(task.fingerprint);
    assert.ok(task.evidenceRefs.length > 0);
  }
  const serialised = JSON.stringify(sweep);
  for (const forbidden of ['person@example.com', 'user-secret-id',
    'ABC123', 'Home Win']) {
    assert.equal(serialised.includes(forbidden), false, forbidden);
  }
});

test('quality note scores the board and names unknown fields', () => {
  const sweep = buildMorningSweep(sweepInput());
  const note = sweep.qualityNote;
  assert.equal(note.state, 'joined');
  assert.equal(note.boards.length, 1);
  assert.equal(note.boards[0].hitRate, 0.4);
  assert.equal(note.boards[0].claimedConfidence, 0.7);
  assert.ok(Math.abs(note.boards[0].confidenceGap + 0.3) < 1e-9);
  assert.equal(note.boards[0].closingLineValue, -0.02);
  assert.equal(note.boards[0].decidedLegs, 40);
  assert.deepEqual(note.boards[0].coverage, { closing: 0.9 });
  assert.equal(note.calibration.state, 'collecting');

  const missing = buildMorningSweep(sweepInput({
    operations: { runs: [{ date: '2026-12-23', runId: '2026-12-23',
      stages: [{ name: 'scoring', state: 'unknown', detail: {} }] }],
      internal: {}, external: {} },
    supportCases: [], manifests: [], advisories: null, docChecks: [],
  }));
  assert.equal(missing.qualityNote.state, 'unknown');
  assert.equal(missing.qualityNote.boards[0].hitRate, null);
  assert.equal(missing.sources.advisories, 'unknown');
  assert.ok(missing.tasks.some(
    (task) => task.kind === 'scoring_record_missing'));
  assert.equal(missing.tasks.some(
    (task) => task.kind === 'dependency_advisory'), false);
});

test('digest record is honest about spend, delivery and Peter items', () => {
  const sweep = buildMorningSweep(sweepInput());
  const digest = sweep.digest;
  assert.equal(digest.date, '2026-12-24');
  assert.equal(digest.board.state, 'withheld');
  assert.equal(digest.spend.state, 'not_purchased');
  assert.equal(digest.spend.tokenPass, 'not_purchased');
  assert.equal(digest.spend.vendorSpend, null);
  assert.equal(digest.deliveryClaim, 'record_only_not_sent');
  assert.ok(digest.blockedOnPeter.includes('Slack destination naming'));
  assert.equal(digest.boardPause.paused, false);
  assert.equal(sweep.ceoSeam.state, 'not_configured');
  assert.equal(sweep.ceoSeam.dispatcherContinues, true);
  assert.equal(sweep.ceoSeam.standaloneExecutor, 'herdr_repair_agent');
});

test('existing incident work is referenced, never duplicated as a task', () => {
  const sweep = buildMorningSweep(sweepInput({
    incidentQueue: [{ id: 'incident-7', trigger: 'withheld_board',
      target: 'board-2026-12-23', state: 'queued' }],
  }));
  assert.equal(sweep.tasks.some(
    (task) => task.kind === 'board_withheld'), false);
  assert.equal(sweep.existingIncidentTasks, 1);
  assert.equal(sweep.digest.incidents.open, 1);
});

test('peter only and ask first proposals never open as agent work', () => {
  const sweep = buildMorningSweep(sweepInput({
    proposedActions: [
      { action: 'money_movement', title: 'Move money', ref: 'proposal-1' },
      { action: 'price_change', title: 'Change price', ref: 'proposal-2' },
      { action: 'create_task', title: 'Ordinary task', ref: 'proposal-3' },
    ],
  }));
  const byTitle = Object.fromEntries(
    sweep.tasks.map((task) => [task.title, task]));
  assert.equal(byTitle['Move money'].state, 'refused_peter_only');
  assert.equal(byTitle['Move money'].executorSeam.owner, 'peter');
  assert.equal(byTitle['Change price'].state, 'awaiting_peter_approval');
  assert.equal(byTitle['Ordinary task'].state, 'open');
  assert.ok(sweep.digest.blockedOnPeter.some(
    (item) => item.includes('Move money')));
});

test('deduplication survives rerun and restart, paused sweep creates none', () => {
  const dir = mkdtempSync(join(tmpdir(), 'autonomous-ops-'));
  try {
    const path = join(dir, 'tasks.json');
    const store = createAutonomousTaskStore({ path, now: () => MORNING });
    const first = runAutonomousSweep({ store, ...sweepInput() });
    assert.ok(first.created > 0);
    const second = runAutonomousSweep({ store, ...sweepInput() });
    assert.equal(second.created, 0);
    assert.equal(second.duplicates, first.created);
    const reopened = createAutonomousTaskStore({ path, now: () => MORNING });
    assert.equal(reopened.tasks().length, first.created);
    assert.equal(reopened.digest('2026-12-24').board.state, 'withheld');
    const grown = sweepInput();
    grown.supportCases = [...grown.supportCases,
      { reference: 'SUP-9', tag: 'billing', status: 'pending',
        createdAt: '2026-12-23T12:00:00.000Z' }];
    const regrown = runAutonomousSweep({ store: reopened, ...grown });
    assert.equal(regrown.created, 0);
    assert.equal(reopened.tasks().find(
      (task) => task.kind === 'support_open').count, 3);
    const paused = runAutonomousSweep({ store: reopened,
      ...sweepInput({ now: Date.parse('2026-12-23T21:00:00.000Z') }) });
    assert.equal(paused.state, 'paused_board_priority');
    assert.equal(paused.created, 0);
    assert.equal(paused.digest.boardPause.paused, true);
    assert.equal(reopened.tasks().length, first.created);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});

test('server routes refuse anonymous, sweep once, and name health', async () => {
  const { createApp } = await import('../server.mjs');
  const server = createApp({
    now: () => new Date(MORNING),
    env: {
      ADMIN_UI_LOCAL_PASSWORD: 'local-admin-placeholder',
      autonomousSweepInput: sweepInput(),
    },
  });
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
    assert.equal((await call('/api/operations/autonomous')).status, 401);
    assert.equal((await call('/api/operations/autonomous-sweep',
      { method: 'POST', body: { reason: 'proof' } })).status, 401);
    const operator = await call('/api/auth/login', { method: 'POST',
      body: { password: 'local-admin-placeholder', username: 'operator' } });
    const token = operator.body.token;
    await call('/api/auth/step-up', { method: 'POST', token,
      body: { password: 'local-admin-placeholder' } });
    const swept = await call('/api/operations/autonomous-sweep', {
      method: 'POST', token, body: { reason: 'morning sweep proof' } });
    assert.equal(swept.status, 200, JSON.stringify(swept.body));
    assert.ok(swept.body.created > 0);
    assert.equal(swept.body.digest.deliveryClaim, 'record_only_not_sent');
    const again = await call('/api/operations/autonomous-sweep', {
      method: 'POST', token, body: { reason: 'morning sweep proof' } });
    assert.equal(again.body.created, 0);
    assert.equal(again.body.duplicates, swept.body.created);
    const view = await call('/api/operations/autonomous', { token });
    assert.equal(view.status, 200);
    assert.equal(view.body.tasks.length, swept.body.created);
    assert.equal(view.body.lastSweep.state, 'ready');
    assert.equal(JSON.stringify(view.body).includes('person@example.com'),
      false);
    const health = await call('/health');
    assert.equal(health.body.autonomousOperations.openTasks,
      swept.body.created);
  } finally {
    server.close();
  }
});


test('Peter timing: sweep 06:30, digest 20:00, incidents immediate', () => {
  assert.equal(AUTONOMOUS_SCHEDULE.morningSweep, '06:30');
  assert.equal(AUTONOMOUS_SCHEDULE.dailyDigest, '20:00');
  assert.equal(AUTONOMOUS_SCHEDULE.timezone, 'Africa/Lagos');
  assert.equal(AUTONOMOUS_SCHEDULE.boardBlockingIncidents,
    'immediate_any_hour_through_incident_auto_caller');
  // Nigerian time is one hour ahead of coordinated universal time.
  assert.equal(autonomousSlotDue(
    Date.parse('2026-12-24T05:29:00.000Z'), null), null);
  assert.equal(autonomousSlotDue(
    Date.parse('2026-12-24T05:30:00.000Z'), null), 'morning_sweep');
  assert.equal(autonomousSlotDue(
    Date.parse('2026-12-24T05:30:00.000Z'),
    { slot: 'morning_sweep', date: '2026-12-24' }), null);
  assert.equal(autonomousSlotDue(
    Date.parse('2026-12-24T18:59:00.000Z'),
    { slot: 'morning_sweep', date: '2026-12-24' }), null);
  assert.equal(autonomousSlotDue(
    Date.parse('2026-12-24T19:00:00.000Z'),
    { slot: 'morning_sweep', date: '2026-12-24' }), 'daily_digest');
  assert.equal(autonomousSlotDue(
    Date.parse('2026-12-24T19:00:00.000Z'),
    { slot: 'daily_digest', date: '2026-12-24' }), null);
  // The routine sweep never competes with delivery: 06:29 pauses,
  // 06:30 runs.
  assert.equal(boardPauseState(
    Date.parse('2026-12-24T05:29:00.000Z'), 1).paused, true);
  assert.equal(boardPauseState(
    Date.parse('2026-12-24T05:30:00.000Z'), 1).paused, false);
});

test('digest finality waits for scoring and names unscored boards', () => {
  const morning = buildMorningSweep(sweepInput());
  assert.equal(morning.digest.schedule.dailyDigest, '20:00');
  assert.equal(morning.digest.finality, 'provisional_until_20_00_digest');
  assert.equal(morning.digest.quality.latestBoard.scoringState, 'scored');
  const evening = buildMorningSweep(sweepInput({
    now: Date.parse('2026-12-24T19:00:00.000Z'), slot: 'daily_digest',
  }));
  assert.equal(evening.digest.finality, 'final_after_scoring');
  const unscored = buildMorningSweep(sweepInput({
    now: Date.parse('2026-12-24T19:00:00.000Z'), slot: 'daily_digest',
    operations: { runs: [{ date: '2026-12-24', runId: '2026-12-24',
      stages: [{ name: 'scoring', state: 'unknown', detail: {} },
        { name: 'delivery', state: 'passed', detail: { receipts: 2 } }] }],
      internal: {}, external: {} },
    supportCases: [], manifests: [], advisories: null, docChecks: [],
  }));
  assert.equal(unscored.digest.finality, 'final_with_unscored_named');
  assert.equal(unscored.digest.quality.latestBoard.scoringState, 'unscored');
  assert.equal(unscored.digest.quality.latestBoard.hitRate, null);
  assert.match(unscored.qualityNote.boards[0].note, /unscored/i);
});
