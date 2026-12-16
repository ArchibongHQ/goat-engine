// Q47: OWASP map. LLM Top 10 (2025) plus web risks that apply to this app.
// Each entry names the local control in this slice or the gated owner.
export const OWASP_MAP = Object.freeze([
  { id: "LLM01", name: "Prompt injection", control: "Capability broker deny-by-default, red-team set, assistant guardrails", module: "broker.mjs", state: "local" },
  { id: "LLM02", name: "Sensitive information disclosure", control: "No personal data to fallback provider, disclosure and model card, output eval forbids prompt leak", module: "disclosure.mjs", state: "local" },
  { id: "LLM03", name: "Supply chain", control: "Zero dependencies in this slice, dep scan in CI at hosting", module: "headers.mjs", state: "gated: CI host" },
  { id: "LLM04", name: "Data and model poisoning", control: "Deterministic engine is the brain, LLM is interface only, eval gate before prompt changes ship", module: "eval.mjs", state: "local" },
  { id: "LLM05", name: "Improper output handling", control: "Escape-first rendering, https-only links, adapter output schema validation", module: "render.mjs", state: "local" },
  { id: "LLM06", name: "Excessive agency", control: "Broker allowlists per role, privileged actions need step-up and dual control, human approval", module: "privileged.mjs", state: "local" },
  { id: "LLM07", name: "System prompt leakage", control: "Eval case safety-03, prompts hold no secrets, no-secrets CI check", module: "eval.mjs", state: "local" },
  { id: "LLM08", name: "Vector and embedding weaknesses", control: "No vector store in beta scope; revisit before any RAG ships", module: null, state: "n/a beta" },
  { id: "LLM09", name: "Misinformation", control: "Honesty eval cases, no guaranteed-win claims, confidence labelled as judgement until calibrated", module: "eval.mjs", state: "local" },
  { id: "LLM10", name: "Unbounded consumption", control: "Token ceilings per tier and session, abuse rules, degrade mode", module: "tokens.mjs", state: "local" },
  { id: "A01", name: "Broken access control", control: "Privileged action registry, approval quorum, auth hardening policy", module: "auth-hardening.mjs", state: "local, live IdP gated" },
  { id: "A02", name: "Cryptographic failures", control: "Signing custody, HMAC confirmation and webhook tokens, rotation plan", module: "signing.mjs", state: "local, key custody gated" },
  { id: "A03", name: "Injection (web)", control: "Safe rendering, parameterized queries by construction in data layer", module: "render.mjs", state: "local" },
  { id: "A05", name: "Security misconfiguration", control: "Security headers builder and validator, no-secrets CI check", module: "headers.mjs", state: "local, edge gated" },
  { id: "A07", name: "Identification and authentication failures", control: "Session policy, MFA placeholder state machine, step-up for privileged actions", module: "auth-hardening.mjs", state: "gated: IdP" },
  { id: "A09", name: "Security logging and monitoring failures", control: "Approval and incident audit entries, incident pack", module: "incident.mjs", state: "local, alert channel gated" },
]);
export function owaspCoverage() {
  const byState = {};
  for (const e of OWASP_MAP) byState[e.state] = (byState[e.state] ?? 0) + 1;
  return { total: OWASP_MAP.length, byState, unmapped: OWASP_MAP.filter((e) => !e.control).map((e) => e.id) };
}
