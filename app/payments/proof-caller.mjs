// Paystack proof caller, lane 4641 (28 Dec 2026), stacked on lane 4634.
//
// The deterministic caller for the lane 4634 proof record builder. A
// proof run gathers its dated evidence behind owner gates; this module
// only validates that evidence through the builder and keeps the
// record on disk. It makes no provider call, reads no credential and
// no environment, and reads no clock: recorded times come from the
// evidence itself, so a step with no dated evidence did not happen.
//
// The record is written once and never overwritten. An exclusive temp
// file in the target folder is fsynced, then hard linked to the final
// name. The link fails if the final name already exists, so an
// earlier proof record, or a planted symlink or hardlink at the
// output path, is never written through. A not proven run is still
// written, because a failed proof is evidence too.
//
// Exit codes: 0 written and paid proven, 4 written and not proven,
// 2 evidence refused, 3 output already exists, 1 usage or file error.
import fs from 'node:fs';
import path from 'node:path';
import { randomBytes } from 'node:crypto';
import { fileURLToPath } from 'node:url';
import { buildPaystackProofRecord } from './proof-record.mjs';

const MAX_EVIDENCE_BYTES = 256 * 1024;

// Build the record from evidence and keep it at outputPath exactly
// once. Refused evidence writes nothing and echoes no refused value.
export function writePaystackProofRecord({ evidence, outputPath } = {}) {
  if (typeof outputPath !== 'string' || outputPath.length === 0) {
    return { ok: false, exitCode: 1, errors: ['output_path_invalid'] };
  }
  const built = buildPaystackProofRecord(evidence);
  if (!built.ok) return { ok: false, exitCode: 2, errors: built.errors };

  const dir = path.dirname(path.resolve(outputPath));
  const tempPath = path.join(
    dir,
    `.proof-record-${process.pid}-${randomBytes(6).toString('hex')}.tmp`,
  );
  let fd;
  let publishing = false;
  try {
    fd = fs.openSync(tempPath, 'wx', 0o600);
    fs.writeFileSync(fd, `${JSON.stringify(built.record, null, 2)}\n`);
    fs.fsyncSync(fd);
    fs.closeSync(fd);
    fd = undefined;
    // Hard link is the no-clobber publish: it fails with EEXIST when
    // the final name is taken, including by a planted link.
    publishing = true;
    fs.linkSync(tempPath, outputPath);
  } catch (error) {
    if (fd !== undefined) fs.closeSync(fd);
    if (publishing && error && error.code === 'EEXIST') {
      return { ok: false, exitCode: 3, errors: ['proof_record_exists'] };
    }
    return { ok: false, exitCode: 1, errors: ['proof_record_write_failed'] };
  } finally {
    try { fs.unlinkSync(tempPath); } catch { /* already gone */ }
  }
  return {
    ok: true,
    exitCode: built.record.verdict === 'paid_proven' ? 0 : 4,
    record: built.record,
  };
}

// Command line caller. Prints one verdict line with the verdict and
// its reasons only, never the reference or any evidence value.
export function main(argv, io = {}) {
  const stdout = io.stdout || ((line) => console.log(line));
  const stderr = io.stderr || ((line) => console.error(line));
  const flags = {};
  for (let i = 0; i < argv.length; i += 2) {
    if (!['--evidence', '--out'].includes(argv[i]) || argv[i + 1] === undefined) {
      stderr('usage: proof-caller --evidence <path> --out <path>');
      return 1;
    }
    flags[argv[i]] = argv[i + 1];
  }
  if (!flags['--evidence'] || !flags['--out']) {
    stderr('usage: proof-caller --evidence <path> --out <path>');
    return 1;
  }

  let raw;
  try {
    const stat = fs.statSync(flags['--evidence']);
    if (stat.size > MAX_EVIDENCE_BYTES) {
      stderr('evidence_refused: evidence_too_large');
      return 2;
    }
    raw = fs.readFileSync(flags['--evidence'], 'utf8');
  } catch {
    stderr('evidence_unreadable');
    return 1;
  }
  let evidence;
  try {
    evidence = JSON.parse(raw);
  } catch {
    stderr('evidence_refused: evidence_not_json');
    return 2;
  }

  const result = writePaystackProofRecord({ evidence, outputPath: flags['--out'] });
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
