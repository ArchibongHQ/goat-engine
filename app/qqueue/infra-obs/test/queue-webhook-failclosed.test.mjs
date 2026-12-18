import { test } from "node:test";
import assert from "node:assert/strict";
import { JobQueue, drain } from "../src/queue.mjs";
import { botGate, fanOutPlan, makeWebhookHandler } from "../src/telegram-webhook.mjs";

test("Q68 queue refuses bad type, key, clock and options instead of dropping work", () => {
  const q = new JobQueue({ now: () => 1000 });
  assert.throws(() => q.enqueue("  ", {}), /job type/);
  assert.throws(() => q.enqueue(42, {}), /job type/);
  assert.throws(() => q.enqueue("send", {}, { idempotencyKey: "" }), /idempotencyKey/);
  assert.throws(() => q.enqueue("send", {}, { idempotencyKey: 0 }), /idempotencyKey/);
  assert.throws(() => q.enqueue("send", {}, null), /options/);
  assert.equal(q.stats().pending, 0);
  assert.throws(() => new JobQueue({ now: 1000 }), /now/);
  const brokenClock = new JobQueue({ now: () => Number.NaN });
  assert.throws(() => brokenClock.enqueue("send", {}), /now/);
});

test("Q68 drain refuses bad handlers before burning an attempt", async () => {
  const q = new JobQueue({ now: () => 1000 });
  q.enqueue("send", {});
  await assert.rejects(() => drain(q, null), /handlers/);
  await assert.rejects(() => drain(q, { send: "not-a-function" }), /handler/);
  await assert.rejects(() => drain(null, {}), /queue/);
  assert.equal(q.stats().pending, 1);
  const r = await drain(q, { send: () => {} });
  assert.equal(r.stats.done, 1);
});

test("Q67 bot gate and fan-out fail closed on unknown state and bad seed", () => {
  assert.throws(() => botGate({}), /killSwitchOn/);
  assert.throws(() => botGate({ killSwitchOn: "false", webHealthy: true }), /killSwitchOn/);
  assert.throws(() => botGate({ killSwitchOn: false }), /webHealthy/);
  assert.deepEqual(botGate({ killSwitchOn: false, webHealthy: true }),
    { botAcceptsUpdates: true, webAffected: false, webHealthy: true });
  assert.throws(() => fanOutPlan(3, { seed: -1 }), /seed/);
  assert.throws(() => fanOutPlan(3, { seed: 1.5 }), /seed/);
  for (const row of fanOutPlan(50, { seed: 7 })) assert.ok(row.sendAtMs >= 0);
});

test("Q67 webhook refuses bad queue, seen store and secret shapes", () => {
  const q = new JobQueue({ now: () => 1000 });
  assert.throws(() => makeWebhookHandler({ queue: {}, expectedSecret: "s3cret-value" }), /queue/);
  assert.throws(() => makeWebhookHandler({ queue: q, expectedSecret: "  " }), /secret/);
  assert.throws(() => makeWebhookHandler({ queue: q, expectedSecret: "s3cret-value", seen: [] }), /seen/);
  const handle = makeWebhookHandler({ queue: q, expectedSecret: "12345" });
  // A numeric header value is not the secret string; it must not coerce to a match.
  assert.equal(handle({ headers: { "x-telegram-bot-api-secret-token": 12345 }, body: { update_id: 1 } }).status, 401);
  assert.equal(handle({ headers: "nope", body: { update_id: 1 } }).status, 401);
  assert.equal(handle(null).status, 401);
  assert.equal(q.stats().pending, 0);
  const ok = handle({ headers: { "X-Telegram-Bot-Api-Secret-Token": "12345" }, body: { update_id: 1 } });
  assert.equal(ok.action, "enqueued");
});
