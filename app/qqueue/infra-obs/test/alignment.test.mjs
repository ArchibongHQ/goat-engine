import { test } from "node:test";
import assert from "node:assert/strict";
import { validateRelease, TUNNEL_DECISION, PREVIEW_POLICY } from "../src/spec.mjs";
import { botGate, fanOutPlan } from "../src/telegram-webhook.mjs";
import { QUEUE_DECISION } from "../src/queue.mjs";
import { semanticBoardCheck, WORKERS_ADR, R2_POLICY } from "../src/ops.mjs";
import { referenceId, allowlistLog, CONVERSION_WORDING, SEVERITY_ROUTING, CANARIES, EXTERNAL_MONITORS } from "../src/observability.mjs";

test("Q65 release built on CI, rollback is previous digest", () => {
  const digest = `sha256:${"a".repeat(64)}`;
  const prev = `sha256:${"b".repeat(64)}`;
  assert.equal(validateRelease({ digest, previousDigest: prev, builtOn: "ci" }).ok, true);
  assert.equal(validateRelease({ digest, previousDigest: prev, builtOn: "host" }).ok, false);
});

test("Q66 tunnel plus access, Q70 neon branch previews, Q68 postgres queue", () => {
  assert.match(TUNNEL_DECISION.choice, /tunnel-plus-access/);
  assert.match(PREVIEW_POLICY.database, /neon-branch/);
  assert.equal(QUEUE_DECISION.choice, "postgres-queue-now");
  assert.match(QUEUE_DECISION.inngestTrigger, /queue depth/);
});

test("Q67 kill switch independent of web, fan-out spreads", () => {
  assert.deepEqual(botGate({ killSwitchOn: true, webHealthy: true }), { botAcceptsUpdates: false, webAffected: false, webHealthy: true });
  const plan = fanOutPlan(100, { perSecond: 25 });
  assert.equal(plan.length, 100);
  assert.ok(plan[99].sendAtMs >= 3000);
});

test("Q73 separate buckets, Q74 semantic watchdog, Q77 workers trigger", () => {
  assert.deepEqual(Object.keys(R2_POLICY.buckets), ["bundles", "backups", "uploads"]);
  assert.equal(R2_POLICY.retentionDays["screenshots/"], 1);
  assert.equal(semanticBoardCheck({ fixturesAcquired: 100, selectionsAssigned: 100, bundlePublished: true, nowWat: "06:40" }).ok, true);
  const bad = semanticBoardCheck({ fixturesAcquired: 0, selectionsAssigned: 0, bundlePublished: false, nowWat: "06:40" });
  assert.equal(bad.escalate, true);
  assert.equal(bad.problems.length, 3);
  assert.match(WORKERS_ADR.revisitTrigger, /3s/);
});

test("Q78 reference id, Q79 allowlist log, Q80 wording, Q81/Q82 routing", () => {
  assert.equal(referenceId({ traceId: "abc" }), "abc");
  const clean = allowlistLog({ ts: "2026-12-19T15:00:00.000Z", route: "/x", email: "a@b.c", prompt: "secret text", promptHash: "0123456789abcdef" });
  assert.deepEqual(clean, { ts: "2026-12-19T15:00:00.000Z", route: "/x", promptHash: "0123456789abcdef", droppedFields: ["email", "prompt"] });
  assert.equal(CONVERSION_WORDING, "typically under 30 seconds");
  assert.ok(EXTERNAL_MONITORS.includes("webhook-heartbeat"));
  assert.deepEqual(SEVERITY_ROUTING["sev-1"], ["phone", "telegram"]);
  assert.equal(CANARIES.length, 4);
});
