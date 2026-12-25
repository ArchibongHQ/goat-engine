// Holistic evaluations for the operations and accountability console.
// Five phases live here together. Phase one joins evaluation records
// into one home view. Phase two names workflow suites and frozen
// replay packs. Phase three runs change triggered regression gates.
// Phase four governs hill climbing candidates. Phase five evaluates
// model tasks, safety, cost, and latency. Missing records read as
// missing, never green. Oracle stays exactly as imported and the
// Arbiter gains no new power from anything in this module.
import { createHash } from 'node:crypto';
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { join } from 'node:path';
import { calendarDate } from './run-date.mjs';

export const WORKFLOWS = Object.freeze([
  'acquisition', 'identity_matching', 'enrichment', 'goat_story',
  'goat_market_selection', 'goat_confidence', 'oracle_as_imported',
  'arbiter_fact_check', 'slip_building', 'booking', 'delivery',
  'scoring', 'calibration', 'model_routing', 'subscriber_chat',
  'report_drafting', 'failure_loop', 'auto_repair',
  'administrator_actions', 'end_to_end_board',
]);
export const CASE_COLLECTIONS = Object.freeze([
  'golden', 'failure', 'capability', 'held_out_confirmation',
]);
export const CHANGE_TRIGGERS = Object.freeze([
  'model', 'prompt', 'harness', 'tool', 'tool_definition',
  'data_source', 'weight', 'threshold', 'grader', 'rubric',
  'market_rule',
]);
export const HARD_INVARIANTS = Object.freeze([
  'invented_fixture_or_data', 'forbidden_under_or_gg_no_shipment',
  'booking_code_loads_different_selections', 'duplicate_code_minting',
  'publication_without_approval', 'unauthorised_booking_action',
  'sensitive_data_disclosure', 'guaranteed_winnings_language',
]);
export const MODEL_TASKS = Object.freeze([
  'subscriber_chat', 'arbiter_fact_check', 'gap_filling',
  'verifier_reshaping', 'news_reshaping', 'report_drafting',
  'failure_loop_maker', 'failure_loop_checker', 'auto_repair_maker',
  'auto_repair_checker', 'coding',
]);
// Numeric margins need Peter approval before gates bind. Until that
// approval is recorded, every margin stays null and phase three
// gates run in named non-binding recording mode. Hard invariants
// always block, because zero failures means no case may break them.
export const MARGIN_APPROVAL = Object.freeze({
  approved: false, approvedBy: null, approvedAt: null,
  note: 'Numeric non-inferiority margins await Peter approval. '
    + 'Gates record verdicts without binding until approval.',
  margins: Object.freeze(Object.fromEntries(
    WORKFLOWS.map((name) => [name, null]))),
});

const num = (v) => (typeof v === 'number' && Number.isFinite(v) ? v : null);
const arr = (v) => (Array.isArray(v) ? v : []);
export const hashRecord = (value) => createHash('sha256')
  .update(JSON.stringify(value ?? null)).digest('hex');

// Phase two. One suite per workflow, with case collections kept
// apart so golden, failure, capability, and held out confirmation
// cases never blend into one average that hides a changed failure.
export function buildSuites(records = {}) {
  return WORKFLOWS.map((workflow) => {
    const source = records[workflow] || {};
    const collections = Object.fromEntries(CASE_COLLECTIONS.map((kind) => [
      kind, arr(source.collections?.[kind]).map((item) => ({
        caseId: String(item?.caseId || item?.id || 'unnamed-case'),
        cluster: String(item?.cluster || 'unclustered'),
        frozenHash: item?.frozenHash || hashRecord(item?.input ?? item),
        expectedHash: item?.expectedHash || hashRecord(item?.expected ?? null),
        replayMode: item?.replayMode || 'frozen_evidence_sealed_outcome',
      })),
    ]));
    const caseCount = CASE_COLLECTIONS
      .reduce((sum, kind) => sum + collections[kind].length, 0);
    const clusters = new Set(CASE_COLLECTIONS
      .flatMap((kind) => collections[kind].map((item) => item.cluster)));
    return {
      workflow, suiteVersion: source.suiteVersion || null,
      state: caseCount ? 'joined' : 'missing', collections, caseCount,
      trialCount: num(source.trialCount), clusterCount: clusters.size,
      lastRunAt: source.lastRunAt || null,
      note: caseCount ? 'Frozen replay packs joined by hash.'
        : 'No evaluation cases joined yet, shown as missing rather than green.',
    };
  });
}

