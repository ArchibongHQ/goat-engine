// Remaining administrator stores through the snapshot seam.
// Offline proof only. A fake commit stands in for Neon and a labelled
// local development file proves restart reload. No live database, no
// credential and no real Paperclip service is used.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createHmac } from 'node:crypto';
import { createApp, hashLocalPassword } from '../../admin-ui/server.mjs';
import { createAdminAppAsync } from '../../admin-main.mjs';
import { createAgentRepairStore } from '../../admin-ui/agent-repair-state.mjs';
import {
  createIncidentDispatcher, createIncidentQueueStore,
} from '../../admin-ui/incident-auto-caller.mjs';
import { createAutonomousTaskStore } from '../../admin-ui/autonomous-operations.mjs';
import {
  createFakePaperclipClient, createPaperclipMappingStore,
  dispatchRepairViaPaperclip,
} from '../../admin-ui/paperclip-dispatch.mjs';
import {
  createLocalDevelopmentSubscriberStorage,
  snapshotCollections, stateFromCollections, validateCollections,
} from '../src/subscriber-storage.mjs';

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
  return String((digest.readUInt32BE(offset) & 0x7fffffff) % 1000000)
    .padStart(6, '0');
}
const deployedEnv = (extra = {}) => ({
  GOAT_ENV: 'production',
  GOAT_KILL_SWITCH_PATH: join(mkdtempSync(join(tmpdir(), 'goat-controls-')), 'kill.json'),
  GOAT_ANNOUNCEMENTS_PATH: join(mkdtempSync(join(tmpdir(), 'goat-controls-')), 'announcements.json'),
  ADMIN_UI_ACCOUNT_PASSWORD_HASHES: JSON.stringify({
    operator: hashLocalPassword(PASSWORD),
    owner: hashLocalPassword(PASSWORD),
  }),
  ADMIN_UI_ACCOUNT_TOTP_SECRETS: JSON.stringify({
    operator: TOTP_SEED, owner: TOTP_SEED,
  }),
  ...extra,
});

function seededAdminState() {
  return {
    adminAudit: [], adminRecords: null, adminControls: null,
    adminAccess: {
      version: 1, grants: [{
        id: 'grant-seed-1', subject: 'local-operator',
        permission: 'operations:view', grantedBy: 'owner-1',
        reason: 'seeded grant', grantedAt: '2026-12-24T10:00:00.000Z',
        expiresAt: '2027-01-24T10:00:00.000Z',
        recertifyBy: '2027-01-23T10:00:00.000Z', revokedAt: null,
      }],
      deniedAttempts: [], exportRecords: [], restrictions: {},
      notification: { registry: null, alerts: [], receipts: [],
        deadLetters: [], quietQueue: [] },
    },
    adminAgentRepair: { version: 1, seq: 1, queue: [{
      id: 'repair-1', trigger: 'seed', state: 'queued',
      createdAt: '2026-12-24T10:00:00.000Z',
      updatedAt: '2026-12-24T10:00:00.000Z',
    }] },
    adminIncidentQueue: { version: 1, seq: 1, queue: [{
      id: 'incident-1', idempotencyKey: 'seed-key', state: 'queued',
      createdAt: '2026-12-24T10:00:00.000Z',
      updatedAt: '2026-12-24T10:00:00.000Z',
    }] },
    adminAutonomousOps: {
      version: 1, seq: 1,
      tasks: [{ id: 'ops-task-1', fingerprint: 'seed-fingerprint',
        title: 'Seed task' }],
      digests: {}, lastSweep: null,
    },
    adminPaperclipMappings: { version: 1, mappings: [{
      incidentId: 'incident-1', status: 'pending', issueId: null,
      runId: null, attempts: 1, trigger: 'seed', breakClass: 'seed',
      createdAt: '2026-12-24T10:00:00.000Z',
      updatedAt: '2026-12-24T10:00:00.000Z',
      lastError: null, taskStatus: null,
    }] },
  };
}

