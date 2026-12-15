# Infra, orchestration and chat agent (local beta)

Answer to "infra, orchestration, chat agent, etc done?": the pieces
existed in fragments (chat tiers, guardrails, LLM adapters, bot and
worker skeletons). This slice joins them into one tested local layer.
Nothing is deployed, no money moves, no subscriber data is touched.

## What is built and tested here

- Config: every vendor slot named (Clerk, Neon, Paystack, Bachs,
  Gemini, DeepSeek, Resend, Upstash, Sentry, R2, Telegram, Umami).
  Local mode runs on labelled placeholders. Production mode fails
  closed until every key is present. Key values are never exposed.
- Job queue: delayed jobs, idempotency keys, bounded retries with
  backoff, dead letter list, concurrency cap of 2. Upstash or a Neon
  table takes this slot at deploy with the same contract.
- Schedule registry: night prep 22:00, board review and main 01:00,
  WhatsApp 06:10, R2 backup 11:00, midday 12:00, scorecard 23:59,
  all Africa/Lagos.
- Chat agent: billing checked before any model call, tier delay from
  the real chat-tiers policy (Free Trial none, JJC 60s, Obong Owo
  10s, Odogwu instant), daily quota per tier, Gemini primary for
  Nigeria, DeepSeek fallback with personal data stripped, fenced
  geography fails closed to fallback, typed tool allowlist only
  (today_board, my_account, convert_code, book_code), conversion
  quota charged on attempt, kill switches, cost circuit breaker,
  injection flagging, honest local placeholder reply with no
  invented picks when no provider key is configured.
- Observability placeholders: structured logs with secret and
  personal data redaction, /health, /ready, /metrics, SLO table.
  Sentry, Umami, Clarity and Metabase plug in at deploy.
- Server: `node server.mjs`, then http://127.0.0.1:8789/health
  Routes: /health /ready /metrics /api/schedule /api/vendors
  POST /api/chat (queued through the job queue).

## Deploy placeholders (not deployed)

See deploy/: Dockerfile, compose.yaml and COOLIFY.md for the decided
Hetzner Frankfurt plus Coolify or Dokploy target. Keys go in through
Secure Vault at deploy, never in code, chat or logs. Rebrand name,
CAC, domain, live payments and hosting remain launch gates.

## Run tests

`node --test test/*.test.mjs` (zero dependencies).
