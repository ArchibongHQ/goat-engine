import assert from 'node:assert/strict';
import { test } from 'node:test';

import { PRICING_REGISTRY, comparePricingSurfaces } from './index.js';
import { TIERS as CHAT_TIERS } from '../chat-tiers/index.js';
import { PLANS as PAYMENT_PLANS } from '../../packages/payments/src/index.js';
import { createBillingStub } from '../platform/src/billing.js';
import { TIERS as AUTH_TIERS } from '../platform/src/auth.js';

// Normalise every live surface into the registry shape so the comparator
// can judge cell for cell. Billing has no exported table, so it is probed
// through its own checkout gate: a registry price must be accepted and
// one naira either side must be refused.
function liveSurfaces() {
  const chat = {};
  const expectKeys = (obj, keys, where) => {
    const found = Reflect.ownKeys(obj).map(String).sort();
    if (JSON.stringify(found) !== JSON.stringify([...keys].sort())) {
      throw new Error(`unexpected keys on ${where}: ${found.join(',')}`);
    }
    const proto = Object.getPrototypeOf(obj);
    if (proto !== Object.prototype && proto !== null) {
      throw new Error(`unexpected prototype on ${where}`);
    }
  };
  expectKeys(CHAT_TIERS, ['free-trial', 'jjc', 'obong-owo', 'odogwu'], 'chat tiers container');
  expectKeys(PAYMENT_PLANS, ['jjc_1d', 'obong_owo_7d', 'obong_owo_30d', 'odogwu_1d', 'odogwu_7d', 'odogwu_30d'], 'payments container');
  for (const [id, policy] of Object.entries(CHAT_TIERS)) {
    expectKeys(policy, ['id', 'displayName', 'chat', 'capabilities', 'support', 'quotas', 'benefits'], `chat policy ${id}`);
    expectKeys(policy.chat, ['enabled', 'delayMs'], `chat policy ${id}.chat`);
    chat[id] = {
      id: policy.id,
      displayName: policy.displayName,
      chatEnabled: policy.chat.enabled,
      delayMs: policy.chat.delayMs,
      capabilities: policy.capabilities,
      quotas: policy.quotas,
      support: policy.support,
      benefits: policy.benefits,
    };
  }
  const payments = {};
  for (const [planId, plan] of Object.entries(PAYMENT_PLANS)) {
    expectKeys(plan, ['tier', 'days', 'amountNGN'], `payment plan ${planId}`);
    payments[planId] = { tier: plan.tier, days: plan.days, priceNgn: plan.amountNGN };
  }
  // Fresh stub per probe so repeated comparisons stay idempotent.
  const billingProbe = (tierKey, priceNgn) =>
    createBillingStub().startCheckout({
      userId: 'probe',
      tier: tierKey,
      reference: 'probe',
      amountMinor: priceNgn * 100,
    });
  return { chat, payments, billingProbe, authTiers: AUTH_TIERS };
}

test('registry binds every live surface cell for cell', () => {
  const mismatches = comparePricingSurfaces(PRICING_REGISTRY, liveSurfaces());
  assert.deepEqual(mismatches, [], mismatches.map((m) =>
    `${m.cell} on ${m.surface}: expected ${JSON.stringify(m.expected)}, found ${JSON.stringify(m.found)}`).join('\n'));
});

test('coordinator defaults are pinned and reversible, never Peter approval', () => {
  assert.equal(PRICING_REGISTRY.authority, 'coordinator-defaults-reversible-by-peter');
  assert.equal(PRICING_REGISTRY.referral.giveDays, 3);
  assert.equal(PRICING_REGISTRY.referral.getDays, 3);
  assert.equal(PRICING_REGISTRY.quotaReset, 'Africa/Lagos midnight');
  assert.equal(PRICING_REGISTRY.crossMidnightRefundCap, 'printed-daily-limit');
  assert.equal(PRICING_REGISTRY.feelingLucky, 'whatsapp-only-not-a-tier-row');
  for (const tier of Object.values(PRICING_REGISTRY.tiers)) {
    assert.notEqual(tier.quotas.queriesPerDay, Infinity);
    assert.notEqual(tier.quotas.conversionsPerDay, Infinity);
    if (tier.id !== 'free-trial') assert.equal(tier.boardAccess.categories, 63);
  }
  const odogwu = PRICING_REGISTRY.tiers.odogwu;
  assert.deepEqual(odogwu.claimedBenefits, ['grace', 'freeze', 'adsRemoved']);
  assert.equal(PRICING_REGISTRY.trialChallenge.prizes, false);
});

