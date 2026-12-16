# Live-proof readiness, Q45 onwards

Local proof layer for checklist section E Q45 to Q118 marked in progress,
section F vendor wiring, and section G beta gates. Nothing here calls a
real vendor, needs a real key, or spends money. Configured vendor adapters
refuse to run without an injected fetch, and stub hosts use the reserved
invalid domain, so an accidental live call cannot reach a vendor.

## What is proven locally

- Eval harness seed expansion to 320 cases with numeric grounding. The set
  is unreviewed seed data; the validator refuses to call it live-ready
  until 300 plus cases are human-reviewed and the model version is pinned.
- Safe rendering sanitizer: images stripped, links only for allowlisted
  https hosts, raw HTML escaped, model URLs never fetched.
- OWASP matrix: LLM Top 10, agentic threats, ASVS chapters, each row with
  control, test and named gap.
- Webhook replay simulation: apply once, replay rejected, tamper rejected,
  stale rejected, underpaid held.
- Security headers CI check plus client bundle secret and source-map scan.
- Infra runbooks as code: Dockerfile and Coolify or Dokploy compose
  templates validated, placeholder digests named as the deploy gate.
- Observability redaction: allowlist log fields, prompt hashed, email,
  phone, card and secret values stripped, reference ID equals trace ID.
- Vendor adapter contracts for Clerk, Neon, R2, Paystack, Bachs, Resend,
  Upstash, Sentry, Umami, Clarity, Metabase, Gemini, DeepSeek and
  Telegram: unconfigured means placeholder with zero network calls,
  configured means stub request shape with redacted auth and idempotency
  keys on money operations. DeepSeek payloads strip personal data first.
- Beta scorecard that refuses to publish while any metric is unknown.

## Per-item gates

`src/registry.mjs` holds all 93 in-progress items in this slice (66 in
section E, 16 in section F, 11 in section G) with status ready or gated,
the exact live gate, and the local proof note. Ready means the local proof
passes and only the named live step remains. Gated means an external
blocker must clear first: name, counsel, spend, host, live keys, real
users or real devices.

## Run

```bash
npm test
npm run check
```

Node 22 or newer, zero dependencies, test concurrency 1.
