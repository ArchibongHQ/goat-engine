import { test } from 'node:test';
import assert from 'node:assert/strict';
import { buildRlsTransaction, assertNoSessionState } from '../src/rls.mjs';

const U1 = '11111111-1111-4111-8111-111111111111';

test('transaction-local context only, pooled connection cannot leak user', () => {
  const tx = buildRlsTransaction({ userId: U1, role: 'user',
    statements: [{ sql: 'SELECT * FROM subscriptions WHERE user_id = $1', params: [U1] }] });
  assert.equal(tx[0].sql, 'BEGIN');
  assert.match(tx[1].sql, /SET LOCAL ROLE goat_app/);
  assert.match(tx[2].sql, /set_config\('app\.user_id', \$1, true\)/);
  assert.deepEqual(tx[2].params, [U1]);
  assert.match(tx[3].sql, /set_config\('app\.role', \$1, true\)/);
  assert.equal(tx.at(-1).sql, 'COMMIT');
  for (const s of tx) assert.doesNotMatch(s.sql, /^\s*SET\s+(?!LOCAL)/i);
});

test('fail closed: bad uuid, bad role, session-level SET in caller SQL refused', () => {
  assert.throws(() => buildRlsTransaction({ userId: "x'; DROP TABLE users;--", role: 'user', statements: [] }), /uuid/);
  assert.throws(() => buildRlsTransaction({ userId: U1, role: 'superuser', statements: [] }), /role/);
  assert.throws(() => buildRlsTransaction({ userId: U1, role: 'user',
    statements: [{ sql: "SET app.user_id = 'other'", params: [] }] }), /session-level/);
  assert.throws(() => assertNoSessionState('SELECT set_config($1,$2,false)'), /session-level/);
  // Test-change-reason: independent review of PR438. Caller SQL calling
  // set_config with true still escalates app.role inside the
  // transaction, so the guard now refuses every caller set_config.
  assert.throws(() => assertNoSessionState('SELECT set_config($1,$2,true)'), /session-level/);
});

test('service role still needs explicit context, anonymous refused', () => {
  assert.throws(() => buildRlsTransaction({ role: 'service', statements: [] }), /uuid/);
  const tx = buildRlsTransaction({ userId: U1, role: 'service', statements: [] });
  assert.deepEqual(tx[3].params, ['service']);
});

// Test-change-reason: blocker 2 boundary fix. Reviewer cases moved
// here unchanged from public-app/test/auth-review-pr438.test.mjs,
// since web layer tests may not import db modules.
test('review: RLS guard refuses session state smuggled in caller SQL', () => {
  const refused = [
    "/*c*/ SET app.role = 'service'",
    "SELECT 1; SET app.role = 'service'",
    "-- note\nSET app.role = 'service'",
    "SET LOCAL app.role = 'service'",
    "SELECT set_config('app.role', 'service', true)",
    "SELECT set_config(concat('app', '.role'), 'service', false)",
    "SELECT set_config('app.role', 'service', 'f'::boolean)",
    'SELECT "set_config"(\'app.role\', \'service\', false)',
    "RESET app.role",
    "SELECT 1; RESET ROLE",
  ];
  for (const sql of refused) assert.throws(() => assertNoSessionState(sql), /session-level/, sql);
  assert.equal(assertNoSessionState('UPDATE users SET display_name = $1 WHERE id = $2'), true);
  assert.equal(assertNoSessionState('SELECT * FROM quota_ledger WHERE user_id = $1'), true);
  const tx = buildRlsTransaction({ userId: '11111111-1111-4111-8111-111111111111', role: 'user',
    statements: [{ sql: 'SELECT quota_spend($1, $2, $3, $4)', params: [] }] });
  assert.equal(tx.at(-1).sql, 'COMMIT');
});
