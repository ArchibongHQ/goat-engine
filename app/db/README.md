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
