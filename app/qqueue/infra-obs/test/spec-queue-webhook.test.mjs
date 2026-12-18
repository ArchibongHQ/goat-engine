import { test } from "node:test";
import assert from "node:assert/strict";
import { validateHostSpec, validateCiImages, previewName, previewExpired, checkSupplyChain, checkEdgeChecklist, betaBlockers, HOST_SPEC } from "../src/spec.mjs";
import { JobQueue, drain } from "../src/queue.mjs";
import { makeWebhookHandler, fanOutPlan } from "../src/telegram-webhook.mjs";
import { tierView, buildReadModelRows } from "../src/read-models.mjs";

test("Q64 host spec valid and WAT, inbound ports closed", () => {
  assert.equal(validateHostSpec().ok, true);
  assert.equal(validateHostSpec({ ...HOST_SPEC, inboundPorts: [22] }).ok, false);
  assert.equal(validateHostSpec({ ...HOST_SPEC, timezone: "UTC" }).ok, false);
});

test("Q65 CI images: digest shape enforced, placeholders named", () => {
  const r = validateCiImages();
  assert.equal(r.ok, true);
  assert.deepEqual(r.placeholders, ["node-ci", "postgres-ci"]);
  assert.equal(validateCiImages([{ name: "x", image: "x:latest", digest: "sha256:abc" }]).ok, false);
});

test("Q70 preview naming and expiry", () => {
  assert.equal(previewName("Feat/Board UI!"), "preview-feat-board-ui");
  assert.equal(previewExpired("2026-12-15T00:00:00Z", "2026-12-18T00:00:00Z"), true);
  assert.equal(previewExpired("2026-12-15T00:00:00Z", "2026-12-16T00:00:00Z"), false);
});

test("Q71 supply chain gate and Q72 edge checklist report gaps", () => {
  assert.equal(checkSupplyChain({}).ok, false);
  const full = Object.fromEntries(["lockfile-committed", "actions-pinned-by-sha", "images-pinned-by-digest", "sbom-generated", "dependency-scan-clean-or-waived", "no-install-scripts-from-untrusted-packages", "no-pull-request-target-untrusted", "minimal-ci-permissions-oidc-short-lived", "min-package-age-7d-lifecycle-scripts-off", "secret-scan-and-image-scan-blocking", "patch-sla-critical-24h-high-7d", "blue-green-health-gated-auto-rollback", "expand-migrate-contract-migrations"].map((k) => [k, true]));
  assert.equal(checkSupplyChain(full).ok, true);
  const edge = checkEdgeChecklist();
  assert.equal(edge.ok, false);
  assert.equal(edge.open.length, 13);
});

test("beta blockers name hosting, digest, tunnel and edge placeholders", () => {
  const b = betaBlockers().join("\n");
  assert.match(b, /Q64/); assert.match(b, /Q65/); assert.match(b, /Q66/); assert.match(b, /Q72/);
});

test("Q68 queue: idempotency, retry backoff, dead letter, drain", async () => {
  let now = 1000;
  const q = new JobQueue({ maxAttempts: 2, baseBackoffMs: 100, now: () => now });
  const a = q.enqueue("send", { n: 1 }, { idempotencyKey: "k1" });
  const dup = q.enqueue("send", { n: 1 }, { idempotencyKey: "k1" });
  assert.equal(dup.duplicate, true);
  assert.equal(dup.job.id, a.job.id);
  let calls = 0;
  await drain(q, { send: () => { calls += 1; throw new Error("boom"); } });
  assert.equal(calls, 1);
  assert.equal(q.stats().pending, 1); // backed off, not due yet
  now += 100;
  await drain(q, { send: () => { calls += 1; throw new Error("boom again"); } });
  assert.equal(q.stats().dead, 1);
  assert.equal(q.deadLetters()[0].lastError, "boom again");
  q.enqueue("ok", {});
  const r = await drain(q, { ok: () => {} });
  assert.equal(r.stats.done, 1);
});

