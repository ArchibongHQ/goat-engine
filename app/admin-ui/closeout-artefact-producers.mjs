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
import {
  BOARD_51_DEFS, CATEGORY_DEFS,
} from '../board-product/src/index.js';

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
// Results the producers in this module actually minted, each
// bound to its artefact kind. The write step accepts only these
// objects under their own kind, so a hand-made result carrying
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
  const year = parsed ? Number(b.date.slice(0, 4)) : 0;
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
// featured surface prints EMPTY, UNAVAILABLE and NAMED_EXCEPTION.
// Feeling Lucky is WhatsApp only, never a board row, and refuses
// by name in any container. Anything outside this vocabulary is
// unrecognised and refuses, so a status this producer does not
// understand can never be silently treated as an empty row.
const EMPTY_ROW_STATUSES = new Set([
  'empty', 'short', 'alias', 'locked', 'benchmark', 'print-only',
  'shadow-stripped', 'retired-stripped', 'unknown-stripped',
  'not-live', 'EMPTY', 'UNAVAILABLE', 'NAMED_EXCEPTION',
]);
// The explicit-empty subset: the only statuses an unnamed row may
// carry and stay out, because an unnamed row has no category
// identity and a non-empty status on it is a malformed board row,
// not a placeholder. Named rows may stay out on the wider set.
const EXPLICIT_EMPTY_STATUSES = new Set([
  'empty', 'EMPTY', 'UNAVAILABLE', 'NAMED_EXCEPTION',
]);
const FEATURED_COLLIDING = new Set(['single_pick', 'singles_basket',
  'steady_5', 'goal_rush', 'lottery_ticket', 'double_pick']);
