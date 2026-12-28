// Operations and accountability console data layer.
// Canonical rule: fresh evidence earns passed. Missing evidence is
// unknown, old evidence is stale, and named failures are failed.
// Codes, picks, chat identifiers and subscriber identity never leave
// this module. Owner access is unfettered and still audited by callers.
import { existsSync, readFileSync, readdirSync, statSync } from 'node:fs';
import { homedir } from 'node:os';
import { join } from 'node:path';
import { discoverDatedRuns, runsDirectoryState } from './run-date.mjs';

export const STAGES = ['acquisition', 'identity_matching', 'enrichment',
  'goat', 'oracle', 'arbiter', 'slips', 'release_gate', 'booking',
  'delivery', 'scoring'];
export const PURPOSES = Object.freeze(['support_case', 'payment_dispute',
  'security_incident', 'harm_review', 'legal_request', 'account_recovery']);
export const OWNER_ROLE = 'owner';
export const isOwner = (role) => role === OWNER_ROLE;
export const AUDIENCE_VIEWS = Object.freeze(['owner', 'admin',
  'operator', 'support', 'viewer', 'demonstration',
  'masked_support', 'aggregate']);
const AUDIENCE_RANK = { viewer: 1, support: 2, operator: 3, admin: 4, owner: 5 };
export function canViewAudience({ role, audience }) {
  if (!AUDIENCE_VIEWS.includes(audience)) {
    return { ok: false, error: 'unknown_audience_view', audience };
  }
  if (isOwner(role)) return { ok: true, audience, via: 'owner_unfettered' };
  if (['demonstration', 'masked_support', 'aggregate'].includes(audience)) {
    return { ok: true, audience, via: 'audience' };
  }
  const allowed = (AUDIENCE_RANK[role] || 0) >= AUDIENCE_RANK[audience];
  return allowed ? { ok: true, audience, via: 'seniority' }
    : { ok: false, error: 'audience_view_denied', audience, role };
}
export const RESTRICTION_TOGGLES = Object.freeze([
  'identity_visibility', 'export', 'personal_record_opening',
  'role_scope', 'alert_routing', 'external_sharing',
]);

const arr = (v) => (Array.isArray(v) ? v : []);
const obj = (v) => (v && typeof v === 'object' && !Array.isArray(v) ? v : {});
const num = (v) => (typeof v === 'number' && Number.isFinite(v) ? v : null);
const count = (v) => (Array.isArray(v) ? v.length : null);
const text = (v, limit = 160) => (typeof v === 'string' && v.trim()
  ? v.trim().slice(0, limit) : null);
// Evidence that exists but cannot be trusted is unreadable, never
// missing. Only a truly absent file reads missing. A directory, a
// permission error, a parse error, a wrong top level shape, and a file
// over the size cap all read unreadable by name, so an operator never
// reads a broken artifact as a stage that simply has not run yet. The
// cap is checked by stat before parsing, so a huge file is never
// parsed whole. Honest records today sit well under the cap.
const MAX_RECORD_BYTES = 32 * 1024 * 1024;
const isRecordShape = (value) => Boolean(value)
  && typeof value === 'object' && !Array.isArray(value);
const readJsonState = (path) => {
  let stats;
  try {
    stats = statSync(path);
  } catch (error) {
    const missing = error?.code === 'ENOENT' || error?.code === 'ENOTDIR';
    return { value: null, unreadable: !missing, missing };
  }
  if (!stats.isFile() || stats.size > MAX_RECORD_BYTES) {
    return { value: null, unreadable: true, missing: false };
  }
  let raw;
  try {
    raw = readFileSync(path, 'utf8');
  } catch (error) {
    const missing = error?.code === 'ENOENT' || error?.code === 'ENOTDIR';
    return { value: null, unreadable: !missing, missing };
  }
  try {
    const value = JSON.parse(raw);
    return isRecordShape(value)
      ? { value, unreadable: false, missing: false }
      : { value: null, unreadable: true, missing: false };
  } catch {
    return { value: null, unreadable: true, missing: false };
  }
};
const readLines = (path, limit = 500) => {
  try {
    return readFileSync(path, 'utf8').trim().split('\n').filter(Boolean)
      .slice(-limit).map((line) => { try { return JSON.parse(line); } catch { return null; } })
      .filter(Boolean);
  } catch { return []; }
};
// Fresh means recent and not from the future. Evidence dated beyond
// a small clock skew is future evidence, never fresh, so a wrong clock
// or a planted timestamp can never earn passed or a last success time.
const FUTURE_SKEW_MS = 5 * 60000;
function fileMeta(path, now) {
  try {
    const mtimeMs = statSync(path).mtimeMs;
    const ageMs = now - mtimeMs;
    return { path, mtimeMs, ageMinutes: Math.round(ageMs / 60000),
      state: ageMs < -FUTURE_SKEW_MS ? 'future'
        : ageMs > 26 * 3600000 ? 'stale' : 'fresh' };
  } catch { return { path, mtimeMs: null, ageMinutes: null, state: 'missing' }; }
}
function wat(ms) {
  if (!Number.isFinite(ms)) return null;
  return new Intl.DateTimeFormat('en-GB', { timeZone: 'Africa/Lagos',
    year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit',
    minute: '2-digit', hour12: false }).format(new Date(ms)) + ' WAT';
}
function record(runDir, names, injectedValue, now) {
  if (injectedValue !== undefined) {
    return { value: injectedValue, source: 'injected record',
      freshness: { state: injectedValue ? 'fresh' : 'missing',
        ageMinutes: injectedValue ? 0 : null, mtimeMs: injectedValue ? now : null } };
  }
  // Every alternative is judged. A corrupt primary beside a valid
  // fallback still surfaces by name, so fallback evidence can never
  // mask broken evidence and earn a green stage over it.
  let chosen = null;
  const unreadableFiles = [];
  for (const name of [...new Set(names)]) {
    const path = join(runDir || '', name);
    const state = readJsonState(path);
    if (state.unreadable) unreadableFiles.push(name);
    if (!chosen && state.value !== null) {
      chosen = { value: state.value, source: name, freshness: fileMeta(path, now) };
    }
  }
  const unreadable = unreadableFiles[0] || null;
  if (chosen) {
    return unreadable
      ? { ...chosen, unreadable, unreadableFiles }
      : chosen;
  }
  if (unreadable) {
    return { value: null, source: unreadable, unreadable, unreadableFiles,
      freshness: fileMeta(join(runDir || '', unreadable), now) };
  }
  return { value: null, source: names[0], freshness: fileMeta(join(runDir || '', names[0]), now) };
}
// Alternate evidence choices pass unreadable names through. Whichever
// record a stage reads its value from, a corrupt sibling record still
// surfaces on that stage and still refuses passed.
function withUnreadable(chosen, ...others) {
  const unreadableFiles = [...new Set([chosen, ...others]
    .flatMap((rec) => rec?.unreadableFiles
      || (rec?.unreadable ? [rec.unreadable] : [])))];
  if (!unreadableFiles.length) return chosen;
  return { ...chosen, unreadable: unreadableFiles[0], unreadableFiles };
}
function stage(name, state, detail, rec, opts = {}) {
  const freshness = rec?.freshness || { state: 'missing', ageMinutes: null, mtimeMs: null };
  let finalState = state;
  const shownDetail = { ...detail };
  if (rec?.unreadable) {
    // Corrupt evidence is named and never earns passed or unknown,
    // even when a fallback record supplied the stage value.
    shownDetail.unreadable = rec.unreadable;
    if (rec.unreadableFiles?.length) {
      shownDetail.unreadableFiles = rec.unreadableFiles.slice(0, 20);
    }
    if (finalState === 'passed' || finalState === 'unknown') {
      finalState = 'failed';
    }
  }
  if (freshness.state === 'future' && finalState !== 'stale') {
    // Future evidence reads stale with the future state named. It is
    // not fresh proof, whatever the record claims.
    shownDetail.originalState = finalState;
    shownDetail.evidenceAgeMinutes = freshness.ageMinutes;
    shownDetail.futureEvidence = true;
    finalState = 'stale';
  }
  if (freshness.state === 'stale' && finalState !== 'stale') {
    // Old evidence reads stale whatever it once said, carrying the
    // original state and age, so a three day old failure never looks
    // like today's failure and an old pass never stays green.
    shownDetail.originalState = finalState;
    shownDetail.evidenceAgeMinutes = freshness.ageMinutes;
    finalState = 'stale';
  }
  if (finalState === 'passed' && freshness.state === 'missing') finalState = 'unknown';
  return {
    name, state: finalState, detail: shownDetail,
    source: rec?.source || 'no record joined',
    freshness: { state: freshness.state, ageMinutes: freshness.ageMinutes },
    lastSuccessAtWAT: state === 'passed' && freshness.state !== 'future'
      && (finalState === 'passed' || finalState === 'stale')
      ? wat(opts.lastSuccessMs ?? freshness.mtimeMs) : null,
    durationMs: num(opts.durationMs), errorCount: num(opts.errorCount) ?? 0,
    affectedFixtures: arr(opts.affectedFixtures).slice(0, 20).map(String),
    nextAction: opts.nextAction || (finalState === 'passed'
      ? 'No action. Keep watching freshness.'
      : 'Open the named source record and assign the repair owner.'),
    ...(opts.demonstration ? { demonstration: true } : {}),
  };
}
const confidenceSpread = (verdicts) => {
  const values = verdicts.map((v) => num(v?.confidence_pct ?? v?.confidence))
    .filter((v) => v !== null).sort((a, b) => a - b);
  if (!values.length) return null;
  return { min: values[0], median: values[Math.floor(values.length / 2)],
    max: values[values.length - 1], count: values.length };
};
const reasonCounts = (rows, keys) => {
  // A map, never a plain object keyed by record text, so a hostile
  // reason can never write onto shared object prototypes.
  const out = new Map();
  for (const row of rows) {
    const reason = keys.map((k) => text(row?.[k], 80)).find(Boolean);
    if (reason) out.set(reason, (out.get(reason) || 0) + 1);
  }
  return Object.fromEntries(out);
};