function fakeStorage(adminState = seededAdminState()) {
  const commits = [];
  return {
    mode: 'neon', label: 'Neon subscriber storage', version: 7,
    state: { localDb: {}, paymentsState: null, adminState },
    commits,
    async commit(payload) {
      if (payload.expectedVersion !== this.version) {
        throw new Error('subscriber_storage_version_conflict');
      }
      commits.push(structuredClone(payload));
      this.version = payload.expectedVersion + 1;
      this.state = structuredClone({
        localDb: payload.localDb,
        paymentsState: payload.paymentsState,
        adminState: payload.adminState,
      });
      return { version: this.version };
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
    headers: { 'content-type': 'application/json',
      ...(token ? { authorization: `Bearer ${token}` } : {}) },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  return { status: response.status, body: await response.json() };
}
async function loginOwner(base, username = 'owner') {
  const first = await call(base, '/api/auth/login', {
    method: 'POST',
    body: { username, password: PASSWORD,
      totp: totp(TOTP_SEED) },
  });
  assert.equal(first.status, 200, JSON.stringify(first.body));
  const token = first.body.token;
  assert.ok(token, JSON.stringify(first.body));
  return token;
}

test('snapshot collections round trip the five remaining stores', () => {
  const adminState = seededAdminState();
  const collections = snapshotCollections({
    localDb: {}, paymentsState: null, adminState,
  });
  for (const name of ['adminAccess', 'adminAgentRepair',
    'adminIncidentQueue', 'adminAutonomousOps', 'adminPaperclipMappings']) {
    assert.equal(collections[name].length, 1, name);
    assert.equal(collections[name][0].ownerId, 'system', name);
  }
  const restored = stateFromCollections(collections);
  assert.deepEqual(restored.adminState.adminAccess, adminState.adminAccess);
  assert.deepEqual(restored.adminState.adminAgentRepair,
    adminState.adminAgentRepair);
  assert.deepEqual(restored.adminState.adminIncidentQueue,
    adminState.adminIncidentQueue);
  assert.deepEqual(restored.adminState.adminAutonomousOps,
    adminState.adminAutonomousOps);
  assert.deepEqual(restored.adminState.adminPaperclipMappings,
    adminState.adminPaperclipMappings);
  // Absent fields in an old snapshot read as empty, never invented.
  const old = stateFromCollections(snapshotCollections({
    localDb: {}, paymentsState: null,
    adminState: { adminAudit: [], adminRecords: null, adminControls: null },
  }));
  assert.equal(old.adminState.adminAccess, null);
  assert.equal(old.adminState.adminPaperclipMappings, null);
});

test('store factories load snapshot state, report change and refuse corrupt state', () => {
  const changes = [];
  const onChange = (name) => (state) => changes.push([name, state]);
  const repair = createAgentRepairStore({
    initialState: seededAdminState().adminAgentRepair,
    onChange: onChange('repair'), snapshotStatus: 'neon',
  });
  assert.equal(repair.status, 'neon');
  assert.equal(repair.queue()[0].id, 'repair-1');
  repair.enqueue({ trigger: 'proof' });
  assert.equal(changes.at(-1)[1].queue.length, 2);
  const repairRestart = createAgentRepairStore({
    initialState: changes.at(-1)[1], onChange: () => {},
    snapshotStatus: 'neon',
  });
  assert.equal(repairRestart.queue().length, 2);

  const incident = createIncidentQueueStore({
    initialState: seededAdminState().adminIncidentQueue,
    onChange: onChange('incident'), snapshotStatus: 'neon',
  });
  assert.equal(incident.status, 'neon');
  assert.equal(incident.queue()[0].idempotencyKey, 'seed-key');
  incident.enqueue({ idempotencyKey: 'proof-key', trigger: 'proof' });
  assert.equal(changes.at(-1)[1].queue.length, 2);
  assert.equal(incident.snapshot().queue.length, 2);

  const autonomous = createAutonomousTaskStore({
    initialState: seededAdminState().adminAutonomousOps,
    onChange: onChange('autonomous'), snapshotStatus: 'neon',
  });
  assert.equal(autonomous.status, 'neon');
  assert.equal(autonomous.tasks()[0].fingerprint, 'seed-fingerprint');
  autonomous.recordSweep({
    tasks: [{ fingerprint: 'proof-fingerprint', title: 'Proof',
      detail: 'Proof detail', evidenceRefs: [] }],
    digest: { date: '2026-12-24', summary: 'proof' },
    state: 'complete', slot: 'morning', date: '2026-12-24',
    schedule: 'daily', generatedAt: '2026-12-24T10:00:00.000Z',
    boardPause: { window: null }, sources: [], qualityNote: 'proof',
    autonomy: {}, ceoSeam: {}, unknownStages: [],
    existingIncidentTasks: 0, proposedTaskCount: 1,
  });
  assert.equal(changes.at(-1)[1].tasks.length, 2);
  assert.equal(autonomous.snapshot().tasks.length, 2);

  const paperclip = createPaperclipMappingStore({
    initialState: seededAdminState().adminPaperclipMappings,
    onChange: onChange('paperclip'), snapshotStatus: 'neon',
  });
  assert.equal(paperclip.corrupt, false);
  assert.equal(paperclip.status, 'neon');
  assert.equal(paperclip.get('incident-1').status, 'pending');
  const claimed = paperclip.claim('incident-2',
    { trigger: 'proof', breakClass: 'proof' });
  assert.equal(claimed.ok, true);
  assert.equal(changes.at(-1)[1].mappings.length, 2);
  assert.equal(paperclip.snapshot().mappings.length, 2);

  // Poisoned snapshot state fails closed and never resets to empty.
  const badRepair = createAgentRepairStore({
    initialState: { version: 1, seq: 'x', queue: [] },
    onChange: () => {}, snapshotStatus: 'neon',
  });
  assert.equal(badRepair.status, 'corrupt');
  assert.throws(() => badRepair.enqueue({ trigger: 'x' }), /corrupt/);
  const badIncident = createIncidentQueueStore({
    initialState: { version: 1, seq: 1, queue: [{ id: 'i-1' }] },
    onChange: () => {}, snapshotStatus: 'neon',
  });
  assert.equal(badIncident.status, 'corrupt');
  assert.throws(() => badIncident.enqueue({ idempotencyKey: 'k' }),
    /corrupt/);
  const badAutonomous = createAutonomousTaskStore({
    initialState: { version: 1, seq: -1, tasks: [], digests: {} },
    onChange: () => {}, snapshotStatus: 'neon',
  });
  assert.equal(badAutonomous.status, 'corrupt');
  const badPaperclip = createPaperclipMappingStore({
    initialState: { version: 1, mappings: [
      { incidentId: 'incident-1', status: 'pending' },
      { incidentId: 'incident-1', status: 'pending' },
    ] },
    onChange: () => {}, snapshotStatus: 'neon',
  });
  assert.equal(badPaperclip.corrupt, true);
  assert.equal(badPaperclip.claim('incident-9', {}).ok, false);
});

test('health names five snapshot stores and zero durable memory stores', async () => {
  const storage = fakeStorage();
  const { server, base } = await boot({
    env: deployedEnv(), adminStorage: storage,
  });
  try {
    const health = await call(base, '/health');
    assert.equal(health.status, 200, JSON.stringify(health.body));
    const names = health.body.storage.snapshotStores
      .map((store) => store.name).sort();
    assert.deepEqual(names, ['access', 'agentRepair',
      'autonomousOperations', 'incidentQueue', 'paperclipMappings']);
    assert.ok(health.body.storage.snapshotStores
      .every((store) => store.status === 'neon'));
    assert.equal(health.body.storage.durableMemoryStoreCount, 0);
    assert.deepEqual(health.body.storage.durableMemoryStores, []);
    assert.deepEqual(
      health.body.storage.remainingLocalOrMemoryStores
        .map((store) => store.name),
      ['administratorSessions']);
    assert.match(
      health.body.storage.remainingLocalOrMemoryStores[0].exception,
      /safe failure/);
    assert.equal(health.body.storage.currentCounts.accessGrants, 1);
    assert.equal(health.body.storage.currentCounts.agentRepairQueue, 1);
    assert.equal(health.body.storage.currentCounts.incidentQueue, 1);
    assert.equal(health.body.storage.currentCounts.autonomousTasks, 1);
    assert.equal(health.body.storage.currentCounts.paperclipMappings, 1);
  } finally { server.close(); }
});

test('corrupt snapshot store fails health closed in Neon mode', async () => {
  const adminState = seededAdminState();
  adminState.adminIncidentQueue = { version: 1, seq: 'poison', queue: [] };
  const storage = fakeStorage(adminState);
  const { server, base } = await boot({
    env: deployedEnv(), adminStorage: storage,
  });
  try {
    const health = await call(base, '/health');
    assert.equal(health.status, 503, JSON.stringify(health.body));
    assert.equal(health.body.storage.healthy, false);
    assert.ok(health.body.storage.snapshotStores.some(
      (store) => store.name === 'incidentQueue'
        && store.status === 'corrupt'));
    // An unrelated sign in commit preserves the poisoned document
    // exactly. It never resets the corrupt queue to empty.
    await loginOwner(base);
    assert.equal(storage.state.adminState.adminIncidentQueue.seq,
      'poison');
    const after = await call(base, '/health');
    assert.equal(after.status, 503, JSON.stringify(after.body));
  } finally { server.close(); }
});

test('access mutation commits through snapshot and survives synthetic restart', async () => {
  const storage = fakeStorage();
  const first = await boot({ env: deployedEnv(), adminStorage: storage });
  try {
    const token = await loginOwner(first.base);
    const assigned = await call(first.base, '/api/access/assignments', {
      method: 'POST', token,
      body: { subject: 'local-operator', permission: 'access:view',
        reason: 'remaining stores restart proof', days: 7 },
    });
    assert.equal(assigned.status, 200, JSON.stringify(assigned.body));
    const committed = storage.commits.at(-1).adminState;
    assert.ok(committed.adminAccess, JSON.stringify(storage.commits.map((c)=>Object.keys(c.adminState))));
    assert.ok(committed.adminAccess.grants.some(
      (grant) => grant.permission === 'access:view'
        && grant.subject === 'local-operator'),
      JSON.stringify(committed.adminAccess.grants));
    assert.equal(committed.adminAgentRepair.queue[0].id, 'repair-1');
    assert.equal(committed.adminIncidentQueue.queue[0].id, 'incident-1');
    assert.equal(committed.adminAutonomousOps.tasks[0].id, 'ops-task-1');
    assert.equal(committed.adminPaperclipMappings.mappings[0].incidentId,
      'incident-1');
    // Session revocation proof for the one memory exception.
    const logoutAll = await call(first.base, '/api/auth/logout', {
      method: 'POST', token, body: { reason: 'revocation proof' },
    });
    assert.equal(logoutAll.status, 200, JSON.stringify(logoutAll.body));
    const after = await call(first.base, '/api/access', { token });
    assert.equal(after.status, 401, JSON.stringify(after.body));
  } finally { first.server.close(); }

  // Restart on the committed snapshot. The grant is still there and
  // the old session token is dead because sessions are memory only.
  const second = await boot({ env: deployedEnv(), adminStorage: storage });
  try {
    // Operator sign in avoids replaying the owner one time code in
    // the same thirty second window across the synthetic restart.
    const token = await loginOwner(second.base, 'operator');
    const access = await call(second.base, '/api/access', { token });
    assert.equal(access.status, 200, JSON.stringify(access.body));
    const text = JSON.stringify(access.body);
    assert.match(text, /access:view/);
    const health = await call(second.base, '/health');
    assert.equal(health.body.storage.durableMemoryStoreCount, 0);
    assert.equal(health.body.storage.currentCounts.accessGrants >= 2, true);
  } finally { second.server.close(); }
});

test('split local paths refuse beside any snapshot mode', async () => {
  for (const name of ['ADMIN_ACCESS_PATH', 'ADMIN_AGENT_REPAIR_PATH',
    'ADMIN_INCIDENT_QUEUE_PATH', 'ADMIN_AUTONOMOUS_OPS_PATH',
    'ADMIN_PAPERCLIP_MAPPINGS_PATH', 'GOAT_ADMIN_STATE_DIR']) {
    assert.throws(() => createApp({
      env: deployedEnv({ [name]: '/tmp/split-store.json' }),
      adminStorage: fakeStorage(),
    }), /admin_storage_local_path_forbidden_with_snapshot/, name);
  }
  const localStorage = fakeStorage();
  localStorage.mode = 'local-development-file';
  localStorage.label = 'Local development file only';
  assert.throws(() => createApp({
    env: { ADMIN_ACCESS_PATH: '/tmp/split-store.json' },
    adminStorage: localStorage,
  }), /admin_storage_local_path_forbidden_with_snapshot/);
  // Production without Neon still refuses outright.
  assert.throws(() => createApp({ env: deployedEnv() }),
    /admin_storage_neon_required_in_deployed_mode/);
});

test('labelled local development file reloads remaining stores after restart', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'lane42-admin-'));
  const path = join(dir, 'snapshot.json');
  const env = {
    GOAT_STORAGE_MODE: 'local-development',
    GOAT_LOCAL_SUBSCRIBER_STORAGE_PATH: path,
    ADMIN_UI_ACCOUNT_PASSWORD_HASHES: JSON.stringify({
      owner: hashLocalPassword(PASSWORD),
    }),
    ADMIN_UI_ACCOUNT_TOTP_SECRETS: JSON.stringify({ owner: TOTP_SEED }),
  };
  try {
    const seedStorage = createLocalDevelopmentSubscriberStorage({ path });
    await seedStorage.commitSnapshot({
      collections: snapshotCollections({
        localDb: {}, paymentsState: null,
        adminState: seededAdminState(),
      }),
      expectedVersion: 0,
    });
    const first = await createAdminAppAsync({ env });
    await new Promise((resolve) => first.listen(0, '127.0.0.1', resolve));
    const base = `http://127.0.0.1:${first.address().port}`;
    const health = await call(base, '/health');
    assert.equal(health.status, 200, JSON.stringify(health.body));
    assert.equal(health.body.storage.mode, 'local-development-file');
    assert.equal(health.body.storage.durableMemoryStoreCount, 0);
    assert.ok(health.body.storage.snapshotStores
      .every((store) => store.status === 'local-development-file'));
    assert.equal(health.body.storage.currentCounts.accessGrants, 1);
    assert.equal(health.body.storage.currentCounts.agentRepairQueue, 1);
    assert.equal(health.body.storage.currentCounts.incidentQueue, 1);
    assert.equal(health.body.storage.currentCounts.autonomousTasks, 1);
    assert.equal(health.body.storage.currentCounts.paperclipMappings, 1);
    await new Promise((resolve) => first.close(resolve));

    const second = await createAdminAppAsync({ env });
    await new Promise((resolve) => second.listen(0, '127.0.0.1', resolve));
    const base2 = `http://127.0.0.1:${second.address().port}`;
    const health2 = await call(base2, '/health');
    assert.equal(health2.status, 200, JSON.stringify(health2.body));
    assert.equal(health2.body.storage.durableMemoryStoreCount, 0);
    assert.equal(health2.body.storage.currentCounts.accessGrants, 1);
    assert.equal(health2.body.storage.currentCounts.paperclipMappings, 1);
    await new Promise((resolve) => second.close(resolve));
  } finally { rmSync(dir, { recursive: true, force: true }); }
});