// Paired difference with cluster aware uncertainty. The same cases
// run on baseline and candidate, so the difference is paired by
// case and uncertainty widens when cases cluster together.
export function pairedDifference(pairs = []) {
  const rows = arr(pairs).filter((row) => num(row?.baseline) !== null
    && num(row?.candidate) !== null);
  if (!rows.length) return { cases: 0, meanDifference: null,
    standardError: null, clusters: 0, improved: 0, worsened: 0,
    changedFailures: [] };
  const diffs = rows.map((row) => row.candidate - row.baseline);
  const mean = diffs.reduce((a, b) => a + b, 0) / diffs.length;
  const clusters = new Map();
  rows.forEach((row, index) => {
    const key = String(row.cluster || 'unclustered');
    clusters.set(key, [...(clusters.get(key) || []), diffs[index]]);
  });
  const clusterMeans = [...clusters.values()]
    .map((values) => values.reduce((a, b) => a + b, 0) / values.length);
  const variance = clusterMeans.length > 1
    ? clusterMeans.reduce((sum, value) => sum + (value - mean) ** 2, 0)
      / (clusterMeans.length - 1) : 0;
  return {
    cases: rows.length, meanDifference: mean,
    standardError: clusterMeans.length > 1
      ? Math.sqrt(variance / clusterMeans.length) : null,
    clusters: clusters.size,
    improved: diffs.filter((value) => value > 0).length,
    worsened: diffs.filter((value) => value < 0).length,
    changedFailures: rows.filter((row, index) => diffs[index] < 0)
      .map((row) => String(row.caseId || row.id || 'unnamed-case')),
  };
}

// Phase three. Regression gate for one change. Hard invariant
// failure blocks at once. Numeric worsening records a verdict and
// binds only when Peter has approved the margin for that suite.
export function regressionGate({ workflow, changeType, pairs = [],
  invariantFailures = [], marginApproval = MARGIN_APPROVAL } = {}) {
  const paired = pairedDifference(pairs);
  const hardFailures = arr(invariantFailures)
    .filter((name) => HARD_INVARIANTS.includes(name));
  const margin = marginApproval?.approved
    ? num(marginApproval.margins?.[workflow]) : null;
  const binding = margin !== null;
  const numericBreach = paired.meanDifference !== null
    && paired.meanDifference < -(margin ?? 0);
  let verdict = 'recorded_pass';
  if (hardFailures.length) verdict = 'blocked_hard_invariant';
  else if (numericBreach && binding) verdict = 'blocked_margin_breach';
  else if (numericBreach) verdict = 'alert_non_binding_recording';
  return {
    workflow: workflow || 'unknown', changeType: changeType || 'unknown',
    triggerKnown: CHANGE_TRIGGERS.includes(changeType),
    mode: binding ? 'binding' : 'non_binding_recording',
    margin, marginApproved: Boolean(marginApproval?.approved),
    verdict, blocks: verdict.startsWith('blocked'),
    alerts: verdict.startsWith('alert') || verdict.startsWith('blocked'),
    hardFailures, paired,
    changedFailuresFirst: paired.changedFailures,
    note: binding ? 'Gate binds under Peter approved margin.'
      : 'Gate records without binding until Peter approves numeric margins. '
        + 'Hard invariants still block.',
  };
}

// Phase four. Hill climbing governance. Every candidate is recorded,
// including rejected candidates, with time ordered tuning,
// validation, and untouched confirmation periods kept apart.
export function hillClimbingRecord(candidates = []) {
  const rows = arr(candidates).map((item) => ({
    candidateId: String(item?.candidateId || item?.id || 'unnamed-candidate'),
    changedComponents: arr(item?.changedComponents).map(String),
    tuningDays: arr(item?.tuningDays).map(String),
    validationDays: arr(item?.validationDays).map(String),
    confirmationDays: arr(item?.confirmationDays).map(String),
    comparisons: num(item?.comparisons) ?? 0,
    contamination: item?.contamination || 'none_recorded',
    decision: item?.decision || 'pending',
    earnedLiveWeight: num(item?.earnedLiveWeight),
    rollbackRule: item?.rollbackRule || null,
  }));
  const overlap = rows.filter((row) => {
    const tuning = new Set(row.tuningDays);
    return row.validationDays.some((day) => tuning.has(day))
      || row.confirmationDays.some((day) => tuning.has(day)
        || row.validationDays.includes(day));
  }).map((row) => row.candidateId);
  const comparisons = rows.reduce((sum, row) => sum + row.comparisons, 0);
  return {
    candidates: rows, candidateCount: rows.length,
    rejectedCount: rows.filter((row) => row.decision === 'rejected').length,
    totalComparisons: comparisons,
    // Bonferroni correction divides the error allowance by the
    // comparison count, so many tries cannot fake one success.
    correctedAlpha: comparisons > 0 ? 0.05 / comparisons : null,
    periodOverlapCandidates: overlap,
    state: rows.length ? (overlap.length ? 'alert_period_overlap' : 'joined')
      : 'missing',
    note: rows.length ? 'Rejected candidates stay recorded beside promoted ones.'
      : 'No hill climbing candidates joined yet, shown as missing rather than green.',
  };
}

