# Decisions Q64 to Q83 (placeholder pack)

Source: AUDIT-DECISION-QUEUE.md Part 5, Q64 to Q83, read 15 Dec 2026.
Checklist E was not found as a named file in the PRD folder; PRD section
17 (Infrastructure, DevOps, and SRE) was read instead and its facts are
reflected below (no production host yet, Hetzner spend not pre-approved,
Frankfurt co-location rationale, GitHub is code only, restore test is a
launch gate, keys via Secure Vault only).

All choices below are placeholder decisions for local beta readiness.
None is approved spend, hosting or a secret. Owner approval is needed
before any of them goes live.

| Q | Topic | Placeholder decision in code | Needs owner |
|---|---|---|---|
| Q64 | Reproducible host, patch SLA | Hetzner Frankfurt spec in code, Coolify recommended over hand-rolled systemd, weekly snapshot, auto OS security updates, framework critical 24h, one-command rebuild, managed-host exit trigger | Host purchase and Coolify install gate |
| Q65 | CI builds image | CI builds, host pulls by immutable digest, rollback is previous digest, host never builds | Registry and real digests |
| Q66 | Tunnel | Cloudflare Tunnel plus Access recommended, reversing the Headscale choice; keep Headscale only if non-HTTP shell access is needed; no inbound ports | Approval of reversal, hostname, token in Secure Vault |
| Q67 | Telegram webhook | Webhook placeholder: secret header check, update_id dedupe, enqueue then ack, rate-limited jittered fan-out, bot kill switch and health independent of web, polling local-only | Public URL and webhook secret |
| Q68 | Job queue | Postgres queue now (one transactional truth), Inngest only on written trigger (sustained depth or multi-step workflow complexity); Upstash rate-limit and cache only | Approval; durable store wiring |
| Q69 | Per-tier read models | Precomputed at publish, fenced by tier delay at read time; trial closed by default | Trial scope confirmation |
| Q70 | Environments | Preview per PR with Neon branch, persistent staging synthetic with provider test modes, no production data or keys outside production, 72h preview TTL | Neon branches and preview host |
| Q71 | Supply chain | Actions pinned by SHA, minimal permissions, no pull_request_target for untrusted code, OIDC short-lived tokens, 7-day minimum package age, lifecycle scripts off, SBOM, secret and image scans blocking, patch SLA critical 24h and high 7d, blue-green health-gated switch with auto-rollback, expand-migrate-contract | CI wiring on the real repo |
| Q72 | Edge checklist | 13 testable items: DNSSEC, CAA, Always-HTTPS TLS 1.2+, staged HSTS, security headers, managed WAF, rate limits, Turnstile, size limits, cache rules, origin locked to tunnel, webhook allowlists | Domain and Cloudflare account settings |
| Q73 | R2 hygiene | Separate buckets and scoped tokens for bundles, backups, uploads; lifecycle screenshots 1 day, bundles 90 days; short-lived signed URLs; upload limits, scan, EXIF strip | Bucket creation and tokens |
| Q74 | Board watchdog | Slot watchdog plus semantic check (fixtures acquired, selections assigned); alert by 06:30 WAT if bundle unpublished; withheld is its own state; no fallback board, credit path instead | Monitor host and alert channel |
| Q75 | Recovery targets | RPO 1h money tables, 24h rest; RTO 4h; quarterly restore drills; tighten after a measured restore | First real restore drill |
| Q76 | Load and mobile budget | LCP at most 2.5s mid-range Android, chat p95 under 2s, errors under 2 percent at 10x beta concurrency with LLM and bookmaker stubbed, JS and page-weight budgets, data-light text-first mode | Load test run against a real build |
| Q77 | Vendor exit | Exit table with export format and steps per vendor; Workers ADR trigger is p95 chat latency over 3s from a non-African region two weeks running | Export tests per vendor |
| Q78 | Tracing | W3C traceparent, secret-looking attributes redacted, user-visible reference ID equals trace ID | Collector choice and wiring |
| Q79 | LLM observability | Counts, cost, latency and prompt hashes only; content fields rejected; structured logs by allowlist, not denylist scrubbing | Tool choice by ADR (Langfuse or PostHog) |
| Q80 | SLOs | Board by 07:00 WAT 99 percent of days, web 99.5 percent beta, chat ack p95 at most 2s, webhook to activation p95 at most 60s, conversion numbers are a hypothesis; public wording is "typically under 30 seconds" until measured | Measurement start |
| Q81 | Status page | External monitors (synthetic sign-in, fetch report, webhook heartbeat), components web, board, bot, payments, conversion per direction; status hosted outside the main host | External monitor and status host |
| Q82 | Alerting, canaries, game days | Sev-1 phone plus Telegram, Sev-2 Telegram, Sev-3 daily digest, quiet hours, runbook per alert, ack tracked; canaries: golden-slip conversion, 7-day new-direction synthetic, daily test payment, ledger invariants; quarterly game days | Alert channels and drill calendar |
| Q83 | FinOps | Caps per category, forecast to month end, alerts at 50, 80, 100 percent, cost per subscriber; in-app circuit breaker is the real cap because vendors alert but do not hard-stop | Real caps and billing alerts per vendor |

## Beta gate

`npm run check` prints the blocker list. Local work is done when that
list is the only thing left, and every item on it needs the owner.
