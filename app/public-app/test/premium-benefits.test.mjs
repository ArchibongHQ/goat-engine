// Premium benefits wiring: persisted entitlement state decides every
// benefit. Client claims never grant freeze, merch, ads removal or
// Team Special access.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createPremiumBenefits } from '../premium-benefits.mjs';

const DAY = 24 * 3600e3;
function store(entitlements = []) {
  const db = { data: { entitlements, premiumBenefits: [] }, saves: 0,
    save() { this.saves += 1; }, audit() {} };
  return db;
}
const premium = (now) => ({ userId: 'u1', tier: 'odogwu', reference: 'r1',
  grantedAt: now, expiresAt: now + 30 * DAY, source: 'webhook' });

test('freeze pauses the clock in the billing store and resumes', () => {
  const now = 1_000_000; const db = store([premium(now)]);
  const svc = createPremiumBenefits({ db, now: () => now });
  const frozen = svc.freeze({ userId: 'u1', days: 10 });
  assert.equal(frozen.ok, true);
  assert.equal(db.data.entitlements[0].expiresAt, now + 40 * DAY);
  assert.equal(db.data.premiumBenefits[0].freezeDaysUsed, 10);
  assert.ok(db.saves > 0);
  // Over the 30 day cap in total refuses. // rule-map: D34 effect=cap
  assert.equal(svc.freeze({ userId: 'u1', days: 21 }).ok, false);
  // Non-premium refuses.
  db.data.entitlements.push({ userId: 'u2', tier: 'obong-owo', expiresAt: now + DAY });
  assert.equal(svc.freeze({ userId: 'u2', days: 1 }).reason, 'freeze_not_in_tier_or_over_max');
});

test('grace is premium 2 days only, expired past grace refuses benefits', () => {
  const now = 5_000_000;
  const db = store([{ ...premium(now - 31 * DAY), expiresAt: now - DAY }]);
  const svc = createPremiumBenefits({ db, now: () => now });
  assert.equal(svc.entitlementState('u1').status, 'grace');
  const db2 = store([{ ...premium(now), expiresAt: now - 3 * DAY }]);
  assert.equal(createPremiumBenefits({ db: db2, now: () => now }).entitlementState('u1').status, 'expired');
  const db3 = store([{ userId: 'u3', tier: 'jjc', expiresAt: now - DAY }]);
  assert.equal(createPremiumBenefits({ db: db3, now: () => now }).entitlementState('u3').status, 'expired');
});

test('merch gate: premium once per entitlement, fulfilment recorded, replay refused', () => { // rule-map: D34 effect=cap
  const now = 2_000_000; const db = store([premium(now)]);
  const svc = createPremiumBenefits({ db, now: () => now });
  assert.equal(svc.claimMerch({ userId: 'u1', size: 'L' }).ok, true);
  assert.equal(svc.claimMerch({ userId: 'u1', size: 'L' }).reason, 'merch_already_claimed');
  assert.equal(db.data.premiumBenefits[0].merch.status, 'pending_fulfilment');
  assert.equal(svc.fulfilMerch({ userId: 'u1', trackingRef: 'trk1' }).ok, true);
  assert.equal(db.data.premiumBenefits[0].merch.status, 'fulfilled');
});

test('ads consumer: premium removed, others served, unknown tier served', () => {
  const now = 3_000_000; const db = store([premium(now),
    { userId: 'u2', tier: 'jjc', expiresAt: now + DAY }]);
  const svc = createPremiumBenefits({ db, now: () => now });
  assert.deepEqual(svc.adsFor('u1'), { serveAds: false, reason: 'premium_ads_removed' });
  assert.equal(svc.adsFor('u2').serveAds, true);
  assert.equal(svc.adsFor('nobody').serveAds, true);
});

