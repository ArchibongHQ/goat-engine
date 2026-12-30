// Subscriber storage seam proof. Offline fakes only: no credential,
// no network and no live database are used in this file.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, readFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import {
  SUBSCRIBER_COLLECTIONS,
  createLocalDevelopmentSubscriberStorage,
  createNeonSubscriberStorage,
  createSubscriberStorage,
  resolveSubscriberStorageConfig,
  snapshotCollections,
  stateFromCollections,
} from '../src/subscriber-storage.mjs';
import { importLocalSubscriberState } from '../src/subscriber-import.mjs';

const SERVICE_UUID = '22222222-2222-4222-8222-222222222222';
const LOCAL_COLLECTIONS = [
  'users', 'sessions', 'checkouts', 'entitlements', 'webhookEvents', 'audit',
  'telegramLinkTokens', 'dsrRequests', 'exclusionHashes', 'identityTombstones',
  'recoveryRequests', 'usage', 'codeHubEntries', 'challengeEntries',
  'bankrollEntries', 'chatJobs', 'founding', 'historyEvents', 'lifecycleAlerts',
  'referrals', 'researchLedger', 'supportThreads', 'telegramLinkAttempts',
  'telegramLinkCodes', 'telegramLinks', 'telegramUpdates', 'trackingWatches',
  'trials',
];

test('registry covers identity, trial, referral, entitlement, payment, support, chat and admin audit records', () => {
  for (const name of LOCAL_COLLECTIONS) assert.ok(SUBSCRIBER_COLLECTIONS[name], name);
  for (const name of [
    'paymentsCheckouts', 'paymentsEntitlements', 'paymentsSeenEvents',
    'paymentsMismatches', 'paymentsAuditLog', 'paymentsUsage',
    'paymentsConfirmCards', 'paymentsCreditedBoards', 'paymentsDisputes',
    'adminAudit', 'adminRecords', 'adminControls',
  ]) assert.ok(SUBSCRIBER_COLLECTIONS[name], name);
  assert.equal(SUBSCRIBER_COLLECTIONS.users.ownerField, 'id');
  assert.equal(SUBSCRIBER_COLLECTIONS.trials.ownerField, 'userId');
  assert.equal(SUBSCRIBER_COLLECTIONS.referrals.ownerField, 'userId');
  assert.equal(SUBSCRIBER_COLLECTIONS.supportThreads.ownerField, 'userId');
  assert.equal(SUBSCRIBER_COLLECTIONS.chatJobs.ownerField, 'userId');
});

test('environment selection fails closed in deployed mode and labels local development', () => {
  assert.deepEqual(resolveSubscriberStorageConfig({}), {
    mode: 'local-development-memory', label: 'Local development memory only',
  });
  assert.equal(resolveSubscriberStorageConfig({
    GOAT_STORAGE_MODE: 'local-development',
    GOAT_LOCAL_SUBSCRIBER_STORAGE_PATH: '/tmp/subscriber-storage.json',
  }).mode, 'local-development-file');
  assert.throws(() => resolveSubscriberStorageConfig({
    GOAT_ENV: 'staging', GOAT_STORAGE_MODE: 'local-development',
    GOAT_LOCAL_DB: '/data/local-db.json',
  }), /subscriber_storage_local_forbidden_in_deployed_mode/);
  assert.throws(() => resolveSubscriberStorageConfig({
    GOAT_ENV: 'production', GOAT_STORAGE_MODE: 'neon',
  }), /subscriber_storage_neon_not_configured/);
  assert.throws(() => resolveSubscriberStorageConfig({
    GOAT_ENV: 'staging', GOAT_STORAGE_MODE: 'neon',
    DATABASE_URL: 'postgres://example.invalid/db',
    GOAT_DB_SERVICE_USER_ID: SERVICE_UUID,
    GOAT_PAYMENTS_STORE_PATH: '/data/payments.json',
  }), /subscriber_storage_local_path_forbidden_with_neon/);
  assert.deepEqual(resolveSubscriberStorageConfig({
    GOAT_ENV: 'staging', GOAT_STORAGE_MODE: 'neon',
    DATABASE_URL: 'postgres://example.invalid/db',
    GOAT_DB_SERVICE_USER_ID: SERVICE_UUID,
  }), { mode: 'neon', label: 'Neon subscriber storage', serviceUserId: SERVICE_UUID });
});

