// B60 durable store adapter: offline fakes only. No key, no network,
// no send. The fake Neon client records statements and answers in
// the batch shape neon-client returns.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import {
  DURABLE_DOMAINS, createDurableStore, createFileCollectionStore,
  createMemoryCollectionStore, createNeonCollectionStore,
} from '../src/collection-store.mjs';

const SERVICE_UUID = '22222222-2222-4222-8222-222222222222';
const ROWS = {
  lifecycle: { id: 'usr_1', userId: 'usr_1', consent: { channel: 'email' }, outbox: [] },
  codeHub: { id: 'ch_1', submitterId: 'usr_1', code: 'ABC', reports: [] },
  challenge: { id: 'ce_1', userId: 'usr_1', settledAt: null },
  support: { id: 'st_1', userId: 'usr_1', messages: [{ body: 'help' }] },
};

test('registry covers the four domains with local key, table and owner field', () => {
  assert.deepEqual(Object.keys(DURABLE_DOMAINS).sort(),
    ['challenge', 'codeHub', 'lifecycle', 'support']);
  assert.equal(DURABLE_DOMAINS.lifecycle.localKey, 'lifecycleAlerts');
  assert.equal(DURABLE_DOMAINS.codeHub.table, 'code_hub_entries');
  assert.equal(DURABLE_DOMAINS.codeHub.ownerField, 'submitterId');
  assert.equal(DURABLE_DOMAINS.support.table, 'support_threads');
});

test('memory store round-trips all four domains and clones rows', async () => {
  const store = createMemoryCollectionStore();
  for (const [domain, row] of Object.entries(ROWS)) {
    await store.put(domain, row);
    const [got] = await store.list(domain);
    assert.deepEqual(got, row);
    got.id = 'mutated';
    assert.equal((await store.list(domain))[0].id, row.id);
    assert.equal(await store.remove(domain, row.id), true);
    assert.equal(await store.remove(domain, row.id), false);
    assert.deepEqual(await store.list(domain), []);
  }
});

test('file store writes the local db shape and preserves other collections', async () => {
  const path = join(mkdtempSync(join(tmpdir(), 'b60-')), 'db.json');
  writeFileSync(path, JSON.stringify({ users: [{ id: 'usr_1' }], supportThreads: [] }));
  const store = createFileCollectionStore(path);
  for (const [domain, row] of Object.entries(ROWS)) await store.put(domain, row);
  const doc = JSON.parse(readFileSync(path, 'utf8'));
  assert.deepEqual(doc.users, [{ id: 'usr_1' }]);
  assert.deepEqual(doc.lifecycleAlerts, [ROWS.lifecycle]);
  assert.deepEqual(doc.codeHubEntries, [ROWS.codeHub]);
  assert.deepEqual(doc.challengeEntries, [ROWS.challenge]);
  assert.deepEqual(doc.supportThreads, [ROWS.support]);
  // A fresh instance over the same file sees the same rows: restart proof.
  const reopened = createFileCollectionStore(path);
  assert.deepEqual(await reopened.list('support'), [ROWS.support]);
  // Upsert replaces by id, remove deletes by id.
  await reopened.put('support', { ...ROWS.support, queueStatus: 'open' });
  assert.equal((await reopened.list('support')).length, 1);
  assert.equal((await reopened.list('support'))[0].queueStatus, 'open');
  assert.equal(await reopened.remove('support', 'st_1'), true);
  assert.deepEqual(await reopened.list('support'), []);
});

test('file store fails closed on torn or wrong-shape files, untouched', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'b60-'));
  const torn = join(dir, 'torn.json');
  writeFileSync(torn, '{not json');
  await assert.rejects(() => createFileCollectionStore(torn).list('support'),
    /durable_store_corrupt/);
  assert.equal(readFileSync(torn, 'utf8'), '{not json');
  const wrong = join(dir, 'wrong.json');
  writeFileSync(wrong, JSON.stringify({ supportThreads: { nope: true } }));
  await assert.rejects(() => createFileCollectionStore(wrong).put('support', ROWS.support),
    /durable_store_corrupt/);
});

test('bad domain, id, owner and oversize rows are refused before any write', async () => {
  const store = createMemoryCollectionStore();
  await assert.rejects(() => store.put('users', { id: 'x', userId: 'u' }),
    /durable_store_unknown_domain/);
  await assert.rejects(() => store.put('support', { userId: 'u' }), /durable_store_bad_row/);
  await assert.rejects(() => store.put('support', { id: 'x' }), /durable_store_bad_row/);
  await assert.rejects(() => store.put('codeHub', { id: 'x', userId: 'u' }),
    /durable_store_bad_row/);
  await assert.rejects(
    () => store.put('support', { id: 'x', userId: 'u', blob: 'a'.repeat(300000) }),
    /durable_store_bad_row/);
});

