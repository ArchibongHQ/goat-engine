import test from "node:test";
import assert from "node:assert/strict";
import * as g from "../beta-gaps/gaps.mjs";

// Matrix ids with no refill PR coverage, outside payments (19) and admin (21).
const IDS = [105,131,137,146,154,175,176,180,191,214,218,219,220,221,225,235,244,245,246,251,255,256,257,258,273];

test("item map covers exactly the 25 gap items, each with local evidence and next step", () => {
  assert.deepEqual(g.GAP_ITEMS.map((i) => i.id), IDS);
  for (const i of g.GAP_ITEMS) {
    assert.ok(i.title && i.local && i.next, `item ${i.id}`);
    assert.equal(typeof g[i.fn], "function", `item ${i.id} fn ${i.fn}`);
  }
});

test("105 early report: night run, tier fence, stale label", () => {
  const b = { signed: true, stale: true, slips: [1], fixtures: [2], strongestCleanPick: 9 };
  assert.equal(g.earlyReportPlan(b, "free_trial").pick, 9);
  assert.match(g.earlyReportPlan(b, "jjc").staleLabel, /Night-before/);
  assert.equal(g.earlyReportPlan(b, "jjc").runAtWat, "22:00");
  assert.throws(() => g.earlyReportPlan({ signed: false }, "jjc"));
});

test("131 Q14 harm: lower variance first, lottery ack gate, exclusion holds", () => {
  const ordered = g.harmOrder([{ name: "lottery", variance: 9 }, { name: "clean", variance: 1 }]);
  assert.deepEqual(ordered.map((s) => s.name), ["clean", "lottery"]);
  assert.equal(g.lotteryGate({ acknowledged: false }).allowed, false);
  assert.equal(g.lotteryGate({ acknowledged: true }).allowed, true);
  const c = g.coolingOff(); c.selfExclude(7);
  assert.throws(() => c.reverseExclusion("support"), /cannot be reversed early/);
});

test("137 Q20 pricing research: day 5, consent only, FX guard", () => {
  assert.equal(g.pricingResearch({ joinedDay: 1, todayDay: 6, consented: true }).due, true);
  assert.equal(g.pricingResearch({ joinedDay: 1, todayDay: 6, consented: false }).invite, false);
  assert.equal(g.fxGuard(1000, 1150).review, true);
  assert.equal(g.fxGuard(1000, 1050).review, false);
});

test("146 Q29 email: staged DMARC, suppression, unsubscribe, domain gate", () => {
  const p = g.emailPlan({ domain: null });
  assert.equal(p.gate, "domain (Q02)");
  assert.deepEqual(p.dmarcStages, ["none", "quarantine", "reject"]);
  assert.equal(g.suppressBounce([{ email: "a@x", hard: true }, { email: "b@x", hard: false }]).length, 1);
  assert.equal(g.unsubscribe({ email: "a@x" }).oneClick, true);
});

test("154 Q37 pass clock: single 00:00 WAT reset, stack and upgrade", () => {
  // 2026-12-16T10:00:00Z is 11:00 WAT, next reset 2026-12-16T23:00:00Z.
  assert.equal(g.nextResetWat(new Date("2026-12-16T10:00:00Z")).toISOString(), "2026-12-16T23:00:00.000Z");
  assert.equal(g.stackPasses([{ days: 7 }, { days: 7 }]).totalDays, 14);
  assert.equal(g.upgradeConversion({ from: "jjc", to: "odogwu", daysLeft: 3 }).snapshotDoors.length, 2);
});

test("175 Q58 webhook replay: redacted fixture, stale and replay refused", () => {
  const r = g.webhookReplay({ secret: "local-test-secret", now: 1_000_000 });
  assert.deepEqual(r.map((x) => x.ok), [true, false, false]);
  assert.equal(r[1].reason, "replay");
  assert.equal(r[2].reason, "stale-timestamp");
  assert.ok(!JSON.stringify(r).includes("local-test-secret"));
});

test("176 Q59 custody drill and 180 Q63 sandbox attestation", () => {
  const d = g.custodyDrill({ copies: 2, kms: false });
  assert.equal(d.gate, "HSM or KMS if available");
  assert.ok(d.runbook.includes("rotate"));
  assert.equal(g.adapterAttestation({ schema: { fields: ["code", "bookmaker"] } }).ok, true);
  assert.equal(g.adapterAttestation({ schema: { fields: ["code", "password"] } }).ok, false);
  assert.equal(g.adapterAttestation({}).mcpInSubscriberPath, false);
});

