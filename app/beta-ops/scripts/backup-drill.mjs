// Dated local backup restore drill (Q07 Q40 Q75). Synthetic data only,
// ephemeral key, prints evidence JSON. Real R2 restore is gated on deploy.
import { existsSync, mkdtempSync, realpathSync, writeFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { randomBytes } from 'node:crypto';
import { fileURLToPath } from 'node:url';
import { backupRestoreDrill, backupFreshness } from '../src/ops-security.mjs';

// The printed evidence is the gate, not decoration. Every field that
// claims a restore worked must agree, or the verdict fails: a checksum
// mismatch, a restore that never reached disk, a temp dir left behind,
// or a freshness check that alerts on a fresh backup (or stays quiet
// on a stale one) cannot ride out under ok true.
export function drillVerdict(evidence, now = Date.now()) {
  if (!evidence || typeof evidence !== 'object' || Array.isArray(evidence)) {
    return { ok: false, problems: ['drill evidence missing or not an object'] };
  }
  const problems = [];
  if (evidence.drill !== 'local-synthetic') problems.push('drill label is not local-synthetic');
  if (evidence.ok !== true) problems.push('drill did not report ok');
  if (!Number.isInteger(evidence.rows) || evidence.rows <= 0) problems.push('rows is not a positive count');
  if (evidence.checksumMatch !== true) problems.push('checksum did not match');
  if (!/^[0-9a-f]{64}$/.test(evidence.sha256 ?? '')) problems.push('sha256 is not a digest');
  if (evidence.restoredToDisk !== true) problems.push('restore did not reach disk');
  if (!Number.isFinite(evidence.rtoMs) || evidence.rtoMs < 0) problems.push('rtoMs is not a measured duration');
  if (evidence.tempDirCleaned !== true) problems.push('temp dir was not cleaned');
  if (evidence.freshnessAlertFresh !== false) problems.push('freshness check alerts on a fresh backup');
  if (evidence.freshnessAlertStale26h !== true) problems.push('freshness check stays quiet on a stale backup');
  const drilledAt = Date.parse(evidence.drilledAt ?? '');
  if (!Number.isFinite(drilledAt)) problems.push('drilledAt is not a date');
  else if (drilledAt > now + 5 * 60_000) problems.push('drilledAt is in the future');
  else if (drilledAt < now - 3_600_000) problems.push('drill evidence is stale');
  return { ok: problems.length === 0, problems };
}

function main() {
  if (process.argv.length > 2) {
    console.error('usage: node app/beta-ops/scripts/backup-drill.mjs');
    process.exit(2);
  }
  const dir = mkdtempSync(join(tmpdir(), 'goat-backup-drill-'));
  let drill;
  let restoredToDisk = false;
  let failure;
  try {
    const src = join(dir, 'money-tables-synthetic.json');
    const rows = Array.from({ length: 500 }, (_, i) => ({ id: i + 1, amountMinor: 100 + i }));
    writeFileSync(src, JSON.stringify({ synthetic: true, rows }));
    drill = backupRestoreDrill({ sourcePath: src, workDir: dir, key: randomBytes(32) });
    restoredToDisk = Boolean(drill.restoredPath) && existsSync(drill.restoredPath);
  } catch (err) {
    failure = err;
  } finally {
    // Source, ciphertext and restored plaintext never outlive the drill.
    rmSync(dir, { recursive: true, force: true });
  }
  if (failure) {
    console.error(`backup-drill: drill failed (${failure.code || failure.message})`);
    process.exit(1);
  }
  const evidence = {
    drill: 'local-synthetic', ok: drill.ok, rows: 500, checksumMatch: drill.checksumMatch,
    sha256: drill.sha256, restoredToDisk, rtoMs: drill.rtoMs, rtoScope: drill.rtoScope, drilledAt: drill.drilledAt,
    // Verified after cleanup, never asserted: plaintext left in tmp
    // is a failed drill even when the restore itself worked.
    tempDirCleaned: !existsSync(dir),
    freshnessAlertFresh: backupFreshness({ lastBackupAt: drill.drilledAt }).alert,
    freshnessAlertStale26h: backupFreshness({ lastBackupAt: new Date(Date.parse(drill.drilledAt) - 26 * 3_600_000).toISOString(), now: new Date(drill.drilledAt) }).alert,
    targets: { rpoMoneyTables: '1h', rtoBeta: '4h' },
  };
  const verdict = drillVerdict(evidence);
  console.log(JSON.stringify({ ...evidence, ok: verdict.ok, problems: verdict.problems }, null, 2));
  process.exit(verdict.ok ? 0 : 1);
}

// Compare real paths so invoking through a symlink still runs the
// drill, and importing the verdict in a test runs nothing.
const isMain = (() => {
  if (!process.argv[1]) return false;
  try {
    return realpathSync(process.argv[1]) === realpathSync(fileURLToPath(import.meta.url));
  } catch {
    return false;
  }
})();

if (isMain) main();
