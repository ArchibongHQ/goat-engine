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

// Platform and resolver text is bounded plain text only. A symbol,
// an object with a toString, a throwing getter or a huge string is
// never coerced or echoed: it reads as missing identity, so the
// reload check fails withheld instead of throwing after a code was
// minted or carrying raw platform text into a caller message.
const MAX_IDENTITY_TEXT = 256;
const MAX_ECHO_TEXT = 120;
// Echo input is bounded before any pattern runs, since the output
// is capped at MAX_ECHO_TEXT. A crafted dotted field from the
// resolver otherwise hangs echo shaping inside exactReload after
// a code was minted, because the URL pattern is quadratic on
// dotted text. Honest fixture, market and outcome text is far
// shorter than this bound.
const MAX_ECHO_INPUT = 512;
// Echoed dropped and extra legs are capped by count as well as by
// field length, so a reload with thousands of extra rows cannot
// hand back a result sized by the platform response. The full
// counts ride in droppedCount, extraCount, expected, reloaded and
// exact, and complete and proven are computed before echo shaping.
const MAX_ECHO_LEGS = 10;
// Reload rows read per parse. A slip holds at most 50 legs, so a
// reload past this bound can never be exact; reading stops at the
// bound and one identity-missing marker keeps the check failed
// instead of looping over a crafted sparse array.
const MAX_RELOAD_ROWS = 10000;

function plainText(value) {
  return typeof value === 'string' && value.length <= MAX_IDENTITY_TEXT ? value : '';
}

// Read one field once inside a guard. A throwing getter on a
// transport response reads as a missing field, never a throw out
// of create after a code was minted.
function safeField(obj, key) {
  try { return obj?.[key]; } catch { return undefined; }
}

// Read array elements one by one inside a guard. A throwing index
// getter reads as an undefined element, which parsers treat as
// identity-missing, never a throw out of create after
// a code was minted. Length is read inside the guard too, and
// reading stops at MAX_RELOAD_ROWS with truncated set.
function safeItems(arr) {
  let length;
  try { length = arr.length; } catch { return { items: [], truncated: true }; }
  if (!Number.isSafeInteger(length) || length < 0) return { items: [], truncated: true };
  const count = Math.min(length, MAX_RELOAD_ROWS);
  const items = [];
  for (let i = 0; i < count; i++) {
    try { items.push(arr[i]); } catch { items.push(undefined); }
  }
  return { items, truncated: length > MAX_RELOAD_ROWS };
}

