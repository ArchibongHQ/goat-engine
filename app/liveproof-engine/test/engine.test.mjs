import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import * as E from "../src/engine.mjs";

const fixture = JSON.parse(readFileSync(new URL("../fixtures/bundle.json", import.meta.url), "utf8"));
const clone = () => JSON.parse(JSON.stringify(fixture));
const byItem = (out, item) => out.results.find((r) => r.item === item);

test("fixture bundle passes every contract but is never proof", () => {
  const out = E.evaluateBundle(clone(), { ledgerKey: "fixture-key-not-a-secret" });
  assert.equal(out.proven, false);
  assert.ok(out.results.every((r) => r.status === "PASS"), JSON.stringify(out.results));
});

test("empty bundle fails closed", () => {
  const out = E.evaluateBundle({ boardDate: "2026-12-16" });
  assert.equal(out.proven, false);
  assert.ok(out.results.some((r) => r.status === "FAIL"));
  assert.ok(!out.results.every((r) => r.status === "PASS"));
});

test("guards: Under and negative lb_ev outside labelled Lottery fail", () => {
  const b = clone();
  b.slips = [{ id: "x", kind: "clean", legs: [{ fixtureId: "e1", market: "Under 2.5", lbEv: -0.1 }] }];
  assert.equal(byItem(E.evaluateBundle(b), "slip-guards").status, "FAIL");
});

test("xg: stale report fails, honest empty is insufficient, undisclosed zero fails", () => {
  const b = clone(); b.xg.reportDate = "2026-12-15";
  assert.equal(E.checkXg(b).status, "FAIL");
  const c = clone(); c.xg.rows = []; c.xg.failedDisclosed = true;
  assert.equal(E.checkXg(c).status, "INSUFFICIENT");
  const d = clone(); d.xg.rows = [];
  assert.equal(E.checkXg(d).status, "FAIL");
  const e = clone(); e.xg.picksHashAfter = "changed";
  assert.equal(E.checkXg(e).status, "FAIL");
});

test("presentation: duplicate record fails", () => {
  const b = clone(); b.presentation.ledger.push({ ...b.presentation.ledger[0] });
  assert.equal(E.checkPresentation(b).status, "FAIL");
});

test("calibration: fitted claim below 30 days fails, metrics sane", () => {
  const b = clone(); b.calibration.scored = b.calibration.scored.slice(0, 10); b.calibration.fitted = true;
  assert.equal(E.checkCalibration(b).status, "FAIL");
  const m = E.calibrationMetrics([{ prob: 1, outcome: 1 }, { prob: 0, outcome: 0 }]);
  assert.ok(m.brier < 0.001 && m.ece < 0.01);
});

test("shadow: flag ON or live leakage fails, short sample insufficient", () => {
  const b = clone(); b.shadow.cornersFlag = "ON";
  assert.equal(E.checkShadow(b).status, "FAIL");
  const c = clone(); c.shadow.rows = c.shadow.rows.slice(0, 3);
  assert.equal(E.checkShadow(c).status, "INSUFFICIENT");
});

test("harm: synthetic and duplicate pairs quarantined, floor enforced", () => {
  const { pairs, quarantined } = E.ingestPairs([], [
    { id: "a", withProb: 0.6, withoutProb: 0.5, outcome: 1 },
    { id: "a", withProb: 0.6, withoutProb: 0.5, outcome: 1 },
    { id: "b", synthetic: true, withProb: 0.6, withoutProb: 0.5, outcome: 1 },
  ]);
  assert.equal(pairs.length, 1); assert.equal(quarantined.length, 2);
  assert.equal(E.checkHarm({ harm: { pairs } }).status, "INSUFFICIENT");
});

test("nb corners: tampered pmf fails, pmf sums near 1", () => {
  const b = clone(); b.nbCorners.rows[0].pmf[5] += 0.01;
  assert.equal(E.checkNbCorners(b).status, "FAIL");
  let s = 0; for (let k = 0; k < 60; k++) s += E.nbPmf(k, 9.5, 12);
  assert.ok(Math.abs(s - 1) < 1e-9);
});

test("dixon-coles: tampered matrix fails, rho changes low scores", () => {
  const b = clone(); b.dixonColes.rows[0].matrix[0][0] += 0.01;
  assert.equal(E.checkDixonColes(b).status, "FAIL");
  const dc = E.dixonColesMatrix(1.5, 1.1, -0.08, 10);
  const ind = E.dixonColesMatrix(1.5, 1.1, 0, 10);
  assert.ok(dc[0][0] > ind[0][0]);
});

test("registry file round trip and karpathy verifier refusal", () => {
  const path = join(mkdtempSync(join(tmpdir(), "reg-")), "registry.json");
  E.saveRegistry(path, { hypotheses: [{ id: "h1", statement: "s", keeps: 1 }] });
  const reg = E.loadRegistry(path);
  E.karpathyNightly(reg, [{ id: "h1", kept: true }], "2026-12-16T01:00:00+01:00");
  assert.equal(reg.hypotheses[0].keeps, 2);
  assert.throws(() => E.karpathyNightly(reg, [{ id: "h1", role: "verifier" }], "t"), /verifier/);
  assert.throws(() => E.karpathyNightly(reg, [{ id: "nope" }], "t"), /unknown/);
});

test("signed ledger: tamper and late publish fail, missing key insufficient", () => {
  const b = clone();
  assert.equal(E.checkSignedLedger(b, "fixture-key-not-a-secret").status, "PASS");
  assert.equal(E.checkSignedLedger(b, null).status, "INSUFFICIENT");
  const c = clone(); c.signedLedger.entry.bundle = "tampered";
  assert.equal(E.checkSignedLedger(c, "fixture-key-not-a-secret").status, "FAIL");
  const d = clone(); d.signedLedger.publishedAt = d.signedLedger.earliestKickoff;
  assert.equal(E.checkSignedLedger(d, "fixture-key-not-a-secret").status, "FAIL");
});

test("scored-share and board review gates", () => {
  const b = clone(); b.scoredShare.days[3].scored = 50;
  assert.equal(E.checkScoredShare(b).status, "INSUFFICIENT");
  const c = clone(); c.boardReview.withheld[0].gateWeakened = true;
  assert.equal(E.checkBoardReview(c).status, "FAIL");
  const d = clone(); delete d.boardReview.withheld[0].regressionTest;
  assert.equal(E.checkBoardReview(d).status, "INSUFFICIENT");
});
