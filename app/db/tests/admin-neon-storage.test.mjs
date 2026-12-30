// Administrator Neon storage seam, offline proof only. A fake commit
// function stands in for Neon. No live database and no credential is used.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createHmac } from 'node:crypto';
import { mkdtempSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createApp, hashLocalPassword } from '../../admin-ui/server.mjs';
import { createMemoryAuditStore } from '../../admin-ui/audit-store.mjs';
import { createAdminApp, createAdminAppAsync } from '../../admin-main.mjs';
import { snapshotCollections } from '../src/subscriber-storage.mjs';

const PASSWORD = 'local-admin-placeholder';
const TOTP_SEED = 'JBSWY3DPEHPK3PXP';
function totp(secret, at = Date.now()) {
  const alphabet = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567';
  let bits = '';
  for (const ch of secret.replace(/=+$/, '').toUpperCase()) {
    bits += alphabet.indexOf(ch).toString(2).padStart(5, '0');
  }
  const key = Buffer.from(bits.match(/.{8}/g).map((b) => parseInt(b, 2)));
  const counter = Buffer.alloc(8);
  counter.writeBigUInt64BE(BigInt(Math.floor(at / 30000)));
  const digest = createHmac('sha1', key).update(counter).digest();
  const offset = digest[digest.length - 1] & 15;
  return String((digest.readUInt32BE(offset) & 0x7fffffff) % 1000000).padStart(6, '0');
}
const deployedEnv = (extra = {}) => ({
  GOAT_ENV: 'staging',
  GOAT_KILL_SWITCH_PATH: join(mkdtempSync(join(tmpdir(), 'goat-controls-')), 'kill.json'),
  GOAT_ANNOUNCEMENTS_PATH: join(mkdtempSync(join(tmpdir(), 'goat-controls-')), 'announcements.json'),
  ADMIN_UI_ACCOUNT_PASSWORD_HASHES: JSON.stringify({
    operator: hashLocalPassword(PASSWORD),
    owner: hashLocalPassword(PASSWORD),
  }),
  ADMIN_UI_ACCOUNT_TOTP_SECRETS: JSON.stringify({
    operator: TOTP_SEED,
    owner: TOTP_SEED,
  }),
  ...extra,
});

function auditEntries() {
  const store = createMemoryAuditStore();
  store.append({
    at: '2026-12-24T16:00:00.000Z', actor: 'owner-1', role: 'owner',
    action: 'cutover.seed', target: 'admin', reason: 'seed audit chain', detail: {},
  });
  return store.entries();
}

function snapshotState() {
  return {
    localDb: {
      users: [{ id: 'usr_1', email: 'one@example.com', displayName: 'One', createdAt: 1 }],
      checkouts: [],
      entitlements: [],
      founding: [],
      trials: [],
      supportThreads: [{
        id: 'thread-1', reference: 'SUP-ONE', userId: 'usr_1', tag: 'account',
        summary: 'Need help', status: 'pending_support', queueStatus: null,
        messages: [{ from: 'user', text: 'Need help', at: '2026-12-24T16:00:00.000Z' }],
        createdAt: '2026-12-24T16:00:00.000Z', updatedAt: '2026-12-24T16:00:00.000Z',
      }],
      codeHubEntries: [{
        id: 'code-1', code: 'ABC123', bookmaker: 'Example', category: 'goals',
        submitterId: 'usr_1', status: 'visible', moderation: 'pending',
        createdAt: '2026-12-24T16:00:00.000Z', reports: [], moderationHistory: [],
      }],
      challengeEntries: [{
        id: 'challenge-1', userId: 'usr_1', category: 'goals', totalOdds: 3,
        moderation: 'pending', status: 'open', submittedAt: '2026-12-24T16:00:00.000Z',
        legs: [], moderationHistory: [],
      }],
    },
    paymentsState: {
      version: 1,
      checkouts: [['pay-1', {
        reference: 'pay-1', userId: 'usr_1', tier: 'jjc', amountMinor: 1000,
        currency: 'NGN', status: 'paid', createdAtMs: 1, paidAtMs: 2,
      }]],
      entitlements: [], seenEvents: [], mismatches: [], auditLog: [], usage: [],
      confirmCards: [], creditedBoards: [], disputes: [],
    },
    adminState: {
      adminAudit: auditEntries(),
      adminRecords: null,
      adminControls: null,
    },
  };
}

