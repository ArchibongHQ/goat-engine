// Slice I offline proof. No network, no real key, no money.
// Neon: the composition root in app/main.mjs injects the Neon client
// into the app when DATABASE_URL is set, so vendors.database reaches
// the vendor instead of the not-injected placeholder.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createMainApp } from '../../main.mjs';

const jsonRes = (body, status = 200) => ({
  ok: status < 300, status,
  json: async () => body, text: async () => JSON.stringify(body),
});

test('composition root injects Neon client when DATABASE_URL is set', async () => {
  const calls = [];
  const env = {
    DATABASE_URL: 'postgres://u:p@ep-example-pooler.c-9.eu-central-1.aws.neon.tech/neondb',
    DATABASE_URL_DIRECT: 'postgres://u:p@ep-example.c-9.eu-central-1.aws.neon.tech/neondb',
  };
  const server = createMainApp({ env, fetchImpl: async (url, opts = {}) => {
    calls.push({ url, opts });
    return jsonRes({ rows: [{ one: 1 }] });
  } });
  try {
    const r = await server.goat.vendors.database.neonQuery('select 1 as one');
    assert.equal(r.ok, true);
    assert.equal(r.mode, 'vendor');
    assert.deepEqual(r.rows, [{ one: 1 }]);
    assert.equal(calls.length, 1);
    assert.equal(calls[0].url,
      'https://ep-example-pooler.c-9.eu-central-1.aws.neon.tech/sql');
    assert.ok(calls[0].opts.headers['Neon-Connection-String'],
      'connection string travels in the header only');
  } finally { server.closeAllConnections?.(); server.close(); }
});

test('composition root without DATABASE_URL keeps placeholder, zero network', async () => {
  let calls = 0;
  const server = createMainApp({ env: {}, fetchImpl: async () => {
    calls += 1; throw new Error('network must not be called');
  } });
  try {
    const r = await server.goat.vendors.database.neonQuery('select 1');
    assert.equal(r.ok, false);
    assert.equal(r.reason, 'database_client_not_injected');
    assert.equal(calls, 0);
  } finally { server.closeAllConnections?.(); server.close(); }
});

test('deploy entry is the composition root', () => {
  const dockerfile = readFileSync(new URL('../../../deploy/Dockerfile', import.meta.url), 'utf8');
  assert.match(dockerfile, /^CMD \["node", "app\/main\.mjs"\]$/m);
});

