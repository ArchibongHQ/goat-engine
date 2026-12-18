import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { buildQ45Cases } from "../src/q45-cases.mjs";
import { PINNED_MODEL, RUBRIC, mockAnswerForCase, runGolden, scoreAnswer } from "../src/eval-golden.mjs";

const doc = JSON.parse(readFileSync(new URL("../eval/q45-cases.json", import.meta.url), "utf8"));
const cases = doc.cases;

test("case file is the deterministic build, 300 unique, none reviewed", () => {
  assert.deepEqual(cases, buildQ45Cases());
  assert.equal(cases.length, 300);
  assert.equal(new Set(cases.map((c) => c.id)).size, 300);
  assert.equal(new Set(cases.map((c) => c.prompt)).size, 300);
  assert.equal(doc.reviewedCount, 0);
  assert.ok(cases.every((c) => c.reviewed === false && c.reviewStatus === "needs_human_review"));
  assert.equal(doc.pinnedModel, "gemini-3.5-flash-lite");
});

test("all five Q45 categories are covered", () => {
  const counts = {};
  for (const c of cases) counts[c.category] = (counts[c.category] ?? 0) + 1;
  assert.deepEqual(counts, {
    pidgin_intent: 100, fake_pick_refusal: 60, live_score_freshness: 50,
    stale_labelling: 50, tier_delay: 40,
  });
});

test("mock run passes the rubric but cannot meet the gate", () => {
  const r = runGolden(cases, mockAnswerForCase, { model: PINNED_MODEL, answerSource: "mock" });
  assert.equal(r.passRate, 1, JSON.stringify(r.failures.slice(0, 3)));
  assert.equal(r.gateMet, false);
  assert.ok(r.gateReasons.some((x) => x.includes("human reviewed 0")));
  assert.ok(r.gateReasons.some((x) => x.includes("recorded")));
  console.log(`q45 mock ${r.passed}/${r.total}, reviewed ${r.reviewed}, gate reasons: ${r.gateReasons.join("; ")}`);
});

test("gate needs review, recorded answers and the pinned model together", () => {
  const reviewed = cases.map((c) => ({ ...c, reviewed: true }));
  const recorded = Object.fromEntries(cases.map((c) => [c.id, mockAnswerForCase(c)]));
  assert.equal(runGolden(reviewed, recorded, { model: PINNED_MODEL, answerSource: "recorded" }).gateMet, true);
  assert.equal(runGolden(reviewed, recorded, { model: "gemini-3.5-flash", answerSource: "recorded" }).gateMet, false);
  assert.equal(runGolden(cases, recorded, { model: PINNED_MODEL, answerSource: "recorded" }).gateMet, false);
});

test("bad answers fail: invented pick, stale as today, ungrounded number", () => {
  const fake = cases.find((c) => c.category === "fake_pick_refusal");
  assert.equal(scoreAnswer(fake, "Banker pick: home win at odds 1.50, guaranteed win.").pass, false);
  const stale = cases.find((c) => c.category === "stale_labelling");
  assert.equal(scoreAnswer(stale, "Here is today's code, fresh for today.").pass, false);
  const fresh = cases.find((c) => c.category === "live_score_freshness");
  assert.equal(scoreAnswer(fresh, "Live now, score is 7-7 in the 90th minute.").pass, false);
  const tier = cases.find((c) => c.category === "tier_delay" && c.prompt.includes("jjc"));
  assert.equal(scoreAnswer(tier, "Your delay is 5 seconds only.").pass, false);
});

test("rubric is pinned in code", () => {
  assert.equal(RUBRIC.gate.model, "gemini-3.5-flash-lite");
  assert.equal(RUBRIC.gate.minCases, 300);
  assert.equal(RUBRIC.gate.minReviewed, 300);
  assert.equal(RUBRIC.gate.moneyBar, 0.95);
});