function fakeStorage({ mode = 'neon', failCommit = false, failAfterFirst = false, commitGateAfterFirst = null } = {}) {
  const commits = [];
  return {
    mode,
    label: mode === 'neon' ? 'Neon subscriber storage' : 'Local development memory only',
    version: 7,
    state: snapshotState(),
    commits,
    async commit(payload) {
      commits.push(structuredClone(payload));
      if (commitGateAfterFirst && commits.length > 1) await commitGateAfterFirst;
      if (failCommit || (failAfterFirst && commits.length > 1)) throw new Error('subscriber_storage_version_conflict');
      return { version: payload.expectedVersion + 1 };
    },
  };
}

async function boot(options) {
  const server = createApp(options);
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  return { server, base: `http://127.0.0.1:${server.address().port}` };
}

async function call(base, path, { method = 'GET', token, body } = {}) {
  const response = await fetch(base + path, {
    method,
    headers: {
      'content-type': 'application/json',
      ...(token ? { authorization: `Bearer ${token}` } : {}),
    },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  return { status: response.status, body: await response.json().catch(() => ({})) };
}

async function login(base, username = 'operator', stepUp = false) {
  const result = await call(base, '/api/auth/login', {
    method: 'POST', body: { username, password: PASSWORD, totp: totp(TOTP_SEED) },
  });
  assert.equal(result.status, 200, JSON.stringify(result.body));
  if (stepUp) {
    const stepped = await call(base, '/api/auth/step-up', {
      method: 'POST', token: result.body.token, body: { password: PASSWORD, totp: totp(TOTP_SEED) },
    });
    assert.equal(stepped.status, 200, JSON.stringify(stepped.body));
  }
  return result.body.token;
}

test('staging and production refuse administrator local or memory storage', () => {
  for (const env of [
    { GOAT_ENV: 'staging', ADMIN_UI_LOCAL_PASSWORD: PASSWORD },
    { NODE_ENV: 'production', ADMIN_UI_LOCAL_PASSWORD: PASSWORD },
  ]) {
    assert.throws(() => createApp({ env }), /admin_storage_neon_required/);
  }
  assert.throws(() => createApp({
    env: { GOAT_ENV: 'staging', ADMIN_UI_LOCAL_PASSWORD: PASSWORD },
    adminStorage: fakeStorage({ mode: 'local-development-memory' }),
  }), /admin_storage_neon_required/);
});

test('Neon administrator storage refuses split local truth paths', () => {
  for (const name of [
    'GOAT_LOCAL_DB', 'GOAT_PAYMENTS_STORE_PATH', 'ADMIN_AUDIT_LOG_PATH',
    'ADMIN_CONTROLS_PATH', 'ADMIN_RECORDS_PATH', 'GOAT_ADMIN_STATE_DIR',
    'ADMIN_ACCESS_PATH', 'ADMIN_AGENT_REPAIR_PATH',
    'ADMIN_INCIDENT_QUEUE_PATH', 'ADMIN_AUTONOMOUS_OPS_PATH',
    'ADMIN_PAPERCLIP_MAPPINGS_PATH', 'ADMIN_UI_LOCAL_PASSWORD_HASH_FILE',
  ]) {
    assert.throws(() => createApp({
      env: deployedEnv({ [name]: '/tmp/split.json' }),
      adminStorage: fakeStorage(),
    }), /admin_storage_local_path_forbidden/, name);
  }
});

test('health names Neon mode, cutover counts and the single writer limit', async () => {
  const storage = fakeStorage();
  const { server, base } = await boot({
    env: deployedEnv(),
    adminStorage: storage,
  });
  try {
    const health = await call(base, '/health');
    assert.equal(health.status, 200, JSON.stringify(health.body));
    assert.equal(health.body.ok, true);
    assert.equal(health.body.storage.mode, 'neon');
    assert.equal(health.body.storage.label, 'Neon subscriber storage');
    assert.equal(health.body.storage.version, 7);
    assert.equal(health.body.storage.singleWriter, true);
    assert.match(health.body.storage.limit, /one active writer/i);
    assert.deepEqual(health.body.storage.cutoverCounts, {
      adminAudit: 1,
      supportThreads: 1,
      challengeEntries: 1,
      codeHubEntries: 1,
      users: 1,
      paymentsCheckouts: 1,
      paymentsEntitlements: 0,
      accessGrants: 0,
      agentRepairQueue: 0,
      incidentQueue: 0,
      autonomousTasks: 0,
      paperclipMappings: 0,
    });
    assert.deepEqual(health.body.storage.currentCounts, health.body.storage.cutoverCounts);
    assert.ok(health.body.storage.snapshotStores
      .some((store) => store.name === 'access'
        && store.status === 'neon'));
    assert.equal(health.body.storage.durableMemoryStoreCount, 0);
    assert.deepEqual(
      health.body.storage.remainingLocalOrMemoryStores
        .map((store) => store.name),
      ['administratorSessions']);
    assert.equal(health.body.auditStore.store, 'neon');
    assert.equal(health.body.auditStore.durable, true);
    assert.equal(health.body.counts.supportPending, 1);
    assert.equal(health.body.counts.challengePending, 1);
    assert.equal(health.body.counts.codeHubPending, 1);
    assert.equal(health.body.counts.users, 1);
    assert.equal(health.body.counts.payments, 1);
  } finally { server.close(); }
});

test('named joins read from the snapshot and moderation commits audit plus join together', async () => {
  const storage = fakeStorage();
  const { server, base } = await boot({
    env: deployedEnv(),
    adminStorage: storage,
  });
  try {
    const operator = await login(base);
    const support = await call(base, '/api/support', { token: operator });
    assert.equal(support.status, 200, JSON.stringify(support.body));
    assert.equal(support.body.joined, true);
    assert.equal(support.body.queue[0].reference, 'SUP-ONE');

    const challenge = await call(base, '/api/challenge', { token: operator });
    assert.equal(challenge.status, 200, JSON.stringify(challenge.body));
    assert.ok(JSON.stringify(challenge.body).includes('challenge-1'));

    const codeHub = await call(base, '/api/code-hub', { token: operator });
    assert.equal(codeHub.status, 200, JSON.stringify(codeHub.body));
    assert.ok(JSON.stringify(codeHub.body).includes('code-1'));

    const before = storage.commits.length;
    const moderated = await call(base, '/api/code-hub/moderation/code-1', {
      method: 'POST', token: operator,
      body: { decision: 'approve', reason: 'checked the shared code' },
    });
    assert.equal(moderated.status, 200, JSON.stringify(moderated.body));
    assert.ok(storage.commits.length > before);
    const last = storage.commits.at(-1);
    assert.equal(last.expectedVersion, 7 + storage.commits.length - 1);
    assert.equal(last.localDb.codeHubEntries[0].moderation, 'approved');
    assert.equal(last.localDb.supportThreads[0].reference, 'SUP-ONE');
    assert.equal(last.localDb.challengeEntries[0].id, 'challenge-1');
    assert.equal(last.paymentsState.checkouts[0][0], 'pay-1');
    assert.ok(last.adminState.adminAudit.some((entry) => entry.action === 'code_hub.moderation'));
    assert.ok(last.adminState.adminRecords);
    assert.ok(last.adminState.adminControls);
    const healthAfter = await call(base, '/health');
    assert.equal(healthAfter.status, 200, JSON.stringify(healthAfter.body));
    assert.equal(healthAfter.body.storage.cutoverCounts.adminAudit, 1);
    assert.ok(healthAfter.body.storage.currentCounts.adminAudit > 1);
    assert.equal(
      healthAfter.body.storage.cutoverCounts.supportThreads,
      healthAfter.body.storage.currentCounts.supportThreads,
    );
  } finally { server.close(); }
});

test('commit failure returns storage unavailable and health fails closed after poisoning', async () => {
  const storage = fakeStorage({ failCommit: true });
  const { server, base } = await boot({
    env: deployedEnv(),
    adminStorage: storage,
  });
  try {
    const loginResult = await call(base, '/api/auth/login', {
      method: 'POST', body: { username: 'operator', password: PASSWORD, totp: totp(TOTP_SEED) },
    });
    assert.equal(loginResult.status, 503);
    assert.equal(loginResult.body.error, 'admin_storage_unavailable');
    const health = await call(base, '/health');
    assert.equal(health.status, 503);
    assert.equal(health.body.ok, false);
    assert.equal(health.body.storage.healthy, false);
  } finally { server.close(); }
});

test('local development storage is explicit in health and never called Neon', async () => {
  const storage = fakeStorage({ mode: 'local-development-memory' });
  const { server, base } = await boot({
    env: { GOAT_ENV: 'development', ADMIN_UI_LOCAL_PASSWORD: PASSWORD },
    adminStorage: storage,
  });
  try {
    const health = await call(base, '/health');
    assert.equal(health.status, 200, JSON.stringify(health.body));
    assert.equal(health.body.storage.mode, 'local-development-memory');
    assert.equal(health.body.storage.label, 'Local development memory only');
    assert.equal(health.body.auditStore.store, 'local-development-memory');
    assert.equal(health.body.auditStore.durable, false);
  } finally { server.close(); }
});

test('administrator composition root refuses synchronous Neon boot and loads local development explicitly', async () => {
  assert.throws(() => createAdminApp({
    env: { GOAT_STORAGE_MODE: 'neon', GOAT_ENV: 'staging' },
  }), /admin_storage_async_required/);
  const server = await createAdminAppAsync({
    env: {
      GOAT_STORAGE_MODE: 'local-development',
      GOAT_ENV: 'development',
      ADMIN_UI_LOCAL_PASSWORD: PASSWORD,
    },
  });
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  try {
    const health = await call(`http://127.0.0.1:${server.address().port}`, '/health');
    assert.equal(health.status, 200, JSON.stringify(health.body));
    assert.equal(health.body.storage.mode, 'local-development-memory');
    assert.equal(health.body.storage.label, 'Local development memory only');
    assert.equal(health.body.storage.durableMemoryStoreCount, 5);
  } finally { server.close(); }
});


test('remaining corrupt store fails health closed in Neon mode', async () => {
  // An injected mapping store beside snapshot storage refuses at
  // boot, because it would bypass and overwrite stored mappings.
  assert.throws(() => createApp({
    env: deployedEnv({
      paperclipMappingStore: { corrupt: true, list: () => [],
        snapshot: () => ({ version: 1, mappings: [] }) },
    }),
    adminStorage: fakeStorage(),
  }), /admin_storage_paperclip_store_conflict/);
  const storage = fakeStorage();
  storage.state.adminState.adminPaperclipMappings = {
    version: 1, mappings: [{ incidentId: 'incident-1',
      status: 'bogus', attempts: 1, trigger: 'seed',
      breakClass: 'seed' }],
  };
  const { server, base } = await boot({
    env: deployedEnv(),
    adminStorage: storage,
  });
  try {
    const health = await call(base, '/health');
    assert.equal(health.status, 503, JSON.stringify(health.body));
    assert.equal(health.body.ok, false);
    assert.equal(health.body.storage.healthy, false);
    assert.ok(health.body.storage.snapshotStores.some(
      (store) => store.name === 'paperclipMappings' && store.status === 'corrupt',
    ));
    assert.ok(health.body.storage.remainingLocalOrMemoryStores.some(
      (store) => store.name === 'administratorSessions' && /safe failure/.test(store.exception),
    ));
  } finally { server.close(); }
});

test('heartbeat byte waits while another administrator commit is in flight', async () => {
  let releaseCommit;
  const gate = new Promise((resolve) => { releaseCommit = resolve; });
  const storage = fakeStorage({ commitGateAfterFirst: gate });
  const { server, base } = await boot({
    env: deployedEnv(),
    adminStorage: storage,
  });
  try {
    const operator = await login(base);
    const moderation = call(base, '/api/code-hub/moderation/code-1', {
      method: 'POST',
      token: operator,
      body: { decision: 'approve', reason: 'deferred commit proof' },
    });
    await new Promise((resolve) => setTimeout(resolve, 50));
    const controller = new AbortController();
    let heartbeatSettled = false;
    const heartbeat = fetch(`${base}/api/heartbeat`, {
      headers: { authorization: `Bearer ${operator}` },
      signal: controller.signal,
    }).then((response) => {
      heartbeatSettled = true;
      return response;
    });
    await new Promise((resolve) => setTimeout(resolve, 100));
    assert.equal(heartbeatSettled, false);
    releaseCommit();
    const moderated = await moderation;
    assert.equal(moderated.status, 200, JSON.stringify(moderated.body));
    const heartbeatResponse = await heartbeat;
    assert.equal(heartbeatResponse.status, 200);
    assert.match(heartbeatResponse.headers.get('content-type') || '', /text\/event-stream/);
    controller.abort();
    await heartbeatResponse.body?.cancel().catch(() => {});
  } finally {
    releaseCommit();
    server.close();
  }
});

test('administrator composition root loads and commits through a fake Neon client offline', async () => {
  const state = snapshotState();
  const collections = snapshotCollections(state);
  const records = Object.entries(collections).flatMap(([collection, rows]) => rows.map((row) => ({
    collection,
    record_id: row.recordId,
    owner_id: row.ownerId,
    ordinal: row.ordinal,
    doc: row.doc,
  })));
  const batches = [];
  let version = 7;
  const databaseClient = {
    async neonRlsQuery({ userId, role, statements }) {
      assert.equal(userId, '33333333-3333-4333-8333-333333333333');
      assert.equal(role, 'service');
      batches.push(structuredClone(statements));
      const prefix = [{ rows: [] }, { rows: [] }, { rows: [] }, { rows: [] }];
      if (statements.length === 1) {
        return { ok: true, results: [...prefix, { rows: [{ version, records }] }] };
      }
      version += 1;
      return {
        ok: true,
        results: [...prefix, ...statements.map((statement, index) => ({
          rows: index === 1 ? [{ version }] : [],
        }))],
      };
    },
  };
  const server = await createAdminAppAsync({
    env: deployedEnv({
      GOAT_STORAGE_MODE: 'neon',
      DATABASE_URL: 'postgresql://example.invalid/goat',
      GOAT_DB_SERVICE_USER_ID: '33333333-3333-4333-8333-333333333333',
    }),
    databaseClient,
  });
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  const base = `http://127.0.0.1:${server.address().port}`;
  try {
    const health = await call(base, '/health');
    assert.equal(health.status, 200, JSON.stringify(health.body));
    assert.equal(health.body.storage.mode, 'neon');
    assert.equal(health.body.storage.version, 7);
    assert.equal(health.body.storage.cutoverCounts.adminAudit, 1);
    assert.equal(health.body.storage.cutoverCounts.supportThreads, 1);
    const operator = await login(base);
    const moderated = await call(base, '/api/code-hub/moderation/code-1', {
      method: 'POST',
      token: operator,
      body: { decision: 'approve', reason: 'fake Neon composition proof' },
    });
    assert.equal(moderated.status, 200, JSON.stringify(moderated.body));
    const commitBatches = batches.filter((batch) => batch.length === 4);
    assert.ok(commitBatches.length >= 2);
    const last = commitBatches.at(-1);
    assert.equal(last[1].params[0], version - 1);
    const inserted = JSON.parse(last[3].params[0]);
    const insertedCollections = new Set(inserted.map((row) => row.collection));
    for (const name of [
      'adminAudit', 'adminRecords', 'adminControls', 'supportThreads',
      'challengeEntries', 'codeHubEntries', 'users', 'paymentsCheckouts',
    ]) {
      assert.ok(insertedCollections.has(name), name);
    }
    const auditDocs = inserted
      .filter((row) => row.collection === 'adminAudit')
      .map((row) => row.doc);
    assert.ok(auditDocs.some((entry) => entry.action === 'code_hub.moderation'));
  } finally { server.close(); }
});


test('health waits for a pending commit and fails closed when it fails', async () => {
  let releaseCommit;
  const gate = new Promise((resolve) => { releaseCommit = resolve; });
  const storage = fakeStorage({ commitGateAfterFirst: gate, failAfterFirst: true });
  const { server, base } = await boot({ env: deployedEnv(), adminStorage: storage });
  try {
    const operator = await login(base);
    const moderation = call(base, '/api/code-hub/moderation/code-1', {
      method: 'POST', token: operator,
      body: { decision: 'approve', reason: 'pending health proof' },
    });
    await new Promise((resolve) => setTimeout(resolve, 50));
    const healthPromise = call(base, '/health');
    await new Promise((resolve) => setTimeout(resolve, 50));
    releaseCommit();
    const [moderated, health] = await Promise.all([moderation, healthPromise]);
    assert.equal(moderated.status, 503, JSON.stringify(moderated.body));
    assert.equal(health.status, 503, JSON.stringify(health.body));
    assert.equal(health.body.ok, false);
    assert.equal(health.body.storage.healthy, false);
  } finally { releaseCommit(); server.close(); }
});


test('Neon storage alone triggers protected credential rules without a deployed flag', async () => {
  const neonEnv = (extra = {}) => {
    const env = deployedEnv(extra);
    delete env.GOAT_ENV;
    return env;
  };
  for (const name of [
    'GOAT_ADMIN_STATE_DIR', 'ADMIN_ACCESS_PATH',
    'ADMIN_UI_LOCAL_PASSWORD_HASH_FILE',
  ]) {
    assert.throws(() => createApp({
      env: neonEnv({ [name]: '/tmp/split.json' }),
      adminStorage: fakeStorage(),
    }), /admin_storage_local_path_forbidden/, name);
  }
  assert.throws(() => createApp({
    env: neonEnv({ ADMIN_UI_LOCAL_PASSWORD: PASSWORD }),
    adminStorage: fakeStorage(),
  }), /shared placeholder password/);
  // Shared control paths are required before credential checks:
  // an incident toggle that reaches nobody must never boot.
  assert.throws(() => createApp({
    env: {},
    adminStorage: fakeStorage(),
  }), /shared_control_paths_required_in_deployed_mode/);
  const env = neonEnv();
  delete env.ADMIN_UI_ACCOUNT_TOTP_SECRETS;
  const { server, base } = await boot({ env, adminStorage: fakeStorage() });
  try {
    const result = await call(base, '/api/auth/login', {
      method: 'POST',
      body: { username: 'owner', password: PASSWORD },
    });
    assert.notEqual(result.status, 200, JSON.stringify(result.body));
    const health = await call(base, '/health');
    assert.equal(health.status, 200, JSON.stringify(health.body));
    assert.equal(health.body.storage.mode, 'neon');
  } finally { server.close(); }
});