test('singleton validation refuses poisoned collection shapes', () => {
  const good = snapshotCollections({
    localDb: {}, paymentsState: null, adminState: seededAdminState(),
  });
  assert.equal(validateCollections(good), good);
  const missingEnvelope = structuredClone(good);
  missingEnvelope.adminAccess[0].doc = { grants: [] };
  assert.throws(() => validateCollections(missingEnvelope),
    /adminAccess singleton/);
  const duplicate = structuredClone(good);
  duplicate.adminAccess.push(structuredClone(duplicate.adminAccess[0]));
  assert.throws(() => validateCollections(duplicate),
    /adminAccess singleton holds 2 rows/);
  const wrongId = structuredClone(good);
  wrongId.adminAccess[0].recordId = 'other';
  assert.throws(() => validateCollections(wrongId),
    /adminAccess singleton/);
  const wrongOrdinal = structuredClone(good);
  wrongOrdinal.adminAccess[0].ordinal = 3;
  assert.throws(() => validateCollections(wrongOrdinal),
    /adminAccess singleton/);
  // A bogus Paperclip status is corrupt, never coerced to failed.
  const bogus = createPaperclipMappingStore({
    initialState: { version: 1, mappings: [{
      incidentId: 'incident-1', status: 'bogus', attempts: 1,
      trigger: 'seed', breakClass: 'seed',
    }] },
    onChange: () => {}, snapshotStatus: 'neon',
  });
  assert.equal(bogus.corrupt, true);
  assert.equal(bogus.claim('incident-1', {}).ok, false);
});

