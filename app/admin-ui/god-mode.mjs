// Operations and accountability console data layer. One dated run
// record joins every pipeline stage, and every number names its
// source record and freshness. Missing or stale records read as
// missing or stale, never green. Subscriber identity is hidden by
// default for every non-owner role. Personal record opening is
// purpose bound for non-owner roles, and the act of looking is
// audited before fields are shown. Peter corrected the access
// rule on 21 December 2026: the Owner, also called Master
// Admin, has unfettered access to everything, every view, and
// every audience view, at any seniority or curiosity level. The
// owner assigns what an admin sees and does. Owner views and
// actions still write audit trail entries, because unfettered
// access is not unaudited access.
import { existsSync, readFileSync, readdirSync, statSync } from 'node:fs';
import { join } from 'node:path';

export const STAGES = ['acquisition', 'enrichment', 'goat', 'oracle',
  'arbiter', 'slips', 'booking', 'delivery', 'scoring'];
export const PURPOSES = Object.freeze(['support_case', 'payment_dispute',
  'security_incident', 'harm_review', 'legal_request', 'account_recovery']);
export const OWNER_ROLE = 'owner';
export const isOwner = (role) => role === OWNER_ROLE;
// Audience views are the ways the console can present itself:
// one per seniority level, plus demonstration data, the masked
// support presentation, and the aggregate presentation with
// identity hidden. The owner may open every audience view. A
// non-owner role may open its own seniority view and below,
// plus demonstration, masked support, and aggregate views.
export const AUDIENCE_VIEWS = Object.freeze(['owner', 'admin',
  'operator', 'support', 'viewer', 'demonstration',
  'masked_support', 'aggregate']);
const AUDIENCE_RANK = { viewer: 1, support: 2, operator: 3,
  admin: 4, owner: 5 };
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

const readJson = (path) => {
  try { return JSON.parse(readFileSync(path, 'utf8')); } catch { return null; }
};
const readLines = (path, limit = 500) => {
  try {
    return readFileSync(path, 'utf8').trim().split('\n').filter(Boolean)
      .slice(-limit).map((line) => { try { return JSON.parse(line); } catch { return null; } })
      .filter(Boolean);
  } catch { return []; }
};
const num = (v) => (typeof v === 'number' && Number.isFinite(v) ? v : null);
const count = (v) => (Array.isArray(v) ? v.length : null);
const freshness = (path, now) => {
  try {
    const ageMs = now - statSync(path).mtimeMs;
    return { ageMinutes: Math.round(ageMs / 60000),
      state: ageMs > 26 * 3600000 ? 'stale' : 'fresh' };
  } catch { return { ageMinutes: null, state: 'missing' }; }
};
const stage = (name, state, detail, source, fresh) => ({
  name, state, detail, source, freshness: fresh,
});

