// Bookmaker adapter registry (local stub only).
// Phase 1 foundations: no live bookmaker calls, no accounts, no
// credentials. Adapters must declare kind 'local-stub' and
// authMode 'logged-out'; anything else is refused at registration.
// Live adapters are a later phase, gated on counsel/ToS clearance,
// and must stay logged-out with human pace (see docs/DESIGN.md).
//
// CP-31 formal contract: every adapter carries the same six methods
// (loadCode, readSlip, searchEvents, bookCode, status, convertLeg)
// plus a capability flag for each. A flag set false means the method
// answers capability-not-available and never invents a code, a slip
// or a live result. Adding a bookmaker is one register() call with
// its own flags; no core code changes per bookmaker.

export const ADAPTER_CAPABILITIES = Object.freeze([
  'loadCode', 'readSlip', 'searchEvents', 'bookCode', 'status', 'convertLeg',
]);

const unavailable = () => ({ ok: false, code: null, legs: [], events: [], flags: ['capability-not-available'] });

function checkCapabilities(capabilities) {
  const errors = [];
  if (!capabilities || typeof capabilities !== 'object' || Array.isArray(capabilities)) {
    return ['capabilities must be an object of boolean flags'];
  }
  for (const name of ADAPTER_CAPABILITIES) {
    if (typeof capabilities[name] !== 'boolean') errors.push(`capabilities.${name} must be a boolean`);
  }
  for (const name of Object.keys(capabilities)) {
    if (!ADAPTER_CAPABILITIES.includes(name)) errors.push(`capabilities.${name} is not a contract capability`);
  }
  return errors;
}

export function validateAdapterContract(adapter) {
  const missing = [];
  const errors = [];
  if (!adapter || typeof adapter !== 'object') return { ok: false, missing: [...ADAPTER_CAPABILITIES], errors: ['adapter required'] };
  for (const name of ADAPTER_CAPABILITIES) {
    if (typeof adapter[name] !== 'function') missing.push(name);
  }
  if (!('capabilities' in adapter)) missing.push('capabilities');
  else errors.push(...checkCapabilities(adapter.capabilities));
  return { ok: missing.length === 0 && errors.length === 0, missing, errors };
}

export function createLocalStubAdapter({ bookmaker, availableMarkets = [], events = null, ...rest }) {
  if ('credentials' in rest || 'password' in rest || 'session' in rest) {
    throw new Error('adapters must never carry credentials (logged-out only)');
  }
  if (typeof bookmaker !== 'string' || !bookmaker) throw new Error('adapter bookmaker required');
  if (events !== null && !Array.isArray(events)) throw new Error('adapter events must be an array when supplied');
  const markets = new Set(availableMarkets);
  const catalogue = events === null ? null : events.map((e) => Object.freeze({ ...e }));
  return Object.freeze({
    bookmaker,
    kind: 'local-stub',
    authMode: 'logged-out',
    live: false,
    capabilities: Object.freeze({
      loadCode: false, readSlip: false, searchEvents: catalogue !== null,
      bookCode: false, status: true, convertLeg: true,
    }),
    // No live route: a code is never loaded, read back or minted here.
    async loadCode() { return unavailable(); },
    async readSlip() { return unavailable(); },
    async bookCode() { return unavailable(); },
    // Local catalogue only, when one was supplied. Without one the
    // honest answer is unavailable, not an empty live search.
    async searchEvents({ query = '' } = {}) {
      if (catalogue === null) return unavailable();
      const q = String(query).trim().toLowerCase();
      const found = q
        ? catalogue.filter((e) => `${e.home ?? ''} ${e.away ?? ''} ${e.fixtureId ?? ''}`.toLowerCase().includes(q))
        : catalogue;
      return { ok: true, events: found.map((e) => ({ ...e })), flags: ['local-catalogue-only'] };
    },
    async status() {
      return { ok: true, bookmaker, kind: 'local-stub', live: false, flags: ['no-live-bookmaker-call'] };
    },
    // Local, in-memory only: reports whether the mapped market exists
    // in the stub catalogue. Never fabricates a booking code.
    async convertLeg({ targetMarket }) {
      if (!markets.has(targetMarket)) return { ok: false, flags: ['market-unavailable'] };
      return { ok: true, flags: [] };
    },
  });
}

// A pre-contract adapter (convertLeg only) is wrapped, not trusted:
// every other capability reads false and answers unavailable, so the
// capability table never claims a route nobody built.
function normalise(adapter) {
  const check = validateAdapterContract(adapter);
  if (check.ok) return adapter;
  if (check.errors.length) throw new Error(`adapter contract: ${check.errors.join('; ')}`);
  const capabilities = {};
  for (const name of ADAPTER_CAPABILITIES) capabilities[name] = typeof adapter[name] === 'function';
  const wrapped = { ...adapter, live: false, capabilities: Object.freeze(capabilities) };
  for (const name of ADAPTER_CAPABILITIES) {
    if (typeof wrapped[name] !== 'function') wrapped[name] = async () => unavailable();
  }
  return Object.freeze(wrapped);
}

export function createAdapterRegistry() {
  const adapters = new Map();
  return {
    register(adapter) {
      if (!adapter || typeof adapter.bookmaker !== 'string') throw new Error('adapter bookmaker required');
      if (adapter.kind !== 'local-stub') throw new Error('only local-stub adapters in foundations phase (no live bookmaker calls)');
      if (adapter.authMode !== 'logged-out') throw new Error('adapters must be logged-out');
      if ('credentials' in adapter || 'password' in adapter || 'session' in adapter) {
        throw new Error('adapters must never carry credentials');
      }
      if (typeof adapter.convertLeg !== 'function') throw new Error('adapter convertLeg required');
      if (adapters.has(adapter.bookmaker)) throw new Error(`adapter already registered: ${adapter.bookmaker}`);
      const stored = normalise(adapter);
      adapters.set(adapter.bookmaker, stored);
      return stored;
    },
    get(bookmaker) { return adapters.get(bookmaker) ?? null; },
    list() { return [...adapters.keys()]; },
    // CP-31 capability flag table, one row per bookmaker, flags copied
    // so a caller cannot rewrite what a route claims to do.
    capabilityTable() {
      return [...adapters.values()]
        .sort((a, b) => a.bookmaker.localeCompare(b.bookmaker))
        .map((a) => ({
          bookmaker: a.bookmaker, kind: a.kind, authMode: a.authMode, live: false,
          capabilities: { ...a.capabilities },
        }));
    },
  };
}