test('snapshot conversion preserves local database and payments state with owner scope', () => {
  const localDb = {
    users: [{ id: 'usr_1', email: 'one@example.com' }],
    trials: [{ userId: 'usr_1', startedAt: 1, expiresAt: 2 }],
    referrals: [{ userId: 'usr_1', code: 'REF1', claimedBy: [] }],
    entitlements: [{ userId: 'usr_1', tier: 'jjc', reference: 'ref_1' }],
    webhookEvents: ['evt_1'],
    supportThreads: [{ id: 'thread_1', userId: 'usr_1', messages: [] }],
    chatJobs: [{ id: 'job_1', userId: 'usr_1', status: 'answered' }],
    audit: [{ id: 1, action: 'auth.register', detail: { userId: 'usr_1' } }],
  };
  const paymentsState = {
    version: 1,
    checkouts: [['ref_1', { reference: 'ref_1', userId: 'usr_1', status: 'paid' }]],
    entitlements: [['usr_1', { userId: 'usr_1', tier: 'jjc', reference: 'ref_1' }]],
    seenEvents: ['evt_1'], mismatches: [], auditLog: [{ userId: 'usr_1', action: 'payment.paid' }],
    usage: [['usr_1|2026-12-24', { query: 1, conversion: 0 }]],
    confirmCards: [], creditedBoards: ['usr_1|2026-12-24'], disputes: [['usr_1', 0]],
    futureField: { kept: true },
  };
  const adminState = {
    adminAudit: [{ id: 'audit-1', actor: 'admin_1', action: 'support.reply' }],
    adminRecords: { queue: ['thread_1'] },
    adminControls: { paused: false },
    adminAccess: { version: 1, grants: [] },
    adminAgentRepair: { version: 1, seq: 0, queue: [] },
    adminIncidentQueue: { version: 1, seq: 0, queue: [] },
    adminAutonomousOps: { version: 1, seq: 0, tasks: [], digests: {} },
    adminPaperclipMappings: { version: 1, mappings: [] },
  };
  const collections = snapshotCollections({ localDb, paymentsState, adminState });
  assert.equal(collections.users[0].ownerId, 'usr_1');
  assert.equal(collections.trials[0].ownerId, 'usr_1');
  assert.equal(collections.paymentsCheckouts[0].ownerId, 'usr_1');
  assert.equal(collections.paymentsEntitlements[0].ownerId, 'usr_1');
  assert.equal(collections.webhookEvents[0].ownerId, 'system');
  const restored = stateFromCollections(collections);
  assert.deepEqual(restored.localDb.users, localDb.users);
  assert.deepEqual(restored.localDb.trials, localDb.trials);
  assert.deepEqual(restored.localDb.webhookEvents, ['evt_1']);
  assert.deepEqual(restored.paymentsState, paymentsState);
  assert.deepEqual(restored.adminState, adminState);
});

function fakeNeonClient() {
  const calls = [];
  let version = 7;
  let lastCommitId = null;
  let records = [];
  return {
    calls,
    async neonRlsQuery({ userId, role, statements }) {
      calls.push({ userId, role, statements });
      const results = statements.map((statement) => {
        if (statement.sql.startsWith('SELECT m.version')) {
          return { rows: [{ version, records: structuredClone(records) }] };
        }
        if (statement.sql.startsWith('SELECT collection, record_id')) {
          const owner = statement.params[1];
          const collection = statement.params[0];
          const rows = records.filter((row) => (!owner || row.owner_id === owner)
            && (!collection || row.collection === collection));
          return { rows: structuredClone(rows) };
        }
        if (statement.sql.startsWith('UPDATE subscriber_state_meta')) {
          if (statement.params[0] !== version) return { rows: [] };
          version += 1;
          lastCommitId = statement.params[1];
          return { rows: [{ version }] };
        }
        if (statement.sql.startsWith('DELETE FROM subscriber_records')) {
          if (statement.params[1] !== version
            || statement.params[2] !== lastCommitId) return { rows: [] };
          const names = JSON.parse(statement.params[0]);
          records = records.filter((row) => !names.includes(row.collection));
          return { rows: [] };
        }
        if (statement.sql.startsWith('INSERT INTO subscriber_records')) {
          if (statement.params[1] !== version
            || statement.params[2] !== lastCommitId) return { rows: [] };
          records.push(...JSON.parse(statement.params[0]).map((row) => ({
            collection: row.collection,
            record_id: row.record_id,
            owner_id: row.owner_id,
            ordinal: row.ordinal,
            doc: row.doc,
          })));
          return { rows: [] };
        }
        return { rows: [] };
      });
      return {
        ok: true, mode: 'vendor', rows: [],
        results: [{ rows: [] }, { rows: [] }, { rows: [] }, { rows: [] }, ...results, { rows: [] }],
      };
    },
  };
}

