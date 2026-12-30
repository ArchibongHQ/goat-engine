import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';

const dir = new URL('../migrations/', import.meta.url);
const files = readdirSync(dir).filter((f) => f.endsWith('.sql')).sort();
const all = files.map((f) => readFileSync(new URL(f, dir), 'utf8')).join('\n');
const m2 = readFileSync(new URL('0002_auth_data_expand.sql', dir), 'utf8');
const seed = readFileSync(new URL('../seeds/local_seed.sql', import.meta.url), 'utf8');
const down = readFileSync(new URL('compensating/0002_auth_data_expand.down.sql', dir), 'utf8');
const m4 = readFileSync(new URL('0004_clerk_email_nullable.sql', dir), 'utf8');
const down4 = readFileSync(new URL('compensating/0004_clerk_email_nullable.down.sql', dir), 'utf8');

test('migration order numbered, expand phase, transactional', () => {
  // Test-change-reason: B60 adds migration 0003 (durable collections)
  // and the Neon settings route adds 0004 (Clerk email nullable),
  // then referral slice 1 adds 0005 (subscriber records, renumbered
  // from 0004 on restack because 0004 was taken on main); the
  // inventory assertion grows with them, nothing is weakened.
  // Referral slice 2 adds 0006 identity map, renumbered from 0005
  // on restack because 0005 is subscriber records.
  assert.deepEqual(files, ['0001_schema_v1.sql', '0002_auth_data_expand.sql',
    '0003_durable_collections.sql', '0004_clerk_email_nullable.sql',
    '0005_subscriber_records.sql', '0006_identity_map.sql']);
  assert.match(m2, /-- phase: expand/);
  assert.match(m2, /^BEGIN;/m); assert.match(m2, /COMMIT;/);
  assert.doesNotMatch(m2, /\b(drop table|drop column|truncate)\b/i);
});