test('public commit preserves the five administrator collections', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'lane42-public-'));
  try {
    const storage = createLocalDevelopmentSubscriberStorage({
      path: join(dir, 'snapshot.json'),
    });
    await storage.commitSnapshot({
      collections: snapshotCollections({
        localDb: {}, paymentsState: null,
        adminState: seededAdminState(),
      }),
      expectedVersion: 0,
    });
    // The public composition root commits without administrator
    // state. That commit must not delete administrator collections.
    const publicCollections = snapshotCollections({
      localDb: { users: [{ id: 'usr_1' }] }, paymentsState: null,
    });
    assert.equal('adminAccess' in publicCollections, false);
    await storage.commitSnapshot({
      collections: publicCollections, expectedVersion: 1,
    });
    const reloaded = await storage.loadSnapshot();
    assert.equal(reloaded.state.adminState.adminAccess.grants.length, 1);
    assert.equal(
      reloaded.state.adminState.adminPaperclipMappings.mappings.length, 1);
    // Version conflict refuses and changes nothing.
    await assert.rejects(storage.commitSnapshot({
      collections: publicCollections, expectedVersion: 1,
    }), /version_conflict/);
  } finally { rmSync(dir, { recursive: true, force: true }); }
});

test('corrupt access and Paperclip documents survive unrelated commit', async () => {
  const adminState = seededAdminState();
  adminState.adminAccess = { version: 1, grants: 'poison' };
  adminState.adminPaperclipMappings = { version: 9, mappings: [] };
  adminState.adminAgentRepair = { version: 1, seq: 2, queue: [
    { id: 'repair-1' }, { id: 'repair-1' },
  ] };
  adminState.adminAutonomousOps = { version: 1, seq: 2, tasks: [
    { id: 'ops-task-1', fingerprint: 'same' },
    { id: 'ops-task-2', fingerprint: 'same' },
  ], digests: {}, lastSweep: null };
  const storage = fakeStorage(adminState);
  const { server, base } = await boot({
    env: deployedEnv(), adminStorage: storage,
  });
  try {
    const health = await call(base, '/health');
    assert.equal(health.status, 503, JSON.stringify(health.body));
    for (const name of ['access', 'paperclipMappings', 'agentRepair',
      'autonomousOperations']) {
      assert.ok(health.body.storage.snapshotStores.some(
        (store) => store.name === name && store.status === 'corrupt'),
      name);
    }
    await loginOwner(base);
    assert.deepEqual(storage.state.adminState.adminAccess,
      adminState.adminAccess);
    assert.deepEqual(storage.state.adminState.adminPaperclipMappings,
      adminState.adminPaperclipMappings);
    assert.deepEqual(storage.state.adminState.adminAgentRepair,
      adminState.adminAgentRepair);
    assert.deepEqual(storage.state.adminState.adminAutonomousOps,
      adminState.adminAutonomousOps);
  } finally { server.close(); }
});

test('timer sweep mutation commits with no intervening request', async () => {
  const storage = fakeStorage();
  storage.state.adminState.adminIncidentQueue = {
    version: 1, seq: 0, queue: [],
  };
  const { server } = await boot({
    env: deployedEnv({
      ADMIN_INCIDENT_SWEEP_MS: '50',
      incidentSnapshot: {
        withheld: { open: true, date: '2026-12-24' },
      },
    }),
    adminStorage: storage,
  });
  try {
    // No request is made. The sweep timer raises the incident and
    // the debounced flush must commit it on its own.
    await new Promise((resolve) => setTimeout(resolve, 900));
    assert.ok(storage.commits.length >= 1,
      'timer mutation never committed');
    assert.ok(
      storage.state.adminState.adminIncidentQueue.queue.length >= 1,
      JSON.stringify(storage.state.adminState.adminIncidentQueue));
  } finally { server.close(); }
});

test('Paperclip claim barrier commits before any external call', async () => {
  const event = {
    incidentId: 'incident-barrier-proof',
    trigger: 'dashboard_injected_failure',
    breakClass: 'presentation', action: 'fix_joining_plumbing',
    target: 'report-card', stage: 'report',
    affectedFixtureCount: 1, gateResult: 'failed',
  };
  // Failing barrier: client never called, dispatch refused.
  const failingClient = createFakePaperclipClient();
  const refused = await dispatchRepairViaPaperclip(event, {
    client: failingClient,
    mappingStore: createPaperclipMappingStore({
      initialState: null, onChange: () => {}, snapshotStatus: 'neon',
    }),
    driverConfig: { presentation: 'paperclip' },
    claimBarrier: async () => {
      throw new Error('subscriber_storage_version_conflict');
    },
  });
  assert.equal(refused.ok, false);
  assert.equal(refused.stage, 'claim_commit_failed');
  assert.equal(failingClient.calls.length, 0);
  // Pending barrier: client waits until the claim commit lands.
  const client = createFakePaperclipClient();
  let releaseBarrier;
  const barrier = new Promise((resolve) => {
    releaseBarrier = resolve;
  });
  const pending = dispatchRepairViaPaperclip(event, {
    client,
    mappingStore: createPaperclipMappingStore({
      initialState: null, onChange: () => {}, snapshotStatus: 'neon',
    }),
    driverConfig: { presentation: 'paperclip' },
    claimBarrier: () => barrier,
  });
  await new Promise((resolve) => setTimeout(resolve, 50));
  assert.equal(client.calls.length, 0);
  releaseBarrier();
  const dispatched = await pending;
  assert.equal(dispatched.ok, true, JSON.stringify(dispatched));
  assert.equal(client.calls.length, 1);
});

