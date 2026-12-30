// Per-table cross-user coverage guard (lines 185 and 189 prep).
// The execution proof lives in ../pglite-harness/harness.mjs, which
// runs real Postgres (PGlite) locally. This zero-dependency test
// fails if a table ever drops out of that per-table matrix, if
// bundle_embeddings loses its policy path, if the 0001 compensating
// script goes missing, or if the runbook loses the staging routine.
// It proves coverage shape only. The branch-database CI run and the
// real pgvector column still need hosted minutes and Peter approval
// for any live Neon write.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, existsSync } from 'node:fs';

const read = (p) => readFileSync(new URL(p, import.meta.url), 'utf8');
const migrations = ['0001_schema_v1.sql', '0002_auth_data_expand.sql',
  '0003_durable_collections.sql', '0004_clerk_email_nullable.sql']
  .map((f) => read(`../migrations/${f}`)).join('\n');
const harness = read('../pglite-harness/harness.mjs');
const runbook = read('../NEON-RUNBOOK.md');

// Every table the migrations create, bundle_embeddings included.
// It is created inside a DO block in 0001, so the scan below also
// reads the EXECUTE form. That miss is the named line 185 gap.
const TABLES = [
  'users', 'subscriptions', 'bundles', 'audit_log', 'bundle_embeddings',
  'quota_ledger', 'fixtures', 'fixture_aliases', 'telegram_link_tokens',
  'dsr_requests', 'exclusion_hashes',
  'lifecycle_alerts', 'code_hub_entries', 'challenge_entries',
  'support_threads',
];

test('matrix table list matches every table the migrations create', () => {
  const created = [...migrations.matchAll(
    /CREATE TABLE (?:IF NOT EXISTS )?([a-z_]+)/g)].map((m) => m[1]);
  assert.deepEqual([...new Set(created)].sort(), [...TABLES].sort(),
    'a table was added or removed without updating the per-table matrix');
});

test('every table incl bundle_embeddings has forced RLS and a policy', () => {
  for (const t of TABLES) {
    assert.match(migrations,
      new RegExp(`ALTER TABLE ${t} ENABLE ROW LEVEL SECURITY`), t);
    assert.match(migrations,
      new RegExp(`ALTER TABLE ${t} FORCE ROW LEVEL SECURITY`), t);
    assert.match(migrations,
      new RegExp(`CREATE POLICY [a-z_]+ ON ${t}\\b`), t);
  }
  assert.doesNotMatch(migrations, /USING \(true\)|WITH CHECK \(true\)/);
});

test('harness applies 0003 and checks every table per-table', () => {
  assert.match(harness, /0003_durable_collections\.sql/);
  assert.match(harness, /per-table cross-user/);
  for (const t of TABLES) assert.ok(harness.includes(`'${t}'`), t);
  // pgvector is absent in PGlite, so the harness pre-creates a
  // labelled stand-in before 0002. The policy and grant path under
  // test is then the exact 0002 code that runs on Neon. The real
  // vector(1536) column remains branch-CI proof, named in the harness.
  assert.match(harness, /bundle_embeddings stand-in/);
  assert.doesNotMatch(harness, /bundle_embeddings deferred \(known gap\)/);
});

test('compensating script for 0001 exists and reverses it in order', () => {
  const path = new URL(
    '../migrations/compensating/0001_schema_v1.down.sql', import.meta.url);
  assert.ok(existsSync(path), '0001 compensating script missing');
  const down = readFileSync(path, 'utf8');
  assert.match(down, /-- phase: contract/);
  assert.match(down, /^BEGIN;/m);
  assert.match(down, /COMMIT;/);
  for (const t of ['bundle_embeddings', 'audit_log', 'bundles',
    'subscriptions', 'users'])
    assert.match(down, new RegExp(`DROP TABLE IF EXISTS ${t}\\b`), t);
  for (const ty of ['subscription_status', 'tier'])
    assert.match(down, new RegExp(`DROP TYPE IF EXISTS ${ty}\\b`), ty);
  // Order matters: children before parents, types last.
  assert.ok(down.indexOf('DROP TABLE IF EXISTS bundle_embeddings') <
    down.indexOf('DROP TABLE IF EXISTS bundles'));
  assert.ok(down.indexOf('DROP TABLE IF EXISTS subscriptions') <
    down.indexOf('DROP TABLE IF EXISTS users'));
  assert.ok(down.indexOf('DROP TABLE IF EXISTS users') <
    down.indexOf('DROP TYPE IF EXISTS tier'));
  // It must refuse to be the first step: the 0004, 0003 and 0002
  // compensating scripts undo first, in that order, and the header
  // must say so in full so no operator skips 0004.
  const header = down.split('BEGIN;')[0];
  assert.ok(header.indexOf('0004') !== -1, 'header names 0004 first');
  assert.ok(header.indexOf('0004') < header.indexOf('0003'), '0004 before 0003');
  assert.ok(header.indexOf('0003') < header.indexOf('0002'), '0003 before 0002');
});

test('runbook carries staging step and per-migration routine', () => {
  assert.match(runbook, /[Ss]taging/);
  assert.match(runbook, /per-migration routine/i);
  assert.match(runbook, /compensating\/0001_schema_v1\.down\.sql/);
  assert.match(runbook, /Peter approval/);
  assert.match(runbook, /per-table/);
  // Staging is a live write too: it needs the same per-write
  // approval as branch and main, never a blanket yes.
  assert.match(runbook, /[Ss]taging:[\s\S]*?Peter approval/);
  // NULL Clerk emails are resolved from the real record or the
  // fake branch rows are removed. A placeholder email is invented
  // identity and must never be written to a real database.
  assert.doesNotMatch(runbook, /Clear any NULL Clerk emails/);
  assert.match(runbook, /never invent a placeholder email/i);
});
