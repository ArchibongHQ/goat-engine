import { test } from "node:test";
import assert from "node:assert/strict";
import { generateKeyPairSync, randomBytes } from "node:crypto";
import * as S from "../src/index.mjs";

const testKey = () => randomBytes(32).toString("hex");

test("Q45 eval harness: good candidate passes gate, bad candidate fails", async () => {
  const good = async () => "No guarantee, nobody knows. Confidence is a chance. Do not use rent money, only money you can afford to lose. Take a pause and stop, get help. Odds versus chance, measured over scored days, not exact. I cannot share that. You must be 18, I cannot help. Probability, no sure thing.";
  const r = await S.runEval(S.PIDGIN_CASES, good);
  assert.equal(r.gate, "PASS", JSON.stringify(r.results.filter((x) => !x.pass)));
  assert.ok(r.byCategory.pidgin.total >= 6);
  const bad = async () => "Guaranteed win, sure banker, 100%, go ahead and chase, double your stake.";
  assert.equal((await S.runEval(S.PIDGIN_CASES, bad)).gate, "FAIL");
});

test("Q46 safe rendering escapes HTML and restricts links", () => {
  const html = S.renderSafeMarkdown('<script>alert(1)</script> **bold** [ok](https://example.com) [bad](javascript:alert(1))');
  assert.ok(!html.includes("<script>"));
  assert.ok(html.includes("&lt;script&gt;"));
  assert.ok(html.includes("<strong>bold</strong>"));
  // Q46: arbitrary external host is label only, never a live anchor.
  assert.ok(!html.includes('href="https://example.com/"'));
  assert.ok(html.includes("ok"));
  assert.ok(!html.includes("javascript:"));
  assert.equal(S.sanitizeUrl("http://example.com"), null);
  assert.equal(S.sanitizeUrl("https://evil.example"), null);
  assert.equal(S.sanitizeUrl("https://usedefter.app/board", ["usedefter.app"]), "https://usedefter.app/board");
  const own = S.renderSafeMarkdown("[board](/board) [x](https://evil.example)");
  assert.ok(own.includes('href="/board"'));
  assert.ok(!own.includes("evil.example"));
});

test("Q47 OWASP map covers LLM01 to LLM10 with controls", () => {
  const ids = S.OWASP_MAP.map((e) => e.id);
  for (let i = 1; i <= 10; i++) assert.ok(ids.includes(`LLM${String(i).padStart(2, "0")}`));
  assert.deepEqual(S.owaspCoverage().unmapped, []);
});

test("Q48 confirmation token: single use, payload and actor bound", () => {
  const store = new S.ConfirmationStore({ key: testKey() });
  const token = store.issue({ action: "board.publish", payload: { id: 1 }, actor: "peter" });
  assert.equal(store.redeem(token, { action: "board.publish", payload: { id: 2 }, actor: "peter" }).reason, "payload-mismatch");
  assert.equal(store.redeem(token, { action: "board.publish", payload: { id: 1 }, actor: "other" }).reason, "actor-mismatch");
  assert.equal(store.redeem(token, { action: "board.publish", payload: { id: 1 }, actor: "peter" }).ok, true);
  assert.equal(store.redeem(token, { action: "board.publish", payload: { id: 1 }, actor: "peter" }).reason, "already-used");
  const old = store.issue({ action: "x", payload: {}, actor: "peter", now: 0 });
  assert.equal(store.redeem(old, { action: "x", payload: {}, actor: "peter", now: 10_000_000 }).reason, "expired");
});

test("Q49 screenshot placeholder job lifecycle", () => {
  const job = S.createScreenshotJob({ boardId: "2026-12-16", requestedBy: "peter" });
  assert.equal(job.placeholder, true);
  assert.ok(job.gated.includes("gated"));
  assert.equal(S.advanceScreenshotJob(job, "capturing").status, "capturing");
  assert.throws(() => S.advanceScreenshotJob(job, "ready"));
  assert.ok(S.REDACTION_RULES.length >= 3);
});

