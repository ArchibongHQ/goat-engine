// Q61 abuse rules, one source. Two tables, two jobs, kept apart on
// purpose: ABUSE_RULES is the admin table an operator applies by hand
// (threshold, action and owner per rule, visible in admin), and
// SIGNAL_ABUSE_RULES is the automated signal ladder (signals in,
// proportionate action out: allow, throttle, challenge, suspend, ban).
// Their thresholds and actions differ because the jobs differ. Merging
// them into one threshold set would change enforcement, so that stays
// a separate decision. Burst rate limits are a third layer and stay in
// app/public-app/rate-limit.mjs. Money and identity checks stay gated;
// these rules run on local signals only.
export const ABUSE_RULES = Object.freeze([
  { id: 'trial-farming', label: 'Trial farming', threshold: 3, unit: 'trials per device in 7 days', action: 'throttle', owner: 'Peter Archibong (ArchibongHQ)' },
  { id: 'jjc-repeat', label: 'JJC repeat inside 7 days', threshold: 2, unit: 'JJC passes in 7 days', action: 'warn', owner: 'Peter Archibong (ArchibongHQ)' },
  { id: 'card-testing', label: 'Card testing', threshold: 5, unit: 'failed payments in 1 hour', action: 'suspend', owner: 'Peter Archibong (ArchibongHQ)' },
  { id: 'scrapers', label: 'Scrapers', threshold: 100, unit: 'board reads in 1 hour', action: 'throttle', owner: 'Peter Archibong (ArchibongHQ)' },
  { id: 'hammering', label: 'Hammering', threshold: 300, unit: 'requests in 10 minutes', action: 'throttle', owner: 'Peter Archibong (ArchibongHQ)' },
].map((r) => Object.freeze(r)));
export const ABUSE_ACTIONS = Object.freeze(['warn', 'throttle', 'suspend']);

export const SIGNAL_ABUSE_RULES = Object.freeze([
  { id: 'scrape-burst', signal: 'requestsPerMinute', threshold: 120, action: 'throttle' },
  { id: 'scrape-sustained', signal: 'requestsPerMinute', threshold: 600, action: 'suspend' },
  { id: 'credential-stuffing', signal: 'failedLoginsPerHour', threshold: 20, action: 'challenge' },
  { id: 'multi-account', signal: 'accountsPerDevice', threshold: 4, action: 'challenge' },
  { id: 'chat-flood', signal: 'chatMessagesPerMinute', threshold: 30, action: 'throttle' },
  { id: 'prompt-attack-repeat', signal: 'injectionAttemptsPerDay', threshold: 10, action: 'suspend' },
  { id: 'chargeback-abuse', signal: 'chargebacks', threshold: 2, action: 'ban', gated: 'money phase' },
].map((r) => Object.freeze(r)));
const SEVERITY = { allow: 0, throttle: 1, challenge: 2, suspend: 3, ban: 4 };
export function evaluateAbuse(signals) {
  const hits = SIGNAL_ABUSE_RULES.filter((r) => !r.gated && (signals[r.signal] ?? 0) >= r.threshold);
  const action = hits.reduce((worst, r) => (SEVERITY[r.action] > SEVERITY[worst] ? r.action : worst), 'allow');
  return { action, hits: hits.map((h) => h.id) };
}