test("Q67 webhook placeholder refuses placeholder secret, dedupes updates", () => {
  const q = new JobQueue();
  assert.throws(() => makeWebhookHandler({ queue: q, expectedSecret: "PLACEHOLDER" }), /Secure Vault/);
  const handle = makeWebhookHandler({ queue: q, expectedSecret: "test-secret" });
  const headers = { "x-telegram-bot-api-secret-token": "test-secret" };
  assert.equal(handle({ headers: {}, body: { update_id: 1 } }).status, 401);
  assert.equal(handle({ headers, body: {} }).status, 400);
  assert.equal(handle({ headers, body: { update_id: 7 } }).action, "enqueued");
  assert.equal(handle({ headers, body: { update_id: 7 } }).action, "duplicate-ignored");
  assert.equal(q.stats().pending, 1);
});

test("Q69 per-tier read models fence by delay, trial closed", () => {
  const board = { id: "b1", publishedAt: "2026-12-16T06:00:00Z", picks: [{ id: "p1" }] };
  assert.equal(tierView(board, "odogwu", "2026-12-16T06:00:00Z").visible, true);
  assert.equal(tierView(board, "obong_owo", "2026-12-16T06:00:05Z").visible, false);
  assert.equal(tierView(board, "obong_owo", "2026-12-16T06:00:10Z").visible, true);
  assert.equal(tierView(board, "jjc", "2026-12-16T06:00:59Z").picks.length, 0);
  assert.equal(tierView(board, "jjc", "2026-12-16T06:01:00Z").picks.length, 1);
  assert.equal(tierView(board, "free_trial", "2026-12-16T07:00:00Z").visible, false);
  assert.throws(() => tierView(board, "nope", "2026-12-16T07:00:00Z"), /unknown tier/);
  const rows = buildReadModelRows(board);
  assert.equal(rows.length, 4);
  assert.equal(rows.find((r) => r.tier === "jjc").releaseAt, "2026-12-16T06:01:00.000Z");
});

test("Q68 queue: a claimed job whose worker dies is reclaimed after the visibility timeout", () => {
  let now = 1000;
  const q = new JobQueue({ maxAttempts: 2, baseBackoffMs: 100, visibilityTimeoutMs: 500, now: () => now });
  q.enqueue("send", { n: 1 });
  const first = q.claim();
  assert.equal(first.attempts, 1);
  now += 499;
  assert.equal(q.claim(), null, "still invisible inside the timeout");
  now += 1;
  const second = q.claim();
  assert.equal(second.id, first.id, "same job, not lost with the dead worker");
  assert.equal(second.attempts, 2);
  q.complete(second.id);
  assert.equal(q.stats().done, 1);
});

test("Q68 queue: visibility expiry on the last attempt dead-letters, never loops", () => {
  let now = 1000;
  const q = new JobQueue({ maxAttempts: 1, visibilityTimeoutMs: 500, now: () => now });
  q.enqueue("send", {});
  q.claim();
  now += 500;
  assert.equal(q.claim(), null);
  assert.equal(q.stats().dead, 1);
  assert.match(q.deadLetters()[0].lastError, /visibility timeout/);
});

test("Q68 queue: only a running job can complete or fail", () => {
  const q = new JobQueue({ maxAttempts: 2, now: () => 1000 });
  const { job } = q.enqueue("send", {});
  assert.throws(() => q.complete(job.id), /not running/);
  assert.throws(() => q.fail(job.id, new Error("x")), /not running/);
  const claimed = q.claim();
  q.complete(claimed.id);
  assert.throws(() => q.fail(job.id, new Error("late")), /not running/, "done cannot be resurrected");
  assert.equal(q.stats().done, 1);
});