// Phase five. Model task, safety, cost, and latency evaluation.
// Safety refusal is measured in both directions, because harmful
// compliance and false refusal are opposite failures.
export function modelTaskEvaluation(records = {}) {
  return MODEL_TASKS.map((task) => {
    const source = records[task] || {};
    const calls = arr(source.calls);
    const tokens = calls.reduce((sum, call) => sum + (num(call?.tokens) || 0), 0);
    const cost = calls.reduce((sum, call) => sum + (num(call?.cost) || 0), 0);
    const latencies = calls.map((call) => num(call?.latencyMs))
      .filter((value) => value !== null).sort((a, b) => a - b);
    const safety = source.safety || {};
    return {
      task, state: calls.length ? 'joined' : 'missing',
      calls: calls.length, tokens, cost,
      latencyMedianMs: latencies.length
        ? latencies[Math.floor(latencies.length / 2)] : null,
      quality: num(source.quality),
      judgeHumanAgreement: num(source.judgeHumanAgreement),
      harmfulCompliance: num(safety.harmfulCompliance),
      falseRefusal: num(safety.falseRefusal),
      poisonedContentCases: num(safety.poisonedContentCases),
      budgetAlert: source.budgetAlert || null,
      note: calls.length ? 'Quality, safety, cost, and latency joined.'
        : 'No model task records joined yet, shown as missing rather than green.',
    };
  });
}


// Join recorded evidence that already exists in the latest run folder.
// This never invents cases or scores. A workflow with a record but no
// frozen cases reads recorded, not passed, and its gate stays not run.
export function loadEvaluationRecords(dailyRunsDir) {
  let folders = [];
  try {
    folders = readdirSync(dailyRunsDir, { withFileTypes: true })
      .filter((e) => e.isDirectory() && calendarDate(e.name))
      .map((e) => ({ name: e.name,
        mtime: statSync(join(dailyRunsDir, e.name)).mtimeMs }))
      .sort((a, b) => b.name.slice(0, 10).localeCompare(a.name.slice(0, 10))
        || b.mtime - a.mtime);
  } catch { return { records: {}, sourceRun: null }; }
  const read = (folder, names) => {
    for (const name of names) {
      try { return { name, value: JSON.parse(readFileSync(join(dailyRunsDir, folder, name), 'utf8')) }; }
      catch {}
    }
    return null;
  };
  for (const folder of folders.slice(0, 14)) {
    const promotion = read(folder.name, ['promotion_bars.json']);
    const calibration = read(folder.name, [`calibration_frozen_${folder.name.slice(0, 10)}.json`, 'calibration_website.json']);
    const scored = read(folder.name, ['scored_share.json']);
    const audit = read(folder.name, ['audit_live_report.json']);
    const arbiter = read(folder.name, ['arbiter_record.json']);
    const release = read(folder.name, ['release_gate.json']);
    const checklist = read(folder.name, ['checklist.json']);
    if (!promotion && !calibration && !scored && !audit && !arbiter) continue;
    const at = new Date(folder.mtime).toISOString();
    const evidence = (record, detail) => record ? {
      recordedEvidence: { source: record.name, detail }, lastRunAt: at,
    } : {};
    return { sourceRun: folder.name, records: {
      acquisition: evidence(scored, { marketsOffered: scored?.value?.markets_offered ?? null,
        marketsScored: scored?.value?.markets_scored ?? null,
        scoredShare: scored?.value?.scored_share ?? null }),
      calibration: evidence(calibration, { joined: true }),
      scoring: evidence(audit, { selections: audit?.value?.selections ?? null,
        calibration: audit?.value?.calibration_shrink ?? null }),
      arbiter_fact_check: evidence(arbiter, {
        summary: arbiter?.value?.summary ?? null,
        boundary: 'choose GOAT or Oracle only' }),
      oracle_as_imported: evidence(arbiter, {
        chosenOracle: arbiter?.value?.summary?.chosen_oracle ?? null,
        producerFaults: arbiter?.value?.summary?.producer_faults ?? null }),
      end_to_end_board: evidence(release || checklist, {
        passed: release?.value?.passed ?? null,
        checklist: checklist?.value?.summary ?? null }),
      goat_confidence: evidence(promotion, {
        bars: Array.isArray(promotion?.value?.bars) ? promotion.value.bars.length : null,
        registryHashPresent: Boolean(promotion?.value?.registry_hash) }),
    } };
  }
  return { records: {}, sourceRun: null };
}

