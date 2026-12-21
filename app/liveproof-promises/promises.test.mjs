// One test per PRD promise plus the shared contract: typed tools, hash-bound
// confirm cards, quota charged on attempt, honest deferrals. Fixtures only.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import * as P from "./promises.mjs";

const fx = JSON.parse(readFileSync(new URL("./fixtures.json", import.meta.url)));
const mappingTable = P.createMappingTable({ version: 1, entries: fx.mappingEntries });
const ctx = { bundleLegs: fx.legs, fixtures: fx.fixtures, mappingTable, researchSources: fx.researchSources, killSwitchOpen: false };
const runner = (bal = 10) => P.createPromiseRunner({ quotaLedger: P.createQuotaLedger({ u1: bal }), ctx });
const run = (r, tool, args, key = tool + Math.random()) => {
  const prev = r.preview(tool, args);
  assert.equal(prev.status, "confirm-required", JSON.stringify(prev));
  return r.execute(tool, args, { card: prev.card, userId: "u1", idempotencyKey: key });
};

// --- Shared contract ---------------------------------------------------------
test("confirm card binds tool and exact args; tamper, expiry, replay refused", () => {
  const r = runner();
  const args = { legs: fx.legs, parts: 2 };
  const { card } = r.preview("splitSlip", args);
  assert.equal(r.execute("splitSlip", { ...args, parts: 3 }, { card, userId: "u1", idempotencyKey: "a" }).reason, "args-mismatch");
  assert.equal(r.execute("splitSlip", args, { card: { ...card, preview: {} }, userId: "u1", idempotencyKey: "b" }).reason, "card-tampered");
  const old = P.makeConfirmCard("splitSlip", args, {}, { ttlMs: -1 });
  assert.equal(P.verifyConfirmCard(old, "splitSlip", args).reason, "card-expired");
  assert.equal(r.execute("splitSlip", args, { card, userId: "u1", idempotencyKey: "c" }).status, "ok");
  assert.equal(r.execute("splitSlip", args, { card, userId: "u1", idempotencyKey: "d" }).reason, "card-replayed");
  // key order does not change the hash
  assert.equal(P.argsHash("t", { a: 1, b: 2 }), P.argsHash("t", { b: 2, a: 1 }));
});
test("quota charged on attempt including failure; schema and exhausted charge nothing; replay no double", () => {
  const ledger = P.createQuotaLedger({ u1: 2 });
  const r = P.createPromiseRunner({ quotaLedger: ledger, ctx });
  const bad = { leg: fx.legs[0], candidate: fx.swapCandidateWrongStory, snapshotId: fx.snapshotId };
  const failed = run(r, "swapMarket", bad, "k1");
  assert.equal(failed.status, "failed"); assert.equal(failed.quotaCharged, 1); assert.equal(ledger.balance("u1"), 1);
  const again = run(r, "swapMarket", bad, "k1"); // same idempotency key
  assert.equal(again.quotaCharged, 0); assert.equal(ledger.balance("u1"), 1);
  assert.equal(r.preview("splitSlip", { legs: fx.legs, credentials: "x" }).status, "schema-refused");
  assert.equal(ledger.balance("u1"), 1);
  run(r, "splitSlip", { legs: fx.legs }, "k2");
  assert.equal(ledger.balance("u1"), 0);
  const out = run(r, "splitSlip", { legs: fx.legs }, "k3");
  assert.equal(out.status, "quota-exhausted"); assert.equal(out.quotaCharged, 0);
});
test("registry covers 28 promises, none claimed live-proven", () => {
  assert.equal(P.PROMISES.length, 28);
  assert.deepEqual(P.PROMISES.map((p) => p.n), Array.from({ length: 28 }, (_, i) => i + 1));
  assert.ok(P.PROMISES.every((p) => p.liveProven === false && p.blocker));
});

