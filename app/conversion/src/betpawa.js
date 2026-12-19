// Phase 1 route: betPawa Nigeria logged-out create/load.
//
// Proven live 19 Dec 2026, logged out, no stake: GET
// /api/sportsbook/v3/booking-number/{code} with header
// X-Pawa-Brand: betpawa-nigeria loaded code 6H5TFRN exact 2 of 2 and
// a manually built code 153EKJD exact 20 of 20 (originalCount 20, 20
// selections). Create is POST to the same path with numeric selection
// ids (see buildCreatePayload) and was proven before this adapter;
// the created code 6H5TFRN reloaded exact 2 of 2.
//
// No host is baked in and no request is made here: the transport is
// injected and must be learned in advance from a logged-out capture,
// never discovered at request time. The transport receives
// { method, path, headers, body } and returns parsed JSON. No login,
// no stake, no bypass: credential and stake fields are refused.
//
// Leg identity is exact: fixture, market name, specifier, outcome
// (legIdentity in betking-betway.js), never a market id. The injected
// selection-id resolver maps one exact leg to betPawa's numeric
// selection id, or returns null when no exact match exists. This
// adapter never fuzzy-matches: an unresolved leg fails the create
// before any POST, and a reload with extra or moved legs withholds
// the code. Reload verification reuses verifyReload unchanged.

import { validateLegs, verifyReload } from './betking-betway.js';

export const BETPAWA_CODE_RE = /^[A-Z0-9]{7}$/;
export const BETPAWA_BRAND = 'betpawa-nigeria';
export const BETPAWA_BOOKING_PATH = '/api/sportsbook/v3/booking-number';

const HEADERS = Object.freeze({ 'X-Pawa-Brand': BETPAWA_BRAND });

// 1UP and 2UP early-payout markets have no settled equivalent-market
// mapping yet. Refuse them and flag the gap as a mapping decision
// for a human, never silently substitute plain 1X2.
const EARLY_PAYOUT_RE = /\b[12]UP\b/i;

function refuseCredentials(obj, what) {
  if (obj && ('credentials' in obj || 'password' in obj || 'session' in obj
    || 'stake' in obj)) {
    throw new Error(`${what} must never carry credentials or a stake`);
  }
}

function normaliseCode(code) {
  const c = typeof code === 'string' ? code.trim().toUpperCase() : '';
  if (!BETPAWA_CODE_RE.test(c)) throw new Error('invalid betPawa booking code');
  return c;
}

export function isEarlyPayoutLeg(leg) {
  return EARLY_PAYOUT_RE.test(leg?.market ?? '')
    || EARLY_PAYOUT_RE.test(leg?.outcome ?? '');
}

// Exact create payload proven live: one SINGLE group per leg, numeric
// selection ids only. Strings that are plain digits are accepted and
// sent as numbers; anything else is refused, never coerced loosely.
export function buildCreatePayload(selectionIds) {
  if (!Array.isArray(selectionIds) || !selectionIds.length) {
    throw new Error('at least one selection id required');
  }
  const ids = selectionIds.map((id) => {
    const n = typeof id === 'number' ? id
      : (typeof id === 'string' && /^\d+$/.test(id.trim()) ? Number(id) : NaN);
    if (!Number.isSafeInteger(n) || n <= 0) {
      throw new Error(`selection id must be a positive integer: ${id}`);
    }
    return n;
  });
  if (new Set(ids).size !== ids.length) throw new Error('duplicate selection id');
  return {
    selections: {
      selections: ids.map((id) => ({ type: 'SINGLE', selections: [id] })),
    },
  };
}

