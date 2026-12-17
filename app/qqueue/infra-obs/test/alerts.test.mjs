import { test } from "node:test";
import assert from "node:assert/strict";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { channelsFromEnv, createAlertDispatcher } from "../src/alerts.mjs";

// A7 ops refill, Q82 remainder: a hung or dead alert channel must not
// block the other channel, lose the sink record, or hide why it failed.
test("hung phone channel times out, telegram still lands, sink row kept", async () => {
  const dir = mkdtempSync(join(tmpdir(), "alerts-"));
  const sink = join(dir, "alerts.jsonl");
  try {
    const d = createAlertDispatcher({
      sinkPath: sink,
      timeoutMs: 30,
      channels: { phone: "https://phone.example/hook?token=synthetic-secret", telegram: "https://tg.example/hook" },
      fetchImpl: (url, opts) => url.includes("phone")
        ? new Promise((_, reject) => opts.signal.addEventListener("abort", () => reject(opts.signal.reason)))
        : Promise.resolve({ ok: true, status: 200 }),
    });
    const started = Date.now();
    const r = await d.dispatch({ severity: "sev-1", title: "board missing", runbook: "docs/RUNBOOKS.md#board-missing" });
    assert.ok(Date.now() - started < 2000, "dispatch is bounded by the channel timeout");
    assert.deepEqual(r.deliveredTo, ["telegram"]);
    assert.equal(r.delivered, true);
    assert.deepEqual(r.failures, [{ channel: "phone", reason: "timeout" }]);
    assert.equal(JSON.stringify(r).includes("synthetic-secret"), false, "channel URL never enters the record");
    const rows = readFileSync(sink, "utf8").trim().split("\n").map((l) => JSON.parse(l));
    assert.equal(rows.length, 1);
    assert.deepEqual(rows[0].failures, r.failures);
  } finally { rmSync(dir, { recursive: true, force: true }); }
});

test("non-ok channel is a named failure, not a silent non-delivery", async () => {
  const d = createAlertDispatcher({
    channels: { telegram: "https://tg.example/hook" },
    fetchImpl: async () => ({ ok: false, status: 503 }),
  });
  const r = await d.dispatch({ severity: "sev-2", title: "late board", runbook: "docs/RUNBOOKS.md" });
  assert.equal(r.delivered, false);
  assert.deepEqual(r.deliveredTo, []);
  assert.deepEqual(r.failures, [{ channel: "telegram", reason: "http_503" }]);
});

test("channel env URLs must be https, loopback drill excepted, value never echoed", () => {
  assert.deepEqual(
    channelsFromEnv({ GOAT_ALERT_TELEGRAM_WEBHOOK: "https://tg.example/hook" }),
    { telegram: "https://tg.example/hook" },
  );
  assert.deepEqual(
    channelsFromEnv({ GOAT_ALERT_DIGEST_WEBHOOK: "http://127.0.0.1:9999/hook" }),
    { "daily-digest": "http://127.0.0.1:9999/hook" },
  );
  for (const bad of ["http://tg.example/hook?token=synthetic-secret", "not a url", "ftp://tg.example/hook"]) {
    assert.throws(
      () => channelsFromEnv({ GOAT_ALERT_PHONE_WEBHOOK: bad }),
      (e) => /GOAT_ALERT_PHONE_WEBHOOK/.test(e.message) && !e.message.includes("synthetic-secret") && !e.message.includes(bad),
    );
  }
});

test("ack needs a name and the first ack stands", async () => {
  const d = createAlertDispatcher({ channels: {}, fetchImpl: async () => ({ ok: true }) });
  const r = await d.dispatch({ severity: "sev-3", title: "digest", runbook: "docs/RUNBOOKS.md" });
  assert.deepEqual(d.ack(r.id, ""), { acked: false, reason: "ack_by_required" });
  assert.equal(d.ack(r.id, "operator").acked, true);
  const again = d.ack(r.id, "someone-else");
  assert.equal(again.acked, false);
  assert.equal(again.reason, "already_acked");
  assert.equal(d.list()[0].ackedBy, "operator");
});
