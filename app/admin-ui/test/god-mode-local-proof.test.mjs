// God Mode local synthetic end to end proof, lane 50, based on the
// lane 42 remaining stores head. One joined journey over the real
// administrator server with a fake snapshot commit standing in for
// Neon and a fake Paperclip client, named fake everywhere. No live
// Neon, no real Paperclip, no credential, no purchase and no deploy
// is used or claimed. The clock is injected and advanced by hand so
// one time codes, step up and sweeps are deterministic at any real
// date the suite runs.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createHmac } from 'node:crypto';
import { mkdtempSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createApp, hashLocalPassword } from '../server.mjs';
import { createFakePaperclipClient } from '../paperclip-dispatch.mjs';

const PASSWORD = 'local-admin-placeholder';
const TOTP_SEED = 'JBSWY3DPEHPK3PXP'; // standard fake test vector
// 07:30 Nigerian time on 24 December 2026, after board delivery.
const BASE_MS = Date.parse('2026-12-24T06:30:00.000Z');

function totp(secret, at) {
  const alphabet = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567';
  let bits = '';
  for (const ch of secret.replace(/=+$/, '').toUpperCase()) {
    bits += alphabet.indexOf(ch).toString(2).padStart(5, '0');
  }
  const key = Buffer.from(bits.match(/.{8}/g)
    .map((b) => parseInt(b, 2)));
  const counter = Buffer.alloc(8);
  counter.writeBigUInt64BE(BigInt(Math.floor(at / 30000)));
  const digest = createHmac('sha1', key).update(counter).digest();
  const offset = digest[digest.length - 1] & 15;
  return String((digest.readUInt32BE(offset) & 0x7fffffff) % 1000000)
    .padStart(6, '0');
}

