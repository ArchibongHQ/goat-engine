// Single pricing registry: the one expected matrix every pricing surface
// is judged against cell for cell (chat tiers, payments plans, billing
// checkout gate, auth tier list). Surfaces keep their own homes; this
// module binds them so drift fails by named cell instead of shipping.
//
// Authority: coordinator defaults under Peter's 10:27am Nigerian time
// 1 January 2027 "decide and proceed" delegation. Reversible by Peter in
// exact words at any time. Never recorded as Peter approval.
//
// Defaults pinned here: tier names ship JJC, Obong Owo and Odogwu with
// Pro and Premium internal labels only; JJC converts one code a day and
// may not book; every paid tier sees all 63 board categories and codes;
// referral give 3 get 3; cross-midnight quota refund capped at the
// printed daily limit; claimed Premium benefits are grace, freeze and
// ads removed only until merch and team special fulfilment are proven;
// support and Free Trial challenge are practice only with no prizes.
// No tier is unlimited. Quotas reset at Lagos midnight. Feeling Lucky
// is WhatsApp only and appears in no tier row. Payment provider names
// belong on the payment page only, so none appear here.

const SECOND_MS = 1_000;
const HOUR_MS = 60 * 60 * SECOND_MS;

function freezeTier(tier) {
  for (const plan of tier.plans) Object.freeze(plan);
  Object.freeze(tier.plans);
  Object.freeze(tier.capabilities);
  Object.freeze(tier.quotas);
  Object.freeze(tier.support);
  Object.freeze(tier.benefits);
  Object.freeze(tier.boardAccess);
  Object.freeze(tier.claimedBenefits);
  return Object.freeze(tier);
}

export const PRICING_REGISTRY = Object.freeze({
  authority: 'coordinator-defaults-reversible-by-peter',
  currency: 'NGN',
  quotaReset: 'Africa/Lagos midnight',
  crossMidnightRefundCap: 'printed-daily-limit',
  referral: Object.freeze({ giveDays: 3, getDays: 3 }),
  feelingLucky: 'whatsapp-only-not-a-tier-row',
  trialChallenge: Object.freeze({ practiceOnly: true, prizes: false }),
  supportPracticeOnly: true,
  tiers: Object.freeze({
    'free-trial': freezeTier({
      id: 'free-trial',
      displayName: 'Free Trial',
      internalLabel: null,
      plans: [{ days: 0, priceNgn: 0 }],
      delayMs: null,
      chatEnabled: false,
      capabilities: { chat: false, analyse: false, convert: false, book: false },
      quotas: { queriesPerDay: 0, conversionsPerDay: 0 },
      support: { acknowledgementMs: null, responseWindowMs: null },
      benefits: { graceDays: 0, freezeMaxDays: 0, freeMerch: false, adsRemoved: false, teamSpecial: false },
      claimedBenefits: [],
      boardAccess: { categories: 0, revealedSlip: 'next-day-3-odds-code-once-ever' },
    }),
    jjc: freezeTier({
      id: 'jjc',
      displayName: 'JJC',
      internalLabel: null,
      plans: [{ days: 1, priceNgn: 200 }],
      delayMs: 60 * SECOND_MS,
      chatEnabled: true,
      capabilities: { chat: true, analyse: true, convert: true, book: false },
      quotas: { queriesPerDay: 10, conversionsPerDay: 1 },
      support: { acknowledgementMs: null, responseWindowMs: null },
      benefits: { graceDays: 0, freezeMaxDays: 0, freeMerch: false, adsRemoved: false, teamSpecial: false },
      claimedBenefits: [],
      boardAccess: { categories: 63, revealedSlip: null },
    }),
    'obong-owo': freezeTier({
      id: 'obong-owo',
      displayName: 'Obong Owo',
      internalLabel: 'Pro',
      plans: [
        { days: 7, priceNgn: 1899 },
        { days: 30, priceNgn: 5999 },
      ],
      delayMs: 10 * SECOND_MS,
      chatEnabled: true,
      capabilities: { chat: true, analyse: true, convert: true, book: true },
      quotas: { queriesPerDay: 50, conversionsPerDay: 10 },
      support: { acknowledgementMs: 0, responseWindowMs: 4 * HOUR_MS },
      benefits: { graceDays: 0, freezeMaxDays: 0, freeMerch: false, adsRemoved: false, teamSpecial: false },
      claimedBenefits: [],
      boardAccess: { categories: 63, revealedSlip: null },
    }),
    odogwu: freezeTier({
      id: 'odogwu',
      displayName: 'Odogwu',
      internalLabel: 'Premium',
      plans: [
        { days: 1, priceNgn: 599 },
        { days: 7, priceNgn: 3499 },
        { days: 30, priceNgn: 9999 },
      ],
      delayMs: 0,
      chatEnabled: true,
      capabilities: { chat: true, analyse: true, convert: true, book: true },
      quotas: { queriesPerDay: 200, conversionsPerDay: 50 },
      support: { acknowledgementMs: 0, responseWindowMs: 0 },
      benefits: { graceDays: 2, freezeMaxDays: 30, freeMerch: true, adsRemoved: true, teamSpecial: true },
      // Merch and team special exist in code but have no proven
      // fulfilment process, so they are not claimed benefits.
      claimedBenefits: ['grace', 'freeze', 'adsRemoved'],
      boardAccess: { categories: 63, revealedSlip: null },
    }),
  }),
});

// Display names compare without diacritics: the chat surface ships the
// accented spellings of the same names.
function plainName(name) {
  return typeof name === 'string'
    ? name.normalize('NFD').replace(/[\u0300-\u036f]/g, '')
    : name;
}

