// Q62: incident pack. Severity matrix, first-hour runbook, comms
// templates and a postmortem generator. Alert channel wiring is gated.
export const SEVERITIES = Object.freeze({
  sev1: { label: "Board wrong or service down for all, data exposure, key leak", respondMinutes: 15, updateMinutes: 30 },
  sev2: { label: "Major feature down, delivery failing, payment mismatch", respondMinutes: 60, updateMinutes: 120 },
  sev3: { label: "Degraded feature, single-channel failure", respondMinutes: 240, updateMinutes: 480 },
  sev4: { label: "Cosmetic or single-user issue", respondMinutes: 1440, updateMinutes: 2880 },
});
export const FIRST_HOUR = Object.freeze([
  "Declare severity and incident lead; open the incident log",
  "Stop the harm first: withhold the board, revoke the key, disable the feature",
  "Preserve evidence: logs, payloads, timestamps in WAT",
  "Post the first user update within the severity update window",
  "Fix or roll back; verify on the live surface, not only in CI",
  "Close only with a postmortem date set",
]);
export function commsTemplate(severity, { summary, userAction = "No action needed from you." } = {}) {
  const sev = SEVERITIES[severity];
  if (!sev) throw new Error(`unknown severity ${severity}`);
  return [
    `We have an issue: ${summary}`,
    userAction,
    `Next update within ${sev.updateMinutes} minutes. Times are Nigerian time (WAT).`,
  ].join("\n");
}
export function postmortem({ title, severity, timeline = [], rootCause = "", fixes = [] }) {
  return [
    `# Postmortem: ${title}`,
    `Severity: ${severity}`,
    "## Timeline (WAT)",
    ...(timeline.length ? timeline.map((t) => `- ${t}`) : ["- To fill"]),
    "## Root cause",
    rootCause || "To fill. Blameless: name the system gap, not the person.",
    "## Fixes",
    ...(fixes.length ? fixes.map((f) => `- ${f}`) : ["- To fill, each with owner and date"]),
  ].join("\n");
}