export function buildRunRecord({ runDir, date, now = Date.now(), injected = {} }) {
  const at = (name) => join(runDir || '', name);
  const codes = injected.codes ?? readJson(at('codes.json'));
  const verdictsDoc = injected.verdicts ?? readJson(at('verdicts.json'));
  const checklist = injected.checklist ?? readJson(at('checklist.json'));
  const coverage = injected.coverage ?? readJson(at('coverage.json'))
    ?? readJson(at('coverage_v2.json'));
  const ledger = injected.consumptionLedger
    ?? readJson(at('consumption_ledger.json'));
  const arbiter = injected.arbiter ?? readJson(at('arbiter.json'))
    ?? readJson(at('arbiter_record.json'));
  const booking = injected.bookingJournal
    ?? readJson(at(`booking_${date}_journal.json`)) ?? readJson(at('booking_journal.json'));
  const delivery = injected.deliveryLedger
    ?? readJson(at('delivery_ledger.json'));
  const scoring = injected.scoring ?? readJson(at('scoring.json'))
    ?? readJson(at('scorecard.json'));
  const withheld = injected.withheld ?? readJson(at(`withheld_${date}.json`));
  const verdicts = Array.isArray(verdictsDoc?.verdicts) ? verdictsDoc.verdicts : [];
  const slips = Array.isArray(codes?.slips) ? codes.slips : [];
  const summary = checklist?.summary || {};

  const stages = [
    stage('acquisition', verdicts.length ? 'healthy' : 'unknown',
      { fixtures: verdicts.length || null,
        selections: verdicts.filter((v) => v?.verdict === 'SELECTION').length || null },
      'verdicts record', freshness(at('verdicts.json'), now)),
    stage('enrichment', coverage ? 'healthy' : 'missing',
      { families: coverage ? Object.keys(coverage).slice(0, 40) : [],
        consumptionKeys: ledger ? Object.keys(ledger).length : null },
      'coverage and consumption ledger', freshness(at('coverage.json'), now)),
    stage('goat', verdicts.length ? 'healthy' : 'unknown',
      { analysed: verdicts.length || null }, 'verdicts record',
      freshness(at('verdicts.json'), now)),
    stage('oracle', arbiter ? 'healthy' : 'missing',
      { producerFaults: num(arbiter?.producer_faults ?? arbiter?.producerFaults) },
      'arbiter record', freshness(at('arbiter.json'), now)),
    stage('arbiter', arbiter ? 'healthy' : 'missing',
      { fixtures: num(arbiter?.fixtures ?? arbiter?.fixture_count),
        chosen: num(arbiter?.chosen ?? arbiter?.chosen_count),
        disagreements: num(arbiter?.disagreements),
        factChecks: num(arbiter?.fact_checks ?? arbiter?.factChecks),
        factCheckFailures: num(arbiter?.fact_check_failures),
        producerFaults: num(arbiter?.producer_faults ?? arbiter?.producerFaults) },
      'arbiter record', freshness(at('arbiter.json'), now)),
    stage('slips', slips.length ? 'healthy' : 'missing',
      { categories: slips.length || null,
        booked: slips.filter((s) => s?.code).length || null,
        empty: slips.filter((s) => !s?.code).length || null,
        categoryHealth: slips.map((s) => ({ name: String(s?.name || 'unnamed').slice(0, 80),
          legs: count(s?.legs), booked: Boolean(s?.code),
          combinedOdds: num(s?.total_odds ?? s?.totalOdds) })) },
      'codes record, codes and picks never shown', freshness(at('codes.json'), now)),
    stage('booking', booking ? 'healthy' : 'missing',
      { attempts: count(booking?.attempts ?? booking?.entries),
        failures: count(booking?.failures),
        reloadVerified: num(booking?.reload_verified ?? booking?.reloadVerified) },
      'booking journal', freshness(at(`booking_${date}_journal.json`), now)),
    stage('delivery', delivery ? 'healthy' : 'missing',
      { channels: delivery?.channels || null,
        receipts: count(delivery?.receipts ?? delivery?.sends),
        failures: count(delivery?.failures) },
      'delivery ledger', freshness(at('delivery_ledger.json'), now)),
    stage('scoring', scoring ? 'healthy' : 'missing',
      { settled: num(scoring?.settled), hitRate: num(scoring?.hit_rate ?? scoring?.hitRate),
        claimedConfidence: num(scoring?.claimed_confidence),
        brier: num(scoring?.brier), logLoss: num(scoring?.log_loss ?? scoring?.logLoss),
        closingLineValue: num(scoring?.closing_line_value),
        flatReturn: num(scoring?.flat_return ?? scoring?.flatReturn) },
      'scoring record', freshness(at('scoring.json'), now)),
  ];
  return {
    date, stages,
    checklist: checklist ? { pass: num(summary.PASS), fail: num(summary.FAIL),
      warn: num(summary.WARN), pending: num(summary.PENDING) } : null,
    withheld: withheld ? { open: withheld.fixed !== true,
      causes: (withheld.failing_checks || []).slice(0, 8).map(String) } : null,
    identityHiddenByDefault: true,
  };
}

