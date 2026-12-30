# Neon runbook: GOAT AI database (Frankfurt)

Project: `holy-waterfall-03633831`, AWS Europe Central 1 (Frankfurt),
created 13 Dec 2026. Postgres only, no Better Auth, object storage,
Functions, AI Gateway or Realtime (Clerk, R2 and direct model adapters
cover those). Connection string lives in Secure Vault (`custom.neon`)
only: never in chat, files, logs or code.

## Connection strings

- `DATABASE_URL`: pooled string (host contains `-pooler`), used by the
  app at runtime. Serverless/app traffic must pool; free-tier compute
  autosuspends when idle, first query after idle pays a cold start.
- `DATABASE_URL_DIRECT`: direct (non-pooled) string, used only for
  migrations. DDL through the pooler can fail or half-apply.
- Both must carry `sslmode=require` and an `eu-central-1` host.
  `src/preflight.mjs` enforces shape before any connection attempt and
  never echoes the secret; absent env fails closed with zero network.

## First migration (one-time, in order)

1. In the Neon console, create a branch snapshot of `main` before
   touching anything; that branch is the rollback.
2. Enable pgvector: `CREATE EXTENSION IF NOT EXISTS vector;`
   (migration 0001 also guards it, so a plain Postgres still migrates).
3. Run migrations in filename order against the direct string:
   `psql "$DATABASE_URL_DIRECT" -v ON_ERROR_STOP=1 -f migrations/0001_schema_v1.sql`
   The SQL is transactional (BEGIN/COMMIT): a failure applies nothing.
4. Seed nothing. No subscriber data, no payment fields, no test users
   in the live database; money stays gated on counsel, company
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

## Migration 0002 branch apply (auth and data expand)

Owner gate: Peter approval before any live Neon write, branch or
main. No approval, no connection. Connection strings come from the
Secure Vault connector only, never chat, files or logs.

1. Create a Neon branch from `main`, named for the date, and use its
   direct (non-pooled) connection string as `DATABASE_URL_DIRECT` in
   the shell environment only. Confirm the host has no `-pooler`,
   carries `sslmode=require` and an `eu-central-1` region.
2. Apply in order, stop on first error:
   `psql "$DATABASE_URL_DIRECT" -v ON_ERROR_STOP=1 -f app/db/migrations/0001_schema_v1.sql`
   then the same for `0002_auth_data_expand.sql`. Skip 0001 only if
   the branch already has it; never re-run 0001 over itself.
3. Seed the branch only, never main:
   `psql "$DATABASE_URL_DIRECT" -v ON_ERROR_STOP=1 -f app/db/seeds/local_seed.sql`
   Run it twice; the second run must insert nothing new.
4. Verify RLS flags and policies:
   `SELECT tablename, rowsecurity, forcerowsecurity FROM pg_tables WHERE schemaname='public';`
   Every table true/true. Count policies in `pg_policies`; quota_ledger
   must show both select and insert policies.
5. Cross-user checks as the app role, one transaction each:
   `BEGIN; SET LOCAL ROLE goat_app; SELECT set_config('app.user_id','11111111-1111-4111-8111-111111111111',true); SELECT set_config('app.role','user',true); SELECT count(*) FROM users; COMMIT;`
   Expect 1. Repeat with the second seed user on subscriptions and
   quota_ledger; expect 0. No context must return 0 rows everywhere.
6. Quota checks: service grant, user spend, duplicate key returns
   duplicate true with the same balance, overspend raises
   insufficient_quota, spend for another user raises
   quota_spend_not_authorised. Then the parallel double-spend check
   PGlite could not prove: two psql sessions spend the full balance
   at the same time with different keys; exactly one succeeds.
7. Fixture check: `SELECT * FROM fixture_lookup('Rovers');` as a user
   context returns seed-fixture-1; with no context it returns none.
8. Rollback rehearsal on the branch:
   `psql "$DATABASE_URL_DIRECT" -v ON_ERROR_STOP=1 -f app/db/migrations/compensating/0002_auth_data_expand.down.sql`
   Confirm quota_ledger and fixtures are gone and users_own is back,
   then re-apply 0002 and the seed to prove the pair round-trips.
9. Only after every branch check passes, report results to Peter and
   wait for his explicit approval to apply 0002 to main, with a fresh
   branch snapshot of main taken first as the rollback. Seed nothing
   on main.

## Per-migration routine (branch, staging, main)

