// Independent adversarial review of PR 442 (head 0c00cd0), separate reviewer.
// Each test names the escape it closes. Local only, $0 spend.
import test from "node:test";
import assert from "node:assert/strict";
import * as g from "../beta-gaps/gaps.mjs";
import { WebhookGuard } from "../qqueue/ai-security/src/webhook.mjs";

test("105 tier fence: unknown, missing or miscased tier never gets full slips", () => {
  const b = { signed: true, stale: false, slips: ["S"], fixtures: [1], strongestCleanPick: 9 };
  for (const tier of ["FREE_TRIAL", "unknown", null, undefined, ""]) {
    assert.throws(() => g.earlyReportPlan(b, tier), /unknown tier/, String(tier));
  }
  assert.equal(g.earlyReportPlan(b, "free_trial").gated, true);
  assert.equal(g.earlyReportPlan(b, "jjc").gated, false);
});

test("131/244/245/256 consent is boolean true only, never a truthy string", () => {
  assert.equal(g.lotteryGate({ acknowledged: "false" }).allowed, false);
  assert.equal(g.umamiEvent({ consent: "false", name: "x" }).queued, false);
  assert.equal(g.clarityPlan({ consent: "false", projectId: "x" }).load, false);
  assert.equal(g.pricingResearch({ joinedDay: 1, todayDay: 9, consented: "false" }).invite, false);
  const unsigned = g.betaConsentPlan("u1");
  assert.equal(unsigned.consented, false);
  assert.equal(unsigned.signedAt, undefined);
  assert.equal(g.betaConsentPlan("u1", true).consented, true);
  assert.ok(g.betaConsentPlan("u1", true).signedAt);
});

test("131 harm order: unknown variance sorts last, never first", () => {
  const ordered = g.harmOrder([
    { name: "unknown", variance: NaN }, { name: "clean", variance: 1 }, { name: "missing" },
  ]);
  assert.equal(ordered[0].name, "clean");
  assert.deepEqual(ordered.slice(1).map((s) => s.name).sort(), ["missing", "unknown"]);
});

test("137/154 numeric guards: FX baseline and pass days must be sane", () => {
  assert.throws(() => g.fxGuard(0, 100), /baseline/);
  assert.throws(() => g.fxGuard(-5, 100), /baseline/);
  assert.throws(() => g.stackPasses([{ days: -7 }]), /days/);
  assert.throws(() => g.stackPasses([{ days: 1.5 }]), /days/);
});

test("146 email domain is validated before it becomes a subdomain", () => {
  for (const domain of ["evil.com/../../x", "a b.com", "-bad.com", "nodot"]) {
    const p = g.emailPlan({ domain });
    assert.equal(p.subdomain, null, domain);
    assert.ok(p.gate, domain);
  }
  assert.equal(g.emailPlan({ domain: "example.com" }).subdomain, "mail.example.com");
});

test("175 webhook replay: event id type juggling cannot replay", () => {
  const guard = new WebhookGuard({ secret: "local-test-secret" });
  const ts = 1_000_000, body = "{}";
  const sig = guard.sign(ts, body);
  assert.equal(guard.verify({ timestamp: ts, rawBody: body, signature: sig, eventId: 1, now: ts }).ok, true);
  assert.deepEqual(
    guard.verify({ timestamp: ts, rawBody: body, signature: sig, eventId: "1", now: ts }),
    { ok: false, reason: "replay" });
  assert.equal(guard.verify({ timestamp: "x", rawBody: body, signature: sig, eventId: "e2", now: ts }).ok, false);
});

test("176 custody: copies and rehearsal are proven inputs, not defaults", () => {
  assert.equal(g.custodyDrill({ copies: 0, kms: false }).rehearsedLocal, false);
  assert.equal(g.custodyDrill({ copies: "2", kms: "no" }).copiesOk, false);
  assert.equal(g.custodyDrill({ copies: "2", kms: "no" }).gate, "HSM or KMS if available");
  assert.equal(g.custodyDrill({ copies: 2, kms: false, rehearsed: true }).rehearsedLocal, true);
});