test('poisoned restrictions and rolled back sequences read corrupt', async () => {
  const adminState = seededAdminState();
  adminState.adminAccess.restrictions = {
    export: { name: 'export', enabled: 'false',
      expiresAt: 'not-a-date', roles: ['owner'] },
  };
  adminState.adminAgentRepair = { version: 1, seq: 0,
    queue: [{ id: 'repair-1', state: 'queued' }] };
  adminState.adminIncidentQueue = { version: 1, seq: 0,
    queue: [{ id: 'incident-1', idempotencyKey: 'k-1',
      state: 'queued' }] };
  adminState.adminAutonomousOps = { version: 1, seq: 0,
    tasks: [{ id: 'ops-task-1', fingerprint: 'f-1' }],
    digests: {}, lastSweep: null };
  const storage = fakeStorage(adminState);
  const { server, base } = await boot({
    env: deployedEnv(), adminStorage: storage,
  });
  try {
    const health = await call(base, '/health');
    assert.equal(health.status, 503, JSON.stringify(health.body));
    for (const name of ['access', 'agentRepair', 'incidentQueue',
      'autonomousOperations']) {
      assert.ok(health.body.storage.snapshotStores.some(
        (store) => store.name === name && store.status === 'corrupt'),
      name);
    }
    await loginOwner(base);
    assert.deepEqual(storage.state.adminState.adminAccess.restrictions,
      adminState.adminAccess.restrictions);
    assert.equal(storage.state.adminState.adminIncidentQueue.seq, 0);
  } finally { server.close(); }
});

test('corrupt controls and records survive unrelated commit', async () => {
  const adminState = seededAdminState();
  adminState.adminControls = { version: 1, killSwitches: 'poison' };
  adminState.adminRecords = { version: 1, seq: 'poison' };
  const storage = fakeStorage(adminState);
  const { server, base } = await boot({
    env: deployedEnv(), adminStorage: storage,
  });
  try {
    const health = await call(base, '/health');
    assert.equal(health.status, 503, JSON.stringify(health.body));
    await loginOwner(base);
    assert.deepEqual(storage.state.adminState.adminControls,
      adminState.adminControls);
    assert.deepEqual(storage.state.adminState.adminRecords,
      adminState.adminRecords);
    const after = await call(base, '/health');
    assert.equal(after.status, 503, JSON.stringify(after.body));
  } finally { server.close(); }
});

test('incident claim barrier commits before Herdr and refuses on failure', async () => {
  const herdrCalls = [];
  const herdrClient = {
    createWorkspace: async () => { herdrCalls.push('workspace');
      return { ok: true, result: { workspace: { workspace_id: 'w1' },
        root_pane: { pane_id: 'w1:p1' } } }; },
    splitPane: async () => { herdrCalls.push('split');
      return { ok: true, result: { pane: { pane_id: 'w1:p2' } } }; },
    startAgent: async () => { herdrCalls.push('start');
      return { ok: true, result: {} }; },
    promptAgent: async () => { herdrCalls.push('prompt');
      return { ok: true, result: {} }; },
  };
  const snapshot = { withheld: { open: true, date: '2026-12-24',
    causes: ['VERIFIER_LOG_INVALID'], ref: 'withheld.json' } };
  let releaseBarrier;
  const gate = new Promise((resolve) => { releaseBarrier = resolve; });
  const dispatcher = createIncidentDispatcher({
    store: createIncidentQueueStore({
      initialState: null, onChange: () => {}, snapshotStatus: 'neon',
    }),
    herdrClient, claimBarrier: () => gate,
  });
  const pending = dispatcher.sweep(snapshot);
  await new Promise((resolve) => setTimeout(resolve, 50));
  assert.deepEqual(herdrCalls, []);
  releaseBarrier();
  const result = await pending;
  assert.equal(result.raised[0].item.state, 'dispatched');
  assert.ok(herdrCalls.includes('start'));

  const failing = createIncidentDispatcher({
    store: createIncidentQueueStore({
      initialState: null, onChange: () => {}, snapshotStatus: 'neon',
    }),
    herdrClient,
    claimBarrier: async () => {
      throw new Error('subscriber_storage_version_conflict');
    },
  });
  const before = herdrCalls.length;
  const refused = await failing.sweep(snapshot);
  assert.equal(herdrCalls.length, before);
  assert.equal(refused.raised[0].item.state, 'queued');
  assert.equal(refused.raised[0].item.seamState,
    'claim_commit_failed');
});

test('boot recovery commits with no request and repair reads unknown', async () => {
  const adminState = seededAdminState();
  adminState.adminIncidentQueue = { version: 1, seq: 1, queue: [{
    id: 'incident-1', idempotencyKey: 'boot-key',
    state: 'acknowledged', trigger: 'seed', target: 'seed',
    lease: { id: 'lease-1', holder: 'standalone-herdr',
      acknowledgedAt: '2026-12-24T10:00:00.000Z' },
    createdAt: '2026-12-24T10:00:00.000Z',
    updatedAt: '2026-12-24T10:00:00.000Z',
  }] };
  adminState.adminAgentRepair = { version: 1, seq: 1, queue: [{
    id: 'repair-1', state: 'dispatching_herdr', trigger: 'seed',
    createdAt: '2026-12-24T10:00:00.000Z',
    updatedAt: '2026-12-24T10:00:00.000Z',
  }] };
  const storage = fakeStorage(adminState);
  const { server } = await boot({
    env: deployedEnv({ ADMIN_INCIDENT_SWEEP_MS: '60000' }),
    adminStorage: storage,
  });
  try {
    await new Promise((resolve) => setTimeout(resolve, 900));
    assert.ok(storage.commits.length >= 1,
      'boot recovery never committed');
    assert.equal(
      storage.state.adminState.adminIncidentQueue.queue[0].state,
      'unknown');
    assert.equal(
      storage.state.adminState.adminAgentRepair.queue[0].state,
      'unknown');
  } finally { server.close(); }
});

test('notification poison and sequence overflow read corrupt', async () => {
  const adminState = seededAdminState();
  adminState.adminAccess.notification = {
    registry: { slack: { channel: 'slack', state: 'wired',
      destinationVerified: false, credentialRef: 'plain-value',
      consent: null, destinationLabel: null } },
    alerts: [
      { id: 'alert-1', severity: 'board_blocking' },
      { id: 'alert-1', severity: 'board_blocking' },
    ],
    receipts: [], deadLetters: [],
    quietQueue: [{ alertId: 'alert-1', releaseAt: 'not-a-date' }],
  };
  const storage = fakeStorage(adminState);
  const { server, base } = await boot({
    env: deployedEnv(), adminStorage: storage,
  });
  try {
    const health = await call(base, '/health');
    assert.equal(health.status, 503, JSON.stringify(health.body));
    assert.ok(health.body.storage.snapshotStores.some(
      (store) => store.name === 'access'
        && store.status === 'corrupt'));
    await loginOwner(base);
    assert.equal(
      storage.state.adminState.adminAccess.notification.alerts.length,
      2);
  } finally { server.close(); }

  const overflow = Number.MAX_SAFE_INTEGER;
  assert.equal(createAgentRepairStore({
    initialState: { version: 1, seq: overflow, queue: [] },
    onChange: () => {}, snapshotStatus: 'neon',
  }).status, 'corrupt');
  assert.equal(createIncidentQueueStore({
    initialState: { version: 1, seq: overflow, queue: [] },
    onChange: () => {}, snapshotStatus: 'neon',
  }).status, 'corrupt');
  assert.equal(createAutonomousTaskStore({
    initialState: { version: 1, seq: overflow, tasks: [],
      digests: {}, lastSweep: null },
    onChange: () => {}, snapshotStatus: 'neon',
  }).status, 'corrupt');
});