test('team special producer copies board categories only, premium gated', () => {
  const now = 4_000_000; const db = store([premium(now),
    { userId: 'u2', tier: 'obong-owo', expiresAt: now + DAY }]);
  const svc = createPremiumBenefits({ db, now: () => now });
  const board = { status: 'published', date: '2026-12-30', slips: [
    { category: 'steady_2', name: 'Steady 2', code: 'ABC', legs: 3, combinedOdds: 3.2, status: 'booked' },
    { category: 'lottery_ticket', name: 'Lottery', code: 'XYZ', legs: 5, combinedOdds: 50, status: 'booked' },
    { category: 'feeling_lucky', name: 'Feeling Lucky', code: 'FL', legs: 2, status: 'booked' },
  ] };
  const out = svc.teamSpecial({ userId: 'u1', board });
  assert.equal(out.ok, true);
  assert.equal(out.picks.length, 1);
  assert.equal(out.picks[0].code, 'ABC');
  assert.equal(svc.teamSpecial({ userId: 'u2', board }).reason, 'team_special_premium_only');
  assert.equal(svc.teamSpecial({ userId: 'u1', board: { status: 'withheld', slips: [] } }).picks.length, 0);
});

test('freeze and merch persist across store reload', async () => {
  const { mkdtempSync } = await import('node:fs');
  const { tmpdir } = await import('node:os');
  const { join } = await import('node:path');
  const { createLocalDb, createLocalPayments } = await import('../local-services.mjs');
  const path = join(mkdtempSync(join(tmpdir(), 'premium-')), 'db.json');
  const now = 6_000_000;
  const db = createLocalDb({ path });
  db.data.entitlements.push(premium(now)); db.save();
  const payments = createLocalPayments({ db, prices: {}, now: () => now });
  assert.equal(payments.premiumBenefits.claimMerch({ userId: 'u1' }).ok, true);
  assert.equal(payments.premiumBenefits.freeze({ userId: 'u1', days: 5 }).ok, true);
  const reloaded = createLocalDb({ path });
  assert.equal(reloaded.data.entitlements[0].expiresAt, now + 35 * DAY);
  assert.equal(reloaded.data.premiumBenefits[0].merch.status, 'pending_fulfilment');
});

test('freeze suspends benefits and cannot resurrect grace', () => {
  const now = 7_000_000; const db = store([premium(now)]);
  const svc = createPremiumBenefits({ db, now: () => now });
  assert.equal(svc.freeze({ userId: 'u1', days: 3 }).ok, true);
  assert.equal(svc.adsFor('u1').serveAds, true);
  assert.equal(svc.teamSpecial({ userId: 'u1', board: { status: 'published', slips: [] } }).ok, false);
  const db2 = store([{ ...premium(now), expiresAt: now - DAY }]);
  assert.equal(createPremiumBenefits({ db: db2, now: () => now })
    .freeze({ userId: 'u1', days: 3 }).reason, 'freeze_requires_active_entitlement');
});

test('frozen entitlement serves no tier through payments', async () => {
  const { createLocalDb, createLocalPayments } = await import('../local-services.mjs');
  const now = 8_000_000; const db = createLocalDb({});
  db.data.entitlements.push(premium(now));
  const payments = createLocalPayments({ db, prices: {}, now: () => now });
  assert.equal(payments.entitlementFor('u1').tier, 'odogwu');
  payments.premiumBenefits.freeze({ userId: 'u1', days: 2 });
  assert.equal(payments.entitlementFor('u1'), null);
});