test('neon commit is one owner-scoped transaction with advisory lock and version guard', async () => {
  const client = fakeNeonClient();
  const storage = createNeonSubscriberStorage({ client, serviceUserId: SERVICE_UUID });
  const collections = snapshotCollections({
    localDb: {
      users: [{ id: 'usr_1' }],
      entitlements: [{ userId: 'usr_1', tier: 'jjc', reference: 'ref_1' }],
      audit: [{ id: 1, action: 'payments.entitlement_granted', detail: { userId: 'usr_1' } }],
    },
    paymentsState: {
      version: 1,
      checkouts: [['ref_1', { reference: 'ref_1', userId: 'usr_1', status: 'paid' }]],
      entitlements: [['usr_1', { userId: 'usr_1', tier: 'jjc', reference: 'ref_1' }]],
      seenEvents: ['evt_1'], mismatches: [], auditLog: [], usage: [],
      confirmCards: [], creditedBoards: [], disputes: [],
    },
  });
  const committed = await storage.commitSnapshot({ collections, expectedVersion: 7 });
  assert.equal(committed.version, 8);
  assert.equal(client.calls.length, 1);
  assert.equal(client.calls[0].role, 'service');
  assert.equal(client.calls[0].userId, SERVICE_UUID);
  const sql = client.calls[0].statements.map((statement) => statement.sql).join('\n');
  assert.match(sql, /pg_advisory_xact_lock/);
  assert.match(sql, /UPDATE subscriber_state_meta/);
  assert.match(sql, /DELETE FROM subscriber_records/);
  assert.match(sql, /INSERT INTO subscriber_records/);
  assert.ok(!sql.includes('usr_1'), 'owner values travel as bound parameters only');

  const loaded = await storage.loadSnapshot();
  assert.equal(loaded.version, 8);
  assert.deepEqual(loaded.state.localDb.users, [{ id: 'usr_1' }]);
  assert.equal(loaded.state.paymentsState.checkouts[0][1].status, 'paid');

  const own = await storage.list('paymentsEntitlements', { ownerId: 'usr_1' });
  assert.equal(own.length, 1);
  assert.deepEqual(await storage.list('paymentsEntitlements', { ownerId: 'usr_2' }), []);

  const stale = snapshotCollections({
    localDb: { users: [{ id: 'usr_stale' }] },
    paymentsState: null,
  });
  await assert.rejects(
    () => storage.commitSnapshot({ collections: stale, expectedVersion: 7 }),
    /subscriber_storage_version_conflict/,
  );
  const afterStale = await storage.loadSnapshot();
  assert.deepEqual(afterStale.state.localDb.users, [{ id: 'usr_1' }],
    'a stale writer must change nothing before it reports the conflict');
});

test('neon storage refuses placeholder clients and owner mismatches', async () => {
  const placeholder = {
    async neonRlsQuery() { return { ok: true, mode: 'local-placeholder', rows: [], results: [] }; },
  };
  const storage = createNeonSubscriberStorage({ client: placeholder, serviceUserId: SERVICE_UUID });
  await assert.rejects(() => storage.loadSnapshot(), /subscriber_storage_not_configured/);
  await assert.rejects(() => storage.commitSnapshot({
    expectedVersion: 0,
    collections: {
      paymentsEntitlements: [{
        recordId: 'usr_2', ownerId: 'usr_1', ordinal: 0,
        doc: { key: 'usr_2', value: { userId: 'usr_2' } },
      }],
    },
  }), /subscriber_storage_owner_mismatch/);
});

test('local development storage is explicit, atomic in shape and version guarded', async () => {
  const path = join(mkdtempSync(join(tmpdir(), 'subscriber-storage-')), 'state.json');
  const storage = createLocalDevelopmentSubscriberStorage({ path });
  assert.equal(storage.mode, 'local-development-file');
  assert.match(storage.label, /Local development/);
  const collections = snapshotCollections({
    localDb: { users: [{ id: 'usr_1' }], supportThreads: [] },
    paymentsState: null,
  });
  assert.deepEqual(await storage.loadSnapshot(), {
    version: 0,
    collections: {},
    state: {
      localDb: {}, paymentsState: null,
      adminState: {
        adminAudit: [], adminRecords: null, adminControls: null,
        adminAccess: null, adminAgentRepair: null,
        adminIncidentQueue: null, adminAutonomousOps: null,
        adminPaperclipMappings: null,
      },
    },
  });
  assert.equal((await storage.commitSnapshot({ collections, expectedVersion: 0 })).version, 1);
  const reopened = createLocalDevelopmentSubscriberStorage({ path });
  assert.equal((await reopened.loadSnapshot()).state.localDb.users[0].id, 'usr_1');
  await assert.rejects(
    () => reopened.commitSnapshot({ collections, expectedVersion: 0 }),
    /subscriber_storage_version_conflict/,
  );
});

