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
Bachs submissions, Sentry and PostHog keys, counsel and CAC, domain and
hosting purchase. None block local build and test.