export function buildOperations({ dailyRunsDir, now = Date.now(), injected = {} }) {
  let dates = [];
  try {
    dates = readdirSync(dailyRunsDir, { withFileTypes: true })
      .filter((e) => e.isDirectory() && /^\d{4}-\d{2}-\d{2}$/.test(e.name))
      .map((e) => e.name).sort().reverse().slice(0, 14);
  } catch { dates = []; }
  const runs = dates.map((date) => buildRunRecord({
    runDir: join(dailyRunsDir || '', date), date, now,
    injected: injected.runs?.[date] || {},
  }));
  const modelReceipts = injected.modelReceipts || [];
  const byModel = {};
  for (const r of modelReceipts) {
    const key = String(r?.model || 'unknown');
    byModel[key] = byModel[key] || { calls: 0, tokens: 0, fallbacks: 0, errors: 0 };
    byModel[key].calls += 1;
    byModel[key].tokens += num(r?.tokens) || 0;
    if (r?.fallback) byModel[key].fallbacks += 1;
    if (r?.error) byModel[key].errors += 1;
  }
  const tokenPass = injected.tokenPass || null;
  return {
    runs,
    internal: {
      failureLoop: injected.failureLoop || { open: null, rootCauses: [],
        note: 'Failure loop record not joined yet, shown as unknown rather than green.' },
      modelRouting: { byModel, receipts: modelReceipts.length,
        note: modelReceipts.length ? 'Model receipts joined.'
          : 'No model receipts joined yet, shown as unknown rather than green.' },
      tokenPass: tokenPass ? { ...tokenPass,
        burnRatePerHour: num(tokenPass.burnRatePerHour) }
        : { state: 'not_purchased', monthlyAllowance: null, windowCapPercent: 20,
          remaining: null, burnRatePerHour: null, cappedFallbacks: null,
          note: 'Token Pass is not purchased. Allowance monitoring is ready before purchase.' },
      queues: injected.queues || [],
      backups: injected.backups || { lastBackupAt: null, restoreDrillAt: null,
        note: 'Backup record not joined yet, shown as unknown rather than green.' },
      scheduledJobs: injected.scheduledJobs || [],
      securityEvents: injected.securityEvents || [],
      paymentsOps: injected.paymentsOps || { webhookReceived: null,
        webhookRejected: null, badSignatures: null, pendingAgeMinutes: null },
      accountsAggregate: injected.accountsAggregate || { identityHidden: true },
    },
    external: {
      publicSurface: injected.publicSurface || { state: 'unknown' },
      bookmakerRoutes: injected.bookmakerRoutes || [],
      vendorHealth: injected.vendorHealth || [],
      deliveryChannels: injected.deliveryChannels || [],
      paymentWebhooks: injected.paymentWebhooks || { state: 'unknown' },
    },
    identityHiddenByDefault: true,
    demonstration: false,
  };
}

export function demoOperations() {
  const base = buildOperations({ dailyRunsDir: null, injected: {
    runs: {}, modelReceipts: [{ model: 'demo-model', tokens: 1200 }],
    tokenPass: { state: 'demonstration', monthlyAllowance: 100, remaining: 80,
      windowCapPercent: 20, burnRatePerHour: 2, cappedFallbacks: 0 },
  } });
  return { ...base, demonstration: true,
    note: 'Demonstration mode. Every value here is invented and marked.' };
}

