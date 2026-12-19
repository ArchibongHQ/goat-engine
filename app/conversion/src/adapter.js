// Bookmaker adapter registry.
// No accounts, no credentials, logged-out only. Local stub
// adapters register as before. A phase1-logged-out adapter
// registers only for a bookmaker on the explicit allowlist
// below: MSport and Bangbet, the two routes proven 20 of 20
// exact both directions with parsed reload odds. Every other
// book is refused at registration until its own proof and a
// deliberate allowlist change. Registration is caller opt-in:
// nothing here registers a live adapter by itself, and live
// use stays gated on counsel and terms clearance.

export function createLocalStubAdapter({ bookmaker, availableMarkets = [], ...rest }) {
  if ('credentials' in rest || 'password' in rest || 'session' in rest) {
    throw new Error('adapters must never carry credentials (logged-out only)');
  }
  if (typeof bookmaker !== 'string' || !bookmaker) throw new Error('adapter bookmaker required');
  const markets = new Set(availableMarkets);
  return Object.freeze({
    bookmaker,
    kind: 'local-stub',
    authMode: 'logged-out',
    // Local, in-memory only: reports whether the mapped market exists
    // in the stub catalogue. Never fabricates a booking code.
    async convertLeg({ targetMarket }) {
      if (!markets.has(targetMarket)) return { ok: false, flags: ['market-unavailable'] };
      return { ok: true, flags: [] };
    },
  });
}

export const PHASE1_PRICE_ALLOWLIST = Object.freeze(['MSport', 'Bangbet']);

export function createAdapterRegistry() {
  const adapters = new Map();
  return {
    register(adapter) {
      if (!adapter || typeof adapter.bookmaker !== 'string') throw new Error('adapter bookmaker required');
      const allowlisted = adapter.kind === 'phase1-logged-out'
        && PHASE1_PRICE_ALLOWLIST.includes(adapter.bookmaker);
      if (adapter.kind !== 'local-stub' && !allowlisted) {
        throw new Error('adapter refused: local-stub, or phase1-logged-out '
          + `on the allowlist (${PHASE1_PRICE_ALLOWLIST.join(', ')}) only`);
      }
      if (adapter.authMode !== 'logged-out') throw new Error('adapters must be logged-out');
      if ('credentials' in adapter || 'password' in adapter
        || 'session' in adapter || 'stake' in adapter) {
        throw new Error('adapters must never carry credentials or a stake');
      }
      if (typeof adapter.convertLeg !== 'function') throw new Error('adapter convertLeg required');
      if (adapters.has(adapter.bookmaker)) throw new Error(`adapter already registered: ${adapter.bookmaker}`);
      adapters.set(adapter.bookmaker, adapter);
      return adapter;
    },
    get(bookmaker) { return adapters.get(bookmaker) ?? null; },
    list() { return [...adapters.keys()]; },
  };
}
