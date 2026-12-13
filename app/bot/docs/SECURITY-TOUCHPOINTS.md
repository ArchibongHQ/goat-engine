# Security touchpoints — bot skeleton (27-point checklist states)

- 2 API keys hidden: Verified — token env-only via Secure Vault route, stub mode without it, never logged/summarised, `.env.example` names-only.
- 8 Suspicious activity logged: Open — audit log lands with admin skeleton/live phase.
- 12 Rate limiting: Verified (stub) — per-user limiter tested; Upstash in production.
- 19 Prices verified server-side: N/A yet — no payments surface; billing gate checks entitlement server-side before LLM.
- 20 Debug off: Verified — no debug endpoints, honest stub replies only.
- 26/27 Review + test every fix: Verified — TDD red-first, 17 tests.
- Injection guardrails: free text cannot reach LLM without entitlement; commands are fixed handlers, no tool execution in skeleton.
