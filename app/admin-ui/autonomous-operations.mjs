// Autonomous operations phase one, operations core only.
//
// Peter approved phase one on 23 December 2026: the morning sweep,
// security and dependency sweep, analytics quality note,
// documentation currency tasks and the daily digest record. Growth,
// customer, finance and partnership department agents are not built
// here. The Chief Executive Officer task seam is the merged
// Paperclip seam from pull request 1088, reused through
// buildPaperclipStatus. No fake Paperclip server is built here and
// no fake contract is presented as approved. Coder worker and
// reviewer execution stays the existing Herdr and Repair dual mode:
// standalone the repair agent executes itself, connected the
// dispatcher keeps passing formed tasks to the Chief Executive
// Officer under one execution lease per task.
//
// Autonomy is enforced in code. Automatic inside the fences:
// reading records, creating deduplicated tasks, the quality note,
// documentation tasks and the digest record. Ask first: price,
// public posts in Peter name, partnership outreach, user offers,
// advertising spend and contract changes. Peter only, with no agent
// path: money movement, credentials, standing rules, Oracle code,
// Arbiter behaviour, subscriber identity and legal commitments. An
// unlisted action fails closed to Peter only.
//
// Tasks carry evidence references only. Slip codes, picks,
// subscriber identity and secrets never enter a task, a quality
// note or a digest. Support cases are read by reference, tag,
// status and age only; identity fields and free text are dropped
// before grouping. Missing or stale evidence reads unknown or
// stale, never green. Board production has absolute priority: the
// sweep pauses explicitly inside board windows and under high
// machine load, and the pause is named in sweep and digest state.
// Peter decided the timing on 23 December 2026: routine morning
// sweep at 06:30 Nigerian time after board delivery, daily digest
// at 20:00 Nigerian time after scoring, and board-blocking
// incidents immediate at any hour through the incident
// auto-caller, never waiting for the routine sweep. Digest
// numbers are final after scoring. An unscored board is named
// unscored and is never estimated.
import { createHash } from 'node:crypto';
import { loadControlsFile, saveControlsFile } from './controls-store.mjs';
import { buildPaperclipStatus } from './paperclip-dispatch.mjs';

export const AUTOMATIC_ACTIONS = Object.freeze([
  'read_records', 'create_task', 'quality_note', 'documentation_task',
  'digest_record', 'security_sweep', 'dependency_audit',
  'morning_sweep', 'fix_allowed_break', 'run_tests', 'draft_content',
  'analyse_statistics',
]);
export const ASK_FIRST_ACTIONS = Object.freeze([
  'price_change', 'public_post_in_peter_name', 'partnership_outreach',
  'user_offer', 'ad_spend', 'contract_change', 'publish_content',
  'send_outreach', 'budget_change', 'reward_rule_change',
]);
export const PETER_ONLY_ACTIONS = Object.freeze([
  'money_movement', 'credentials', 'standing_rules', 'oracle_code',
  'arbiter_behaviour', 'subscriber_identity', 'legal_commitments',
  'account_creation_in_peter_name', 'refunds', 'manual_charges',
  'access_grants_to_people', 'signing_contracts', 'hiring_offers',
]);

export function classifyAutonomy(action) {
  const name = typeof action === 'string' ? action.trim() : '';
  if (AUTOMATIC_ACTIONS.includes(name)) {
    return { action: name, level: 'automatic',
      reason: 'Inside the approved fences. The agent acts, audits, '
        + 'and reports in the daily digest.' };
  }
  if (ASK_FIRST_ACTIONS.includes(name)) {
    return { action: name, level: 'ask_first',
      reason: 'The agent prepares everything and waits for Peter '
        + 'approval before acting.' };
  }
  return { action: name || 'unknown', level: 'peter_only',
    reason: PETER_ONLY_ACTIONS.includes(name)
      ? 'No agent path exists for this action. Peter only.'
      : 'Unlisted action. It fails closed to Peter only until '
        + 'Peter classifies it.' };
}

