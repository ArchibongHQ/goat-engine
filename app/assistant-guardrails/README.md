# Assistant guardrails (local foundations slice)

LLM assistant guardrails for GOAT AI, built locally under the Phase 1
foundations waivers: **no live model calls, no accounts, no spend, no
subscriber data.** The model is an injected function; tests pass fakes.

## What it enforces (in code, never in the prompt)
- `src/tools.js` — typed tool registry. Allowlist by construction: only
  registered tools exist (no shell/filesystem/network tool can be
  reached). Input AND output schema validation (types, enums, ranges,
  patterns, `additionalProperties: false`), per-tier entitlement checked
  in the registry.
- `src/injection.js` — untrusted text is wrapped as data with escaped
  delimiters; instruction-like strings in tool results are quarantined
  before re-entering context. Containment does not depend on the model
  behaving: a compromised model still cannot call an unlisted tool,
  pass invalid args, or exceed tier/quota.
- `src/geo.js` — Gemini free tier fenced out of EEA/UK/Switzerland;
  those users route to the prepaid fallback; unknown geography fails
  closed to the fallback; personal data is blocked from the fallback;
  provider kill switches honoured; fenced users never fall "back" to
  the primary.
- `src/quota.js` — hard daily caps per tier (no unlimited), Africa/Lagos
  day window, per-user isolation, conversion quota charged on any
  attempt and never refunded.
- `src/assistant.js` — orchestrator stub: quota before any model call,
  geo routing, structured tool calls only, tool-loop cap, honest
  `model_unavailable` when no model is wired.

## Run
`node --test` (Node >= 20, zero dependencies).

## Not in this slice
Live Gemini/DeepSeek adapters, Clerk identity, Neon persistence for
quota, conversion tool itself — all gated on accounts/counsel/Phase 2+.
Quota numbers in `src/quota.js` are legacy foundations scratch. They are
not wired to any user path and must not be quoted in copy. The governing
quota table is `app/backend/chat-tiers/index.js`.
