// Reconcile checklist numbering against the labelled checklist file.
// Usage: node scripts/checklist-reconcile.mjs <labelled-checklist.md> [built numbers, comma separated]
// Exit 1 on count drift, duplicate or missing numbers.
import { readFileSync } from 'node:fs';
import { reconcileChecklist, mapOngoingNumbers } from '../src/checklist-reconcile.mjs';

const path = process.argv[2];
if (!path) { console.error('usage: node scripts/checklist-reconcile.mjs <labelled-checklist.md> [89,95,...]'); process.exit(2); }
const result = reconcileChecklist(readFileSync(path, 'utf8'));
console.log(`checklist-reconcile: total=${result.total} DONE=${result.counts.DONE} BUILT=${result.counts.BUILT} BLOCKED=${result.counts.BLOCKED} DROPPED=${result.counts.DROPPED} ok=${result.ok}`);
for (const p of result.problems) console.error(`problem: ${p}`);
if (process.argv[3]) {
  const numbers = process.argv[3].split(',').map((s) => Number(s.trim()));
  for (const row of mapOngoingNumbers(result.items, numbers)) {
    console.log(`built ${row.built} = overall ${row.overall}: ${row.title.slice(0, 90)}`);
  }
}
process.exit(result.ok ? 0 : 1);