// Nigerian time is West Africa Time, one hour ahead of coordinated
// universal time all year. Board windows: the early pass at 22:00,
// then the main pipeline at 01:00 through delivery at 06:00. The
// sweep pauses from thirty minutes before the early pass until
// 23:00, and from 00:30 until 06:30, so agent work never competes
// with board production. A one minute load average above eight
// pauses the sweep at any hour.
export function boardPauseState(now = Date.now(), load1m = null) {
  const wat = new Date(now + 60 * 60000);
  const minutes = wat.getUTCHours() * 60 + wat.getUTCMinutes();
  if (typeof load1m === 'number' && load1m > 8) {
    return { paused: true, window: 'machine_load',
      reason: `One minute load average ${load1m} is above eight. `
        + 'Heavy agent work pauses so the board keeps the machine.' };
  }
  if (minutes >= 21 * 60 + 30 && minutes < 23 * 60) {
    return { paused: true, window: 'early_pass',
      reason: 'The early board pass window is open. Board '
        + 'production has absolute priority.' };
  }
  if (minutes >= 30 && minutes < 6 * 60 + 30) {
    return { paused: true, window: 'main_pipeline_and_delivery',
      reason: 'The main pipeline and delivery window is open. '
        + 'Board production has absolute priority.' };
  }
  return { paused: false, window: null,
    reason: 'Outside board windows and load is within the limit.' };
}

const watDate = (now) => new Date(now + 60 * 60000)
  .toISOString().slice(0, 10);
const watMinutes = (now) => {
  const wat = new Date(now + 60 * 60000);
  return wat.getUTCHours() * 60 + wat.getUTCMinutes();
};

export const AUTONOMOUS_SCHEDULE = Object.freeze({
  morningSweep: '06:30',
  dailyDigest: '20:00',
  timezone: 'Africa/Lagos',
  boardBlockingIncidents:
    'immediate_any_hour_through_incident_auto_caller',
  note: 'Routine sweep at 06:30 Nigerian time after board '
    + 'delivery. Daily digest at 20:00 Nigerian time after '
    + 'scoring. Board-blocking incidents raise immediately at '
    + 'any hour through the incident auto-caller and never wait '
    + 'for the routine sweep.',
});

// Which routine slot is due, given the last recorded slot. Each
// slot runs once per Nigerian calendar day. The morning sweep slot
// opens at 06:30, when the delivery window pause ends, so routine
// work never competes with board production or delivery. The
// digest slot opens at 20:00, after scoring.
export function autonomousSlotDue(now = Date.now(), lastSweep = null) {
  const minutes = watMinutes(now);
  const date = watDate(now);
  const done = (slot) => lastSweep?.slot === slot
    && lastSweep?.date === date;
  if (minutes >= 20 * 60) {
    return done('daily_digest') ? null : 'daily_digest';
  }
  if (minutes >= 6 * 60 + 30) {
    return done('morning_sweep') ? null : 'morning_sweep';
  }
  return null;
}
const text = (value, limit = 160) => (typeof value === 'string'
  ? value.replace(/[\w.+-]+@[\w-]+\.[\w.]+/g, '[hidden]')
    .trim().slice(0, limit) || null : null);
const num = (value) => (typeof value === 'number'
  && Number.isFinite(value) ? value : null);
const arr = (value) => (Array.isArray(value) ? value : []);
// Evidence references are short record names. Anything that looks
// like an address, a code or a secret is dropped, never stored.
const ref = (value) => {
  const clean = text(value, 200);
  if (!clean || /@|secret|password|token|credential/i.test(clean)) {
    return null;
  }
  return clean;
};
const refs = (value) => arr(Array.isArray(value) ? value : [value])
  .map(ref).filter(Boolean).slice(0, 8);
const fingerprint = (parts) => createHash('sha256')
  .update(parts.join('|')).digest('hex').slice(0, 24);

function proposedTask({ kind, title, detail, action = 'create_task',
  evidenceRefs, count = null, touches = [], seam,
  fingerprintSeed = null }) {
  const autonomy = classifyAutonomy(action).level;
  const refusedTouch = touches.find(
    (touch) => classifyAutonomy(touch).level === 'peter_only');
  const level = refusedTouch ? 'peter_only' : autonomy;
  const state = level === 'peter_only' ? 'refused_peter_only'
    : level === 'ask_first' ? 'awaiting_peter_approval' : 'open';
  return {
    fingerprint: fingerprintSeed
      ? fingerprint([kind, fingerprintSeed])
      : fingerprint([kind, title, ...refs(evidenceRefs)]),
    kind, title: text(title, 240), detail: text(detail, 600),
    action, autonomy: level, state,
    touches: arr(touches).map((touch) => text(touch, 80)).filter(Boolean),
    refusedTouch: refusedTouch || null,
    evidenceRefs: refs(evidenceRefs),
    count,
    executorSeam: state === 'open' ? seam
      : { owner: 'peter', mode: 'peter_decision',
        handoverState: state },
  };
}

const versionParts = (value) => String(value || '')
  .replace(/^[^0-9]*/, '').split('.')
  .map((part) => Number.parseInt(part, 10) || 0);
