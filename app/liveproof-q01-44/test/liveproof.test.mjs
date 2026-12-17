import test from "node:test";
import assert from "node:assert/strict";
import { randomBytes } from "node:crypto";
import { readFile } from "node:fs/promises";
import * as lp from "../src/index.mjs";

test("Q01 worldwide except blocked list at signup and checkout", () => {
  assert.equal(lp.signupCountryCheck({ country: "NG" }).allowed, true);
  assert.equal(lp.checkoutCountryCheck({ country: "ng" }).allowed, true);
  assert.equal(lp.signupCountryCheck({ country: "GH" }).allowed, true);
  assert.equal(lp.checkoutCountryCheck({}).allowed, false);
  assert.equal(lp.signupCountryCheck({ country: "Nigeria" }).allowed, false);
  assert.equal(lp.countryGate({ country: "GH", blocked: ["GH"] }).allowed, false);
  assert.match(lp.countryGate({ country: "KE" }).reason, /worldwide except blocked list/);
});

test("Q05 PII strip proof: nothing personal survives, raw never sent", () => {
  const r = lp.stripForFallback({
    text: "I am Adaeze Example, adaeze@example.com, +234 801 234 5678, card 4242 4242 4242 4242, why did this pick lose?",
    profile: { name: "Adaeze Example" },
  });
  assert.equal(r.blocked, false);
  assert.equal(r.proof.rawSent, false);
  for (const leak of ["Adaeze", "adaeze@example.com", "801", "4242"])
    assert.ok(!r.send.includes(leak), `leaked ${leak}`);
  assert.ok(r.proof.stripped.email >= 1 && r.proof.payloadHash.length === 64);
  assert.ok(!JSON.stringify(r.proof).includes("adaeze"));
});

test("Q06 route log is hash chained and measures template share", () => {
  const log = new lp.RouteLog();
  assert.equal(log.ask("show today codes", { codes: [] }).route, "template");
  assert.equal(log.ask("what is my balance", { balance: 3 }).intent, "balance");
  log.ask("why did this leg lose, explain the rationale");
  assert.deepEqual(log.stats(), { total: 3, template: 2, model: 1, templateSharePct: 66.7 });
  assert.equal(log.verify().ok, true);
  log.entries[0] = { ...log.entries[0], intent: "tampered" };
  assert.equal(log.verify().ok, false);
});

test("Q07/Q40 restore drill round-trips encrypted snapshot locally", async () => {
  const tables = { passes: [{ id: 1 }, { id: 2 }], billing_events: [{ id: 1 }] };
  const ok = await lp.restoreDrill({ tables, key: randomBytes(32),
    now: "2026-12-16T09:00:00.000Z", lastBackupAt: "2026-12-16T08:00:00.000Z" });
  assert.equal(ok.ok, true);
  assert.deepEqual(ok.rowCounts, { passes: 2, billing_events: 1 });
  assert.equal(ok.alert, null);
  const stale = await lp.restoreDrill({ tables, key: randomBytes(32),
    now: "2026-12-17T10:00:00.000Z", lastBackupAt: "2026-12-16T08:00:00.000Z" });
  assert.match(stale.alert, /25 hours/);
  await assert.rejects(() => lp.restoreDrill({ tables, key: Buffer.alloc(4) }), /32 bytes/);
});

test("Q09 claims checker refuses thin, banned, and unlabelled claims", () => {
  assert.equal(lp.checkPublicCopy({ headline: "Guaranteed profit" }).allowed, false);
  assert.equal(lp.checkPublicCopy({ headline: "We hit 80% last week" }).allowed, false);
  assert.equal(lp.checkPublicCopy({ headline: "Join 10,000+ users" }).allowed, false);
  const good = lp.checkPublicCopy({
    headline: "Scored record to 15 Dec 2026",
    claim: { kind: "performance", sampleSize: 120, hitRate: 0.61, statedConfidence: 0.6,
      clv: 0.02, coveragePct: 98, flatStakeRoi: 0.01, asOfDate: "2026-12-15", reproducible: true },
  });
  assert.equal(good.allowed, true, good.reasons.join("; "));
});

test("Q10 fingerprint must precede kickoff and match at scoring", () => {
  const fp = new lp.FingerprintProof();
  const bundle = { date: "2026-12-16", picks: [{ id: "a", odds: 1.8 }] };
  const late = fp.publish("2026-12-16", bundle,
    { firstKickoffAt: "2026-12-16T12:00:00Z", at: "2026-12-16T12:30:00Z" });
  assert.equal(late.ok, false);
  const pub = fp.publish("2026-12-16", bundle,
    { firstKickoffAt: "2026-12-16T12:00:00Z", at: "2026-12-16T08:00:00Z" });
  assert.equal(pub.ok, true);
  assert.equal(pub.publishBeforeKickoffMinutes, 240);
  assert.equal(fp.score("2026-12-16", { ...bundle, picks: [] }, { won: 0 },
    { at: "2026-12-16T22:00:00Z" }).ok, false);
  assert.equal(fp.score("2026-12-16", bundle, { won: 1 },
    { at: "2026-12-16T22:00:00Z" }).ok, true);
  assert.equal(fp.verify().ok, true);
});

