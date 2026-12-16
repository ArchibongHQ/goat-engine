import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { scoreIntentSet, checkNumericGrounding, placeholderRouter } from "../src/eval.mjs";

const { cases } = JSON.parse(readFileSync(new URL("../eval/pidgin-test-set.json", import.meta.url), "utf8"));

test("seed Pidgin set scores with money bar reported", () => {
  const r = scoreIntentSet(cases, placeholderRouter);
  assert.equal(r.total, cases.length);
  assert.ok(r.moneyTotal > 0);
  assert.equal(typeof r.moneyBarMet, "boolean");
  console.log(`pidgin seed accuracy ${r.passed}/${r.total}, money ${r.moneyAccuracy}`);
});

test("perfect router scores 100 percent and meets money bar", () => {
  const byText = new Map(cases.map((c) => [c.utterance, c.intent]));
  const r = scoreIntentSet(cases, (u) => byText.get(u));
  assert.equal(r.accuracy, 1);
  assert.equal(r.moneyBarMet, true);
});

test("numeric grounding blocks invented numbers", () => {
  assert.equal(checkNumericGrounding("Odds are 2.50 today", ["slip odds 2.50"]).ok, true);
  const bad = checkNumericGrounding("Win chance is 87 percent", ["slip odds 2.50"]);
  assert.equal(bad.ok, false);
  assert.deepEqual(bad.ungrounded, ["87"]);
});
