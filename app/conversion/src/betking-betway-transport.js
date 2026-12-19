// Live logged-out transport for Betway load and link. BetKing stays
// uncaptured: its public pages answered curl with a Cloudflare
// challenge (19 Dec 2026), and a challenge is a block, never a thing
// to work around. No BetKing endpoint is guessed here. The BetKing
// factory below refuses until a logged-out browser capture supplies
// the create and load requests exactly as the site makes them.
//
// Betway facts, read 19 Dec 2026 from the public logged-out bundles
// at betway.com.ng (entry bundle and the Modals chunk):
// - Load: POST https://www.betway.com.ng/appsynapse/bet-api-sr/v2/Betting/FindBookABet
//   with JSON {countryCode: "NG", bookingCode, cultureCode: "en-US"}.
//   The page sends an empty Authorization header when logged out and
//   an X-Brand-Id header from its public config. No login is needed
//   to load. Error code 6000359 means the booking code load limit
//   was reached; callers must stop and wait, not retry in a loop.
// - A good reply carries selections, each with sportEvent, market,
//   outcome and price. Build-a-bet slips reply with isBuildABet set
//   and a different selection shape; those are refused by name here
//   until a real one is captured and mapped.
// - Link: https://www.betway.com.ng/sport/soccer/?bookingCode={code}
//   opens the betslip and loads the code on its own. The home page
//   forwards ?bookingCode= to that path, and the betslip reads the
//   query value and runs the same load call.
//
// No stake is ever sent. No credentials are accepted or stored.

import { BETWAY_CODE_RE } from './betking-betway.js';

export const BETWAY_LOAD_URL =
  'https://www.betway.com.ng/appsynapse/bet-api-sr/v2/Betting/FindBookABet';
export const BETWAY_SLIP_LINK_TEMPLATE =
  'https://www.betway.com.ng/sport/soccer/?bookingCode={code}';
export const BETWAY_LIMIT_ERROR_CODE = 6000359;

function legFromSelection(sel, index) {
  const event = sel?.sportEvent;
  const market = sel?.market;
  const outcome = sel?.outcome;
  const fixtureId = event?.eventId != null ? String(event.eventId) : '';
  const marketName = market?.displayName || market?.name || '';
  const outcomeName = outcome?.displayName || '';
  // The line, when the market has one. sbv is what the betslip prints
  // next to the outcome name; handicap is the same idea on other
  // markets. Empty string means the market carries no line.
  const specifier = outcome?.sbv ?? outcome?.handicap ?? '';
  if (!fixtureId || !marketName || !outcomeName) {
    throw new Error(
      `Betway selection ${index} is missing event, market or outcome identity; refusing to guess`);
  }
  return {
    fixtureId,
    market: String(marketName),
    specifier: String(specifier),
    outcome: String(outcomeName),
    eventName: event?.name || event?.displayName || null,
    outcomeId: outcome?.outcomeId != null ? String(outcome.outcomeId) : null,
    odds: typeof sel?.price?.priceDecimal === 'number'
      ? sel.price.priceDecimal : null,
  };
}

export function createBetwayTransport({ fetchImpl = fetch, brandId = null } = {}) {
  if (typeof fetchImpl !== 'function') throw new Error('fetchImpl required');
  return Object.freeze({
    async loadCode(code) {
      const c = typeof code === 'string' ? code.trim().toUpperCase() : '';
      if (!BETWAY_CODE_RE.test(c)) throw new Error('invalid Betway booking code');
      const headers = { 'Content-Type': 'application/json' };
      if (brandId) headers['X-Brand-Id'] = String(brandId);
      const res = await fetchImpl(BETWAY_LOAD_URL, {
        method: 'POST',
        headers,
        body: JSON.stringify(
          { countryCode: 'NG', bookingCode: c, cultureCode: 'en-US' }),
        signal: AbortSignal.timeout(20000),
      });
      const body = await res.json().catch(() => null);
      if (body?.errorCode === BETWAY_LIMIT_ERROR_CODE) {
        throw new Error(
          'Betway booking code load limit reached (6000359); stop and wait, do not retry');
      }
      if (!res.ok || body?.errorCode || body?.errors) {
        throw new Error(
          `Betway load failed: HTTP ${res.status}`
          + (body?.errorMessage ? ` ${body.errorMessage}` : ''));
      }
      if (body?.isBuildABet) {
        throw new Error(
          'Betway build-a-bet slip shape is not mapped yet; capture one live before loading it');
      }
      const selections = body?.selections;
      if (!Array.isArray(selections) || !selections.length) {
        throw new Error('Betway load returned no selections (code expired or empty)');
      }
      return selections.map(legFromSelection);
    },
  });
}

// BetKing: no live transport yet. Creating or loading a code needs
// the exact requests from a logged-out browser session on
// betking.com: add one selection, use Book a Bet or Share with no
// stake, record the create request and reply, then load the code in
// a fresh logged-out session and record that request and reply.
// Until then this factory refuses, so no caller can mistake a guess
// for a working route.
export function createBetKingTransport() {
  throw new Error(
    'BetKing transport not captured yet: public pages block curl with a '
    + 'Cloudflare challenge, so the logged-out create and load requests '
    + 'must come from a browser capture first');
}
