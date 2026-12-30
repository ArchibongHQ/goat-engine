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
  // Over the 30 day cap in total refuses.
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

test('merch gate: premium once per entitlement, fulfilment recorded, replay refused', () => {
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