// --- One per promise ---------------------------------------------------------
test("P1 NL ticket built from bundle only, short is honest", () => {
  const r = run(runner(), "buildTicket", { request: "give me a 2 leg goals ticket" });
  assert.equal(r.result.source, "bundle-only"); assert.equal(r.result.legCount, 2);
  assert.ok(r.result.legs.every((l) => fx.legs.includes(l)));
  const none = run(runner(), "buildTicket", { request: "10 legs" });
  assert.equal(none.result.status, "short"); assert.equal(none.result.legCount, 4);
});
test("P2 split preserves legs, caps parts at 50", () => {
  const r = run(runner(), "splitSlip", { legs: fx.legs, parts: 2 });
  assert.equal(r.result.partCount, 2); assert.equal(r.result.legsPreserved, true);
});
test("P3 swap story-aligned same snapshot only", () => {
  const r = run(runner(), "swapMarket", { leg: fx.legs[0], candidate: fx.swapCandidate, snapshotId: fx.snapshotId });
  assert.equal(r.result.after.market, "Asian Handicap -0.5");
  const stale = run(runner(), "swapMarket", { leg: fx.legs[0], candidate: { ...fx.swapCandidate, snapshotId: "other" }, snapshotId: fx.snapshotId });
  assert.equal(stale.status, "failed"); assert.match(stale.error, /snapshot/);
});
test("P4 explain uses bundle fields, gaps named not invented", () => {
  const full = run(runner(), "explainPick", { leg: fx.legs[0] });
  assert.equal(full.result.probability, 0.6); assert.equal(full.quotaCharged, 0);
  const gap = run(runner(), "explainPick", { leg: fx.legs[3] });
  assert.equal(gap.result.rationale, "Not publicly available"); assert.equal(gap.result.invented, false);
});
test("P5 convert per-leg report, code null, live gated by kill switch", () => {
  const r = run(runner(), "convertCode", { legs: fx.legs.slice(0, 3), sourceBookmaker: "book-a", targetBookmaker: "book-b" });
  assert.equal(r.result.status, "partial"); assert.equal(r.result.code, null);
  assert.equal(r.result.perLeg[2].ok, false); // BTTS has no mapping, refused not substituted
  const live = run(runner(), "convertCode", { legs: fx.legs.slice(0, 1), sourceBookmaker: "book-a", targetBookmaker: "book-b", live: true });
  assert.equal(live.result.status, "gated"); assert.match(live.result.label, /kill switch/);
});
test("P6 every reshape verb typed; remove-risky drops negative lbEv; empty stays empty", () => {
  for (const verb of ["combine", "shuffleEligible", "trim", "changeMarkets"])
    assert.equal(run(runner(), "reshapeSlip", { legs: fx.legs, verb, target: 2 }).result.status, "reshaped", verb);
  const safe = run(runner(), "reshapeSlip", { legs: fx.legs, verb: "removeRisky" });
  assert.ok(safe.result.legs.every((l) => l.lbEv >= 0)); assert.equal(safe.result.legCount, 3);
  const empty = run(runner(), "reshapeSlip", { legs: [fx.legs[2]], verb: "removeRisky" });
  assert.equal(empty.result.status, "empty"); assert.match(empty.result.label, /never padded/);
  assert.equal(run(runner(), "reshapeSlip", { legs: fx.legs, verb: "padToFifty" }).status, "failed");
});
// Test-change-reason: 17 Dec 2026 decision moved live scores to AI
// search from day one, so promise 7 is no longer deferred.
test("P7 live scores run by AI search, not deferred, label honest", () => {
  assert.notEqual(P.deferred(7).status, "deferred");
  const p7 = P.PROMISES.find((p) => p.n === 7);
  assert.equal(p7.status, "ready"); assert.match(p7.blocker, /AI search/i);
  assert.match(p7.blocker, /not a licensed live feed/i);
});
test("P8 link token single account, same snapshot both doors", () => {
  const link = P.linkAccount("u1");
  assert.equal(link.redeem("wrong").linked, false);
  assert.equal(link.redeem(link.token).linked, true);
  const snap = P.entitlementSnapshot({ id: "u1", tier: "jjc", quotaLeft: 3 });
  assert.deepEqual(snap.doors, ["web", "telegram"]); assert.equal(snap.sameSnapshotBothDoors, true);
});
test("P9 screenshot import validates, flags low confidence, deletes image", () => {
  const r = run(runner(), "importSlip", { text: fx.pasteText, source: "screenshot-ocr" });
  assert.equal(r.result.legs.length, 3); assert.equal(r.result.lowConfidence, 1);
  assert.equal(r.result.imageDeletedAfterParse, true); assert.equal(r.result.needsUserConfirm, true);
});
test("P10 X import copy says screenshot or paste, no direct claim", () => {
  const r = run(runner(), "importSlip", { text: fx.pasteText, source: "x-paste" });
  assert.equal(r.result.directXClaim, false); assert.match(r.result.copy, /Screenshot or paste only/);
  assert.equal(P.xImportCopy().directXClaim, false);
});
test("P11 typed picks deterministic, prices only from table, no-match honest", () => {
  const r = run(runner(), "typedPicks", { query: "alpha vs beta" });
  assert.equal(r.result.status, "found"); assert.equal(r.result.results[0].pricesByBookmaker["book-b"]["1X2 Alpha"], 1.85);
  const none = run(runner(), "typedPicks", { query: "no such fixture" });
  assert.equal(none.result.status, "no-match"); assert.deepEqual(none.result.results, []);
});
test("P12 strategy search deferred, returns no matches to imply it works", () => {
  const d = P.deferred(12);
  assert.equal(d.available, false); assert.equal(d.matches, undefined); assert.match(d.label, /deferred/);
});
test("P13 daily report tier fence; unsigned bundle refused", () => {
  const bundle = { signed: true, strongestCleanPick: fx.legs[0], categories: fx.categories };
  assert.equal(P.dailyReport(bundle, "free_trial").preview, true);
  assert.equal(P.dailyReport(bundle, "jjc").categories.length, 13);
  assert.throws(() => P.dailyReport({ signed: false }, "jjc"), /unsigned/);
});
test("P14 13 categories counted, missing reported not invented", () => {
  assert.equal(P.slipCategories({ categories: fx.categories }).complete, true);
  const short = P.slipCategories({ categories: fx.categories.slice(0, 3) });
  assert.equal(short.complete, false); assert.match(short.label, /3 of 13/);
});
// Test-change-reason: Corners 10 is an approved specialist category.
test("P15 Corners 10 specialist slip is kept, empty stays empty", () => {
  const s = P.specialistSlips({ specialist: fx.legs.slice(0, 1), corners: fx.legs.slice(1, 2) });
  assert.equal(s.corners.legs.length, 1); assert.match(s.corners.label, /specialist category/);
  assert.equal(P.specialistSlips({ corners: fx.legs }).corners.legs.length, 4);
  assert.deepEqual(P.specialistSlips({ corners: [] }).corners.legs, []);
});
test("P16 early report carries stale label and tier fence", () => {
  const r = P.earlyReport({ signed: true, categories: fx.categories, strongestCleanPick: fx.legs[0] }, "jjc");
  assert.match(r.staleLabel, /Night-before/);
  assert.equal(P.earlyReport({ signed: true, strongestCleanPick: fx.legs[0] }, "free_trial").preview, true);
});
test("P17 feeling lucky once daily, tier-fenced, bundle slip only", () => {
  const seen = new Set();
  assert.equal(P.feelingLucky("free_trial", fx.legs.slice(0, 2), seen).gated, true);
  assert.equal(P.feelingLucky("jjc", fx.legs.slice(0, 2), seen).gated, false);
  assert.equal(P.feelingLucky("jjc", fx.legs.slice(0, 2), seen).gated, true);
});
test("P18 multi-book fan-out reports each direction, partial honest", () => {
  const r = run(runner(), "multiConvert", { legs: fx.legs.slice(0, 2), sourceBookmaker: "book-a", targetBookmakers: ["book-b", "book-c"] });
  assert.equal(r.result.directions.length, 2); assert.equal(r.result.status, "partial"); assert.equal(r.result.code, null);
});
test("P19 priority queue lanes, position, starvation cap serves jjc every tenth", () => {
  const q = P.priorityQueue();
  for (let i = 0; i < 10; i++) q.enqueue("odogwu", `o${i}`);
  q.enqueue("jjc", "j1");
  const served = Array.from({ length: 10 }, () => q.next().tier);
  assert.equal(served[9], "jjc"); assert.equal(q.depths().odogwu, 1);
});
test("P20 community deferred, read-only announcements only", () => {
  const d = P.deferred(20);
  assert.equal(d.available, false); assert.match(d.label, /moderation/);
});
test("P21 founding badge and price lock only for cohort", () => {
  assert.equal(P.foundingBadge({ id: "user-founding-1", priceAtJoin: 1899 }, fx.cohort).badge, "Founding");
  assert.equal(P.foundingBadge({ id: "other" }, fx.cohort).badge, null);
});
// Test-change-reason: Peter's correction of 20 Dec 2026 makes the
// 3 odds slip code, shown one time only, the only Free Trial value.
test("P22 trial 3 odds code one time only plus conversion preview mints no code", () => {
  const bundle = { signed: true, strongestCleanPick: fx.legs[0] };
  const unrevealed = P.dailyReport(bundle, "free_trial");
  assert.equal(unrevealed.pick, null);
  assert.deepEqual(unrevealed.slips, []);
  const revealed = P.dailyReport(bundle, "free_trial",
    { freeTrialSlip: { category: "three_odds", code: "THREE1" } });
  assert.deepEqual(revealed.slips.map((x) => x.code), ["THREE1"]);
  const prev = P.trialConversionPreview(fx.legs.slice(0, 1), mappingTable, "book-a", "book-b");
  assert.equal(prev.preview, true); assert.equal(prev.codeMinted, false); assert.equal(prev.code, null);
});
test("P23 decided prices only, hosted shape, no money moves", () => {
  const c = P.checkoutShape({ tier: "obong_owo", days: 7, ngn: 1899 }, "paystack-ngn");
  assert.equal(c.moneyMoves, false); assert.equal(c.status, "gated");
  assert.throws(() => P.checkoutShape({ tier: "jjc", days: 30, ngn: 1 }, "paystack-ngn"), /not a decided price/);
});
test("P24 bookmaker wall honest counts, health unknown until canary", () => {
  const wall = P.bookmakerWall(fx.mappingEntries);
  assert.equal(wall.directionCount, 2);
  assert.ok(wall.directions.every((d) => /unknown/.test(d.health)));
});
test("P25 research coverage label, gap stated, quota charged", () => {
  const hit = run(runner(), "research", { topic: "form" });
  assert.equal(hit.result.coverage, "1 source(s)"); assert.equal(hit.quotaCharged, 1);
  const miss = run(runner(), "research", { topic: "injuries" });
  assert.equal(miss.result.coverage, "Not publicly available"); assert.equal(miss.result.gapsStated, true);
});
test("P26 scored performance below sample not publishable, detail tier-fenced", () => {
  const s = P.scoredPerformance(fx.ledger, "free_trial");
  assert.equal(s.legs, 6); assert.equal(s.publishable, false); assert.equal(s.detailedScoreCard.gated, true);
});
test("P27 legal shell drafts labelled, 18+ gate before pay", () => {
  assert.equal(P.legalShell(false).canPay, false);
  assert.match(P.legalShell(false).label, /Counsel/);
  assert.equal(P.legalShell(true).canPay, true);
});
test("P28 support routes real paths, no placeholder links, staffing gated", () => {
  const s = P.supportRoutes();
  assert.equal(s.placeholderLinks, false); assert.ok(s.routes.every((r) => r.startsWith("/")));
  assert.equal(s.status, "gated");
});

