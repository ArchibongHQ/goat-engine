// Q78-Q83: tracing, LLM observability, SLOs, status page, alerting and
// game days, FinOps. Local models and evaluators; no vendor SDK, no live
// calls, no personal data in telemetry by construction.
import { randomBytes } from "node:crypto";

const SECRET_KEY = /(token|secret|password|authorization|cookie|api[-_]?key)/i;

// Q78 tracing. W3C traceparent shape; spans redact secret-looking attrs.
export function parseTraceparent(header) {
  const m = /^([0-9a-f]{2})-([0-9a-f]{32})-([0-9a-f]{16})-([0-9a-f]{2})$/.exec(String(header ?? ""));
  if (!m) return null;
  return { version: m[1], traceId: m[2], spanId: m[3], flags: m[4], sampled: (parseInt(m[4], 16) & 1) === 1 };
}

// Q78 producer: accept a valid traceparent trace ID, otherwise mint a
// fresh one. Malformed, all-zero and version-ff headers never pass
// through, so nothing a caller plants in the header can become the
// reference ID or reach a log record.
export function requestTraceId(header) {
  const parsed = parseTraceparent(header);
  if (parsed && parsed.version !== "ff"
    && !/^0+$/.test(parsed.traceId) && !/^0+$/.test(parsed.spanId)) {
    return parsed.traceId;
  }
  let traceId = randomBytes(16).toString("hex");
  while (/^0+$/.test(traceId)) traceId = randomBytes(16).toString("hex");
  return traceId;
}

export function makeSpan({ name, traceId, spanId, parentSpanId = null, startedAtMs, endedAtMs, attributes = {}, status = "ok" }) {
  if (!name || !/^[0-9a-f]{32}$/.test(traceId ?? "") || !/^[0-9a-f]{16}$/.test(spanId ?? "")) {
    throw new Error("span needs name, 32-hex traceId, 16-hex spanId");
  }
  const safeAttrs = {};
  for (const [k, v] of Object.entries(attributes)) {
    safeAttrs[k] = SECRET_KEY.test(k) ? "[redacted]" : v;
  }
  return {
    name, traceId, spanId, parentSpanId, status,
    durationMs: endedAtMs != null && startedAtMs != null ? endedAtMs - startedAtMs : null,
    attributes: safeAttrs,
  };
}

// Q79 LLM observability. Records carry counts and cost only. Prompt or
// reply content fields are rejected, so content cannot leak into logs.
export function llmRecord({ model, provider, inputTokens, outputTokens, latencyMs, costUsd, outcome, ...rest }) {
  for (const banned of ["prompt", "response", "content", "messages", "userText"]) {
    if (banned in rest) throw new Error(`llm record must not carry ${banned}`);
  }
  if (!model || !provider) throw new Error("model and provider required (pinned versions)");
  if (!["ok", "clarify", "refused", "error"].includes(outcome)) throw new Error(`bad outcome ${outcome}`);
  return { model, provider, inputTokens, outputTokens, latencyMs, costUsd, outcome, at: new Date().toISOString() };
}

export function summariseLlm(records, { dailyCostCapUsd = 5 } = {}) {
  const totalCost = records.reduce((s, r) => s + r.costUsd, 0);
  const errors = records.filter((r) => r.outcome === "error").length;
  const sorted = [...records].map((r) => r.latencyMs).sort((a, b) => a - b);
  const p95 = sorted.length ? sorted[Math.min(sorted.length - 1, Math.floor(sorted.length * 0.95))] : null;
  return {
    calls: records.length,
    totalCostUsd: Number(totalCost.toFixed(6)),
    costCapBreached: totalCost > dailyCostCapUsd,
    errorRate: records.length ? errors / records.length : 0,
    latencyP95Ms: p95,
  };
}

// Q80 SLOs. Beta targets; error budget burn decides feature freeze talk.
export const SLOS = [
  { id: "board-by-0700-wat", target: 0.99, windowDays: 30, description: "board published by 07:00 WAT, 99 percent of days" },
  { id: "web-availability", target: 0.995, windowDays: 30, description: "web availability, beta target" },
  { id: "chat-ack-p95", target: 0.95, windowDays: 30, description: "chat acknowledgement at or under 2s p95" },
  { id: "webhook-activation-p95", target: 0.95, windowDays: 30, description: "payment webhook to activation at or under 60s p95" },
  { id: "conversion-hypothesis", target: 0.95, windowDays: 30, description: "conversion p50 at or under 15s, p95 at or under 45s up to 15 legs; hypothesis until measured" },
];
// Q80 honest wording until conversion is measured.
export const CONVERSION_WORDING = "typically under 30 seconds";

export function sloReport(slo, { good, total }) {
  if (!(total > 0)) throw new Error("total must be positive");
  const ratio = good / total;
  const budgetTotal = 1 - slo.target;
  const budgetUsed = Math.max(0, 1 - ratio);
  return {
    id: slo.id,
    ratio,
    target: slo.target,
    met: ratio >= slo.target,
    errorBudgetRemaining: budgetTotal === 0 ? 0 : Math.max(0, 1 - budgetUsed / budgetTotal),
    burnRate: budgetTotal === 0 ? Infinity : budgetUsed / budgetTotal,
  };
}

