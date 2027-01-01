// Closeout artefact producers for the owner closeout route.
// Purpose: write the three artefacts the registered loaders read
// (chats-bundle.json, mobile-motion-proof.json and
// booking-receipts.json) into the board run folder, deriving each
// one only from observed artefacts: the loaded board, a device
// capture record, and booking reload records cross-checked against
// the board codes. A producer that cannot bind its artefact refuses
// by name, and the write step clears any stale artefact of that
// name so the route keeps naming it missing with ready false and
// spend false. Nothing here books, mints, sends, deploys or runs a
// browser. The owner closeout route production caller calls
// these producers at closeout time.
import { randomUUID } from 'node:crypto';
import { renameSync, rmSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { CLOSEOUT_ARTEFACT_FILES } from './closeout-artefact-loaders.mjs';
import {
  produceMobileMotionProof,
} from '../public-app/mobile-motion-proof-producer.mjs';

// Producer identities stamped on the artefacts, so the operator
// binding recorded for the closeout can name these producers as
// the source instead of echoing an artefact field.
export const CHATS_BUNDLE_SOURCE_ID = 'closeout-chats-bundle-producer';
export const BOOKING_RECEIPTS_SOURCE_ID = 'closeout-booking-receipts-producer';

// The one booking code grammar, shared with the board surface:
// exactly six uppercase alphanumeric characters. A row carrying
// anything else as a code is a board defect, never a receipt.
const BOOKING_CODE = /^[A-Z0-9]{6}$/;


// Structural helpers: identity folding for registry names only,
// hostile-shape guard, and small shape readers. Free text is
// never judged by spelling under structural convergence.
const CONFUSABLES = { '\u0410': 'A', '\u0412': 'B',
  '\u0415': 'E', '\u041a': 'K', '\u041c': 'M', '\u041d': 'H',
  '\u041e': 'O', '\u0420': 'P', '\u0421': 'C', '\u0422': 'T',
  '\u0425': 'X', '\u0406': 'I', '\u0408': 'J', '\u0405': 'S',
  '\u0391': 'A', '\u0392': 'B', '\u0395': 'E', '\u0397': 'H',
  '\u0399': 'I', '\u039a': 'K', '\u039c': 'M', '\u039d': 'N',
  '\u039f': 'O', '\u03a1': 'P', '\u03a4': 'T', '\u03a7': 'X',
  '\u0396': 'Z' };
const SMALL_CAPS = { '\u1d00': 'A', '\u0299': 'B', '\u1d04': 'C',
  '\u1d05': 'D', '\u1d07': 'E', '\ua730': 'F', '\u0262': 'G',
  '\u029c': 'H', '\u026a': 'I', '\u1d0a': 'J', '\u1d0b': 'K',
  '\u029f': 'L', '\u1d0d': 'M', '\u0274': 'N', '\u1d0f': 'O',
  '\u1d18': 'P', '\ua7af': 'Q', '\u0280': 'R', '\ua731': 'S',
  '\u1d1b': 'T', '\u1d1c': 'U', '\u1d20': 'V', '\u1d21': 'W',
  '\u028f': 'Y', '\u1d22': 'Z' };
const foldConfusables = (v) => typeof v === 'string'
  ? v.replace(/[\u{1f1e6}-\u{1f1ff}]/gu,
      (c) => String.fromCharCode(65 + c.codePointAt(0) - 0x1f1e6))
    .replace(/[\u1d00\u0299\u1d04\u1d05\u1d07\ua730\u0262\u029c\u026a\u1d0a\u1d0b\u029f\u1d0d\u0274\u1d0f\u1d18\ua7af\u0280\ua731\u1d1b\u1d1c\u1d20\u1d21\u028f\u1d22]/g,
      (c) => SMALL_CAPS[c] ?? c)
    .normalize('NFKC').normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/[\u0660-\u0669\u06f0-\u06f9]/g,
      (c) => String(c.charCodeAt(0) % 16))
    .replace(/[\u0391-\u03a9\u0406\u0408\u0405\u0410-\u042f]/g,
      (c) => CONFUSABLES[c] ?? c)
    .replace(/[\u061c\u115f\u1160\u17b4\u17b5\u180b-\u180f\u200b-\u200f\u202a-\u202e\u2060-\u206f\u3164\ufe00-\ufe0f\ufeff\uffa0\u00ad]/g, '').replace(/[\u{e0001}\u{e0020}-\u{e007f}\u{e0100}-\u{e01ef}]/gu, '')
  : v;
