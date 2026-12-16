// Independent adversarial review tests for the live-proof harness.
// Contract under test, from README.md: missing or malformed evidence
// is FAIL or INSUFFICIENT, never PASS, and never a crash. Each test
// names one way a bad bundle could slip through or break the harness.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import * as E from "../src/engine.mjs";

const fixture = JSON.parse(readFileSync(new URL("../fixtures/bundle.json", import.meta.url), "utf8"));
const clone = () => JSON.parse(JSON.stringify(fixture));
const notPass = (v) => assert.notEqual(v.status, "PASS", JSON.stringify(v));

// Slip guards

test("guard: missing slips block or missing leg fields is not PASS", () => {
  const b = clone(); delete b.slips;
  notPass(E.evaluateBundle(b).results.find((r) => r.item === "slip-guards"));
  assert.ok(E.guardSlips([{ id: "s", kind: "clean", legs: [{ fixtureId: "e1" }] }]).length > 0);
});

test("guard: concatenated Under market names are still Under", () => {
  for (const market of ["Under2.5", "UNDER_2.5", "under-2.5-goals"]) {
    const problems = E.guardSlips([{ id: "s", kind: "clean", legs: [{ fixtureId: "e1", market, lbEv: 0.1 }] }]);
    assert.ok(problems.length > 0, market);
  }
});

test("guard: negative lbEv as a string does not bypass the Lottery rule", () => {
  const problems = E.guardSlips([{ id: "s", kind: "clean", legs: [{ fixtureId: "e1", market: "Home win", lbEv: "-0.5" }] }]);
  assert.ok(problems.length > 0);
});

test("guard: malformed slip shapes report problems instead of throwing", () => {
  assert.ok(E.guardSlips([{ id: "s", legs: {} }]).length > 0);
  assert.ok(E.guardSlips([null]).length > 0);
  assert.ok(E.guardSlips([{ id: "s", legs: "not-an-array" }]).length > 0);
});

test("guard: 50 legs allowed, 51 refused", () => {
  const legs = (n) => Array.from({ length: n }, (_, i) => ({ fixtureId: "e" + i, market: "Home win", lbEv: 0 }));
  assert.equal(E.guardSlips([{ id: "s", legs: legs(50) }]).length, 0);
  assert.ok(E.guardSlips([{ id: "s", legs: legs(51) }]).length > 0);
});

// xG join

test("xg: invented row hidden behind a duplicate or extra eventId still FAILs", () => {
  const b = clone();
  b.xg.rows = [
    { eventId: "e1", homeXg: 1, awayXg: 1, source: "invented" },
    { eventId: "e1", homeXg: 1.2, awayXg: 0.8, source: "feed" },
    { eventId: "e2", homeXg: 1.1, awayXg: 1, source: "feed" },
  ];
  assert.equal(E.checkXg(b).status, "FAIL");
  const c = clone();
  c.xg.rows.push({ eventId: "not-a-fixture", homeXg: 1, awayXg: 1, source: "invented" });
  assert.equal(E.checkXg(c).status, "FAIL");
});

test("xg: negative xG values and missing picks hashes are not PASS", () => {
  const b = clone();
  b.xg.rows = [{ eventId: "e1", homeXg: -5, awayXg: -1 }, { eventId: "e2", homeXg: 1, awayXg: 1 }];
  delete b.xg.picksHashBefore; delete b.xg.picksHashAfter;
  notPass(E.checkXg(b));
});

test("xg: null row is a verdict, not a crash", () => {
  const b = clone(); b.xg.rows = [null];
  notPass(E.checkXg(b));
});

// Presentation

test("presentation: missing or empty bundle hash is not PASS and does not crash", () => {
  const b = clone();
  delete b.presentation.bundleHash; delete b.presentation.ledger[0].bundleHash;
  notPass(E.checkPresentation(b));
  const c = clone();
  c.presentation.bundleHash = ""; c.presentation.ledger[0].bundleHash = "";
  notPass(E.checkPresentation(c));
});

test("presentation: null ledger entry is a verdict, not a crash", () => {
  const b = clone(); b.presentation.ledger = [null];
  notPass(E.checkPresentation(b));
});

// Calibration

