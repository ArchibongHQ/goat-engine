# Vendor exit table (Q77 local skeleton)

Free tiers must not become traps. Effort is a rough planning figure, not a quote.
Export paths marked verify must be proven with a real export before beta exit.

| Vendor | Used for | Export path | Swap candidate | Rough effort |
|---|---|---|---|---|
| Clerk | Auth, roles | User export (verify format) | Better Auth, own sessions | 2 to 4 days |
| Neon | Postgres | pg_dump, portable SQL only | Any Postgres host | 1 day |
| Cloudflare R2 | Bundles, backups | S3-compatible copy | Any S3 store | Half day |
| Paystack | NGN payments | Transaction export, webhook history kept locally | Second Nigerian rail (Q25) | 2 to 3 days |
| Bachs | Stablecoin payments | Transaction export (verify) | Other stablecoin processor | 2 to 3 days |
| Resend | Transactional email | Templates in repo, SMTP swap | Any SMTP provider | Half day |
| Upstash | Rate limits, cache | No durable data by design | Redis on host | Half day |
| Sentry | Error tracking | Issue export, SDK swap | Self-hosted error tracker | 1 day |
| Umami | Web analytics | Database export (verify) | Self-hosted Umami | Half day |
| Clarity | Session insight | No export assumed; consent-gated only | Drop the tool | 1 hour |
| Metabase | Internal dashboards | Questions as SQL in repo (Q42) | Any BI on Postgres | 1 day |
| Gemini | Primary model, free tier Nigeria | Prompts and eval set in repo | Paid tier or other model (Q04) | 1 to 2 days |
| DeepSeek | Fallback model, no personal data | Same prompts, route log proves use | Template-only degrade (Q05) | Half day |
| Hetzner | Host, Frankfurt | Host described in code (Q64) | Other VPS, same images | 1 day |
| Coolify or Dokploy | Deploy layer | Docker images and env names documented | systemd units | 1 to 2 days |
| Telegram | Bot surface | Bot token rotation, user links in own DB | Web-only mode | Half day |

ADR note (Q77): launch on Coolify or Dokploy on Hetzner. Revisit edge workers
only if p95 chat latency stays over 3 seconds for non-African users two weeks
running, measured, not guessed.
