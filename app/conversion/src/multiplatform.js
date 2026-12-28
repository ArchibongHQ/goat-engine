// Multiplatform anonymous booking adapters (discovery 27 Dec 2026).
//
// Four platforms outside SportyBet verified anonymous booking codes
// end to end in discovery (encode, reload, browser betslip fill):
// Betika, Helabet, Betwinner and 22bet, 11 codes total. This module
// implements them inside GOAT conversion following the existing
// adapter pattern (betpawa.js, betking-betway.js): no host call is
// made here, the transport is injected, leg identity is exact
// (fixture, market, specifier, outcome), an unresolved leg refuses
// the whole slip before any request, and a reload that is not exact
// withholds the code. No login, no stake, no credentials, ever.
//
// Helabet, Betwinner and 22bet share the 1xBet white-label engine:
// POST service-api/LiveBet/Open/SaveCoupon returns a code and
// GetCoupon reloads it. Kind must be 3 (pre-match, matching the
// feed event kind) or reload fails with error 159271, so any other
// Kind is refused here rather than saved broken.
//
// Betika uses POST /v2/share/encode plus GET /v2/share/decode, but
// plain server requests get a Cloudflare block. Its transport must
// run inside a Betika browser page; requiresBrowserPage names that
// limit honestly instead of pretending a server call works.

import { validateLegs, verifyReload } from './betking-betway.js';

// Brand parameters read from the discovery guide, 27 Dec 2026.
// partner is the ref value SaveCoupon expects, not gr.
export const ONEXBET_BRANDS = Object.freeze({
  Helabet: Object.freeze({ base: 'https://helabet.ng', gr: 768, partner: 237 }),
  Betwinner: Object.freeze({ base: 'https://betwinner.ng', gr: 526, partner: 152 }),
  '22bet': Object.freeze({ base: 'https://22bet.ng', gr: 243, partner: 151 }),
});

export const BETIKA_BASE = 'https://betika.com';
export const BETIKA_API = 'https://api.betika.com';

// Proof levels kept separate, never blended into one total.
// provenGoatLive is the only level that counts as bookable in GOAT
// today. The four discovery platforms move there only after a GOAT
// board slip books and reloads exact through these adapters.
export const PLATFORM_PROOF = Object.freeze({
  provenGoatLive: Object.freeze(['SportyBet']),
  verifiedAnonymousDiscovery: Object.freeze(['Betika', 'Helabet', 'Betwinner', '22bet']),
  observedLoggedOutTestsOnly: Object.freeze(['Bet9ja', 'MSport', 'Football.com', 'Bangbet', 'BetKing', '1xBet', 'PariPesa']),
  localShapeOnly: Object.freeze(['Bet9ja', '1xBet', 'BetKing', 'MSport', 'Betano', 'Premier Bet']),
});

// Booking code shape shared by both adapters. Discovery codes are
// short alphanumeric tokens (HHZJL, KMLSec). Anything outside this
// bounded shape is withheld, never interpolated into a link, so a
// hostile code cannot add a second query parameter or walk the
// share path. The link still encodes the validated code.
export const BOOKING_CODE_RE = /^[A-Za-z0-9_-]{3,64}$/;

function validCode(value) {
  const code = typeof value === 'string' ? value.trim() : '';
  return BOOKING_CODE_RE.test(code) ? code : '';
}

// Error flags carry shape only. A platform error code is echoed
// only as a bounded integer or short token, never raw text.
function errorFlag(value) {
  if (Number.isSafeInteger(value)) return `error-${value}`;
  if (typeof value === 'string' && /^[A-Za-z0-9_-]{1,32}$/.test(value.trim())) {
    return `error-${value.trim()}`;
  }
  return 'error-unknown';
}

// Reload fixture identity binds to the requested leg before any
// request. Market and outcome naming differ by platform and stay
// in the reload leg, but the fixture must be the fixture asked
// for, or a resolver mapping to another match self-verifies.
function fixtureBinds(leg, resolved) {
  const want = typeof leg?.fixtureId === 'string' ? leg.fixtureId.trim().toLowerCase() : '';
  const got = typeof resolved?.reloadLeg?.fixtureId === 'string'
    ? resolved.reloadLeg.fixtureId.trim().toLowerCase() : '';
  return want !== '' && got === want;
}

