import { test } from "node:test";
import assert from "node:assert/strict";
import { buildScorecard, renderScorecardMarkdown } from "../src/scorecard.mjs";

const GOOD = { crashFreePct: 99.9, sev1OpenDays: 14, unresolvedPaymentMismatches: 0, medianPaymentToFirstCodeMin: 4, supportInWindowPct: 97, auditCoveragePct: 100, injectionSuitePct: 100, restoreDrillAgeDays: 7 };

test("all metrics passing gives GO", () => {
  const card = buildScorecard(GOOD);
  assert.equal(card.verdict, "GO");
  assert.deepEqual(card.blockers, []);
});

test("missing metric is unknown and blocks exit", () => {
  const { restoreDrillAgeDays, ...rest } = GOOD;
  const card = buildScorecard(rest);
  assert.equal(card.verdict, "NO-GO");
  assert.deepEqual(card.blockers, ["restoreDrillAgeDays"]);
});

test("failing metric blocks and markdown renders verdict", () => {
  const card = buildScorecard({ ...GOOD, unresolvedPaymentMismatches: 2 });
  assert.equal(card.verdict, "NO-GO");
  assert.match(renderScorecardMarkdown(card, "15 Dec 2026 WAT"), /Verdict: NO-GO/);
});
