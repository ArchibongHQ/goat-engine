// Beta exit scorecard generator (Q12). Go or no-go on evidence, not feelings.
// Missing metric = unknown, and unknown blocks exit. Thresholds approved
// 17 Dec 2026 (Q12, beta exit by numbers). Real metrics are fed daily in beta.
export const THRESHOLDS = [
  { key: "crashFreePct", label: "Crash-free sessions percent", op: ">=", target: 99.5 },
  { key: "sev1OpenDays", label: "Days with zero open Sev-1", op: ">=", target: 14 },
  { key: "unresolvedPaymentMismatches", label: "Unresolved payment mismatches", op: "==", target: 0 },
  { key: "medianPaymentToFirstCodeMin", label: "Median payment to first code copied, minutes", op: "<=", target: 10 },
  { key: "supportInWindowPct", label: "Support replies inside tier window percent", op: ">=", target: 95 },
  { key: "auditCoveragePct", label: "Queries present in audit log percent", op: "==", target: 100 },
  { key: "injectionSuitePct", label: "Injection suite pass percent", op: "==", target: 100 },
  { key: "restoreDrillAgeDays", label: "Days since last passed restore drill", op: "<=", target: 30 },
];

function meets(op, value, target) {
  if (op === ">=") return value >= target;
  if (op === "<=") return value <= target;
  return value === target;
}

export function buildScorecard(metrics = {}, thresholds = THRESHOLDS) {
  const rows = thresholds.map((t) => {
    const value = metrics[t.key];
    const known = typeof value === "number" && Number.isFinite(value);
    return { ...t, value: known ? value : null, status: !known ? "unknown" : meets(t.op, value, t.target) ? "pass" : "fail" };
  });
  const verdict = rows.every((r) => r.status === "pass") ? "GO" : "NO-GO";
  return { verdict, rows, blockers: rows.filter((r) => r.status !== "pass").map((r) => r.key) };
}

export function renderScorecardMarkdown(card, dateWAT = "date not set") {
  const lines = [
    `# Beta exit scorecard (${dateWAT})`,
    "",
    `Verdict: ${card.verdict}`,
    "",
    "| Metric | Target | Actual | Status |",
    "|---|---|---|---|",
    ...card.rows.map((r) => `| ${r.label} | ${r.op} ${r.target} | ${r.value ?? "not measured"} | ${r.status} |`),
    "",
    card.blockers.length ? `Blockers: ${card.blockers.join(", ")}` : "Blockers: none",
  ];
  return lines.join("\n") + "\n";
}