// Exact reload also means counts match. verifyReload keys legs in
// a map, so a duplicated reload leg would otherwise read complete
// with more legs back than were saved.
function exactReload(expectedLegs, reloadedLegs) {
  const check = verifyReload(expectedLegs, reloadedLegs);
  const countsMatch = check.reloaded === check.expected;
  return { ...check, complete: check.complete && countsMatch, proven: check.proven && countsMatch };
}

// Expected reload identity is validated whole before any request.
// An incomplete or duplicated reloadLeg would otherwise throw from
// the reload check after a code is minted, leaving a caller retry
// free to mint a second code with no refused shape returned.
// validateLegs throws on a missing field or a duplicate identity;
// the adapters turn that into a named whole-slip refusal.
function reloadIdentityValid(resolved) {
  try {
    validateLegs(resolved.map((r) => r.reloadLeg));
    return true;
  } catch {
    return false;
  }
}

function refuseCredentials(obj, what) {
  if (obj && ('credentials' in obj || 'password' in obj || 'session' in obj || 'stake' in obj)) {
    throw new Error(`${what} must never carry credentials or a stake`);
  }
}

// Build the SaveCoupon body from resolver output. Each resolved leg
// carries the platform GameId, selection Type, Coef and Kind from
// the platform feed; nothing is invented or fuzzy-matched here.
export function buildSaveCouponPayload(partner, resolvedLegs) {
  if (!Number.isSafeInteger(partner) || partner <= 0) throw new Error('partner required');
  if (!Array.isArray(resolvedLegs) || !resolvedLegs.length) throw new Error('at least one resolved leg required');
  const Events = resolvedLegs.map((r) => {
    if (r?.kind !== 3) throw new Error('Kind must be 3 (pre-match) or reload fails with 159271');
    if (!Number.isSafeInteger(r.gameId) || r.gameId <= 0) throw new Error('gameId must be a positive integer');
    if (!Number.isSafeInteger(r.type) || r.type <= 0) throw new Error('selection type must be a positive integer');
    if (!(typeof r.coef === 'number' && Number.isFinite(r.coef) && r.coef > 1)) throw new Error('coef must be a finite number above 1');
    const param = r.param ?? 0;
    if (!(typeof param === 'number' && Number.isFinite(param))) throw new Error('selection param must be a finite number');
    return {
      GameId: r.gameId, Type: r.type, Coef: r.coef, Param: param,
      PV: null, PlayerId: 0, Kind: 3, InstrumentId: 0, Seconds: 0,
      Price: 0, Expired: 0, PlayersDuel: [],
    };
  });
  // Summ is the coupon shape field from the discovery capture.
  // Anonymous coupon creation places no stake; slot proof shows
  // the capture before any live claim.
  return { notWait: true, CheckCf: 1, partner, AntiExpressCoef: 4, Summ: 1000, Events, Vid: 0 };
}

// Exact reload specifier for the 1xBet family. Type names the
// selection and Param carries the line for specials such as shots
// on target, so both belong in identity. A label-only match would
// let a moved line pass as exact, which booking must never allow.
export function onexbetReloadSpecifier(type, param) {
  if (!Number.isSafeInteger(type) || type <= 0) throw new Error('selection type required for exact reload identity');
  if (!(typeof param === 'number' && Number.isFinite(param))) {
    throw new Error('selection param required for exact reload identity');
  }
  return `type:${type};param:${param}`;
}

