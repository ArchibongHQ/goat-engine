import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createAuthStub, hasTier, createBillingStub, createQuota, convertSlip, defineToolPolicy, authorizeToolCall } from '../src/index.js';

const T0 = 1_700_000_000_000;

test('auth: deterministic stub session, expiry exclusive, revoke, no credentials', () => {
  const auth = createAuthStub({ ttlMs: 1000 });
  const a = auth.issueSession({ userId: 'u1', tier: 'odogwu', now: T0, ageDeclared18: true });
  const b = auth.issueSession({ userId: 'u1', tier: 'odogwu', now: T0, ageDeclared18: true });
  assert.equal(a.session.token, 'stub-session-1');
  assert.equal(b.session.token, 'stub-session-2');
  assert.deepEqual(auth.verifySession(a.session.token, T0 + 999), { id: 'u1', tier: 'odogwu' });
  assert.equal(auth.verifySession(a.session.token, T0 + 1000), null);
  assert.equal(auth.verifySession('nope', T0), null);
  auth.revokeSession(b.session.token);
  assert.equal(auth.verifySession(b.session.token, T0), null);
  assert.equal(auth.issueSession({ userId: 'u1', tier: 'odogwu', now: T0, ageDeclared18: true, password: 'x' }).ok, false);
  assert.equal(auth.issueSession({ userId: 'u1', tier: 'gold', now: T0, ageDeclared18: true }).reason, 'unknown_tier');
  assert.equal(hasTier({ tier: 'jjc' }, 'odogwu'), false);
  assert.equal(hasTier({ tier: 'odogwu' }, 'jjc'), true);
  assert.equal(hasTier(null, 'jjc'), false);
});

const paidEvent = (over = {}) => ({
  id: 'evt-1', type: 'charge.success', status: 'success', reference: 'ref-1',
  amountMinor: 20000, currency: 'NGN', occurredAt: T0, ...over,
});

test('billing: webhook-only success, client claim and checkout grant nothing', () => {
  const billing = createBillingStub({ verifyWebhookSignature: e => e.signature === 'stub-valid', periodMs: 1000 });
  assert.equal(billing.startCheckout({ userId: 'u1', tier: 'jjc', reference: 'ref-1', amountMinor: 20000 }).entitlementGranted, false);
  assert.equal(billing.getEntitlement('u1', T0), null);
  assert.deepEqual(billing.confirmFromClient({ reference: 'ref-1', status: 'success' }),
    { ok: false, reason: 'webhook_only', entitlementGranted: false });
  assert.equal(billing.getEntitlement('u1', T0), null);
  // Unsigned or wrongly signed webhook grants nothing.
  assert.equal(billing.handleWebhook(paidEvent()).reason, 'bad_signature');
  assert.equal(billing.getEntitlement('u1', T0), null);
  // Signed but amount mismatch grants nothing.
  assert.equal(billing.handleWebhook(paidEvent({ signature: 'stub-valid', amountMinor: 1 })).reason, 'amount_or_currency_mismatch');
  assert.equal(billing.getEntitlement('u1', T0), null);
  // Signed matching success grants, from the webhook alone.
  const granted = billing.handleWebhook(paidEvent({ signature: 'stub-valid' }));
  assert.equal(granted.entitlementGranted, true);
  assert.equal(granted.entitlement.source, 'webhook');
  assert.equal(billing.getEntitlement('u1', T0 + 999).tier, 'jjc');
  assert.equal(billing.getEntitlement('u1', T0 + 1000), null);
  // Replay is idempotent: no second grant, expiry unchanged.
  assert.deepEqual(billing.handleWebhook(paidEvent({ signature: 'stub-valid', occurredAt: T0 + 500 })),
    { ok: true, deduped: true, entitlementGranted: false });
  assert.equal(billing.getEntitlement('u1', T0 + 1000), null);
});

test('billing: default signature check fails closed; failed charge grants nothing', () => {
  const billing = createBillingStub();
  billing.startCheckout({ userId: 'u1', tier: 'jjc', reference: 'ref-1', amountMinor: 20000 });
  assert.equal(billing.handleWebhook(paidEvent()).reason, 'bad_signature');
  const b2 = createBillingStub({ verifyWebhookSignature: () => true });
  b2.startCheckout({ userId: 'u1', tier: 'jjc', reference: 'ref-1', amountMinor: 20000 });
  assert.equal(b2.handleWebhook(paidEvent({ type: 'charge.failed', status: 'failed' })).ok, false);
  assert.equal(b2.getEntitlement('u1', T0), null);
  assert.equal(b2.handleWebhook(paidEvent({ id: 'evt-2', reference: 'unknown' })).reason, 'unknown_reference');
});

const legs = [
  { fixtureId: 'f1', market: '1x2', selection: 'home' },
  { fixtureId: 'f2', market: 'over_under_2.5', selection: 'over' },
];
const mappings = {
  '1x2:home': { market: 'match_winner', selection: '1', equivalent: true },
  'over_under_2.5:over': { market: 'total_goals_2.5', selection: 'over', equivalent: true },
};