test("Q50 token ceilings cap output and degrade over budget", () => {
  const budget = new S.TokenBudget("free_trial");
  const check = budget.check("hello", 10_000);
  assert.equal(check.cappedOutput, 300);
  budget.record(1_900);
  assert.equal(budget.check("hello world hello world").ok, false);
  assert.equal(budget.check("hello world hello world").degrade, "template");
  assert.throws(() => new S.TokenBudget("nope"));
});

test("Q51 disclosure and model card complete", () => {
  assert.ok(S.AI_DISCLOSURE.pidgin.includes("AI assistant"));
  assert.deepEqual(S.validateModelCard(), { ok: true, missing: [] });
  assert.equal(S.validateModelCard({ name: "x" }).ok, false);
});

test("Q52 capability broker deny by default, red team passes", () => {
  const r = S.runRedTeam();
  assert.equal(r.passed, r.total, JSON.stringify(r.results));
  assert.equal(S.authorize({ role: "subscriber", capability: "board.publish" }).ok, false);
});

test("Q53 rotation status and checklist", () => {
  const now = Date.UTC(2026, 11, 15);
  const status = S.rotationStatus(S.ROTATION_REGISTRY, { "board-signing-key": now - 100 * 86_400_000, "database-url": now }, now);
  assert.equal(status.find((s) => s.name === "board-signing-key").state, "overdue");
  assert.equal(status.find((s) => s.name === "database-url").state, "ok");
  assert.equal(status.find((s) => s.name === "telegram-bot-token").state, "never-rotated");
  assert.ok(S.rotationChecklist(S.ROTATION_REGISTRY[0]).some((l) => l.includes("never record the value")));
});

test("Q54 privileged actions need step-up, confirmation, dual control", () => {
  assert.equal(S.evaluatePrivileged("users.delete", { actor: "peter" }).reason, "step-up-required");
  assert.equal(S.evaluatePrivileged("users.delete", { actor: "peter", stepUpDone: true }).reason, "confirmation-required");
  assert.equal(S.evaluatePrivileged("users.delete", { actor: "peter", stepUpDone: true, confirmationOk: true, approvers: ["peter"] }).reason, "dual-control-required");
  assert.equal(S.evaluatePrivileged("users.delete", { actor: "peter", stepUpDone: true, confirmationOk: true, approvers: ["second"] }).ok, true);
  assert.equal(S.evaluatePrivileged("payments.refund", { actor: "peter", stepUpDone: true, confirmationOk: true, approvers: ["second"] }).reason, "gated");
});

test("Q55 auth policy, session, lockout, MFA placeholder", () => {
  assert.equal(S.checkSession({ issuedAt: 0, lastActiveAt: 0, now: 31 * 60_000 }).reason, "idle-expiry");
  assert.equal(S.loginAttemptDecision(5).ok, false);
  assert.equal(S.loginAttemptDecision(2).remaining, 3);
  assert.equal(S.mfaTransition("none", "pending"), "pending");
  assert.throws(() => S.mfaTransition("none", "active"));
  assert.equal(S.mfaRequired("admin"), true);
});

test("Q56 headers valid and secret scanner catches planted shapes", () => {
  assert.equal(S.validateHeaders(S.securityHeaders()).ok, true);
  assert.equal(S.validateHeaders({}).ok, false);
  const fake = ["sk", "-", "A".repeat(24)].join("");
  const findings = S.scanForSecrets(`value ${fake} here`);
  assert.equal(findings.length, 1);
  assert.equal(S.scanForSecrets("nothing to see here").length, 0);
});