// Parse a booking-number load response into exact legs. Shape proven
// live: { items: [{ eventInfo: { id, participants }, selections:
// [{ market: { name, specifier? }, selectionInfo: { id, name,
// handicap } }] }], originalCount }. Specifier is the selection
// handicap when present (the line, e.g. "1.5"), else the market
// specifier values, else empty. Market typeId is never identity.
export function parseLoadedLegs(payload) {
  const items = Array.isArray(payload?.items) ? payload.items : [];
  const legs = [];
  for (const item of items) {
    const fixtureId = item?.eventInfo?.id;
    for (const sel of item?.selections ?? []) {
      const handicap = sel?.selectionInfo?.handicap;
      const spec = sel?.market?.specifier;
      const specifier = typeof handicap === 'string' && handicap !== ''
        ? handicap
        : (spec && typeof spec === 'object'
          ? Object.keys(spec).sort().map((k) => String(spec[k])).join('|')
          : '');
      legs.push({
        fixtureId: fixtureId == null ? '' : String(fixtureId),
        market: sel?.market?.name ?? '',
        specifier,
        outcome: sel?.selectionInfo?.name ?? '',
        selectionId: sel?.selectionInfo?.id == null
          ? null : String(sel.selectionInfo.id),
      });
    }
  }
  return {
    legs,
    originalCount: Number.isInteger(payload?.originalCount)
      ? payload.originalCount : legs.length,
  };
}

function codeFromCreateResponse(payload) {
  const raw = payload?.bookingNumber ?? payload?.code
    ?? payload?.bookingCode ?? payload?.id;
  return normaliseCode(typeof raw === 'number' ? String(raw) : raw);
}

export function createBetPawaAdapter({ transport, resolveSelectionId } = {}) {
  refuseCredentials(transport, 'transport');
  if (typeof transport !== 'function') {
    throw new Error('betPawa transport function required (learned logged-out capture)');
  }
  if (typeof resolveSelectionId !== 'function') {
    throw new Error('betPawa selection-id resolver required (exact market/specifier/outcome)');
  }

  async function loadRaw(code) {
    const payload = await transport({
      method: 'GET',
      path: `${BETPAWA_BOOKING_PATH}/${code}`,
      headers: { ...HEADERS, Accept: 'application/json' },
    });
    return parseLoadedLegs(payload);
  }

  return Object.freeze({
    bookmaker: 'betPawa', kind: 'phase1-logged-out', authMode: 'logged-out',
    canCreate: true, canLoad: true,

    // Create logged out, then reload and verify before the code is
    // handed over. Partial reloads name the dropped legs and ask
    // before proceeding when more than 25 percent dropped. Extra or
    // wrong legs withhold the code: fail loud, never ship a wrong slip.
    async create(legs) {
      validateLegs(legs);
      const earlyPayout = legs.filter(isEarlyPayoutLeg);
      if (earlyPayout.length) {
        return { status: 'refused', code: null, legs: earlyPayout,
          flags: ['mapping-decision', '1up-2up-not-mapped'] };
      }
      const selectionIds = [];
      const unresolved = [];
      for (const leg of legs) {
        const id = await resolveSelectionId(structuredClone(leg));
        if (id == null) unresolved.push(leg);
        else selectionIds.push(id);
      }
      if (unresolved.length) {
        return { status: 'failed', code: null, unresolved,
          flags: ['selection-unresolved', 'code-not-created'] };
      }
      const payload = await transport({
        method: 'POST',
        path: BETPAWA_BOOKING_PATH,
        headers: { ...HEADERS, 'Content-Type': 'application/json' },
        body: buildCreatePayload(selectionIds),
      });
      const code = codeFromCreateResponse(payload);
      const { legs: reloaded } = await loadRaw(code);
      const check = verifyReload(legs, reloaded);
      if (check.extra.length) {
        return { status: 'failed', code: null, check,
          flags: ['reload-mismatch', 'code-withheld'] };
      }
      if (!check.complete) {
        return { status: 'partial', code, check,
          requiresConfirmation: check.dropShare > 0.25,
          flags: ['legs-dropped', ...(check.dropShare > 0.25
            ? ['confirm-over-25-percent-drop'] : [])] };
      }
      return { status: 'complete', code, check, flags: ['reload-verified'] };
    },

    async load(code) {
      const c = normaliseCode(code);
      const { legs, originalCount } = await loadRaw(c);
      if (!legs.length) {
        return { status: 'failed', code: c, legs, originalCount,
          flags: ['empty-slip'] };
      }
      validateLegs(legs);
      const flags = [];
      if (legs.length < originalCount) flags.push('legs-dropped');
      if (legs.some(isEarlyPayoutLeg)) flags.push('mapping-decision', '1up-2up-not-mapped');
      return {
        status: legs.length < originalCount ? 'partial' : 'complete',
        code: c, legs, originalCount, flags,
      };
    },
  });
}
