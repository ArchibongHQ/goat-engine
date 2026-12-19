// Sportradar family routes: MSport, Football.com, Bangbet.
//
// Endpoints read from each book's public logged-out web bundle on
// 19 Dec 2026. No login, no stake, no bypass. The transport is
// injected: it performs the one HTTP call per direction and returns
// the parsed JSON body. Nothing here discovers endpoints at request
// time, and no route counts as proven until a live 20 of 20 exact
// reload passes logged out in each direction the route allows.
//
// Known endpoints (bundle evidence, see probe report):
// MSport (operid 2): create POST /api/ng/orders/real-sports/order/share
//   body {selections:[{eventId,marketId,specifier,outcomeId}]},
//   reply data.shareCode. Load GET .../order/share/{code},
//   reply data.bettableBetSlip.
// Football.com (OperId 8, Platform wap, ClientId wap): load
//   GET /api/ng/orders/share/{code}, reply bizCode 10000,
//   data.outcomes. Create POST /api/ng/orders/share, body
//   {selections:[{eventId,marketId,specifier,outcomeId}]}, reply
//   bizCode 10000, data.shareCode. Specifier is the trimmed line
//   string, or null when there is no line. That shape comes from
//   the full public bundle closure fetched 19 Dec 2026 (1,493
//   chunks). It is bundle evidence only, not live proof.
// Bangbet: load POST form /api/bet/bookingV2 {bookingCode} on
//   bet-api.bangbet.com, reply result 1, data.items. Create POST JSON
//   /api/bet/share {items,betType,device}, reply data is the code.
// Bet9ja: Akamai 403 to curl, rechecked 19 Dec 2026. Browser
//   captures 66BCFRL and 66BDRFN exact 2 of 2 in the UI; page field
//   names txtPrenotatore (booking load), txtImporto (amount) and
//   txtCodiceCoupon are recorded, but no endpoint shape was
//   captured, so no adapter is offered. Never guess it.
// Live proof 19 Dec 2026, logged out: MSport created B2TXC8Z and
// Bangbet created M838c5, each reloaded 20 of 20 exact event,
// market, specifier and outcome. Football.com loads NDMN4P and
// KSVSS0 exact 2 of 2 repriced through this adapter. Its create
// shape is now wired from bundle evidence, but the live API
// returned a CloudFront 403 from this machine on 19 Dec 2026 and
// that block is a hard stop: no live create was attempted, and
// no 20 of 20 exact reload exists. Football create therefore
// stays refused (canCreate false) and unproven until a logged-out
// live create reloads 20 of 20 exact. Honest count unchanged:
// 2 routes proven 20 of 20 both directions (MSport, Bangbet),
// plus betPawa load 20 of 20 pending shadow.
//
// Leg identity is the Sportradar eventId plus exact market name,
// specifier and outcome name. Market and outcome ids ride along only
// because the create payloads need them; they never decide identity.

import { verifyReload } from './betking-betway.js';

const MAX_LEGS = 50;
const CODE_RE = /^[A-Za-z0-9]{4,32}$/;

function refuseCredentials(obj, what) {
  if (obj && ('credentials' in obj || 'password' in obj || 'session' in obj
    || 'stake' in obj)) {
    throw new Error(`${what} must never carry credentials or a stake`);
  }
}

export function validateFamilyLegs(legs, { needIds = false } = {}) {
  if (!Array.isArray(legs) || !legs.length) throw new Error('at least one leg required');
  if (legs.length > MAX_LEGS) throw new Error(`at most ${MAX_LEGS} legs per slip`);
  const seen = new Set();
  for (const leg of legs) {
    refuseCredentials(leg, 'legs');
    for (const f of ['eventId', 'market', 'outcome']) {
      if (typeof leg?.[f] !== 'string' || !leg[f].trim()) {
        throw new Error(`leg ${f} required for exact identity`);
      }
    }
    if (typeof leg.specifier !== 'string') {
      throw new Error('leg specifier required for exact identity (empty string for no line)');
    }
    if (needIds && (leg.marketId == null || leg.outcomeId == null)) {
      throw new Error('leg marketId and outcomeId required to build the create payload');
    }
    const id = [leg.eventId, leg.market, leg.specifier, leg.outcome]
      .map((v) => v.trim().toLowerCase()).join('|');
    if (seen.has(id)) throw new Error(`duplicate leg: ${id}`);
    seen.add(id);
  }
  return legs;
}