test("Q68 queue: bad limits and a reused key for another type are refused", () => {
  assert.throws(() => new JobQueue({ maxAttempts: 0 }), /maxAttempts/);
  assert.throws(() => new JobQueue({ maxAttempts: 1.5 }), /maxAttempts/);
  assert.throws(() => new JobQueue({ baseBackoffMs: -1 }), /baseBackoffMs/);
  assert.throws(() => new JobQueue({ visibilityTimeoutMs: 0 }), /visibilityTimeoutMs/);
  const q = new JobQueue({ now: () => 1000 });
  q.enqueue("send", {}, { idempotencyKey: "k1" });
  assert.throws(() => q.enqueue("charge", {}, { idempotencyKey: "k1" }), /idempotency key/);
  assert.throws(() => q.enqueue("send", {}, { runAt: Number.NaN }), /runAt/);
  return assert.rejects(() => drain(q, {}, { maxJobs: Number.NaN }), /maxJobs/);
});

test("Q67 webhook: a failed enqueue does not burn the update_id", () => {
  const q = new JobQueue();
  let failOnce = true;
  const flaky = {
    enqueue(...args) {
      if (failOnce) { failOnce = false; throw new Error("queue unavailable"); }
      return q.enqueue(...args);
    },
  };
  const handle = makeWebhookHandler({ queue: flaky, expectedSecret: "test-secret" });
  const headers = { "x-telegram-bot-api-secret-token": "test-secret" };
  assert.throws(() => handle({ headers, body: { update_id: 9 } }), /queue unavailable/);
  // Telegram retries the same update. It must land, not read as a duplicate.
  assert.equal(handle({ headers, body: { update_id: 9 } }).action, "enqueued");
  assert.equal(handle({ headers, body: { update_id: 9 } }).action, "duplicate-ignored");
  assert.equal(q.stats().pending, 1);
});

test("Q67 webhook: secret header name is case-insensitive, bad config refused", () => {
  const q = new JobQueue();
  const handle = makeWebhookHandler({ queue: q, expectedSecret: "test-secret" });
  const mixed = { "X-Telegram-Bot-Api-Secret-Token": "test-secret" };
  assert.equal(handle({ headers: mixed, body: { update_id: 3 } }).action, "enqueued");
  assert.equal(handle({ headers: mixed, body: { update_id: 0 } }).status, 400);
  assert.equal(handle({ headers: mixed, body: { update_id: -4 } }).status, 400);
  assert.throws(() => makeWebhookHandler({ queue: q, expectedSecret: 42 }), /secret/);
  assert.throws(() => makeWebhookHandler({ queue: q, expectedSecret: "test-secret", maxSeen: 0 }), /maxSeen/);
  assert.throws(() => makeWebhookHandler({ queue: q, expectedSecret: "test-secret", maxSeen: Number.NaN }), /maxSeen/);
});

test("Q67 fan-out plan refuses bounds that would burst or never send", () => {
  assert.throws(() => fanOutPlan(-1), /recipientCount/);
  assert.throws(() => fanOutPlan(2.5), /recipientCount/);
  assert.throws(() => fanOutPlan(10, { perSecond: 0 }), /perSecond/);
  assert.throws(() => fanOutPlan(10, { perSecond: Number.NaN }), /perSecond/);
  assert.throws(() => fanOutPlan(10, { jitterMs: -1 }), /jitterMs/);
  const plan = fanOutPlan(60, { perSecond: 25, jitterMs: 250, seed: 7 });
  assert.equal(plan.length, 60);
  assert.ok(plan.every((p) => Number.isFinite(p.sendAtMs) && p.sendAtMs >= 0));
  assert.ok(Math.max(...plan.map((p) => p.sendAtMs)) < 3250, "60 at 25/s plus jitter stays inside 3.25s");
});

