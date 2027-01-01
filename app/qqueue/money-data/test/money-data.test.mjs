import { test } from "node:test";
import assert from "node:assert/strict";
import * as M from "../src/index.mjs";

test("Q22 audit trail is append-only, chained, idempotent", () => {
  const a = new M.BillingAuditTrail();
  const r1 = a.append({ idempotencyKey: "k1", type: "payment", userId: "u1", amountKobo: 189900 });
  const dup = a.append({ idempotencyKey: "k1", type: "payment", userId: "u1", amountKobo: 189900 });
  assert.equal(dup.duplicate, true);
  assert.equal(a.entries.length, 1);
  a.append({ idempotencyKey: "k2", type: "refund_full", userId: "u1", amountKobo: 189900, corrects: r1.entry.id });
  assert.equal(a.verify().ok, true);
  assert.equal(a.netKobo("u1"), 0);
  assert.throws(() => a.append({ idempotencyKey: "k1", type: "payment", userId: "u1", amountKobo: 1 }), /different payload/);
  assert.throws(() => a.append({ idempotencyKey: "k3", type: "payment", userId: "u1", amountKobo: 10.5 }), /kobo/);
  assert.throws(() => a.append({ idempotencyKey: "k4", type: "payment", userId: "u1", meta: { cvv: "123" } }), /never enter/);
});

test("Q23 reconciliation reports, never adjusts; poller gated without account", async () => {
  const diff = M.reconcile(
    [{ ref: "a", amountKobo: 100 }, { ref: "b", amountKobo: 200 }, { ref: "c", amountKobo: 300 }],
    [{ ref: "a", amountKobo: 100 }, { ref: "b", amountKobo: 250 }, { ref: "d", amountKobo: 400 }]);
  assert.equal(diff.clean, false);
  assert.deepEqual(diff.matched, ["a"]);
  assert.deepEqual(diff.missingLocal, ["d"]);
  assert.deepEqual(diff.missingRemote, ["c"]);
  assert.equal(diff.amountMismatch[0].ref, "b");
  assert.match(diff.action, /human review/);
  const poller = new M.ReconciliationPoller();
  assert.equal((await poller.poll([])).status, "GATED");
  let calls = 0;
  const flaky = new M.ReconciliationPoller({ fetchStatement: async () => { calls++; throw new Error("down"); } });
  const err = await flaky.poll([]);
  assert.equal(err.status, "error"); assert.ok(err.retryInMs >= 1000);
});

test("Q24 no refunds credit only and Q24 chargeback logic fail closed", () => {
  assert.equal(M.refundDecision({ reason: "duplicate_charge", amountKobo: 500 }).decision, "credit_only");
  assert.equal(M.refundDecision({ reason: "never_activated", amountKobo: 500 }).decision, "credit_only");
  assert.equal(M.refundDecision({ reason: "duplicate_charge", amountKobo: 500, lawRequiresRefund: true }).decision, "refund_full");
  assert.equal(M.refundDecision({ reason: "changed_mind", amountKobo: 500, passUsed: true }).decision, "decline");
  assert.equal(M.refundDecision({ reason: "service_outage", amountKobo: 500 }).decision, "credit_only");
  assert.equal(M.refundDecision({ reason: "mystery", amountKobo: 500 }).decision, "human_review");
  const cb = M.chargebackAction({ amountKobo: 500, priorChargebacks: 1, evidence: {} });
  assert.equal(cb.freezeEntitlement, true);
  assert.equal(cb.autoRecharge, false);
  assert.equal(cb.accountAction, "bar_after_second_chargeback");
  assert.equal(cb.submitEvidence, false);
});