// Reuse the Phase 1 exact reload bar. verifyReload keys legs by
// fixtureId, so map eventId across and map dropped or extra legs back.
function checkReload(expected, reloaded) {
  const toVerify = (legs) => legs.map((l) => ({ ...l, fixtureId: l.eventId }));
  const check = verifyReload(toVerify(expected), toVerify(reloaded ?? []));
  const back = (legs) => legs.map(({ fixtureId, ...l }) => ({ ...l, eventId: fixtureId }));
  return { ...check, dropped: back(check.dropped), extra: back(check.extra) };
}

function normaliseCode(code, book) {
  const c = typeof code === 'string' ? code.trim() : '';
  if (!CODE_RE.test(c)) throw new Error(`invalid ${book} booking code`);
  return c;
}

// Payload builders and reply parsers, one pair per book. Pure
// functions: the injected transport owns the HTTP call and headers.

export const msportPayload = (legs) => ({
  selections: legs.map((l) => ({
    eventId: l.eventId, marketId: l.marketId,
    specifier: l.specifier, outcomeId: l.outcomeId,
  })),
});

export const msportCode = (body) => body?.data?.shareCode;

export function parseMsportLoad(body) {
  const slip = body?.data?.bettableBetSlip;
  if (!Array.isArray(slip)) throw new Error('MSport load reply has no bettableBetSlip');
  return slip.map((s) => ({
    eventId: s.event?.eventId,
    market: s.market?.description ?? s.market?.desc ?? s.market?.name,
    specifier: s.market?.specifiers ?? '',
    outcome: s.outcome?.description ?? s.outcome?.desc ?? s.outcome?.name,
    ...(s.outcome?.odds != null ? { odds: Number(s.outcome.odds) } : {}),
    marketId: s.market?.id, outcomeId: s.outcome?.id,
  }));
}

// Football.com sends the specifier trimmed, or null when the leg
// has no line. MSport sends the specifier string as it stands, so
// the two payloads are not interchangeable.
export const footballPayload = (legs) => ({
  selections: legs.map((l) => ({
    eventId: l.eventId, marketId: l.marketId,
    specifier: (typeof l.specifier === 'string' ? l.specifier.trim() : '') || null,
    outcomeId: l.outcomeId,
  })),
});

export const footballCode = (body) => (
  body?.bizCode === 10000 ? body?.data?.shareCode ?? null : null);

export function parseFootballLoad(body) {
  if (body?.bizCode !== 10000 || !Array.isArray(body?.data?.outcomes)) {
    throw new Error('Football.com load reply is not a success body');
  }
  const legs = [];
  for (const ev of body.data.outcomes) {
    for (const m of ev.markets ?? []) {
      for (const o of m.outcomes ?? []) {
        legs.push({
          eventId: ev.eventId,
          market: m.description ?? m.desc ?? m.name,
          specifier: m.specifier ?? m.specifiers ?? '',
          outcome: o.description ?? o.desc ?? o.name,
          ...(o.odds != null ? { odds: Number(o.odds) } : {}),
          marketId: m.id, outcomeId: o.id,
        });
      }
    }
  }
  return legs;
}

// Bangbet create items carry more than identity. Amount stays 0:
// a booking code is never a bet. Extra fields come from the leg when
// the caller captured them, else stay absent rather than invented.
export const bangbetPayload = (legs, { device = null } = {}) => ({
  items: legs.map((l) => ({
    sportId: l.sportId, eventId: l.eventId, producer: l.producer,
    marketId: l.marketId, specifiers: l.specifier, outcomeId: l.outcomeId,
    amount: 0, odds: l.odds, specifierKeys: l.specifierKeys,
    eventName: l.eventName, scheduledTime: l.scheduledTime,
    marketName: l.market, outcomeName: l.outcome,
    categoryId: l.categoryId, tournamentId: l.tournamentId,
  })),
  betType: legs.length > 1 ? 1 : 0,
  device,
});

export const bangbetCode = (body) => (body?.result === 1 ? body.data : null);

export function parseBangbetLoad(body) {
  if (body?.result !== 1 || !Array.isArray(body?.data?.items)) {
    throw new Error('Bangbet load reply is not a success body');
  }
  return body.data.items.map((i) => ({
    eventId: i.eventId, market: i.marketName,
    specifier: i.specifiers ?? '', outcome: i.outcomeName,
    marketId: i.marketId, outcomeId: i.outcomeId,
    ...(i.odds != null ? { odds: Number(i.odds) } : {}),
  }));
}