// Q81 status page model. Honest states only; placeholder until hosted.
// No invented uptime percentages: history starts when measurement starts.
export const STATUS_COMPONENTS = ["web", "board", "telegram-bot", "payments", "conversion-per-direction"];
// Q81 monitors run outside the host; a monitor on the same box dies with it.
export const EXTERNAL_MONITORS = ["synthetic-sign-in", "synthetic-fetch-report", "webhook-heartbeat"];
export const STATUS_STATES = ["operational", "degraded", "outage", "maintenance", "unknown"];

export function buildStatus(components, incidents = []) {
  for (const c of components) {
    if (!STATUS_COMPONENTS.includes(c.id)) throw new Error(`unknown component ${c.id}`);
    if (!STATUS_STATES.includes(c.state)) throw new Error(`bad state ${c.state}`);
  }
  const worst = ["outage", "degraded", "maintenance", "unknown", "operational"]
    .find((s) => components.some((c) => c.state === s)) ?? "unknown";
  return {
    overall: worst,
    components,
    incidents: incidents.filter((i) => !i.resolvedAt),
    note: "Local placeholder. History begins when real measurement begins.",
  };
}

export function renderStatusHtml(status) {
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const rows = status.components.map((c) => `<li>${esc(c.id)}: ${esc(c.state)}</li>`).join("");
  const inc = status.incidents.map((i) => `<li>${esc(i.title)} (${esc(i.startedAt)})</li>`).join("");
  return `<!doctype html><html lang="en"><head><meta charset="utf-8"><title>GOAT AI status (placeholder)</title></head><body><h1>GOAT AI status</h1><p>Overall: ${esc(status.overall)}</p><ul>${rows}</ul><h2>Open incidents</h2><ul>${inc || "<li>None recorded</li>"}</ul><p>${esc(status.note)}</p></body></html>`;
}

// Q82 alerting and game days. Every alert needs a runbook; an alert with
// no action is noise and fails validation.
export const ALERT_RULES = [
  { id: "board-missing", severity: "critical", condition: "watchdog state missing or withheld", runbook: "docs/RUNBOOKS.md#board-missing" },
  { id: "queue-dead-letter", severity: "warning", condition: "dead letters above 0 for 15 minutes", runbook: "docs/RUNBOOKS.md#dead-letter" },
  { id: "slo-burn-fast", severity: "critical", condition: "error budget burn rate above 2 over 1 hour", runbook: "docs/RUNBOOKS.md#slo-burn" },
  { id: "llm-cost-cap", severity: "warning", condition: "daily LLM cost above cap", runbook: "docs/RUNBOOKS.md#llm-cost" },
  { id: "backup-stale", severity: "critical", condition: "no successful backup in 26 hours", runbook: "docs/RUNBOOKS.md#backup-stale" },
  { id: "finops-threshold", severity: "warning", condition: "monthly spend forecast above 80 percent of cap", runbook: "docs/RUNBOOKS.md#finops" },
];

export function validateAlertRules(rules = ALERT_RULES) {
  const errors = [];
  for (const r of rules) {
    if (!["critical", "warning"].includes(r.severity)) errors.push(`${r.id}: bad severity`);
    if (!r.condition) errors.push(`${r.id}: condition missing`);
    if (!r.runbook) errors.push(`${r.id}: runbook missing, alert would be noise`);
  }
  return { ok: errors.length === 0, errors };
}

export const GAME_DAYS = [
  { id: "host-loss", cadenceDays: 90, scenario: "beta host unreachable; restore from R2 onto a clean spec", success: "service back inside RTO (Q75)" },
  { id: "board-withheld", cadenceDays: 30, scenario: "board withheld at slot time", success: "watchdog escalates, WITHHELD notice path used, no fallback board" },
  { id: "vendor-outage", cadenceDays: 90, scenario: "LLM provider down", success: "assistant degrades to templates, board unaffected" },
  { id: "restore-drill", cadenceDays: 30, scenario: "restore latest backup locally", success: "read models rebuild, counts match" },
];

export function gameDaysDue(lastRunById, nowIso) {
  return GAME_DAYS.filter((g) => {
    const last = lastRunById[g.id];
    if (!last) return true;
    return (Date.parse(nowIso) - Date.parse(last)) / 86400_000 >= g.cadenceDays;
  }).map((g) => g.id);
}

// Q83 FinOps. Monthly caps per category (placeholder caps, beta scale),
// forecast from month-to-date, alerts at 50/80/100 percent. Spend itself
// needs the owner approval; this only watches and warns.
export const FINOPS_CAPS_USD = { host: 20, storage: 5, llm: 30, email: 5, misc: 10 };

