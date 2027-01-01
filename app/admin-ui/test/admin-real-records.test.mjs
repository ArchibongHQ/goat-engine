// EH admin screens on real local records, 19 Dec 2026 WAT.
// Spec: DV-ADMIN-SCREENS-2026-12-19.md. Five screens join the
// shared local store (GOAT_LOCAL_DB) with allowlist projections.
// Seeded rehearsal rows stay labelled and uncounted. A corrupt
// store fails closed per screen. Mutations on real ids refuse.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { createApp } from '../server.mjs';
import { createLocalDb } from '../../public-app/local-services.mjs';

const PASSWORD = 'local-admin-placeholder';
const NOW = new Date('2026-12-19T12:00:00.000Z'); // 13:00 WAT
const tmpRoot = process.env.TMPDIR || join(process.cwd(), '.tmp-test');
import { mkdirSync } from 'node:fs';
mkdirSync(tmpRoot, { recursive: true });

async function start({ seed = {}, env = {} } = {}) {
  const server = createApp({
    seed, now: () => new Date(NOW),
    env: { ADMIN_UI_LOCAL_PASSWORD: PASSWORD, ...env },
  });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  const base = `http://127.0.0.1:${server.address().port}`;
  const call = async (path, { method = 'GET', token, body } = {}) => {
    const res = await fetch(base + path, {
      method,
      headers: { 'content-type': 'application/json',
        ...(token ? { authorization: `Bearer ${token}` } : {}) },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    const text = await res.text();
    let parsed = {};
    try { parsed = JSON.parse(text); } catch { /* keep raw */ }
    return { status: res.status, body: parsed, text };
  };
  const token = async (role, stepUp = false) => {
    const r = await call('/api/auth/login', { method: 'POST', body: { username: role, password: PASSWORD } });
    assert.equal(r.status, 200, JSON.stringify(r.body));
    if (stepUp) {
      const s = await call('/api/auth/step-up', { method: 'POST', token: r.body.token, body: { password: PASSWORD } });
      assert.equal(s.status, 200);
    }
    return r.body.token;
  };
  return { server, call, token, close: () => server.close() };
}

function storeFile(data) {
  const dir = mkdtempSync(join(tmpRoot, 'admin-real-'));
  const path = join(dir, 'local-db.json');
  writeFileSync(path, JSON.stringify(data, null, 2));
  return path;
}

const REAL_USER = {
  id: 'usr_real1', email: 'ada@example.com', displayName: 'Ada',
  password: { salt: 'CANARY_SALT_VALUE', hash: 'CANARY_PASSWORD_HASH' },
  telegramId: 'CANARY_TELEGRAM_ID', clerkId: 'user_CANARYCLERK1234',
  paused: false, excluded: false, legalVersion: '2026-12-draft',
  legalAcceptedAt: '2026-12-18T10:00:00.000Z',
  createdAt: '2026-12-18T09:00:00.000Z',
  exclusionHash: 'CANARY_EXCLUSION_HASH',
};
const REAL_ENT = {
  userId: 'usr_real1', tier: 'odogwu', reference: 'local_paystack_refpaid1',
  provider: 'paystack', grantedAt: NOW.getTime() - 86400e3,
  expiresAt: NOW.getTime() + 6 * 86400e3, source: 'webhook',
};

function fullStore() {
  return {
    users: [structuredClone(REAL_USER),
      { id: 'usr_real2', email: 'bola@example.com', password: null,
        telegramId: null, clerkId: null, paused: true, excluded: false,
        legalVersion: null, legalAcceptedAt: null,
        createdAt: '2026-12-19T08:00:00.000Z' }],
    sessions: [{ tokenHash: 'CANARY_TOKEN_HASH', userId: 'usr_real1' }],
    entitlements: [structuredClone(REAL_ENT),
      { userId: 'usr_ghost', tier: 'jjc', reference: 'local_paystack_refghost',
        provider: 'paystack', grantedAt: NOW.getTime() - 86400e3,
        expiresAt: NOW.getTime() + 86400e3, source: 'webhook' }],
    checkouts: [
      { reference: 'local_paystack_refpaid1', userId: 'usr_real1', tier: 'odogwu',
        days: 7, provider: 'paystack', amountMinor: 349900, currency: 'NGN',
        status: 'paid', createdAt: NOW.getTime() - 3600e3 },
      { reference: 'local_paystack_refpaid2', userId: 'usr_real2', tier: 'jjc',
        days: 1, provider: 'paystack', amountMinor: 20000, currency: 'NGN',
        status: 'paid', createdAt: NOW.getTime() - 3600e3 },
      { reference: 'local_paystack_refpend1', userId: 'usr_real1', tier: 'jjc',
        days: 1, provider: 'paystack', amountMinor: 20000, currency: 'NGN',
        status: 'pending', createdAt: NOW.getTime() - 5 * 60e3 },
      { reference: 'local_paystack_refstale', userId: 'usr_real1', tier: 'jjc',
        days: 1, provider: 'paystack', amountMinor: 20000, currency: 'NGN',
        status: 'pending', createdAt: NOW.getTime() - 60 * 60e3 },
      { reference: 'local_paystack_reffail1', userId: 'usr_real2', tier: 'jjc',
        days: 1, provider: 'paystack', amountMinor: 20000, currency: 'NGN',
        status: 'failed', createdAt: NOW.getTime() - 7200e3 },
    ],
    webhookEvents: ['evt_1', 'evt_2'],
    webhookSecret: 'CANARY_WEBHOOK_SECRET',
    usage: [{ userId: 'usr_real1', day: '2026-12-19', queries: 3, conversions: 1 }],
    supportThreads: [{ id: 'sup1', reference: 'SUP-1', summary: 'help',
      tag: 'account', status: 'pending', userId: 'usr_real1',
      messages: [{ from: 'user', text: 'help', at: NOW.toISOString() }],
      createdAt: NOW.toISOString(), updatedAt: NOW.toISOString() }],
    challengeEntries: [],
    codeHubEntries: [],
    costFeed: [
      { vendor: 'Gemini', spent: 85, cap: 100, currency: 'USD',
        period: '2026-12', source: 'feed-a', asOf: NOW.toISOString() },
      { vendor: 'Resend', spent: 120, cap: 100, currency: 'USD',
        period: '2026-12', source: 'feed-a', asOf: NOW.toISOString() },
    ],
    vendorCalls: [
      { vendor: 'Gemini', lastSuccessfulCall: '2026-12-19T11:00:00.000Z',
        lastFailureAt: '2026-12-19T11:30:00.000Z', lastFailureClass: 'timeout',
        lastCallAt: '2026-12-19T11:30:00.000Z', lastOutcome: 'failure',
        lastOperation: 'chat', lastLatencyMs: 812, successCount: 3,
        failureCount: 1, costTotalsMicro: { USD: 42, BAD: 'CANARY_COST' },
        prompt: 'CANARY_CALL_PROMPT' },
      { vendor: 'Resend', lastSuccessfulCall: '2026-12-17T11:00:00.000Z',
        lastCallAt: '2026-12-17T11:00:00.000Z', lastOutcome: 'success',
        lastFailureClass: 'CANARY_FAILURE_CLASS' },
    ],
  };
}

test('users: real rows join with allowlist projection and role masking', async () => {
  const path = storeFile(fullStore());
  const app = await start({ env: { GOAT_LOCAL_DB: path } });
  try {
    const viewer = await app.token('operator');
    const r = await app.call('/api/users', { token: viewer });
    assert.equal(r.status, 200, r.text);
    assert.equal(r.body.joined, true);
    assert.equal(r.body.source, 'local store');
    assert.match(r.body.asOfWAT, /WAT/);
    assert.equal(r.body.counts.users, 2);
    const ada = r.body.users.find((u) => u.id === 'usr_real1');
    assert.equal(ada.tier, 'odogwu');
    assert.ok(ada.entitlementExpiresAt);
    assert.equal(ada.telegramLinked, true);
    assert.equal(ada.queriesToday, 3);
    assert.equal(ada.conversionsToday, 1);
    assert.equal(ada.betaCohort, 'not recorded');
    assert.equal(ada.email, 'a***@example.com');
    assert.equal(ada.clerkIdLast4, '1234');
    for (const canary of ['CANARY_SALT_VALUE', 'CANARY_PASSWORD_HASH',
      'CANARY_TELEGRAM_ID', 'CANARYCLERK', 'CANARY_TOKEN_HASH',
      'CANARY_EXCLUSION_HASH', 'password', 'salt', 'tokenHash']) {
      assert.ok(!r.text.includes(canary), `users response leaks ${canary}`);
    }
    const operator = await app.token('owner');
    const op = await app.call('/api/users', { token: operator });
    assert.equal(op.body.users.find((u) => u.id === 'usr_real1').email,
      'ada@example.com');
    const bola = r.body.users.find((u) => u.id === 'usr_real2');
    assert.equal(bola.tier, 'free-trial');
    assert.equal(bola.accountState, 'paused');
    assert.equal(bola.queriesToday, null);
  } finally { app.close(); }
});

test('users: not joined is null counts, joined empty is real zeros', async () => {
  const seed = { users: [{ id: 'seed-user', tier: 'jjc', status: 'active',
    betaCohort: 'founding' }] };
  const solo = await start({ seed: structuredClone(seed) });
  try {
    const viewer = await solo.token('operator');
    const r = await solo.call('/api/users', { token: viewer });
    assert.equal(r.body.joined, false);
    assert.equal(r.body.counts.users, null);
    assert.match(r.body.note, /Not joined/);
    assert.equal(r.body.users[0].seededLocal, true);
    assert.equal(r.body.betaCohort.founding, null);
    assert.equal(r.body.betaCohort.seededFounding, 1);
    assert.equal(r.body.betaCohort.target, 50);
  } finally { solo.close(); }

  const path = storeFile({ users: [], entitlements: [], usage: [] });
  const app = await start({ seed: structuredClone(seed),
    env: { GOAT_LOCAL_DB: path } });
  try {
    const viewer = await app.token('operator');
    const r = await app.call('/api/users', { token: viewer });
    assert.equal(r.body.joined, true);
    assert.deepEqual(r.body.users, []);
    assert.equal(r.body.counts.users, 0);
    assert.match(r.body.note, /no user records yet/);
    assert.equal(r.body.seededUsers.length, 1);
    assert.equal(r.body.seededUsers[0].seededLocal, true);
  } finally { app.close(); }
});

test('payments: reconciliation derives from checkouts and entitlements', async () => {
  const path = storeFile(fullStore());
  const app = await start({ env: { GOAT_LOCAL_DB: path } });
  try {
    const operator = await app.token('owner');
    const r = await app.call('/api/payments', { token: operator });
    assert.equal(r.status, 200, r.text);
    assert.equal(r.body.joined, true);
    assert.match(r.body.note, /placeholder checkout/i);
    assert.match(r.body.note, /no money moves/i);
    const paid = r.body.payments.find((p) => p.reference === 'local_paystack_refpaid1');
    assert.equal(paid.amountMinor, 349900);
    assert.equal(paid.amountNaira, 3499);
    assert.equal(paid.entitlementLinked, true);
    assert.match(paid.createdAtWAT, /WAT/);
    const rec = r.body.reconciliation;
    assert.equal(rec.total, 5);
    assert.deepEqual(rec.byStatus, { paid: 2, pending: 2, failed: 1 });
    assert.deepEqual(rec.paidWithoutEntitlement, ['local_paystack_refpaid2']);
    assert.equal(rec.entitlementsWithoutPaidCheckout.length, 1);
    assert.deepEqual(rec.stalePending, ['local_paystack_refstale']);
    assert.equal(rec.amountMismatch, 'not recorded locally');
    assert.equal(rec.webhookEventCount, 2);
    assert.ok(!r.text.includes('CANARY_WEBHOOK_SECRET'));
    assert.ok(!r.text.includes('evt_1'), 'webhook event ids are not browsable');

    const steppedOwner = await app.token('owner', true);
    const grant = await app.call('/api/access/assignments', { method: 'POST',
      token: steppedOwner, body: { subject: 'local-viewer', permission: 'payments:view',
        days: 1, reason: 'payments viewer grant for masking proof' } });
    assert.equal(grant.status, 200, grant.text);
    const viewer = await app.token('viewer');
    const v = await app.call('/api/payments', { token: viewer });
    assert.equal(v.status, 200, v.text);
    assert.ok(!v.text.includes('local_paystack_refpaid1'),
      'viewer never sees a whole reference');
    assert.ok(v.body.payments.every((p) => p.reference.startsWith('...')));
  } finally { app.close(); }
});

test('mutation fence: real ids refuse 409, seeded ids still rehearse', async () => {
  const path = storeFile(fullStore());
  const before = readFileSync(path, 'utf8');
  const seed = {
    users: [{ id: 'seed-user', tier: 'jjc', status: 'active' }],
    payments: [{ id: 'seed-pay', userId: 'seed-user', amount: 200,
      status: 'paid', reconciled: true }],
  };
  const app = await start({ seed, env: { GOAT_LOCAL_DB: path } });
  try {
    const admin = await app.token('owner', true);
    for (const [route, body] of [
      ['/api/users/usr_real1/tier', { tier: 'jjc' }],
      ['/api/users/usr_real1/suspend', { suspended: true }],
      ['/api/users/usr_real1/role', { role: 'operator' }],
      ['/api/payments/local_paystack_refpaid1/refund', {}],
      ['/api/payments/local_paystack_refpaid1/reconcile', {}],
      ['/api/entitlements/grant', { userId: 'usr_real1', tier: 'jjc', days: 1 }],
    ]) {
      const r = await app.call(route, { method: 'POST', token: admin,
        body: { ...body, reason: 'fence probe' } });
      assert.equal(r.status, 409, `${route} got ${r.status} ${r.text}`);
      assert.equal(r.body.error, 'real_record_read_only', route);
    }
    assert.equal(readFileSync(path, 'utf8'), before,
      'store file is byte for byte unchanged');
    const tier = await app.call('/api/users/seed-user/tier',
      { method: 'POST', token: admin, body: { tier: 'odogwu', reason: 'rehearsal' } });
    assert.equal(tier.status, 200, tier.text);
    const refund = await app.call('/api/payments/seed-pay/refund',
      { method: 'POST', token: admin, body: { reason: 'rehearsal' } });
    assert.equal(refund.status, 200, refund.text);
    assert.match(refund.body.note, /credit only/i);
  } finally { app.close(); }
});

test('costs: feed persists in the store and paid users are real', async () => {
  const data = fullStore();
  delete data.costFeed;
  const path = storeFile(data);
  const app = await start({ env: { GOAT_LOCAL_DB: path } });
  try {
    const admin = await app.token('admin', true);
    const fed = await app.call('/api/costs/feed', { method: 'POST', token: admin,
      body: { reason: 'feed ingest', lines: [
        { vendor: 'Gemini', spent: 85, cap: 100, currency: 'USD',
          period: '2026-12', source: 'feed-a', asOf: NOW.toISOString() },
        { vendor: 'Resend', spent: 120, cap: 100, currency: 'USD',
          period: '2026-12', source: 'feed-a', asOf: NOW.toISOString() },
        { vendor: 'Broken', spent: -1, cap: 0, currency: 'usd',
          secretNote: 'CANARY_FEED_ECHO' },
      ] } });
    assert.equal(fed.status, 200, fed.text);
    assert.ok(!fed.text.includes('CANARY_FEED_ECHO'),
      'invalid line echo is field capped');
    assert.deepEqual(Object.keys(fed.body.invalidFeedLines[0].line).sort(),
      ['cap', 'currency', 'spent', 'vendor']);
  } finally { app.close(); }

  // Restart: the feed is read back from the store, not memory.
  const app2 = await start({ env: { GOAT_LOCAL_DB: path } });
  try {
    const viewer = await app2.token('admin');
    const r = await app2.call('/api/costs', { token: viewer });
    assert.equal(r.body.joined, true);
    const byVendor = Object.fromEntries(r.body.rows.map((x) => [x.vendor, x]));
    assert.equal(byVendor.Gemini.status, 'warn');
    assert.equal(byVendor.Resend.status, 'breach');
    assert.equal(byVendor.Clerk.spent, null);
    assert.equal(byVendor.Clerk.status, 'unknown');
    assert.equal(r.body.paidUsers, 2);
    assert.equal(r.body.costPerPaidUser.USD, 102.5);
    assert.ok(r.body.totals.some((t) => t.currency === 'USD'
      && t.period === '2026-12' && t.source === 'feed-a' && t.total === 205));
    const stored = JSON.parse(readFileSync(path, 'utf8'));
    assert.equal(stored.users.length, 2, 'other collections not clobbered');
    assert.equal(stored.costFeed.length, 3);
  } finally { app2.close(); }

  // A public app save from stale memory must not clobber the feed.
  const staleDb = createLocalDb({ path });
  staleDb.data.costFeed = [];
  staleDb.save();
  assert.equal(JSON.parse(readFileSync(path, 'utf8')).costFeed.length, 3,
    'cost feed survives a public app save');

  const solo = await start({ seed: { costFeed: [
    { vendor: 'Gemini', spent: 10, cap: 100, currency: 'USD' }] } });
  try {
    const viewer = await solo.token('admin');
    const r = await solo.call('/api/costs', { token: viewer });
    assert.equal(r.body.joined, false);
    assert.equal(r.body.paidUsers, null);
    assert.equal(r.body.costPerPaidUser.USD, null);
    const admin = await solo.token('admin', true);
    const fed = await solo.call('/api/costs/feed', { method: 'POST', token: admin,
      body: { reason: 'no store', lines: [] } });
    assert.equal(fed.status, 200, fed.text);
    assert.equal(fed.body.ok, true);
  } finally { solo.close(); }
});

test('vendors: env presence boolean only, call records when present', async () => {
  const path = storeFile(fullStore());
  const app = await start({ env: { GOAT_LOCAL_DB: path,
    GEMINI_API_KEY: 'CANARY_VENDOR_VALUE' } });
  try {
    const viewer = await app.token('operator');
    const r = await app.call('/api/vendors', { token: viewer });
    assert.equal(r.status, 200, r.text);
    assert.ok(!r.text.includes('CANARY_VENDOR_VALUE'));
    assert.ok(!r.text.includes('placeholder_not_configured'));
    const gemini = r.body.vendors.find((v) => v.name === 'Gemini');
    assert.equal(gemini.configuredVisible, true);
    assert.equal(gemini.lastSuccessfulCall, '2026-12-19T11:00:00.000Z');
    assert.equal(gemini.lastFailureClass, 'timeout');
    assert.equal(gemini.health, 'failure_recorded');
    assert.equal(gemini.lastLatencyMs, 812);
    assert.equal(gemini.successCount, 3);
    assert.deepEqual(gemini.costTotalsMicro, { USD: 42 });
    assert.ok(!r.text.includes('CANARY_CALL_PROMPT'));
    assert.ok(!r.text.includes('CANARY_COST'));
    assert.equal(gemini.capHeadroom, 15);
    const resend = r.body.vendors.find((v) => v.name === 'Resend');
    assert.equal(resend.health, 'stale', 'last call over 24h old is stale, never green');
    assert.equal(resend.lastFailureClass, null, 'unlisted failure class is dropped');
    assert.ok(!r.text.includes('CANARY_FAILURE_CLASS'));
    assert.equal(r.body.counts.stale, 1);
    const clerk = r.body.vendors.find((v) => v.name === 'Clerk');
    assert.equal(clerk.configuredVisible, false);
    assert.match(clerk.note, /not visible to admin/i);
    assert.equal(clerk.health, 'unknown');
    assert.equal(clerk.lastSuccessfulCall, null);
    assert.match(clerk.callNote, /never called|not recorded/);
  } finally { app.close(); }
});

test('overview: tiles equal source screens, not joined is null', async () => {
  const path = storeFile(fullStore());
  const app = await start({ env: { GOAT_LOCAL_DB: path } });
  try {
    const viewer = await app.token('owner');
    const [overview, users, payments, costs, vendors] = await Promise.all([
      app.call('/api/overview', { token: viewer }),
      app.call('/api/users', { token: viewer }),
      app.call('/api/payments', { token: viewer }),
      app.call('/api/costs', { token: viewer }),
      app.call('/api/vendors', { token: viewer }),
    ]);
    const o = overview.body;
    assert.equal(o.joined, true);
    assert.equal(o.counts.users, users.body.counts.users);
    assert.equal(o.counts.payments, payments.body.reconciliation.total);
    assert.equal(o.vendorsNotConfigured, undefined);
    const tile = (id) => o.tiles.find((t) => t.id === id);
    assert.equal(tile('users').count, 2);
    assert.equal(tile('payments-today').count, 5);
    assert.equal(tile('payment-mismatches').count,
      payments.body.reconciliation.mismatches);
    assert.equal(tile('cost-alerts').count, costs.body.alerts.length);
    assert.equal(tile('vendors-not-visible').count,
      vendors.body.vendors.filter((v) => !v.configuredVisible).length);
    assert.equal(tile('vendors-failed').count, 1);
    assert.equal(tile('support-pending').count, 1);
    for (const t of o.tiles) {
      assert.ok(t.source, `tile ${t.id} names its source`);
      assert.match(t.asOfWAT, /WAT/);
      assert.ok(t.screen, `tile ${t.id} links its screen`);
    }
    assert.equal(o.tiers.find((t) => t.code === 'odogwu').users, 1);
  } finally { app.close(); }

  const solo = await start();
  try {
    const viewer = await solo.token('viewer');
    const o = (await solo.call('/api/overview', { token: viewer })).body;
    assert.equal(o.joined, false);
    assert.equal(o.counts.users, 0);
    assert.equal(o.counts.payments, 0);
    assert.ok(o.tiles.every((t) => t.count === null),
      'not joined tiles are null, never zero');
  } finally { solo.close(); }
});

test('corrupt store: each screen returns its own 503 code', async () => {
  const dir = mkdtempSync(join(tmpRoot, 'admin-corrupt-'));
  const path = join(dir, 'local-db.json');
  writeFileSync(path, '{not json');
  const app = await start({ env: { GOAT_LOCAL_DB: path } });
  try {
    const viewer = await app.token('owner');
    for (const [route, code] of [
      ['/api/users', 'account_store_corrupt'],
      ['/api/payments', 'account_store_corrupt'],
      ['/api/costs', 'account_store_corrupt'],
      ['/api/vendors', 'account_store_corrupt'],
      ['/api/overview', 'account_store_corrupt'],
    ]) {
      const r = await app.call(route, { token: viewer });
      assert.equal(r.status, 503, route);
      assert.equal(r.body.error, code, route);
    }
  } finally { app.close(); }

  // Wrong collection shape is corrupt too, never an empty claim.
  const badShape = storeFile({ users: { nope: true } });
  const app2 = await start({ env: { GOAT_LOCAL_DB: badShape } });
  try {
    const viewer = await app2.token('owner');
    const r = await app2.call('/api/users', { token: viewer });
    assert.equal(r.status, 503);
    assert.equal(r.body.error, 'account_store_corrupt');
  } finally { app2.close(); }
});
