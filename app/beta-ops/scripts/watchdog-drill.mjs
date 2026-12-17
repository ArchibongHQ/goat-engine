// Localhost watchdog drill (Q74 Q82). Synthetic boards only. Proves the
// semantic check fires Sev-2 on missing, stale, codeless and
// ledger-mismatch boards, notes a thin board at Sev-3, and passes a
// healthy board. No alert is sent; routing is wired at deploy.
import { boardWatchdog } from '../src/watchdog.mjs';

const now = new Date();
const iso = (hoursAgo) => new Date(now.getTime() - hoursAgo * 3_600_000).toISOString();
const healthy = {
  publishedAt: iso(1),
  codes: [{ code: 'SYNTH1' }, { code: 'SYNTH2' }, { code: 'SYNTH3' }],
  ledgerFingerprint: 'synthetic-fingerprint',
  bundleFingerprint: 'synthetic-fingerprint',
};
const cases = [
  ['healthy board', healthy, 'ok'],
  ['missing board', null, 'sev2'],
  ['stale board', { ...healthy, publishedAt: iso(30) }, 'sev2'],
  ['codeless board', { ...healthy, codes: [] }, 'sev2'],
  ['ledger mismatch', { ...healthy, bundleFingerprint: 'other' }, 'sev2'],
  ['thin board', { ...healthy, codes: [{ code: 'SYNTH1' }] }, 'sev3'],
];
let fail = 0;
for (const [name, snapshot, want] of cases) {
  const got = boardWatchdog(snapshot, { now });
  const pass = got.severity === want;
  if (!pass) fail = 1;
  console.log(`watchdog-drill: ${name} severity=${got.severity} want=${want} ${pass ? 'PASS' : 'FAIL'} ${got.problems.join('; ')}`);
}
console.log(JSON.stringify({ drill: 'localhost-synthetic', ok: fail === 0, drilledAt: now.toISOString(), scope: 'synthetic boards on localhost, no alert sent, live routing gated on deploy' }));
process.exit(fail);