// Test-change-reason: Corners 10 is an approved specialist category now.
// It must not be stripped, and shadow rows are reported, never counted.
test("approved 13 exact names, Corners kept empty, shadow stripped not counted", () => {
  const approved = ["Steady 2", "Steady 5", "Bold 10", "Bold 20", "Long 50", "Long 100+",
    "Goal Rush", "Corners 10", "Halves 10", "Value Picks", "Banker Treble", "Clean Sheet",
    "Lottery ticket"];
  assert.deepEqual(fx.categories, approved);
  const cats = P.slipCategories({ categories: [
    ...approved.map((name) => ({ name, legs: name === "Corners 10" ? [] : fx.legs.slice(0, 1) })),
    { category: "xg_10", name: "xG 10", legs: fx.legs },
    { category: "nonsenior", name: "NONSENIOR", legs: fx.legs },
    { category: "three_odds", name: "3 odds", legs: fx.legs },
  ] });
  assert.deepEqual(cats.categories.map((c) => c.name), approved);
  assert.equal(cats.count, 13);
  assert.equal(cats.complete, true);
  assert.equal(cats.categories.find((c) => c.name === "Corners 10").legCount, 0);
  assert.deepEqual(cats.shadowStripped.map((s) => s.name), ["xG 10", "NONSENIOR"]);
  assert.deepEqual(cats.retiredStripped.map((s) => s.name), []);
  // Test-change-reason: Peter's correction of 20 Dec 2026 keeps the
  // 3 odds slip apart as the one time Free Trial code, not retired.
  assert.equal(cats.freeTrialSlip.category, "three_odds");
  const cornerLeg = { fixtureId: "fx-c", fixture: "A vs B", market: "Corners Over 8.5", odds: 1.9, lbEv: 0.05, storyAligned: true };
  const spec = P.specialistSlips({ specialist: [cornerLeg], corners: [cornerLeg] });
  assert.equal(spec.corners.legs.length, 1);
  assert.doesNotMatch(spec.corners.label, /flag OFF|shadow/i);
  const paid = P.dailyReport({ signed: true, categories: [
    ...approved.map((name) => ({ name, legs: [] })),
    { name: "NONSENIOR", legs: [cornerLeg] }] }, "jjc");
  assert.deepEqual(paid.categories.map((c) => c.name), approved);
  assert.deepEqual(paid.shadowStripped.map((s) => s.name), ["NONSENIOR"]);
});