export function buildRunRecord({ runDir, date, runId = date, now = Date.now(),
  injected = {}, deliveryLedger = null, deliveryLedgerFreshness = null,
  deliveryLedgerUnreadable = null } = {}) {
  const verdictsRec = record(runDir, ['verdicts.json'], injected.verdicts, now);
  const coverageRec = record(runDir, ['coverage.json', 'coverage_v2.json'],
    injected.coverage, now);
  const manifestRec = record(runDir, ['coverage_manifest.json'],
    injected.coverageManifest, now);
  const enrichmentRec = record(runDir,
    ['enrichment_summary.json', 'enrichment_v2.json'], injected.enrichment, now);
  const restoredRec = record(runDir, ['restored_endpoint_coverage.json'],
    injected.restoredEndpointCoverage, now);
  const producerRec = record(runDir, ['producer_health.json'],
    injected.producerHealth, now);
  const arbiterRec = record(runDir, ['arbiter_record.json'], injected.arbiter, now);
  const slipsRec = record(runDir, ['slips.json', 'slips_arbiter.json'],
    injected.slipsDoc, now);
  const codesRec = record(runDir, ['codes.json'], injected.codes, now);
  const releaseRec = record(runDir, ['release_gate.json'], injected.releaseGate, now);
  const checklistRec = record(runDir, ['checklist.json'], injected.checklist, now);
  const bookingNames = [`booking_${runId}_journal.json`, `booking_${date}_journal.json`,
    'booking_journal.json', `booking_${runId}.json`, `booking_${date}.json`];
  const bookingRec = record(runDir, bookingNames,
    injected.booking ?? injected.bookingJournal, now);
  const scoringRec = record(runDir,
    ['scoring_artifact.json', 'scoring.json', 'scorecard.json'],
    injected.scoring, now);
  const withheldNames = [...new Set([`withheld_${date}.json`,
    `withheld_${runId}.json`])];
  let withheldRec = record(runDir, withheldNames, injected.withheld, now);
  if (!withheldRec.value && injected.withheld === undefined && runDir) {
    const unreadable = withheldNames.find((name) =>
      existsSync(join(runDir, name)));
    if (unreadable) {
      // A withheld record that exists but cannot be read is an open
      // incident, never a green board by absence.
      withheldRec = { value: { fixed: false, status: 'unreadable',
        failing_checks: [{ id: 'withheld_record_unreadable' }] },
      source: unreadable, unreadable,
      unreadableFiles: withheldRec.unreadableFiles || [unreadable],
      freshness: fileMeta(join(runDir, unreadable), now) };
    }
  }
  const verdicts = arr(verdictsRec.value?.verdicts);
  const selections = verdicts.filter((v) => v?.verdict === 'SELECTION');
  const noBets = verdicts.filter((v) => v?.verdict !== 'SELECTION');
  const coverage = obj(coverageRec.value);
  const manifest = obj(manifestRec.value);
  const enrichment = obj(enrichmentRec.value);
  const restored = obj(restoredRec.value);
  const producer = obj(producerRec.value);
  const arbiter = obj(arbiterRec.value);
  const arbiterSummary = obj(arbiter.summary);
  const slipsDoc = arr(slipsRec.value?.slips);
  const codedSlips = arr(codesRec.value?.slips);
  const release = obj(releaseRec.value);
  const checklist = obj(checklistRec.value);
  const summary = obj(checklist.summary);
  const booking = obj(bookingRec.value);
  const bookingSlips = Array.isArray(booking.slips) ? booking.slips
    : Object.entries(obj(booking.slips)).map(([name, value]) => ({ name, ...obj(value) }));
  const drops = arr(booking.drops ?? codesRec.value?.drops);
  const withheld = withheldRec.value;
  const withheldOpen = Boolean(withheld && withheld.fixed !== true
    && String(withheld.status || '').toLowerCase() !== 'fixed');

  const deadSources = arr(manifest.dead_sources ?? producer.dead_sources);
  const staleSources = arr(manifest.stale_sources);
  const sourceRows = arr(manifest.sources ?? producer.sources).map((s) => ({
    name: text(s?.name, 80), status: text(s?.status, 40),
    coveragePercent: num(s?.coverage_percent ?? s?.coveragePercent),
    fixturesCovered: num(s?.fixtures_covered ?? s?.fixturesCovered),
    error: text(s?.error, 120),
  }));
  const enrichmentSteps = arr(enrichment.steps);
  const failedSteps = enrichmentSteps.filter((s) =>
    /fail|error|missing/i.test(String(s?.status || '')));
  const endpointRows = arr(restored.consumption_ledger).map((row) => ({
    family: text(row?.family, 80), present: row?.present ?? null,
    eligible: num(row?.eligible), consumed: row?.consumed ?? null,
    honestGap: text(row?.honest_gap, 120),
  }));
  const finalPicks = arr(arbiter.final_picks);
  const enginePicks = arr(arbiter.engine_picks);
  const chosenEngines = finalPicks.map((p) =>
    String(p?.chosen_engine || p?.source || '').toLowerCase());
  const boundaryViolations = chosenEngines.filter((engine) =>
    engine && !['goat', 'oracle'].includes(engine)).length
    + (num(arbiterSummary.reject_both) || 0);
  const boundaryProof = !arbiterRec.value ? 'unknown'
    : boundaryViolations ? 'failed' : 'passed';
  const categoryHealth = (slipsDoc.length ? slipsDoc : codedSlips).map((s) => {
    const legs = Array.isArray(s?.legs) ? s.legs.length : num(s?.legs);
    const coded = codedSlips.find((c) =>
      (c?.name || c?.category || c?.display_name) === (s?.name || s?.category));
    return { name: text(s?.name || s?.category || s?.display_name, 80) || 'unnamed',
      legs, booked: Boolean(coded?.code || s?.code),
      combinedOdds: num(s?.combined_odds ?? s?.achieved_odds ?? coded?.achieved_odds),
      emptyReason: text(s?.empty_reason, 180),
      thin: legs !== null && legs > 0 && legs < 3,
      labelledLottery: /lottery/i.test(String(s?.name || s?.category || '')) };
  });
  const releaseChecks = Object.entries(obj(release.checks)).map(([name, value]) => ({
    name, passed: typeof value === 'boolean' ? value : value?.passed ?? null,
  }));
  const rawLedger = injected.deliveryLedger ?? deliveryLedger;
  const ledgerShapeBad = rawLedger !== null && rawLedger !== undefined
    && !isRecordShape(rawLedger);
  const ledger = ledgerShapeBad ? null : rawLedger;
  const ledgerUnreadable = deliveryLedgerUnreadable
    || (ledgerShapeBad ? 'delivery_ledger.json' : null);
  const entries = Object.values(obj(ledger?.entries))
    .filter((e) => e?.run_date === date);
  const notices = arr(ledger?.notices)
    .filter((e) => e?.run_date === date);
  // Channels collect in a map keyed by bounded ledger text. A hostile
  // kind such as __proto__ or constructor is a plain channel row, never
  // a write onto shared objects, and no kind echoes without bound.
  const channelRows = new Map();
  for (const entry of entries) {
    const kind = String(entry?.channel_kind || entry?.channel || 'unknown')
      .split(':')[0].trim().toLowerCase().slice(0, 80) || 'unknown';
    if (!channelRows.has(kind)) {
      channelRows.set(kind,
        { sent: 0, failed: 0, notSent: 0, superseded: 0, attempts: 0 });
    }
    const row = channelRows.get(kind);
    row.attempts += num(entry?.attempt_number) || 1;
    if (entry?.status === 'SENT') row.sent += 1;
    else if (/FAIL/.test(String(entry?.status || ''))) row.failed += 1;
    else if (entry?.status === 'SUPERSEDED') row.superseded += 1;
    else row.notSent += 1;
  }
  const shownChannelRows = [...channelRows.entries()]
    .sort(([a], [b]) => (a === 'dashboard' ? -1 : b === 'dashboard' ? 1
      : a === 'email' ? -1 : b === 'email' ? 1 : a.localeCompare(b)))
    .slice(0, 50);
  const channels = Object.fromEntries(shownChannelRows);
  const deliveryFailures = [...channelRows.values()]
    .reduce((sum, c) => sum + c.failed, 0);
  // Every expected channel must show a sent entry or an explicit
  // superseded replacement. One sent channel beside an intended one
  // is partial delivery, never a green stage. The shown list is capped
  // and the total count rides beside it.
  const allMissingChannels = [...channelRows.entries()]
    .filter(([, c]) => !c.sent && !c.superseded)
    .map(([kind]) => kind).sort();
  const missingChannels = allMissingChannels.slice(0, 20);
  const scoring = obj(scoringRec.value);
  const accuracy = scoringRec.value ? {
    hitRate: num(scoring.hit_rate ?? scoring.hitRate),
    claimedConfidence: num(scoring.claimed_confidence ?? scoring.claimedConfidence),
    closingLineValue: num(scoring.closing_line_value ?? scoring.closingLineValue),
    calibration: scoring.calibration ?? null,
    flatReturn: num(scoring.flat_return ?? scoring.flatReturn),
    brier: num(scoring.brier), logLoss: num(scoring.log_loss ?? scoring.logLoss),
    decidedLegs: num(scoring.decided_legs ?? scoring.decidedLegs ?? scoring.settled),
    separateBoards: num(scoring.separate_boards ?? scoring.separateBoards)
      ?? count(scoring.sample_dates),
    uncertainty: scoring.uncertainty ?? null,
    coverage: scoring.closing_coverage ?? scoring.coverage ?? null,
    byEngine: scoring.by_engine ?? null,
    byMarketFamily: scoring.by_market_family ?? null,
    byOddsBand: scoring.by_odds_band ?? null,
  } : null;

  const stages = [
    stage('acquisition', verdicts.length ? 'passed' : 'unknown', {
      fixtures: verdicts.length || num(coverage.listed_fixtures),
      selections: verdicts.length ? selections.length : null,
      noBets: verdicts.length ? noBets.length : null,
      listedFixtures: num(coverage.listed_fixtures),
      oddsPresentShare: num(coverage.odds_present_share),
      droppedByReason: coverage.dropped_records_by_reason ?? null,
    }, withUnreadable(verdictsRec, coverageRec), { errorCount: withheldOpen ? 1 : 0,
      nextAction: verdicts.length ? 'No action. Keep watching freshness.'
        : 'Check SportyBet Nigeria acquisition and the verdicts record.' }),
    stage('identity_matching', !manifestRec.value && !producerRec.value ? 'unknown'
      : deadSources.length ? 'failed' : staleSources.length ? 'stale' : 'passed', {
      fixturesTotal: num(manifest.fixtures_total ?? producer.fixtures_total),
      deadSources: deadSources.map(String).slice(0, 20),
      staleSources: staleSources.map(String).slice(0, 20),
      sources: sourceRows,
    }, withUnreadable(manifestRec.value ? manifestRec : producerRec,
      manifestRec, producerRec),
    { errorCount: deadSources.length,
      nextAction: deadSources.length
        ? 'Repair or replace each dead source and rerun identity matching.'
        : 'No action. Keep watching source freshness.' }),
    stage('enrichment', !enrichmentRec.value && !restoredRec.value ? 'unknown'
      : failedSteps.length || enrichment.partial ? 'failed' : 'passed', {
      partial: enrichment.partial ?? null,
      missingSteps: arr(enrichment.missing_steps).map(String),
      steps: enrichmentSteps.map((s) => ({ name: text(s?.name, 80),
        status: text(s?.status, 40), durationMs: num(s?.duration_ms) })),
      endpointFamilies: endpointRows,
      consumptionKeys: injected.consumptionLedger
        ? Object.keys(obj(injected.consumptionLedger)).length : null,
      xgShare: num(coverage.xg_share), weatherShare: num(coverage.weather_share),
      statsPresentShare: num(coverage.stats_present_share),
    }, withUnreadable(enrichmentRec.value ? enrichmentRec : restoredRec,
      enrichmentRec, restoredRec, coverageRec), {
      durationMs: enrichmentSteps.reduce((sum, s) => sum + (num(s?.duration_ms) || 0), 0) || null,
      errorCount: failedSteps.length + arr(enrichment.missing_steps).length,
      nextAction: failedSteps.length || enrichment.partial
        ? 'Name each missing data family and affected fixture before the next board.'
        : 'No action. Keep watching coverage and consumption.' }),
    stage('goat', verdicts.length ? 'passed' : 'unknown', {
      analysed: verdicts.length || null, selections: selections.length || null,
      noBets: noBets.length || null, confidenceSpread: confidenceSpread(verdicts),
      noBetReasons: reasonCounts(noBets, ['reason_code', 'reason', 'watchlist_reason']),
      marketFamilies: [...new Set(verdicts.map((v) =>
        text(v?.market_family || v?.taxonomy, 60)).filter(Boolean))].slice(0, 30),
    }, verdictsRec, { errorCount: num(summary.FAIL) || 0 }),
    stage('oracle', !arbiterRec.value || !Object.keys(arbiterSummary).length ? 'unknown'
      : (num(arbiterSummary.producer_faults) || 0) ? 'failed' : 'passed', {
      exactlyAsImported: true,
      enginePicks: enginePicks.filter((p) =>
        String(p?.source || '').toLowerCase() === 'oracle').length || null,
      chosen: num(arbiterSummary.chosen_oracle),
      producerFaults: num(arbiterSummary.producer_faults),
      note: 'Oracle output and joining plumbing are measured. Oracle code is not changed here.',
    }, arbiterRec, { errorCount: num(arbiterSummary.producer_faults) || 0 }),
    stage('arbiter', !arbiterRec.value || !(num(arbiterSummary.chosen) || finalPicks.length) ? 'unknown'
      : boundaryProof === 'failed' || (num(arbiterSummary.factcheck_failed) || 0)
        ? 'failed' : 'passed', {
      fixtures: num(arbiterSummary.fixtures), chosen: num(arbiterSummary.chosen),
      chosenGoat: num(arbiterSummary.chosen_goat),
      chosenOracle: num(arbiterSummary.chosen_oracle),
      agreements: num(arbiterSummary.agreements),
      disagreements: num(arbiterSummary.disagreements),
      factChecksNeeded: num(arbiterSummary.factcheck_needed),
      factChecksRan: num(arbiterSummary.factcheck_ran),
      factCheckFailures: num(arbiterSummary.factcheck_failed),
      rejectBoth: num(arbiterSummary.reject_both),
      boundaryProof,
      boundaryRule: 'Arbiter fact checks and chooses the GOAT pick or the Oracle pick. It does not invent, swap or reject both.',
      cardsJoined: arr(arbiter.fixtures).filter((f) => f?.goat_card && f?.oracle_card).length || null,
    }, arbiterRec, { errorCount: boundaryViolations
      + (num(arbiterSummary.factcheck_failed) || 0),
    nextAction: boundaryProof === 'failed'
      ? 'Withhold the board and inspect every Arbiter final against both engine cards.'
      : 'No action. Keep proving the choice boundary on every board.' }),
    stage('slips', !categoryHealth.length ? 'unknown'
      : categoryHealth.some((s) => s.legs) ? 'passed' : 'failed', {
      categories: categoryHealth.length || null,
      booked: categoryHealth.filter((s) => s.booked).length,
      empty: categoryHealth.filter((s) => !s.legs).length,
      thin: categoryHealth.filter((s) => s.thin).length,
      categoryHealth,
      note: 'Category health only. Codes and picks are not shown.',
    }, withUnreadable(slipsRec.value ? slipsRec : codesRec,
      slipsRec, codesRec),
    { errorCount: categoryHealth.filter((s) => !s.legs && !s.emptyReason).length }),
    stage('release_gate', !releaseRec.value && !Object.keys(summary).length ? 'unknown'
      : release.passed === false || release.withheld || checklist.final_gate?.blocked
        || (num(summary.FAIL) || 0) ? 'failed' : 'passed', {
      passed: release.passed ?? null, withheld: release.withheld ?? withheldOpen,
      checks: releaseChecks,
      checklist: checklistRec.value ? { pass: num(summary.PASS),
        fail: num(summary.FAIL), warn: num(summary.WARN),
        pending: num(summary.PENDING) } : null,
      withheldOpen,
      failingChecks: arr(withheld?.failing_checks)
        .map((c) => text(c?.id || c?.title || c, 100)).filter(Boolean),
    }, withUnreadable(releaseRec.value ? releaseRec : checklistRec,
      releaseRec, checklistRec, withheldRec), {
      errorCount: (num(summary.FAIL) || 0) + (withheldOpen ? 1 : 0),
      nextAction: release.passed === false || withheldOpen
        ? 'Keep the board withheld, fix the named gate at cause, then rerun without double booking.'
        : 'No action. Keep the gate evidence with the board record.' }),
    stage('booking', !bookingRec.value ? 'unknown'
      : bookingSlips.some((s) => s?.error)
        || !bookingSlips.some((s) => s?.code || s?.booked) ? 'failed' : 'passed', {
      attempts: bookingSlips.length || null,
      booked: bookingSlips.filter((s) => s?.code || s?.booked).length,
      failures: bookingSlips.filter((s) => s?.error).length,
      reloadVerified: bookingSlips.filter((s) => s?.verified === true).length,
      droppedLegs: drops.length,
      dropReasons: reasonCounts(drops, ['reason']),
      identityRule: 'Market name, specifier and outcome. Numeric identifiers alone never prove a leg.',
      oddsDrift: booking.bind_audit?.max_drift ?? booking.odds_drift ?? null,
    }, withUnreadable(bookingRec, codesRec), { errorCount: drops.length
      + bookingSlips.filter((s) => s?.error).length,
    affectedFixtures: drops.map((d) => d?.match).filter(Boolean),
    nextAction: drops.length
      ? 'Review every dropped leg by name and prove reload identity before delivery.'
      : 'No action. Keep reload verification on every code.' }),
    stage('delivery', ledgerUnreadable ? 'failed'
      : !ledger ? 'unknown'
        : deliveryFailures || allMissingChannels.length ? 'failed'
          : entries.some((e) => e?.status === 'SENT'
            || e?.status === 'SUPERSEDED') ? 'passed' : 'unknown', {
      channels, receipts: entries.filter((e) => e?.status === 'SENT').length,
      failures: deliveryFailures, missingChannels,
      missingChannelCount: allMissingChannels.length,
      channelCount: channelRows.size,
      withheldNotices: notices.filter((n) => /withheld/i.test(
        String(n?.kind || n?.artifact || ''))).length,
      duplicatePrevention: 'Ledger status and attempt count join here. Codes and chat identifiers are stripped.',
      dashboardReceipts: channels.dashboard ?? 'unknown',
      emailReceipts: channels.email ?? 'unknown',
    }, { source: ledger || ledgerUnreadable
        ? 'delivery ledger' : 'delivery ledger not joined',
      unreadable: ledgerUnreadable || undefined,
      freshness: deliveryLedgerFreshness || { state: ledger ? 'fresh' : 'missing', ageMinutes: null, mtimeMs: injected.deliveryLedger ? now : null } },
    { errorCount: deliveryFailures + allMissingChannels.length,
      nextAction: ledgerUnreadable
        ? 'The delivery ledger file cannot be read. Repair it by name before trusting delivery proof.'
        : allMissingChannels.length
          ? `Delivery is partial. Missing channel${allMissingChannels.length === 1 ? '' : 's'}: ${missingChannels.slice(0, 5).join(', ').slice(0, 160)}${allMissingChannels.length > 5 ? ` and ${allMissingChannels.length - 5} more` : ''}. Send only through the delivery ledger so a sent board is never duplicated.`
          : deliveryFailures
            ? 'Retry only through the delivery ledger so a sent board is never duplicated.'
            : ledger ? 'No action. Keep receipts by channel.'
              : 'Join the delivery ledger. A job spec is not a receipt.' }),
    stage('scoring', scoringRec.value && (num(scoring.decided_legs ?? scoring.decidedLegs ?? scoring.settled) || num(scoring.hit_rate ?? scoring.hitRate) !== null) ? 'passed' : 'unknown', {
      accuracy,
      note: scoringRec.value
        ? 'Accuracy shows sample size, separate boards, uncertainty and coverage beside quality.'
        : 'No settled scoring record is joined for this run yet. Inputs are not proof.',
    }, scoringRec, { nextAction: scoringRec.value
      ? 'Review calibration and closing line value with sample size beside them.'
      : 'Join the settled scoring artifact after results settle.' }),
  ];
  return {
    date, runId, stages,
    checklist: checklistRec.value ? { pass: num(summary.PASS),
      fail: num(summary.FAIL), warn: num(summary.WARN),
      pending: num(summary.PENDING) } : null,
    withheld: withheld ? { open: withheldOpen, runId,
      source: withheldRec.source,
      mtimeMs: withheldRec.freshness?.mtimeMs ?? null,
      causes: arr(withheld.failing_checks)
        .map((c) => text(c?.id || c?.title || c, 120)).filter(Boolean).slice(0, 8),
      fixAttempts: count(withheld.fix_attempts),
      supersededBy: text(withheld.superseded_by, 80) } : null,
    incidents: withheldOpen ? [{ id: `withheld-${runId}`,
      title: `Withheld board for ${date}`, state: 'open',
      owner: 'board repair owner', nextAction: stages[7].nextAction }] : [],
    identityHiddenByDefault: true,
  };
}

