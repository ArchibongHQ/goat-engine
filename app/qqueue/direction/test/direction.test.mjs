import { test } from "node:test";
import assert from "node:assert/strict";
import * as d from "../src/index.mjs";

test("Q03 envelope caps vendor, monthly and beta", () => {
  const e = new d.SpendEnvelope({ monthlyCapUsd: 100, betaCapUsd: 20, vendors: { ai: 30, host: 50 } });
  assert.equal(e.record({ vendor: "ai", amountUsd: 25, beta: true }).recorded, false); // beta cap
  assert.equal(e.record({ vendor: "ai", amountUsd: 25 }).recorded, true);
  assert.equal(e.record({ vendor: "ai", amountUsd: 10 }).recorded, false); // vendor cap
  assert.equal(e.record({ vendor: "nope", amountUsd: 1 }).recorded, false);
  assert.ok(e.alerts().some(a => a.includes("ai")));
  assert.equal(e.summary().vendors[0].virtualCard.status, "PLACEHOLDER");
});
test("Q04 paying users get paid no-training, free is testing only", () => {
  assert.equal(d.aiTierFor({ paying: true }).tier, "paid_no_training");
  assert.equal(d.aiTierFor({ paying: false }).tier, "free_testing_only");
});
test("Q05 fallback payload is redacted, raw never sent", () => {
  const p = d.fallbackPayload("call me 08031234567 or a@b.com");
  assert.equal(p.rawSent, false); assert.ok(!p.send.includes("08031234567")); assert.ok(!p.send.includes("a@b.com"));
});
test("Q06 template-first routing and log", () => {
  const r = d.routeQuery("today codes please", { codes: [{ label: "Clean", code: "ABC" }] });
  assert.equal(r.route, "template"); assert.match(r.answer, /ABC/); assert.equal(r.log.route, "template");
  assert.equal(d.routeQuery("why this pick?").route, "large_model_explain");
  assert.equal(d.routeQuery("build me something").route, "small_model_understand");
  assert.match(d.routeQuery("my balance", { balance: 7 }).answer, /7/);
});
test("Q07 backup health alerts past 25h", () => {
  const now = Date.now();
  assert.equal(d.backupHealth({ lastBackupAt: new Date(now - 30 * 3600000).toISOString(), now }).ok, false);
  assert.equal(d.backupHealth({ lastBackupAt: new Date(now - 3600000).toISOString(),
    lastVerifiedRestoreAt: new Date(now).toISOString(), now }).ok, true);
});
test("Q08 lockdown checklist is placeholder gated", () => {
  const s = d.accountLockdownStatus(); assert.equal(s.done, 0); assert.equal(s.total, 7);
});
test("Q09 claims gate blocks banned words, small samples, missing fields", () => {
  assert.equal(d.checkClaim({ kind: "performance", headline: "guaranteed profit", sampleSize: 100 }).allowed, false);
  assert.equal(d.checkClaim({ kind: "performance", sampleSize: 10 }).allowed, false);
  const good = { kind: "performance", sampleSize: 90, hitRate: 0.5, statedConfidence: 0.52, clv: 0.01,
    coveragePct: 98, flatStakeRoi: -0.02, asOfDate: "2026-12-15", reproducible: true };
  assert.equal(d.checkClaim(good).allowed, true);
  assert.equal(d.checkClaim({ kind: "testimonial", permissioned: false }).allowed, false);
  assert.equal(d.checkClaim({ kind: "design_example", labelled: true }).allowed, true);
});
test("Q10 ledger fingerprint, score, tamper detection", () => {
  const l = new d.ResultsLedger();
  const { fingerprint } = l.publishBundle("2026-12-16", { picks: [1, 2] });
  assert.equal(l.publishScore("2026-12-16", "deadbeef", {}).ok, false);
  assert.equal(l.publishScore("2026-12-16", fingerprint, { hits: 1, of: 2 }).ok, true);
  assert.equal(l.verify().ok, true);
  const tampered = structuredClone(l.entries); tampered[0].payload.fingerprint = "changed";
  assert.equal(l.verify(tampered).ok, false);
});
test("Q11 cut list defers voice and basketball, live scores in beta day one", () => {
  assert.equal(d.isInBeta("daily reports"), true); assert.equal(d.isInBeta("live scores"), true);
  assert.ok(!d.BETA_CUT_LIST.deferred.some((x) => x.feature === "live scores"));
  assert.ok(d.BETA_CUT_LIST.deferred.length >= 5);
});
test("Q12 exit scorecard go and no-go", () => {
  const good = { crashFreePct: 99.9, sev1FreeDays: 20, unresolvedPaymentMismatches: 0,
    medianPaymentToFirstCodeMin: 4, supportInWindowPct: 97, auditCoveragePct: 100,
    injectionSuitePct: 100, restoreDrillAgeDays: 5 };
  assert.equal(d.exitScorecard(good).go, true);
  const bad = d.exitScorecard({ ...good, unresolvedPaymentMismatches: 1 });
  assert.equal(bad.go, false); assert.deepEqual(bad.failed, ["unresolvedPaymentMismatches"]);
  assert.equal(d.exitScorecard({}).go, false);
});
test("Q13 north-star counts engaged paying only, activation median", () => {
  const now = Date.now();
  const ev = [
    { userId: "a", paying: true, type: "payment_verified", at: now - 3600000 },
    { userId: "a", paying: true, type: "code_copied", at: now - 3300000 },
    { userId: "b", paying: false, type: "code_copied", at: now },
    { userId: "c", paying: true, type: "asked", at: now - 8 * 86400000 },
  ];
  const n = d.northStar(ev, { now });
  assert.equal(n.weeklyEngagedPayingSubscribers, 1); assert.equal(n.medianActivationMinutes, 5);
});
test("Q14 harm: low variance first, lottery gate, self-exclude locked", () => {
  assert.deepEqual(d.orderSlipsForDisplay([{ odds: 1000 }, { odds: 2 }]).map(s => s.odds), [2, 1000]);
  assert.equal(d.lotteryGate({ label: "Lottery", odds: 500 }).show, false);
  assert.equal(d.lotteryGate({ label: "Lottery" }, { acknowledged: true }).show, true);
  assert.equal(d.lotteryGate({ odds: 3 }).show, true);
  const x = d.selfExclude({ until: new Date(Date.now() + 86400000).toISOString() });
  assert.equal(x.canReverseEarly, false); assert.equal(x.supportCanReverse, false);
  assert.equal(d.sessionReminder({ minutesActive: 90 }).remind, true);
});
test("Q15 missed-board credit is plus one day and idempotent", () => {
  const c = new d.MissedBoardCredit();
  const passes = [{ id: "p1", userId: "a", active: true, expiresAt: "2026-12-20T00:00:00.000Z" },
                  { id: "p2", userId: "b", active: false, expiresAt: "2026-12-20T00:00:00.000Z" }];
  const r1 = c.apply({ boardDate: "2026-12-16", passes });
  assert.equal(r1.credited.length, 1); assert.equal(r1.credited[0].newExpiry, "2026-12-21T00:00:00.000Z");
  assert.equal(c.apply({ boardDate: "2026-12-16", passes }).credited.length, 0);
});
test("Q16 continuity and Q17 never list", () => {
  assert.equal(d.CONTINUITY_PLAN.status, "PLACEHOLDER");
  assert.equal(d.checkRevenueSource("bookmaker affiliate commission").allowed, false);
  assert.equal(d.checkRevenueSource("subscription passes").allowed, true);
  assert.ok(d.NEVER_LIST.length >= 6);
});
test("Q18 basketball trigger needs 30 positive CLV days", () => {
  assert.equal(d.basketballTrigger({ clvPositiveScoredDays: 29 }).triggerMet, false);
  assert.equal(d.basketballTrigger({ clvPositiveScoredDays: 30 }).triggerMet, true);
});
test("Q19 free preview once, no code minted, double opt-in", () => {
  const f = new d.FreeTrialPreview();
  const r = f.preview({ userId: "a", legs: [{ selection: "Home win", odds: 1.8 }, { selection: "Over 2.5", available: false }] });
  assert.equal(r.ok, true); assert.equal(r.codeMinted, false); assert.equal(r.code, null);
  assert.equal(r.perLeg[1].status, "unavailable at target book");
  assert.equal(f.preview({ userId: "a", legs: [] }).ok, false);
  const lead = f.captureLead("a@b.com"); assert.equal(lead.doubleOptIn, true);
});
test("Q20 pricing survey day 5 and FX guard at 10 percent", () => {
  assert.equal(d.PRICING_SURVEY.questions.length, 4); assert.equal(d.PRICING_SURVEY.sendOnDay, 5);
  assert.equal(d.fxGuard({ baselineNgnPerUsd: 1500, currentNgnPerUsd: 1700 }).reviewPrices, true);
  assert.equal(d.fxGuard({ baselineNgnPerUsd: 1500, currentNgnPerUsd: 1550 }).reviewPrices, false);
  assert.equal(d.fxGuard({ currentNgnPerUsd: 1500, costUsdPerPaidUser: 2 }).costPerPaidUser.ngn, 3000);
});
test("Q21 moat, no competitor allegations, cut candidate", () => {
  assert.ok(d.MOAT.length >= 4);
  assert.equal(d.checkPositioningCopy("competitor they scam users").allowed, false);
  assert.equal(d.checkPositioningCopy("public track record, checked daily").allowed, true);
  assert.equal(d.strengthensMoat("honest record page").keep, true);
});
test("coverage map covers Q03 to Q21", () => {
  for (let i = 3; i <= 21; i++) assert.ok(d.Q_COVERAGE["Q" + String(i).padStart(2, "0")], "Q" + i);
});