test('HTTP freeze and merch routes use verified session and admin role only', async () => {
  const { createApp } = await import('../server.mjs');
  const { LEGAL_VERSION } = await import('../local-services.mjs');
  const now = 9_000_000;
  const server = createApp({ now: () => new Date(now), env: {} });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  const base = `http://127.0.0.1:${server.address().port}`;
  const call = async (path, { token, body = {} } = {}) => {
    const res = await fetch(base + path, { method: 'POST',
      headers: { 'content-type': 'application/json',
        ...(token ? { authorization: `Bearer ${token}` } : {}) },
      body: JSON.stringify(body) });
    return { status: res.status, body: await res.json() };
  };
  try {
    const reg = server.goat.auth.register({ email: 'premium@example.com',
      password: 'password123', ageDeclared18: true, legalVersion: LEGAL_VERSION });
    server.goat.db.data.entitlements.push({ userId: reg.user.id, tier: 'odogwu',
      reference: 'local-premium', grantedAt: now, expiresAt: now + 30 * DAY,
      source: 'webhook' });
    server.goat.db.save();

    assert.equal((await call('/api/premium/freeze', { body: { days: 2 } })).status, 401);
    assert.equal((await call('/api/premium/merch/claim', { body: { size: 'L' } })).status, 401);
    const claimedIdentity = await call('/api/premium/merch/claim', { token: reg.token,
      body: { size: 'L', userId: 'someone-else', tier: 'odogwu' } });
    assert.equal(claimedIdentity.status, 422);
    assert.equal(claimedIdentity.body.error, 'unknown_fields');
    assert.equal(server.goat.db.data.premiumBenefits.length, 0);

    const claim = await call('/api/premium/merch/claim', { token: reg.token, body: { size: 'L' } });
    assert.equal(claim.status, 201);
    assert.equal(claim.body.merch.status, 'pending_fulfilment');

    const selfFulfil = await call('/api/admin/premium/merch/fulfil', { token: reg.token,
      body: { userId: reg.user.id, trackingRef: 'trk-self', role: 'admin' } });
    assert.equal(selfFulfil.status, 403);
    assert.equal(server.goat.billing.premiumBenefits.recordFor(reg.user.id).merch.status, 'pending_fulfilment');
    assert.equal(server.goat.db.data.premiumBenefits.length, 0);

    const admin = server.goat.auth.provisionClerk(
      { id: 'clerk-admin', roles: ['admin'] },
      { ageDeclared18: true, legalVersion: LEGAL_VERSION });
    const fulfilled = await call('/api/admin/premium/merch/fulfil', { token: admin.token,
      body: { userId: reg.user.id, trackingRef: 'trk-1' } });
    assert.equal(fulfilled.status, 200);
    assert.equal(fulfilled.body.merch.status, 'fulfilled');
    assert.equal((await call('/api/admin/premium/merch/fulfil', { token: admin.token,
      body: { userId: reg.user.id, trackingRef: 'trk-2' } })).status, 409);

    const frozen = await call('/api/premium/freeze', { token: reg.token, body: { days: 2 } });
    assert.equal(frozen.status, 200);
    assert.equal(frozen.body.expiresAt, now + 32 * DAY);
    assert.equal(server.goat.payments.entitlementFor(reg.user.id), null);
    const frozenAgain = await call('/api/premium/freeze', { token: reg.token, body: { days: 1 } });
    assert.equal(frozenAgain.status, 409);
    assert.equal(frozenAgain.body.reason, 'already_frozen');
  } finally {
    await new Promise((r) => server.close(r));
  }
});

