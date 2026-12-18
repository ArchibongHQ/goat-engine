// Regenerates eval/q45-cases.json deterministically from repo
// fixtures. Offline, no model calls. Run: node scripts/generate-q45-cases.mjs
import { writeFileSync } from "node:fs";
import { buildQ45Cases, Q45_META } from "../src/q45-cases.mjs";

const cases = buildQ45Cases();
const doc = {
  ...Q45_META,
  caseCount: cases.length,
  reviewedCount: cases.filter((c) => c.reviewed).length,
  cases,
};
const out = new URL("../eval/q45-cases.json", import.meta.url);
writeFileSync(out, `${JSON.stringify(doc, null, 1)}\n`);
console.log(`wrote ${cases.length} Q45 cases, reviewed ${doc.reviewedCount}`);