test("180 attestation: object fields, schema keys and alias names cannot hide credentials", () => {
  assert.equal(g.adapterAttestation({ schema: { fields: [{ name: "password" }] } }).ok, false);
  assert.equal(g.adapterAttestation({ schema: { password: { type: "string" } } }).ok, false);
  assert.equal(g.adapterAttestation({ schema: { fields: ["pwd", "bearer", "privateKey", "otp", "sessionId", "cookie"] } }).ok, false);
  assert.equal(g.adapterAttestation({}).ok, false);
  assert.equal(g.adapterAttestation({ schema: { fields: ["code", "bookmaker"] } }).ok, true);
});

test("191 watchdog: real clock parse, empty board and blank cause alert", () => {
  assert.equal(g.boardWatchdog({ atWat: "6:29", board: null }).alert, false);
  assert.equal(g.boardWatchdog({ atWat: "06:30", board: null }).alert, true);
  assert.equal(g.boardWatchdog({ atWat: "07:00", board: {} }).alert, true);
  assert.equal(g.boardWatchdog({ atWat: "07:00", board: { withheld: true, withheldCause: "  " } }).alert, true);
  assert.throws(() => g.boardWatchdog({ atWat: "99:99", board: null }), /atWat/);
  assert.equal(g.boardWatchdog({ atWat: "07:00", board: { slips: 3 } }).alert, false);
});

test("214 boundary: side-effect, dynamic and require imports in web or bot are caught", () => {
  const bad = [
    { path: "web/a.mjs", source: "import 'pg'" },
    { path: "web/a.mjs", source: "const x = await import('pg')" },
    { path: "bot/a.cjs", source: "const pg = require('pg')" },
    { path: "app/web/a.mjs", source: "import pg from 'pg'" },
    { path: "app/bot/a.mjs", source: "import Stripe from 'stripe'" },
  ];
  for (const f of bad) assert.equal(g.boundaryCheck([f]).ok, false, f.source);
  assert.equal(g.boundaryCheck([{ path: "web/a.mjs", source: "import x from 'pgfoo'" }]).ok, true);
  assert.equal(g.boundaryCheck([{ path: "worker/a.mjs", source: "import pg from 'pg'" }]).ok, true);
});

test("218/219/220 release notes, SLA case and weakened tests", () => {
  assert.deepEqual(g.changelog(["feat!: drop", "fix(api)!: drop2"]).feat, ["drop"]);
  assert.deepEqual(g.changelog(["feat!: drop", "fix(api)!: drop2"]).fix, ["drop2"]);
  assert.equal(g.issueSla("SEV1").hours, 4);
  assert.throws(() => g.issueSla("sev0"), /severity/);
  assert.equal(g.weakenedTestFlag("- assert.equal(x, 1)\n+ assert.ok(1)").flagged, true);
  assert.equal(g.weakenedTestFlag("- assert.equal(x, 1)").flagged, true);
  assert.equal(g.weakenedTestFlag("- assert.equal(x, 1)\n+ assert.equal(x, 2)").flagged, false);
});

test("255/257/258 cohort count, quota sanity and empty support queue", () => {
  assert.equal(g.betaCohortPlan(["a", "b"]).recruited, 2);
  assert.equal(g.betaCohortPlan(Array(60).fill("x")).overCapacity, true);
  const q = g.quotaPlan([{ tier: "jjc", cost: 10, queries: 0, revenue: 20 },
    { tier: "x", cost: -5, queries: 5, revenue: 0 }]);
  assert.equal(q[0].costPerQuery, null);
  assert.equal(q[1].marginOk, false);
  assert.equal(g.supportPlan().inWindowPct, null);
});

test("273 claims: evidence must be an https link and sample a real number", () => {
  const base = { text: "70% hits", sample: 52, ledgerRef: "L1" };
  assert.equal(g.launchClaimPlan([{ ...base, evidenceUrl: "javascript:alert(1)" }])[0].publishable, false);
  assert.equal(g.launchClaimPlan([{ ...base, sample: "52", evidenceUrl: "https://example.invalid/e" }])[0].publishable, false);
  assert.equal(g.launchClaimPlan([{ ...base, evidenceUrl: "https://example.invalid/e" }])[0].publishable, true);
});