export function suppressSmallGroups(groups = {}, threshold = 5) {
  return Object.fromEntries(Object.entries(obj(groups)).map(([name, value]) => {
    const n = num(value);
    return [name, n !== null && n > 0 && n < threshold
      ? { count: null, suppressed: true }
      : { count: n, suppressed: false }];
  }));
}

function discoverRuns(dailyRunsDir) {
  return discoverDatedRuns(dailyRunsDir, 14);
}
function backupSummary(path, injected) {
  if (injected) return injected;
  const rows = path ? readLines(path, 200) : [];
  const latest = rows.at(-1) || null;
  return latest ? { state: 'recorded', records: rows.length,
    lastBackupAt: latest.uploaded_at || latest.created_at || latest.at || null,
    size: num(latest.size),
    restoreDrillAt: latest.restore_drill_at || null,
    note: 'Backup manifest joined. Restore proof still needs its own drill record.' }
    : { state: 'unknown', lastBackupAt: null, restoreDrillAt: null,
      note: 'Backup record not joined yet, shown as unknown rather than green.' };
}

// Business aggregates only. Identity never leaves this summary, and a
// metric with no joined record stays null so the page reads unknown
// instead of inventing revenue, conversion or churn.
export function summarizeBusiness({ users = null, payments = null,
  entitlements = null, costPerPaidUser = null } = {}) {
  if (!Array.isArray(users) && !Array.isArray(payments)) {
    return { state: 'unknown', revenueByCurrency: null, paidUsers: null,
      totalUsers: null, conversionPercent: null, churnedUsers: null,
      churnPercent: null, creditsByCurrency: null,
      refundsByCurrency: null, costPerPaidUser: null,
      note: 'Business records are not joined yet, so revenue, conversion, '
        + 'churn, credits, refunds and cost per paid user read unknown.' };
  }
  const userRows = arr(users);
  const paymentRows = arr(payments);
  const settled = ['paid', 'success', 'successful'];
  const sumByCurrency = (rows) => {
    const out = {};
    for (const row of rows) {
      const amount = num(row?.amount);
      if (amount === null) continue;
      const currency = text(row?.currency, 8) || 'NGN';
      out[currency] = Math.round(((out[currency] || 0) + amount) * 100) / 100;
    }
    return out;
  };
  const paidUserIds = new Set(paymentRows
    .filter((p) => settled.includes(String(p?.status || '').toLowerCase()))
    .map((p) => p?.userId).filter(Boolean));
  const paidByTier = userRows.filter((u) =>
    u?.tier && u.tier !== 'free-trial').length;
  const paidUsers = paidUserIds.size || paidByTier;
  const churnedUsers = userRows.filter((u) =>
    ['cancelled', 'canceled', 'churned'].includes(
      String(u?.status || '').toLowerCase())).length;
  const endedEntitlements = arr(entitlements).filter((e) =>
    ['revoked', 'expired'].includes(
      String(e?.status || '').toLowerCase())).length;
  const percent = (part, whole) => whole > 0
    ? Math.round((part / whole) * 1000) / 10 : null;
  return {
    state: 'joined',
    revenueByCurrency: sumByCurrency(paymentRows.filter((p) =>
      settled.includes(String(p?.status || '').toLowerCase()))),
    paidUsers, totalUsers: userRows.length,
    conversionPercent: percent(paidUsers, userRows.length),
    churnedUsers, endedEntitlements,
    churnPercent: percent(churnedUsers, userRows.length),
    creditsByCurrency: sumByCurrency(paymentRows.filter((p) =>
      /credit/i.test(String(p?.status || '')))),
    refundsByCurrency: sumByCurrency(paymentRows.filter((p) =>
      /refund/i.test(String(p?.status || '')))),
    costPerPaidUser: costPerPaidUser && Object.keys(costPerPaidUser).length
      ? costPerPaidUser : null,
    note: 'Aggregate counts and sums only. Identity stays hidden, and '
      + 'cost per paid user reads unknown until a cost feed joins.',
  };
}