test("191 Q74 watchdog: semantic alert by 06:30 WAT, rerun runbook", () => {
  assert.equal(g.boardWatchdog({ atWat: "06:31", board: null }).alert, true);
  assert.equal(g.boardWatchdog({ atWat: "06:31", board: { slips: 3, withheldCause: null } }).alert, false);
  assert.equal(g.boardWatchdog({ atWat: "06:31", board: { withheld: true } }).alert, true);
  assert.ok(g.boardWatchdog({ atWat: "06:31", board: null }).runbook.length >= 3);
});

test("214 Q97 boundary: web and bot never touch DB or provider SDKs", () => {
  assert.equal(g.boundaryCheck([{ path: "web/a.mjs", source: "import x from '../policy.mjs'" }]).ok, true);
  const bad = g.boundaryCheck([{ path: "bot/b.mjs", source: "import pg from 'pg'" }]);
  assert.equal(bad.ok, false); assert.equal(bad.violations[0].path, "bot/b.mjs");
});

test("218 Q101 release, 219 Q102 tracking, 220 Q103 money tests, 221 Q104 baseline", () => {
  assert.deepEqual(g.changelog(["feat: a", "fix: b", "docs: c"]).feat, ["a"]);
  assert.equal(g.validTag("v1.2.3"), true); assert.equal(g.validTag("1.2"), false);
  assert.equal(g.issueSla("sev1").hours, 4);
  assert.ok(g.issueLabels().includes("bug"));
  assert.equal(g.supportRefLink("SUP-1", "https://example.invalid/issues/1").ok, true);
  assert.deepEqual(g.moneyPathPlan().kinds, ["property", "mutation", "contract", "visual", "playwright"]);
  assert.equal(g.weakenedTestFlag("- assert.equal(x, 1)\n+ assert.ok(true)").flagged, true);
  assert.equal(g.baselineGate({ baseline: ["a"], failures: ["a"] }).ok, true);
  assert.deepEqual(g.baselineGate({ baseline: ["a"], failures: ["a", "b"] }).newFailures, ["b"]);
  assert.throws(() => g.baselineGate({ baseline: [{ id: "a" }], failures: [] }), /owner and date/);
});

test("225 Q108 device matrix and 235 Q118 conversion spike stay honest", () => {
  const m = g.deviceMatrix("rc1");
  assert.ok(m.rows.length >= 4); assert.equal(m.proven, false);
  assert.equal(g.conversionSpike([{ direction: "a-b", ok: true }, { direction: "b-a", ok: false }]).publicClaim, false);
  assert.equal(g.conversionSpike([{ direction: "a-b", ok: true }, { direction: "b-a", ok: true }]).measured, 2);
});

test("244 to 251 vendors: consent gates, views as code, edge gate", () => {
  assert.equal(g.umamiEvent({ consent: false, name: "open" }).sent, false);
  assert.equal(g.umamiEvent({ consent: true, name: "open" }).sent, false); // local outbox only
  assert.equal(g.umamiEvent({ consent: true, name: "open" }).queued, true);
  assert.equal(g.clarityPlan({ consent: false, projectId: "x" }).load, false);
  assert.ok(g.clarityPlan({ consent: true, projectId: "x" }).masking.length >= 2);
  assert.ok(g.metabasePlan().every((v) => v.asCode));
  assert.equal(g.edgePlan({}).gate, "domain");
  assert.ok(g.edgePlan({ dnssec: true }).items.some((i) => i.item === "dnssec" && i.ok));
});

test("255 to 258 beta ops and 273 launch claims", () => {
  const cohort = g.betaCohortPlan();
  assert.equal(cohort.max, 50); assert.equal(cohort.recruited, 0);
  assert.equal(g.betaConsentPlan("u1").signedTermsGate, "Q93 beta terms signed at entry");
  assert.equal(g.quotaPlan([{ tier: "jjc", cost: 10, queries: 5, revenue: 20 }])[0].marginOk, true);
  assert.equal(g.supportPlan([{ inWindow: true }, { inWindow: false }]).inWindowPct, 50);
  assert.equal(g.launchClaimPlan([{ text: "70% hits", sample: 52, ledgerRef: "L1", evidenceUrl: "https://example.invalid/e" }])[0].publishable, true);
  assert.equal(g.launchClaimPlan([{ text: "70% hits", sample: 52, ledgerRef: "L1" }])[0].publishable, false);
});
