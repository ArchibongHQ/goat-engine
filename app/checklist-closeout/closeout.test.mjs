import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import * as c from "./closeout.mjs";

test("items.json covers all 130 formerly not-built items, unique", () => {
  const items = JSON.parse(readFileSync(new URL("./items.json", import.meta.url)));
  assert.equal(items.length, 130);
  assert.equal(new Set(items.map((i) => i.title)).size, 130);
  assert.ok(items.every((i) => i.evidence && i.live_proof.includes("pending")));
});
test("presentation refuses partial and ledger needs proof, dedupes", () => {
  assert.throws(() => c.presentationPackage({ codes: "x" }));
  const p = c.presentationPackage({ codes: "a", report: "b", allFixtures: "c" });
  assert.throws(() => c.recordPresentation([], p, null));
  const l = c.recordPresentation([], p, "msg-1");
  assert.equal(c.recordPresentation(l, p, "msg-1").length, 1);
});
test("shipped rows, registry, harm, karpathy guard", () => {
  assert.equal(c.shippedRowsCheck([{ fixtureId: 1, value: 0.5 }], "nb").ok, true);
  assert.equal(c.shippedRowsCheck([], "dc").ok, false);
  const r = c.hypothesisRegistry([{ id: "h1" }]); r.revalidate("h1", true);
  assert.equal(r.read()[0].keeps, 1);
  const h = c.harmFeed(); assert.equal(h.status().verdict, "INSUFFICIENT");
  assert.throws(() => h.record({ synthetic: true }));
  assert.throws(() => c.karpathyNightly(r, [{ id: "h1", role: "verifier" }]));
});
test("signed ledger verifies, tamper fails, scored share floor", () => {
  const s = c.signLedger({ day: "2026-12-16", fp: c.fingerprint({ a: 1 }).sha256 }, "local-placeholder-key");
  assert.equal(c.verifyLedger(s, "local-placeholder-key"), true);
  assert.equal(c.verifyLedger({ ...s, day: "x" }, "local-placeholder-key"), false);
  assert.equal(c.scoredShare(24, 100).ok, false);
  assert.throws(() => c.withheldReview("cause", "", "test"));
});
test("responsible controls, export, delete, billing states", () => {
  const r = c.responsibleControls(); r.selfExclude(30);
  assert.throws(() => r.reverseExclusion("support"));
  assert.equal(c.exportAccount({ id: 1, passwordHash: "x" }).user.passwordHash, undefined);
  assert.equal(c.deleteAccount(1, ["clerk"]).vendorDeletionQueue[0].status, "queued_placeholder");
  assert.equal(c.pendingPayment({ reference: "r" }, null).state, "confirming");
  assert.equal(c.howBillingWorks().autoRenew, false);
});
test("board feed tier fence and telegram link expiry shape", () => {
  const b = { signed: true, strongestCleanPick: { id: 1 }, slips: [1], fixtures: [2] };
  assert.deepEqual(c.boardFeed(b, "free_trial").codes, []);
  assert.equal(c.boardFeed(b, "odogwu").slips.length, 1);
  assert.throws(() => c.boardFeed({ signed: false }, "odogwu"));
  const l = c.telegramLink("u1"); assert.equal(l.redeem(l.token).linked, true);
  assert.deepEqual(c.paritySnapshot({ id: "u1", tier: "jjc", quotaLeft: 3 }).doors, ["web", "telegram"]);
});
test("admin mutations need reason and step-up, screens shape", () => {
  const a = c.adminCore();
  assert.throws(() => a.mutate("op", "grant", "u1", "", Date.now()));
  assert.throws(() => a.mutate("op", "grant", "u1", "why", Date.now() - 6 * 60e3));
  a.mutate("op", "grant", "u1", "why", Date.now());
  assert.equal(a.auditLog({ actor: "op" }).length, 1);
  assert.equal(a.screens.payments([{ paid: true, entitled: false }]).mismatches.length, 1);
  assert.equal(a.screens.featureFlags([{ expiry: "2020-01-01" }])[0].alert, true);
});
test("promises: split, swap guard, reshape, paste, queue, fences", () => {
  assert.equal(c.splitSlip(Array(120).fill(1)).parts.length, 3);
  assert.throws(() => c.swapMarket({}, { storyAligned: false }));
  assert.equal(c.reshape([{ lbEv: -1 }, { lbEv: 0.1 }], "removeRisky").legs.length, 1);
  assert.equal(c.parsePastedSlip("A v B @1.50\nmystery").legs[1].confidence, "low");
  assert.equal(c.liveScores().available, false);
  assert.match(c.liveScores().label, /day one by AI search/i);
  assert.match(c.liveScores().label, /not a licensed live feed/i);
  assert.doesNotMatch(c.liveScores().label, /deferred/i);
  assert.equal(c.cornersSlip([1], false).legs.length, 0);
  assert.equal(c.feelingLuckyInApp("free_trial", {}).gated, true);
  const q = c.priorityQueue(); q.enqueue("jjc", "j"); assert.equal(q.next().job, "j");
  assert.equal(c.foundingBadge({ id: 1, priceAtJoin: 599 }, [1]).badge, "Founding");
  assert.equal(c.researchAnswer("x", []).coverage, "Not publicly available");
});
test("vendor placeholders consent-gated, edge checklist honest", () => {
  assert.equal(c.clarityTag({ consent: false, projectId: "p" }).script, null);
  assert.ok(c.clarityTag({ consent: true, projectId: "p" }).script.includes("clarity.ms"));
  assert.equal(c.metabaseViews().length, 3);
  assert.equal(c.edgeChecklist({}).every((i) => i.placeholder), true);
});
test("edge checklist ok needs dated readback evidence, boolean alone placeholder", () => {
  const allTrue = { dnssec: true, caa: true, tls12plus: true, hstsStaged: true, waf: true, turnstile: true, originLockedToTunnel: true };
  // Failing-first shape: self attested booleans never read ok.
  const bare = c.edgeChecklist(allTrue);
  assert.equal(bare.length, 7);
  assert.equal(bare.every((i) => i.placeholder && !i.ok && i.reason === "evidence_missing" && i.evidence === null), true);
  const evidence = Object.fromEntries(Object.keys(allTrue).map((k) => [k, { date: "2026-12-27", source: "dated connector readback", extra: "dropped" }]));
  const proven = c.edgeChecklist(allTrue, evidence);
  assert.equal(proven.every((i) => i.ok && !i.placeholder && i.reason === null), true);
  assert.deepEqual(proven[0].evidence, { date: "2026-12-27", source: "dated connector readback" });
  const shapes = [
    [{ date: "2026-12-27" }, "evidence_source_missing"],
    [{ source: "readback" }, "evidence_date_invalid"],
    [{ date: "not-a-date", source: "readback" }, "evidence_date_invalid"],
    [{ date: "2999-01-01", source: "readback" }, "evidence_date_in_future"],
  ];
  for (const [ev, reason] of shapes) {
    const row = c.edgeChecklist({ dnssec: true }, { dnssec: ev })[0];
    assert.equal(row.ok, false); assert.equal(row.placeholder, true); assert.equal(row.reason, reason);
  }
  const off = c.edgeChecklist({ dnssec: false }, { dnssec: { date: "2026-12-27", source: "readback" } })[0];
  assert.equal(off.ok, false); assert.equal(off.reason, "not_configured");
});
test("beta rehearsal helpers", () => {
  const cohort = c.betaCohort(1); cohort.add({ id: 1, price: 599 });
  assert.throws(() => cohort.add({ id: 2, price: 599 }));
  assert.equal(c.betaConsent(1).retentionStated, true);
  assert.equal(c.securityChecklist({}).length, 27);
  assert.equal(c.restoreDrill({ a: [1] }).ok, true);
  assert.equal(c.exitScorecardFeed({ a: 1, b: null }).pass, false);
  assert.equal(c.launchClaims([{ sample: 40, ledgerRef: "l" }])[0].publishable, true);
  assert.equal(c.rollbackRehearsal("new", "old").to, "old");
  assert.equal(c.costAlerts([{ name: "v", spent: 90, cap: 100 }]).length, 1);
});