export function buildOperations({ dailyRunsDir, now = Date.now(), injected = {},
  deliveryLedgerPath = null, backupManifestPath = null } = {}) {
  const ledgerPath = deliveryLedgerPath || join(homedir(), 'workspace', 'goals',
    'daily-oracle-report-pipeline', 'hidden_files', 'delivery_ledger.json');
  const ledgerState = injected.deliveryLedger !== undefined && injected.deliveryLedger !== null
    ? (isRecordShape(injected.deliveryLedger)
      ? { value: injected.deliveryLedger, unreadable: false }
      : { value: null, unreadable: true })
    : readJsonState(ledgerPath);
  const deliveryLedger = ledgerState.value;
  // Present means a readable directory only. A missing path, a file
  // path and an unreadable directory each name their state, so a blank
  // operations screen can never be read as no pipeline activity. The
  // bounded path returns only here, in a named failure state, never
  // when present and never in board history notes.
  const runsDirState = runsDirectoryState(dailyRunsDir);
  const runsDir = runsDirState === 'present'
    ? { state: 'present' }
    : { state: runsDirState,
      path: typeof dailyRunsDir === 'string'
        ? dailyRunsDir.slice(0, 512) : null,
      note: runsDirState === 'runs_dir_missing'
        ? 'The configured daily run directory does not exist, so no runs can be shown. Check GOAT_DAILY_RUNS_DIR against the pipeline run folder.'
        : 'The configured daily run directory cannot be read as a directory, so no runs can be shown. Check GOAT_DAILY_RUNS_DIR against the pipeline run folder.' };
  const runs = (runsDirState === 'present' ? discoverRuns(dailyRunsDir) : [])
    .map(({ runId, date }) => buildRunRecord({
    runDir: join(dailyRunsDir || '', runId), date, runId, now,
    injected: injected.runs?.[runId] || injected.runs?.[date] || {},
    deliveryLedger,
    deliveryLedgerFreshness: injected.deliveryLedger ? null : fileMeta(ledgerPath, now),
    deliveryLedgerUnreadable: ledgerState.unreadable
      ? 'delivery_ledger.json' : null,
  }));
  const modelReceipts = arr(injected.modelReceipts);
  const byModel = {};
  const byFeature = {};
  for (const r of modelReceipts) {
    const key = String(r?.model || 'unknown');
    byModel[key] ||= { calls: 0, tokens: 0, fallbacks: 0, errors: 0,
      latencyMsTotal: 0, fallbackReasons: {} };
    byModel[key].calls += 1;
    byModel[key].tokens += num(r?.tokens) || 0;
    byModel[key].latencyMsTotal += num(r?.latencyMs) || 0;
    if (r?.fallback) {
      byModel[key].fallbacks += 1;
      const reason = text(r?.fallbackReason, 80) || 'not recorded';
      byModel[key].fallbackReasons[reason] =
        (byModel[key].fallbackReasons[reason] || 0) + 1;
    }
    if (r?.error) byModel[key].errors += 1;
    const feature = String(r?.feature || r?.task || 'unknown');
    byFeature[feature] = (byFeature[feature] || 0) + (num(r?.tokens) || 0);
  }
  for (const value of Object.values(byModel)) {
    value.averageLatencyMs = value.calls
      ? Math.round(value.latencyMsTotal / value.calls) : null;
    delete value.latencyMsTotal;
  }
  const tokenPass = injected.tokenPass || null;
  const queues = arr(injected.queues);
  const incidents = runs.flatMap((run) => run.incidents || []);
  const accuracyOf = (run) =>
    run.stages.find((s) => s.name === 'scoring')?.detail?.accuracy || null;
  const accuracyTrend = [...runs].reverse().map((run) => {
    const accuracy = accuracyOf(run);
    return { date: run.date, runId: run.runId,
      hitRate: accuracy?.hitRate ?? null,
      claimedConfidence: accuracy?.claimedConfidence ?? null,
      closingLineValue: accuracy?.closingLineValue ?? null,
      flatReturn: accuracy?.flatReturn ?? null,
      brier: accuracy?.brier ?? null, logLoss: accuracy?.logLoss ?? null,
      decidedLegs: accuracy?.decidedLegs ?? null,
      separateBoards: accuracy?.separateBoards ?? null,
      coverage: accuracy?.coverage ?? null };
  });
  const latestAccuracy = runs.map(accuracyOf).find(Boolean) || null;
  const receiptRows = modelReceipts.slice(-50).map((r) => ({
    at: text(r?.at || r?.timestamp, 40),
    model: text(r?.model, 80) || 'unknown',
    feature: text(r?.feature || r?.task, 80) || 'unknown',
    tokens: num(r?.tokens), latencyMs: num(r?.latencyMs),
    fallback: Boolean(r?.fallback),
    fallbackReason: text(r?.fallbackReason, 80),
    pinned: Boolean(r?.pin?.active || r?.pinned),
    pinModel: text(r?.pin?.model, 80),
    error: text(r?.error, 80),
  }));
  const pinUsage = { pinnedCalls: receiptRows.filter((r) => r.pinned).length,
    totalCalls: modelReceipts.length,
    note: modelReceipts.length
      ? 'Pinned calls are counted from joined model receipts.'
      : 'No model receipts joined yet, so pin usage reads unknown.' };
  return {
    runs,
    runsDir,
    wall: {
      openIncidents: incidents.length,
      queueAgeMinutes: queues.reduce((max, q) =>
        Math.max(max, num(q?.ageMinutes) || 0), 0) || null,
      deliveryProof: runs[0]?.stages.find((s) => s.name === 'delivery')?.detail || null,
      subscriberIdentity: 'absent',
    },
    internal: {
      failureLoop: injected.failureLoop || { state: 'unknown', open: null,
        rootCauses: [], recurrence: null, permanentTests: null,
        note: 'Failure loop record not joined yet, shown as unknown rather than green.' },
      modelRouting: { byModel, byFeature, receipts: modelReceipts.length,
        receiptRows, pinUsage,
        state: modelReceipts.length ? 'joined' : 'unknown',
        note: modelReceipts.length ? 'Model receipts joined.'
          : 'No model receipts joined yet, shown as unknown rather than green.' },
      accuracyTrend,
      calibrationSplits: latestAccuracy ? {
        calibration: latestAccuracy.calibration ?? null,
        byMarketFamily: latestAccuracy.byMarketFamily ?? null,
        byOddsBand: latestAccuracy.byOddsBand ?? null,
        uncertainty: latestAccuracy.uncertainty ?? null,
        decidedLegs: latestAccuracy.decidedLegs ?? null,
        separateBoards: latestAccuracy.separateBoards ?? null,
      } : { calibration: null, byMarketFamily: null, byOddsBand: null,
        uncertainty: null, decidedLegs: null, separateBoards: null,
        note: 'No settled scoring record joined yet. Splits read unknown.' },
      engineComparison: latestAccuracy?.byEngine
        ? { state: 'joined', byEngine: latestAccuracy.byEngine }
        : { state: 'unknown', byEngine: null,
          note: 'No per-engine settled split joined yet. Engine comparison '
            + 'reads unknown rather than ranking engines on inputs.' },
      businessMetrics: injected.businessMetrics || summarizeBusiness({}),
      tokenPass: tokenPass ? { ...tokenPass,
        burnRatePerHour: num(tokenPass.burnRatePerHour) }
        : { state: 'not_purchased', monthlyAllowance: null, windowCapPercent: 20,
          remaining: null, burnRatePerHour: null, cappedFallbacks: null,
          budgetByFeature: byFeature,
          note: 'Token Pass is not purchased. Allowance and burn rate are unknown, never live facts.' },
      queues,
      backups: backupSummary(backupManifestPath || join(homedir(), 'workspace',
        'goals', 'daily-oracle-report-pipeline', 'hidden_files',
        'r2_backup_manifest.jsonl'), injected.backups),
      scheduledJobs: arr(injected.scheduledJobs),
      securityEvents: arr(injected.securityEvents),
      paymentsOps: injected.paymentsOps || { state: 'unknown',
        webhookReceived: null, webhookRejected: null, badSignatures: null,
        pendingAgeMinutes: null, refunds: null, disputes: null },
      business: injected.business ? { ...injected.business,
        subscribers: suppressSmallGroups({ subscribers: injected.business.subscribers }).subscribers,
        entitlements: suppressSmallGroups({ entitlements: injected.business.entitlements }).entitlements,
        note: 'Aggregate counts only. Groups below five are suppressed and identity stays hidden.' }
        : { state: 'unknown',
          note: 'Business aggregates join from account and payment records. Identity stays hidden.' },
      accountsAggregate: injected.accountsAggregate
        ? { identityHidden: true,
          groups: suppressSmallGroups(injected.accountsAggregate.groups || {}) }
        : { identityHidden: true, groups: {},
          note: 'Account aggregate not joined yet. Small groups are suppressed when joined.' },
    },
    external: {
      publicSurface: injected.publicSurface || { state: 'unknown' },
      bookmakerRoutes: arr(injected.bookmakerRoutes),
      vendorHealth: arr(injected.vendorHealth),
      deliveryChannels: arr(injected.deliveryChannels),
      paymentWebhooks: injected.paymentWebhooks || { state: 'unknown' },
      hosting: injected.hosting || { state: 'unknown',
        note: 'Production home is not bought or proven yet.' },
      domainCertificate: injected.domainCertificate || { state: 'unknown' },
      analytics: injected.analytics || {
        umami: { state: 'unknown' }, clarity: { state: 'unknown' },
        note: 'Umami and Clarity read unknown unless joined. '
          + 'No visit, recording or heatmap number is invented here.' },
    },
    privacy: {
      identityHiddenByDefault: true,
      liveSubscriberMap: false, subscriberLocation: false,
      namedBrowsingList: false, peopleSearch: false,
      smallGroupSuppressionThreshold: 5,
    },
    identityHiddenByDefault: true,
    demonstration: false,
  };
}