function versionBelow(version, fixedIn) {
  const a = versionParts(version);
  const b = versionParts(fixedIn);
  for (let i = 0; i < Math.max(a.length, b.length); i += 1) {
    if ((a[i] || 0) !== (b[i] || 0)) return (a[i] || 0) < (b[i] || 0);
  }
  return false;
}

// Local manifests and recorded advisories only. No install runs and
// no advisory is invented: without a recorded advisory source the
// security source reads unknown and raises no advisory task.
function dependencyFindings(manifests, advisories, seam) {
  const tasks = [];
  const installed = new Map();
  let manifestState = manifests.length ? 'joined' : 'unknown';
  for (const manifest of manifests) {
    const manifestRef = ref(manifest?.ref) || 'dependency-manifest';
    try {
      if (manifest?.kind === 'python') {
        for (const line of String(manifest.text || '').split('\n')) {
          const pinned = line.match(/^\s*([A-Za-z0-9_.-]+)\s*==\s*([^\s;]+)/);
          const loose = line.match(/^\s*([A-Za-z0-9_.-]+)\s*(>=|<=|~=|!=|<|>)/);
          if (pinned) {
            installed.set(pinned[1].toLowerCase(),
              { version: pinned[2], manifestRef, pinned: true });
          } else if (loose) {
            installed.set(loose[1].toLowerCase(),
              { version: null, manifestRef, pinned: false });
          }
        }
      } else {
        const parsed = JSON.parse(String(manifest?.text || ''));
        const deps = { ...(parsed.dependencies || {}),
          ...(parsed.devDependencies || {}) };
        for (const [name, range] of Object.entries(deps)) {
          const exact = /^\d+\.\d+\.\d+$/.test(String(range).trim());
          installed.set(name.toLowerCase(), {
            version: String(range).replace(/^[^0-9]*/, ''),
            manifestRef, pinned: exact });
        }
      }
    } catch {
      manifestState = 'unreadable';
      tasks.push(proposedTask({
        kind: 'dependency_manifest_unreadable',
        title: `Dependency manifest ${manifestRef} cannot be read`,
        detail: 'The local manifest could not be parsed, so the '
          + 'dependency audit reads unknown for it. Fix the manifest '
          + 'shape. No advisory result is claimed for it.',
        action: 'dependency_audit', evidenceRefs: [manifestRef], seam }));
    }
  }
  for (const [name, entry] of installed) {
    if (!entry.pinned) {
      tasks.push(proposedTask({
        kind: 'dependency_unpinned',
        title: `Dependency ${name} is not pinned to an exact version`,
        detail: 'An unpinned dependency can change under the board '
          + 'without a review. Pin the exact version in the local '
          + 'manifest. No install is run by the sweep.',
        action: 'dependency_audit',
        evidenceRefs: [entry.manifestRef], seam }));
    }
  }
  if (Array.isArray(advisories)) {
    for (const advisory of advisories) {
      const name = text(advisory?.package, 120)?.toLowerCase();
      const entry = name ? installed.get(name) : null;
      if (!entry || !entry.version || !advisory?.fixedIn) continue;
      if (!versionBelow(entry.version, advisory.fixedIn)) continue;
      const id = text(advisory.id, 80) || 'recorded-advisory';
      tasks.push(proposedTask({
        kind: 'dependency_advisory',
        title: `Security advisory ${id} affects ${name} `
          + `${entry.version}, fixed in ${text(advisory.fixedIn, 40)}`,
        detail: 'A recorded advisory matches the exact local '
          + 'manifest. Prepare the remediation through the repair '
          + 'dispatcher with boundary rules intact. The sweep '
          + 'installs nothing and invents no advisory.',
        action: 'security_sweep',
        evidenceRefs: [entry.manifestRef, advisory.ref || id], seam }));
    }
  }
  return { tasks, manifestState,
    advisoryState: Array.isArray(advisories) ? 'joined' : 'unknown',
    dependencyCount: installed.size };
}

