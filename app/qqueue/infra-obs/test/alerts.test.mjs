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

// A14 ops refill, Q82 remainder: the https guard only ran on env wiring.
// A dispatcher built with a channels map directly sent the secret URL
// over plain http, a typo'd channel name delivered to nobody with no
// failure named, and a bad timeout turned every send into send_failed.
test("dispatcher wiring fails closed on bad channels, timeout and fields", async () => {
  const ok = async () => ({ ok: true, status: 200 });
  for (const channels of [
    { telegram: "http://tg.example/hook?token=synthetic-secret" },
    { telegrm: "https://tg.example/hook" },
    { telegram: 123 },
    null,
    ["https://tg.example/hook"],
  ]) {
    assert.throws(
      () => createAlertDispatcher({ channels, fetchImpl: ok }),
      (e) => /channel/.test(e.message) && !e.message.includes("synthetic-secret"),
    );
  }
  for (const timeoutMs of [NaN, -1, 0, Infinity, "5000"]) {
    assert.throws(
      () => createAlertDispatcher({ channels: {}, fetchImpl: ok, timeoutMs }),
      /timeoutMs/,
    );
  }
  assert.throws(() => channelsFromEnv(null), /env/);
  assert.throws(
    () => channelsFromEnv({ GOAT_ALERT_TELEGRAM_WEBHOOK: 123 }),
    /GOAT_ALERT_TELEGRAM_WEBHOOK/,
  );
  assert.deepEqual(
    channelsFromEnv({ GOAT_ALERT_DIGEST_WEBHOOK: "http://[::1]:9999/hook" }),
    { "daily-digest": "http://[::1]:9999/hook" },
  );
  const d = createAlertDispatcher({ channels: {}, fetchImpl: ok });
  await assert.rejects(d.dispatch({ severity: "sev-3", title: {}, runbook: "docs/RUNBOOKS.md" }), /title/);
  await assert.rejects(d.dispatch({ severity: "sev-3", title: "t", runbook: "   " }), /runbook/);
  await assert.rejects(
    d.dispatch({ severity: "sev-3", title: "t", runbook: "docs/RUNBOOKS.md", detail: { a: 1 } }),
    /detail/,
  );
  const r = await d.dispatch({ severity: "sev-3", title: "t", runbook: "docs/RUNBOOKS.md" });
  assert.deepEqual(d.ack(r.id, { toString: () => "op" }), { acked: false, reason: "ack_by_required" });
  // Returned rows are copies: a caller cannot forge delivery or an ack.
  r.deliveredTo.push("phone");
  d.list()[0].ackedBy = "forged";
  assert.deepEqual(d.list()[0].deliveredTo, []);
  assert.equal(d.list()[0].ackedBy, null);
});
