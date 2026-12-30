// Premium (Odogwu) benefits wiring. The persisted entitlement in the
// billing store is the only authority: freeze pauses that entitlement
// clock, merch claims and fulfilment are recorded beside it, ads
// serving reads it, and Team Special copies booked board categories
// for premium users only. No pick, code or benefit is invented here;
// a withheld or empty board yields an empty Team Special, named.
import { getTierPolicy, freezeDecision } from '../backend/chat-tiers/index.js';

const DAY_MS = 24 * 3600e3;
// Board categories eligible for Team Special: booked clean categories
// only. Lottery and Feeling Lucky never enter, by name.
const TEAM_SPECIAL_EXCLUDE = /lottery|feeling.?lucky/i;

export function createPremiumBenefits({ db, now = () => Date.now() } = {}) {
  if (!db?.data) throw new TypeError('premium benefits need the billing store');
  db.data.premiumBenefits ??= [];
  const entitlement = (userId) =>
    (db.data.entitlements || []).find((e) => e.userId === userId) || null;
  const record = (userId) => {
    let r = db.data.premiumBenefits.find((x) => x.userId === userId);
    if (!r) { r = { userId, freezeDaysUsed: 0, merch: null };
      db.data.premiumBenefits.push(r); }
    return r;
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
  const livePremium = (userId) => {
    const s = entitlementState(userId);
    return ['active', 'grace'].includes(s.status) && s.policy?.benefits.teamSpecial
      ? s : null;
  };
  return {
    entitlementState,
    // Freeze: extend the persisted expiry by the frozen days, capped
    // in total by the tier maximum. The clock pause is the extension;
    // there is no separate timer to drift from the store.
    freeze({ userId, days } = {}) {
      const s = entitlementState(userId);
      if (!['active', 'grace'].includes(s.status))
        return { ok: false, reason: 'no_live_entitlement' };
      const r = record(userId);
      const decision = freezeDecision({ tier: s.entitlement.tier,
        requestedDays: (r.freezeDaysUsed || 0) + (Number.isInteger(days) ? days : 0) });
      if (!Number.isInteger(days) || days < 1 || !decision.allowed)
        return { ok: false, reason: 'freeze_not_in_tier_or_over_max',
          maxDays: s.policy.benefits.freezeMaxDays, freezeDaysUsed: r.freezeDaysUsed || 0 };
      s.entitlement.expiresAt += days * DAY_MS;
      r.freezeDaysUsed = (r.freezeDaysUsed || 0) + days;
      r.frozenAt = now();
      db.audit?.('premium.freeze', { userId, days }, now());
      db.save();
      return { ok: true, days, freezeDaysUsed: r.freezeDaysUsed,
        expiresAt: s.entitlement.expiresAt };
    },
    claimMerch({ userId, size = null } = {}) {
      if (!livePremium(userId)) return { ok: false, reason: 'merch_premium_only' };
      const r = record(userId);
      if (r.merch) return { ok: false, reason: 'merch_already_claimed', merch: r.merch };
      r.merch = { status: 'pending_fulfilment', size,
        entitlementReference: entitlement(userId).reference ?? null, claimedAt: now() };
      db.audit?.('premium.merch_claimed', { userId }, now());
      db.save();
      return { ok: true, merch: r.merch };
    },
    fulfilMerch({ userId, trackingRef } = {}) {
      const r = db.data.premiumBenefits.find((x) => x.userId === userId);
      if (!r?.merch) return { ok: false, reason: 'merch_not_claimed' };
      if (r.merch.status === 'fulfilled')
        return { ok: false, reason: 'merch_already_fulfilled', merch: r.merch };
      if (!trackingRef) return { ok: false, reason: 'tracking_ref_required' };
      r.merch = { ...r.merch, status: 'fulfilled', trackingRef, fulfilledAt: now() };
      db.audit?.('premium.merch_fulfilled', { userId }, now());
      db.save();
      return { ok: true, merch: r.merch };
    },
    // Ads consumer: only a live premium entitlement removes ads.
    adsFor(userId) {
      const s = entitlementState(userId);
      return ['active', 'grace'].includes(s.status) && s.policy?.benefits.adsRemoved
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
        .filter((s) => s?.code && s.status === 'booked'
          && !TEAM_SPECIAL_EXCLUDE.test(`${s.category || ''} ${s.name || ''}`))
        .map((s) => ({ category: s.category, name: s.name, code: s.code,
          legs: s.legs ?? null, combinedOdds: s.combinedOdds ?? null,
          source: 'board_category' }));
      return { ok: true, status: picks.length ? 'published' : 'empty',
        date: board.date ?? null, picks,
        note: 'Team Special copies booked board categories only. Empty ships empty, never padded.' };
    },
  };
}
