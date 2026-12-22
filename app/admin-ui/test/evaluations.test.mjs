import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import {
  buildEvaluations, buildSuites, pairedDifference, regressionGate,
  hillClimbingRecord, modelTaskEvaluation, injectedRegressionProof,
  WORKFLOWS, MARGIN_APPROVAL,
} from '../evaluations.mjs';

test('home view covers every workflow with honest missing states', () => {
  const view = buildEvaluations({});
  assert.equal(view.tiles.length, WORKFLOWS.length);
  assert.ok(view.tiles.every((tile) => tile.state === 'missing'));
  assert.ok(view.tiles.every((tile) => tile.direction === 'unknown'));
  assert.equal(view.existingBarsUnchanged, true);
  assert.equal(view.oracleExactlyAsImported, true);
  assert.equal(view.arbiterPowerUnchanged, true);
  assert.equal(view.marginApproval.approved, false);
});

test('suites keep case collections apart with frozen hashes', () => {
  const suites = buildSuites({ booking: { suiteVersion: 'v1', collections: {
    golden: [{ caseId: 'g1', cluster: 'day-a', input: { a: 1 }, expected: 'ok' }],
    failure: [{ caseId: 'f1', cluster: 'day-a' }],
    held_out_confirmation: [{ caseId: 'h1', cluster: 'day-b' }],
  } } });
  const booking = suites.find((suite) => suite.workflow === 'booking');
  assert.equal(booking.caseCount, 3);
  assert.equal(booking.clusterCount, 2);
  assert.match(booking.collections.golden[0].frozenHash, /^[0-9a-f]{64}$/);
  assert.equal(booking.collections.capability.length, 0);
});

test('paired difference names changed failures before averages', () => {
  const paired = pairedDifference([
    { caseId: 'a', cluster: 'one', baseline: 1, candidate: 0 },
    { caseId: 'b', cluster: 'two', baseline: 0, candidate: 1 },
    { caseId: 'c', cluster: 'two', baseline: 1, candidate: 1 },
  ]);
  assert.equal(paired.cases, 3);
  assert.deepEqual(paired.changedFailures, ['a']);
  assert.equal(paired.improved, 1);
  assert.equal(paired.worsened, 1);
});

test('numeric gate records without binding until margins are approved', () => {
  const result = regressionGate({ workflow: 'calibration',
    changeType: 'threshold',
    pairs: [{ caseId: 'c1', cluster: 'cal', baseline: 0.9, candidate: 0.7 }] });
  assert.equal(result.mode, 'non_binding_recording');
  assert.equal(result.verdict, 'alert_non_binding_recording');
  assert.equal(result.blocks, false);
  assert.equal(result.alerts, true);
  assert.deepEqual(result.changedFailuresFirst, ['c1']);
});

test('hard invariant blocks now and approved margin binds later', () => {
  const hard = regressionGate({ workflow: 'slip_building',
    changeType: 'market_rule',
    invariantFailures: ['forbidden_under_or_gg_no_shipment'] });
  assert.equal(hard.blocks, true);
  const approved = { approved: true, margins: { calibration: 0.05 } };
  const bound = regressionGate({ workflow: 'calibration',
    changeType: 'model', marginApproval: approved,
    pairs: [{ caseId: 'c1', cluster: 'cal', baseline: 0.9, candidate: 0.7 }] });
  assert.equal(bound.mode, 'binding');
  assert.equal(bound.blocks, true);
  assert.equal(MARGIN_APPROVAL.margins.calibration, null);
});

test('hill climbing records rejected candidates and period overlap', () => {
  const record = hillClimbingRecord([
    { candidateId: 'one', comparisons: 4, decision: 'rejected',
      tuningDays: ['2026-12-01'], validationDays: ['2026-12-02'],
      confirmationDays: ['2026-12-03'] },
    { candidateId: 'two', comparisons: 6, decision: 'promoted',
      tuningDays: ['2026-12-01'], validationDays: ['2026-12-01'] },
  ]);
  assert.equal(record.rejectedCount, 1);
  assert.equal(record.totalComparisons, 10);
  assert.equal(record.correctedAlpha, 0.005);
  assert.deepEqual(record.periodOverlapCandidates, ['two']);
});

test('model task evaluation joins safety both directions cost latency', () => {
  const tasks = modelTaskEvaluation({ subscriber_chat: {
    quality: 0.92, judgeHumanAgreement: 0.88,
    calls: [{ tokens: 100, cost: 2, latencyMs: 300 },
      { tokens: 50, cost: 1, latencyMs: 500 }],
    safety: { harmfulCompliance: 0, falseRefusal: 0.01,
      poisonedContentCases: 12 },
  } });
  const chat = tasks.find((task) => task.task === 'subscriber_chat');
  assert.equal(chat.state, 'joined');
  assert.equal(chat.tokens, 150);
  assert.equal(chat.cost, 3);
  assert.equal(chat.falseRefusal, 0.01);
  assert.ok(tasks.some((task) => task.state === 'missing'));
});

test('injected regressions block or alert with suite and case named', () => {
  const proof = injectedRegressionProof();
  assert.equal(proof.ok, true);
  assert.equal(proof.named.length, 6);
  assert.equal(proof.named.filter((item) => item.blocks).length, 3);
  assert.ok(proof.named.every((item) => item.alerts));
  assert.ok(proof.named.some((item) => item.workflow === 'booking'
    && item.hardFailures.includes('booking_code_loads_different_selections')));
});

test('dashboard page carries evaluations screen with pause control', () => {
  const page = readFileSync(new URL('../index.html', import.meta.url), 'utf8');
  assert.match(page, /Evaluations/);
  assert.match(page, /Workflow evaluation tiles/);
  assert.match(page, /margins awaiting approval/);
  assert.equal(page.includes('\u2014'), false);
});