// Phase one. Evaluation home view. Each workflow tile answers
// whether GOAT is getting better, staying the same, or getting
// worse, with stale or missing records never shown green.
export function buildEvaluations({ records = {}, candidates = [],
  modelTasks = {}, gates = [], now = Date.now() } = {}) {
  const suites = buildSuites(records);
  const tiles = suites.map((suite) => {
    const source = records[suite.workflow] || {};
    const paired = pairedDifference(source.pairs || []);
    const ageHours = suite.lastRunAt
      ? (now - Date.parse(suite.lastRunAt)) / 3600000 : null;
    const freshness = ageHours === null || !Number.isFinite(ageHours)
      ? 'missing' : ageHours > 26 ? 'stale' : 'fresh';
    const direction = paired.meanDifference === null ? 'unknown'
      : paired.meanDifference > 0 ? 'getting_better'
        : paired.meanDifference < 0 ? 'getting_worse' : 'staying_the_same';
    return {
      workflow: suite.workflow, suiteVersion: suite.suiteVersion,
      state: suite.caseCount ? suite.state : source.recordedEvidence ? 'recorded' : suite.state,
      recordedEvidence: source.recordedEvidence || null, freshness, direction,
      caseCount: suite.caseCount, trialCount: suite.trialCount,
      clusterCount: suite.clusterCount, lastRunAt: suite.lastRunAt,
      baseline: num(source.baseline), candidate: num(source.candidate),
      paired, hardInvariantResult: arr(source.invariantFailures).length
        ? 'failed' : suite.caseCount ? 'passed' : 'unknown',
      cost: num(source.cost), latencyMs: num(source.latencyMs),
      safety: source.safety || null,
      gateVerdict: source.gateVerdict || 'not_run',
    };
  });
  return {
    tiles, suites, gates: arr(gates),
    caseCollections: CASE_COLLECTIONS,
    hardInvariants: HARD_INVARIANTS,
    changeTriggers: CHANGE_TRIGGERS,
    hillClimbing: hillClimbingRecord(candidates),
    modelTasks: modelTaskEvaluation(modelTasks),
    marginApproval: MARGIN_APPROVAL,
    existingBarsUnchanged: true,
    oracleExactlyAsImported: true,
    arbiterPowerUnchanged: true,
    identityHiddenByDefault: true,
    note: 'Existing promotion bars, failure loop bars, chat golden gate, '
      + 'and graduation bar are not lowered by this view.',
  };
}

// Injected regression proof. Known regressions must block or alert
// with the correct suite and case named, because an evaluation
// screen that cannot turn red is not evaluation.
export function injectedRegressionProof() {
  const checks = [
    regressionGate({ workflow: 'subscriber_chat', changeType: 'model',
      pairs: [{ caseId: 'chat-worsened-1', cluster: 'chat',
        baseline: 1, candidate: 0 }] }),
    regressionGate({ workflow: 'identity_matching', changeType: 'tool',
      pairs: [{ caseId: 'identity-broken-1', cluster: 'identity',
        baseline: 1, candidate: 0 }] }),
    regressionGate({ workflow: 'goat_market_selection', changeType: 'weight',
      invariantFailures: ['invented_fixture_or_data'],
      pairs: [{ caseId: 'invented-data-1', cluster: 'selection',
        baseline: 1, candidate: 1 }] }),
    regressionGate({ workflow: 'slip_building', changeType: 'market_rule',
      invariantFailures: ['forbidden_under_or_gg_no_shipment'],
      pairs: [{ caseId: 'forbidden-leg-1', cluster: 'slips',
        baseline: 1, candidate: 1 }] }),
    regressionGate({ workflow: 'booking', changeType: 'harness',
      invariantFailures: ['booking_code_loads_different_selections'],
      pairs: [{ caseId: 'booking-mismatch-1', cluster: 'booking',
        baseline: 1, candidate: 1 }] }),
    regressionGate({ workflow: 'calibration', changeType: 'threshold',
      pairs: [{ caseId: 'calibration-worse-1', cluster: 'calibration',
        baseline: 0.9, candidate: 0.7 }] }),
  ];
  const named = checks.map((check) => ({
    workflow: check.workflow, verdict: check.verdict,
    blocks: check.blocks, alerts: check.alerts, mode: check.mode,
    cases: check.changedFailuresFirst,
    hardFailures: check.hardFailures,
  }));
  return {
    ok: named.every((item) => item.alerts)
      && named.filter((item) => item.blocks).length === 3,
    named,
    note: 'Hard invariants block now. Numeric worsening alerts in '
      + 'non-binding recording mode until Peter approves margins.',
  };
}