test('boot queued incident dispatches through the wired flush', async () => {
  const adminState = seededAdminState();
  adminState.adminIncidentQueue = { version: 1, seq: 1, queue: [{
    id: 'incident-1', idempotencyKey: 'boot-queued-key',
    state: 'queued', trigger: 'withheld_board',
    target: 'board-2026-12-24', task: 'Fix the named gate.',
    touches: [], action: 'fix_joining_plumbing',
    severity: 'board_blocking', breakClass: 'presentation',
    attempts: 0, lease: null, nextRetryAt: null,
    createdAt: '2026-12-24T10:00:00.000Z',
    updatedAt: '2026-12-24T10:00:00.000Z',
  }] };
  const herdrCalls = [];
  const herdrClient = {
    createWorkspace: async () => { herdrCalls.push('workspace');
      return { ok: true, result: { workspace: { workspace_id: 'w1' },
        root_pane: { pane_id: 'w1:p1' } } }; },
    splitPane: async () => { herdrCalls.push('split');
      return { ok: true, result: { pane: { pane_id: 'w1:p2' } } }; },
    startAgent: async () => { herdrCalls.push('start');
      return { ok: true, result: {} }; },
    promptAgent: async () => { herdrCalls.push('prompt');
      return { ok: true, result: {} }; },
  };
  const storage = fakeStorage(adminState);
  const { server } = await boot({
    env: deployedEnv({ ADMIN_INCIDENT_SWEEP_MS: '60000', herdrClient }),
    adminStorage: storage,
  });
  try {
    await new Promise((resolve) => setTimeout(resolve, 900));
    const item = storage.state.adminState.adminIncidentQueue.queue[0];
    assert.equal(item.state, 'dispatched', JSON.stringify(item));
    assert.notEqual(item.seamState, 'claim_commit_failed');
    assert.ok(item.lease.acknowledgedAt, JSON.stringify(item));
    assert.ok(herdrCalls.includes('start'), herdrCalls.join(','));
  } finally { server.close(); }
});

test('boot recovery corrects state with no sweep timer configured', async () => {
  const adminState = seededAdminState();
  adminState.adminIncidentQueue = { version: 1, seq: 2, queue: [
    { id: 'incident-1', idempotencyKey: 'boot-ack-key',
      state: 'acknowledged', trigger: 'seed', target: 'seed',
      lease: { id: 'lease-1', holder: 'standalone-herdr',
        acknowledgedAt: '2026-12-24T10:00:00.000Z' },
      createdAt: '2026-12-24T10:00:00.000Z',
      updatedAt: '2026-12-24T10:00:00.000Z' },
    { id: 'incident-2', idempotencyKey: 'boot-next-key',
      state: 'queued', trigger: 'seed', target: 'seed',
      lease: null, nextRetryAt: null,
      createdAt: '2026-12-24T10:00:00.000Z',
      updatedAt: '2026-12-24T10:00:00.000Z' },
  ] };
  const storage = fakeStorage(adminState);
  const { server } = await boot({
    env: deployedEnv(), adminStorage: storage,
  });
  try {
    await new Promise((resolve) => setTimeout(resolve, 900));
    const queue = storage.state.adminState.adminIncidentQueue.queue;
    assert.equal(queue[0].state, 'unknown', JSON.stringify(queue));
    assert.equal(queue[1].state, 'queued', JSON.stringify(queue));
  } finally { server.close(); }
});

test('dispatched unacknowledged incident reads unknown, never twice', async () => {
  const herdrCalls = [];
  const herdrClient = {
    createWorkspace: async () => { herdrCalls.push('workspace');
      return { ok: true, result: { workspace: { workspace_id: 'w1' },
        root_pane: { pane_id: 'w1:p1' } } }; },
    splitPane: async () => { herdrCalls.push('split');
      return { ok: true, result: { pane: { pane_id: 'w1:p2' } } }; },
    startAgent: async () => { herdrCalls.push('start');
      return { ok: true, result: {} }; },
    promptAgent: async () => { herdrCalls.push('prompt');
      return { ok: true, result: {} }; },
  };
  const dispatcher = createIncidentDispatcher({
    store: createIncidentQueueStore({
      initialState: { version: 1, seq: 2, queue: [
        { id: 'incident-1', idempotencyKey: 'crash-key',
          state: 'dispatched', trigger: 'gate_failure',
          target: 'checklist', task: 'Fix the gate.', touches: [],
          severity: 'degraded_quality', breakClass: 'gate',
          attempts: 0,
          lease: { id: 'lease-old', holder: 'standalone-herdr',
            acquiredAt: '2026-12-24T10:00:00.000Z',
            acknowledgedAt: null } },
        { id: 'incident-2', idempotencyKey: 'next-key',
          state: 'queued', trigger: 'withheld_board',
          target: 'board-2026-12-24', task: 'Fix the next gate.',
          touches: [], action: 'fix_joining_plumbing',
          severity: 'board_blocking', breakClass: 'presentation',
          attempts: 0, lease: null, nextRetryAt: null },
      ] },
      onChange: () => {}, snapshotStatus: 'neon',
    }),
    herdrClient,
  });
  const recovered = await dispatcher.recover();
  const queue = dispatcher.queue();
  assert.equal(queue[0].state, 'unknown');
  assert.deepEqual(recovered.unknown, ['incident-1']);
  // Only the next queued incident dispatched. The crashed one did
  // not run a second time, and unknown did not block new work.
  assert.equal(queue[1].state, 'dispatched');
  assert.equal(herdrCalls.filter((name) => name === 'workspace').length, 1);
});