test('conversion: equivalent-only, flagged, deterministic stub share code, no stake/network/login', () => {
  const quota = createQuota({ limit: 3 });
  const r = convertSlip({ quota, userId: 'u1', legs, targetBookmaker: 'book-b', mappings });
  assert.equal(r.ok, true);
  assert.equal(r.flagged, true);
  assert.deepEqual(r.flags, ['converted_equivalent_only']);
  assert.match(r.booking.shareCode, /^STUB-[0-9A-F]{12}$/);
  assert.deepEqual(
    { status: r.booking.status, network: r.booking.network, login: r.booking.login, stakePlaced: r.booking.stakePlaced },
    { status: 'stub_not_booked', network: false, login: false, stakePlaced: false });
  const again = convertSlip({ quota, userId: 'u1', legs: [...legs].reverse(), targetBookmaker: 'book-b', mappings });
  assert.equal(again.booking.shareCode, r.booking.shareCode); // deterministic, order-insensitive
  assert.equal(quota.usage('u1').used, 2);
});

test('conversion: quota charged on any attempt, including failures', () => {
  const quota = createQuota({ limit: 4 });
  const attempts = [
    { legs, mappings: {} },                                                        // unmapped
    { legs, mappings: { ...mappings, '1x2:home': { market: 'dnb', selection: 'home', equivalent: false } } },
    { legs: [], mappings },                                                         // invalid
    { legs, mappings, stakeMinor: 50000 },                                          // stake rejected
  ];
  const results = attempts.map(a => convertSlip({ quota, userId: 'u1', targetBookmaker: 'book-b', ...a }));
  assert.ok(results.every(r => r.ok === false && r.charged === true && r.flagged === true && r.booking === null));
  assert.equal(results[0].legFlags[0].reason, 'no_equivalent_mapping');
  assert.equal(results[1].legFlags[0].reason, 'non_equivalent_mapping');
  assert.equal(results[3].reason, 'stake_not_supported');
  assert.deepEqual(quota.usage('u1'), { used: 4, limit: 4, remaining: 0 });
  // Exhausted: no attempt starts, nothing more is charged, no code.
  const denied = convertSlip({ quota, userId: 'u1', legs, targetBookmaker: 'book-b', mappings });
  assert.deepEqual({ ok: denied.ok, charged: denied.charged, reason: denied.reason },
    { ok: false, charged: false, reason: 'quota_exhausted' });
  assert.equal(quota.usage('u1').used, 4);
  // Quota is per user.
  assert.equal(convertSlip({ quota, userId: 'u2', legs, targetBookmaker: 'book-b', mappings }).ok, true);
});

test('tool policy: deny by default, typed fields, forbidden effects, tier gate', () => {
  const policy = defineToolPolicy([
    { name: 'get_board', effect: 'read', fields: { date: 'string' }, required: ['date'] },
    { name: 'convert_slip', effect: 'write', minTier: 'odogwu', fields: { slipId: 'string', legs: 'string[]' }, required: ['slipId'] },
    { name: 'place_bet', effect: 'stake', fields: { slipId: 'string' } },
    { name: 'charge_card', effect: 'money', fields: {} },
  ]);
  const pro = { id: 'u1', tier: 'odogwu' };
  assert.equal(authorizeToolCall(policy, { tool: 'get_board', args: { date: '2026-12-15' } }).allowed, true);
  assert.deepEqual(authorizeToolCall(policy, { tool: 'invented_tool', args: {} }).reasons, ['unknown_tool']);
  assert.deepEqual(authorizeToolCall(policy, { tool: 'place_bet', args: { slipId: 's1' }, principal: pro }).reasons, ['forbidden_effect:stake']);
  assert.deepEqual(authorizeToolCall(policy, { tool: 'charge_card', args: {}, principal: pro }).reasons, ['forbidden_effect:money']);
  assert.ok(authorizeToolCall(policy, { tool: 'get_board', args: { date: 'x', admin: true } }).reasons.includes('undeclared_field:admin'));
  assert.ok(authorizeToolCall(policy, { tool: 'get_board', args: { date: 20261215 } }).reasons.includes('bad_type:date'));
  assert.ok(authorizeToolCall(policy, { tool: 'get_board', args: {} }).reasons.includes('missing_required:date'));
  assert.ok(authorizeToolCall(policy, { tool: 'convert_slip', args: { slipId: 's1' } }).reasons.includes('principal_required'));
  assert.ok(authorizeToolCall(policy, { tool: 'convert_slip', args: { slipId: 's1' }, principal: { id: 'u2', tier: 'jjc' } }).reasons.includes('tier_required:odogwu'));
  assert.equal(authorizeToolCall(policy, { tool: 'convert_slip', args: { slipId: 's1', legs: ['a'] }, principal: pro }).allowed, true);
  assert.throws(() => defineToolPolicy([{ name: 'x', effect: 'read', fields: { apiKey: 'string' } }]), /credential field/);
  assert.throws(() => defineToolPolicy([{ name: 'x', effect: 'read', fields: { a: 'object' } }]), /unknown type/);
});
