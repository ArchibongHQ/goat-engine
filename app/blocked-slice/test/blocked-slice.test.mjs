import { test } from 'node:test';
import assert from 'node:assert/strict';
import { liveScoresFromSearch, flutterwaveSecondRail, buildReceipt, referralGrant, foundingPriceLock, intercomPrep } from '../index.mjs';

test('live scores: sourced AI search only, honest label, nothing invented', async () => {
  const none = await liveScoresFromSearch({ query: 'Arsenal live score', search: async () => [] });
  assert.equal(none.status, 'unavailable');
  assert.deepEqual(none.matches, []);
  assert.match(none.label, /not a licensed live feed/i);
  const hit = await liveScoresFromSearch({
    query: 'Arsenal live score',
    search: async () => [{ title: 'Match centre', url: 'https://example.com/m', snippet: 'Arsenal 2-1 Chelsea, 78 min', fetchedAt: '2026-12-17T17:00:00Z' },
      { title: 'No source', snippet: 'Fake 9-9' }],
  });
  assert.equal(hit.status, 'ai-search');
  assert.equal(hit.matches.length, 1);
  assert.equal(hit.matches[0].snippet, 'Arsenal 2-1 Chelsea, 78 min');
  assert.equal(hit.matches[0].sourceUrl, 'https://example.com/m');
});

test('flutterwave second rail: test key only, live key fails closed, webhook hash checked', async () => {
  assert.equal(flutterwaveSecondRail({ env: {} }).configured, false);
  assert.equal(flutterwaveSecondRail({ env: { FLUTTERWAVE_SECRET_KEY: 'FLWSECK-live' } }).configured, false);
  const calls = [];
  const rail = flutterwaveSecondRail({
    env: { FLUTTERWAVE_SECRET_KEY: 'FLWSECK_TEST-x', FLUTTERWAVE_WEBHOOK_HASH: 'hash-1' },
    fetchImpl: async (url, opts) => { calls.push([url, opts]); return { ok: true, json: async () => ({ status: 'success', data: { link: 'https://checkout.example/x', id: 7, amount: 200, currency: 'NGN', status: 'successful', tx_ref: 'ref-1' } }) }; },
  });
  assert.equal(rail.configured, true);
  const init = await rail.initialize({ reference: 'ref-1', amountMinor: 20000, currency: 'NGN' }, 'a@example.com');
  assert.equal(init.checkoutUrl, 'https://checkout.example/x');
  assert.equal(init.hostedCheckoutUrl, 'https://checkout.example/x', 'payments module reads hostedCheckoutUrl');
  assert.equal(init.mode, 'test');
  assert.match(calls[0][0], /api\.flutterwave\.com\/v3\/payments/);
  assert.equal(JSON.parse(calls[0][1].body).amount, 200);
  assert.equal(rail.verifyWebhookHash('hash-1'), true);
  assert.equal(rail.verifyWebhookHash('wrong'), false);
  const verified = await rail.verify('ref-1');
  assert.equal(verified.ok, true);
  assert.equal(verified.status, 'success', 'payments poller reads status');
  assert.equal(verified.amountMinor, 20000);
  assert.match(calls.at(-1)[0], /verify_by_reference\?tx_ref=ref-1/);
});

test('receipt: sequential number, VAT 7.5 percent breakdown, test label, TIN gated', () => {
  const r = buildReceipt({ sequence: 1, reference: 'ref-1', amountMinor: 107500, tier: 'odogwu', days: 30, testMode: true });
  assert.equal(r.number, 'DFT-000001');
  assert.equal(r.netMinor, 100000);
  assert.equal(r.vatMinor, 7500);
  assert.equal(r.vatRatePercent, 7.5);
  assert.match(r.label, /test mode/i);
  assert.equal(r.tin, null);
  assert.match(r.gate, /accountant/i);
});

test('referral give 3 get 3 only after paid pass, founding lock keeps price', () => {
  assert.equal(referralGrant({ referrerId: 'u1', refereeId: 'u2', refereePaid: false }).ok, false);
  const g = referralGrant({ referrerId: 'u1', refereeId: 'u2', refereePaid: true });
  assert.deepEqual([g.referrerDays, g.refereeDays, g.cash], [3, 3, 0]);
  assert.equal(referralGrant({ referrerId: 'u1', refereeId: 'u1', refereePaid: true }).ok, false);
  const lock = foundingPriceLock({ userId: 'u1', tier: 'odogwu', days: 30, naira: 9999, cohortSize: 50, cohortIndex: 1 });
  assert.equal(lock.foundingBadge, true);
  assert.equal(lock.lockedNaira, 9999);
  assert.match(lock.rule, /while subscribed/i);
  assert.equal(foundingPriceLock({ userId: 'u9', tier: 'odogwu', days: 30, naira: 9999, cohortSize: 50, cohortIndex: 51 }).ok, false);
});

test('intercom prep: disabled without spend approval and consent, cost stated', () => {
  const off = intercomPrep({});
  assert.equal(off.enabled, false);
  assert.equal(off.scriptUrl, null);
  assert.equal(off.cost.essentialNewCustomerUsdPerSeatMonthAnnual, 19);
  assert.equal(off.cost.freePlan, false);
  assert.equal(intercomPrep({ appId: 'abc', consent: true, spendApproved: false }).enabled, false);
  assert.equal(intercomPrep({ appId: 'abc', consent: true, spendApproved: true }).enabled, true);
});
