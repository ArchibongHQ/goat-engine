import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';

const dir = new URL('../migrations/', import.meta.url);
const files = readdirSync(dir).filter((f) => f.endsWith('.sql')).sort();
const all = files.map((f) => readFileSync(new URL(f, dir), 'utf8')).join('\n');
const m2 = readFileSync(new URL('0002_auth_data_expand.sql', dir), 'utf8');
const seed = readFileSync(new URL('../seeds/local_seed.sql', import.meta.url), 'utf8');
const down = readFileSync(new URL('compensating/0002_auth_data_expand.down.sql', dir), 'utf8');

test('migration order numbered, expand phase, transactional', () => {
  assert.deepEqual(files, ['0001_schema_v1.sql', '0002_auth_data_expand.sql']);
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

test('seed is fake, local only, idempotent; compensating script reverses expand', () => {
  assert.match(seed, /LOCAL ONLY/);
  assert.match(seed, /@example\.invalid/);
  assert.match(seed, /ON CONFLICT .* DO NOTHING/);
  assert.doesNotMatch(seed, /@(gmail|yahoo|outlook)\./);
  assert.match(down, /-- phase: contract/);
  assert.match(down, /rollback/i);
});