function sameValue(a, b) {
  if (Object.is(a, b)) return true;
  if (typeof a !== 'object' || typeof b !== 'object' || a === null || b === null) return false;
  if (Array.isArray(a) !== Array.isArray(b)) return false;
  if (Object.getPrototypeOf(a) !== Object.getPrototypeOf(b)) return false;
  const keysA = Reflect.ownKeys(a);
  const keysB = Reflect.ownKeys(b);
  return keysA.length === keysB.length
    && keysA.every((key) => keysB.includes(key) && sameValue(a[key], b[key]));
}

// Judge normalised surfaces against a registry. Returns one mismatch per
// drifted cell, each naming cell, surface, expected and found. An empty
// list means every bound surface agrees cell for cell, including exact
// key sets, so an added row such as a Feeling Lucky tier row refuses.
// Bound surfaces: chat tiers, payments plans by plan identity, billing
// checkout gate, auth tier list. Copy surfaces with no code home yet
// (referral give 3 get 3, Lagos midnight reset, refund cap, 63 board
// categories, claimed benefits wording) are pinned in the registry and
// named open in the lane record until a surface exists to bind.
export function comparePricingSurfaces(registry, surfaces) {
  const mismatches = [];
  const check = (cell, surface, expected, found) => {
    if (!sameValue(expected, found)) mismatches.push({ cell, surface, expected, found });
  };
  const keySet = (cell, surface, expectedKeys, obj) => {
    check(cell, surface, [...expectedKeys].sort(), Reflect.ownKeys(obj ?? {}).map(String).sort());
    const proto = obj ? Object.getPrototypeOf(obj) : null;
    check(`${cell}.prototype`, surface, 'plain', proto === Object.prototype || proto === null ? 'plain' : 'inherited');
  };

  keySet('tierRows', 'chat-tiers', Object.keys(registry.tiers), surfaces.chat);
  const expectedPlanIds = [];
  for (const tier of Object.values(registry.tiers)) {
    for (const plan of tier.plans.filter((pl) => pl.priceNgn > 0)) {
      expectedPlanIds.push(`${tier.id.replaceAll('-', '_')}_${plan.days}d`);
    }
  }
  keySet('planRows', 'payments', expectedPlanIds, surfaces.payments);

  for (const tier of Object.values(registry.tiers)) {
    const chat = surfaces.chat?.[tier.id];
    if (!chat) {
      mismatches.push({ cell: `${tier.id}.row`, surface: 'chat-tiers', expected: 'present', found: 'missing' });
      continue;
    }
    keySet(`${tier.id}.keys`, 'chat-tiers',
      ['id', 'displayName', 'chatEnabled', 'delayMs', 'capabilities', 'quotas', 'support', 'benefits'], chat);
    check(`${tier.id}.id`, 'chat-tiers', tier.id, chat.id);
    check(`${tier.id}.displayName`, 'chat-tiers', tier.displayName, plainName(chat.displayName));
    check(`${tier.id}.chatEnabled`, 'chat-tiers', tier.chatEnabled, chat.chatEnabled);
    check(`${tier.id}.delayMs`, 'chat-tiers', tier.delayMs, chat.delayMs);
    for (const group of ['capabilities', 'quotas', 'support', 'benefits']) {
      keySet(`${tier.id}.${group}.keys`, 'chat-tiers', Object.keys(tier[group]), chat[group]);
      for (const key of Object.keys(tier[group])) {
        check(`${tier.id}.${group}.${key}`, 'chat-tiers', tier[group][key], chat[group]?.[key]);
      }
    }

    const paymentKey = tier.id.replaceAll('-', '_');
    const paidPlans = tier.plans.filter((plan) => plan.priceNgn > 0);
    for (const plan of paidPlans) {
      const planId = `${paymentKey}_${plan.days}d`;
      check(`${tier.id}.plans.${planId}`, 'payments',
        { tier: paymentKey, days: plan.days, priceNgn: plan.priceNgn },
        surfaces.payments?.[planId]);
    }

    // Billing gate: every registry price accepted; one naira either
    // side, every other tier price, and a paid free trial refused with
    // the price mismatch reason. Fresh probe per call, so the comparator
    // is idempotent.
    if (typeof surfaces.billingProbe !== 'function') {
      mismatches.push({ cell: `${tier.id}.billing.probe`, surface: 'billing', expected: 'function', found: typeof surfaces.billingProbe });
    } else {
      const allPrices = Object.values(registry.tiers)
        .flatMap((t) => t.plans.filter((pl) => pl.priceNgn > 0).map((pl) => pl.priceNgn));
      for (const plan of paidPlans) {
        check(`${tier.id}.billing.${plan.days}d.accept`, 'billing', true,
          surfaces.billingProbe(paymentKey, plan.priceNgn)?.ok);
        check(`${tier.id}.billing.${plan.days}d.refuse.0`, 'billing', false,
          surfaces.billingProbe(paymentKey, 0)?.ok);
        for (const wrong of new Set([plan.priceNgn + 1, plan.priceNgn - 1,
          ...allPrices.filter((price) => !paidPlans.some((pl) => pl.priceNgn === price))])) {
          const probe = surfaces.billingProbe(paymentKey, wrong);
          check(`${tier.id}.billing.${plan.days}d.refuse.${wrong}`, 'billing',
            'plan_price_mismatch', probe?.ok ? 'accepted' : probe?.reason);
        }
      }
      if (paidPlans.length === 0) {
        for (const price of allPrices) {
          check(`${tier.id}.billing.paid.refuse.${price}`, 'billing', false,
            surfaces.billingProbe(paymentKey, price)?.ok);
        }
      }
    }
  }

  const expectedAuth = Object.keys(registry.tiers).map((id) => id.replaceAll('-', '_'));
  check('tierOrder', 'auth', expectedAuth, surfaces.authTiers);
  return mismatches;
}