// Test-change-reason: billing store is now the unified benefit authority,
// so billing Premium succeeds atomically instead of refusing by source.
test('HTTP premium routes serve billing-store Premium from the unified record', async () => {
  const { createApp } = await import('../server.mjs');
  const { LEGAL_VERSION } = await import('../local-services.mjs');
  const now = 10_000_000;
  const server = createApp({ now: () => new Date(now), env: {} });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  const base = `http://127.0.0.1:${server.address().port}`;
  const call = async (path, token, body) => {
    const res = await fetch(base + path, { method: 'POST',
      headers: { 'content-type': 'application/json', authorization: `Bearer ${token}` },
      body: JSON.stringify(body) });
    return { status: res.status, body: await res.json() };
  };
  try {
    const reg = server.goat.auth.register({ email: 'billing-premium@example.com',
      password: 'password123', ageDeclared18: true, legalVersion: LEGAL_VERSION });
    const payload = { action: 'admin.grant', userId: reg.user.id,
      tier: 'odogwu', days: 30, actor: 'test-admin' };
    const card = server.goat.billing.issueConfirmCard(payload);
    const granted = server.goat.billing.adminGrant({ userId: reg.user.id,
      tier: 'odogwu', days: 30, actor: 'test-admin', confirmToken: card.token });
    assert.equal(granted.ok, true);
    assert.equal(server.goat.payments.entitlementFor(reg.user.id).tier, 'odogwu');

    assert.equal((await call('/api/premium/merch/claim', reg.token, { size: 'M' })).status, 201);
    const frozen = await call('/api/premium/freeze', reg.token, { days: 2 });
    assert.equal(frozen.status, 200);
    assert.equal(frozen.body.expiresAt, now + 32 * DAY);
    assert.equal(server.goat.db.data.premiumBenefits.length, 0);
    assert.equal(server.goat.billing.premiumBenefits.recordFor(reg.user.id).freezeDaysUsed, 2);
    assert.equal(server.goat.billing.entitlementFor(reg.user.id), null);
  } finally {
    await new Promise((r) => server.close(r));
  }
});

test('HTTP premium routes refuse non-premium and invalid input without mutation', async () => {
  const { createApp } = await import('../server.mjs');
  const { LEGAL_VERSION } = await import('../local-services.mjs');
  const now = 11_000_000;
  const server = createApp({ now: () => new Date(now), env: {} });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  const base = `http://127.0.0.1:${server.address().port}`;
  const call = async (path, token, body) => {
    const res = await fetch(base + path, { method: 'POST',
      headers: { 'content-type': 'application/json', authorization: `Bearer ${token}` },
      body: JSON.stringify(body) });
    return { status: res.status, body: await res.json() };
  };
  try {
    const reg = server.goat.auth.register({ email: 'pro@example.com',
      password: 'password123', ageDeclared18: true, legalVersion: LEGAL_VERSION });
    server.goat.db.data.entitlements.push({ userId: reg.user.id, tier: 'obong-owo',
      reference: 'local-pro', grantedAt: now, expiresAt: now + 30 * DAY, source: 'webhook' });
    assert.equal((await call('/api/premium/freeze', reg.token, { days: 1 })).status, 403);
    assert.equal((await call('/api/premium/merch/claim', reg.token, { size: 'L' })).status, 403);
    assert.equal((await call('/api/premium/freeze', reg.token, { days: '2' })).status, 422);
    assert.equal(server.goat.db.data.entitlements[0].expiresAt, now + 30 * DAY);
    assert.equal(server.goat.db.data.premiumBenefits.length, 0);
  } finally {
    await new Promise((r) => server.close(r));
  }
});

test('freeze cannot un-shadow a weaker billing entitlement', async () => {
  const { createApp } = await import('../server.mjs');
  const { LEGAL_VERSION } = await import('../local-services.mjs');
  const now = 12_000_000;
  const server = createApp({ now: () => new Date(now), env: {} });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  const base = `http://127.0.0.1:${server.address().port}`;
  try {
    const reg = server.goat.auth.register({ email: 'double-source@example.com',
      password: 'password123', ageDeclared18: true, legalVersion: LEGAL_VERSION });
    server.goat.db.data.entitlements.push({ userId: reg.user.id, tier: 'odogwu',
      reference: 'local-later', grantedAt: now, expiresAt: now + 30 * DAY,
      source: 'webhook' });
    const payload = { action: 'admin.grant', userId: reg.user.id,
      tier: 'odogwu', days: 7, actor: 'test-admin' };
    const card = server.goat.billing.issueConfirmCard(payload);
    assert.equal(server.goat.billing.adminGrant({ userId: reg.user.id,
      tier: 'odogwu', days: 7, actor: 'test-admin',
      confirmToken: card.token }).ok, true);
    assert.notEqual(server.goat.payments.entitlementFor(reg.user.id).reference, 'local-later'); // billing record is authority

    const res = await fetch(base + '/api/premium/freeze', { method: 'POST',
      headers: { 'content-type': 'application/json',
        authorization: `Bearer ${reg.token}` },
      body: JSON.stringify({ days: 14 }) });
    assert.equal(res.status, 200);
    // Test-change-reason: one unified freeze pauses both stores and
    // extends only the billing pass; the local shadow stays unextended.
    assert.equal(server.goat.billing.entitlementFor(reg.user.id), null);
    assert.equal(server.goat.payments.entitlementFor(reg.user.id), null);
    assert.equal(server.goat.db.data.entitlements[0].expiresAt, now + 30 * DAY);
    assert.equal(server.goat.billing.premiumBenefits.recordFor(reg.user.id).freezeDaysUsed, 14);
  } finally {
    await new Promise((r) => server.close(r));
  }
});

