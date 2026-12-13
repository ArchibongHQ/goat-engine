import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
const sql = readFileSync(new URL('../migrations/0001_schema_v1.sql', import.meta.url), 'utf8');
const ts = readFileSync(new URL('../src/schema.ts', import.meta.url), 'utf8');

test('all four tables created', () => {
  for (const t of ['users','subscriptions','bundles','audit_log'])
    assert.match(sql, new RegExp(`CREATE TABLE ${t} \\(`));
});
test('RLS enabled and forced on every table', () => {
  for (const t of ['users','subscriptions','bundles','audit_log']) {
    assert.match(sql, new RegExp(`ALTER TABLE ${t} ENABLE ROW LEVEL SECURITY`));
    assert.match(sql, new RegExp(`ALTER TABLE ${t} FORCE ROW LEVEL SECURITY`));
  }
});
test('per-user isolation policies use app.user_id', () => {
  assert.match(sql, /CREATE POLICY users_own/);
  assert.match(sql, /CREATE POLICY subscriptions_own/);
  assert.match(sql, /current_setting\('app\.user_id'/);
});
test('bundles read-only for users, service-only write', () => {
  assert.match(sql, /CREATE POLICY bundles_read ON bundles FOR SELECT/);
  assert.match(sql, /CREATE POLICY bundles_write ON bundles FOR INSERT[\s\S]*?'service'/);
});
test('audit admin-read only, no update/delete policy', () => {
  assert.match(sql, /CREATE POLICY audit_read[\s\S]*?'admin'/);
  assert.doesNotMatch(sql, /POLICY audit_(update|delete)/);
});
test('constraints: email, period, sha256, one-active', () => {
  assert.match(sql, /email ~ /);
  assert.match(sql, /CHECK \(period_end > period_start\)/);
  assert.match(sql, /payload_sha256 ~ '\^\[0-9a-f\]\{64\}\$'/);
  assert.match(sql, /UNIQUE INDEX subscriptions_one_active[\s\S]*?WHERE status = 'active'/);
});
test('tiers match locked pricing names', () => {
  for (const t of ['free_trial','jjc','obong_owo','odogwu']) assert.ok(sql.includes(`'${t}'`) && ts.includes(`'${t}'`));
});
test('pgvector guarded, no payment fields (money gated)', () => {
  assert.match(sql, /CREATE EXTENSION IF NOT EXISTS vector/);
  assert.match(sql, /EXCEPTION WHEN OTHERS/);
  assert.doesNotMatch(sql, /amount|price|paystack|card/i);
});
test('drizzle schema mirrors tables', () => {
  for (const t of ['users','subscriptions','bundles','audit_log']) assert.ok(ts.includes(`'${t}'`));
});
test('transactional migration', () => { assert.match(sql, /^BEGIN;/m); assert.match(sql, /COMMIT;/); });
