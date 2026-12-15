// Billing entitlement stub. Success is webhook-only: a client return,
// callback claim, or checkout start never grants entitlement. Only a
// signature-verified charge.success webhook matching the pending checkout
// (reference, amount, currency) grants it, and replays are idempotent.
// Signature verification is injected; the default fails closed.
import { TIERS } from './auth.js';

export function createBillingStub({ verifyWebhookSignature = () => false, periodMs = 30 * 24 * 60 * 60_000 } = {}) {
  const checkouts = new Map();   // reference -> checkout
  const entitlements = new Map(); // userId -> entitlement
  const seenEvents = new Set();
  const PLANS = { jjc:[20000], obong_owo:[189900,599900], odogwu:[59900,349900,999900], free_trial:[0] };

  return {
    startCheckout({ userId, tier, reference, amountMinor, currency = 'NGN', rail = 'local', now } = {}) {
      if (!userId || !reference) return { ok: false, reason: 'missing_user_or_reference' };
      if (!TIERS.includes(tier)) return { ok: false, reason: 'unknown_tier' };
      if (!Number.isInteger(amountMinor) || amountMinor <= 0) return { ok: false, reason: 'bad_amount' };
      if (!PLANS[tier].includes(amountMinor) || currency !== 'NGN') return { ok:false, reason:'plan_price_mismatch' };
      if (tier==='jjc' && rail!=='local') return { ok:false, reason:'jjc_local_rails_only' };
      if (tier==='jjc' && Number.isFinite(now) && [...checkouts.values()].some(c=>c.userId===userId&&c.tier==='jjc'&&Number.isFinite(c.createdAt)&&now-c.createdAt<7*24*60*60_000)) return { ok:false, reason:'jjc_once_per_7_days' };
      if (checkouts.has(reference)) return { ok: false, reason: 'duplicate_reference' };
      const checkout = Object.freeze({ userId, tier, reference, amountMinor, currency, status: 'pending', rail, createdAt: now });
      checkouts.set(reference, checkout);
      return { ok: true, checkout, entitlementGranted: false };
    },

    // The browser coming back saying "paid" proves nothing.
    confirmFromClient() {
      return { ok: false, reason: 'webhook_only', entitlementGranted: false };
    },

    handleWebhook(event = {}) {
      if (!verifyWebhookSignature(event)) return { ok: false, reason: 'bad_signature', entitlementGranted: false };
      if (!event.id) return { ok: false, reason: 'missing_event_id', entitlementGranted: false };
      if (seenEvents.has(event.id)) return { ok: true, deduped: true, entitlementGranted: false };
      const checkout = checkouts.get(event.reference);
      if (!checkout) return { ok: false, reason: 'unknown_reference', entitlementGranted: false };
      if (event.type !== 'charge.success' || event.status !== 'success') {
        seenEvents.add(event.id);
        checkouts.set(event.reference, Object.freeze({ ...checkout, status: 'failed' }));
        return { ok: false, reason: 'not_a_successful_charge', entitlementGranted: false };
      }
      if (event.amountMinor !== checkout.amountMinor || (event.currency ?? 'NGN') !== checkout.currency)
        return { ok: false, reason: 'amount_or_currency_mismatch', entitlementGranted: false };
      if (!Number.isFinite(event.occurredAt)) return { ok: false, reason: 'missing_occurred_at', entitlementGranted: false };
      seenEvents.add(event.id);
      checkouts.set(event.reference, Object.freeze({ ...checkout, status: 'paid' }));
      const entitlement = Object.freeze({
        userId: checkout.userId, tier: checkout.tier, reference: checkout.reference,
        grantedAt: event.occurredAt, expiresAt: event.occurredAt + periodMs, source: 'webhook',
      });
      entitlements.set(checkout.userId, entitlement);
      return { ok: true, entitlementGranted: true, entitlement };
    },

    getEntitlement(userId, now) {
      const e = entitlements.get(userId);
      if (!e || !Number.isFinite(now) || now >= e.expiresAt) return null;
      return e;
    },
  };
}