test('billing Premium freeze and merch use one atomic billing benefit record', async () => {
  const { createApp } = await import('../server.mjs');
  const { LEGAL_VERSION } = await import('../local-services.mjs');
  const now = 13_000_000;
  const server = createApp({ now: () => new Date(now), env: {} });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  const base = `http://127.0.0.1:${server.address().port}`;
  const call = async (path, token, body) => {
    const res = await fetch(base + path, { method: 'POST',
      headers: { 'content-type': 'application/json', authorization: `Bearer ${token}` },
      body: JSON.stringify(body) });
    return { status: res.status, body: await res.json() };
  };
  try {
    const reg = server.goat.auth.register({ email: 'billing-unified@example.com',
      password: 'password123', ageDeclared18: true, legalVersion: LEGAL_VERSION });
    const payload = { action: 'admin.grant', userId: reg.user.id,
      tier: 'odogwu', days: 30, actor: 'test-admin' };
    const card = server.goat.billing.issueConfirmCard(payload);
    assert.equal(server.goat.billing.adminGrant({ userId: reg.user.id,
      tier: 'odogwu', days: 30, actor: 'test-admin', confirmToken: card.token }).ok, true);
    // A local Premium shadow must not create a second freeze or merch.
    server.goat.db.data.entitlements.push({ userId: reg.user.id, tier: 'odogwu',
      reference: 'local-shadow', grantedAt: now, expiresAt: now + 30 * DAY,
      source: 'webhook' });
    assert.equal((await call('/api/premium/merch/claim', reg.token, { size: 'L' })).status, 201);
    assert.equal((await call('/api/premium/merch/claim', reg.token, { size: 'L' })).status, 409);
    const frozen = await call('/api/premium/freeze', reg.token, { days: 10 });
    assert.equal(frozen.status, 200);
    assert.equal(frozen.body.expiresAt, now + 40 * DAY);
    assert.equal(server.goat.payments.entitlementFor(reg.user.id), null);
    assert.equal(server.goat.db.data.entitlements[0].expiresAt, now + 30 * DAY);
    assert.equal(server.goat.db.data.premiumBenefits.length, 0);
    assert.equal(server.goat.billing.premiumBenefits.recordFor(reg.user.id).freezeDaysUsed, 10);
    assert.equal((await call('/api/premium/freeze', reg.token, { days: 1 })).body.reason,
      'already_frozen');
  } finally { await new Promise((r) => server.close(r)); }
});

