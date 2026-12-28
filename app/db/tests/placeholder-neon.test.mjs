// Placeholder honesty for the Neon client: an unconfigured database
// must never read as a successful empty query.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createNeonDatabaseClient } from '../src/neon-client.mjs';

const noFetch = async () => { throw new Error('network must not be called'); };

test('absent DATABASE_URL fails closed by name, zero network', async () => {
  const db = createNeonDatabaseClient({ env: {}, fetchImpl: noFetch });
  const q = await db.neonQuery('select 1');
  assert.equal(q.ok, false);
  assert.equal(q.reason, 'missing_configuration');
  const r = await db.neonRlsQuery({ userId: '11111111-1111-4111-8111-111111111111', role: 'user', statements: [{ sql: 'select 1', params: [] }] });
  assert.equal(r.ok, false);
  assert.equal(r.reason, 'missing_configuration');
});

test('explicit local placeholder is labelled and still ok false', async () => {
  const db = createNeonDatabaseClient({ env: { NEON_LOCAL_PLACEHOLDER: '1' }, fetchImpl: noFetch });
  const q = await db.neonQuery('select 1');
  assert.equal(q.ok, false);
  assert.equal(q.mode, 'local-placeholder');
  assert.equal(q.reason, 'local_placeholder');
});

test('production naming wins over the placeholder flag', async () => {
  for (const env of [{ NEON_LOCAL_PLACEHOLDER: '1', NODE_ENV: 'production' }, { NEON_LOCAL_PLACEHOLDER: '1', GOAT_ENV: 'production' }]) {
    const db = createNeonDatabaseClient({ env, fetchImpl: noFetch });
    const q = await db.neonQuery('select 1');
    assert.equal(q.ok, false);
    assert.equal(q.reason, 'missing_configuration');
  }
});
