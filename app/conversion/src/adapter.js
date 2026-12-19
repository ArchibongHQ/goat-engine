// Bookmaker adapter registry (local stub only).
// Phase 1 foundations: no live bookmaker calls, no accounts, no
// credentials. Adapters must declare kind 'local-stub' and
// authMode 'logged-out'; anything else is refused at registration.
// Live adapters are a later phase, gated on counsel/ToS clearance,
// and must stay logged-out with human pace (see docs/DESIGN.md).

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
    // Price capture contract: a real adapter may also return
    // price { odds, capturedAt } for the leg. The stub captures
    // nothing, so conversion results honestly carry no price
    // until a gated live adapter supplies a real capture.
    async convertLeg({ targetMarket }) {
      if (!markets.has(targetMarket)) return { ok: false, flags: ['market-unavailable'] };
      return { ok: true, flags: [] };
    },
  });
}

export function createAdapterRegistry() {
  const adapters = new Map();
  return {
    register(adapter) {
      if (!adapter || typeof adapter.bookmaker !== 'string') throw new Error('adapter bookmaker required');
      if (adapter.kind !== 'local-stub') throw new Error('only local-stub adapters in foundations phase (no live bookmaker calls)');
      if (adapter.authMode !== 'logged-out') throw new Error('adapters must be logged-out');
      if ('credentials' in adapter) throw new Error('adapters must never carry credentials');
      if (typeof adapter.convertLeg !== 'function') throw new Error('adapter convertLeg required');
      if (adapters.has(adapter.bookmaker)) throw new Error(`adapter already registered: ${adapter.bookmaker}`);
      adapters.set(adapter.bookmaker, adapter);
      return adapter;
    },
    get(bookmaker) { return adapters.get(bookmaker) ?? null; },
    list() { return [...adapters.keys()]; },
  };
}
