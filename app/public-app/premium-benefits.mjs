// Premium (Odogwu) benefits wiring. The persisted entitlement in the
// billing store is the only authority: freeze pauses that entitlement
// clock, merch claims and fulfilment are recorded beside it, ads
// serving reads it, and Team Special copies booked board categories
// for premium users only. No pick, code or benefit is invented here;
// a withheld or empty board yields an empty Team Special, named.
import { getTierPolicy, freezeDecision } from '../backend/chat-tiers/index.js';
import { CATEGORY_DEFS, rowFeelingClaim } from '../board-product/src/index.js';

const DAY_MS = 24 * 3600e3;
// Board categories eligible for Team Special: booked clean categories
// only. Lottery and Feeling Lucky never enter, by name.
const TEAM_SPECIAL_ALLOW = new Set(CATEGORY_DEFS.map((c) => c.category)
  .filter((c) => c !== 'lottery_ticket')); // rule-map: D34 effect=filter

export function createPremiumBenefits({ db, now = () => Date.now() } = {}) {
  if (!db?.data) throw new TypeError('premium benefits need the billing store');
  db.data.premiumBenefits ??= [];
  const entitlement = (userId) =>
    (db.data.entitlements || []).find((e) => e.userId === userId) || null;
  const record = (userId) => {
    const ref = entitlement(userId)?.reference ?? null;
    let r = db.data.premiumBenefits.find((x) => x.userId === userId);
    if (!r) { r = { userId, entitlementReference: ref, freezeDaysUsed: 0,
        merch: null, frozenUntil: null };
      db.data.premiumBenefits.push(r); }
    if (r.entitlementReference !== ref) {
      r.entitlementReference = ref; r.freezeDaysUsed = 0;
      r.merch = null; r.frozenUntil = null;
    }
    return r;
  };
  const isFrozen = (userId) => {
    const r = db.data.premiumBenefits.find((x) => x.userId === userId);
    return Boolean(r?.frozenUntil && now() < r.frozenUntil);
  };
  function entitlementState(userId) {
    const e = entitlement(userId);
    if (!e) return { status: 'none', entitlement: null };
    let policy;
    try { policy = getTierPolicy(e.tier); }
    catch { return { status: 'expired', entitlement: e, reason: 'unknown_tier' }; }
    const t = now();
    if (t < e.expiresAt) return { status: 'active', entitlement: e, policy };
    const graceEndsAt = e.expiresAt + policy.benefits.graceDays * DAY_MS;
    if (policy.benefits.graceDays > 0 && t < graceEndsAt)
      return { status: 'grace', entitlement: e, policy, graceEndsAt };
    return { status: 'expired', entitlement: e, policy };
  }
  const livePremium = (userId, flag = 'teamSpecial') => {
    if (isFrozen(userId)) return null;
    const s = entitlementState(userId);
    return ['active', 'grace'].includes(s.status) && s.policy?.benefits[flag]
      ? s : null;
  };
  return {
    entitlementState,
    isFrozen,
    // Freeze: extend the persisted expiry by the frozen days, capped
    // in total by the tier maximum. The clock pause is the extension;
    // there is no separate timer to drift from the store.
    freeze({ userId, days } = {}) {
      const s = entitlementState(userId);
      if (s.status !== 'active')
        return { ok: false, reason: 'freeze_requires_active_entitlement' };
      if (isFrozen(userId)) return { ok: false, reason: 'already_frozen' };
      // Refusals must not create or reset a benefit record. Read the
      // used days for this exact entitlement first, then create the
      // record only after the freeze decision allows the change.
      const existing = db.data.premiumBenefits.find((x) => x.userId === userId);
      const freezeDaysUsed = existing
        && existing.entitlementReference === s.entitlement.reference
        ? existing.freezeDaysUsed || 0 : 0;
      const decision = freezeDecision({ tier: s.entitlement.tier,
        requestedDays: freezeDaysUsed + (Number.isInteger(days) ? days : 0) });
      if (!Number.isInteger(days) || days < 1 || !decision.allowed)
        return { ok: false, reason: 'freeze_not_in_tier_or_over_max',
          maxDays: s.policy.benefits.freezeMaxDays, freezeDaysUsed };
      const r = record(userId);
      // Pause, not extension: expiry moves by the frozen days and
      // access is suspended until frozenUntil, so active days bought
      // stay exactly the days paid for.
      s.entitlement.expiresAt += days * DAY_MS;
      r.freezeDaysUsed = (r.freezeDaysUsed || 0) + days;
      r.frozenAt = now();
      r.frozenUntil = now() + days * DAY_MS;
      db.audit?.('premium.freeze', { userId, days }, now());
      db.save();
      return { ok: true, days, freezeDaysUsed: r.freezeDaysUsed,
        expiresAt: s.entitlement.expiresAt };
    },
    claimMerch({ userId, size = null } = {}) {
      if (size !== null && (typeof size !== 'string' || size.length > 16)) // rule-map: D34 effect=cap
        return { ok: false, reason: 'merch_size_invalid' };
      if (!livePremium(userId, 'freeMerch')) return { ok: false, reason: 'merch_premium_only' };
      const r = record(userId);
      if (r.merch) return { ok: false, reason: 'merch_already_claimed', merch: r.merch };
      r.merch = { status: 'pending_fulfilment', size,
        entitlementReference: entitlement(userId).reference ?? null, claimedAt: now() };
      db.audit?.('premium.merch_claimed', { userId }, now());
      db.save();
      return { ok: true, merch: r.merch };
    },
    fulfilMerch({ userId, trackingRef, actorUserId = null } = {}) {
      const r = db.data.premiumBenefits.find((x) => x.userId === userId);
      if (!r?.merch) return { ok: false, reason: 'merch_not_claimed' };
      if (r.merch.status === 'fulfilled')
        return { ok: false, reason: 'merch_already_fulfilled', merch: r.merch };
      if (typeof trackingRef !== 'string' || !trackingRef || trackingRef.length > 128) // rule-map: D34 effect=cap
        return { ok: false, reason: 'tracking_ref_required' };
      r.merch = { ...r.merch, status: 'fulfilled', trackingRef, fulfilledAt: now() };
      db.audit?.('premium.merch_fulfilled', { userId, actorUserId }, now());
      db.save();
      return { ok: true, merch: r.merch };
    },
    // Ads consumer: only a live premium entitlement removes ads.
    adsFor(userId) {
      return livePremium(userId, 'adsRemoved')
        ? { serveAds: false, reason: 'premium_ads_removed' }
        : { serveAds: true, reason: 'ads_served' };
    },
    // Team Special producer: copies booked clean board categories
    // verbatim. Nothing is selected, ranked or invented here.
    teamSpecial({ userId, board } = {}) {
      if (!livePremium(userId))
        return { ok: false, reason: 'team_special_premium_only', picks: [] };
      if (!board || board.status !== 'published' || !Array.isArray(board.slips))
        return { ok: true, status: 'empty', reason: 'no_published_board', picks: [] };
      const picks = board.slips
        .filter((s) => s?.code && s.status === 'booked' // rule-map: D34 effect=filter
          && !rowFeelingClaim(s)
          && TEAM_SPECIAL_ALLOW.has(s.category))
        .map((s) => ({ category: s.category, name: s.name, code: s.code,
          legs: s.legs ?? null, combinedOdds: s.combinedOdds ?? null,
          source: 'board_category' }));
      return { ok: true, status: picks.length ? 'published' : 'empty',
        date: board.date ?? null, picks,
        note: 'Team Special copies booked board categories only. Empty ships empty, never padded.' };
    },
  };
}