// Check legs are echoed to callers, so each field is bounded and
// sanitised. Input is bounded before any pattern runs. Control
// characters, C0, DEL and C1 alike, become spaces; format, bidi,
// zero width, private use, unassigned and default ignorable
// characters are removed, and braille blank and object
// replacement characters read as a plain dot so they join host
// labels instead of vanishing; URL shapes
// are removed for the host shapes named here: a scheme followed by
// a slash or backslash run, a web scheme (http, https, ws, wss)
// after its colon, a protocol-relative (double slash or double
// backslash) or www prefix removes the whole non-space token, and
// user at a single label, dotted, IPv4 or bracketed host, bare
// dotted host whose final label carries a letter, bare IPv4
// including shorthand, hex and single integer forms of six or
// more unicode digits, one character final label hosts and numeric final
// label hosts with a suffix remove too. Host labels allow unicode
// letters, marks and digits, apostrophe, plus, hyphen,
// underscore, tilde and percent, so accented, homoglyph and internationalised labels
// strip whole, and the final label allows letters, marks, digits,
// hyphen and underscore. A numeric final label strips only when a
// suffix follows, so honest dotted numbers stay. Empty labels
// between dots strip when a suffix follows, and bracketed IPv6
// hosts including an IPv4 tail with any number of numeric
// segments of any length, an IPvFuture form and an optional zone
// identifier, a zone run or any suffix shape inside the
// brackets included, and unicode digits in the bracketed and
// hex forms, remove too, so a short hostile extra leg
// cannot plant a tappable link or a direction override beside the
// withheld result. On a bare host a punctuation or symbol
// separator followed by non-space text counts as the suffix, so
// no separator residue remains. On a suffix-required host a
// punctuation or symbol separator followed by a letter, or a run
// of separators before a slash, backslash, port, query, fragment
// or named slash lookalike character, counts as the suffix; a
// separator followed by a digit stays, so honest odds text such
// as 1.5+2.5 and Home +1.5 is never stripped, and a hostile
// separator followed by a digit on those hosts is a named limit.
// Honest dotted text such as St. Johnstone, A.B. Copenhagen,
// Version 1.2.3, U.S. Soccer, U.S.A., A.B.C, J.R.R. Tolkien,
// 1. FC Köln and Over 1.5 stays
// unchanged, as do the type:3;param:0 specifier, Ratio 1:2 and a
// 15:00 clock time. A single integer host of fewer than six
// digits, such as 12345/evil, stays by name as a stated limit, so
// honest fraction text is never stripped. Unknown scheme tokens
// without a slash, such as sms:, stay by name. Text is folded
// with unicode NFKC first, so fullwidth host letters and digits
// read as the plain host a URL parser would see and strip the
// same way, and percent encoded alphanumeric host characters
// and every percent encoded ASCII punctuation separator read
// as the plain character, repeated encoding included, so an
// encoded host or suffix cannot hide behind any separator
// code; a repeated at sign in userinfo strips
// with the credential and host. Every percent encoded ASCII
// whitespace and control code, 00 to 20 plus 7f, reads as a
// suffix separator after a host shape, trailing dots, an
// encoded dot in the host, a credential single label host
// with trailing dots, and a punctuation or symbol separator
// run after the host shape and its trailing dots included,
// repeated encoding included and whatever follows, a
// non-space suffix, plain whitespace or the end of the text,
// a digit, underscore or hyphen suffix start included, so a
// suffix-required host cannot hide its suffix behind
// whitespace or control codes or a separator run before
// them. The format class is read before the percent
// folds, so an invisible format character between the
// host or its separator run and the encoded code, or
// inside the encoded code itself, reads the same way.
// A digit led segment after a separator run before the
// encoded code folds with the code on suffix-required,
// credential, single integer, numeric final and hex
// hosts, repeated separator and digit led groups, dot
// and mark led forms, label characters or further
// separator runs inside or after the segment, and
// number class characters leading or inside the segment,
// parenthesised number forms that fold to a bracketed
// label included,
// because honest odds text carries plain separators
// and never a percent encoded space. A
// credential single label host with trailing dots and a
// separator run starting with a label character such as
// apostrophe, plus, tilde, percent, hyphen or underscore
// strips whole, plain slash form included, without
// backtracking into the label. A bare single label with only trailing dots and no
// credential or final label stays by name as a stated
// limit, because plain single label text with trailing dots
// is honest abbreviation text and the plain form is not
// read as a host on its own either.
// That digit reading is for the encoded separator only: a
// plain separator followed by a digit stays under its named
// limit above, because honest odds text carries plain
// separators and never a percent encoded space, while plain
// dotted numbers and honest percent text stay unchanged.
// Percent encoded non-ASCII separator shapes, such as a
// UTF-8 encoded no-break space, are outside that ASCII bound
// and are a named limit, because folding multi-byte
// sequences would also fold honest percent encoded text that
// no host shape precedes. A percent encoded
// percent sign is not folded, by name, so honest percent
// text such as 50% off, Win 100% and 50%20off stays
// unchanged; a host hiding behind that shape is a named
// limit. The named dot lookalike
// list folded to a plain dot before the URL pattern covers middle dot, dot above, Greek ano teleia,
// Armenian, Syriac, Myanmar, Ethiopic, runic, Mongolian, bullet,
// one dot leader, hyphenation point, word separator middle dot,
// ideographic and katakana forms; dot lookalikes outside that
// named list are a named limit. The named slash lookalike list
// in the pattern covers fraction slash, division slash, set
// minus, box diagonals, mathematical diagonals, big solidus
// forms and double plus and triple plus separator runs before a
// slash character; slash lookalikes outside that named list are
// a named limit. Honest dot lookalike punctuation in echoed text reads
// as a dot, dash, tilde and low line lookalikes read as the
// plain separator, echo shaping only. Identity comparison
// already ran on the full values; this only shapes what is
// handed back.
const ECHO_FORMAT_RE = /[\p{Cf}\p{Co}\p{Cn}\p{Cs}\p{Zl}\p{Zp}\u034f\u115f\u1160\u17b4\u17b5\u180b-\u180e\u3164\ufe00-\ufe0f\uffa0\u{e0001}\u{e0020}-\u{e007f}\u{e0100}-\u{e01ef}\uff0e]/gu;
const ECHO_URL_RE = /(?:[a-z][a-z0-9+.-]*:[/\\]+|[/\\]{2}|www\.)[^\s]*|\b(?:https?|wss?):[^\s]*|(?:[^\s@]+(?:@+[^\s@]+)*@+)?\[(?:[0-9a-f\p{Nd}]*:[^\s\]]*|[0-9a-f\p{Nd}]+(?:\.[0-9a-f\p{Nd}]+)*|v[0-9a-f\p{Nd}]+\.[a-z0-9._~-]+)\]\.*(?:[\p{P}\p{S}][^\s]*)?|(?:[^\s@]+(?:@+[^\s@]+)*@+)?(?<![\p{L}\p{M}\p{Nd}_])\p{Nd}+(?:\.\p{Nd}+){3}\.*(?:[\p{P}\p{S}][^\s]*)?|(?:[^\s@]+(?:@+[^\s@]+)*@+)?(?<![\p{L}\p{M}\p{Nd}_])\p{Nd}+(?:\.\p{Nd}+){1,2}\.*(?:[\p{P}\p{S}][\p{L}][^\s]*|[\p{P}\p{S}]*[:/?#\\\u2044\u2215\u2216\u2571\u2572\u27cb\u27cd\u29f5\u29f6\u29f7\u29f8\u29f9\u29fa\u29fb][^\s]*)|(?:[^\s@]+(?:@+[^\s@]+)*@+)?(?<![\p{L}\p{M}\p{Nd}_])(?:0x[0-9a-f\p{Nd}]+(?:\.(?:0x[0-9a-f\p{Nd}]+|\p{Nd}+)){0,3}|\p{Nd}{6,})\.*(?:[\p{P}\p{S}][\p{L}][^\s]*|[\p{P}\p{S}]*[:/?#\\\u2044\u2215\u2216\u2571\u2572\u27cb\u27cd\u29f5\u29f6\u29f7\u29f8\u29f9\u29fa\u29fb][^\s]*)|(?:[^\s@]+(?:@+[^\s@]+)*@+)?(?:[\p{L}\p{M}\p{Nd}'+\-_~%]+\.+)+[\p{L}\p{M}\p{Nd}_-]\.*(?:(?!\.)[\p{P}\p{S}][\p{L}][^\s]*|[\p{P}\p{S}]*[:/?#\\\u2044\u2215\u2216\u2571\u2572\u27cb\u27cd\u29f5\u29f6\u29f7\u29f8\u29f9\u29fa\u29fb][^\s]*)|[^\s@]+(?:@+[^\s@]+)*@+[\p{L}\p{M}\p{Nd}'+\-_~%]+(?!\.+[\p{L}\p{M}\p{Nd}])\.*(?:[\p{P}\p{S}][^\s]*)?|(?:[^\s@]+(?:@+[^\s@]+)*@+)?(?:[\p{L}\p{M}\p{Nd}'+\-_~%]+\.+)+(?=[\p{L}\p{M}\p{Nd}_-]*[\p{L}\p{M}])[\p{L}\p{M}\p{Nd}_-]{2,}\.*(?:[\p{P}\p{S}][^\s]*)?|(?:[^\s@]+(?:@+[^\s@]+)*@+)?(?:[\p{L}\p{M}\p{Nd}'+\-_~%]+\.+)+[\p{Nd}_-]{2,}\.*(?:(?!\.)[\p{P}\p{S}][\p{L}][^\s]*|[\p{P}\p{S}]*[:/?#\\\u2044\u2215\u2216\u2571\u2572\u27cb\u27cd\u29f5\u29f6\u29f7\u29f8\u29f9\u29fa\u29fb][^\s]*)|\b(?:javascript|data|mailto|tel|tg|whatsapp|file|ftp):[^\s]*/giu;
function echoLeg(leg) {
  const clean = (v) => (typeof v === 'string'
    ? v.slice(0, MAX_ECHO_INPUT)
      .replace(/[\u2010-\u2015\u2212]/g, '-')
      .replace(/\u223c/g, '~').replace(/\u2017/g, '_')
      .replace(/[\u00b7\u02d9\u0387\u0589\u0700\u0701\u0702\u104a\u104b\u1361\u1362\u16eb\u16ec\u16ed\u1803\u1808\u1809\u2022\u2024\u2027\u2800\u2e31\u3001\u3002\u30fb\ufe52\uff0e\uff61\uff64\ufffc]/g, '.')
      .normalize('NFKC')
      .replace(ECHO_FORMAT_RE, '')
      .replace(/%(?:25)*([0-9a-f]{2})/gi, (m, code) => {
        const ch = String.fromCharCode(parseInt(code, 16));
        return /[0-9a-z!"#$&'()*+,.\/:;<=>?@\[\\\]^_`{|}~-]/i.test(ch) ? ch : m;
      })
      .replace(/(?<=(?:(?:[\p{L}\p{M}\p{Nd}'+\-_~%]+\.+)+[\p{L}\p{M}\p{Nd}_-]+|@+[\p{L}\p{M}\p{Nd}'+\-_~%]+|\p{Nd}{6,}|0x[0-9a-f\p{Nd}]+|\[[^\s\]]+\])\.*[\p{P}\p{S}]+)[_-]*[\p{M}\p{P}\p{S}]*[\p{L}\p{N}][\p{L}\p{M}\p{N}\p{P}\p{S}]*%(?:25)*(?:[01][0-9a-f]|20|7f)/giu, '/')
      .replace(/(?<=(?:(?:[\p{L}\p{M}\p{Nd}'+\-_~%]+\.+)+[\p{L}\p{M}\p{Nd}_-]+|@+[\p{L}\p{M}\p{Nd}'+\-_~%]+|\p{Nd}{6,}|0x[0-9a-f\p{Nd}]+|\[[^\s\]]+\])\.*[\p{P}\p{S}]*)%(?:25)*(?:[01][0-9a-f]|20|7f)/giu, '/')
      .replace(/[\u00b7\u02d9\u0387\u0589\u0700\u0701\u0702\u104a\u104b\u1361\u1362\u16eb\u16ec\u16ed\u1803\u1808\u1809\u2022\u2024\u2027\u2800\u2e31\u3001\u3002\u30fb\ufe52\uff0e\uff61\uff64\ufffc]/g, '.')
      .replace(/[\u0000-\u001f\u007f-\u009f]/g, ' ')
      .replace(ECHO_FORMAT_RE, '')
      .replace(ECHO_URL_RE, ' ')
      .replace(/ {2,}/g, ' ').trim()
      .slice(0, MAX_ECHO_TEXT) : '');
  return {
    fixtureId: clean(safeField(leg, 'fixtureId')),
    market: clean(safeField(leg, 'market')),
    specifier: clean(safeField(leg, 'specifier')),
    outcome: clean(safeField(leg, 'outcome')),
  };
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
  return {
    ...check,
    dropped: check.dropped.slice(0, MAX_ECHO_LEGS).map(echoLeg),
    extra: check.extra.slice(0, MAX_ECHO_LEGS).map(echoLeg),
    droppedCount: check.dropped.length,
    extraCount: check.extra.length,
    complete: check.complete && countsMatch, proven: check.proven && countsMatch,
  };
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

const CREDENTIAL_KEYS = [
  'credentials', 'password', 'session', 'stake',
  'token', 'apiKey', 'cookie', 'authorization',
];

function refuseCredentials(obj, what) {
  if (!obj || (typeof obj !== 'object' && typeof obj !== 'function')) return;
  let bad;
  try { bad = CREDENTIAL_KEYS.some((k) => k in obj); } catch { bad = true; }
  if (bad) throw new Error(`${what} must never carry credentials or a stake`);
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
  // malformed claim, never a verified reload. Every field is read
  // once inside a guard and must be bounded plain text, so a
  // symbol, object or throwing getter parses identity-missing and
  // the reload check fails withheld instead of throwing after a
  // code was minted.
  const missing = { fixtureId: '', market: '', specifier: 'identity-missing', outcome: '' };
  if (safeField(json, 'Success') !== true) return [];
  const events = safeField(safeField(json, 'Value'), 'Events');
  if (!Array.isArray(events)) return [];
  const { items, truncated } = safeItems(events);
  const legs = items.map((e) => {
    if (!e || typeof e !== 'object') return { ...missing };
    const opp1 = plainText(safeField(e, 'Opp1'));
    const opp2 = plainText(safeField(e, 'Opp2'));
    const market = plainText(safeField(e, 'MarketName'));
    if (!opp1 || !opp2 || !market) return { ...missing };
    let specifier = 'identity-missing';
    try { specifier = onexbetReloadSpecifier(safeField(e, 'Type'), safeField(e, 'Param')); } catch { /* fail closed below */ }
    return { fixtureId: `${opp1} - ${opp2}`, market, specifier, outcome: market };
  });
  if (truncated) legs.push({ ...missing });
  return legs;
}

// One adapter per 1xBet-family brand. resolveLeg maps one exact
// GOAT leg to platform selection data or returns null; null refuses
// the whole slip. Transport receives {method, path, headers, body}
// and returns parsed JSON, anonymous only.
export function createOnexbetAdapter({ brand, transport, resolveLeg } = {}) {
  // Own key lookup on a plain string brand only. An inherited key
  // such as constructor or __proto__ is an unknown brand, never an
  // adapter, and a hostile brand is never echoed raw.
  const cfg = typeof brand === 'string' && Object.hasOwn(ONEXBET_BRANDS, brand)
    ? ONEXBET_BRANDS[brand] : null;
  if (!cfg) throw new Error('unknown 1xBet-family brand');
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
      const code = validCode(safeField(saved, 'Value'));
      // Success must be exactly true; a truthy string such as
      // 'false' is a malformed failure claim and hands over no code.
      const savedSuccess = safeField(saved, 'Success');
      if (savedSuccess !== true || !code) {
        const shape = savedSuccess === true ? 'code-shape-invalid' : errorFlag(safeField(saved, 'ErrorCode'));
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
  // Identity fields are bounded plain string or finite number only.
  // An object is never coerced through toString and a huge value
  // never rides whole into the encode payload.
  const field = (r, name, required) => {
    const v = safeField(r, name);
    if (typeof v === 'string' && v.length <= MAX_IDENTITY_TEXT && (!required || v !== '')) return v;
    if (typeof v === 'number' && Number.isFinite(v)) return String(v);
    if (!required && (v === undefined || v === null)) return '';
    throw new Error(`betika ${name} required as bounded plain text`);
  };
  const betslip = resolvedLegs.map((r) => ({
    odd_key: field(r, 'oddKey', true),
    outcome_id: field(r, 'outcomeId', true),
    special_bet_value: field(r, 'specialBetValue', false),
    parent_match_id: field(r, 'parentMatchId', true),
    sub_type_id: field(r, 'subTypeId', true),
    has_parent: null, parent_code: null,
  }));
  return { profile_id: null, bet_id: null, token: null, src: 'MOBILE_WEB', product_type: 'PREMATCH', betslip };
}

// Parse a Betika decode response into exact-identity legs. A leg
// the platform marks invalid is dropped from the parse, which makes
// the reload check fail and withholds the code.
export function parseBetikaDecode(json) {
  const data = safeField(json, 'data');
  if (!Array.isArray(data)) return [];
  // A null or malformed row is dropped like an invalid leg, so
  // the reload check fails withheld instead of throwing after a
  // code was minted. Valid must be exactly 1 or '1', every other
  // field bounded plain text read once inside a guard.
  const legs = [];
  const { items, truncated } = safeItems(data);
  for (const d of items) {
    // An undefined element is a throwing index getter or a hole,
    // not a platform invalid row: identity is unknown, so a marker
    // keeps the check failed instead of dropping it silently.
    if (d === undefined) {
      legs.push({ fixtureId: '', market: '', specifier: 'identity-missing', outcome: '' });
      continue;
    }
    if (!d || typeof d !== 'object') continue;
    const valid = safeField(d, 'valid');
    if (valid !== 1 && valid !== '1') continue;
    const home = plainText(safeField(d, 'home_team'));
    const away = plainText(safeField(d, 'away_team'));
    const subTypeRaw = safeField(d, 'sub_type_id');
    const subType = typeof subTypeRaw === 'number' && Number.isFinite(subTypeRaw)
      ? String(subTypeRaw) : plainText(subTypeRaw);
    const oddKey = plainText(safeField(d, 'odd_key'));
    if (!home || !away || !subType || !oddKey) continue;
    legs.push({
      fixtureId: `${home} - ${away}`,
      market: subType,
      specifier: plainText(safeField(d, 'special_bet_value')),
      outcome: oddKey,
    });
  }
  // A truncated reload can never be exact, so one identity-missing
  // marker keeps the check failed instead of silently dropping
  // rows past the bound.
  if (truncated) {
    legs.push({ fixtureId: '', market: '', specifier: 'identity-missing', outcome: '' });
  }
  return legs;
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
      const code = validCode(safeField(encoded, 'code'));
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