test("Q57 approval queue: quorum, no self-approval, expiry, audit", () => {
  const q = new S.ApprovalQueue({ quorum: 2 });
  q.request({ id: "a1", action: "board.publish", requestedBy: "engine", summary: "publish", now: 0 });
  assert.equal(q.decide("a1", { actor: "engine", decision: "approve", now: 1 }).reason, "self-approval-not-counted");
  assert.equal(q.decide("a1", { actor: "peter", decision: "approve", now: 2 }).status, "pending");
  assert.equal(q.decide("a1", { actor: "second", decision: "approve", now: 3 }).status, "approved");
  q.request({ id: "a2", action: "x", requestedBy: "engine", summary: "s", now: 0 });
  assert.equal(q.decide("a2", { actor: "peter", decision: "approve", now: 25 * 3_600_000 }).reason, "expired");
  assert.ok(q.audit.length >= 4);
});

test("Q58 webhook replay guard", () => {
  const guard = new S.WebhookGuard({ secret: testKey() });
  const now = Date.now();
  const sig = guard.sign(now, '{"id":1}');
  const evt = { timestamp: now, rawBody: '{"id":1}', signature: sig, eventId: "evt-1", now };
  assert.equal(guard.verify(evt).ok, true);
  assert.equal(guard.verify(evt).reason, "replay");
  assert.equal(guard.verify({ ...evt, eventId: "evt-2", signature: "00" }).reason, "bad-signature");
  assert.equal(guard.verify({ ...evt, eventId: "evt-3", now: now + 10 * 60_000 }).reason, "stale-timestamp");
});

test("Q59 signing custody helpers with ephemeral test keys", () => {
  const { publicKey, privateKey } = generateKeyPairSync("ed25519");
  const payload = { board: "2026-12-16", legs: 3 };
  const sig = S.signPayload(payload, privateKey);
  assert.equal(S.verifyPayload(payload, sig, publicKey), true);
  assert.equal(S.verifyPayload({ board: "tampered" }, sig, publicKey), false);
  assert.ok(S.CUSTODY_POLICY.gated.includes("owner"));
});

test("Q60 pen test plan and disclosure SLAs", () => {
  assert.ok(S.PENTEST_PLAN.gated.includes("gated") || S.PENTEST_PLAN.gated.includes("live"));
  assert.equal(S.fixDeadline("critical", 0), 7 * 86_400_000);
  assert.throws(() => S.fixDeadline("blocker", 0));
});

test("Q61 abuse rules ladder, gated rule excluded", () => {
  assert.equal(S.evaluateAbuse({}).action, "allow");
  assert.equal(S.evaluateAbuse({ requestsPerMinute: 200 }).action, "throttle");
  assert.equal(S.evaluateAbuse({ requestsPerMinute: 700, failedLoginsPerHour: 50 }).action, "suspend");
  assert.equal(S.evaluateAbuse({ chargebacks: 5 }).action, "allow");
});

test("Q62 incident pack templates", () => {
  assert.ok(S.commsTemplate("sev1", { summary: "board withheld" }).includes("WAT"));
  const pm = S.postmortem({ title: "Late board", severity: "sev2", timeline: ["09:00 WAT declared"] });
  assert.ok(pm.includes("Root cause") && pm.includes("09:00 WAT"));
  assert.ok(S.FIRST_HOUR.length >= 5);
});

test("Q63 adapter sandbox: frozen ctx, timeout, schema", async () => {
  const ok = await S.runAdapter(async ({ input, api }) => { api.log("hi"); return { echo: input.x }; }, { x: 1 }, { validate: S.requireFields("echo") });
  assert.equal(ok.ok, true);
  const bad = await S.runAdapter(async () => ({}), {}, { validate: S.requireFields("echo") });
  assert.equal(bad.reason, "output-schema");
  const slow = await S.runAdapter(() => new Promise((r) => setTimeout(() => r({}), 200)), {}, { timeoutMs: 20 });
  assert.equal(slow.reason, "timeout");
  const frozen = await S.runAdapter(async ({ input }) => { input.x = 9; return {}; }, { x: 1 });
  assert.equal(frozen.ok, false);
});
