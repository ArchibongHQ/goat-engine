// Composition root offline proof. No network, no real key, no money.
// Neon mode loads subscriber storage before the application starts.
// Local mode remains available only as labelled local development.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createMainApp, createMainAppAsync } from '../../main.mjs';

const jsonRes = (body, status = 200) => ({
  ok: status < 300, status,
  json: async () => body, text: async () => JSON.stringify(body),
});
const SERVICE_UUID = '22222222-2222-4222-8222-222222222222';

test('composition root loads Neon subscriber storage before creating the app', async () => {
  const calls = [];
  const env = {
    GOAT_STORAGE_MODE: 'neon',
    GOAT_DB_SERVICE_USER_ID: SERVICE_UUID,
    GOAT_KILL_SWITCH_PATH: '/tmp/goat-composition-kill.json',
    GOAT_ANNOUNCEMENTS_PATH: '/tmp/goat-composition-announcements.json',
    DATABASE_URL: 'postgres://u:p@ep-example-pooler.c-9.eu-central-1.aws.neon.tech/neondb',
    DATABASE_URL_DIRECT: 'postgres://u:p@ep-example.c-9.eu-central-1.aws.neon.tech/neondb',
  };
  const server = await createMainAppAsync({ env, fetchImpl: async (url, opts = {}) => {
    calls.push({ url, opts });
    const body = JSON.parse(opts.body);
    if (body.queries) {
      return jsonRes({
        results: [
          { rows: [] }, { rows: [] }, { rows: [] }, { rows: [] },
          { rows: [{
            version: 3,
            records: [{
              collection: 'users', record_id: 'usr_1', owner_id: 'usr_1', ordinal: 0,
              doc: { id: 'usr_1', email: 'one@example.com' },
            }],
          }] },
          { rows: [] },
        ],
      });
    }
    return jsonRes({ rows: [{ one: 1 }] });
  } });
  try {
    assert.equal(server.goat.storage.mode, 'neon');
    assert.equal(server.goat.storage.version, 3);
    assert.equal(server.goat.db.data.users[0].id, 'usr_1');
    const r = await server.goat.vendors.database.neonQuery('select 1 as one');
    assert.equal(r.ok, true);
    assert.equal(r.mode, 'vendor');
    assert.deepEqual(r.rows, [{ one: 1 }]);
    assert.equal(calls[0].url,
      'https://ep-example-pooler.c-9.eu-central-1.aws.neon.tech/sql');
    assert.ok(calls[0].opts.headers['Neon-Connection-String'],
      'connection string travels in the header only');
    assert.throws(() => createMainApp({ env }), /subscriber_storage_async_required/);
  } finally { server.closeAllConnections?.(); server.close(); }
});

test('composition root refuses local storage in staging', () => {
  assert.throws(() => createMainApp({
    env: {
      GOAT_ENV: 'staging',
      GOAT_STORAGE_MODE: 'local-development',
      GOAT_LOCAL_DB: '/data/local-db.json',
    },
  }), /subscriber_storage_local_forbidden_in_deployed_mode/);
});

test('composition root without DATABASE_URL keeps local development placeholder, zero network', async () => {
  let calls = 0;
  const server = createMainApp({ env: {}, fetchImpl: async () => {
    calls += 1; throw new Error('network must not be called');
  } });
  try {
    assert.equal(server.goat.storage.mode, 'local-development-memory');
    assert.equal(server.goat.storage.label, 'Local development only');
    const r = await server.goat.vendors.database.neonQuery('select 1');
    assert.equal(r.ok, false);
    assert.equal(r.reason, 'database_client_not_injected');
    assert.equal(calls, 0);
  } finally { server.closeAllConnections?.(); server.close(); }
});

test('deploy entry is the composition root', () => {
  // Test-change-reason: referral slice 1a carves deploy/Dockerfile out to
  // the Peter buy and hosting gate. This slice proves the entry command
  // only; the no-local-paths assertion on the Dockerfile belongs to the
  // deploy gate and returns with that carve-out.
  const dockerfile = readFileSync(new URL('../../../deploy/Dockerfile', import.meta.url), 'utf8');
  assert.match(dockerfile, /^CMD \["node", "app\/main\.mjs"\]$/m);
});

test('Neon storage without shared control paths refuses boot', async () => {
  // Incident controls must reach the public process in deployed
  // mode. A Neon snapshot with no explicit shared kill switch and
  // announcements files would let an admin toggle stop nothing, so
  // boot refuses by name instead of starting half wired.
  const { createApp } = await import('../server.mjs');
  assert.throws(() => createApp({
    env: {},
    subscriberStorage: {
      mode: 'neon', label: 'Neon subscriber storage', version: 0,
      state: { localDb: {}, paymentsState: null },
      commit: async ({ expectedVersion }) => ({ version: expectedVersion + 1 }),
    },
  }), /shared_control_paths_required_in_deployed_mode/);
});
