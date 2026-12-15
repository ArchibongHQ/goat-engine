# GOAT AI local backend

Build and test locally before any hosting, domain or purchase. No money,
no subscriber data, no public deploy.

## Run

```bash
cd app/backend
node server.mjs          # http://127.0.0.1:8787
node --test chat-tiers/*.test.js challenge/*.test.js code-hub/test/*.test.js loyalty/test/*.test.js platform/test/*.test.js
```

## Slices

- `chat-tiers/` tier policy, chat delay enforcement, support windows, billing-before-LLM
- `challenge/` categories, submission lock, pooling, settlement, leaderboards
- `code-hub/` compulsory bookmaker, recency, today-only expiry, moderation
- `loyalty/` hash-chained ledger, streak ladder and repair, redeem, expiry
- `platform/` auth, billing webhook-only, quota, conversion and booking stubs, tool policy

## Gaps needing Peter accounts before online

Clerk publishable key, Neon direct connection and migration, Paystack and
Bachs submissions, Sentry key, counsel and CAC, domain and hosting
purchase. None block local build and test.

Decisions 15 Dec 2026 (`decisions.js`): Challenge all five categories
daily, one per category, literal prize doubling. Promotion bar 7 scored
days, not 28 or 30, other bars unchanged. Deploy later, when ready:
Hetzner VPS Frankfurt plus storage, Coolify or Dokploy instead of Vercel,
Umami analytics, Microsoft Clarity replay and heatmaps, Metabase
dashboards. Vendors Neon, Clerk, Resend, Upstash, Sentry. PostHog is
replaced where Umami, Clarity and Metabase overlap.