test('billing benefit record and freeze extension persist in one store save', async () => {
  const { mkdtempSync, readFileSync, writeFileSync } = await import('node:fs');
  const { tmpdir } = await import('node:os');
  const { join } = await import('node:path');
  const { createPayments } = await import('../../payments/payments.mjs');
  const { createFileStore } = await import('../../payments/store.mjs');
  const path = join(mkdtempSync(join(tmpdir(), 'premium-billing-')), 'billing.json');
  let now = 20_000_000;
  const billing = createPayments({ now: () => now, store: createFileStore(path) });
  const payload = { action: 'admin.grant', userId: 'u9', tier: 'odogwu',
    days: 30, actor: 'test-admin' };
  const card = billing.issueConfirmCard(payload);
  assert.equal(billing.adminGrant({ ...payload, confirmToken: card.token }).ok, true);
  assert.equal(billing.premiumBenefits.claimMerch({ userId: 'u9', size: 'M' }).ok, true);
  assert.equal(billing.premiumBenefits.freeze({ userId: 'u9', days: 30 }).ok, true);
  // A second instance reads the same record: cap exhausted, merch taken.
  const reloaded = createPayments({ now: () => now, store: createFileStore(path) });
  assert.equal(reloaded.premiumBenefits.recordFor('u9').freezeDaysUsed, 30);
  assert.equal(reloaded.premiumBenefits.recordFor('u9').merch.status, 'pending_fulfilment');
  assert.equal(reloaded.entitlementFor('u9'), null);
  now += 31 * DAY;
  assert.equal(reloaded.premiumBenefits.freeze({ userId: 'u9', days: 1 }).reason,
    'freeze_not_in_tier_or_over_max');
  assert.equal(reloaded.premiumBenefits.claimMerch({ userId: 'u9' }).reason,
    'merch_already_claimed');
  // Tampered benefit state fails closed at boot, never grants.
  const saved = JSON.parse(readFileSync(path, 'utf8'));
  saved.premiumBenefits[0][1].freezeDaysUsed = -5;
  writeFileSync(path, JSON.stringify(saved));
  assert.throws(() => createPayments({ now: () => now, store: createFileStore(path) }));
});

test('legacy local freeze and merch migrate once, no second dip', async () => {
  const { createApp } = await import('../server.mjs');
  const { LEGAL_VERSION } = await import('../local-services.mjs');
  const now = 30_000_000;
  const server = createApp({ now: () => new Date(now), env: {} });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  const base = `http://127.0.0.1:${server.address().port}`;
  const call = async (path, token, body) => {
    const res = await fetch(base + path, { method: 'POST',
      headers: { 'content-type': 'application/json', authorization: `Bearer ${token}` },
      body: JSON.stringify(body) });
    return { status: res.status, body: await res.json() };
  };
  try {
    const reg = server.goat.auth.register({ email: 'legacy-premium@example.com',
      password: 'password123', ageDeclared18: true, legalVersion: LEGAL_VERSION });
    server.goat.db.data.entitlements.push({ userId: reg.user.id, tier: 'odogwu',
      reference: 'legacy-pass', grantedAt: now, expiresAt: now + 40 * DAY, source: 'webhook' });
    server.goat.db.data.premiumBenefits.push({ userId: reg.user.id,
      entitlementReference: 'legacy-pass', freezeDaysUsed: 10,
      frozenAt: now, frozenUntil: now + 10 * DAY,
      merch: { status: 'pending_fulfilment', size: 'L', claimedAt: now } });
    const merchAgain = await call('/api/premium/merch/claim', reg.token, { size: 'M' });
    assert.equal(merchAgain.status, 403);
    assert.equal(merchAgain.body.reason, 'merch_premium_only');
    assert.equal((await call('/api/premium/freeze', reg.token, { days: 1 })).body.reason,
      'already_frozen');
    assert.equal(server.goat.billing.premiumBenefits.recordFor(reg.user.id), null);
    server.goat.dashboard.get(reg.user.id); // explicit migration step
    const record = server.goat.billing.premiumBenefits.recordFor(reg.user.id);
    assert.equal(record.freezeDaysUsed, 10);
    assert.equal(record.merch.size, 'L');
    assert.equal(server.goat.payments.entitlementFor(reg.user.id), null);
    assert.equal(server.goat.dashboard.get(reg.user.id).ads.serveAds, true);
  } finally { await new Promise((r) => server.close(r)); }
});
