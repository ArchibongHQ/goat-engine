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
//
// Lane 4772 queue entry stacked on lane 4757: the producer had no
// operator entry, so the only command line path was the caller
// accepting a hand written evidence file, reconciliation included.
// The main below is that entry: observed file plus payments store
// file in, derived reconciliation, record out. The store is read
// only on this path; a missing store file is empty state and reads
// not proven, a corrupt store refuses by name. Lane 4786 security
// fix stacked on lane 4772: lane 4782 probe hung on FIFO observed
// and store paths and parsed a 30MB store unbounded, so both files
// must be regular files under a size cap before any blocking read.
// Named limit: the store check and the boot reload are two opens,
// so a same-folder swap between them sits inside run folder trust.
import fs from 'node:fs';
import { fileURLToPath } from 'node:url';
import { writePaystackProofRecord } from './proof-caller.mjs';
import { createPayments } from './payments.mjs';
import { createFileStore } from './store.mjs';

const MAX_OBSERVED_BYTES = 256 * 1024;
const MAX_STORE_BYTES = 16 * 1024 * 1024;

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

// Open without blocking, then judge the opened file itself: a FIFO,
// device, socket or directory refuses by name instead of hanging a
// read, and size is capped before content is parsed. Returns the
// stat, or a refusal name. Missing file is its own answer so the
// caller can keep missing observed and missing store apart. A
// refusal closes the descriptor it opened, so repeated refusals
// in one process cannot exhaust descriptors.
function checkRegularFile(path, maxBytes, names) {
  let fd;
  try {
    fd = fs.openSync(path, fs.constants.O_RDONLY | fs.constants.O_NONBLOCK);
  } catch (e) {
    return { refusal: e && e.code === 'ENOENT' ? 'missing' : names.unreadable };
  }
  let keep = false;
  try {
    const stat = fs.fstatSync(fd);
    if (!stat.isFile()) return { refusal: names.notRegular };
    if (stat.size > maxBytes) return { refusal: names.tooLarge };
    keep = true;
    return { fd, stat };
  } catch {
    return { refusal: names.unreadable };
  } finally {
    if (!keep) {
      try { fs.closeSync(fd); } catch { /* already closed */ }
    }
  }
}

// Command line entry. Prints one verdict line with the verdict and
// its reasons only, never the reference or any observed value.
// Exit codes match the caller: 0 written proven, 4 written not
// proven, 2 evidence refused, 3 record exists, 1 usage or file error.
export function main(argv, io = {}) {
  const stdout = io.stdout || ((line) => console.log(line));
  const stderr = io.stderr || ((line) => console.error(line));
  const flags = {};
  for (let i = 0; i < argv.length; i += 2) {
    if (!['--observed', '--store', '--out'].includes(argv[i])
      || argv[i + 1] === undefined || flags[argv[i]] !== undefined) {
      stderr('usage: proof-evidence --observed <path> --store <path> --out <path>');
      return 1;
    }
    flags[argv[i]] = argv[i + 1];
  }
  if (!flags['--observed'] || !flags['--store'] || !flags['--out']) {
    stderr('usage: proof-evidence --observed <path> --store <path> --out <path>');
    return 1;
  }

  const observedCheck = checkRegularFile(flags['--observed'], MAX_OBSERVED_BYTES, {
    unreadable: 'observed_unreadable',
    notRegular: 'observed_not_regular_file',
    tooLarge: 'observed_too_large',
  });
  if (observedCheck.refusal) {
    if (observedCheck.refusal === 'observed_too_large') {
      stderr('evidence_refused: observed_too_large');
      return 2;
    }
    stderr(observedCheck.refusal === 'missing'
      ? 'observed_unreadable' : observedCheck.refusal);
    return 1;
  }
  let raw;
  try {
    raw = fs.readFileSync(observedCheck.fd, 'utf8');
  } catch {
    stderr('observed_unreadable');
    return 1;
  } finally {
    fs.closeSync(observedCheck.fd);
  }
  let observed;
  try {
    observed = JSON.parse(raw);
  } catch {
    stderr('evidence_refused: observed_not_json');
    return 2;
  }

  // Read only payments over the store file: no environment, no
  // provider, placeholder secrets that sign nothing on this path.
  // Boot reload fails closed on corrupt state; refuse by name and
  // echo no store detail.
  const storeCheck = checkRegularFile(flags['--store'], MAX_STORE_BYTES, {
    unreadable: 'payments_store_unreadable',
    notRegular: 'payments_store_not_regular_file',
    tooLarge: 'payments_store_too_large',
  });
  if (storeCheck.refusal && storeCheck.refusal !== 'missing') {
    stderr(`evidence_refused: ${storeCheck.refusal}`);
    return 2;
  }
  if (storeCheck.fd !== undefined) fs.closeSync(storeCheck.fd);
  let payments;
  try {
    payments = createPayments({
      env: {},
      webhookSecret: 'proof-read-only',
      confirmSecret: 'proof-read-only',
      store: createFileStore(flags['--store']),
    });
  } catch {
    stderr('evidence_refused: payments_store_unreadable');
    return 2;
  }

  const result = recordPaystackProof({
    payments, observed, outputPath: flags['--out'],
  });
  if (!result.ok) {
    stderr(`proof_record_refused: ${result.errors.join(',')}`);
    return result.exitCode;
  }
  const reasons = result.record.verdictReasons.join(',') || 'none';
  stdout(`proof_record_written verdict=${result.record.verdict} reasons=${reasons}`);
  return result.exitCode;
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  process.exitCode = main(process.argv.slice(2));
}