// Fake Neon client: an in-memory table map behind the RLS batch shape.
function fakeNeon() {
  const tables = new Map();
  const calls = [];
  return {
    tables, calls,
    async neonRlsQuery({ userId, role, statements }) {
      calls.push({ userId, role, statements });
      const { sql, params } = statements[0];
      const table = sql.match(/(?:FROM|INTO) (\w+)/)[1];
      if (!tables.has(table)) tables.set(table, new Map());
      const rows = tables.get(table);
      let out = [];
      if (sql.startsWith('SELECT')) out = [...rows.values()].map((doc) => ({ doc }));
      if (sql.startsWith('INSERT')) rows.set(params[0], JSON.parse(params[2]));
      if (sql.startsWith('DELETE')) out = rows.delete(params[0]) ? [{ id: params[0] }] : [];
      const results = [{ rows: [] }, { rows: [] }, { rows: [] }, { rows: [] }, { rows: out }, { rows: [] }];
      return { ok: true, mode: 'vendor', rows: [], results };
    },
  };
}

test('neon store upserts, lists and removes through bound parameters only', async () => {
  const client = fakeNeon();
  const store = createNeonCollectionStore({ client, serviceUserId: SERVICE_UUID });
  for (const [domain, row] of Object.entries(ROWS)) await store.put(domain, row);
  for (const [domain, row] of Object.entries(ROWS))
    assert.deepEqual(await store.list(domain), [row]);
  assert.equal(await store.remove('challenge', 'ce_1'), true);
  assert.equal(await store.remove('challenge', 'ce_1'), false);
  // Service role context on every call, values never inside the SQL.
  for (const call of client.calls) {
    assert.equal(call.role, 'service');
    assert.equal(call.userId, SERVICE_UUID);
    assert.ok(!call.statements[0].sql.includes('usr_1'));
  }
  const insert = client.calls.find((c) => c.statements[0].sql.startsWith('INSERT INTO code_hub_entries'));
  assert.deepEqual(insert.statements[0].params.slice(0, 2), ['ch_1', 'usr_1']);
  // An injection-shaped id stays a parameter and matches nothing.
  assert.equal(await store.remove('support', "x'; DROP TABLE support_threads; --"), false);
  assert.deepEqual(await store.list('support'), [ROWS.support]);
});

test('neon store fails closed when unconfigured, never pretends a save', async () => {
  const placeholder = { async neonRlsQuery() { return { ok: true, mode: 'local-placeholder', rows: [] }; } };
  const store = createNeonCollectionStore({ client: placeholder, serviceUserId: SERVICE_UUID });
  await assert.rejects(() => store.put('support', ROWS.support), /durable_store_not_configured/);
  await assert.rejects(() => store.list('support'), /durable_store_not_configured/);
  assert.throws(() => createNeonCollectionStore({ client: placeholder, serviceUserId: 'usr_1' }),
    /durable_store_not_configured/);
  assert.throws(() => createDurableStore({ client: placeholder }), /durable_store_not_configured/);
});

test('selector picks neon, file, then memory', () => {
  assert.equal(createDurableStore({}).mode, 'memory');
  assert.equal(createDurableStore({ path: '/tmp/b60.json' }).mode, 'local-file');
  assert.equal(createDurableStore({ client: fakeNeon(), serviceUserId: SERVICE_UUID }).mode, 'neon');
});

test('migration 0003 shapes the four tables with forced RLS and a rollback', () => {
  const sql = readFileSync(new URL('../migrations/0003_durable_collections.sql', import.meta.url), 'utf8');
  const down = readFileSync(new URL('../migrations/compensating/0003_durable_collections.down.sql', import.meta.url), 'utf8');
  for (const spec of Object.values(DURABLE_DOMAINS)) {
    assert.match(sql, new RegExp(`CREATE TABLE ${spec.table} \\(`));
    assert.match(sql, new RegExp(`ALTER TABLE ${spec.table} FORCE ROW LEVEL SECURITY`));
    assert.match(sql, new RegExp(`CREATE POLICY ${spec.table}_write`));
    assert.match(down, new RegExp(`DROP TABLE IF EXISTS ${spec.table}`));
  }
  assert.match(sql, /GRANT SELECT, INSERT, UPDATE, DELETE/);
  assert.match(sql, /REVOKE ALL ON/);
});