Every migration, 0004 onward included, follows the same routine.
No step is skipped because a migration looks small.

1. Write the expand migration and its compensating script in
   `migrations/compensating/` in the same change. A migration
   without a compensating script does not merge.
2. Prove it locally first: the zero-dependency db tests plus the
   PGlite harness (`app/db/pglite-harness/`), which applies every
   migration, runs the per-table cross-user matrix for all tables
   including bundle_embeddings, then rehearses the compensating
   chain in reverse order and re-applies.
3. Branch: apply on a fresh Neon branch from main, seed the branch
   only with fake data, run the per-table cross-user checks as the
   app role, then run the compensating script and re-apply to prove
   the pair round-trips on a real branch database. Peter approval
   comes before this live branch write, per write, not as a
   blanket yes.
4. Staging: apply on the staging branch or staging project next,
   with the shipped app build pointed at it, and run one real app
   route read and write through the app role with a cross-user
   refusal in the same run. Record the run before main is touched.
   Peter approval comes before this live staging write too, per
   write, not as a blanket yes.
5. Main: fresh branch snapshot of main as the rollback, then apply
   with the direct string only after Peter approves that exact
   write. Seed nothing on main. Verify RLS flags, policy count and
   row counts after, and record the result the same day.
6. If any step fails, stop. Fix forward on the branch, or run the
   compensating script on the branch and start the routine again.
   Main is never the place a migration is debugged.

Compensating order for a full teardown is reverse apply order:
`compensating/0005_subscriber_records.down.sql`, then
`compensating/0004_clerk_email_nullable.down.sql`, then
`compensating/0003_durable_collections.down.sql`, then
`compensating/0002_auth_data_expand.down.sql`, then
`compensating/0001_schema_v1.down.sql`. Before 0004 runs, resolve
any NULL Clerk email from the real Clerk record, or remove the fake
branch rows that carry one. Never invent a placeholder email for a
real database: the 0004 guard refuses for exactly that reason, and
if a real email cannot be resolved, stop instead of writing one.
The 0001 script drops every 0001 table and both enum types, so it runs
last and only on a branch unless Peter approves the exact main write.

## Migration 0005 subscriber records

Apply `0003_durable_collections.sql` and
`0005_subscriber_records.sql` in filename order on a branch first.
Verify both new tables have row security enabled and forced, the
state version row exists at version 0, the owner index exists, and
the application role can select, insert, update and delete records
only under the service or administrator role. A user context must not
read another owner record. No context must read nothing.

Before the first Neon boot, stop the local writer, copy the local
database and payments files, and dry-run the cutover import with
`node app/db/scripts/import-local-subscriber-state.mjs --local-db
<path> --payments <path>`. The dry run writes nothing and prints
collection counts only. Compare those counts with the copied files.
Apply only after owner approval, with `--apply
--confirm-empty-neon`. The import refuses a non-empty target, commits
once, reloads, and verifies counts. Only then set
`GOAT_STORAGE_MODE=neon`, pooled `DATABASE_URL` and
`GOAT_DB_SERVICE_USER_ID` in Coolify secrets or the approved secret
store. Also set `GOAT_KILL_SWITCH_PATH` and
`GOAT_ANNOUNCEMENTS_PATH` in both the public and administrator
processes, pointing at the same shared files on a shared volume.
Without a local database path there is no derived shared file, so
both processes refuse to boot in deployed or Neon mode until those
two paths are set. An incident toggle or announcement that reaches
nobody must never report success. Remove `GOAT_LOCAL_DB`, `GOAT_PAYMENTS_STORE_PATH` and
`GOAT_LOCAL_SUBSCRIBER_STORAGE_PATH` from the deployed environment.
The application refuses to start when those local paths ride beside
Neon mode, and staging or production refuses local development mode.
Keep the copied local files read-only as cutover evidence. An old
image that reads only local files is not a safe rollback after Neon
writes, because it would hide newer Neon registrations and payments.

Rollback starts from the pre-migration Neon branch. If the
compensating script must run, export `subscriber_records` and
`subscriber_state_meta`, verify row counts and the state version,
stop the writer, run
`app/db/migrations/compensating/0005_subscriber_records.down.sql`,
then prove the restored branch or export can reload registration,
entitlement, support and audit records before traffic returns.

## Administrator snapshot and identity map