const hasHostileValue = (v, depth = 0) => {
  if (typeof v === 'number') return !Number.isFinite(v);
  if (typeof v === 'bigint' || typeof v === 'function'
      || typeof v === 'symbol') return true;
  if (!v || typeof v !== 'object') return false;
  if (v instanceof Date) return true;
  if (depth > 20) return true;
  if (Object.getOwnPropertySymbols(v).length) return true;
  return Object.keys(v).some((k) => {
    const d = Object.getOwnPropertyDescriptor(v, k);
    return d && 'value' in d && hasHostileValue(d.value, depth + 1);
  });
};
const obj = (v) => (v && typeof v === 'object' && !Array.isArray(v) ? v : null);
const arr = (v) => (Array.isArray(v) ? v : []);
const nonEmpty = (v) => typeof v === 'string' && v.trim().length > 0;
const finite = (v) => (typeof v === 'number' && Number.isFinite(v) ? v : null);
const refuse = (reason) => ({ ok: false, reason, artefact: null });
const legTextValid = (v) => typeof v === 'string' && v.trim()
  && v.length <= 240
  && !(foldConfusables(v)
      .match(/(?<![A-Za-z0-9])[A-Z0-9]{6}(?![A-Za-z0-9])/g) || [])
    .some((tok) => /\d/.test(tok) && /[A-Z]/.test(tok))
  && !/https?:|www\.|sharecode|%[0-9a-f]{2}|[a-z][a-z0-9-]*\s*\.\s*[a-z]{2,}(?:[/?#=\s]|$)/i
    .test(foldConfusables(v).replace(/\b([A-Za-z])\.([A-Za-z])\./g, '$1$2').replace(/\b(st|f|dc)\./gi, '$1'))
;
const bookingCodesRefuse = (slip, rowCode) => {
  const snake = slip.booking_codes;
  const camel = slip.bookingCodes;
  if (snake !== undefined && snake !== null
    && camel !== undefined && camel !== null
    && JSON.stringify(snake) !== JSON.stringify(camel)) return true;
  const codes = snake ?? camel;
  if (codes === undefined || codes === null) return false;
  if (!Array.isArray(codes) || codes.length > 50) return true;
  if (codes.some((c) => typeof c !== 'string'
    || !/^[A-Z0-9]{6}$/.test(c))) return true;
  if (slip.key === 'singles_basket') {
    const legCount = Array.isArray(slip.legs)
      ? slip.legs.filter((l) => l && typeof l === 'object'
        && legTextValid(l.fixture) && legTextValid(l.market)
        && Number.isFinite(l.bookie_odds ?? l.odds)
        && (l.bookie_odds ?? l.odds) > 1).length : 0;
    if (codes.length > legCount) return true;
    return Boolean(rowCode && codes.length
      && !codes.includes(rowCode));
  }
  return codes.some((c) => c !== rowCode);
};
// Structural field validation: stake percentages are bounded,
// event identity and capture stamps carry their honest shapes,
// containers carry object shape, numeric fields carry numeric
// bounds, and a code-shaped string in any known field refuses.
// A known field is not a hiding place for an alias code.
// invented numbers under a producer source name can never reach
// the run folder, and a minted chats bundle passed as booking
// receipts refuses instead of being misfiled. Minted artefacts
// are frozen so a caller cannot edit one between producing and
// writing.
const mintedKinds = new WeakMap();
function accept(kind, artefact) {
  const freeze = (value) => {
    if (value && typeof value === 'object') {
      for (const child of Object.values(value)) freeze(child);
      Object.freeze(value);
    }
    return value;
  };
  const result = Object.freeze({
    ok: true, reason: null, artefact: freeze(artefact),
  });
  mintedKinds.set(result, kind);
  return result;
}

// Board identity every producer binds to. Inputs: the loaded board
// from board-feed. Output: date and generation, or null when the
// board is unpublished or carries no generation, because an
// unbound artefact must never be written.
function boardIdentity(board) {
  const b = obj(board);
  if (!b || b.status !== 'published') return null;
  const parsed = nonEmpty(b.date)
    && /^\d{4}-\d{2}-\d{2}$/.test(b.date)
    ? new Date(b.date + 'T00:00:00Z') : null;
  const year = Number(b.date.slice(0, 4));
  const date = parsed && !Number.isNaN(parsed.getTime())
    && year >= 2020 && year <= 2100
    && parsed.toISOString().slice(0, 10) === b.date ? b.date : null;
  const generation = b.generation_id ?? b.generationId;
  if (!date || !nonEmpty(generation)) return null;
  if (generation.length > 128 || /[<>]|https?:\/\/|shareCode=/.test(generation)) return null;
  return { date, generation_id: generation };
}

// Derive the chats bundle from the loaded board. Every selection
// fixture must be carried whole: fixture name, pick text, finite
// odds above 1, a probability in the range above 0 to 100, and a
// lower-bound value coherent with that probability and those odds
// (never below losing the stake, never above the point value the
// probability and odds imply, allowing rounding). A selection that
// cannot be carried whole refuses the bundle by name instead of
// being silently dropped, and impossible numbers never enter the
// bundle as grounded truth. A malformed fixture row, or a
// decision outside the recorded selection and no_bet pair,
// refuses by name instead of being skipped, so a corrupted board
// cannot earn a partial bundle. A board with no selection
// refuses instead of writing an empty bundle.
export function produceChatsBundle(board) {
  const identity = boardIdentity(board);
  if (!identity) return refuse('chats_bundle_board_unbound');
  if (!Array.isArray(board.fixtures)) {
    return refuse('chats_bundle_fixture_malformed');
  }
  const picks = [];
  for (const fixture of board.fixtures) {
    const f = obj(fixture);
    if (!f || (f.decision !== 'selection' && f.decision !== 'no_bet')) {
      return refuse('chats_bundle_fixture_malformed');
    }
    if (f.decision === 'no_bet') continue;
    const odds = finite(f.odds);
    const probability = finite(f.confidencePct);
    const ev = finite(f.lbEv);
    const coherent = odds !== null && odds > 1 // rule-map: D36 effect=cap
      && probability !== null && probability > 0 && probability <= 100 // rule-map: D36 effect=cap
      && ev !== null && ev >= -1
      && ev <= (probability / 100) * odds - 1 + 0.01;
    if (!nonEmpty(f.home) || !nonEmpty(f.away) || !nonEmpty(f.pick)
      || !coherent) {
      return refuse('chats_bundle_pick_unbound');
    }
    picks.push({
      fixture: `${f.home.trim()} vs ${f.away.trim()}`,
      pick: f.pick.trim(),
      odds,
      probability,
      ev,
    });
  }
  if (picks.length === 0) return refuse('chats_bundle_no_usable_picks');
  return accept('chatsBundle', {
    date: identity.date,
    generation_id: identity.generation_id,
    source_id: CHATS_BUNDLE_SOURCE_ID,
    picks,
  });
}

// Derive the mobile motion proof artefact from a device capture
// record. All binding and derivation stay in the mobile producer;
// this wrapper only carries its verdict, so a refused capture can
// never reach the run folder.
export function produceMobileProofArtefact(capture, options = {}) {
  const produced = produceMobileMotionProof(capture, options);
  if (!produced.ok) return refuse(produced.reason);
  return accept('mobileProof', produced.artefact);
}

// The booked population, defined in one place: every category the
// board booked, from the served slips and the adopted 51 surface
// by category, plus the featured 12 slips by key under a
// featured12 prefix so a featured row can never collide with an
// adopted category of the same name. Reload records for featured
// rows must use that prefixed name. All three surfaces must be
// supplied as lists, featured either as a list or as a record
// carrying a slips list, because completeness over only the
// surfaces a caller happened to supply is not completeness over
// the board. An absent, null or non-list surface refuses by
// name. A named row with no code stays out only on a recognised
// empty status, and an unnamed row stays out only when it
// carries an explicit empty status and no code. An empty-status
// row carrying legs refuses, named or unnamed, because legs
// with no code are a selection the receipts set would silently
// omit. Anything else malformed refuses by name instead of
// being skipped: a non-record row, a row with neither category
// or key nor an explicit empty status, a booked or unrecognised
// status with no code, a non-list legs field, a code outside
// the booking grammar, a code with no category, or one category
// with two different codes. Identical sets aliasing one code
// are lawful: the population groups categories by code, one
// receipt per code naming every category it serves. Output: a
// map from code to its categories in board order, or a refusal
// reason string.
// Recognised codeless row statuses across the three surfaces:
// served slips and the adopted 51 surface print empty, short or
// alias, locked, benchmark, print-only, shadow, retired,
// unknown and not-live rows with no code by design, and the
// featured surface prints EMPTY, UNAVAILABLE and the WhatsApp
// only row. Anything outside this vocabulary with no code is
// unrecognised and refuses, so a status this producer does not
// understand can never be silently treated as an empty row.
const EMPTY_ROW_STATUSES = new Set([
  'empty', 'short', 'alias', 'locked', 'benchmark', 'print-only',
  'shadow-stripped', 'retired-stripped', 'unknown-stripped', 'named_exception', 'external_dispatch',
  'not-live', 'EMPTY', 'UNAVAILABLE', 'NAMED_EXCEPTION', 'whatsapp_only',
]);
// The explicit-empty subset: the only statuses an unnamed row may
// carry and stay out, because an unnamed row has no category
// identity and a non-empty status on it is a malformed board row,
// not a placeholder. Named rows may stay out on the wider set.
const EXPLICIT_EMPTY_STATUSES = new Set([
  'empty', 'EMPTY', 'UNAVAILABLE', 'NAMED_EXCEPTION', 'whatsapp_only',
]);
const FEATURED12_KEYS = new Set([
  'single_pick', 'singles_basket', '3_odds', 'double_pick',
  'steady_5', 'consensus_8', 'value_six', 'goal_rush',
  'xg_edge_6', 'halves_tempo_6', 'lottery_ticket',
  'slot12_pending_category',
]);
function bookedPopulation(board) {
  try { return bookedPopulationInner(board); }
  catch { return 'booking_receipts_board_row_malformed'; }
}
function bookedPopulationInner(board) {
  const featured = board?.featured12;
  const rawFeaturedRows = Array.isArray(featured)
    ? featured : obj(featured)?.slips;
  let featuredRows = rawFeaturedRows;
  if (Array.isArray(rawFeaturedRows)) {
    try {
      if (rawFeaturedRows.length > 256
        || rawFeaturedRows.some((row) => row && typeof row === 'object'
          && (hasHostileValue(row)
            || Object.keys(row).length > 100
            || (() => { const d = Object.getOwnPropertyDescriptor(
              row, 'guidance');
              return d && d.value && typeof d.value === 'object'
                && Object.keys(d.value).length > 50; })()))) {
        return 'booking_receipts_board_row_malformed';
      }
      featuredRows = rawFeaturedRows.map(
        (row) => JSON.parse(JSON.stringify(row)));
    } catch { return 'booking_receipts_board_row_malformed'; }
  }
  const containers = [board?.slips, board?.board51, featuredRows];
  if (!containers.every((container) => Array.isArray(container))) {
    return 'booking_receipts_board_surface_missing';
  }
  if (containers.some((container) => container.length > 256)) {
    return 'booking_receipts_board_row_malformed';
  }
  const firstFeatured = new Map();
  for (const row of featuredRows) {
    const r = obj(row);
    const k = r?.key ?? r?.category;
    if (typeof k !== 'string') continue;
    if (firstFeatured.has(k)) {
      let identical = false;
      try {
        const canon = (v) => Array.isArray(v) ? v.map(canon)
          : v && typeof v === 'object'
            ? Object.fromEntries(Object.keys(v).sort()
              .map((x) => [x, canon(v[x])])) : v;
        identical = JSON.stringify(canon(firstFeatured.get(k)))
          === JSON.stringify(canon(row));
      } catch { identical = false; }
      if (!identical) {
        return 'booking_receipts_board_row_malformed';
      }
    } else firstFeatured.set(k, row);
  }
  const rows = [
    ...containers.slice(0, 2).flatMap((container) => container.map((row) => {
      const r = obj(row);
      const cat = typeof r?.category === 'string'
        ? r.category.toLowerCase().replace(/[^a-z0-9]+/g, '_') : '';
      // Structural convergence: category, name and status are
      // identity fields; channel, product, origin and other
      // free text never claim a forbidden row.
      const canonId = (v) => typeof v === 'string'
        ? foldConfusables(v).trim()
          .replace(/([a-z0-9])([A-Z])/g, '$1_$2')
          .replace(/[^a-zA-Z0-9]+/g, '_').replace(/^_+|_+$/g, '')
          .toLowerCase().replace('feelinglucky', 'feeling_lucky')
          .replace('slot12', 'slot_12')
          .replace('whats_app', 'whatsapp')
          .replace(/^featured12_/, '') : '';
      const forged = ['feeling_lucky', 'feeling_lucky_whatsapp',
          'slot_12_pending_category', 'featured_slot_12',
          'whatsapp', 'external_dispatch', 'named_exception']
          .includes(cat)
        || canonId(r?.name).includes('feeling_lucky')
        || ['whatsapp', 'external_dispatch']
          .includes(canonId(r?.status));
      return [forged ? `forged:${r?.category}` : r?.category,
        r?.code, r?.status, r !== null, r?.legs];
    })),
    ...containers[2].flatMap((row) => {
      const r = obj(row);
      const key = r?.key ?? r?.category;
      // A featured row outside the twelve-row registry, or a
      // codeless-status row carrying a code, is a forged board
      // row: mark it so the population refuses by name instead
      // of earning a booking receipt. Feeling Lucky is never a
      // featured row.
      // Actual code/link presence in known fields only.
      // Unknown, nested and free-text fields are ignored by
      // construction and cannot earn a receipt.
      const codeFields = ['code', 'booking_code', 'bookingCode',
        'shareCode', 'share_code'];
      const linkFields = ['loadUrl', 'load_url', 'loadURL', 'link',
        'href', 'url', 'sportybet_link', 'sportybetLink',
        'sportyBetLink', 'booking_link', 'share_url',
        'booking_url'];
      const present = (f) => r?.[f] !== undefined
        && r?.[f] !== null && r?.[f] !== ''
        && !(Array.isArray(r?.[f]) && r[f].length === 0);
      const hasAlias = [...codeFields, ...linkFields,
        'booking_codes', 'bookingCodes'].some(present);
      const codeValues = codeFields.filter(present)
        .map((f) => r[f]);
      const rowCode = codeValues.length
        && codeValues.every((v) => typeof v === 'string'
          && BOOKING_CODE.test(v))
        && new Set(codeValues).size === 1 ? codeValues[0] : null;
      const canonicalLink = rowCode
        ? `https://www.sportybet.com/ng/?shareCode=${rowCode}`
        : null;
      const registrySlot = [...FEATURED12_KEYS].indexOf(key) + 1;
      const registryNames = { single_pick: 'Single Pick (Anchor)',
        singles_basket: 'Singles Basket',
        '3_odds': '3 Odds (Priority)', double_pick: 'Double Pick',
        steady_5: 'Steady 5', consensus_8: 'Consensus 8',
        value_six: 'Value Six (EV+)', goal_rush: 'Goal Rush',
        xg_edge_6: 'xG Edge 6',
        halves_tempo_6: 'Halves & Tempo 6',
        lottery_ticket: 'Lottery Ticket (Priority)',
        slot12_pending_category: 'Featured Slot 12' };
      const identityConflict = (codeValues.length > 0 && !rowCode)
        || ['category', 'source_key', 'sourceKey', 'id', 'slug']
          .some((f) => present(f) && r[f] !== key)
        || ['row_id', 'rowId'].some((f) => present(f)
            && r[f] !== `featured12_${key}`)
        || (present('name') && r.name !== registryNames[key])
        || (present('section') && r.section !== 'featured12')
        || (r?.slot !== undefined && r?.slot !== null
            && r.slot !== registrySlot)
        || (() => { const t = r?.type;
            const expected = { single_pick: 'single',
              singles_basket: 'individual_codes',
              slot12_pending_category: 'named_exception' }[key]
              || 'accumulator';
            return t !== undefined && t !== null && t !== ''
              && t !== expected; })()
        || (r?.status !== undefined && r?.status !== null
            && !['BOOKED', 'SHORT_SHIPPED', 'EMPTY', 'UNAVAILABLE',
              'NAMED_EXCEPTION'].includes(r.status))
        || (!rowCode && linkFields.some(present))
        || bookingCodesRefuse(r || {}, rowCode);
      const aliasCodes = new Set();
      const malformedLegs = Array.isArray(r?.legs)
        && r.legs.some((l) => !l || typeof l !== 'object');
      const validLegCount = Array.isArray(r?.legs)
        ? r.legs.filter((l) => l && typeof l === 'object'
          && legTextValid(l.fixture) && legTextValid(l.market)
          && Number.isFinite(l.bookie_odds ?? l.odds)
          && (l.bookie_odds ?? l.odds) > 1).length : 0;
      const codelessValidLegs = ['BOOKED', 'SHORT_SHIPPED']
        .includes(r?.status) && r?.code && validLegCount < 1;
      const forged = identityConflict || aliasCodes.size > 1 || malformedLegs || codelessValidLegs
        || (!nonEmpty(key) && hasAlias)
        || (nonEmpty(key) && (!FEATURED12_KEYS.has(key)
          || (key === 'slot12_pending_category'
            && (hasAlias || r?.status !== 'NAMED_EXCEPTION'))
          || (EMPTY_ROW_STATUSES.has(r?.status) && hasAlias)));
      const basketCodes = key === 'singles_basket' && !forged
        && Array.isArray(r?.booking_codes ?? r?.bookingCodes)
        ? [...new Set((r.booking_codes ?? r.bookingCodes).filter(
            (c) => typeof c === 'string' && BOOKING_CODE.test(c)))]
        : [];
      const extra = basketCodes
        .filter((c) => c !== r?.code)
        .map((c, i) => [`featured12:singles_basket_${i + 2}`, c,
          r?.status, true, r?.legs]);
      return [[
        forged ? `featured12:forged:${key ?? 'unnamed'}`
          : nonEmpty(key) ? `featured12:${key}` : key,
        r?.code, r?.status, r !== null, r?.legs,
      ], ...extra];
    }),
  ];
  const byCategory = new Map();
  for (const [category, code, status, isRecord, legs] of rows) {
    const codeless = code === null || code === undefined || code === '';
    if (!isRecord) return 'booking_receipts_board_row_malformed';
    // Legs ride as a list on the featured surface and as a
    // bounded count on the served and adopted surfaces. Either
    // shape above zero is leg-bearing. Any other present shape
    // is malformed rather than read as no legs.
    if (legs !== undefined && legs !== null && !Array.isArray(legs)
      && !(typeof legs === 'number' && Number.isFinite(legs)
        && legs >= 0)) {
      return 'booking_receipts_board_row_malformed';
    }
    const legBearing = (Array.isArray(legs) && legs.length > 0) // rule-map: D36 effect=cap
      || (typeof legs === 'number' && legs > 0); // rule-map: D36 effect=cap
    if (!nonEmpty(category)) {
      if (codeless && EXPLICIT_EMPTY_STATUSES.has(status)
        && !legBearing) {
        continue;
      }
      return codeless
        ? 'booking_receipts_board_row_malformed'
        : 'booking_receipts_board_row_unbound';
    }
    if (codeless) {
      if (category.includes('forged:')) {
        return 'booking_receipts_board_row_malformed';
      }
      const explicitEmpty = EXPLICIT_EMPTY_STATUSES.has(status);
      if (!EMPTY_ROW_STATUSES.has(status)
        || (explicitEmpty && legBearing)) {
        return 'booking_receipts_board_row_malformed';
      }
      continue;
    }
    if (category.includes('forged:')) {
      return 'booking_receipts_board_row_malformed';
    }
    if (typeof code !== 'string' || !BOOKING_CODE.test(code)) {
      return 'booking_receipts_board_code_invalid';
    }
    if (byCategory.has(category) && byCategory.get(category) !== code) {
      return 'booking_receipts_board_code_conflict';
    }
    byCategory.set(category, code);
  }
  const byCode = new Map();
  for (const [category, code] of byCategory) {
    if (!byCode.has(code)) byCode.set(code, []);
    byCode.get(code).push(category);
  }
  return byCode;
}

// Derive booking receipts from reload records, cross-checked
// against the loaded board. Completeness is proven, not assumed:
// every booked code in the population must carry at least one
// exact reload record naming one of its categories, the exact
// code and the board generation, so a partial set can never earn
// pipeline proof while other booked categories were never
// reload-verified. Records naming a category or code outside the
// population, a wrong generation, a non-exact reload or a
// duplicate category refuse the whole artefact, never a partial
// receipt set. One receipt is emitted per booked code, naming
// every category that code serves, because identical sets alias
// one code. Every receipt carries its own generation_id, because
// the loader drops envelope stamps. No booked code at all refuses:
// an empty receipts file must not be written as if booking had
// happened.
export function produceBookingReceipts(board, reloadRecords) {
  const identity = boardIdentity(board);
  if (!identity) return refuse('booking_receipts_board_unbound');
  const population = bookedPopulation(board);
  if (typeof population === 'string') return refuse(population);
  if (population.size === 0) return refuse('booking_receipts_no_booked_codes');
  const records = arr(reloadRecords);
  if (records.length === 0) return refuse('booking_receipts_none_recorded');
  const categoryCode = new Map();
  for (const [code, categories] of population) {
    for (const category of categories) categoryCode.set(category, code);
  }
  const seenCategories = new Set();
  const verifiedCodes = new Set();
  for (const record of records) {
    const r = obj(record);
    const generation = r?.generation_id ?? r?.generationId;
    const reloadExact = r?.booking_reload_exact ?? r?.reload_exact;
    if (!r || !nonEmpty(r.category) || !nonEmpty(r.code)
      || seenCategories.has(r.category)
      || categoryCode.get(r.category) !== r.code
      || generation !== identity.generation_id
      || reloadExact !== true) {
      return refuse('booking_receipts_record_unbound');
    }
    seenCategories.add(r.category);
    verifiedCodes.add(r.code);
  }
  if (verifiedCodes.size !== population.size) {
    return refuse('booking_receipts_incomplete');
  }
  const receipts = [...population].map(([code, categories]) => ({
    category: categories[0],
    categories: [...categories],
    code,
    generation_id: identity.generation_id,
    booking_reload_exact: true,
  }));
  return accept('bookingReceipts', {
    board_date: identity.date,
    generation_id: identity.generation_id,
    source_id: BOOKING_RECEIPTS_SOURCE_ID,
    receipts,
  });
}

// Write one artefact atomically: an exclusively created temporary
// file in the same folder plus rename, so a loader never reads a
// half-written artefact and a pre-planted path is never followed.
// Inputs: the run folder, the artefact file name and the artefact
// object. Output: the written path. Throws on a missing folder or
// a non-object artefact; callers name that failure, never repair.
function writeArtefact(dir, file, artefact) {
  if (!nonEmpty(dir) || !obj(artefact)) {
    throw new Error('closeout_artefact_write_unbound');
  }
  const path = join(dir, file);
  const temporary = `${path}.tmp-${randomUUID()}`;
  try {
    writeFileSync(
      temporary, `${JSON.stringify(artefact, null, 2)}\n`, { flag: 'wx' });
    renameSync(temporary, path);
  } catch (error) {
    rmSync(temporary, { force: true });
    throw error;
  }
  return path;
}

// Write every accepted producer result into the run folder under
// the exact loader file names. Inputs: the run folder and producer
// results keyed chatsBundle, mobileProof and bookingReceipts.
// Only results minted by the producers above, under their own
// kind, are written. A refused, absent, hand-made or wrong-kind
// result writes nothing, is named in the output, and clears any
// stale artefact of that name already in the folder, so an
// earlier run file can never bind to a board that no longer
// produces it and a miswired caller cannot misfile an artefact
// under another name. A partial closeout stays honest about
// what is missing.
export function writeCloseoutArtefacts(dir, results = {}) {
  if (!nonEmpty(dir)) throw new Error('closeout_artefact_write_unbound');
  const written = {};
  const refused = {};
  for (const key of Object.keys(CLOSEOUT_ARTEFACT_FILES)) {
    const file = CLOSEOUT_ARTEFACT_FILES[key];
    const result = obj(results[key]);
    const mintedKind = result ? mintedKinds.get(result) : undefined;
    if (!result || result.ok !== true || !obj(result.artefact)
      || mintedKind !== key) {
      rmSync(join(dir, file), { force: true });
      refused[key] = mintedKind && mintedKind !== key
        ? 'producer_result_kind_mismatch'
        : result && result.ok === true
          ? 'producer_result_unminted'
          : nonEmpty(result?.reason) ? result.reason : 'producer_not_run';
      continue;
    }
    written[key] = writeArtefact(dir, file, result.artefact);
  }
  return { written, refused };
}
