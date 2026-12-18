import { test } from "node:test";
import assert from "node:assert/strict";
import { basketballTrigger, xgLabel, deliveryOrderValid } from "../src/decisions.mjs";

const ready = { clvPositive: true, calibrationFitted: true, licensedSource: true };

test("basketball trigger takes only a real whole count of scored days", () => {
  for (const scoredDays of ["30", Infinity, 30.5, NaN, null, true, [30]])
    assert.equal(basketballTrigger({ scoredDays, ...ready }).met, false, String(scoredDays));
  for (const m of [null, [], "ready", 30])
    assert.equal(basketballTrigger(m).met, false, String(m));
});

test("basketball trigger still opens on honest evidence", () => {
  assert.equal(basketballTrigger({ scoredDays: 30, ...ready }).met, true);
  assert.equal(basketballTrigger({ scoredDays: 45, ...ready }).met, true);
  assert.equal(basketballTrigger({ scoredDays: 30, ...ready, licensedSource: "yes" }).met, false);
});

test("xG label never prints impossible coverage", () => {
  for (const [covered, total] of [[50, 40], [-1, 40], [12.5, 40], ["12", 40],
    [12, 0], [0, 0], [NaN, 40], [12, Infinity], [undefined, undefined]]) {
    const label = xgLabel(covered, total);
    assert.match(label, /not measured/i, label);
    assert.match(label, /Not publicly available/, label);
    assert.doesNotMatch(label, /50 of 40|-1 of|12\.5 of/, label);
  }
});

test("xG label keeps honest coverage wording", () => {
  assert.match(xgLabel(0, 40), /0 of 40: Not publicly available/);
  assert.match(xgLabel(12, 40), /12 of 40/);
  assert.match(xgLabel(40, 40), /40 of 40/);
});

test("delivery order rejects holes, repeats and unknown steps", () => {
  const sparse = [];
  sparse[1] = "beta";
  assert.equal(deliveryOrderValid(sparse), false);
  assert.equal(deliveryOrderValid(["beta", "beta"]), false);
  assert.equal(deliveryOrderValid(["beta", "launch"]), false);
  assert.equal(deliveryOrderValid("beta"), false);
  assert.equal(deliveryOrderValid(["local-rails", "beta"]), true);
});
