// Paystack proof evidence wiring, lane 4745 (28 Dec 2026), stacked
// on lane 4727.
//
// The proof record builder (proof-record.mjs) and its caller
// (proof-caller.mjs) had no producer, so a proof run operator hand
// wrote every count in the evidence file, including reconciliation
// unexplained zero. That is the claim the record exists to check, so
// hand written counts could agree with themselves and prove nothing
// about the payments state.
//
// This module is the producer. The operator supplies only dated
// observations: recorded time, key mode, reference, tier, amount,
// verify status, grant count, dated steps, and the optional ping,
// readiness, webhook, replay, forgery, refund, dispute and mail
// observations. Reconciliation is derived here from
// payments.reconciliationReport(), never accepted from the operator:
// checked is paid rows plus orphan entitlements plus mismatches,
// joined is paid rows that are not orphan payments, orphans is
// orphan payments plus orphan entitlements, and unexplained is the
// mismatch count. Joined plus orphans plus unexplained equals
// checked by construction, which is the record invariant.
//
// Named limits: the runtime report is aggregate, so it cannot prove
// the named reference itself is a joined row; that stays an operator
// observation. The counts cover every paid row in the store, so a
// proof run on a store carrying older orphan or mismatch rows reads
// not proven until those rows are explained. That is the honest
// reading, not a defect to route around.
//
// No provider call, no credential, no environment and no clock is
// read here. Recorded times come from the observations, and no
// verify success is invented: observed fields pass through untouched
// for the builder to judge, unknown fields included.
import { writePaystackProofRecord } from './proof-caller.mjs';

const isCount = (value) => Number.isInteger(value) && value >= 0;

// Read the aggregate report once and check its shape. Any failure
// refuses by name; report values are never echoed into the error.
function readReport(payments) {
  try {
    if (!payments || typeof payments.reconciliationReport !== 'function') return null;
    const report = payments.reconciliationReport();
    if (!report || typeof report !== 'object' || Array.isArray(report)) return null;
    if (!isCount(report.paidCount) || !isCount(report.mismatchCount)) return null;
    if (!Array.isArray(report.orphanPayments)
      || !Array.isArray(report.orphanEntitlements)) return null;
    if (report.orphanPayments.length > report.paidCount) return null;
    return report;
  } catch {
    return null;
  }
}

// Build builder evidence from operator observations plus the runtime
// reconciliation counts. A hand supplied reconciliation refuses, so
// unexplained zero can only come from the payments state itself.
export function evidenceFromPayments({ payments, observed } = {}) {
  if (!observed || typeof observed !== 'object' || Array.isArray(observed)) {
    return { ok: false, errors: ['observed_evidence_invalid'] };
  }
  if ('reconciliation' in observed) {
    return { ok: false, errors: ['reconciliation_must_come_from_payments'] };
  }
  const report = readReport(payments);
  if (!report) return { ok: false, errors: ['payments_reconciliation_unreadable'] };
  const orphans = report.orphanPayments.length + report.orphanEntitlements.length;
  const reconciliation = {
    checked: report.paidCount + report.orphanEntitlements.length + report.mismatchCount,
    joined: report.paidCount - report.orphanPayments.length,
    orphans,
    unexplained: report.mismatchCount,
  };
  return { ok: true, evidence: { ...observed, reconciliation } };
}

// Wire the derived evidence through the existing caller: the record
// is written once and never overwritten, a not proven run is still
// kept as evidence, and refused evidence writes nothing. Exit codes
// match the caller, with 2 for evidence refused here or there.
export function recordPaystackProof({ payments, observed, outputPath } = {}) {
  const built = evidenceFromPayments({ payments, observed });
  if (!built.ok) return { ok: false, exitCode: 2, errors: built.errors };
  return writePaystackProofRecord({ evidence: built.evidence, outputPath });
}