export function demoOperations(now = Date.now()) {
  const run = buildRunRecord({ runDir: null, date: '2099-01-01',
    runId: 'demonstration', now, injected: {
      verdicts: { verdicts: [{ verdict: 'SELECTION', confidence_pct: 70 }] },
      coverage: { listed_fixtures: 1, odds_present_share: 1 },
      coverageManifest: { fixtures_total: 1, dead_sources: [],
        stale_sources: [], sources: [] },
      enrichment: { partial: false, missing_steps: [], steps: [] },
      arbiter: { summary: { fixtures: 1, chosen: 1, chosen_goat: 1,
        producer_faults: 0, reject_both: 0, factcheck_failed: 0 },
      final_picks: [{ chosen_engine: 'goat' }], engine_picks: [] },
      slipsDoc: { slips: [{ name: 'Demonstration slip', legs: [{}],
        combined_odds: 2 }] },
      releaseGate: { passed: true, withheld: false, checks: {} },
      checklist: { summary: { PASS: 1, FAIL: 0, WARN: 0, PENDING: 0 } },
      booking: { slips: {}, drops: [] },
      deliveryLedger: { entries: {}, notices: [] },
      scoring: { hit_rate: 0.5, claimed_confidence: 0.5, decided_legs: 10,
        separate_boards: 2, uncertainty: 'demonstration only' },
    } });
  run.stages = run.stages.map((s) => ({ ...s, demonstration: true }));
  return { runs: [run], wall: { openIncidents: 0, queueAgeMinutes: null,
    deliveryProof: 'demonstration data', subscriberIdentity: 'absent',
    demonstration: true },
  internal: { demonstration: true,
    tokenPass: { state: 'demonstration', monthlyAllowance: 100, remaining: 80,
      burnRatePerHour: 2 },
    note: 'Demonstration data on every panel. Every value is invented.' },
  external: { demonstration: true, publicSurface: { state: 'demonstration' } },
  privacy: { identityHiddenByDefault: true, demonstration: true },
  restrictions: Object.fromEntries(Object.entries(defaultRestrictions())
    .map(([name, value]) => [name, { ...value, demonstration: true }])),
  purposes: PURPOSES,
  identityHiddenByDefault: true, demonstration: true,
  note: 'Demonstration mode. Every value here is invented and marked.' };
}