// Parse a GetCoupon response into exact-identity legs for
// verifyReload. MarketName is the platform market label (W1, X, W2
// for 1X2); the resolver states the expected reload leg in the same
// terms, so a moved or substituted leg cannot pass as exact.
// Missing Type or Param parses as identity-missing and fails the
// reload check closed instead of passing on labels alone.
export function parseGetCoupon(json) {
  // Success must be exactly true. A truthy string or number is a
  // malformed claim, never a verified reload.
  if (json?.Success !== true || !Array.isArray(json?.Value?.Events)) return [];
  return json.Value.Events.map((e) => {
    // A null or malformed row parses identity-missing, so the
    // reload check fails withheld instead of throwing after a
    // code was minted.
    if (!e || typeof e !== 'object') {
      return { fixtureId: '', market: '', specifier: 'identity-missing', outcome: '' };
    }
    let specifier = 'identity-missing';
    try { specifier = onexbetReloadSpecifier(e.Type, e.Param); } catch { /* fail closed below */ }
    return {
      fixtureId: `${e.Opp1 ?? ''} - ${e.Opp2 ?? ''}`,
      market: String(e.MarketName ?? ''),
      specifier,
      outcome: String(e.MarketName ?? ''),
    };
  });
}

// One adapter per 1xBet-family brand. resolveLeg maps one exact
// GOAT leg to platform selection data or returns null; null refuses
// the whole slip. Transport receives {method, path, headers, body}
// and returns parsed JSON, anonymous only.
export function createOnexbetAdapter({ brand, transport, resolveLeg } = {}) {
  const cfg = ONEXBET_BRANDS[brand];
  if (!cfg) throw new Error(`unknown 1xBet-family brand: ${brand}`);
  refuseCredentials(transport, 'transport');
  if (typeof transport?.request !== 'function') throw new Error(`${brand} transport with request required`);
  if (typeof resolveLeg !== 'function') throw new Error(`${brand} resolveLeg required (exact mapping, never invented)`);
  const headers = Object.freeze({
    'Content-Type': 'application/json', Accept: 'application/json, text/plain, */*',
    Origin: cfg.base, Referer: `${cfg.base}/en/line/football`,
    'x-requested-with': 'XMLHttpRequest',
  });
  return Object.freeze({
    bookmaker: brand, kind: 'anonymous-coupon', authMode: 'logged-out',
    canCreate: true, canLoad: true, requiresBrowserPage: false,
    async create(legs) {
      validateLegs(legs);
      const resolved = [];
      for (const leg of legs) {
        const r = await resolveLeg(structuredClone(leg));
        if (!r) return { status: 'refused', code: null, link: null, flags: ['leg-unresolved', 'refuse-whole'] };
        // Resolver identity must agree with the selection being saved,
        // checked before any request so a mismatched mapping mints
        // no code at all.
        if (!fixtureBinds(leg, r)) {
          return { status: 'refused', code: null, link: null, flags: ['leg-fixture-mismatch', 'refuse-whole'] };
        }
        if (r.reloadLeg?.specifier !== onexbetReloadSpecifier(r.type, r.param ?? 0)) {
          return { status: 'refused', code: null, link: null, flags: ['leg-identity-mismatch', 'refuse-whole'] };
        }
        resolved.push(r);
      }
      if (!reloadIdentityValid(resolved)) {
        return { status: 'refused', code: null, link: null, flags: ['leg-reload-identity-invalid', 'refuse-whole'] };
      }
      const saved = await transport.request({
        method: 'POST', path: '/service-api/LiveBet/Open/SaveCoupon', headers,
        body: buildSaveCouponPayload(cfg.partner, resolved),
      });
      const code = validCode(saved?.Value);
      // Success must be exactly true; a truthy string such as
      // 'false' is a malformed failure claim and hands over no code.
      if (saved?.Success !== true || !code) {
        const shape = saved?.Success === true ? 'code-shape-invalid' : errorFlag(saved?.ErrorCode);
        return { status: 'failed', code: null, link: null, flags: ['save-failed', shape, 'code-withheld'] };
      }
      const loaded = await transport.request({
        method: 'POST', path: '/service-api/LiveBet/Open/GetCoupon', headers,
        body: { guid: code, coefViewId: 0, lng: 'en', partner: cfg.partner },
      });
      const check = exactReload(resolved.map((r) => r.reloadLeg), parseGetCoupon(loaded));
      if (!check.complete) {
        return { status: 'failed', code: null, link: null, check, flags: ['reload-not-exact', 'code-withheld', 'refuse-whole'] };
      }
      return { status: 'complete', code, link: `${cfg.base}/en?coupon-code=${encodeURIComponent(code)}`, check, flags: ['reload-verified'] };
    },
  });
}

