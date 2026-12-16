# app/db — Drizzle schema v1 + RLS (Phase 1 foundations)

Stories: P1-16 schema (task slice P1-10/11/13). Local only; Neon project is
Peter's account step (P1-15). No subscriber data, no payment fields — money
gated until counsel/registration/Paystack+Bachs.

- `src/schema.ts` — Drizzle tables: users, subscriptions (skeleton),
  bundles, audit_log. Tier enum: free_trial / jjc / obong_owo / odogwu.
- `migrations/0001_schema_v1.sql` — source of truth incl. RLS: enabled +
  forced on all tables, per-user isolation via `app.user_id`/`app.role`
  session settings, bundles service-write/user-read, audit admin-read.
  pgvector extension guarded (Neon has it; plain local Postgres migrates
  without embeddings table).
- `tests/schema.test.mjs` — constraint/RLS validation, `node --test`.
  Live-Postgres integration test joins in Slice D when Neon/local container
  exists; SQL is transactional (BEGIN/COMMIT).

Security checklist touchpoints: 3 (DB lockdown/RLS), 10 (parameterized via
Drizzle), 26/27 (review + tests).

## Migration 0002, auth and data expand (16 Dec 2026)

`migrations/0002_auth_data_expand.sql` adds profile/settings/legal
columns, `quota_ledger` with atomic `quota_spend` (advisory lock,
idempotency, balance floor, service-only grants), `fixtures` plus
`fixture_aliases` with trigram and full-text `fixture_lookup`,
`telegram_link_tokens` (hash only), `dsr_requests` (30 day SLA),
`exclusion_hashes`, the non-owner `goat_app` role, split RLS policies
closing the 0001 user-delete hole, and a column guard trigger.
`src/rls.mjs` builds transaction-local RLS context that survives
pooling. `seeds/local_seed.sql` is fake and local only.
`migrations/compensating/` holds the rollback script.

Not yet proven live: no local Postgres on this box and live Neon
writes are gated. Next step is apply on a Neon branch, run cross-user
checks per table, then apply to main. Owner: coordinator with Peter
approval for the live write.
