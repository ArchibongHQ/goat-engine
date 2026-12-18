// Q50 token ceilings, targeted cover for the parts the band test in
// ai-security.test.mjs does not reach: estimateTokens, the ceiling
// table shape, the session-ceiling refusal, exact-boundary admission,
// and the remaining/newSession bookkeeping. Local logic only.
import { test } from "node:test";
import assert from "node:assert/strict";
import { TIER_CEILINGS, TokenBudget, estimateTokens } from "../src/tokens.mjs";

test("Q50 estimateTokens rounds up at four chars per token, empty is zero", () => {
  assert.equal(estimateTokens(""), 0);
  assert.equal(estimateTokens(null), 0);
  assert.equal(estimateTokens(undefined), 0);
  assert.equal(estimateTokens("abcd"), 1);
  assert.equal(estimateTokens("abcde"), 2);
  assert.equal(estimateTokens("a".repeat(41)), 11);
});

test("Q50 ceiling table is frozen and every tier nests output inside session inside daily", () => {
  assert.equal(Object.isFrozen(TIER_CEILINGS), true);
  const tiers = Object.values(TIER_CEILINGS);
  assert.ok(tiers.length >= 2);
  for (const c of tiers) {
    assert.ok(c.maxOutputTokens < c.sessionTokens);
    assert.ok(c.sessionTokens < c.dailyTokens);
  }
  const daily = tiers.map((c) => c.dailyTokens);
  assert.deepEqual(daily, [...daily].sort((a, b) => a - b));
});

test("Q50 session ceiling refuses with its own reason before the daily ceiling bites", () => {
  const budget = new TokenBudget("jjc");
  budget.record(1_600);
  const check = budget.check("", 500);
  assert.equal(check.ok, false);
  assert.equal(check.reason, "session-ceiling");
  assert.equal(check.degrade, "template");
  assert.equal(check.total, 500);
});

test("Q50 a check landing exactly on the session ceiling is admitted, one token over is not", () => {
  const budget = new TokenBudget("free_trial");
  budget.record(500);
  assert.equal(budget.check("", 300).ok, true);
  budget.record(1);
  const over = budget.check("", 300);
  assert.equal(over.ok, false);
  assert.equal(over.reason, "session-ceiling");
});

test("Q50 check prices the prompt and keeps a below-cap output request, without recording spend", () => {
  const budget = new TokenBudget("free_trial");
  const before = budget.remaining();
  const check = budget.check("abcd", 10);
  assert.equal(check.ok, true);
  assert.equal(check.cappedOutput, 10);
  assert.equal(check.total, 11);
  assert.deepEqual(budget.remaining(), before);
});

test("Q50 remaining floors at zero and newSession resets the session, not the day", () => {
  const budget = new TokenBudget("free_trial");
  budget.record(700);
  budget.newSession();
  assert.deepEqual(budget.remaining(), { daily: 1_300, session: 800 });
  assert.equal(budget.check("", 300).ok, true);
  budget.record(99_999);
  assert.deepEqual(budget.remaining(), { daily: 0, session: 0 });
});