function qualityNote(operations, latestRun) {
  const trend = arr(operations?.internal?.accuracyTrend);
  const scoring = latestRun?.stages?.find(
    (stage) => stage.name === 'scoring')?.detail?.accuracy || null;
  const rows = trend.length ? trend : latestRun ? [{
    date: latestRun.date, hitRate: scoring?.hitRate ?? null,
    claimedConfidence: scoring?.claimedConfidence ?? null,
    closingLineValue: scoring?.closingLineValue ?? null,
    decidedLegs: scoring?.decidedLegs ?? null,
    separateBoards: scoring?.separateBoards ?? null,
    coverage: scoring?.coverage ?? null,
  }] : [];
  const boards = rows.map((row) => {
    const hitRate = num(row.hitRate);
    const claimed = num(row.claimedConfidence);
    const norm = (value) => (value > 1 ? value / 100 : value);
    return {
      date: text(row.date, 20),
      state: hitRate === null || claimed === null ? 'unknown' : 'joined',
      scoringState: hitRate === null || claimed === null
        ? 'unscored' : 'scored',
      hitRate, claimedConfidence: claimed,
      confidenceGap: hitRate === null || claimed === null ? null
        : norm(hitRate) - norm(claimed),
      closingLineValue: num(row.closingLineValue),
      decidedLegs: num(row.decidedLegs),
      separateBoards: num(row.separateBoards),
      coverage: row.coverage ?? null,
      note: hitRate === null
        ? 'This board is unscored. Scoring record not joined, so '
          + 'quality reads unknown and is never estimated.'
        : 'Coverage sits beside quality so a narrow sample cannot '
          + 'read as proof.',
    };
  });
  return {
    state: boards.some((board) => board.state === 'joined')
      ? 'joined' : 'unknown',
    boards,
    calibration: scoring?.calibration
      ?? operations?.internal?.calibrationSplits?.calibration
      ?? { state: 'unknown',
        note: 'Calibration record not joined. It reads unknown '
          + 'until settled boards support it.' },
  };
}

