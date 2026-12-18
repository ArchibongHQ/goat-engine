import { test } from "node:test";
import assert from "node:assert/strict";
import { scoreIntentSet, checkNumericGrounding, placeholderRouter } from "../src/eval.mjs";

const good = { id: "c1", intent: "billing", money: true, utterance: "How much?" };

test("garbage cases cannot score a perfect money bar", () => {
  assert.throws(() => scoreIntentSet([{ id: "x" }], () => undefined), /case 1/);
  assert.throws(() => scoreIntentSet([{ ...good, money: "false" }], () => "billing"), /money/);
  assert.throws(() => scoreIntentSet([good, { ...good }], () => "billing"), /duplicate/);
  assert.throws(() => scoreIntentSet([{ ...good, utterance: "  " }], () => "billing"), /utterance/);
  assert.throws(() => scoreIntentSet([good], "billing"), /route/);
});

test("no money evidence does not meet the money bar", () => {
  const r = scoreIntentSet([{ ...good, money: false }], () => "billing");
  assert.equal(r.moneyTotal, 0);
  assert.equal(r.moneyAccuracy, null);
  assert.equal(r.moneyBarMet, false);
});

test("a router returning no intent fails the case, never passes it", () => {
  for (const got of [undefined, null, "", 42]) {
    const r = scoreIntentSet([good], () => got);
    assert.equal(r.passed, 0);
    assert.equal(r.moneyBarMet, false);
    assert.equal(r.failures.length, 1);
  }
});

test("numeric grounding rejects bad shapes instead of reading them as clean", () => {
  assert.equal(checkNumericGrounding(null, []).ok, false);
  assert.equal(checkNumericGrounding("odds 2.50", "odds 2.50").ok, false);
  assert.equal(checkNumericGrounding("odds 2.50", [null]).ok, false);
  assert.equal(checkNumericGrounding("odds 2.50", [{ odds: 2.5 }]).ok, false);
});

test("numeric grounding compares values, sign included", () => {
  assert.equal(checkNumericGrounding("odds 2.5", ["odds 2.50"]).ok, true);
  assert.equal(checkNumericGrounding("stake 1000", ["stake 1,000.00"]).ok, true);
  assert.equal(checkNumericGrounding("change -5", ["change 5"]).ok, false);
  assert.equal(checkNumericGrounding("chance .5", ["chance 5"]).ok, false);
  assert.deepEqual(checkNumericGrounding("win 87", ["odds 2.50"]).ungrounded, ["87"]);
});

test("placeholder router only routes real text", () => {
  assert.equal(placeholderRouter({ toString: () => "pay now" }), "unknown");
  assert.equal(placeholderRouter(null), "unknown");
  assert.equal(placeholderRouter(""), "unknown");
  assert.equal(placeholderRouter("How much?"), "billing");
});