// Mutation discipline: one mutant at a time against the comparator, each
// must be killed with a mismatch naming cell, surface, expected and found.
const MUTANTS = [
  ['price up 1 naira', (r) => { r.tiers.jjc.plans[0].priceNgn += 1; }],
  ['price down 1 naira', (r) => { r.tiers.odogwu.plans[2].priceNgn -= 1; }],
  ['quota by 1', (r) => { r.tiers['obong-owo'].quotas.queriesPerDay += 1; }],
  ['conversion quota by 1', (r) => { r.tiers.jjc.quotas.conversionsPerDay += 1; }],
  ['delay change', (r) => { r.tiers.jjc.delayMs = 30_000; }],
  ['capability flip book', (r) => { r.tiers.jjc.capabilities.book = true; }],
  ['capability flip convert', (r) => { r.tiers.jjc.capabilities.convert = false; }],
  ['rename Pro over Obong Owo', (r) => { r.tiers['obong-owo'].displayName = 'Pro'; }],
  ['rename Premium over Odogwu', (r) => { r.tiers.odogwu.displayName = 'Premium'; }],
  ['duration change', (r) => { r.tiers['obong-owo'].plans[0].days = 8; }],
  ['support window change', (r) => { r.tiers['obong-owo'].support.responseWindowMs = 0; }],
  ['grace change', (r) => { r.tiers.odogwu.benefits.graceDays = 0; }],
];

for (const [name, mutate] of MUTANTS) {
  test(`mutant killed: ${name}`, () => {
    const mutant = structuredClone(PRICING_REGISTRY);
    mutate(mutant);
    const mismatches = comparePricingSurfaces(mutant, liveSurfaces());
    assert.ok(mismatches.length > 0, `survivor: ${name}`);
    for (const m of mismatches) {
      assert.ok(m.cell && m.surface && 'expected' in m && 'found' in m,
        `mismatch must name cell, surface, expected, found: ${JSON.stringify(m)}`);
    }
  });
}

test('surface mutant killed: Feeling Lucky tier row added', () => {
  const surfaces = liveSurfaces();
  surfaces.chat['feeling-lucky'] = { id: 'feeling-lucky' };
  assert.ok(comparePricingSurfaces(PRICING_REGISTRY, surfaces).length > 0);
});

test('surface mutant killed: extra payments plan added', () => {
  const surfaces = liveSurfaces();
  surfaces.payments.premium_30d = { tier: 'premium', days: 30, priceNgn: 1 };
  assert.ok(comparePricingSurfaces(PRICING_REGISTRY, surfaces).length > 0);
});

test('surface mutant killed: swapped plan identity', () => {
  const surfaces = liveSurfaces();
  const a = surfaces.payments.obong_owo_7d;
  surfaces.payments.obong_owo_7d = surfaces.payments.obong_owo_30d;
  surfaces.payments.obong_owo_30d = a;
  assert.ok(comparePricingSurfaces(PRICING_REGISTRY, surfaces).length > 0);
});

test('surface mutant killed: NaN delay and flipped chat enabled', () => {
  const surfaces = liveSurfaces();
  surfaces.chat['free-trial'].delayMs = NaN;
  surfaces.chat.jjc.chatEnabled = false;
  assert.ok(comparePricingSurfaces(PRICING_REGISTRY, surfaces).length >= 2);
});

test('surface mutant killed: billing probe omitted', () => {
  const surfaces = liveSurfaces();
  delete surfaces.billingProbe;
  assert.ok(comparePricingSurfaces(PRICING_REGISTRY, surfaces).length > 0);
});

test('surface mutant killed: extra chat tier cell and symbol key', () => {
  const surfaces = liveSurfaces();
  surfaces.chat.jjc.unlimited = true;
  surfaces.chat.odogwu.quotas = { ...surfaces.chat.odogwu.quotas, [Symbol('extra')]: 1 };
  assert.ok(comparePricingSurfaces(PRICING_REGISTRY, surfaces).length >= 2);
});

test('surface mutant killed: auth tiers as plain object', () => {
  const surfaces = liveSurfaces();
  surfaces.authTiers = { 0: 'free_trial', 1: 'jjc', 2: 'obong_owo', 3: 'odogwu' };
  assert.ok(comparePricingSurfaces(PRICING_REGISTRY, surfaces).length > 0);
});

test('surface mutant killed: Date payments row and inherited quota cell', () => {
  const surfaces = liveSurfaces();
  const row = new Date(0);
  Object.assign(row, surfaces.payments.jjc_1d);
  surfaces.payments.jjc_1d = row;
  surfaces.chat.jjc.quotas = Object.assign(Object.create({ unlimited: true }), surfaces.chat.jjc.quotas);
  assert.ok(comparePricingSurfaces(PRICING_REGISTRY, surfaces).length >= 2);
});

test('surface mutant killed: billing probe returning null', () => {
  const surfaces = liveSurfaces();
  surfaces.billingProbe = () => null;
  assert.ok(comparePricingSurfaces(PRICING_REGISTRY, surfaces).length > 0);
});

test('surface mutant killed: inherited payments plan row at source', () => {
  const proto = Object.getPrototypeOf(PAYMENT_PLANS);
  try {
    Object.setPrototypeOf(PAYMENT_PLANS, { feeling_lucky_1d: { tier: 'feeling_lucky', days: 1, priceNgn: 1 } });
    assert.throws(() => liveSurfaces(), /unexpected prototype/);
  } finally {
    Object.setPrototypeOf(PAYMENT_PLANS, proto);
  }
});