test('poisoned registry, alert, quiet queue and grant dates corrupt', async () => {
  const variants = [
    (state) => { state.adminAccess.notification.registry = {
      slack: { channel: 'slack', state: 'registered',
        tool: 'notify_anything', scope: 'notify:slack:send',
        consent: 'owner', destinationVerified: true,
        destinationLabel: 'alerts', credentialRef: 'vault:slack' } }; },
    (state) => { state.adminAccess.notification.registry = {
      slack: { channel: 'slack', state: 'registered',
        tool: 'notify_slack', scope: 'admin:all',
        consent: 'owner', destinationVerified: true,
        destinationLabel: 'alerts', credentialRef: 'vault:slack' } }; },
    (state) => { state.adminAccess.notification.registry = {
      slack: { channel: 'slack', state: 'wired',
        tool: 'notify_slack', scope: 'notify:slack:send',
        consent: { forged: true }, destinationVerified: true,
        destinationLabel: 'alerts', credentialRef: 'vault:slack' } }; },
    (state) => { state.adminAccess.notification.alerts = [
      { id: 'alert-1e+21', severity: 'board_blocking' }]; },
    (state) => {
      state.adminAccess.notification.alerts = [
        { id: 'alert-1', severity: 'degraded_quality' }];
      state.adminAccess.notification.quietQueue = [
        { alertId: 'alert-1',
          releaseAt: '2026-12-25T05:00:00.000Z' },
        { alertId: 'alert-1',
          releaseAt: '2026-12-25T05:00:00.000Z' }];
    },
    (state) => {
      state.adminAccess.grants[0].recertifyBy = 'not-a-date';
    },
    (state) => { delete state.adminAccess.grants[0].expiresAt; },
    (state) => { delete state.adminAccess.grants[0].recertifyBy; },
  ];
  for (const mutate of variants) {
    const adminState = seededAdminState();
    mutate(adminState);
    const storage = fakeStorage(adminState);
    const { server, base } = await boot({
      env: deployedEnv(), adminStorage: storage,
    });
    try {
      const health = await call(base, '/health');
      assert.equal(health.status, 503, JSON.stringify(health.body));
      assert.ok(health.body.storage.snapshotStores.some(
        (store) => store.name === 'access'
          && store.status === 'corrupt'), JSON.stringify(health.body));
    } finally { server.close(); }
  }
});

test('sequence headroom survives one mutation and refuses the next', () => {
  const bound = Number.MAX_SAFE_INTEGER - 2;
  const repair = createAgentRepairStore({
    initialState: { version: 1, seq: bound, queue: [] },
    onChange: () => {}, snapshotStatus: 'neon',
  });
  assert.equal(repair.enqueue({ trigger: 'proof' }).id,
    `repair-${bound + 1}`);
  assert.equal(createAgentRepairStore({
    initialState: repair.snapshot(), onChange: () => {},
    snapshotStatus: 'neon',
  }).status, 'neon');
  assert.throws(() => repair.enqueue({ trigger: 'proof' }),
    /sequence exhausted/);

  const incident = createIncidentQueueStore({
    initialState: { version: 1, seq: bound, queue: [] },
    onChange: () => {}, snapshotStatus: 'neon',
  });
  assert.equal(incident.enqueue({ idempotencyKey: 'bound-key' })
    .item.id, `incident-${bound + 1}`);
  assert.equal(createIncidentQueueStore({
    initialState: incident.snapshot(), onChange: () => {},
    snapshotStatus: 'neon',
  }).status, 'neon');
  assert.throws(
    () => incident.enqueue({ idempotencyKey: 'bound-key-2' }),
    /sequence exhausted/);

  const sweep = (fingerprint) => ({
    tasks: [{ fingerprint, title: 'Proof', detail: 'Proof detail',
      evidenceRefs: [] }],
    digest: { date: '2026-12-24', summary: 'proof' },
    state: 'complete', slot: 'morning', date: '2026-12-24',
    schedule: 'daily', generatedAt: '2026-12-24T10:00:00.000Z',
    boardPause: { window: null }, sources: [], qualityNote: 'proof',
    autonomy: {}, ceoSeam: {}, unknownStages: [],
    existingIncidentTasks: 0, proposedTaskCount: 1,
  });
  const autonomous = createAutonomousTaskStore({
    initialState: { version: 1, seq: bound, tasks: [], digests: {},
      lastSweep: null },
    onChange: () => {}, snapshotStatus: 'neon',
  });
  autonomous.recordSweep(sweep('bound-fingerprint'));
  assert.equal(autonomous.tasks()[0].id, `ops-task-${bound + 1}`);
  assert.equal(createAutonomousTaskStore({
    initialState: autonomous.snapshot(), onChange: () => {},
    snapshotStatus: 'neon',
  }).status, 'neon');
  assert.throws(() => autonomous.recordSweep(sweep('bound-next')),
    /sequence exhausted/);

  const mapping = (attempts, status = 'failed') => ({
    version: 1, mappings: [{ incidentId: 'incident-bound',
      status, issueId: null, runId: null, attempts,
      trigger: 'seed', breakClass: 'seed',
      createdAt: '2026-12-24T10:00:00.000Z',
      updatedAt: '2026-12-24T10:00:00.000Z',
      lastError: null, taskStatus: null }],
  });
  const paperclip = createPaperclipMappingStore({
    initialState: mapping(bound), onChange: () => {},
    snapshotStatus: 'neon',
  });
  const claimed = paperclip.claim('incident-bound',
    { trigger: 'seed', breakClass: 'seed' });
  assert.equal(claimed.ok, true);
  assert.equal(claimed.mapping.attempts, bound + 1);
  assert.equal(createPaperclipMappingStore({
    initialState: paperclip.snapshot(), onChange: () => {},
    snapshotStatus: 'neon',
  }).corrupt, false);
  const exhausted = createPaperclipMappingStore({
    initialState: mapping(bound + 1), onChange: () => {},
    snapshotStatus: 'neon',
  });
  assert.equal(exhausted.claim('incident-bound',
    { trigger: 'seed', breakClass: 'seed' }).error,
  'paperclip_mapping_attempts_exhausted');
  assert.equal(createPaperclipMappingStore({
    initialState: mapping(Number.MAX_SAFE_INTEGER),
    onChange: () => {}, snapshotStatus: 'neon',
  }).corrupt, true);
});

