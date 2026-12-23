// ARCH-032: delivery numbers computed from records, not hand totals.
// Records shape:
// {
//   "windowDays": 28,
//   "deploys": [{ "id": "d1", "commitAt": "...", "deployedAt": "...",
//                 "failed": false }],
//   "incidents": [{ "id": "i1", "detectedAt": "...", "restoredAt": "..." }],
//   "escapedDefects": [{ "id": "e1", "foundAt": "...", "severity": "high" }]
// }
// An empty list is a measurement of zero events in the window. A missing
// list or a missing window is not measured and prints as null with a
// reason. Merges are not deploys and are never counted here.
// Usage: node scripts/audit-wave3/delivery-metrics.mjs <records.json>
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { doraMetrics } from '../../app/beta-ops/src/ops-security.mjs';

const hours = (from, to) => (Date.parse(to) - Date.parse(from)) / 3600e3;
const median = (xs) => {
  if (!xs.length) return null;
  const sorted = [...xs].sort((a, b) => a - b);
  const mid = Math.floor(sorted.length / 2);
  return sorted.length % 2 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
};

export function deliveryMetrics(records = {}) {
  const errors = [];
  const durations = (rows, fromKey, toKey, kind) => {
    const out = [];
    for (const row of rows || []) {
      const value = hours(row[fromKey], row[toKey]);
      if (!Number.isFinite(value)) errors.push(`${kind} ${row.id || '?'}: unparseable timestamp`);
      else if (value < 0) errors.push(`${kind} ${row.id || '?'}: ends before it starts`);
      else out.push(value);
    }
    return out;
  };
  const hasWindow = Number.isFinite(records.windowDays) && records.windowDays > 0;
  const deploys = Array.isArray(records.deploys) ? records.deploys : null;
  const incidents = Array.isArray(records.incidents) ? records.incidents : null;
  const escaped = Array.isArray(records.escapedDefects) ? records.escapedDefects : null;
  const lead = deploys ? durations(deploys, 'commitAt', 'deployedAt', 'deploy') : [];
  const restore = incidents ? durations(incidents, 'detectedAt', 'restoredAt', 'incident') : [];
  const base = doraMetrics({
    deploys: deploys ? deploys.length : 0,
    days: hasWindow ? records.windowDays : 0,
    leadTimeHours: lead,
    changeFailures: deploys ? deploys.filter((d) => d.failed).length : 0,
    restoreHours: restore,
  });
  const notMeasured = (what) => `${what} not measured: no record list or no window was supplied`;
  return {
    windowDays: hasWindow ? records.windowDays : null,
    deployCount: deploys ? deploys.length : null,
    deployFrequencyPerWeek: deploys && hasWindow ? base.deployFrequencyPerWeek : null,
    leadTimeHoursAvg: lead.length ? base.leadTimeHoursAvg : null,
    leadTimeHoursMedian: median(lead),
    changeFailureRate: deploys && deploys.length ? base.changeFailureRate : null,
    incidentCount: incidents ? incidents.length : null,
    restoreHoursAvg: restore.length ? base.restoreHoursAvg : null,
    restoreHoursMedian: median(restore),
    escapedDefectCount: escaped ? escaped.length : null,
    escapedBySeverity: escaped
      ? Object.fromEntries([...new Set(escaped.map((e) => e.severity || 'unrated'))]
          .map((s) => [s, escaped.filter((e) => (e.severity || 'unrated') === s).length]))
      : null,
    reasons: [
      ...(deploys && hasWindow ? [] : [notMeasured('deploy frequency')]),
      ...(lead.length ? [] : ['lead time not measured: no deploy carries both commit and deploy times']),
      ...(restore.length ? [] : ['restore time not measured: no incident carries both detect and restore times']),
      ...(escaped ? [] : [notMeasured('escaped defects')]),
    ],
    errors,
  };
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const path = process.argv[2];
  if (!path) { console.error('usage: node scripts/audit-wave3/delivery-metrics.mjs <records.json>'); process.exit(2); }
  const result = deliveryMetrics(JSON.parse(readFileSync(path, 'utf8')));
  console.log(JSON.stringify(result, null, 2));
  process.exitCode = result.errors.length ? 1 : 0;
}