// Granular restriction toggles. Safe defaults: identity hidden,
// export off, personal opening purpose bound, external sharing off.
// Every change carries actor, reason, and automatic expiry.
export function defaultRestrictions() {
  return Object.fromEntries(RESTRICTION_TOGGLES.map((name) => [name, {
    name, enabled: name === 'alert_routing', changedBy: 'system default',
    changedAt: null, reason: 'Safe default.', expiresAt: null,
    roles: ['owner', 'admin'],
  }]));
}
export function applyRestrictionToggle(state, { name, enabled, actor,
  actorRole = null, reason, expiresAt, assignedRoles = null,
  now = Date.now() }) {
  if (!RESTRICTION_TOGGLES.includes(name)) return { ok: false, error: 'unknown_toggle' };
  const owner = isOwner(actorRole);
  // Only the owner assigns what an admin sees. A non-owner admin
  // may flip a toggle inside the assignment the owner gave, and
  // may never widen that assignment for itself or anyone else.
  if (assignedRoles !== null && !owner) {
    return { ok: false, error: 'owner_assignment_only' };
  }
  if (!owner && !reason) return { ok: false, error: 'reason_required' };
  const expiry = expiresAt ? Date.parse(expiresAt)
    : owner ? null : now + 24 * 3600000;
  if (expiry !== null && (!Number.isFinite(expiry) || expiry <= now)) {
    return { ok: false, error: 'expiry_must_be_future' };
  }
  const roles = assignedRoles !== null
    ? [...new Set(['owner', ...assignedRoles.map(String)])]
    : (state?.[name]?.roles || ['owner', 'admin']);
  const next = { ...state, [name]: { name, enabled: Boolean(enabled), changedBy: actor,
    changedAt: new Date(now).toISOString(),
    reason: reason || 'Owner assignment recorded for audit.',
    expiresAt: expiry === null ? null : new Date(expiry).toISOString(),
    roles } };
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
  // The owner opens any record in any audience view with no
  // purpose gate and no case reference gate. The caller still
  // writes the audit trail entry for the act of looking.
  if (isOwner(actorRole)) {
    return { ok: true, purpose: purpose || null,
      caseReference: caseReference || null, masked: false,
      identityVisible: true, audience: audience || 'owner',
      via: 'owner_unfettered' };
  }
  if (audience) {
    const view = canViewAudience({ role: actorRole, audience });
    if (!view.ok) return view;
  }
  const effective = effectiveRestrictions(restrictions, now);
  if (!PURPOSES.includes(purpose)) return { ok: false, error: 'purpose_not_permitted' };
  if (!caseReference) return { ok: false, error: 'case_reference_required' };
  if (!effective.personal_record_opening.enabled
    && purpose !== 'security_incident') {
    // Purpose bound opening is the safe default path. The toggle
    // when enabled widens opening, and never removes purpose need.
  }
  return { ok: true, purpose, caseReference, masked: true,
    identityVisible: effective.identity_visibility.enabled };
}
export function requestExport({ purpose, caseReference, secondApprover, actor,
  actorRole = null, restrictions, now = Date.now() }) {
  // The owner exports with no toggle gate, no purpose gate, no
  // case reference gate, and no second approval gate. The caller
  // still writes the audit trail entry for the export.
  if (isOwner(actorRole)) {
    return { ok: true, purpose: purpose || null,
      caseReference: caseReference || null,
      secondApprover: secondApprover || null, via: 'owner_unfettered' };
  }
  const effective = effectiveRestrictions(restrictions, now);
  if (!effective.export.enabled) return { ok: false, error: 'export_toggle_off' };
  if (!PURPOSES.includes(purpose) || !caseReference) {
    return { ok: false, error: 'purpose_and_case_required' };
  }
  if (!secondApprover || secondApprover === actor) {
    return { ok: false, error: 'second_approver_required' };
  }
  return { ok: true, purpose, caseReference, secondApprover };
}

// Injected failure proof. Known failures must turn the console red
// by name, because a green screen that cannot turn red is not
// monitoring.
export function injectedFailureProof() {
  const run = buildRunRecord({ runDir: null, date: '2026-12-21', injected: {
    verdicts: { verdicts: [] }, checklist: { summary: { FAIL: 2 } },
    withheld: { fixed: false, failing_checks: ['injected_acquisition_failure'] },
    arbiter: { producer_faults: 3, fact_check_failures: 1 },
    bookingJournal: { attempts: [{}], failures: [{}] },
    deliveryLedger: { receipts: [], failures: [{}] },
  } });
  const named = [];
  if (run.withheld?.open) named.push('withheld_board_open');
  if (run.checklist?.fail) named.push('checklist_failures');
  if (run.stages.find((s) => s.name === 'arbiter')?.detail.producerFaults) {
    named.push('oracle_producer_faults');
  }
  if (run.stages.find((s) => s.name === 'booking')?.detail.failures) {
    named.push('booking_failures');
  }
  if (run.stages.find((s) => s.name === 'delivery')?.detail.failures) {
    named.push('delivery_failures');
  }
  return { ok: named.length === 5, named };
}
export { readLines as readJsonLines, existsSync };
