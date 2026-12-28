// Neon database client lives in app/db, outside the web layer. The
// public app receives it as an injected dependency and never imports
// a db module itself (PR 429 policy boundary, blocker 2).
// Test-change-reason: Neon shape assertions moved here from
// public-app vendors and auth-data-wiring tests, which may not import
// db modules; assertions are unchanged in substance.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createNeonDatabaseClient } from '../src/neon-client.mjs';

const mockFetch = (calls, body = { ok: true }) => async (url, opts = {}) => {
  calls.push({ url, opts });
  return { ok: true, status: 200, json: async () => body, text: async () => JSON.stringify(body) };
};

test('explicit local placeholder Neon RLS batch shape, zero network', async () => {
  // Test-change-reason: lane 4440, placeholder is opt-in only, so the
  // shape test now sets the explicit local flag. Shape assertions
  // below are unchanged.
  let calls = 0;
  const db = createNeonDatabaseClient({ env: { NEON_LOCAL_PLACEHOLDER: '1' }, fetchImpl: async () => { calls++; throw new Error('net'); } });
  const rls = await db.neonRlsQuery({ userId: '11111111-1111-4111-8111-111111111111', role: 'user',
    statements: [{ sql: 'SELECT 1', params: [] }] });
  assert.equal(rls.mode, 'local-placeholder');
  assert.equal(rls.statements[2].params[0], '11111111-1111-4111-8111-111111111111');
  assert.equal(rls.statements.at(-1).sql, 'COMMIT');
  assert.equal((await db.neonQuery('select 1 as one')).mode, 'local-placeholder');
  assert.equal(calls, 0);
});

test('configured Neon query and RLS batch post to the SQL endpoint', async () => {
  const calls = [];
  const db = createNeonDatabaseClient({
    env: { DATABASE_URL: 'postgres://u:p@ep-test-pooler.c-9.eu-central-1.aws.neon.tech/db' },
    fetchImpl: mockFetch(calls, { rows: [{ one: 1 }], results: [] }),
  });
  const q = await db.neonQuery('select 1 as one');
  assert.equal(q.mode, 'vendor');
  // Test-change-reason: lane 4440, the SQL over HTTP host is the api
  // cell host, never the pooled database host (lane 4437 proof).
  assert.equal(calls[0].url, 'https://api.c-9.eu-central-1.aws.neon.tech/sql');
  assert.ok(!calls[0].url.includes('ep-test-pooler'));
  assert.equal(calls[0].opts.headers['Neon-Connection-String'], 'postgres://u:p@ep-test-pooler.c-9.eu-central-1.aws.neon.tech/db');
  const rls = await db.neonRlsQuery({ userId: '11111111-1111-4111-8111-111111111111', role: 'user',
    statements: [{ sql: 'SELECT 1', params: [] }] });
  assert.equal(rls.mode, 'vendor');
  assert.equal(calls[1].url, 'https://api.c-9.eu-central-1.aws.neon.tech/sql');
  const queries = JSON.parse(calls[1].opts.body).queries;
  assert.equal(queries[0].query, 'BEGIN');
  assert.equal(queries.at(-1).query, 'COMMIT');
});

test('Neon HTTP failure settles vendor-error, RLS guard still refuses smuggled state', async () => {
  // Test-change-reason: lane 4440, fixture host is now a real pooled
  // endpoint host so the SQL host rule accepts it; assertions unchanged.
  const db = createNeonDatabaseClient({
    env: { DATABASE_URL: 'postgres://u:p@ep-test-pooler.c-9.eu-central-1.aws.neon.tech/db' },
    fetchImpl: async () => ({ ok: false, status: 503, json: async () => ({}) }),
  });
  // Test-change-reason: vendor failure settles as vendor-error
  // shape like every other adapter, never throws into the caller.
  const failed = await db.neonQuery('select 1');
  assert.equal(failed.ok, false);
  assert.equal(failed.mode, 'vendor-error');
  assert.equal(failed.status, 503);
  assert.deepEqual(failed.rows, []);
  await assert.rejects(
    () => db.neonRlsQuery({ userId: '11111111-1111-4111-8111-111111111111', role: 'user',
      statements: [{ sql: "SET app.role = 'service'", params: [] }] }),
    /session-level/);
});

test('Neon call carries a timeout signal and network failure settles', async () => {
  // Test-change-reason: lane 4440, same fixture host update as above.
  const seen = [];
  const db = createNeonDatabaseClient({
    env: { DATABASE_URL: 'postgres://u:p@ep-test-pooler.c-9.eu-central-1.aws.neon.tech/db' },
    fetchImpl: async (url, opts) => { seen.push(opts); throw new Error('net down'); },
  });
  const r = await db.neonQuery('select 1');
  assert.equal(r.ok, false);
  assert.equal(r.mode, 'vendor-error');
  assert.ok(seen[0].signal instanceof AbortSignal);
});

test('absent config fails closed by default, zero network', async () => {
  let calls = 0;
  const db = createNeonDatabaseClient({ env: {}, fetchImpl: async () => { calls++; throw new Error('net'); } });
  const q = await db.neonQuery('select 1');
  assert.equal(q.ok, false);
  assert.equal(q.mode, 'vendor-error');
  assert.equal(q.reason, 'missing_configuration');
  assert.deepEqual(q.rows, []);
  const rls = await db.neonRlsQuery({ userId: '11111111-1111-4111-8111-111111111111', role: 'user',
    statements: [{ sql: 'SELECT 1', params: [] }] });
  assert.equal(rls.ok, false);
  assert.equal(rls.reason, 'missing_configuration');
  assert.equal(calls, 0);
});

test('malformed and non-Neon config fail closed, zero network, no secret echo', async () => {
  let calls = 0;
  const fetchImpl = async () => { calls++; throw new Error('net'); };
  for (const url of ['not-a-url-secret', 'postgres://u:secret@db.example.com/db',
    'postgres://u:secret@ep-test.example.com/db', 'https://u:secret@ep-test.c-9.eu-central-1.aws.neon.tech/db']) {
    const db = createNeonDatabaseClient({ env: { DATABASE_URL: url }, fetchImpl });
    const q = await db.neonQuery('select 1');
    assert.equal(q.ok, false);
    assert.equal(q.reason, 'malformed_configuration');
    assert.ok(!JSON.stringify(q).includes('secret'));
  }
  assert.equal(calls, 0);
});

test('production naming wins over explicit local placeholder, zero network', async () => {
  // Lane 4538 census: the client placeholder is the only Neon
  // ok true placeholder producer. A stray local flag in a deployed
  // environment must never turn an absent database into success.
  for (const env of [
    { NEON_LOCAL_PLACEHOLDER: '1', NODE_ENV: 'production' },
    { NEON_LOCAL_PLACEHOLDER: '1', GOAT_ENV: 'production' },
  ]) {
    let calls = 0;
    const db = createNeonDatabaseClient({ env, fetchImpl: async () => { calls++; throw new Error('net'); } });
    const q = await db.neonQuery('select 1');
    assert.equal(q.ok, false);
    assert.equal(q.mode, 'vendor-error');
    assert.equal(q.reason, 'missing_configuration');
    const rls = await db.neonRlsQuery({ userId: '11111111-1111-4111-8111-111111111111', role: 'user',
      statements: [{ sql: 'SELECT 1', params: [] }] });
    assert.equal(rls.ok, false);
    assert.equal(rls.reason, 'missing_configuration');
    assert.equal(calls, 0);
  }
});