test('every created table has RLS enabled, forced and a policy, none permissive', () => {
  const tables = [...all.matchAll(/CREATE TABLE (?:IF NOT EXISTS )?([a-z_]+) \(/g)].map((m) => m[1]);
  assert.ok(tables.length >= 9, tables.join(','));
  for (const t of tables) {
    assert.match(all, new RegExp(`ALTER TABLE ${t} ENABLE ROW LEVEL SECURITY`), t);
    assert.match(all, new RegExp(`ALTER TABLE ${t} FORCE ROW LEVEL SECURITY`), t);
    assert.match(all, new RegExp(`CREATE POLICY [a-z_]+ ON ${t}\\b`), t);
  }
  assert.doesNotMatch(all, /USING \(true\)|WITH CHECK \(true\)/);
});

test('cross-user holes from 0001 closed: split policies, no user delete path', () => {
  assert.match(m2, /DROP POLICY users_own ON users/);
  assert.match(m2, /DROP POLICY subscriptions_own ON subscriptions/);
  for (const cmd of ['SELECT', 'INSERT', 'UPDATE']) assert.match(m2, new RegExp(`ON users FOR ${cmd}`));
  assert.doesNotMatch(m2, /ON (users|subscriptions) FOR DELETE/);
  assert.match(m2, /ON subscriptions FOR SELECT/);
  assert.match(m2, /ON subscriptions FOR ALL[\s\S]*?app\.role', true\) IN \('admin','service'\)/);
});

test('app role owns nothing: grants only, ledgers append-only', () => {
  assert.match(m2, /CREATE ROLE goat_app NOLOGIN/);
  assert.match(m2, /REVOKE ALL ON ALL TABLES IN SCHEMA public FROM PUBLIC/);
  assert.match(m2, /REVOKE UPDATE, DELETE ON quota_ledger, audit_log FROM goat_app/);
  assert.doesNotMatch(m2, /GRANT (ALL|DELETE|TRUNCATE)[^;]*TO goat_app/);
  assert.doesNotMatch(m2, /ALTER TABLE [a-z_]+ OWNER TO goat_app/);
});

test('quota ledger atomic spend: advisory lock, idempotency, balance floor, caller check', () => {
  assert.match(m2, /CREATE TABLE quota_ledger \(/);
  assert.match(m2, /idempotency_key text NOT NULL UNIQUE/);
  assert.match(m2, /CREATE OR REPLACE FUNCTION quota_spend/);
  assert.match(m2, /pg_advisory_xact_lock/);
  assert.match(m2, /SECURITY DEFINER SET search_path = public/);
  assert.match(m2, /current_setting\('app\.user_id', true\)/);
  assert.match(m2, /REVOKE EXECUTE ON FUNCTION quota_spend[^;]*FROM PUBLIC/);
  // Direct inserts by the app role would let a user forge credits.
  assert.doesNotMatch(m2, /GRANT INSERT ON quota_ledger TO goat_app/);
});

test('fixture lookup: aliases, trigram, full text, auth inside query, deterministic order', () => {
  assert.match(m2, /CREATE TABLE fixtures \(/);
  assert.match(m2, /CREATE TABLE fixture_aliases \(/);
  assert.match(m2, /pg_trgm/);
  assert.match(m2, /tsvector/);
  assert.match(m2, /CREATE OR REPLACE FUNCTION fixture_lookup/);
  assert.match(m2, /app\.role', true\) IN \('user','admin','service'\)/);
  assert.match(m2, /ORDER BY score DESC, kickoff_at, event_id/);
});

test('profile, settings, telegram, legal, DSR and exclusion hash columns exist', () => {
  for (const col of ['display_name', 'settings', 'role', 'telegram_id', 'legal_version', 'legal_accepted_at', 'email_confirmed_at'])
    assert.match(m2, new RegExp(`ADD COLUMN IF NOT EXISTS ${col}\\b`), col);
  assert.match(m2, /CREATE TABLE telegram_link_tokens \(/);
  assert.match(m2, /token_hash text NOT NULL UNIQUE/);
  assert.doesNotMatch(m2, /\btoken text\b/);
  assert.match(m2, /CREATE TABLE dsr_requests \(/);
  assert.match(m2, /due_at timestamptz/);
  assert.match(m2, /CREATE TABLE exclusion_hashes \(/);
});

test('user session cannot rewrite own role or legal acceptance', () => {
  assert.match(m2, /CREATE TRIGGER users_column_guard BEFORE UPDATE ON users/);
  assert.match(m2, /protected_column_update_refused/);
});

// Execution proof 16 Dec 2026 (PGlite, real Postgres WASM, plus a
// non-superuser owner simulation): the four tests below failed against
// the SQL as first shipped. A superuser owner masks every one of them,
// because superusers bypass forced RLS and own every grant.
test('quota_spend insert has an RLS policy for the definer owner', () => {
  // quota_spend is SECURITY DEFINER, so its INSERT runs as the table
  // owner. Forced RLS binds a non-bypass owner, and with no INSERT
  // policy every spend and grant is refused. The policy must still
  // bind the row to the caller context, and goat_app must keep no
  // direct INSERT grant (asserted above), so the function stays the
  // only write path.
  assert.match(m2, /CREATE POLICY quota_ledger_insert ON quota_ledger FOR INSERT/);
  assert.match(m2, /quota_ledger_insert[\s\S]*?WITH CHECK \(user_id = NULLIF\(current_setting\('app\.user_id', true\),''\)::uuid\s+OR current_setting\('app\.role', true\) = 'service'\)/);
});

test('service write policies have matching grants, delete stays denied', () => {
  // Policies promised service writes that grants denied: service
  // sessions as goat_app could not insert subscriptions, bundles,
  // fixtures or aliases at all (permission denied, proven by
  // execution). Grants must match policies without opening DELETE.
  assert.match(m2, /GRANT INSERT, UPDATE ON subscriptions, fixtures, fixture_aliases TO goat_app/);
  assert.match(m2, /GRANT INSERT ON bundles TO goat_app/);
  assert.doesNotMatch(m2, /GRANT[^;]*DELETE[^;]*TO goat_app/);
});

test('migration user can SET ROLE goat_app on plain Postgres', () => {
  // rls.mjs runs SET LOCAL ROLE goat_app from the owner session.
  // Creating a role does not grant membership on older Postgres, so
  // the migration must grant it explicitly or every app transaction
  // fails with permission denied on a plain local database.
  assert.match(m2, /GRANT goat_app TO CURRENT_USER/);
});

test('seed sets service RLS context; rollback drops embeddings policy', () => {
  // Seed inserts run as the owner under forced RLS: without a
  // transaction-local service context the users insert is refused,
  // and the quota insert needs the service branch of its policy.
  assert.match(seed, /set_config\('app\.role', 'service', true\)/);
  // 0002 creates bundle_embeddings_service when pgvector exists, so
  // the compensating script must drop it or re-applying 0002 after a
  // rollback fails on a duplicate policy.
  assert.match(down, /bundle_embeddings_service/);
  assert.match(m2, /GRANT SELECT, INSERT, UPDATE ON bundle_embeddings TO goat_app/);
});

test('seed is fake, local only, idempotent; compensating script reverses expand', () => {
  assert.match(seed, /LOCAL ONLY/);
  assert.match(seed, /@example\.invalid/);
  assert.match(seed, /ON CONFLICT .* DO NOTHING/);
  assert.doesNotMatch(seed, /@(gmail|yahoo|outlook)\./);
  assert.match(down, /-- phase: contract/);
  assert.match(down, /rollback/i);
});

test('0004 makes email nullable for Clerk identity, compensating script guarded', () => {
  assert.match(m4, /-- phase: expand/);
  assert.match(m4, /^BEGIN;/m); assert.match(m4, /COMMIT;/);
  assert.match(m4, /ALTER TABLE users ALTER COLUMN email DROP NOT NULL/);
  assert.doesNotMatch(m4, /@example|placeholder@/i);
  assert.match(down4, /-- phase: contract/);
  assert.match(down4, /email IS NULL/);
  assert.match(down4, /RAISE EXCEPTION 'email_null_rows_exist/);
  assert.match(down4, /ALTER TABLE users ALTER COLUMN email SET NOT NULL/);
});