const BOOKS = {
  msport: {
    bookmaker: 'MSport', canCreate: true,
    createPath: '/api/ng/orders/real-sports/order/share',
    loadPath: (code) => `/api/ng/orders/real-sports/order/share/${code}`,
    payload: msportPayload, codeFrom: msportCode, parseLoad: parseMsportLoad,
  },
  // Create shape wired from bundle evidence, but canCreate stays
  // false: the adapter refuses create until a logged-out live
  // create reloads 20 of 20 exact (see header). The transport may
  // carry the create path so that proof can run when the live API
  // is reachable; the adapter gate is what keeps it refused here.
  football: {
    bookmaker: 'Football.com', canCreate: false,
    createPath: '/api/ng/orders/share',
    loadPath: (code) => `/api/ng/orders/share/${code}`,
    payload: footballPayload, codeFrom: footballCode, parseLoad: parseFootballLoad,
  },
  bangbet: {
    bookmaker: 'Bangbet', canCreate: true,
    createPath: '/api/bet/share',
    loadPath: () => '/api/bet/bookingV2',
    payload: bangbetPayload, codeFrom: bangbetCode, parseLoad: parseBangbetLoad,
  },
};

// transport: { create(book, path, payload) -> body,
//              load(book, path, code) -> body }
// The transport sets the book headers from the capture (operid and
// friends) and must stop on a block or 429, never retry around it.
export function createSportradarAdapter(book, { transport, now = Date.now } = {}) {
  if (typeof now !== 'function') throw new Error('now clock required');
  const cfg = BOOKS[book];
  if (!cfg) throw new Error(`no Sportradar family adapter for ${book} (capture required)`);
  refuseCredentials(transport, 'transport');
  if (typeof transport?.load !== 'function'
    || (cfg.canCreate && typeof transport?.create !== 'function')) {
    throw new Error(`${cfg.bookmaker} transport with ${cfg.canCreate ? 'create and load' : 'load'} required (learned logged-out capture)`);
  }
  // Receipt stamp: capturedAt is when the load reply arrived, read
  // from the injected clock once per reply. The odds in that reply
  // are the only odds priced. Null or invalid odds drop the price.
  // A cache storedAt or a caller supplied odds value is never a
  // capture and never fills this stamp.
  const loadLegs = async (code) => {
    const body = await transport.load(book, cfg.loadPath(code), code);
    const capturedAt = new Date(now()).toISOString();
    const legs = validateFamilyLegs(cfg.parseLoad(body));
    return legs.map((leg) => ({
      ...leg,
      price: typeof leg.odds === 'number' && Number.isFinite(leg.odds)
        && leg.odds > 1 && leg.odds <= 1000
        ? { odds: leg.odds, capturedAt } : null,
    }));
  };
  return Object.freeze({
    bookmaker: cfg.bookmaker, kind: 'phase1-logged-out', authMode: 'logged-out',
    canCreate: cfg.canCreate, canLoad: true,
    async create(legs, opts = {}) {
      if (!cfg.canCreate) {
        return { status: 'refused', code: null, legs: [],
          flags: ['create-not-live-proven', 'live-20-of-20-reload-required'] };
      }
      validateFamilyLegs(legs, { needIds: true });
      // Caller capture fields are refused: they never reach the
      // payload, the reload check or the price. Caller odds stay
      // payload input only where a book needs them (Bangbet) and
      // are stripped from the expected legs, so a dropped leg can
      // never read back as a captured price.
      const clean = legs.map(({ price, capturedAt, storedAt, ...leg }) => leg);
      const expected = clean.map(({ odds, ...leg }) => leg);
      const body = await transport.create(book, cfg.createPath,
        cfg.payload(structuredClone(clean), opts));
      const code = normaliseCode(cfg.codeFrom(body), cfg.bookmaker);
      const reloaded = await loadLegs(code);
      const check = checkReload(expected, reloaded);
      if (check.extra.length) {
        return { status: 'failed', code: null, check, legs: reloaded,
          flags: ['reload-mismatch', 'code-withheld'] };
      }
      if (!check.complete) {
        return { status: 'partial', code, check, legs: reloaded,
          requiresConfirmation: check.dropShare > 0.25,
          flags: ['legs-dropped', ...(check.dropShare > 0.25
            ? ['confirm-over-25-percent-drop'] : [])] };
      }
      return { status: 'complete', code, check, legs: reloaded,
        flags: ['reload-verified'] };
    },
    async load(code) {
      const c = normaliseCode(code, cfg.bookmaker);
      return { status: 'complete', code: c, legs: await loadLegs(c), flags: [] };
    },
  });
}
