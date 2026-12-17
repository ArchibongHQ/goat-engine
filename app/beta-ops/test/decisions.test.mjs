import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import {
  DECISIONS, BETA_SCOPE, basketballTrigger, xgLabel, deliveryOrderValid,
} from "../src/decisions.mjs";

const root = new URL("../../..", import.meta.url).pathname;
const read = (p) => readFileSync(root + p, "utf8");

test("all seven decision items are decided, none left as a decision blocker", () => {
  assert.equal(DECISIONS.length, 7);
  assert.deepEqual(DECISIONS.map((d) => d.id),
    ["xG", "Q11", "Q12", "Q18", "Q21", "Q66", "Q118"]);
  for (const d of DECISIONS) {
    assert.equal(d.status, "approved");
    assert.ok(d.nextBlocker && d.nextBlocker !== "Peter decision", d.id);
  }
});

test("Q11 beta cut: live scores in day one, rest deferred", () => {
  assert.ok(BETA_SCOPE.inBeta.includes("live scores"));
  for (const x of ["audio", "community", "direct X posting", "heavy strategy search"])
    assert.ok(BETA_SCOPE.deferred.includes(x), x);
  assert.ok(!BETA_SCOPE.deferred.includes("live scores"));
});

test("Q18 basketball only after 30 scored days positive CLV, fitted, licensed", () => {
  assert.equal(basketballTrigger({ scoredDays: 29, clvPositive: true, calibrationFitted: true, licensedSource: true }).met, false);
  assert.equal(basketballTrigger({ scoredDays: 30, clvPositive: false, calibrationFitted: true, licensedSource: true }).met, false);
  assert.equal(basketballTrigger({ scoredDays: 30, clvPositive: true, calibrationFitted: true, licensedSource: true }).met, true);
  assert.equal(basketballTrigger({}).met, false);
});

test("xG is honest shadow: no paid credit, absent data never invented", () => {
  assert.match(xgLabel(0, 40), /Not publicly available/);
  assert.match(xgLabel(0, 40), /shadow/);
  assert.match(xgLabel(12, 40), /12 of 40/);
  const xg = DECISIONS.find((d) => d.id === "xG");
  assert.match(xg.decision, /no paid/);
  assert.match(xg.decision, /APWin shadow/);
});

test("Q66 admin via Tunnel plus Access, never public; Q21 moat is honesty", () => {
  assert.match(DECISIONS.find((d) => d.id === "Q66").decision, /Tunnel plus Access/);
  assert.match(DECISIONS.find((d) => d.id === "Q66").decision, /never public/);
  assert.match(DECISIONS.find((d) => d.id === "Q21").decision, /honesty/);
});

test("Q118 delivery order is fixed and validated", () => {
  assert.equal(deliveryOrderValid(["phase-0a-unblock", "local-rails", "conversion-spike-offline", "beta", "crypto-2b"]), true);
  assert.equal(deliveryOrderValid(["crypto-2b", "beta"]), false);
  assert.equal(deliveryOrderValid([]), false);
});

test("touched docs carry no decision-blocker labels", () => {
  const banned = /draft for owner|owner confirms|owner sign-off|to be tuned with the owner|proposed trigger|dates are set by the owner/i;
  for (const p of [
    "app/beta-ux/docs/BETA-CUT-Q11.md",
    "app/beta-ux/docs/BASKETBALL-TRIGGER-Q18.md",
    "app/beta-ux/docs/MOAT-BILLING-Q21.md",
    "app/qqueue/ux-eng-legal/docs/re-sequencing.md",
    "app/beta-ops/src/scorecard.mjs",
    "docs/adr/0002-tunnel-over-headscale.md",
  ]) assert.doesNotMatch(read(p), banned, p);
  assert.match(read("app/beta-ux/docs/BETA-CUT-Q11.md"), /live scores.*day one/i);
});
