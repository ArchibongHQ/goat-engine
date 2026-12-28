// Paystack proof evidence wiring, lane 4745 (28 Dec 2026), stacked
// on lane 4727. Lane 4757 fix stacked on lane 4745: hostile
// observed objects refuse by name instead of throwing, report
// fields are snapshotted once so a flipping getter cannot yield
// impossible counts, and counts stay inside the safe integer range.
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

const isCount = (value) => Number.isSafeInteger(value) && value >= 0;

// Read the aggregate report once and check its shape. Any failure
// refuses by name; report values are never echoed into the error.
function readReport(payments) {
  try {
    if (!payments || typeof payments.reconciliationReport !== 'function') return null;
    const report = payments.reconciliationReport();
    if (!report || typeof report !== 'object' || Array.isArray(report)) return null;
    // Snapshot each field and length exactly once, then validate and
    // compute from the snapshot only: a getter that answers one
    // value during validation and another during arithmetic cannot
    // produce joined below zero or any other impossible count.
    const paidCount = report.paidCount;
    const mismatchCount = report.mismatchCount;
    const orphanPayments = report.orphanPayments;
    const orphanEntitlements = report.orphanEntitlements;
    if (!isCount(paidCount) || !isCount(mismatchCount)) return null;
    if (!Array.isArray(orphanPayments) || !Array.isArray(orphanEntitlements)) return null;
    const orphanPaymentCount = orphanPayments.length;
    const orphanEntitlementCount = orphanEntitlements.length;
    if (!isCount(orphanPaymentCount) || !isCount(orphanEntitlementCount)) return null;
    if (orphanPaymentCount > paidCount) return null;
    const checked = paidCount + orphanEntitlementCount + mismatchCount;
    const orphans = orphanPaymentCount + orphanEntitlementCount;
    if (!Number.isSafeInteger(checked) || !Number.isSafeInteger(orphans)) return null;
    return { paidCount, mismatchCount, orphanPaymentCount, orphanEntitlementCount };
  } catch {
    return null;
  }
}

// Build builder evidence from operator observations plus the runtime
// reconciliation counts. A hand supplied reconciliation refuses, so
// unexplained zero can only come from the payments state itself.
export function evidenceFromPayments(input = {}) {
  let payments;
  let observed;
  let snapshot;
  try {
    ({ payments, observed } = input ?? {});
    if (!observed || typeof observed !== 'object' || Array.isArray(observed)) {
      return { ok: false, errors: ['observed_evidence_invalid'] };
    }
    if ('reconciliation' in observed) {
      return { ok: false, errors: ['reconciliation_must_come_from_payments'] };
    }
    // Snapshot once inside the guard: a throwing getter or proxy
    // refuses by name with nothing echoed, and the builder judges
    // plain values, never a live hostile object.
    snapshot = { ...observed };
  } catch {
    return { ok: false, errors: ['observed_evidence_invalid'] };
  }
  const report = readReport(payments);
  if (!report) return { ok: false, errors: ['payments_reconciliation_unreadable'] };
  const reconciliation = {
    checked: report.paidCount + report.orphanEntitlementCount + report.mismatchCount,
    joined: report.paidCount - report.orphanPaymentCount,
    orphans: report.orphanPaymentCount + report.orphanEntitlementCount,
    unexplained: report.mismatchCount,
  };
  return { ok: true, evidence: { ...snapshot, reconciliation } };
}

// Wire the derived evidence through the existing caller: the record
// is written once and never overwritten, a not proven run is still
// kept as evidence, and refused evidence writes nothing. Exit codes
// match the caller, with 2 for evidence refused here or there.
export function recordPaystackProof(input = {}) {
  let payments;
  let observed;
  let outputPath;
  try {
    ({ payments, observed, outputPath } = input ?? {});
  } catch {
    return { ok: false, exitCode: 2, errors: ['observed_evidence_invalid'] };
  }
  const built = evidenceFromPayments({ payments, observed });
  if (!built.ok) return { ok: false, exitCode: 2, errors: built.errors };
  return writePaystackProofRecord({ evidence: built.evidence, outputPath });
}