test("calibration: probabilities outside [0,1] FAIL", () => {
  const b = clone();
  b.calibration.scored = b.calibration.scored.map((r) => ({ ...r, prob: 2 }));
  assert.equal(E.checkCalibration(b).status, "FAIL");
});

test("calibration: 30 timestamps on one calendar day are not 30 scored days", () => {
  const b = clone();
  b.calibration.scored = Array.from({ length: 30 }, (_, i) => ({
    day: "2026-11-01T00:00:" + String(i).padStart(2, "0"), prob: 0.6, outcome: 1,
  }));
  notPass(E.checkCalibration(b));
});

// Shadow

test("shadow: shadow fixture on a live slip FAILs whatever the leg source label says", () => {
  const b = clone();
  b.slips = [{ id: "live", kind: "clean", legs: [{ fixtureId: "sh0", market: "Corners over 8.5", lbEv: 0.1, source: "corners" }] }];
  assert.equal(E.checkShadow(b).status, "FAIL");
});

test("shadow: garbage day strings do not count as scored shadow days", () => {
  const b = clone();
  b.shadow.rows = b.shadow.rows.map((r, i) => ({ ...r, day: "nonsense" + i }));
  notPass(E.checkShadow(b));
});

// Harm paired feed

test("harm: synthetic flag as string and out-of-range probabilities are quarantined", () => {
  const { pairs, accepted } = E.ingestPairs([], [
    { id: "a", synthetic: "true", withProb: 0.6, withoutProb: 0.5, outcome: 1 },
    { id: "b", withProb: 5, withoutProb: -2, outcome: 1 },
  ]);
  assert.equal(accepted, 0);
  assert.equal(pairs.length, 0);
  const c = clone();
  c.harm.pairs = c.harm.pairs.map((p) => ({ ...p, synthetic: "true", withProb: 5, withoutProb: -2 }));
  notPass(E.checkHarm(c));
});

test("harm: null pair is quarantined, not a crash", () => {
  const { accepted, quarantined } = E.ingestPairs([], [null]);
  assert.equal(accepted, 0);
  assert.equal(quarantined.length, 1);
});

// NB corners rows

test("nb: empty or truncated pmf is not a shipped distribution", () => {
  const b = clone(); b.nbCorners.rows[0].pmf = [];
  notPass(E.checkNbCorners(b));
  const c = clone(); c.nbCorners.rows[0].pmf = c.nbCorners.rows[0].pmf.slice(0, 1);
  notPass(E.checkNbCorners(c));
});

test("nb: pmf entries as strings are malformed, not coerced into a PASS", () => {
  const b = clone();
  b.nbCorners.rows[0].pmf = b.nbCorners.rows[0].pmf.map(String);
  notPass(E.checkNbCorners(b));
});

// Dixon-Coles rows

test("dixon-coles: zero or negative lambda is not PASS", () => {
  for (const lambdaHome of [0, -1]) {
    const b = clone();
    b.dixonColes.rows = [{ fixtureId: "e1", lambdaHome, lambdaAway: 1.1, rho: 0, matrix: [[0.25, 0.25], [0.25, 0.25]] }];
    notPass(E.checkDixonColes(b));
  }
});

test("dixon-coles: rho that makes negative probabilities FAILs", () => {
  const b = clone();
  b.dixonColes.rows = [{ fixtureId: "e1", lambdaHome: 1.5, lambdaAway: 1.1, rho: 10, matrix: E.dixonColesMatrix(1.5, 1.1, 10, 2) }];
  assert.equal(E.checkDixonColes(b).status, "FAIL");
});

test("dixon-coles: ragged or 1x1 truncated matrix is not PASS", () => {
  const b = clone();
  b.dixonColes.rows[0].matrix = b.dixonColes.rows[0].matrix.map((r) => r.slice(0, 2));
  notPass(E.checkDixonColes(b));
  const c = clone();
  c.dixonColes.rows = [{ fixtureId: "e1", lambdaHome: 1.5, lambdaAway: 1.1, rho: -0.08, matrix: [[1]] }];
  notPass(E.checkDixonColes(c));
});

// Registry and Karpathy Loop