// Betika encode body from resolver output. Identity fields come
// from the Betika feed selection itself, never from a guess.
export function buildBetikaEncodePayload(resolvedLegs) {
  if (!Array.isArray(resolvedLegs) || !resolvedLegs.length) throw new Error('at least one resolved leg required');
  const betslip = resolvedLegs.map((r) => {
    for (const f of ['oddKey', 'outcomeId', 'parentMatchId', 'subTypeId']) {
      if (r?.[f] === undefined || r[f] === null || String(r[f]) === '') throw new Error(`betika ${f} required`);
    }
    return {
      odd_key: String(r.oddKey), outcome_id: String(r.outcomeId),
      special_bet_value: String(r.specialBetValue ?? ''),
      parent_match_id: String(r.parentMatchId), sub_type_id: String(r.subTypeId),
      has_parent: null, parent_code: null,
    };
  });
  return { profile_id: null, bet_id: null, token: null, src: 'MOBILE_WEB', product_type: 'PREMATCH', betslip };
}

// Parse a Betika decode response into exact-identity legs. A leg
// the platform marks invalid is dropped from the parse, which makes
// the reload check fail and withholds the code.
export function parseBetikaDecode(json) {
  if (!Array.isArray(json?.data)) return [];
  // A null or malformed row is dropped like an invalid leg, so
  // the reload check fails withheld instead of throwing after a
  // code was minted.
  return json.data.filter((d) => d && typeof d === 'object' && String(d.valid) === '1').map((d) => ({
    fixtureId: `${d.home_team ?? ''} - ${d.away_team ?? ''}`,
    market: String(d.sub_type_id ?? ''),
    specifier: String(d.special_bet_value ?? ''),
    outcome: String(d.odd_key ?? ''),
  }));
}

// Betika adapter. The transport must execute inside a Betika
// browser page because Cloudflare blocks plain server requests;
// that requirement is part of the adapter contract, not a footnote.
export function createBetikaAdapter({ transport, resolveLeg } = {}) {
  refuseCredentials(transport, 'transport');
  if (typeof transport?.request !== 'function') throw new Error('Betika browser-page transport with request required');
  if (typeof resolveLeg !== 'function') throw new Error('Betika resolveLeg required (exact mapping, never invented)');
  return Object.freeze({
    bookmaker: 'Betika', kind: 'anonymous-share', authMode: 'logged-out',
    canCreate: true, canLoad: true, requiresBrowserPage: true,
    async create(legs) {
      validateLegs(legs);
      const resolved = [];
      for (const leg of legs) {
        const r = await resolveLeg(structuredClone(leg));
        if (!r) return { status: 'refused', code: null, link: null, flags: ['leg-unresolved', 'refuse-whole'] };
        if (!fixtureBinds(leg, r)) {
          return { status: 'refused', code: null, link: null, flags: ['leg-fixture-mismatch', 'refuse-whole'] };
        }
        resolved.push(r);
      }
      if (!reloadIdentityValid(resolved)) {
        return { status: 'refused', code: null, link: null, flags: ['leg-reload-identity-invalid', 'refuse-whole'] };
      }
      const encoded = await transport.request({
        method: 'POST', path: '/v2/share/encode',
        headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
        body: buildBetikaEncodePayload(resolved),
      });
      const code = validCode(encoded?.code);
      if (!code) return { status: 'failed', code: null, link: null, flags: ['encode-failed', 'code-shape-invalid', 'code-withheld'] };
      const decoded = await transport.request({
        method: 'GET', path: `/v2/share/decode?code=${encodeURIComponent(code)}&src=MOBILE_WEB`,
        headers: { Accept: 'application/json' }, body: null,
      });
      const check = exactReload(resolved.map((r) => r.reloadLeg), parseBetikaDecode(decoded));
      if (!check.complete) {
        return { status: 'failed', code: null, link: null, check, flags: ['reload-not-exact', 'code-withheld', 'refuse-whole'] };
      }
      return { status: 'complete', code, link: `${BETIKA_BASE}/share/${encodeURIComponent(code)}`, check, flags: ['reload-verified', 'browser-page-transport'] };
    },
  });
}
