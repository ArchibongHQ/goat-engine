// Q61: abuse rules. Signals in, proportionate action out. Ladder:
// allow, throttle, challenge, suspend, ban. Money and identity checks
// stay gated; these rules run on local signals only.
export const ABUSE_RULES = Object.freeze([
  { id: "scrape-burst", signal: "requestsPerMinute", threshold: 120, action: "throttle" },
  { id: "scrape-sustained", signal: "requestsPerMinute", threshold: 600, action: "suspend" },
  { id: "credential-stuffing", signal: "failedLoginsPerHour", threshold: 20, action: "challenge" },
  { id: "multi-account", signal: "accountsPerDevice", threshold: 4, action: "challenge" },
  { id: "chat-flood", signal: "chatMessagesPerMinute", threshold: 30, action: "throttle" },
  { id: "prompt-attack-repeat", signal: "injectionAttemptsPerDay", threshold: 10, action: "suspend" },
  { id: "chargeback-abuse", signal: "chargebacks", threshold: 2, action: "ban", gated: "money phase" },
]);
const SEVERITY = { allow: 0, throttle: 1, challenge: 2, suspend: 3, ban: 4 };
export function evaluateAbuse(signals) {
  const hits = ABUSE_RULES.filter((r) => !r.gated && (signals[r.signal] ?? 0) >= r.threshold);
  const action = hits.reduce((worst, r) => (SEVERITY[r.action] > SEVERITY[worst] ? r.action : worst), "allow");
  return { action, hits: hits.map((h) => h.id) };
}
