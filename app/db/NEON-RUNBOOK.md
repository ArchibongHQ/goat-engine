# Neon runbook — GOAT AI database (Frankfurt)

Project: `holy-waterfall-03633831`, AWS Europe Central 1 (Frankfurt),
created 13 Dec 2026. Postgres only — no Better Auth, object storage,
Functions, AI Gateway or Realtime (Clerk, R2 and direct model adapters
cover those). Connection string lives in Secure Vault (`custom.neon`)
only: never in chat, files, logs or code.

## Connection strings

- `DATABASE_URL` — pooled string (host contains `-pooler`), used by the
  app at runtime. Serverless/app traffic must pool; free-tier compute
  autosuspends when idle, first query after idle pays a cold start.
- `DATABASE_URL_DIRECT` — direct (non-pooled) string, used only for
  migrations. DDL through the pooler can fail or half-apply.
- Both must carry `sslmode=require` and an `eu-central-1` host.
  `src/preflight.mjs` enforces shape before any connection attempt and
  never echoes the secret; absent env fails closed with zero network.

## First migration (one-time, in order)

1. In the Neon console, create a branch snapshot of `main` before
   touching anything — that branch is the rollback.
2. Enable pgvector: `CREATE EXTENSION IF NOT EXISTS vector;`
   (migration 0001 also guards it, so a plain Postgres still migrates).
3. Run migrations in filename order against the direct string:
   `psql "$DATABASE_URL_DIRECT" -v ON_ERROR_STOP=1 -f migrations/0001_schema_v1.sql`
   The SQL is transactional (BEGIN/COMMIT): a failure applies nothing.
4. Seed nothing. No subscriber data, no payment fields, no test users
   in the live database — money stays gated on counsel, company
   registration and Paystack/Bachs approval.

## Verify after migrating

```sql
SELECT tablename, rowsecurity, forcerowsecurity FROM pg_tables
 WHERE schemaname = 'public';          -- all four: true / true
SELECT extname FROM pg_extension WHERE extname = 'vector';
SELECT count(*) FROM users;            -- 0
```

RLS is enabled and forced on users, subscriptions, bundles, audit_log,
with per-user isolation via `app.user_id` / `app.role` session settings
(see `migrations/0001_schema_v1.sql`). The app must set those settings
per request; unset means no rows, by design.

## Rollback

Restore the pre-migration branch in the Neon console, or drop and
re-run: the schema is v1 with no live data, so rollback is cheap until
the first subscriber exists. After that, migrations are forward-only
with a branch snapshot before each one.

## Limits to watch (free tier)

- Autosuspend cold starts on first query after idle.
- Connection cap: always pool at runtime, direct only for migrations.
- Storage/compute quotas: bundles are JSON per day; archive old
  bundles to R2 before quota pressure, never delete audit_log rows.