// Fake snapshot storage. The mode label is neon because staging
// refuses anything else, but the commit is an in memory fake and
// proves only the seam contract, never a live database.
function fakeSnapshotStorage(adminState = null) {
  return {
    mode: 'neon', label: 'Fake snapshot storage, not live Neon',
    version: 3, commits: [],
    state: {
      localDb: {}, paymentsState: null,
      adminState: adminState || {
        adminAudit: [], adminRecords: null, adminControls: null,
        adminAccess: null, adminAgentRepair: null,
        adminIncidentQueue: null, adminAutonomousOps: null,
        adminPaperclipMappings: null,
      },
    },
    async commit(payload) {
      if (payload.expectedVersion !== this.version) {
        throw new Error('subscriber_storage_version_conflict');
      }
      this.commits.push(structuredClone(payload));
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

function deployedEnv(extra = {}) {
  return {
    GOAT_ENV: 'staging',
    GOAT_KILL_SWITCH_PATH: join(mkdtempSync(join(tmpdir(), 'goat-controls-')), 'kill.json'),
    GOAT_ANNOUNCEMENTS_PATH: join(mkdtempSync(join(tmpdir(), 'goat-controls-')), 'announcements.json'),
    GOAT_DAILY_RUNS_DIR: '/tmp/goat-admin-empty-board-history-for-tests',
    ADMIN_UI_ACCOUNT_PASSWORD_HASHES: JSON.stringify({
      owner: hashLocalPassword(PASSWORD),
      operator: hashLocalPassword(PASSWORD),
    }),
    ADMIN_UI_ACCOUNT_TOTP_SECRETS: JSON.stringify({
      owner: TOTP_SEED, operator: TOTP_SEED,
    }),
    ...extra,
  };
}

async function boot({ storage, env, clock }) {
  const server = createApp({
    env, adminStorage: storage, now: () => new Date(clock.ms),
  });
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  const base = `http://127.0.0.1:${server.address().port}`;
  const call = async (path, { method = 'GET', token, body } = {}) => {
    const response = await fetch(base + path, {
      method,
      headers: { 'content-type': 'application/json',
        ...(token ? { authorization: `Bearer ${token}` } : {}) },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    return { status: response.status,
      body: await response.json().catch(() => ({})) };
  };
  // Sign in, then advance the injected clock past one one time code
  // window so step up uses a fresh code and never replays the
  // sign in code.
  const loginStepped = async (username) => {
    const login = await call('/api/auth/login', {
      method: 'POST',
      body: { username, password: PASSWORD,
        totp: totp(TOTP_SEED, clock.ms) },
    });
    assert.equal(login.status, 200, JSON.stringify(login.body));
    clock.ms += 31000;
    const stepped = await call('/api/auth/step-up', {
      method: 'POST', token: login.body.token,
      body: { password: PASSWORD, totp: totp(TOTP_SEED, clock.ms) },
    });
    assert.equal(stepped.status, 200, JSON.stringify(stepped.body));
    return login.body.token;
  };
  return { server, base, call, loginStepped,
    close: () => new Promise((resolve) => server.close(resolve)) };
}

function autonomousInput(clockMs) {
  return {
    now: clockMs, load1m: 1.2,
    operations: {
      runs: [{
        date: '2026-12-23', runId: '2026-12-23',
        withheld: { open: true, causes: ['slip_build_empty_majority'],
          source: 'withheld_2026-12-23.json' },
        stages: [
          { name: 'acquisition', state: 'passed', detail: {} },
          { name: 'identity_matching', state: 'failed',
            detail: { deadSources: ['weather-source'] } },
          { name: 'delivery', state: 'failed',
            detail: { receipts: 1, failures: 2 } },
          { name: 'booking', state: 'unknown', detail: {} },
        ],
      }],
      internal: { tokenPass: { state: 'not_purchased' },
        accuracyTrend: [] },
      external: { vendorHealth: [
        { name: 'mail-vendor', state: 'failed', errors: 9,
          threshold: 3, ref: 'vendor-health' },
      ] },
    },
    supportCases: [],
  };
}

test('God Mode synthetic journey: login, five stores, fake Paperclip, incident, repair, autonomous, restart, logout revocation', async () => {
  const clock = { ms: BASE_MS };
  const storage = fakeSnapshotStorage();
  const fakePaperclip = createFakePaperclipClient();
  const env = deployedEnv({
    paperclipClient: fakePaperclip,
    paperclipDriverConfig: { presentation: 'paperclip' },
    incidentSnapshot: {
      withheld: { open: true, date: '2026-12-24' },
    },
    autonomousSweepInput: autonomousInput(BASE_MS),
  });
  const first = await boot({ storage, env, clock });
  let ownerToken;
  let countsBeforeRestart;
  try {
    // Health before any work: five snapshot stores named, zero
    // durable memory stores, sessions the one named exception,
    // and every current count honestly zero.
    const health0 = await first.call('/health');
    assert.equal(health0.status, 200, JSON.stringify(health0.body));
    assert.deepEqual(
      health0.body.storage.snapshotStores.map((s) => s.name).sort(),
      ['access', 'agentRepair', 'autonomousOperations',
        'incidentQueue', 'paperclipMappings']);
    // The health label must carry the fake label. If the server
    // stopped honouring the injected label, health would fall back
    // to claiming Neon subscriber storage and this proof must fail
    // instead of silently lending that claim support.
    assert.equal(health0.body.storage.label,
      'Fake snapshot storage, not live Neon');
    assert.equal(health0.body.storage.durableMemoryStoreCount, 0);
    assert.deepEqual(
      health0.body.storage.remainingLocalOrMemoryStores
        .map((s) => s.name),
      ['administratorSessions']);
    for (const key of ['accessGrants', 'agentRepairQueue',
      'incidentQueue', 'autonomousTasks', 'paperclipMappings']) {
      assert.equal(health0.body.storage.currentCounts[key], 0, key);
    }
    // Unauthenticated work is refused before sign in.
    assert.equal((await first.call('/api/access')).status, 401);

    ownerToken = await first.loginStepped('owner');

    // Access store: one grant through the real route.
    const grant = await first.call('/api/access/assignments', {
      method: 'POST', token: ownerToken,
      body: { subject: 'local-operator', permission: 'operations:view',
        days: 7, reason: 'lane50 synthetic journey grant' },
    });
    assert.equal(grant.status, 200, JSON.stringify(grant.body));

    // Agent repair store: detect one synthetic health failure.
    const detected = await first.call('/api/agents/auto-repair/detect', {
      method: 'POST', token: ownerToken,
      body: { reason: 'lane50 synthetic repair detect',
        signals: { healthFailure: true } },
    });
    assert.equal(detected.status, 201, JSON.stringify(detected.body));
    assert.ok(detected.body.queue.length >= 1);

    // Incident queue store: sweep one synthetic withheld board.
    const swept = await first.call('/api/operations/incident-sweep', {
      method: 'POST', token: ownerToken,
      body: { reason: 'lane50 synthetic incident sweep' },
    });
    assert.equal(swept.status, 200, JSON.stringify(swept.body));
    assert.ok(swept.body.raised.length >= 1,
      JSON.stringify(swept.body));
    const queueView = await first.call('/api/operations/incident-queue',
      { token: ownerToken });
    assert.equal(queueView.status, 200, JSON.stringify(queueView.body));
    assert.ok(queueView.body.queue.length >= 1);

    // Autonomous operations store: one synthetic morning sweep,
    // deduplicated on the second run.
    const auto = await first.call('/api/operations/autonomous-sweep', {
      method: 'POST', token: ownerToken,
      body: { reason: 'lane50 synthetic autonomous sweep' },
    });
    assert.equal(auto.status, 200, JSON.stringify(auto.body));
    assert.ok(auto.body.created > 0, JSON.stringify(auto.body));
    const autoAgain = await first.call(
      '/api/operations/autonomous-sweep', {
        method: 'POST', token: ownerToken,
        body: { reason: 'lane50 synthetic autonomous sweep again' },
      });
    assert.equal(autoAgain.body.created, 0);
    assert.equal(autoAgain.body.duplicates, auto.body.created);

    // Paperclip mapping store through the fake client, named fake.
    // The mapping records the fake issue identifier only. This is
    // not a real Paperclip connection and proves no real dispatch.
    const dispatched = await first.call('/api/agents/dispatch-paperclip', {
      method: 'POST', token: ownerToken,
      body: {
        incidentId: 'incident-lane50-synthetic',
        trigger: 'dashboard_injected_failure',
        breakClass: 'presentation', action: 'fix_joining_plumbing',
        target: 'report-card', stage: 'report',
        affectedFixtureCount: 1, gateResult: 'failed',
        reason: 'lane50 fake Paperclip mapping proof',
      },
    });
    assert.equal(dispatched.status, 200, JSON.stringify(dispatched.body));
    assert.equal(dispatched.body.mapping.issueId, 'fake-issue-1');
    assert.equal(fakePaperclip.calls
      .filter((c) => c.method === 'createIssue').length, 1);

    // Health counts now name the work in every one of the five
    // stores, and the committed snapshot carries all five.
    const health1 = await first.call('/health');
    assert.equal(health1.status, 200, JSON.stringify(health1.body));
    const counts = health1.body.storage.currentCounts;
    assert.ok(counts.accessGrants >= 1, JSON.stringify(counts));
    assert.ok(counts.agentRepairQueue >= 1, JSON.stringify(counts));
    assert.ok(counts.incidentQueue >= 1, JSON.stringify(counts));
    assert.ok(counts.autonomousTasks >= 1, JSON.stringify(counts));
    assert.equal(counts.paperclipMappings, 1);
    countsBeforeRestart = {
      accessGrants: counts.accessGrants,
      agentRepairQueue: counts.agentRepairQueue,
      incidentQueue: counts.incidentQueue,
      autonomousTasks: counts.autonomousTasks,
      paperclipMappings: counts.paperclipMappings,
    };
    const committed = storage.state.adminState;
    assert.ok(committed.adminAccess.grants.some(
      (g) => g.subject === 'local-operator'
        && g.permission === 'operations:view'),
    JSON.stringify(committed.adminAccess.grants));
    assert.ok(committed.adminAgentRepair.queue.length >= 1);
    assert.ok(committed.adminIncidentQueue.queue.length >= 1);
    assert.ok(committed.adminAutonomousOps.tasks.length >= 1);
    assert.equal(committed.adminPaperclipMappings.mappings[0].issueId,
      'fake-issue-1');
    assert.ok(storage.commits.length >= 1);
  } finally { await first.close(); }

  // Synthetic restart on the committed fake snapshot. All five
  // stores reload, health counts survive, and the pre restart
  // session token is dead because sessions are the one memory
  // exception and restart ending a session is a safe failure.
  clock.ms += 31000;
  const second = await boot({ storage, env, clock });
  try {
    assert.equal(
      (await second.call('/api/access', { token: ownerToken })).status,
      401);
    const health2 = await second.call('/health');
    assert.equal(health2.status, 200, JSON.stringify(health2.body));
    const counts2 = health2.body.storage.currentCounts;
    // Exact equality, not at least one, so a reload that dropped
    // most rows in any of the five stores fails this proof.
    assert.deepEqual({
      accessGrants: counts2.accessGrants,
      agentRepairQueue: counts2.agentRepairQueue,
      incidentQueue: counts2.incidentQueue,
      autonomousTasks: counts2.autonomousTasks,
      paperclipMappings: counts2.paperclipMappings,
    }, countsBeforeRestart);
    assert.equal(health2.body.storage.label,
      'Fake snapshot storage, not live Neon');
    assert.equal(health2.body.storage.durableMemoryStoreCount, 0);

    // Fresh sign in works after restart, then logout revokes the
    // session at once and the revoked token is refused.
    const token2 = await second.loginStepped('owner');
    assert.equal(
      (await second.call('/api/access', { token: token2 })).status, 200);
    const logout = await second.call('/api/auth/logout', {
      method: 'POST', token: token2,
      body: { reason: 'lane50 logout revocation proof' },
    });
    assert.equal(logout.status, 200, JSON.stringify(logout.body));
    assert.equal(
      (await second.call('/api/access', { token: token2 })).status, 401);
  } finally { await second.close(); }
});

test('corrupt snapshot store fails closed and is never reset to empty', async () => {
  const clock = { ms: BASE_MS };
  const adminState = {
    adminAudit: [], adminRecords: null, adminControls: null,
    adminAccess: null, adminAgentRepair: null,
    adminIncidentQueue: { version: 1, seq: 'poison', queue: [] },
    adminAutonomousOps: null, adminPaperclipMappings: null,
  };
  const storage = fakeSnapshotStorage(adminState);
  const app = await boot({ storage, env: deployedEnv(), clock });
  try {
    const health = await app.call('/health');
    assert.equal(health.status, 503, JSON.stringify(health.body));
    assert.equal(health.body.storage.healthy, false);
    assert.ok(health.body.storage.snapshotStores.some(
      (s) => s.name === 'incidentQueue' && s.status === 'corrupt'));
    // An unrelated sign in commit preserves the poisoned document
    // exactly instead of resetting the corrupt queue to empty.
    await app.loginStepped('owner');
    assert.equal(storage.state.adminState.adminIncidentQueue.seq,
      'poison');
    const after = await app.call('/health');
    assert.equal(after.status, 503, JSON.stringify(after.body));
  } finally { await app.close(); }
});

test('staging and production refuse memory and local file administrator storage', () => {
  for (const slot of ['staging', 'production']) {
    // No snapshot storage at all refuses in deployed mode.
    assert.throws(
      () => createApp({ env: deployedEnv({ GOAT_ENV: slot }) }),
      /admin_storage_neon_required_in_deployed_mode/, slot);
    // Memory storage refuses in deployed mode.
    const memory = fakeSnapshotStorage();
    memory.mode = 'local-development-memory';
    assert.throws(
      () => createApp({
        env: deployedEnv({ GOAT_ENV: slot }), adminStorage: memory,
      }),
      /admin_storage_neon_required_in_deployed_mode/, slot);
    // The labelled local development file also refuses deployed.
    const file = fakeSnapshotStorage();
    file.mode = 'local-development-file';
    assert.throws(
      () => createApp({
        env: deployedEnv({ GOAT_ENV: slot }), adminStorage: file,
      }),
      /admin_storage_neon_required_in_deployed_mode/, slot);
  }
});