test("registry: garbage stamps and negative keeps are not PASS", () => {
  const b = clone();
  b.registry.hypotheses[0].keeps = -3;
  b.registry.hypotheses[0].lastChecked = "garbage";
  b.registry.lastNightlyRun = "garbage";
  notPass(E.checkRegistry(b));
});

test("karpathy: capitalised Verifier role and negative revalidated count are not PASS", () => {
  const b = clone();
  b.karpathy.runs[0].role = "Verifier";
  b.karpathy.runs[0].revalidated = -5;
  notPass(E.checkKarpathy(b));
});

test("karpathy: a refused nightly run leaves the registry unmutated", () => {
  const reg = { hypotheses: [{ id: "h1", statement: "s", keeps: 3 }, { id: "h2", statement: "s", keeps: 3 }] };
  const before = JSON.parse(JSON.stringify(reg));
  assert.throws(() => E.karpathyNightly(reg, [{ id: "h1", kept: true }, { id: "h2", role: "verifier" }], "2026-12-16T01:00:00+01:00"));
  assert.deepEqual(reg, before);
});

test("karpathy: duplicate result in one night increments keeps only once", () => {
  const reg = { hypotheses: [{ id: "h1", statement: "s", keeps: 0 }] };
  E.karpathyNightly(reg, [{ id: "h1", kept: true }, { id: "h1", kept: true }], "2026-12-16T01:00:00+01:00");
  assert.equal(reg.hypotheses[0].keeps, 1);
});

// Signed ledger

test("signed ledger: publish and kickoff compared as instants, not strings", () => {
  const b = clone();
  // 05:00 at UTC-5 is 10:00 UTC, after the 06:00 UTC kickoff.
  b.signedLedger.publishedAt = "2026-12-16T05:00:00-05:00";
  b.signedLedger.earliestKickoff = "2026-12-16T06:00:00Z";
  assert.equal(E.checkSignedLedger(b, "fixture-key-not-a-secret").status, "FAIL");
});

test("signed ledger: entry for a different board date FAILs", () => {
  const b = clone(); b.boardDate = "2026-12-17";
  assert.equal(E.checkSignedLedger(b, "fixture-key-not-a-secret").status, "FAIL");
});

test("signed ledger: garbage timestamps are not PASS even with a valid signature", () => {
  const b = clone();
  const entry = { boardDate: "2026-12-16", bundle: "x", bundleHash: E.sha256("x") };
  b.signedLedger = { entry: E.signEntry(entry, "k"), publishedAt: "a", earliestKickoff: "b" };
  notPass(E.checkSignedLedger(b, "k"));
});

test("signed ledger: signature is over the canonical entry, key order does not matter", () => {
  const signed = E.signEntry({ a: 1, b: 2 }, "k");
  assert.equal(E.verifyEntry({ b: 2, a: 1, sig: signed.sig }, "k"), true);
});

// Scored-share coverage

test("scored-share: same day repeated 7 times is not 7 straight days", () => {
  const b = clone();
  b.scoredShare.days = Array.from({ length: 7 }, () => ({ day: "2026-11-01", scored: 98, total: 100 }));
  notPass(E.checkScoredShare(b));
});

test("scored-share: monthly gaps are not straight days", () => {
  const b = clone();
  b.scoredShare.days = b.scoredShare.days.map((d, i) => ({ ...d, day: "2026-0" + (i + 1) + "-01" }));
  notPass(E.checkScoredShare(b));
});

// Board review

test("board review: gateWeakened as a truthy string is not PASS", () => {
  const b = clone(); b.boardReview.withheld[0].gateWeakened = "true";
  notPass(E.checkBoardReview(b));
});

// Whole bundle

test("bundle: fixtureOnly as a string still cannot prove", () => {
  const b = clone(); b.fixtureOnly = "true";
  assert.equal(E.evaluateBundle(b, { ledgerKey: "fixture-key-not-a-secret" }).proven, false);
});

test("bundle: malformed blocks yield FAIL results, evaluateBundle never throws", () => {
  const b = clone(); b.slips = [{ id: "s", legs: {} }];
  const out = E.evaluateBundle(b, { ledgerKey: "fixture-key-not-a-secret" });
  assert.equal(out.proven, false);
  assert.ok(out.results.some((r) => r.status === "FAIL"));
});