// Pure sweep over joined records. The caller assembles records from
// God Mode; this function creates no side effect, so the same input
// always proposes the same deduplicated tasks.
export function buildMorningSweep(input = {}) {
  const now = num(input.now) ?? Date.now();
  const pause = boardPauseState(now, num(input.load1m));
  const operations = input.operations || {};
  const runs = arr(operations.runs);
  const latestRun = runs[0] || null;
  const incidentQueue = arr(input.incidentQueue);
  const openIncidents = incidentQueue.filter((item) =>
    !['done', 'failed', 'refused'].includes(item?.state));
  const paperclip = buildPaperclipStatus({
    configured: Boolean(input.paperclip?.configured),
    dashboard: input.paperclip?.dashboard || null,
    lastSyncAt: input.paperclip?.lastSyncAt || null,
    now,
    mappingCount: num(input.paperclip?.mappingCount) || 0,
  });
  const seam = {
    owner: paperclip.state === 'available'
      ? 'paperclip_ceo' : 'herdr_repair_agent',
    mode: paperclip.state === 'available'
      ? 'paperclip_connected' : 'standalone',
    handoverState: paperclip.state === 'available'
      ? 'dispatcher_keeps_passing_tasks_to_ceo'
      : 'standalone_repair_executes_itself',
    lease: 'single_execution_lease_per_task',
    dispatcherContinues: true,
  };
  const tasks = [];
  let existingIncidentTasks = 0;
  const incidentCovers = (triggers) => openIncidents.some(
    (item) => triggers.includes(item?.trigger));
  const addUnlessIncident = (task, triggers) => {
    if (incidentCovers(triggers)) { existingIncidentTasks += 1; return; }
    tasks.push(task);
  };

  const unknownStages = [];
  if (latestRun?.withheld?.open) {
    addUnlessIncident(proposedTask({
      kind: 'board_withheld',
      title: `Board for ${text(latestRun.date, 20)} is withheld`,
      detail: 'Fix the named gate at cause, then rerun without '
        + 'double booking. Causes: '
        + (arr(latestRun.withheld.causes).map((c) => text(c, 80))
          .filter(Boolean).join(', ') || 'named gate failure') + '.',
      evidenceRefs: [`${latestRun.runId || latestRun.date}/`
        + `${latestRun.withheld.source || 'withheld-record'}`],
      seam }), ['withheld_board']);
  }
  const stageTriggers = {
    release_gate: ['gate_failure', 'withheld_board'],
    delivery: ['delivery_receipt_missing'],
    booking: ['booking_journal_mismatch'],
    identity_matching: ['vendor_error_spike'],
    acquisition: ['acquisition_coverage_collapse'],
    scoring: ['scoring_anomaly'],
  };
  for (const stage of arr(latestRun?.stages)) {
    if (stage.state === 'unknown') unknownStages.push(stage.name);
    if (!['failed', 'stale'].includes(stage.state)) continue;
    if (stage.name === 'delivery'
      && (num(stage.detail?.failures) || 0) > 0) {
      addUnlessIncident(proposedTask({
        kind: 'delivery_receipts_missing',
        title: 'Delivery receipts are missing for the latest board',
        detail: `${num(stage.detail.receipts) || 0} receipts recorded `
          + `and ${stage.detail.failures} failed sends. Prove each `
          + 'send from its receipt and resend only what never '
          + 'landed, never duplicate.',
        evidenceRefs: ['delivery-ledger'], seam }),
        stageTriggers.delivery);
      continue;
    }
    if (stage.name === 'identity_matching'
      && arr(stage.detail?.deadSources).length) {
      for (const source of arr(stage.detail.deadSources).slice(0, 8)) {
        addUnlessIncident(proposedTask({
          kind: 'vendor_unhealthy',
          title: `Data source ${text(source, 80)} is dead`,
          detail: 'A named data source stopped answering. Restore '
            + 'it or fall back honestly and name the gap. Never '
            + 'invent the missing data.',
          evidenceRefs: ['producer_health.json'], seam,
          fingerprintSeed: `vendor:${text(source, 80)}` }),
          stageTriggers.identity_matching);
      }
      continue;
    }
    addUnlessIncident(proposedTask({
      kind: stage.state === 'stale' ? 'stage_stale' : 'stage_failed',
      title: `Pipeline stage ${text(stage.name, 60)} reads ${stage.state}`,
      detail: text(stage.nextAction, 400)
        || 'Inspect the named stage record and fix the cause. '
          + 'Stale evidence never reads passed.',
      evidenceRefs: [`${latestRun.runId || latestRun.date}/`
        + `${stage.name}`], seam }),
      stageTriggers[stage.name] || []);
  }

  // Support cases by reference, tag, status and age only. Identity
  // fields and free text are dropped here and never reach a task.
  const supportGroups = new Map();
  for (const supportCase of arr(input.supportCases)) {
    const status = text(supportCase?.status, 40)?.toLowerCase();
    if (!status || ['closed', 'resolved'].includes(status)) continue;
    const tag = text(supportCase?.tag, 60) || 'general';
    const group = supportGroups.get(tag)
      || { tag, references: [], oldestMs: null };
    const caseRef = ref(supportCase.reference);
    if (caseRef) group.references.push(caseRef);
    const createdMs = Date.parse(supportCase?.createdAt || '');
    if (Number.isFinite(createdMs)) {
      group.oldestMs = group.oldestMs === null
        ? createdMs : Math.min(group.oldestMs, createdMs);
    }
    supportGroups.set(tag, group);
  }
  for (const group of supportGroups.values()) {
    const count = group.references.length;
    if (!count) continue;
    const oldestAgeHours = group.oldestMs === null ? null
      : Math.round((now - group.oldestMs) / 360000) / 10;
    tasks.push(proposedTask({
      kind: 'support_open',
      title: `Open support cases in ${group.tag}: ${count}`,
      detail: 'Subscriber identity stays hidden. Work the named '
        + 'case references from grounded records only and escalate '
        + 'edge cases to Peter on Slack.'
        + (oldestAgeHours === null ? ' Oldest case age is unknown.'
          : ` Oldest open case is ${oldestAgeHours} hours old.`),
      evidenceRefs: group.references, count, seam,
      fingerprintSeed: `support:${group.tag}` }));
  }

  const vendorHealth = arr(input.vendorHealth
    ?? operations.external?.vendorHealth);
  for (const vendor of vendorHealth) {
    const errors = num(vendor?.errors);
    const threshold = num(vendor?.threshold);
    const unhealthy = ['failed', 'dead', 'error'].includes(
      text(vendor?.state, 40)?.toLowerCase())
      || (errors !== null && threshold !== null && errors > threshold);
    if (!unhealthy && vendor?.state !== 'stale') continue;
    tasks.push(proposedTask({
      kind: 'vendor_unhealthy',
      title: `Vendor ${text(vendor?.name, 80) || 'unnamed'} reads `
        + `${text(vendor?.state, 40) || 'unhealthy'}`,
      detail: 'Name the failing route and restore it or fall back '
        + 'honestly. Vendor state unknown or stale never reads '
        + 'healthy by assumption.',
      evidenceRefs: [vendor?.ref || 'vendor-health'], seam,
      fingerprintSeed: `vendor:${text(vendor?.name, 80) || 'unnamed'}` }));
  }

  const security = dependencyFindings(arr(input.manifests),
    input.advisories ?? null, seam);
  tasks.push(...security.tasks);

  let docState = arr(input.docChecks).length ? 'joined' : 'unknown';
  for (const check of arr(input.docChecks)) {
    const marker = text(check?.marker, 160);
    const docRef = ref(check?.docRef) || 'documentation';
    if (typeof check?.docText !== 'string') {
      docState = 'unknown';
      tasks.push(proposedTask({
        kind: 'documentation_stale',
        title: `Documentation ${docRef} cannot be read for `
          + `${text(check?.behaviour, 120) || 'shipped behaviour'}`,
        detail: 'Shipped behaviour must leave current documentation '
          + 'behind it. Restore the document or name why it moved.',
        action: 'documentation_task', evidenceRefs: [docRef], seam }));
    } else if (marker && !check.docText.includes(marker)) {
      tasks.push(proposedTask({
        kind: 'documentation_stale',
        title: `Documentation ${docRef} is stale for `
          + `${text(check?.behaviour, 120) || marker}`,
        detail: `The shipped behaviour marker ${marker} is missing `
          + 'from the document. Update the document to match the '
          + 'shipped behaviour.',
        action: 'documentation_task', evidenceRefs: [docRef], seam }));
    }
  }

  const note = qualityNote(operations, latestRun);
  const latestBoard = note.boards[note.boards.length - 1] || null;
  if (latestBoard && latestBoard.state === 'joined'
    && (latestBoard.decidedLegs || 0) >= 20
    && latestBoard.confidenceGap !== null
    && latestBoard.confidenceGap < -0.25) {
    addUnlessIncident(proposedTask({
      kind: 'analytics_anomaly',
      title: `Board ${latestBoard.date} hit rate is far below `
        + 'claimed confidence',
      detail: 'Check the settled record first, then the scoring '
        + 'join. Never rewrite a settled result to make the '
        + 'numbers agree. Coverage and decided legs sit beside '
        + 'quality in the quality note.',
      evidenceRefs: ['scoring-artifact'], seam }),
      ['scoring_anomaly']);
  } else if (latestRun && latestRun.date < watDate(now)
    && (!latestBoard || latestBoard.state === 'unknown')) {
    tasks.push(proposedTask({
      kind: 'scoring_record_missing',
      title: `Scoring record for board ${text(latestRun.date, 20)} `
        + 'is not joined',
      detail: 'Board quality reads unknown until the settled '
        + 'scoring record joins. Join it from the scoring artifact. '
        + 'Never invent a hit rate.',
      action: 'quality_note', evidenceRefs: ['scoring-artifact'],
      seam }));
  }

  for (const proposal of arr(input.proposedActions)) {
    tasks.push(proposedTask({
      kind: 'proposed_action',
      title: text(proposal?.title, 200) || 'Proposed action',
      detail: classifyAutonomy(proposal?.action).reason,
      action: text(proposal?.action, 80) || 'unknown',
      touches: arr(proposal?.touches),
      evidenceRefs: [proposal?.ref || 'proposal'], seam }));
  }

  const spendInput = input.spend || {};
  const tokenPassState = text(spendInput.tokenPass?.state
    || operations.internal?.tokenPass?.state, 60) || 'unknown';
  const vendorFeed = arr(spendInput.vendorFeed);
  const vendorSpend = vendorFeed.length ? {
    lines: vendorFeed.map((line) => ({
      vendor: text(line?.vendor, 80),
      spent: num(line?.spent), currency: text(line?.currency, 8),
    })).filter((line) => line.vendor && line.spent !== null),
  } : null;
  const blocked = [...arr(input.blockedOnPeter)
    .map((item) => text(item, 240)).filter(Boolean)];
  for (const task of tasks) {
    if (task.state !== 'open') {
      blocked.push(`${task.title} (${task.state.replaceAll('_', ' ')})`);
    }
  }
  for (const item of incidentQueue) {
    if (item?.needsPeterApproval || item?.state === 'refused') {
      blocked.push(`Incident ${text(item.id, 60) || 'unnamed'} waits `
        + 'for Peter approval.');
    }
  }
  const deliveryStage = latestRun?.stages?.find(
    (stage) => stage.name === 'delivery');
  const boardState = !latestRun ? 'unknown'
    : latestRun.withheld?.open ? 'withheld'
      : deliveryStage?.state === 'passed' ? 'delivered'
        : deliveryStage?.state === 'failed' ? 'delivery_failed'
          : 'unknown';
  const slot = ['morning_sweep', 'daily_digest'].includes(input.slot)
    ? input.slot : 'manual';
  const digest = {
    date: watDate(now),
    slot,
    schedule: { ...AUTONOMOUS_SCHEDULE },
    finality: watMinutes(now) < 20 * 60
      ? 'provisional_until_20_00_digest'
      : latestBoard?.scoringState === 'scored'
        ? 'final_after_scoring' : 'final_with_unscored_named',
    generatedAt: new Date(now).toISOString(),
    timezone: 'Africa/Lagos',
    board: { state: boardState, date: latestRun?.date || null,
      runId: latestRun?.runId || null },
    boardPause: pause,
    incidents: {
      open: openIncidents.length,
      refused: incidentQueue.filter(
        (item) => item?.state === 'refused').length,
      done: incidentQueue.filter(
        (item) => item?.state === 'done').length,
      failed: incidentQueue.filter(
        (item) => item?.state === 'failed').length,
    },
    repairs: {
      existingIncidentTasks,
      note: 'Repair execution stays the existing Herdr and Repair '
        + 'dual mode. The sweep forms tasks and never executes a '
        + 'second copy of incident work.',
    },
    tasks: {
      proposed: tasks.length,
      open: tasks.filter((task) => task.state === 'open').length,
      awaitingPeter: tasks.filter(
        (task) => task.state !== 'open').length,
    },
    quality: { state: note.state,
      latestBoard: latestBoard ? {
        date: latestBoard.date,
        scoringState: latestBoard.scoringState || 'unscored',
        hitRate: latestBoard.hitRate,
        claimedConfidence: latestBoard.claimedConfidence,
        closingLineValue: latestBoard.closingLineValue,
        decidedLegs: latestBoard.decidedLegs,
        coverage: latestBoard.coverage,
      } : null },
    spend: {
      state: tokenPassState === 'not_purchased' && !vendorSpend
        ? 'not_purchased' : vendorSpend ? 'joined' : 'unknown',
      tokenPass: tokenPassState,
      vendorSpend,
      note: tokenPassState === 'not_purchased'
        ? 'Token Pass is not purchased. Allowance and burn rate '
          + 'are unknown, never live facts.'
        : 'Spend reads unknown where no feed is joined.',
    },
    blockedOnPeter: [...new Set(blocked)],
    deliveryClaim: 'record_only_not_sent',
    note: 'This digest is a record for Peter. It claims no '
      + 'delivery. Sending it anywhere needs its own approved '
      + 'route and receipt.',
  };

  return {
    state: pause.paused ? 'paused_board_priority' : 'ready',
    slot: digest.slot,
    date: digest.date,
    schedule: { ...AUTONOMOUS_SCHEDULE },
    generatedAt: new Date(now).toISOString(),
    boardPause: pause,
    tasks: pause.paused ? [] : tasks,
    proposedTaskCount: tasks.length,
    existingIncidentTasks,
    unknownStages,
    qualityNote: note,
    digest,
    sources: {
      operations: latestRun ? 'joined' : 'unknown',
      support: arr(input.supportCases).length ? 'joined' : 'unknown',
      vendorHealth: vendorHealth.length ? 'joined' : 'unknown',
      manifests: security.manifestState,
      advisories: security.advisoryState,
      documentation: docState,
      dependencyCount: security.dependencyCount,
    },
    autonomy: {
      automatic: [...AUTOMATIC_ACTIONS],
      askFirst: [...ASK_FIRST_ACTIONS],
      peterOnly: [...PETER_ONLY_ACTIONS],
    },
    ceoSeam: {
      state: paperclip.state,
      configured: paperclip.configured,
      dispatcherContinues: true,
      intakeStops: false,
      standaloneExecutor: 'herdr_repair_agent',
      connectedExecutor: 'paperclip_ceo',
      lease: 'single_execution_lease_per_task',
      taskCreationDefault: paperclip.taskCreationDefault,
      note: paperclip.note,
    },
  };
}