Start the deployed administrator through `app/admin-main.mjs`, not
`app/admin-ui/server.mjs` directly. The composition root loads the same
subscriber snapshot as the public application before boot. Administrator
audit, controls and records, plus the named support, Challenge, Code
Hub and account joins, read from that snapshot. Support replies and
moderation decisions commit with the audit entry through the response
gate. Staging and production refuse local or memory administrator
storage. Local development storage must keep its local development label
in health. Remove `GOAT_LOCAL_DB`, `GOAT_PAYMENTS_STORE_PATH`,
`ADMIN_AUDIT_LOG_PATH`, `ADMIN_CONTROLS_PATH` and
`ADMIN_RECORDS_PATH` beside snapshot storage, because each one would
split truth away from the snapshot.

Health reports the storage mode, label, version, healthy state, cutover
counts for administrator audit, support threads, Challenge entries,
Code Hub entries, users, payments checkouts and payments entitlements,
and the single-writer limit. One active writer only is allowed across
the public and administrator processes until per-record updates land.
A second writer fails closed on version conflict, changes nothing in
Neon, poisons its process and must restart to reload stored state.
Rolling deployment with two active writers and horizontal scale-out
therefore stay closed until the per-record design is built and proven.

Migration `0006_identity_map.sql` binds external sign-in subject,
application owner identifier and Neon universally unique identifier
exactly once, with forced row security. Apply it on a branch first.
Backfill only from verified authentication and application owner
records. Before direct user-role reads open, cutover counts must prove
every application owner mapped exactly once, with zero unmapped owners,
zero unknown mapped owners and zero duplicate external subjects,
application owners or Neon identifiers. Until that proof exists,
service and administrator snapshot contexts remain the write path and
direct user-role reads stay closed. Rollback exports and recounts
`identity_map` before the compensating script drops it.

Administrator boot refuses the administrator state directory and the
access, agent repair, incident queue, autonomous operations and
Paperclip mappings local paths beside any snapshot mode, because a
local path would split truth. Those five stores load through the
snapshot as singleton collections in the existing subscriber records
table, so they need no new table and no new migration. Every mutation
marks the snapshot dirty and commits at the expected version with
audit, controls and records. A corrupt or poisoned store document
fails health closed, blocks its own mutations, and keeps its exact
document through unrelated commits instead of resetting to empty.
Health names the five snapshot stores and reports zero durable memory
stores when the snapshot itself is durable, meaning Neon or the
labelled local development file. In local development memory mode
health counts all five stores as memory, because all five reset on
restart in that mode. Administrator sessions are the one
named memory exception, with expiry and revocation, because restart
ending sessions is a safe failure. Paperclip mapping durability here
proves the mapping record only. It is not a real Paperclip connection
and claims none. Live branch apply and live row security proof still
gate a deployed administrator durability claim.

Cutover import carries the five stores only when their local files
are named: `--admin-access`, `--admin-agent-repair`,
`--admin-incident-queue`, `--admin-autonomous-ops` and
`--admin-paperclip-mappings`, beside `--admin-records` and
`--admin-controls` where those files hold real state. The dry run
must show one row for each named administrator collection before
apply. An unnamed store starts empty, so name every file that holds
real state or record in writing that no such data exists to carry
over. Administrator audit history is not imported by this command.

Rollback to code from before these five collections needs one extra
compensating step. The older loader refuses unknown collections, so
after the first commit writes the five new collections the older
code cannot boot until they are handled. Export the five collections
from `subscriber_records` first and verify the export, stop the
writer, then delete only the rows whose collection is
`adminAccess`, `adminAgentRepair`, `adminIncidentQueue`,
`adminAutonomousOps` or `adminPaperclipMappings`. That delete loses
administrator store state written after cutover, so rolling forward
is the preferred path and the export is the recovery record.

Two snapshot limits stay plain. Each dirty response rewrites the named
collections, and a failed sign-in appends audit, so repeated failed
sign-ins can force repeated full snapshot commits until rate limiting
or per-record audit append lands. The administrator does not refresh
its snapshot while running. If another writer advances Neon, joined
data can be stale until an administrator write fails on version
conflict and the process restarts to reload. Deployment must keep one
active writer across public and administrator processes.

Neon administrator storage alone triggers protected mode. Even when an
operator misses every staging or production environment flag, local
credential files, split local paths, the shared placeholder password,
first run setup and password only sign in stay refused, because the
snapshot holds real subscriber data.