test('selector creates neon only with an injected client and local only when labelled', () => {
  assert.equal(createSubscriberStorage({ env: {} }).mode, 'local-development-memory');
  assert.throws(() => createSubscriberStorage({
    env: {
      GOAT_ENV: 'staging', GOAT_STORAGE_MODE: 'neon',
      DATABASE_URL: 'postgres://example.invalid/db',
      GOAT_DB_SERVICE_USER_ID: SERVICE_UUID,
    },
  }), /subscriber_storage_client_required/);
  assert.equal(createSubscriberStorage({
    env: {
      GOAT_ENV: 'staging', GOAT_STORAGE_MODE: 'neon',
      DATABASE_URL: 'postgres://example.invalid/db',
      GOAT_DB_SERVICE_USER_ID: SERVICE_UUID,
    },
    client: fakeNeonClient(),
  }).mode, 'neon');
});

test('migration 0005 creates forced row security, owner index, version row and rollback', () => {
  const sql = readFileSync(new URL('../migrations/0005_subscriber_records.sql', import.meta.url), 'utf8');
  const down = readFileSync(
    new URL('../migrations/compensating/0005_subscriber_records.down.sql', import.meta.url), 'utf8');
  assert.match(sql, /CREATE TABLE subscriber_records/);
  assert.match(sql, /CREATE TABLE subscriber_state_meta/);
  assert.match(sql, /PRIMARY KEY \(collection, record_id\)/);
  assert.match(sql, /CREATE INDEX subscriber_records_owner_idx/);
  assert.match(sql, /ALTER TABLE subscriber_records FORCE ROW LEVEL SECURITY/);
  assert.match(sql, /ALTER TABLE subscriber_state_meta FORCE ROW LEVEL SECURITY/);
  assert.match(sql, /INSERT INTO subscriber_state_meta \(id, version\) VALUES \(1, 0\)/);
  assert.match(sql, /GRANT SELECT, INSERT, UPDATE, DELETE/);
  assert.match(down, /DROP TABLE IF EXISTS subscriber_records/);
  assert.match(down, /DROP TABLE IF EXISTS subscriber_state_meta/);
});

test('cutover import dry-runs, applies once into empty storage and refuses overwrite', async () => {
  const storage = createLocalDevelopmentSubscriberStorage({});
  const localDb = { users: [{ id: 'usr_1', email: 'one@example.com' }] };
  const dry = await importLocalSubscriberState({ storage, localDb });
  assert.equal(dry.applied, false);
  assert.equal(dry.counts.users, 1);
  assert.equal((await storage.loadSnapshot()).version, 0);
  const applied = await importLocalSubscriberState({ storage, localDb, apply: true });
  assert.equal(applied.applied, true);
  assert.equal(applied.version, 1);
  assert.equal((await storage.loadSnapshot()).state.localDb.users[0].id, 'usr_1');
  await assert.rejects(
    () => importLocalSubscriberState({ storage, localDb, apply: true }),
    /subscriber_import_target_not_empty/,
  );
});

test('deployed signals refuse local storage in every spelling', () => {
  for (const env of [
    { GOAT_ENV: 'prod' }, { GOAT_ENV: ' stage ' }, { GOAT_ENV: 'preview' },
    { NODE_ENV: 'production' }, { NODE_ENV: 'staging' },
  ]) {
    assert.throws(
      () => resolveSubscriberStorageConfig({ ...env, GOAT_STORAGE_MODE: 'local-development' }),
      /subscriber_storage_local_forbidden_in_deployed_mode/,
      JSON.stringify(env),
    );
  }
});

test('a user record with no owner fails closed, system collections keep system owner', () => {
  assert.throws(
    () => snapshotCollections({ localDb: { sessions: [{ tokenHash: 'x' }] } }),
    /subscriber_storage_owner_missing/,
  );
  const collections = snapshotCollections({
    localDb: { webhookEvents: ['evt-1'] },
  });
  assert.equal(collections.webhookEvents[0].ownerId, 'system');
});