test("Q25 second rail and Q26 crypto stay gated until evidence is on record", () => {
  const rails = new M.RailRegistry();
  const refused = rails.route();
  assert.equal(refused.routed, false);
  assert.equal(refused.tried.length, 3);
  assert.equal(rails.enable("second_rail", {}).enabled, false);
  // An opened account alone is not enough: written pre-qualification
  // on the gambling-adjacent stance must be on record (Q25).
  const noEvidence = rails.enable("second_rail", { accountConnected: true });
  assert.equal(noEvidence.enabled, false);
  assert.ok(noEvidence.missing.includes("stance"));
  const wrongStance = rails.enable("second_rail", { accountConnected: true,
    writtenPrequalification: { stance: "undecided", source: "email", at: "2026-12-17" } });
  assert.equal(wrongStance.enabled, false);
  // Crypto needs the four written terms named, not a bare flag (Q26).
  const crypto = rails.enable("crypto_stablecoin",
    { accountConnected: true, writtenTerms: { webhookScheme: "hmac" } });
  assert.equal(crypto.enabled, false);
  assert.deepEqual(crypto.missing, ["minimums", "coins", "refundPath"]);
  assert.equal(rails.enable("second_rail", { accountConnected: true,
    writtenPrequalification: { stance: "gambling-adjacent-accepted",
      source: "provider letter", at: "2026-12-17" } }).enabled, true);
  const routed = rails.route({ prefer: "primary_hosted_checkout" });
  assert.equal(routed.railId, "second_rail");
  assert.deepEqual(routed.tried.map((t) => t.railId),
    ["primary_hosted_checkout", "second_rail"]);
  assert.ok(rails.audit.some((a) => a.action === "enable_refused"));
  assert.ok(rails.audit.some((a) => a.action === "routed"));
});

test("Q27 no KYC at all and Q28 VAT gate", () => {
  // Decision: no KYC at any amount, so this module exports no KYC
  // tiers, requirement or vendor gate for a caller to wire in.
  assert.equal(M.KYC_TIERS, undefined);
  assert.equal(M.kycRequirement, undefined);
  const s = M.sliceStatus();
  assert.ok(s.builtLocal.some((x) => /Q27 no KYC/.test(x)), s.builtLocal.join(", "));
  assert.ok(!s.gated.some((x) => /KYC/i.test(x)), s.gated.join(", "));
  assert.equal(M.vatBreakdown({ grossKobo: 107500 }).status, "GATED");
  const v = M.vatBreakdown({ grossKobo: 107500, rateBps: 750 });
  assert.equal(v.vatKobo, 7500); assert.equal(v.netKobo, 100000);
});

test("Q29 email audit, Q31 support, Q32 lifecycle, Q34 conversion", () => {
  const email = new M.EmailAudit();
  assert.equal(email.canSend("a@b.ng", "winback").allowed, false);
  assert.equal(email.canSend("a@b.ng", "receipt").allowed, true);
  email.handleBounce("a@b.ng", "hard");
  assert.equal(email.canSend("a@b.ng", "receipt").allowed, false);
  assert.equal(email.deliverability().dkim, "PLACEHOLDER");
  const ticket = M.triageTicket({ subject: "I paid but no access", at: "2026-12-15T10:00:00Z" });
  assert.equal(ticket.category, "money"); assert.equal(ticket.autoSend, false);
  assert.equal(M.lifecycleMove("trial", "paid").ok, true);
  assert.equal(M.lifecycleMove("cancelled", "grace").ok, false);
  assert.equal(M.dunningStep(3).step, "retry_and_email_day_3");
  assert.equal(M.dunningStep(9).step, "expire");
  const f = M.funnel(["visit", "visit", "trial_start", "checkout_start", "paid"]);
  assert.equal(f.paidRate, 1);
  assert.equal(M.conversionGuard({ priceShownBeforePay: true, renewalTermsShown: true, cancelPathSteps: 2 }).ok, true);
  assert.equal(M.conversionGuard({ priceShownBeforePay: false, renewalTermsShown: true, cancelPathSteps: 9, preTickedUpsell: true }).problems.length, 3);
});