test("Q64/Q65/Q70-Q72 spec gates fail closed on bad inputs", async () => {
  const { validateRelease, EDGE_CHECKLIST, SUPPLY_CHAIN_GATES } = await import("../src/spec.mjs");
  // Q72: an empty or trimmed checklist must not read as done.
  assert.equal(checkEdgeChecklist([]).ok, false);
  assert.equal(checkEdgeChecklist([{ id: "x", owner: "a", state: "done" }]).ok, false);
  const edgeDone = EDGE_CHECKLIST.map((i) => ({ ...i, owner: "ops", state: "done" }));
  assert.equal(checkEdgeChecklist(edgeDone).ok, true);
  // Q71: only a true boolean counts as gate evidence.
  const falseStrings = Object.fromEntries(
    SUPPLY_CHAIN_GATES.filter((g) => g.required).map((g) => [g.id, "false"]));
  assert.equal(checkSupplyChain(falseStrings).ok, false);
  assert.equal(checkSupplyChain(null).ok, false);
  // Q70: a bad TTL must not keep a preview alive forever.
  assert.throws(() => previewExpired("2026-12-15T00:00:00Z", "2027-01-15T00:00:00Z", Number.NaN), /ttlHours/);
  assert.throws(() => previewExpired("2026-12-15T00:00:00Z", "2026-12-16T00:00:00Z", 0), /ttlHours/);
  // Q65: no images, a nameless image and a garbage rollback all fail.
  assert.equal(validateCiImages([]).ok, false);
  assert.equal(validateCiImages([{ name: "x", digest: `sha256:${"a".repeat(64)}` }]).ok, false);
  assert.equal(validateRelease({ digest: `sha256:${"a".repeat(64)}`, previousDigest: "x", builtOn: "ci" }).ok, false);
  assert.equal(validateRelease({ digest: `sha256:${"0".repeat(64)}`, previousDigest: `sha256:${"b".repeat(64)}`, builtOn: "ci" }).ok, false);
  // Q64: missing ports and string sizes are errors, not a crash or a pass.
  assert.equal(validateHostSpec({ ...HOST_SPEC, inboundPorts: undefined }).ok, false);
  assert.equal(validateHostSpec({ ...HOST_SPEC, vcpu: "99" }).ok, false);
  assert.equal(validateHostSpec(null).ok, false);
});

test("Q69 read model fence fails closed on bad inputs", async () => {
  const { TIERS } = await import("../src/read-models.mjs");
  const board = { id: "b1", publishedAt: "2026-12-16T06:00:00Z", picks: [{ id: "p1" }] };
  // The delay table is the fence. Nobody may edit it at runtime to
  // release a lower tier early.
  assert.equal(Object.isFrozen(TIERS), true);
  assert.equal(Object.isFrozen(TIERS.jjc), true);
  assert.throws(() => { TIERS.jjc.delaySeconds = 0; }, TypeError);
  assert.equal(tierView(board, "jjc", "2026-12-16T06:00:01Z").visible, false);
  // Inherited names are not tiers.
  assert.throws(() => tierView(board, "__proto__", "2026-12-16T07:00:00Z"), /unknown tier/);
  assert.throws(() => tierView(board, "constructor", "2026-12-16T07:00:00Z"), /unknown tier/);
  // Bad times and a missing picks list are named errors, not a crash
  // or a released view with no picks field.
  assert.throws(() => tierView({ ...board, publishedAt: "garbage" }, "odogwu", "2026-12-16T07:00:00Z"), /publishedAt/);
  assert.throws(() => tierView(board, "odogwu", "garbage"), /now/);
  assert.throws(() => tierView({ id: "b1", publishedAt: board.publishedAt }, "odogwu", "2026-12-16T07:00:00Z"), /picks/);
  assert.throws(() => tierView(null, "odogwu", "2026-12-16T07:00:00Z"), /publishedAt/);
  // A released view is a copy. Editing it must not edit the board.
  const view = tierView(board, "odogwu", "2026-12-16T07:00:00Z");
  view.picks.push({ id: "injected" });
  assert.equal(board.picks.length, 1);
  // Rows need a board they can be audited against.
  assert.throws(() => buildReadModelRows({ publishedAt: board.publishedAt, picks: [] }), /board\.id/);
  assert.throws(() => buildReadModelRows({ id: "b1", publishedAt: "x", picks: [] }), /publishedAt/);
  assert.throws(() => buildReadModelRows({ id: "b1", publishedAt: board.publishedAt }), /picks/);
});
