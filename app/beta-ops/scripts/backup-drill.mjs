// Dated local backup restore drill (Q07 Q40 Q75). Synthetic data only,
// ephemeral key, prints evidence JSON. Real R2 restore is gated on deploy.
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { randomBytes } from 'node:crypto';
import { backupRestoreDrill, backupFreshness } from '../src/ops-security.mjs';

const dir = mkdtempSync(join(tmpdir(), 'goat-backup-drill-'));
const src = join(dir, 'money-tables-synthetic.json');
writeFileSync(src, JSON.stringify({ synthetic: true, rows: [{ id: 1, amountMinor: 100 }] }));
const drill = backupRestoreDrill({ sourcePath: src, workDir: dir, key: randomBytes(32) });
console.log(JSON.stringify({
  drill: 'local-synthetic', ok: drill.ok, checksumMatch: drill.checksumMatch,
  sha256: drill.sha256, restoredToDisk: Boolean(drill.restoredPath), rtoMs: drill.rtoMs, rtoScope: drill.rtoScope, drilledAt: drill.drilledAt,
  freshnessAlertExample: backupFreshness({ lastBackupAt: drill.drilledAt }).alert,
  targets: { rpoMoneyTables: '1h', rtoBeta: '4h' },
}, null, 2));
process.exit(drill.ok ? 0 : 1);