const FEATURED_REGISTRY = new Map([
  ['single_pick', ['Single Pick (Anchor)', 1, 1, 1]],
  ['singles_basket', ['Singles Basket', 2, 3, 8]],
  ['3_odds', ['3 Odds (Priority)', 3, 3, 3]],
  ['double_pick', ['Double Pick', 4, 2, 2]],
  ['steady_5', ['Steady 5', 5, 4, 5]],
  ['consensus_8', ['Consensus 8', 6, 5, 8]],
  ['value_six', ['Value Six (EV+)', 7, 4, 6]],
  ['goal_rush', ['Goal Rush', 8, 4, 6]],
  ['xg_edge_6', ['xG Edge 6', 9, 4, 6]],
  ['halves_tempo_6', ['Halves & Tempo 6', 10, 4, 6]],
  ['lottery_ticket', ['Lottery Ticket (Priority)', 11, 12, 20]],
  ['signed_final_4', ['Signed Final 4', 12, 3, 4]],
]);
const ADOPTED_51 = new Set(["STATS_BEST", "STATS_BEST_TOP5", "STATS_BEST_TOP10", "STATS_GOALS", "STATS_BTTS", "STATS_TEAM_GOALS", "STATS_RESULT_HANDICAP", "STATS_HALVES", "STATS_CORRECT_SCORE", "STATS_CORNERS", "STATS_CARDS", "STATS_SHOTS", "STATS_FOULS", "STATS_OFFSIDES", "STATS_PLAYER_SHOTS", "LADDER_OVER15", "LADDER_OVER25", "LADDER_WEH", "STATS_TOP20", "STATS_ODDS100", "STATS_ODDS1000", "MORNING_KO", "EVENING_KO", "NONSENIOR", "TOP39_PRICE_ONLY", "three_odds", "lottery_ticket", "steady_2", "steady_5", "bold_10", "bold_20", "long_50", "long_100", "goal_rush", "corners_10", "banker_treble", "single_pick", "singles_basket", "three_odds_enhanced", "halves_10", "value_picks", "clean_sheet", "ev_plus_six", "xg_10", "nonsenior", "overnight", "oracle_best_40", "goat_best_40", "oracle_goat_best_40", "agreement_best_40", "arbiter_best_40"]);
const normaliseIdentityText = (value) => {
  if (typeof value !== 'string') return '';
  const text = value.trim().slice(0, 4096).toLowerCase()
    .replace(/[^a-z0-9]+/g, ' ').trim().replace(/\s+/g, ' ');
  return text.length <= 4096 ? text : text.slice(0, 4096);
};
const isFeelingLuckyClaim = (row) => {
  const seen = new WeakSet();
  const stack = [row];
  let nodes = 0;
  while (stack.length) {
    const value = stack.pop();
    nodes += 1;
    if (nodes > 100000) return true;
    if (typeof value === 'string') {
      const text = value.toLowerCase().normalize('NFKD')
        .replace(/[\u0300-\u036f]/g, '')
        .replace(/[\u0430\u0435\u043e\u0440\u0441\u0445\u0456\u0458]/g,
          (ch) => ({ '\u0430': 'a', '\u0435': 'e', '\u043e': 'o',
            '\u0440': 'p', '\u0441': 'c', '\u0445': 'x',
            '\u0456': 'i', '\u0458': 'j' })[ch])
        .toLowerCase().replace(/[^a-z0-9]/g, '');
      if (text.includes('feelinglucky')) return true;
    } else if (Array.isArray(value)) {
      if (seen.has(value)) continue;
      seen.add(value);
      for (const item of value) stack.push(item);
    } else if (value && typeof value === 'object') {
      if (seen.has(value)) continue;
      seen.add(value);
      for (const [key, item] of Object.entries(value)) {
        stack.push(key, item);
      }
    }
  }
  return false;
};
// Registry display names by category, derived from the board
// product registry that defines the 51 adopted rows and the core
// categories, plus the Featured registry above. A row name is
// identity text: it must be the registry name (or a registry
// alias) for that row category. It is never judged by spelling,
// so Steady 2, Bold 10 and Stats Best 40 serve on their own rows
// and refuse on any other row.
const REGISTRY_NAMES = (() => {
  const byCategory = new Map();
  const add = (category, names) => {
    const set = byCategory.get(category) || new Set();
    for (const name of names) if (name) set.add(name);
    byCategory.set(category, set);
  };
  for (const def of BOARD_51_DEFS) {
    add(def.category, [def.name, ...def.aliases]);
  }
  for (const def of CATEGORY_DEFS) add(def.category, [def.name]);
  for (const [key, value] of FEATURED_REGISTRY) {
    add('featured12_' + key, [value[0]]);
    add(key, [value[0]]);
  }
  return byCategory;
})();
// A fixture identity names two sides around a v or vs separator.
// A single-token fixture is not a fixture identity.
const fixtureIdentity = (value) => {
  if (typeof value !== 'string') return false;
  const sides = value.trim().split(/\s+(?:v|vs\.?)\s+/i);
  return sides.length >= 2
    && /[A-Za-z0-9]/.test(sides[0])
    && /[A-Za-z0-9]/.test(sides.slice(1).join(' '));
};
// Extra code claim fence, structural form. Identity text is
// bound, not shape judged: leg fixture, market and outcome bind
// to the reload record leg tuple checked in
// produceBookingReceipts, row name binds to the registry name
// for the category, generation binds to the board generation,
// date binds to the calendar, event identity and specifier bind
// to their grammars. No club, league or display name is judged
// as a code token by spelling, and no word list decides. What
// refuses is a code claim in a field that carries no identity:
// a code-like key, a sharecode link, an unknown field, or free
// text presenting an uppercase six-character token as a code
// (whole field, after a code cue, split across separators, or
// carrying a digit anywhere in free text). A booking code is
// uppercase, so lowercase words are not code claims. Descriptive
// uppercase words inside a sentence are not claims either.
const hasExtraCodeClaim = (rawRow, allowedCodes, category,
  boardGeneration) => {
  if (!rawRow || typeof rawRow !== 'object') return false;
  const allowed = new Set([...allowedCodes, category,
    'BOOKED', 'EMPTY', 'ALIAS', 'SHORT', 'SHORT_SHIPPED']);
  // Identity tokens the reload-bound leg tuple proves. A whole
  // value in a descriptive field is identity text only when a
  // leg fixture, market or outcome carries it, in whatever case
  // that tuple spells it; otherwise it is an extra code claim,
  // whatever the field is named and wherever it nests.
  const identityTokens = new Set();
  for (const leg of Array.isArray(rawRow.legs) ? rawRow.legs : []) {
    if (!leg || typeof leg !== 'object') continue;
    for (const field of ['fixture', 'market', 'outcome']) {
      if (typeof leg[field] !== 'string') continue;
      for (const token of leg[field].matchAll(/[A-Za-z0-9]+/g)) {
        identityTokens.add(token[0].toUpperCase());
      }
    }
  }
  const seen = new WeakSet();
  // Stack entries: value, key, isLegField, parentIsLegsArray.
  const stack = [[rawRow, null, false, false]];
  let nodes = 0;
  while (stack.length) {
    const [value, key, isLegField, parentIsLegs] = stack.pop();
    nodes += 1;
    if (nodes > 100000) return true;
    if (typeof value === 'number') {
      const token = String(value);
      if (key && /code|share|link|url|href/i.test(key)
          && /^[A-Za-z0-9]{6}$/.test(token) && !allowed.has(token)) {
        return true;
      }
    } else if (typeof value === 'string') {
      const featuredKeys = [...FEATURED_REGISTRY.keys()];
      const knownByKey = {
        category: ADOPTED_51.has(value) || featuredKeys.includes(value)
          || featuredKeys.some((k) => value === 'featured12_' + k),
        row_id: featuredKeys.some((k) => value === 'featured12_' + k),
        source_key: featuredKeys.includes(value),
        key: ADOPTED_51.has(value) || featuredKeys.includes(value),
        section: value === 'featured12',
        status: ['BOOKED', 'EMPTY', 'ALIAS', 'SHORT', 'SHORT_SHIPPED',
          'empty', 'booked', 'alias', 'lawful_empty',
          'named_exception'].includes(value),
        primary_state: ['bookable', 'alias', 'lawful_empty',
          'named_exception'].includes(value),
        alias_of: ADOPTED_51.has(value)
          || featuredKeys.some((k) => value === 'featured12_' + k),
      };
      if (key in knownByKey && knownByKey[key]) continue;
      if (key === 'name') {
        const bound = REGISTRY_NAMES.get(category);
        const lawful = bound
          ? bound.has(value)
          : [...REGISTRY_NAMES.values()]
            .some((names) => names.has(value));
        if (!lawful) return true;
        continue;
      }
      if (['generation_id', 'generationId'].includes(key)) {
        // Generation identity binds to the board generation. Any
        // other value, however it is spelled, is not this board.
        if (!boardGeneration
            || value.trim() !== String(boardGeneration).trim()) {
          return true;
        }
        continue;
      }
      if (key === 'date') {
        const match = value.trim().match(/^(\d{4})-(\d{2})-(\d{2})$/);
        if (!match) return true;
        const year = Number(match[1]);
        const month = Number(match[2]);
        const day = Number(match[3]);
        const leap = year % 4 === 0
          && (year % 100 !== 0 || year % 400 === 0);
        const monthDays = [31, leap ? 29 : 28, 31, 30, 31, 30, 31,
          31, 30, 31, 30, 31][month - 1];
        if (month < 1 || month > 12 || day < 1 || day > monthDays) {
          return true;
        }
        continue;
      }
      if (key === 'event_id') {
        if (!/^(sr:match:[0-9]+|[0-9]+)$/.test(value.trim())) {
          return true;
        }
        continue;
      }
      if (key === 'specifier') {
        const text = value.trim();
        if (text && !/^[+-]?[0-9]+(\.[0-9]+)?$/.test(text)) {
          return true;
        }
        continue;
      }
      if (isLegField) {
        // Only the reload leg tuple fields are exempt from the
        // code claim fence, because the record proves them.
        // Fixture must name two sides. Descriptive fields such
        // as league, home, away, family, pick and selection are
        // not in the tuple, so they fall through to the fence
        // below like any other free text.
        if (key === 'fixture' && !fixtureIdentity(value)) {
          return true;
        }
        if (['fixture', 'market', 'outcome'].includes(key)) {
          continue;
        }
      }
      let decoded = value;
      for (let i = 0; i < 3; i += 1) {
        try { decoded = decodeURIComponent(decoded); } catch { break; }
      }
      for (const match of decoded
        .matchAll(/sharecode(?:=|%3d)([A-Za-z0-9]{6})/gi)) {
        if (!allowed.has(match[1])) return true;
      }
      const codeLikeKey = Boolean(key
        && /code|share|link|url|href/i.test(key));
      const whole = decoded.trim();
      // A whole value the leg tuple proves is identity text,
      // whatever descriptive field carries it and whether or
      // not it carries a digit. Field name is not identity, so
      // team, country, label and venue serve like home and
      // league. Identity keys and code-like keys are excluded:
      // those fields must carry their own identity or the row
      // code, never a club name. A sentence carrying the token
      // is not a whole value and still faces the fences below.
      const identityKey = ['category', 'row_id', 'rowId',
        'source_key', 'sourceKey', 'key', 'section', 'status',
        'primary_state', 'primaryState', 'alias_of', 'aliasOf',
        'name', 'generation_id', 'generationId', 'generation',
        'date', 'event_id', 'eventId', 'specifier', 'fixture',
        'market', 'outcome', 'slot'].includes(key);
      if (!codeLikeKey && !identityKey
          && identityTokens.has(whole.toUpperCase())) {
        continue;
      }
      if (/^[A-Za-z0-9]{6}$/.test(whole)
          && !allowed.has(whole)
          && (codeLikeKey || /^[A-Z0-9]{6}$/.test(whole))) {
        return true;
      }
      // Free-text tokens: a digit-bearing uppercase token anywhere
      // is a code claim; an all-letter uppercase token is a claim
      // only beside a code cue word.
      const words = [...decoded.matchAll(/[A-Za-z0-9]+/g)]
        .map((match) => match[0]);
      const cues = new Set(['use', 'code', 'share', 'load', 'enter',
        'try', 'booking', 'claim']);
      for (let i = 0; i < words.length; i += 1) {
        const token = words[i];
        if (!/^[A-Z0-9]{6}$/.test(token) || allowed.has(token)) {
          continue;
        }
        if (/[0-9]/.test(token)) return true;
        const before = (words[i - 1] || '').toLowerCase();
        const after = (words[i + 1] || '').toLowerCase();
        if (cues.has(before) || cues.has(after)) return true;
      }
      // Split claims: groups joining to one uppercase token, such
      // as BAN ANA or TEST-09, refuse. Lawful joined forms are
      // the registry line names and calendar dates.
      const groups = words
        .filter((group) => !['v', 'vs'].includes(group.toLowerCase()));
      const lawfulWindow = (slice, token) => {
        if (['FINAL4', 'TEMPO6', 'BEST40'].includes(token)) {
          return true;
        }
        const months = ['jan', 'feb', 'mar', 'apr', 'may', 'jun',
          'jul', 'aug', 'sep', 'oct', 'nov', 'dec'];
        return slice.length === 3
          && ['on', 'at'].includes(slice[0].toLowerCase())
          && /^[0-9]{1,2}$/.test(slice[1])
          && months.includes(slice[2].toLowerCase());
      };
      for (let i = 0; i < groups.length; i += 1) {
        let token = '';
        for (let j = i; j < groups.length && token.length < 6;
          j += 1) {
          token += groups[j];
          if (j > i && token.length === 6
              && /^[A-Z0-9]{6}$/.test(token)
              && !allowed.has(token)
              && !lawfulWindow(groups.slice(i, j + 1), token)) {
            return true;
          }
        }
      }
      // Longer uppercase words carrying a digit hide a code
      // window, such as TEST09X.
      for (const word of words) {
        if (word.length <= 6 || !/^[A-Z0-9]+$/.test(word)
            || !/[0-9]/.test(word)) continue;
        for (let i = 0; i + 6 <= word.length; i += 1) {
          const token = word.slice(i, i + 6);
          if (/[0-9]/.test(token) && !allowed.has(token)) {
            return true;
          }
        }
      }
    } else if (Array.isArray(value)) {
      if (seen.has(value)) continue;
      seen.add(value);
      for (const item of value) {
        stack.push([item, key, false, key === 'legs']);
      }
    } else if (value && typeof value === 'object') {
      if (seen.has(value)) continue;
      seen.add(value);
      for (const [childKey, item] of Object.entries(value)) {
        if (/^[A-Za-z0-9]{6}$/.test(childKey)
            && !allowed.has(childKey)
            && ((/[A-Za-z]/.test(childKey) && /[0-9]/.test(childKey))
              || /^[A-Z0-9]{6}$/.test(childKey))) return true;
        stack.push([item, childKey, parentIsLegs, false]);
      }
    }
  }
  return false;
};
// Fail closed by name on a hostile board shape, the same named
// refusal a malformed row earns, never a thrown producer.
function bookedPopulation(board, boardGeneration) {
  try { return bookedPopulationInner(board, boardGeneration); }
  catch { return 'booking_receipts_board_row_malformed'; }
}
function bookedPopulationInner(board, boardGeneration) {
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
  // Forged identity on the served and adopted surfaces:
  // category, name and status are identity fields, so a Feeling
  // Lucky, WhatsApp only, external dispatch or slot 12
  // placeholder claim there refuses by name. Descriptive free
  // text in other fields is judged by the code claim fence and
  // the Feeling Lucky claim scan, not by this identity check.
  const canonId = (v) => typeof v === 'string'
    ? foldConfusables(v).trim()
      .replace(/([a-z0-9])([A-Z])/g, '$1_$2')
      .replace(/[^a-zA-Z0-9]+/g, '_').replace(/^_+|_+$/g, '')
      .toLowerCase().replace('feelinglucky', 'feeling_lucky')
      .replace('slot12', 'slot_12')
      .replace('whats_app', 'whatsapp')
      .replace(/^featured12_/, '') : '';
  const forgedIdentity = (r) => [
      'feeling_lucky', 'feeling_lucky_whatsapp',
      'slot_12_pending_category', 'featured_slot_12',
      'whatsapp', 'whatsapp_only', 'external_dispatch',
      'named_exception',
    ].includes(canonId(r?.category))
    || canonId(r?.name).includes('feeling_lucky')
    || canonId(r?.name) === 'whatsapp_only'
    || ['whatsapp', 'whatsapp_only', 'external_dispatch']
      .includes(canonId(r?.status));
  const rows = [
    ...containers[0].map((row) => {
      const r = obj(row);
      return [r?.category, r?.code, r?.status, r !== null, r?.legs,
        isFeelingLuckyClaim(r), forgedIdentity(r), false,
        r?.primary_state ?? null, r?.alias_of ?? null, null, null, 0, r];
    }),
    ...containers[1].map((row) => {
      const r = obj(row);
      return [r?.category, r?.code, r?.status, r !== null, r?.legs,
        isFeelingLuckyClaim(r), forgedIdentity(r), false,
        r?.primary_state ?? null, r?.alias_of ?? null, null, null, 1, r];
    }),
    ...containers[2].map((row) => {
      const r = obj(row);
      const key = r?.source_key ?? r?.key ?? r?.category;
      // One identity form everywhere: featured12_<source_key>.
      // A bare colliding slug with no row identity refuses; it is
      // never guessed into the Featured section. Slot 12 is
      // signed_final_4 in the registry above, so the old
      // slot12_pending_category placeholder is not a registry
      // key and refuses as a mismatch, code or no code.
      const identity = nonEmpty(r?.row_id) ? r.row_id
        : nonEmpty(key) ? `featured12_${key}` : key;
      const registry = FEATURED_REGISTRY.get(key);
      // Alias identity fields bind to the same registry row:
      // camelCase identity spellings, id and slug, the row type,
      // and any alias code or link field. An alias code must be
      // the row code itself, a link needs a valid row code to
      // bind to, and booking_codes must bind to cleaned legs.
      // Feeling Lucky never mints, links or renders here: its
      // identity claim refuses above, and a code or link on a
      // codeless or empty featured row refuses here.
      const present = (f) => r?.[f] !== undefined
        && r?.[f] !== null && r?.[f] !== ''
        && !(Array.isArray(r?.[f]) && r[f].length === 0);
      const codeFields = ['booking_code', 'bookingCode',
        'shareCode', 'share_code'];
      const linkFields = ['loadUrl', 'load_url', 'loadURL', 'link',
        'href', 'url', 'sportybet_link', 'sportybetLink',
        'sportyBetLink', 'booking_link', 'share_url',
        'booking_url'];
      const validCode = typeof r?.code === 'string'
        && BOOKING_CODE.test(r.code) ? r.code : null;
      const hasAlias = [...codeFields, ...linkFields,
        'booking_codes', 'bookingCodes'].some(present);
      const expectedType = key === 'single_pick' ? 'single'
        : key === 'singles_basket' ? 'individual_codes'
          : 'accumulator';
      const aliasMismatch = codeFields.some(
          (f) => present(f) && r[f] !== validCode)
        || (linkFields.some(present) && !validCode)
        || bookingCodesRefuse({ ...r, key }, validCode)
        || (present('sourceKey') && r.sourceKey !== key)
        || (present('rowId') && r.rowId !== `featured12_${key}`)
        || ['id', 'slug'].some((f) => present(f) && r[f] !== key)
        || (present('type') && r.type !== expectedType)
        || (present('status') && !['BOOKED', 'SHORT_SHIPPED',
          'EMPTY', 'UNAVAILABLE', 'NAMED_EXCEPTION']
          .includes(r.status))
        || (EMPTY_ROW_STATUSES.has(r?.status) && hasAlias)
        || (Array.isArray(r?.legs)
          && r.legs.some((l) => !l || typeof l !== 'object'));
      const mismatch = aliasMismatch
        || (key != null && !registry)
        || (registry && r?.name != null && r.name !== registry[0])
        || (registry && r?.slot != null && r.slot !== registry[1])
        || (nonEmpty(r?.row_id)
          && r.row_id !== `featured12_${key}`)
        || (r?.source_key != null && r.source_key !== key)
        || (r?.key != null && r.key !== key)
        || (r?.category != null && r.category !== key)
        || (r?.section != null && r.section !== 'featured12')
        || (key != null && (!nonEmpty(r?.row_id)
          || r?.section !== 'featured12'
          || r?.slot !== registry?.[1]
          || r?.source_key !== key));
      return [
        identity, r?.code, r?.status, r !== null, r?.legs,
        isFeelingLuckyClaim(r), mismatch, true, r?.primary_state, r?.alias_of, key, r?.subentries, 2, r,
      ];
    }),
  ];
  if (rows.some((row) => row[5])) {
    return 'booking_receipts_feeling_lucky_board_refused';
  }
  const byCategory = new Map();
  const allCodeLegs = new Map();
  const seenCategories = new Set();
  const featuredCodeLegs = new Map();
  const featuredRowsById = new Map();
  for (const row of rows) {
    if (!row[7] || !row[1] || !Array.isArray(row[4])) continue;
    const legKeys = row[4].map((leg) => { const l = obj(leg) || {};
      return [l.fixture, l.event_id, l.market, l.specifier, l.outcome]
        .map((v) => typeof v === 'string' ? 'string:' + v : v == null ? '' : typeof v === 'number' ? 'number:' + v : 'object:' + JSON.stringify(v)); });
    const legSet = row[10] === 'singles_basket'
      ? JSON.stringify([legKeys[0]])
      : JSON.stringify([...legKeys].sort());
    featuredRowsById.set(row[0], { code: row[1],
      primaryState: row[8], legSet,
      slot: FEATURED_REGISTRY.get(row[10])?.[1] ?? 99 });
  }
  for (const [category, code, status, isRecord, legs, feeling,
    mismatch, isFeatured, primaryState, aliasOf, featuredKey,
    subentries, containerId, rawRow] of rows) {
    if (feeling) return 'booking_receipts_feeling_lucky_board_refused';
    if (mismatch) return 'booking_receipts_board_row_malformed';
    if (isFeatured && nonEmpty(category)) {
      if (seenCategories.has(category)) {
        return 'booking_receipts_board_row_malformed';
      }
      seenCategories.add(category);
    }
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
    const allowedCodes = new Set();
    if (typeof code === 'string' && code) allowedCodes.add(code);
    if (isFeatured && featuredKey === 'singles_basket'
        && Array.isArray(subentries)) {
      for (const entry of subentries) {
        if (typeof obj(entry)?.code === 'string') {
          allowedCodes.add(entry.code);
        }
      }
    }
    if (hasExtraCodeClaim(rawRow, allowedCodes, category,
        boardGeneration)) {
      return 'booking_receipts_board_row_malformed';
    }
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
      if (typeof category === 'string'
          && category.includes('forged:')) {
        return 'booking_receipts_board_row_malformed';
      }
      if (!isFeatured && primaryState != null
          && primaryState !== 'lawful_empty'
          && primaryState !== 'named_exception') {
        return 'booking_receipts_board_row_malformed';
      }
      if (isFeatured && Array.isArray(subentries)
          && subentries.some((entry) => obj(entry)?.code)) {
        return 'booking_receipts_board_row_malformed';
      }
      if (isFeatured && ((primaryState !== 'lawful_empty'
            && primaryState !== 'named_exception')
          || !['EMPTY', 'NAMED_EXCEPTION', 'UNAVAILABLE'].includes(status)
          || legBearing)) {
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
    if (isFeatured) {
      const registry = FEATURED_REGISTRY.get(featuredKey);
      if ((status !== 'BOOKED' && status !== 'SHORT_SHIPPED')
          || (primaryState !== 'bookable'
            && primaryState !== 'alias')
          || !Array.isArray(legs) || !registry
          || legs.length < registry[2] || legs.length > registry[3]) {
        return 'booking_receipts_board_row_malformed';
      }
    } else if (!['booked', 'short', 'alias',
        'BOOKED', 'SHORT_SHIPPED'].includes(status)) {
      return 'booking_receipts_board_row_malformed';
    }
    if (Array.isArray(legs) && legs.length > 50) {
      return 'booking_receipts_board_row_malformed';
    }
    if (!isFeatured && primaryState != null
        && !['bookable', 'alias'].includes(primaryState)) {
      return 'booking_receipts_board_row_malformed';
    }
    if (!isFeatured && codeless && primaryState != null
        && primaryState !== 'lawful_empty'
        && primaryState !== 'named_exception') {
      return 'booking_receipts_board_row_malformed';
    }
    if (!isFeatured && (!Array.isArray(legs) || legs.length === 0)) {
      return 'booking_receipts_board_row_malformed';
    }
    if (Array.isArray(legs) && legs.length > 0
        && legs.some((leg) => { const l = obj(leg) || {};
          const lineText = (l.market || '') + ' ' + (l.outcome || '');
          const parsedLine = lineText.match(
            /\b(over|under|total|handicap|spread)\s*([+-]?[0-9]+(?:\.[0-9]+)?)(?![A-Za-z0-9.])/i);
          const lineLawful = parsedLine
            && (!/over|under|total/i.test(parsedLine[1])
              || Number(parsedLine[2]) > 0);
          const needsSpecifier = /\b(over|under|total|handicap|spread)\b/i
              .test(lineText) && !lineLawful;
          const specifierText = typeof l.specifier === 'number'
            ? String(l.specifier)
            : typeof l.specifier === 'string' ? l.specifier.trim() : '';
          const hasSpecifier = /^[+-]?[0-9]+(?:\.[0-9]+)?$/
              .test(specifierText)
            && (!/\b(over|under|total)\b/i.test(lineText)
              || Number(specifierText) > 0)
            && (l.specifier == null || l.specifier === '' || specifierText);
          return ![l.fixture, l.market, l.outcome]
            .every((v) => typeof v === 'string' && v.trim())
            || !((l.bookie_odds ?? l.odds) > 1)
            || !(typeof l.event_id === 'string' && l.event_id.trim())
            || (needsSpecifier && !hasSpecifier)
            || (l.specifier != null && l.specifier !== '' && !hasSpecifier)
            || (lineLawful && specifierText && hasSpecifier
              && /over|under|total/i.test(parsedLine[1])
              && Number(specifierText) !== Number(parsedLine[2])); })) {
      return 'booking_receipts_board_row_malformed';
    }
    if (!isFeatured && Array.isArray(legs)) {
      const keys = legs.map((leg) => { const l = obj(leg) || {};
        return JSON.stringify([l.fixture, l.event_id, l.market,
          l.specifier, l.outcome]
          .map((v) => typeof v === 'string' ? 'string:' + v : v == null ? '' : typeof v === 'number' ? 'number:' + v : 'object:' + JSON.stringify(v))); });
      if (new Set(keys).size !== keys.length) {
        return 'booking_receipts_board_row_malformed';
      }
    }
    if (isFeatured && Array.isArray(legs)) {
      const legKeys = legs.map((leg) => {
        const l = obj(leg) || {};
        return JSON.stringify([l.fixture, l.event_id, l.market,
          l.specifier, l.outcome]
          .map((v) => typeof v === 'string' ? 'string:' + v : v == null ? '' : typeof v === 'number' ? 'number:' + v : 'object:' + JSON.stringify(v)));
      });
      if (new Set(legKeys).size !== legKeys.length) {
        return 'booking_receipts_board_row_malformed';
      }
      const legSet = featuredKey === 'singles_basket'
        ? JSON.stringify([JSON.parse(legKeys[0])])
        : JSON.stringify(legKeys.map((k) => JSON.parse(k)).sort());
      if (featuredCodeLegs.has(code)
          && featuredCodeLegs.get(code) !== legSet) {
        return 'booking_receipts_board_code_conflict';
      }
      if (featuredCodeLegs.has(code) && primaryState !== 'alias') {
        const group = rows.filter((row) => row[7] && row[1] === code);
        const earliestSlot = Math.min(...group.map((row) =>
          FEATURED_REGISTRY.get(row[10])?.[1] ?? 99));
        const thisSlot = FEATURED_REGISTRY.get(featuredKey)?.[1] ?? 99;
        if (thisSlot !== earliestSlot
            || group.some((row) => row[8] === 'bookable'
              && row[0] !== category)) {
          return 'booking_receipts_board_code_conflict';
        }
      }
      if (allCodeLegs.has(code) && allCodeLegs.get(code) !== legSet) {
        return 'booking_receipts_board_code_conflict';
      }
      featuredCodeLegs.set(code, legSet);
      allCodeLegs.set(code, legSet);
      if (primaryState === 'alias') {
        const target = featuredRowsById.get(aliasOf);
        if (!target || target.code !== code
            || target.primaryState !== 'bookable'
            || target.slot >= FEATURED_REGISTRY.get(featuredKey)[1]
            || target.legSet !== legSet) {
          return 'booking_receipts_board_code_conflict';
        }
      }
      featuredRowsById.set(category, { code, primaryState, legSet,
        slot: FEATURED_REGISTRY.get(featuredKey)[1] });
    }
    if (!isFeatured) {
      const adoptedLegs = Array.isArray(legs)
        ? JSON.stringify(legs.map((leg) => {
            const l = obj(leg) || {};
            return [l.fixture, l.event_id, l.market, l.specifier,
              l.outcome].map((v) => typeof v === 'string' ? 'string:' + v : v == null ? '' : typeof v === 'number' ? 'number:' + v : 'object:' + JSON.stringify(v));
          }).sort()) : null;
      if (allCodeLegs.has(code)
          && allCodeLegs.get(code) !== adoptedLegs) {
        return 'booking_receipts_board_code_conflict';
      }
      if (allCodeLegs.has(code) && status !== 'alias'
          && ![...byCategory].some(([cat, c]) => c === code
            && cat === category)) {
        const group = rows.filter((row) => !row[7] && row[1] === code);
        const order = [...ADOPTED_51];
        const earliest = group.map((row) => row[0])
          .sort((a, b) => order.indexOf(a) - order.indexOf(b))[0];
        if (category !== earliest) {
          return 'booking_receipts_board_code_conflict';
        }
      }
      if (adoptedLegs !== null && !allCodeLegs.has(code)) {
        allCodeLegs.set(code, adoptedLegs);
      }
    }
    if (isFeatured && featuredKey === 'singles_basket') {
      if (!Array.isArray(subentries)
          || subentries.length !== legs.length) {
        return 'booking_receipts_board_row_malformed';
      }
      const seenSub = new Map();
      for (let index = 0; index < subentries.length; index += 1) {
        const entry = obj(subentries[index]) || {};
        const subCode = entry.code;
        if (typeof subCode !== 'string'
            || !BOOKING_CODE.test(subCode)
            || (index === 0 && subCode !== code)) {
          return 'booking_receipts_board_code_invalid';
        }
        const leg = obj(legs[index]) || {};
        const legKey = JSON.stringify([leg.fixture, leg.event_id,
          leg.market, leg.specifier, leg.outcome]
          .map((v) => typeof v === 'string' ? 'string:' + v : v == null ? '' : typeof v === 'number' ? 'number:' + v : 'object:' + JSON.stringify(v)));
        if (seenSub.has(subCode) && seenSub.get(subCode) !== legKey) {
          return 'booking_receipts_board_code_conflict';
        }
        seenSub.set(subCode, legKey);
        if (entry.alias_of != null) {
          const target = featuredRowsById.get(entry.alias_of);
          if (!target || target.code !== subCode
              || target.slot >= 2
              || target.legSet !== JSON.stringify([JSON.parse(legKey)])) {
            return 'booking_receipts_board_code_conflict';
          }
        }
        const subLegSet = JSON.stringify([JSON.parse(legKey)]);
        if (allCodeLegs.has(subCode)
            && allCodeLegs.get(subCode) !== subLegSet
            && !(index === 0 && subCode === code)) {
          return 'booking_receipts_board_code_conflict';
        }
        if (!allCodeLegs.has(subCode)) allCodeLegs.set(subCode, subLegSet);
        byCategory.set(category + '#' + index, subCode);
      }
    }
    if (byCategory.has(category) && byCategory.get(category) !== code) {
      return 'booking_receipts_board_code_conflict';
    }
    byCategory.set(category, code);
  }
  const adoptedCodeGroups = new Map();
  for (const row of rows) {
    if (row[7] || !row[1] || row[12] !== 1) continue;
    if (!adoptedCodeGroups.has(row[1])) adoptedCodeGroups.set(row[1], []);
    adoptedCodeGroups.get(row[1]).push(row);
  }
  for (const group of adoptedCodeGroups.values()) {
    if (group.length > 1) {
      const order = [...ADOPTED_51];
      const sorted = [...group].sort((a, b) =>
        order.indexOf(a[0]) - order.indexOf(b[0]));
      const primaries = group.filter((row) =>
        (row[8] ?? (row[2] === 'alias' ? 'alias' : 'bookable'))
          !== 'alias');
      if (primaries.length !== 1 || primaries[0][0] !== sorted[0][0]) {
        return 'booking_receipts_board_code_conflict';
      }
    }
  }
  const featuredKeys = rows.filter((row) => row[7])
    .map((row) => row[10]);
  const board51Cats = rows.filter((row) => row[12] === 1)
    .map((row) => row[0]);
  if (featuredKeys.length !== 12
      || new Set(featuredKeys).size !== 12
      || ![...FEATURED_REGISTRY.keys()]
        .every((key) => featuredKeys.includes(key))
      || board51Cats.length !== 51
      || new Set(board51Cats).size !== 51
      || board51Cats.some((cat) => !ADOPTED_51.has(cat))
      || rows.filter((row) => row[12] === 0).length !== 51
      || rows.filter((row) => row[12] === 0)
        .some((row) => !ADOPTED_51.has(row[0]))
      || new Set(rows.filter((row) => row[12] === 0 && row[0] != null)
          .map((row) => row[0])).size
        !== rows.filter((row) => row[12] === 0 && row[0] != null).length
      || rows.filter((row) => row[12] === 0 && row[0] != null)
        .some((row) => { const mirror = rows.find(
            (x) => x[12] === 1 && x[0] === row[0]);
          return !mirror || mirror[1] !== row[1]
            || mirror[2] !== row[2] || mirror[8] !== row[8]
            || mirror[9] !== row[9]; })) {
    return 'booking_receipts_board_row_malformed';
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
// code, the board generation and the exact leg tuple (fixture,
// market, outcome, specifier, event identity) the board row
// carries, so a partial set can never earn pipeline proof while
// other booked categories were never reload-verified, and leg
// identity text is proved by the record instead of judged by
// spelling. Records naming a category or code outside the
// population, a wrong generation, a non-exact reload, a leg
// tuple the board row does not carry, or a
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
  const population = bookedPopulation(board,
    identity.generation_id);
  if (typeof population === 'string') return refuse(population);
  if (population.size === 0) return refuse('booking_receipts_no_booked_codes');
  const records = arr(reloadRecords);
  if (records.length === 0) return refuse('booking_receipts_none_recorded');
  if (records.length > 512) {
    return refuse('booking_receipts_board_row_malformed');
  }
  const categoryCode = new Map();
  for (const [code, categories] of population) {
    for (const category of categories) categoryCode.set(category, code);
  }
  const legsByCategory = new Map();
  for (const row of [...(board?.slips || []), ...(board?.board51 || []),
      ...((Array.isArray(board?.featured12) ? board.featured12
        : board?.featured12?.slips) || [])]) {
    const category = row?.row_id ?? row?.category;
    if (category && Array.isArray(row?.legs)) {
      legsByCategory.set(category, row.legs.slice(0, 50).map((leg) => ({
        fixture: leg?.fixture, market: leg?.market,
        outcome: leg?.outcome, specifier: leg?.specifier ?? '',
        event_id: leg?.event_id ?? '' })));
    }
    if (category && Array.isArray(row?.subentries)) {
      row.subentries.forEach((sub, index) => {
        const leg = row.legs?.[index];
        if (leg) legsByCategory.set(category + '#' + index, [{
          fixture: leg.fixture, market: leg.market,
          outcome: leg.outcome, specifier: leg.specifier ?? '',
          event_id: leg.event_id ?? '' }]);
      });
    }
  }
  const legTuple = (leg) => JSON.stringify(
    [leg?.fixture, leg?.market, leg?.outcome,
      leg?.specifier ?? '', leg?.event_id ?? '']
      .map((v) => typeof v === 'string' ? 'string:' + v
        : v == null ? ''
          : typeof v === 'number' ? 'number:' + v
            : 'object:' + JSON.stringify(v)));
  const legSetOf = (legs) => Array.isArray(legs)
    ? JSON.stringify(legs.map(legTuple).sort()) : null;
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
      || reloadExact !== true
      || legSetOf(r.legs) === null
      || legSetOf(r.legs)
        !== legSetOf(legsByCategory.get(r.category))) {
      return refuse('booking_receipts_record_unbound');
    }
    seenCategories.add(r.category);
    verifiedCodes.add(r.code);
  }
  if (verifiedCodes.size !== population.size) {
    return refuse('booking_receipts_incomplete');
  }
  const receipts = [...population].map(([code, categories]) => ({
    category: categories.find((c) => !c.includes('#')) ?? categories[0],
    categories: [...categories],
    code,
    generation_id: identity.generation_id,
    booking_reload_exact: true,
    legs: legsByCategory.get(categories.find((c) => !c.includes('#')) ?? categories[0]) || [],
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