test("Q35 RLS pooling guard", () => {
  const pool = new M.PoolGuard();
  assert.throws(() => pool.checkout("c1", null), /without a user id/);
  const lease = pool.checkout("c1", "u1");
  assert.match(lease.sql[1], /set_config\('app\.user_id', 'u1', true\)/);
  assert.throws(() => pool.assertOwns("c1", "u2"), /another user/);
  assert.equal(pool.assertOwns("c1", "u1"), true);
  pool.checkin("c1");
  assert.throws(() => pool.assertOwns("c1", "u1"), /not leased/);
  assert.match(pool.policySql("passes")[2], /FORCE|USING/);
  assert.throws(() => pool.policySql("passes; drop table x"), /bad table/);
});

test("Q36 quota ledger never goes negative and is idempotent", () => {
  const q = new M.QuotaLedger();
  q.post({ idempotencyKey: "g1", userId: "u1", quota: "chat", delta: 10, reason: "grant" });
  const spend = q.post({ idempotencyKey: "s1", userId: "u1", quota: "chat", delta: -4 });
  assert.equal(spend.balance, 6);
  assert.equal(q.post({ idempotencyKey: "s1", userId: "u1", quota: "chat", delta: -4 }).duplicate, true);
  const over = q.post({ idempotencyKey: "s2", userId: "u1", quota: "chat", delta: -99 });
  assert.equal(over.rejected, "insufficient quota");
  assert.equal(q.balance("u1", "chat"), 6);
  assert.equal(q.verify().ok, true);
});

test("Q37 pass windows, stacking and Lagos display", () => {
  const pass = M.passWindow({ startsAt: "2026-12-15T22:59:00Z", days: 1 });
  assert.equal(M.passActive(pass, "2026-12-15T22:59:00Z"), true);
  assert.equal(M.passActive(pass, pass.endsAt), false);
  const stacked = M.stackPass(pass, { days: 7, at: "2026-12-16T00:00:00Z" });
  assert.equal(stacked.startsAt, pass.endsAt);
  const fresh = M.stackPass(pass, { days: 7, at: "2027-01-01T00:00:00Z" });
  assert.equal(fresh.startsAt, "2027-01-01T00:00:00.000Z");
  assert.match(M.lagosTime("2026-12-15T10:00:00Z"), /WAT/);
  assert.ok(M.passEdgeCases().length >= 5);
});

test("Q40 backup health, Q41 retention and erasure", () => {
  const now = "2026-12-15T12:00:00Z";
  assert.equal(M.backupHealth({ lastBackupAt: "2026-12-15T11:30:00Z", lastDrillAt: "2026-12-01T00:00:00Z", now }).ok, true);
  assert.equal(M.backupHealth({ now }).problems.length, 2);
  assert.equal(M.retentionDue("security_logs", "2024-12-15T12:00:00Z", { now }).due, true);
  assert.equal(M.retentionDue("security_logs", "2025-01-01T00:00:00Z", { now }).due, false, "keep everything 2 years");
  assert.equal(M.retentionDue("security_logs", "2025-01-01T00:00:00Z", { legalHold: true, now }).due, false);
  assert.equal(M.erasurePlan({ userId: "u1", legalHold: true }).status, "blocked_legal_hold");
  assert.ok(M.erasurePlan({ userId: "u1" }).steps.length >= 6);
});

test("Q42 metrics as code", () => {
  const reg = M.coreMetrics();
  assert.ok(reg.list().length >= 6);
  assert.throws(() => reg.define({ id: "mrr_kobo", name: "x", definition: "y", owner: "z", unit: "kobo" }), /already defined/);
  assert.throws(() => reg.define({ id: "new" }), /needs/);
  assert.equal(M.mrrKobo([{ priceKobo: 189900, days: 7 }]), Math.round(189900 * 30 / 7));
});

test("Q43 bundle hardening and Q44 licence register", () => {
  const clean = M.bundleCheck({ files: [{ name: "app.js", bytes: 1000, content: "hello" }] });
  assert.equal(clean.ok, true);
  const dirty = M.bundleCheck({ files: [
    { name: "app.js.map", bytes: 10, content: "" },
    { name: ".env", bytes: 10, content: "" },
    { name: "app.js", bytes: 10, content: "key sk_live_fakefakefake" },
  ] });
  assert.equal(dirty.ok, false); assert.equal(dirty.problems.length, 3);
  const lic = new M.LicenceRegister();
  lic.add({ name: "react", licence: "MIT", commercialUse: true });
  lic.add({ name: "mystery-lib", licence: "unknown" });
  assert.equal(lic.shipReady().ok, false);
  assert.equal(lic.blockers()[0].name, "mystery-lib");
});