export function finopsReport(spendUsd, { dayOfMonth, daysInMonth, caps = FINOPS_CAPS_USD, subscribers = null }) {
  if (!(dayOfMonth >= 1 && dayOfMonth <= daysInMonth)) throw new Error("bad day of month");
  const rows = Object.entries(caps).map(([category, cap]) => {
    const spent = spendUsd[category] ?? 0;
    const forecast = spent * (daysInMonth / dayOfMonth);
    const pctOfCap = cap === 0 ? Infinity : forecast / cap;
    const alert = pctOfCap >= 1 ? "over-cap" : pctOfCap >= 0.8 ? "80-percent" : pctOfCap >= 0.5 ? "50-percent" : null;
    return { category, cap, spent, forecast: Number(forecast.toFixed(2)), pctOfCap: Number(pctOfCap.toFixed(3)), alert };
  });
  const totalSpent = rows.reduce((s, r) => s + r.spent, 0);
  return {
    rows,
    totalSpent: Number(totalSpent.toFixed(2)),
    totalCap: Object.values(caps).reduce((s, c) => s + c, 0),
    costPerSubscriberUsd: subscribers ? Number((totalSpent / subscribers).toFixed(4)) : null,
    alerts: rows.filter((r) => r.alert).map((r) => `${r.category}: ${r.alert}`),
  };
}

// Q78 user-visible reference ID equals the trace ID, so a support ticket,
// logs, quota events and job records join on one value.
export function referenceId(span) { return span.traceId; }

// Q79 structured logging allowlist: only approved fields survive, and
// each approved field must match its shape. A secret, prompt, answer,
// phone number or booking code planted inside an approved field is
// dropped, not logged. Drops are named in droppedFields (field names
// only, never values), counted by its length, never silent.
// Debug log retention target on the live host: 14 to 30 days.
// Interface for callers and PR 848:
//   allowlistLog(entry) -> allowlisted fields that pass shape checks
//   plus droppedFields: string[] of dropped field names or markers.
export const LOG_RETENTION_DAYS = 30;
export const LOG_ALLOWLIST = ["ts", "level", "service", "traceId", "route", "status", "latencyMs", "tier", "outcome", "promptHash"];

const LOG_FIELD_SHAPES = {
  ts: (v) => typeof v === "string" && !Number.isNaN(Date.parse(v)) && v.length <= 40, // rule-map: D34 effect=cap
  level: (v) => ["debug", "info", "warn", "error"].includes(v),
  service: (v) => typeof v === "string" && /^[a-z][a-z0-9-]{0,31}$/.test(v),
  traceId: (v) => typeof v === "string" && /^[0-9a-f]{32}$/.test(v),
  // Route labels only: no query string, no long token segment, no
  // phone-shaped digit run. Callers pass a matched route label, so a
  // raw path carrying a code never reaches the log. The bare root
  // label "/" is a matched label too and must survive.
  route: (v) => typeof v === "string" && v.length <= 80 // rule-map: D34 effect=cap
    && /^\/$|^(\/[A-Za-z0-9._~-]+)+$|^unmatched$/.test(v)
    && !/\d{7,}/.test(v)
    && v.split("/").every((segment) => segment.length <= 24), // rule-map: D34 effect=cap
  status: (v) => Number.isInteger(v) && v >= 100 && v <= 599, // rule-map: D34 effect=cap
  latencyMs: (v) => typeof v === "number" && Number.isFinite(v) && v >= 0, // rule-map: D34 effect=cap
  tier: (v) => typeof v === "string" && /^[a-z][a-z0-9-]{0,31}$/.test(v),
  outcome: (v) => typeof v === "string" && /^[a-z][a-z0-9-]{0,31}$/.test(v),
  // Prompt hashes only, never prompt text.
  promptHash: (v) => typeof v === "string" && /^[0-9a-f]{16,64}$/.test(v),
};

// Dropped field names are reported only when the key itself is a plain
// identifier: an arbitrary or hostile key can carry data, so it is
// replaced by a marker and never echoed.
const SAFE_FIELD_NAME = /^[A-Za-z_][A-Za-z0-9_]{0,31}$/;

export function allowlistLog(entry) {
  const out = {};
  const droppedFields = [];
  let source = entry;
  if (entry !== null && typeof entry === "object"
      && !Array.isArray(entry)
      && Object.getPrototypeOf(entry) === Object.prototype) {
    source = entry;
  } else if (entry !== null && entry !== undefined) {
    source = {};
    droppedFields.push("<non-object>");
  } else {
    source = {};
  }
  for (const [k, v] of Object.entries(source)) {
    if (LOG_ALLOWLIST.includes(k) && LOG_FIELD_SHAPES[k](v)) out[k] = v;
    else droppedFields.push(SAFE_FIELD_NAME.test(k) ? k : "<unnamed>");
  }
  out.droppedFields = droppedFields;
  return out;
}

// Q82 severity routing for a solo operator, with quiet hours.
export const SEVERITY_ROUTING = {
  "sev-1": ["phone", "telegram"],
  "sev-2": ["telegram"],
  "sev-3": ["daily-digest"],
  quietHoursWat: "23:00-06:00 (sev-1 still pages)",
  ackTimeTracked: true,
};
export const CANARIES = [
  "nightly-golden-slip-conversion-per-direction",
  "new-direction-7-days-synthetic-before-reverse",
  "daily-test-payment-to-entitlement",
  "nightly-ledger-invariants",
];