export function defaultRestrictions() {
  return Object.fromEntries(RESTRICTION_TOGGLES.map((name) => [name, {
    name, enabled: ['alert_routing', 'personal_record_opening', 'role_scope'].includes(name), changedBy: 'system default',
    changedAt: null, reason: 'Safe default.', expiresAt: null,
    roles: ['owner', 'admin'],
  }]));
}
const WIDENING_TOGGLES = new Set(['identity_visibility', 'export',
  'personal_record_opening', 'external_sharing']);
export function applyRestrictionToggle(state, { name, enabled, actor,
  actorRole = null, reason, expiresAt, assignedRoles = null,
  secondApprover = null, now = Date.now() }) {
  if (!RESTRICTION_TOGGLES.includes(name)) return { ok: false, error: 'unknown_toggle' };
  const owner = isOwner(actorRole);
  if (assignedRoles !== null && !owner) {
    return { ok: false, error: 'owner_assignment_only' };
  }
  if (!owner && !reason) return { ok: false, error: 'reason_required' };
  if (!owner && enabled && WIDENING_TOGGLES.has(name)
    && (!secondApprover || secondApprover === actor)) {
    return { ok: false, error: 'second_approver_required' };
  }
  const expiry = expiresAt ? Date.parse(expiresAt)
    : owner ? null : now + 24 * 3600000;
  if (expiry !== null && (!Number.isFinite(expiry) || expiry <= now)) {
    return { ok: false, error: 'expiry_must_be_future' };
  }
  const roles = assignedRoles !== null
    ? [...new Set(['owner', ...assignedRoles.map(String)])]
    : (state?.[name]?.roles || ['owner', 'admin']);
  const next = { ...state, [name]: { name, enabled: Boolean(enabled),
    changedBy: actor, changedAt: new Date(now).toISOString(),
    reason: reason || 'Owner assignment recorded for audit.',
    secondApprover: owner ? null : secondApprover,
    expiresAt: expiry === null ? null : new Date(expiry).toISOString(), roles } };
  return { ok: true, state: next };
}
export function effectiveRestrictions(state, now = Date.now()) {
  const defaults = defaultRestrictions();
  return Object.fromEntries(RESTRICTION_TOGGLES.map((name) => {
    const item = state?.[name];
    const expired = item?.expiresAt && Date.parse(item.expiresAt) <= now;
    return [name, expired || !item ? defaults[name] : item];
  }));
}
export function openPersonalRecord({ purpose, caseReference, restrictions,
  actorRole = null, audience = null, now = Date.now() }) {
  if (isOwner(actorRole)) {
    return { ok: true, purpose: purpose || null,
      caseReference: caseReference || null, masked: false,
      identityVisible: true, audience: audience || 'owner',
      via: 'owner_unfettered', auditBeforeFields: true };
  }
  if (audience) {
    const view = canViewAudience({ role: actorRole, audience });
    if (!view.ok) return view;
  }
  const effective = effectiveRestrictions(restrictions, now);
  if (!effective.personal_record_opening.enabled) {
    return { ok: false, error: 'personal_record_opening_disabled' };
  }
  if (!effective.role_scope.enabled) {
    return { ok: false, error: 'role_scope_disabled' };
  }
  if (!PURPOSES.includes(purpose)) return { ok: false, error: 'purpose_not_permitted' };
  if (!caseReference) return { ok: false, error: 'case_reference_required' };
  return { ok: true, purpose, caseReference, masked: true,
    identityVisible: effective.identity_visibility.enabled,
    auditBeforeFields: true };
}
export function requestExport({ purpose, caseReference, secondApprover, actor,
  actorRole = null, restrictions, recipient = null, expiresAt = null,
  retention = null, now = Date.now() }) {
  if (isOwner(actorRole)) {
    return { ok: true, purpose: purpose || null,
      caseReference: caseReference || null,
      secondApprover: secondApprover || null, recipient, expiresAt, retention,
      via: 'owner_unfettered' };
  }
  const effective = effectiveRestrictions(restrictions, now);
  if (!effective.export.enabled) return { ok: false, error: 'export_toggle_off' };
  if (!effective.external_sharing.enabled) {
    return { ok: false, error: 'external_sharing_disabled' };
  }
  if (!effective.role_scope.enabled) {
    return { ok: false, error: 'role_scope_disabled' };
  }
  if (!PURPOSES.includes(purpose) || !caseReference) {
    return { ok: false, error: 'purpose_and_case_required' };
  }
  if (!secondApprover || secondApprover === actor) {
    return { ok: false, error: 'second_approver_required' };
  }
  if (!text(recipient, 120)) return { ok: false, error: 'export_recipient_required' };
  const expiry = Date.parse(expiresAt || '');
  if (!Number.isFinite(expiry) || expiry <= now) {
    return { ok: false, error: 'export_expiry_required' };
  }
  if (!text(retention, 200)) return { ok: false, error: 'export_retention_required' };
  return { ok: true, purpose, caseReference, secondApprover,
    recipient: text(recipient, 120), expiresAt: new Date(expiry).toISOString(),
    retention: text(retention, 200) };
}
export function injectedFailureProof() {
  const run = buildRunRecord({ runDir: null, date: '2026-12-21', injected: {
    verdicts: { verdicts: [] }, checklist: { summary: { FAIL: 2 } },
    withheld: { fixed: false, failing_checks: [{ id: 'injected_acquisition_failure' }] },
    arbiter: { summary: { producer_faults: 3, factcheck_failed: 1,
      reject_both: 1 }, final_picks: [{ chosen_engine: 'invented' }] },
    releaseGate: { passed: false, withheld: true, checks: {} },
    booking: { slips: { x: { error: 'identity mismatch' } },
      drops: [{ reason: 'identity mismatch', match: 'Demo fixture' }] },
    deliveryLedger: { entries: { x: { run_date: '2026-12-21',
      channel_kind: 'telegram', status: 'FAILED_TERMINAL' } }, notices: [] },
  } });
  const byName = Object.fromEntries(run.stages.map((s) => [s.name, s]));
  const named = [];
  if (run.withheld?.open) named.push('withheld_board_open');
  if (byName.release_gate.state === 'failed') named.push('release_gate_failed');
  if (byName.arbiter.state === 'failed') named.push('arbiter_boundary_failed');
  if (byName.booking.state === 'failed') named.push('booking_failures');
  if (byName.delivery.state === 'failed') named.push('delivery_failures');
  if (byName.scoring.state === 'unknown') named.push('scoring_unknown_not_green');
  return { ok: named.length === 6, named,
    states: Object.fromEntries(run.stages.map((s) => [s.name, s.state])) };
}
export { readLines as readJsonLines, existsSync };