test("Q14 harm UI: lottery last and gated, exclusion irreversible", () => {
  const slips = [{ label: "Lottery", odds: 5000 }, { label: "Steady", odds: 2.1 },
    { label: "Balanced", odds: 5.4 }];
  const r = lp.harmUiCheck({ slips, minutesActive: 75,
    selfExclusion: { until: "2027-01-16T00:00:00Z" } });
  assert.equal(r.ok, true, r.problems.join("; "));
  assert.equal(r.orderedLabels[0], "Steady");
  assert.equal(r.lotteryVisible, false);
  assert.equal(r.reminder.remind, true);
  assert.equal(r.exclusion.canReverseEarly, false);
  const acked = lp.harmUiCheck({ slips, lotteryAcknowledged: true });
  assert.equal(acked.lotteryVisible, true);
});

test("Q15 missed-board job credits once, audits, and messages", () => {
  const job = new lp.MissedBoardJob();
  const passes = [
    { id: "p1", userId: "u1", active: true, expiresAt: "2026-12-20T00:00:00Z" },
    { id: "p2", userId: "u2", active: false, expiresAt: "2026-12-10T00:00:00Z" },
  ];
  const first = job.run({ boardDate: "2026-12-16", boardPublished: false, passes });
  assert.equal(first.credited.length, 1);
  assert.equal(first.credited[0].newExpiry, "2026-12-21T00:00:00.000Z");
  assert.equal(job.audit.length, 1);
  assert.equal(job.messages.length, 1);
  const rerun = job.run({ boardDate: "2026-12-16", boardPublished: false, passes });
  assert.equal(rerun.credited.length, 0);
  assert.equal(job.run({ boardDate: "2026-12-17", boardPublished: true, passes }).credited.length, 0);
});

test("Q22 billing proof: user view, cancellation proof, tamper check", () => {
  const b = new lp.BillingProof();
  b.record({ idempotencyKey: "k1", type: "payment", userId: "u1", amountKobo: 189900, ref: "fake_1" });
  const dup = b.record({ idempotencyKey: "k1", type: "payment", userId: "u1", amountKobo: 189900, ref: "fake_1" });
  assert.equal(dup.duplicate, true);
  b.record({ idempotencyKey: "k2", type: "cancellation", userId: "u1", ref: "fake_cancel_1" });
  assert.equal(b.userView("u1").length, 2);
  assert.equal(b.userView("u2").length, 0);
  assert.equal(b.cancellationProof("u1").cancelled, true);
  assert.equal(b.cancellationProof("u2").cancelled, false);
  assert.equal(b.verify().ok, true);
  assert.throws(() => b.record({ idempotencyKey: "k3", type: "payment", userId: "u1",
    meta: { cardNumber: "4242" } }), /never enter/);
});

test("Q23 reconciliation poller on fake fixtures reports, never adjusts", async () => {
  const fx = JSON.parse(await readFile(new URL("../fixtures/fake-payments.json", import.meta.url), "utf8"));
  const pending = lp.pendingToPoll(fx.localRows, { now: Date.parse("2026-12-16T08:25:00Z") });
  assert.deepEqual(pending.map((r) => r.ref), ["fake_ref_002"]);
  assert.equal(lp.webhookAmountCheck({
    order: { ref: "fake_ref_001", amountKobo: 189900 },
    webhook: { ref: "fake_ref_001", amountKobo: 189900, currency: "NGN" } }).ok, true);
  const bad = lp.webhookAmountCheck({
    order: { ref: "fake_ref_001", amountKobo: 189900 },
    webhook: { ref: "fake_ref_001", amountKobo: 100, currency: "NGN" } });
  assert.equal(bad.ok, false);
  assert.match(bad.action, /hold entitlement/);
  const result = await lp.pollFakeStatement({ localRows: fx.localRows, fakeStatement: fx.fakeStatement });
  assert.equal(result.status, "ok");
  assert.equal(result.clean, false);
  assert.deepEqual(result.missingLocal, ["fake_ref_004"]);
  assert.deepEqual(result.missingRemote, ["fake_ref_003"]);
  assert.match(result.action, /human review/);
});

test("Q35 RLS simulator denies cross-user access on every table", () => {
  const rls = new lp.RlsSimulator();
  for (const table of lp.RLS_TABLES) {
    rls.seed(table, { id: `${table}-a`, user_id: "user_a" });
    rls.seed(table, { id: `${table}-b`, user_id: "user_b" });
  }
  const report = rls.crossUserReport();
  assert.equal(report.ok, true, JSON.stringify(report.report));
  // Pooled connection reuse: same conn id, second user sees only own rows.
  assert.equal(rls.session("conn-9", "user_a", (v) => v.select("passes")).length, 1);
  assert.equal(rls.session("conn-9", "user_b", (v) => v.select("passes"))[0].user_id, "user_b");
  assert.throws(() => rls.session("conn-9", "user_b",
    (v) => v.insert("passes", { id: "x", user_id: "user_a" })), /WITH CHECK/);
  assert.throws(() => rls.session("conn-9", "user_b",
    (v) => v.update("passes", "passes-a", { user_id: "user_b" })), /denied/);
  const sql = lp.rlsSql();
  for (const table of lp.RLS_TABLES) {
    assert.ok(sql.includes(`ALTER TABLE ${table} FORCE ROW LEVEL SECURITY`));
    assert.ok(sql.includes(`CREATE POLICY ${table}_own_rows`));
  }
});