// Durable task and digest store. Deduplication is by task
// fingerprint and survives rerun and restart. A corrupt file blocks
// mutation and reads corrupt. It never resets to empty, because an
// empty store would hide work already formed.
export function createAutonomousTaskStore({ path = null,
  now = () => Date.now(), initialState = null, onChange = null,
  snapshotStatus = null } = {}) {
  // Snapshot backing works as in the agent repair store: load once
  // through the seam, mark dirty on mutation, corrupt blocks all.
  const snapshotBacked = typeof onChange === 'function';
  const loaded = snapshotBacked ? { status: 'empty', data: null }
    : loadControlsFile(path);
  let status = snapshotBacked ? (snapshotStatus || 'snapshot')
    : loaded.status;
  let data = { version: 1, seq: 0, tasks: [], digests: {},
    lastSweep: null };
  const valid = (value) => value && value.version === 1
    && Number.isSafeInteger(value.seq) && value.seq >= 0
    && value.seq < Number.MAX_SAFE_INTEGER
    && Array.isArray(value.tasks)
    && value.tasks.every((task) => task && typeof task === 'object'
      && !Array.isArray(task) && typeof task.id === 'string' && task.id
      && typeof task.fingerprint === 'string' && task.fingerprint)
    && new Set(value.tasks.map((task) => task.id)).size
      === value.tasks.length
    && new Set(value.tasks.map((task) => task.fingerprint)).size
      === value.tasks.length
    && value.seq >= value.tasks.reduce((max, task) => Math.max(max,
      task.id.startsWith('ops-task-')
        ? (Number.isSafeInteger(
          Number(task.id.slice('ops-task-'.length)))
          ? Number(task.id.slice('ops-task-'.length)) : Infinity)
        : 0), 0)
    && value.digests && typeof value.digests === 'object'
    && !Array.isArray(value.digests)
    && (value.lastSweep === undefined || value.lastSweep === null
      || (typeof value.lastSweep === 'object'
        && !Array.isArray(value.lastSweep)));
  const initial = snapshotBacked ? initialState : loaded.data;
  if (initial) {
    if (valid(initial)) data = structuredClone(initial);
    else status = 'corrupt';
  }
  const persist = () => {
    if (status === 'corrupt') {
      throw new Error('autonomous operations store is corrupt');
    }
    if (snapshotBacked) {
      onChange(structuredClone({ ...data,
        updatedAt: new Date(now()).toISOString() }));
      return;
    }
    if (!path) return;
    saveControlsFile(path, { ...data,
      updatedAt: new Date(now()).toISOString() });
  };
  const mutate = (change) => {
    if (status === 'corrupt') {
      throw new Error('autonomous operations store is corrupt');
    }
    const before = structuredClone(data);
    const result = change();
    try { persist(); } catch (error) { data = before; throw error; }
    return structuredClone(result);
  };
  return {
    get status() { return status; },
    snapshot() { return structuredClone(data); },
    tasks() { return structuredClone(data.tasks); },
    digest(date) {
      return data.digests[date]
        ? structuredClone(data.digests[date]) : null;
    },
    digests() { return structuredClone(data.digests); },
    lastSweep() {
      return data.lastSweep ? structuredClone(data.lastSweep) : null;
    },
    recordSweep(sweep) {
      return mutate(() => {
        const newCount = new Set(sweep.tasks
          .filter((proposed) => !data.tasks.some(
            (task) => task.fingerprint === proposed.fingerprint))
          .map((proposed) => proposed.fingerprint)).size;
        if (data.seq + newCount >= Number.MAX_SAFE_INTEGER) {
          throw new Error('autonomous operations sequence exhausted');
        }
        let created = 0;
        let duplicates = 0;
        const at = new Date(now()).toISOString();
        for (const proposed of sweep.tasks) {
          const existing = data.tasks.find(
            (task) => task.fingerprint === proposed.fingerprint);
          if (existing) {
            existing.lastSeenAt = at;
            existing.seenCount = (existing.seenCount || 1) + 1;
            existing.title = proposed.title;
            existing.detail = proposed.detail;
            existing.evidenceRefs = proposed.evidenceRefs;
            if (proposed.count !== null) existing.count = proposed.count;
            duplicates += 1;
          } else {
            data.tasks.push({ id: `ops-task-${++data.seq}`,
              ...structuredClone(proposed),
              firstSeenAt: at, lastSeenAt: at, seenCount: 1 });
            created += 1;
          }
        }
        data.tasks = data.tasks.slice(-500);
        const previous = data.digests[sweep.digest.date];
        data.digests[sweep.digest.date] = { ...sweep.digest,
          revision: (previous?.revision || 0) + 1 };
        data.lastSweep = { state: sweep.state, slot: sweep.slot,
          date: sweep.date, schedule: sweep.schedule,
          generatedAt: sweep.generatedAt, boardPause: sweep.boardPause,
          sources: sweep.sources, qualityNote: sweep.qualityNote,
          autonomy: sweep.autonomy, ceoSeam: sweep.ceoSeam,
          unknownStages: sweep.unknownStages,
          existingIncidentTasks: sweep.existingIncidentTasks,
          created, duplicates };
        return { created, duplicates,
          digest: data.digests[sweep.digest.date] };
      });
    },
  };
}

export function runAutonomousSweep({ store, auditStore = null,
  ...input } = {}) {
  if (!store) throw new Error('autonomous sweep needs a task store');
  const sweep = buildMorningSweep(input);
  const recorded = store.recordSweep(sweep);
  auditStore?.append?.({
    at: sweep.generatedAt, actor: 'autonomous-operations',
    role: 'system', action: 'operations.autonomous_sweep',
    target: 'autonomous-operations',
    reason: 'Morning sweep formed deduplicated operations tasks '
      + 'and the daily digest record.',
    detail: { state: sweep.state, created: recorded.created,
      duplicates: recorded.duplicates,
      proposed: sweep.proposedTaskCount,
      boardPause: sweep.boardPause.window,
      sources: sweep.sources },
  });
  return { ...sweep, created: recorded.created,
    duplicates: recorded.duplicates, digest: recorded.digest,
    storedTasks: store.tasks() };
}
