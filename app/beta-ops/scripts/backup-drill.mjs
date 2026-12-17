// Dated local backup restore drill (Q07 Q40 Q75). Synthetic data only,
// ephemeral key, prints evidence JSON. Real R2 restore is gated on deploy.
import { mkdtempSync, writeFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { randomBytes } from 'node:crypto';
import { backupRestoreDrill, backupFreshness } from '../src/ops-security.mjs';

const dir = mkdtempSync(join(tmpdir(), 'goat-backup-drill-'));
let drill;
try {
  const src = join(dir, 'money-tables-synthetic.json');
  const rows = Array.from({ length: 500 }, (_, i) => ({ id: i + 1, amountMinor: 100 + i }));
  writeFileSync(src, JSON.stringify({ synthetic: true, rows }));
  drill = backupRestoreDrill({ sourcePath: src, workDir: dir, key: randomBytes(32) });
} finally {
  // Source, ciphertext and restored plaintext never outlive the drill.
  rmSync(dir, { recursive: true, force: true });
}
console.log(JSON.stringify({
  drill: 'local-synthetic', ok: drill.ok, rows: 500, checksumMatch: drill.checksumMatch,
  sha256: drill.sha256, restoredToDisk: Boolean(drill.restoredPath), rtoMs: drill.rtoMs, rtoScope: drill.rtoScope, drilledAt: drill.drilledAt,
  tempDirCleaned: true,
  freshnessAlertFresh: backupFreshness({ lastBackupAt: drill.drilledAt }).alert,
  freshnessAlertStale26h: backupFreshness({ lastBackupAt: new Date(Date.parse(drill.drilledAt) - 26 * 3_600_000).toISOString(), now: new Date(drill.drilledAt) }).alert,
  targets: { rpoMoneyTables: '1h', rtoBeta: '4h' },
}, null, 2));
process.exit(drill.ok ? 0 : 1);