test("Q38 fixture lookup keeps one universe, senior beats junior", () => {
  const fx = new M.FixtureLookup();
  assert.equal(fx.add({ eventId: "e1", home: "Arsenal", away: "Chelsea", kickoff: "2026-12-20T17:30:00Z", source: "other_feed" }).added, false);
  assert.equal(fx.add({ eventId: "e2", home: "Arsenal", away: "Chelsea", kickoff: "2026-12-20T15:00:00Z", source: "sportybet_ng", level: "junior" }).added, true);
  assert.equal(fx.add({ eventId: "e3", home: "Arsenal", away: "Chelsea", kickoff: "2026-12-20T17:30:00Z", source: "sportybet_ng", level: "senior" }).added, true);
  assert.equal(fx.get("e2"), null);
  assert.equal(fx.byTeam("arsenal").length, 1);
  assert.equal(fx.byDay("2026-12-20").length, 1);
});

test("Q39 migration discipline", () => {
  assert.equal(M.migrationLint({ filename: "0002_add_billing_audit.sql", sql: "CREATE TABLE t (id text);" }).ok, true);
  assert.equal(M.migrationLint({ filename: "bad.sql", sql: "" }).ok, false);
  const drop = M.migrationLint({ filename: "0003_drop_old.sql", sql: "DROP TABLE old;" });
  assert.equal(drop.ok, false); assert.equal(drop.problems.length, 2);
  const contract = M.migrationLint({ filename: "0003_drop_old.sql",
    sql: "-- phase: contract\nDROP TABLE old;", rollbackNote: "restore from snapshot 2026-12-15" });
  assert.equal(contract.ok, true);
  assert.equal(M.migrationOrder(["0002_b.sql", "0001_a.sql"]).ordered[0], "0001_a.sql");
  assert.equal(M.migrationOrder(["0001_a.sql", "0001_b.sql"]).ok, false);
});

test("slice status lists built and gated work", () => {
  const s = M.sliceStatus();
  assert.equal(s.builtLocal.length, 23);
  assert.ok(s.gated.length >= 5);
});

// Guard: sliceStatus labels pin to checklist titles (Q22 to Q44), so a
// numbering slip fails here instead of in an audit. Q30 real inboxes and
// Q33 revenue operations have no builder in this slice, so no entry may
// claim them.
test("sliceStatus labels match checklist titles", () => {
  const titles = {
    Q22: /billing/, Q23: /reconciliation/, Q24: /refund|chargeback/,
    Q25: /rail/, Q26: /crypto/, Q27: /no KYC/, Q28: /VAT/,
    Q29: /email/, Q31: /support/, Q32: /lifecycle/, Q34: /conversion/,
    Q35: /RLS/, Q36: /quota/, Q37: /pass/, Q38: /fixture/,
    Q39: /migration/, Q40: /backup/, Q41: /retention|erasure/,
    Q42: /metrics/, Q43: /bundle/, Q44: /licence/,
  };
  const s = M.sliceStatus();
  for (const entry of s.builtLocal) {
    const label = entry.slice(0, 3);
    assert.ok(titles[label], `unexpected sliceStatus label: ${entry}`);
    assert.match(entry, titles[label], entry);
  }
  assert.deepEqual(s.gated, [
    "live payment rails and accounts (Q23, Q26)",
    "crypto enablement, written provider terms (Q26)",
    "VAT rate and treatment, accountant (Q28)",
    "sending domain DNS for SPF, DKIM, DMARC (Q29)",
    "live money on a real rail (Q24 credit only policy is decided)",
    "backup store and PITR on a real database (Q40)",
    "retention purge job on the live database (Q41: 2 years decided)",
  ]);
});