test('deterministic handler runs only after the running claim commits', async () => {
  const seededRepair = () => {
    const adminState = seededAdminState();
    adminState.adminAgentRepair = { version: 1, seq: 1, queue: [{
      id: 'repair-1', trigger: 'health_port_failure',
      severity: 'board_blocking', breakClass: 'deterministic',
      action: 'restart', target: 'admin', state: 'queued',
      attempts: 0,
      createdAt: '2026-12-24T10:00:00.000Z',
      updatedAt: '2026-12-24T10:00:00.000Z',
    }] };
    adminState.adminIncidentQueue = { version: 1, seq: 0, queue: [] };
    return adminState;
  };
  const runExecute = async (storage, username, handler) => {
    const { server, base } = await boot({
      env: deployedEnv({
        deterministicRepairHandlers: { restart: handler },
      }),
      adminStorage: storage,
    });
    try {
      const token = await loginOwner(base, username);
      const stepped = await call(base, '/api/auth/step-up', {
        method: 'POST', token,
        body: { password: PASSWORD, totp: totp(TOTP_SEED) },
      });
      assert.equal(stepped.status, 200, JSON.stringify(stepped.body));
      return await call(base, '/api/agents/auto-repair/execute', {
        method: 'POST', token,
        body: { queueId: 'repair-1', action: 'restart',
          reason: 'deterministic claim proof' },
      });
    } finally { server.close(); }
  };

  const storage = fakeStorage(seededRepair());
  let stateAtHandler = null;
  const executed = await runExecute(storage, 'owner', async () => {
    stateAtHandler = storage.state.adminState
      .adminAgentRepair.queue[0].state;
    return { ok: true };
  });
  assert.equal(executed.status, 200, JSON.stringify(executed.body));
  assert.equal(stateAtHandler, 'running',
    'handler ran before the running claim committed');
  assert.equal(executed.body.queueItem.state, 'done');

  const failingStorage = fakeStorage(seededRepair());
  let handlerRan = false;
  const originalCommit = failingStorage.commit.bind(failingStorage);
  let failCommits = false;
  failingStorage.commit = async (payload) => {
    if (failCommits) {
      throw new Error('subscriber_storage_version_conflict');
    }
    return originalCommit(payload);
  };
  const refused = await (async () => {
    const { server, base } = await boot({
      env: deployedEnv({
        deterministicRepairHandlers: {
          restart: async () => { handlerRan = true; return { ok: true }; },
        },
      }),
      adminStorage: failingStorage,
    });
    try {
      const token = await loginOwner(base, 'operator');
      const stepped = await call(base, '/api/auth/step-up', {
        method: 'POST', token,
        body: { password: PASSWORD, totp: totp(TOTP_SEED) },
      });
      assert.equal(stepped.status, 200, JSON.stringify(stepped.body));
      failCommits = true;
      return await call(base, '/api/agents/auto-repair/execute', {
        method: 'POST', token,
        body: { queueId: 'repair-1', action: 'restart',
          reason: 'deterministic claim failure proof' },
      });
    } finally { server.close(); }
  })();
  assert.equal(refused.status, 503, JSON.stringify(refused.body));
  // The response end storage gate may rename the refusal to its
  // own storage error. Either name is a refusal before the
  // handler, which is the safety property under test.
  assert.ok(['repair_claim_commit_failed',
    'admin_storage_unavailable'].includes(refused.body.error),
  JSON.stringify(refused.body));
  assert.equal(handlerRan, false);
});

test('Herdr dispatch holds the serial queue against the next items', async () => {
  const adminState = seededAdminState();
  const item = (id, action, target) => ({
    id, trigger: action === 'restart'
      ? 'health_port_failure' : 'gate_failure',
    severity: 'board_blocking',
    breakClass: action === 'restart'
      ? 'deterministic' : 'joining_plumbing_code',
    action, target, state: 'queued', attempts: 0,
    createdAt: '2026-12-24T10:00:00.000Z',
    updatedAt: '2026-12-24T10:00:00.000Z',
  });
  adminState.adminAgentRepair = { version: 1, seq: 3, queue: [
    item('repair-1', 'fix_joining_plumbing', 'report-card'),
    item('repair-2', 'restart', 'admin'),
    item('repair-3', 'fix_joining_plumbing', 'other-card'),
  ] };
  adminState.adminIncidentQueue = { version: 1, seq: 0, queue: [] };
  let releaseWorkspace;
  const workspaceGate = new Promise((resolve) => {
    releaseWorkspace = resolve;
  });
  const herdrCalls = [];
  const herdrClient = {
    createWorkspace: async () => { herdrCalls.push('workspace');
      await workspaceGate;
      return { ok: true, result: { workspace: { workspace_id: 'w1' },
        root_pane: { pane_id: 'w1:p1' } } }; },
    splitPane: async () => { herdrCalls.push('split');
      return { ok: true, result: { pane: { pane_id: 'w1:p2' } } }; },
    startAgent: async () => { herdrCalls.push('start');
      return { ok: true, result: {} }; },
    promptAgent: async () => { herdrCalls.push('prompt');
      return { ok: true, result: {} }; },
  };
  const storage = fakeStorage(adminState);
  const { server, base } = await boot({
    env: deployedEnv({ herdrClient }), adminStorage: storage,
  });
  try {
    const token = await loginOwner(base);
    const stepped = await call(base, '/api/auth/step-up', {
      method: 'POST', token,
      body: { password: PASSWORD, totp: totp(TOTP_SEED) },
    });
    assert.equal(stepped.status, 200, JSON.stringify(stepped.body));
    const execute = (queueId, action) => call(
      base, '/api/agents/auto-repair/execute', {
        method: 'POST', token,
        body: { queueId, action, reason: 'serial queue proof' },
      });
    const first = execute('repair-1', 'fix_joining_plumbing');
    for (let attempt = 0; attempt < 100
      && !herdrCalls.includes('workspace'); attempt += 1) {
      await new Promise((resolve) => setTimeout(resolve, 50));
    }
    assert.ok(herdrCalls.includes('workspace'),
      'first Herdr dispatch never started');
    // The head is dispatching, not queued. Neither the
    // deterministic next item nor another Herdr item may start
    // beside the starting worker.
    const second = await execute('repair-2', 'restart');
    assert.equal(second.status, 409, JSON.stringify(second.body));
    assert.equal(second.body.error, 'repair_already_running');
    const third = await execute('repair-3', 'fix_joining_plumbing');
    assert.equal(third.status, 409, JSON.stringify(third.body));
    assert.equal(third.body.error, 'repair_already_running');
    releaseWorkspace();
    const firstResult = await first;
    assert.equal(firstResult.status, 202,
      JSON.stringify(firstResult.body));
    assert.equal(firstResult.body.queueItem.state, 'dispatched_herdr');
  } finally {
    releaseWorkspace();
    server.close();
  }
});

test('escalations at the bound never cross into corrupt state', async () => {
  const { createNotificationRouter } = await import(
    '../../admin-ui/notification-rbac.mjs');
  const bound = Number.MAX_SAFE_INTEGER - 1;
  const router = createNotificationRouter({
    now: () => Date.parse('2026-12-24T12:00:00Z'),
    initialState: {
      alerts: [{ id: 'alert-1', severity: 'degraded_quality',
        source: 'proof', title: 'Degraded quality alert',
        at: '2026-12-24T10:00:00.000Z',
        createdMs: Date.parse('2026-12-24T10:00:00Z'),
        occurrences: 1, escalations: bound, acknowledgedAt: null,
        ackDeadlineAt: '2026-12-24T11:00:00.000Z',
        section: null, soundUsers: [] }],
      receipts: [], deadLetters: [], quietQueue: [],
    },
  });
  const result = await router.escalateOverdue();
  // No channel is wired in this fixture, so the escalation
  // attempt dead-letters. The bound assertion below is the point:
  // the counter never crosses into corrupt state.
  assert.deepEqual(result.deadLettered, ['alert-1']);
  assert.equal(router.state().alerts[0].escalations, bound);
});
