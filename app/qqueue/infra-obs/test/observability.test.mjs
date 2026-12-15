import { test } from "node:test";
import assert from "node:assert/strict";
import {
  parseTraceparent, makeSpan, llmRecord, summariseLlm, SLOS, sloReport,
  buildStatus, renderStatusHtml, validateAlertRules, gameDaysDue, finopsReport,
} from "../src/observability.mjs";

test("Q78 traceparent parse and span secret redaction", () => {
  const tp = parseTraceparent("00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01");
  assert.equal(tp.sampled, true);
  assert.equal(parseTraceparent("nonsense"), null);
  const span = makeSpan({
    name: "board.publish", traceId: tp.traceId, spanId: tp.spanId,
    startedAtMs: 100, endedAtMs: 250,
    attributes: { boardId: "b1", apiKey: "should-not-appear", authorization: "x" },
  });
  assert.equal(span.durationMs, 150);
  assert.equal(span.attributes.apiKey, "[redacted]");
  assert.equal(span.attributes.boardId, "b1");
});

test("Q79 LLM records reject content and summarise cost and latency", () => {
  assert.throws(() => llmRecord({ model: "m", provider: "p", prompt: "hi", outcome: "ok" }), /must not carry prompt/);
  const records = [
    llmRecord({ model: "m1", provider: "p", inputTokens: 100, outputTokens: 50, latencyMs: 800, costUsd: 0.01, outcome: "ok" }),
    llmRecord({ model: "m1", provider: "p", inputTokens: 100, outputTokens: 50, latencyMs: 1200, costUsd: 0.02, outcome: "error" }),
  ];
  const s = summariseLlm(records, { dailyCostCapUsd: 0.02 });
  assert.equal(s.calls, 2);
  assert.equal(s.costCapBreached, true);
  assert.equal(s.errorRate, 0.5);
  assert.equal(s.latencyP95Ms, 1200);
});

test("Q80 SLO report computes budget remaining and burn", () => {
  const slo = SLOS.find((s) => s.id === "web-availability");
  const good = sloReport(slo, { good: 9995, total: 10000 });
  assert.equal(good.met, true);
  assert.ok(good.errorBudgetRemaining > 0.8);
  const bad = sloReport(slo, { good: 970, total: 1000 });
  assert.equal(bad.met, false);
  assert.equal(bad.errorBudgetRemaining, 0);
  assert.ok(bad.burnRate > 2);
});

test("Q81 status model worst-state wins and HTML escapes", () => {
  const status = buildStatus(
    [{ id: "web", state: "operational" }, { id: "telegram-bot", state: "degraded" }],
    [{ title: "<script>alert(1)</script>", startedAt: "2026-12-16T07:00:00Z" }],
  );
  assert.equal(status.overall, "degraded");
  const html = renderStatusHtml(status);
  assert.ok(!html.includes("<script>alert"));
  assert.match(html, /placeholder/);
  assert.throws(() => buildStatus([{ id: "nope", state: "operational" }]), /unknown component/);
});

test("Q82 alert rules all carry runbooks; game days due when never run", () => {
  assert.equal(validateAlertRules().ok, true);
  assert.equal(validateAlertRules([{ id: "x", severity: "critical", condition: "c" }]).ok, false);
  assert.equal(gameDaysDue({}, "2026-12-16T00:00:00Z").length, 4);
  const recent = Object.fromEntries(["host-loss", "board-withheld", "vendor-outage", "restore-drill"].map((id) => [id, "2026-12-15T00:00:00Z"]));
  assert.deepEqual(gameDaysDue(recent, "2026-12-16T00:00:00Z"), []);
});

test("Q83 FinOps forecast, thresholds and cost per subscriber", () => {
  const r = finopsReport({ host: 8, llm: 20 }, { dayOfMonth: 15, daysInMonth: 30, subscribers: 100 });
  const host = r.rows.find((x) => x.category === "host");
  assert.equal(host.forecast, 16);
  assert.equal(host.alert, "80-percent"); // forecast 16 of cap 20
  const llm = r.rows.find((x) => x.category === "llm");
  assert.equal(llm.forecast, 40);
  assert.equal(llm.alert, "over-cap");
  assert.equal(r.costPerSubscriberUsd, 0.28);
  assert.ok(r.alerts.length >= 2);
});
