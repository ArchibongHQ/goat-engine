// Shared receipt stamp bridge for MSport and Bangbet.
//
// Both books already parse a real per leg odds value on reload.
// This bridge surfaces those reloaded legs in the price shape the
// conversion service reads: price { odds, capturedAt }, where
// capturedAt is the time the load reply was received, stamped in
// sportradar-family.js from the injected clock. One mechanism for
// both books, no second stamp.
//
// Honesty rules, enforced here and in the adapter:
// - Only reloaded odds are priced. Caller supplied odds are input
//   to a create payload at most, never a capture.
// - A cache storedAt is when a result was cached, not when a price
//   was captured. A leg carrying one gets no price at all.
// - Null or invalid odds drop the price. The leg still converts.
// - No stamp means no price. The bridge never fills capturedAt
//   with now at render, cache or board time.
//
// Nothing here registers itself or calls a live book. A caller
// opts in by registering the bridge, and the registry allowlist
// in adapter.js admits MSport and Bangbet only.

import { createSportradarAdapter } from './sportradar-family.js';

export const PRICE_BRIDGE_BOOKMAKERS = Object.freeze(['MSport', 'Bangbet']);

const BOOKS = { msport: 'MSport', bangbet: 'Bangbet' };

// The one price a reloaded leg may carry, or null. The stamp must
// already sit on the leg from the receipt moment, and its odds
// must match the reloaded odds, so a caller price cannot ride in.
export function priceFromReloadedLeg(leg) {
  if (!leg || typeof leg !== 'object' || 'storedAt' in leg) return null;
  const { odds, price } = leg;
  if (typeof odds !== 'number' || !Number.isFinite(odds)
    || odds <= 1 || odds > 1000) return null;
  if (!price || typeof price !== 'object' || Array.isArray(price)
    || Object.keys(price).some((k) => !['odds', 'capturedAt'].includes(k))
    || price.odds !== odds
    || typeof price.capturedAt !== 'string'
    || !Number.isFinite(Date.parse(price.capturedAt))) return null;
  return { odds, capturedAt: new Date(price.capturedAt).toISOString() };
}

// Strip every capture shaped field a caller or a cache may have
// left on the leg, then attach the one honest price or null.
// Unpriced legs carry no odds field, so nothing reads as a price.
function bridgeLeg(leg) {
  const price = priceFromReloadedLeg(leg);
  const { storedAt, capturedAt, price: _p, odds: _o, ...rest } = leg;
  return price ? { ...rest, odds: price.odds, price }
    : { ...rest, price: null };
}

export function createPriceBridgeAdapter(book, { transport, now } = {}) {
  if (!BOOKS[book]) {
    throw new Error('price bridge is MSport and Bangbet only '
      + `(no bridge for ${book})`);
  }
  const adapter = createSportradarAdapter(book, { transport, now });
  const bridged = (result) => ({
    ...result,
    legs: (result.legs ?? []).map(bridgeLeg),
  });
  return Object.freeze({
    bookmaker: BOOKS[book],
    kind: 'phase1-logged-out',
    authMode: 'logged-out',
    canCreate: true,
    canLoad: true,
    // Slip level, because a code is created and reloaded as a
    // whole slip. Returns the verified reloaded legs with prices.
    async convertSlip(legs, opts = {}) {
      return bridged(await adapter.create(legs, opts));
    },
    async loadSlip(code) {
      return bridged(await adapter.load(code));
    },
    // The per leg service call carries no slip identity, so it
    // cannot create or reload a code honestly. Refuse plainly
    // instead of pricing from caller data or inventing a code.
    async convertLeg() {
      return { ok: false,
        flags: ['slip-identity-required', 'use-convert-slip'] };
    },
  });
}