test("Q36 quota spends are atomic under concurrency and idempotent", async () => {
  const q = new lp.AtomicQuota();
  q.grant({ idempotencyKey: "g1", userId: "u1", quota: "conversions", delta: 5 });
  const spends = await Promise.all(Array.from({ length: 10 }, (_, i) =>
    q.spend({ idempotencyKey: `s${i}`, userId: "u1", quota: "conversions", delta: 1 })));
  assert.equal(spends.filter((s) => s.entry).length, 5);
  assert.equal(spends.filter((s) => s.rejected).length, 5);
  assert.equal(q.balance("u1", "conversions"), 0);
  const replay = await q.spend({ idempotencyKey: "s0", userId: "u1", quota: "conversions", delta: 1 });
  assert.equal(replay.duplicate, true);
  assert.equal(q.balance("u1", "conversions"), 0);
  await assert.rejects(
    q.spend({ idempotencyKey: "s0", userId: "u1", quota: "conversions", delta: 2 }),
    /different payload/);
  assert.equal(q.verify().ok, true);
});

test("Q38 fixture aliases, trigram, filters, entitlement inside query", () => {
  const fx = new lp.AliasFixtureLookup();
  assert.equal(fx.add({ eventId: "e1", home: "Man Utd", away: "Spurs",
    kickoff: "2026-12-16T20:00:00Z", source: "sportybet_ng", league: "EPL" }).added, true);
  assert.equal(fx.add({ eventId: "e2", home: "Wolves", away: "Brighton",
    kickoff: "2026-12-16T20:00:00Z", source: "other_source", league: "EPL" }).added, false);
  fx.add({ eventId: "e3", home: "Wolverhampton Wanderers", away: "Brighton and Hove Albion",
    kickoff: "2026-12-17T20:00:00Z", source: "sportybet_ng", league: "EPL" });
  const hit = fx.search({ query: "manchester united", day: "2026-12-16" });
  assert.equal(hit[0].eventId, "e1");
  assert.equal(hit[0].home, "Manchester United");
  assert.equal(fx.search({ query: "wolves", entitledLeagues: ["LaLiga"] }).length, 0);
  assert.equal(fx.search({ query: "wolves", entitledLeagues: ["EPL"] })[0].eventId, "e3");
  assert.ok(lp.trigramSimilarity("Manchester United", "Manchester United") > 0.9);
});

test("registry covers Q01 to Q44 with an exact gate per item", () => {
  const s = lp.sliceStatus();
  assert.equal(s.total, 44);
  assert.equal(s.ready.length + s.gated.length, 44);
  for (const item of s.items) {
    assert.ok(item.liveGate.length > 20, `${item.q} gate too thin`);
    assert.ok(item.proof.length > 10, `${item.q} proof missing`);
  }
  for (const q of ["Q01", "Q05", "Q06", "Q07", "Q09", "Q10", "Q14", "Q15",
    "Q22", "Q23", "Q35", "Q36", "Q38"])
    assert.ok(s.ready.includes(q), `${q} should be ready`);
  // Q27 decision: no KYC at all. What remains is sanctions scope for
  // crypto, never a KYC vendor or threshold.
  const q27 = s.items.find((i) => i.q === "Q27");
  assert.match(q27.liveGate, /no KYC at all/);
  assert.match(q27.liveGate, /sanctions/);
  assert.doesNotMatch(q27.liveGate, /vendor chosen|KYC and sanctions scope/);
});

test("Q09 claims ledger: verdicts recorded, publish bound to exact copy", () => {
  const ledger = new lp.ClaimsLedger();
  const bad = ledger.record({ headline: "Guaranteed profit", surface: "home" });
  assert.equal(bad.allowed, false);
  assert.equal(ledger.mayPublish(bad.seq, { headline: "Guaranteed profit" }).ok, false);
  const copy = { headline: "Scored record", body: "Every pick is scored after full time.",
    claim: { kind: "performance", sampleSize: 120, hitRate: 0.55,
      statedConfidence: 0.56, clv: 0.01, coveragePct: 90, flatStakeRoi: -0.02,
      asOfDate: "2026-12-17", reproducible: true }, surface: "record" };
  const good = ledger.record(copy);
  assert.equal(good.allowed, true, JSON.stringify(good.reasons));
  assert.equal(ledger.mayPublish(good.seq, copy).ok, true);
  assert.equal(ledger.mayPublish(good.seq,
    { ...copy, body: "Edited after the check." }).ok, false);
  assert.equal(ledger.mayPublish(999, copy).ok, false);
  assert.equal(ledger.verify().ok, true);
  assert.deepEqual(ledger.summary(), { checks: 2, allowed: 1, refused: 1 });
});
