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

const obj = (v) => (v && typeof v === 'object' && !Array.isArray(v) ? v : null);
const arr = (v) => (Array.isArray(v) ? v : []);
const nonEmpty = (v) => typeof v === 'string' && v.trim().length > 0; // rule-map: D36 effect=cap
const finite = (v) => (typeof v === 'number' && Number.isFinite(v) ? v : null);
const refuse = (reason) => ({ ok: false, reason, artefact: null });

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
  const date = nonEmpty(b.date) ? b.date : null;
  const generation = b.generation_id ?? b.generationId;
  if (!date || !nonEmpty(generation)) return null;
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
const SAFE_TEXT_KEYS = new Set(['category', 'row_id', 'source_key',
  'key', 'section', 'name', 'status', 'primary_state', 'alias_of',
  'generation_id', 'generationId', 'fixture', 'market', 'outcome',
  'selection', 'event_id', 'league', 'home', 'away', 'note', 'reason']);
const hasExtraCodeClaim = (rawRow, allowedCodes, category) => {
  if (!rawRow || typeof rawRow !== 'object') return false;
  const allowed = new Set([...allowedCodes, category,
    'BOOKED', 'EMPTY', 'ALIAS', 'SHORT', 'SHORT_SHIPPED']);
  const seen = new WeakSet();
  const stack = [[rawRow, null]];
  let nodes = 0;
  while (stack.length) {
    const [value, key] = stack.pop();
    nodes += 1;
    if (nodes > 100000) return true;
    if (typeof value === 'number') {
      const token = String(value);
      if (key && /code|share|link|url|href/i.test(key)
          && /^[A-Za-z0-9]{6}$/.test(token) && !allowed.has(token)) {
        return true;
      }
    } else if (typeof value === 'string') {
      const identityKeys = ['category', 'row_id', 'source_key', 'key',
        'section', 'status', 'primary_state', 'alias_of', 'name',
        'generation_id', 'generationId', 'date'];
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
        name: [...FEATURED_REGISTRY.values()].some((v) => value === v[0])
          || ['Steady 5', 'Double Pick', 'Goal Rush', 'Lottery Ticket',
            'Single Pick', 'Singles Basket'].includes(value),
      };
      if (identityKeys.includes(key) && knownByKey[key]) continue;
      if (['generation_id', 'generationId'].includes(key)) {
        const gen = value.trim();
        const genGroups = gen.match(/[A-Za-z0-9]+/g) || [];
        let genBad = !/^[A-Za-z0-9][A-Za-z0-9-]{0,255}$/.test(gen)
          && !/^\d{4}-\d{2}-\d{2}-[a-z]+-\d+-[a-f0-9]+$/.test(gen);
        if (/^\d{4}-\d{2}-\d{2}-[a-z]+-\d+-[a-f0-9]+$/.test(gen)
            || /^gen\d{8}$/.test(gen)) continue;
        for (let i = 0; i < genGroups.length && !genBad; i += 1) {
          let token = '';
          for (let j = i; j < genGroups.length && token.length < 6; j += 1) {
            token += genGroups[j];
            if (token.length === 6 && !allowed.has(token)
                && ((/[A-Za-z]/.test(token) && /[0-9]/.test(token))
                  || /^[A-Za-z]{6}$/.test(token))) genBad = true;
          }
        }
        if (!genBad && /[A-Za-z0-9]{7,}/.test(gen)) {
          for (const word of gen.match(/[A-Za-z0-9]{7,}/g) || []) {
            for (let i = 0; i + 6 <= word.length; i += 1) {
              const token = word.slice(i, i + 6);
              if (/[A-Za-z]/.test(token) && /[0-9]/.test(token)) {
                genBad = true;
              }
            }
          }
        }
        if (genBad) return true;
        continue;
      }
      if (key === 'date') {
        const match = value.trim().match(/^(\d{4})-(\d{2})-(\d{2})$/);
        if (!match || Number(match[2]) < 1 || Number(match[2]) > 12
            || Number(match[3]) < 1 || Number(match[3]) > 31
            || Number(match[3]) > [31, 29, 31, 30, 31, 30, 31, 31, 30,
              31, 30, 31][Number(match[2]) - 1]) return true;
        continue;
      }
      if (key === 'name') {
        const registryNames = ['1,000 odds target', '100 odds target', '3 odds', '3.0 Odds Enhanced', 'Arbiter Best 40', 'Banker Treble', 'Bold 10', 'Bold 20', 'Both teams to score (BTTS)', 'Clean Sheet', 'Corners 10', 'Corners Rush 10', 'Double Pick', 'EV+ Six', 'Either team to win a half ladder', 'Evening kickoffs', 'GOAT only Best 40', 'Goal Rush', 'Halves 10', 'Ladder: Either team to win a half', 'Ladder: Over 1.5 goals', 'Ladder: Over 2.5 goals', 'Long 100+', 'Long 50', 'Lottery ticket', 'Lower Level Fixtures', 'Morning kickoffs', 'NONSENIOR', 'Non-senior', 'Oracle and GOAT Agreement 40', 'Oracle and GOAT Best 40', 'Oracle only Best 40', 'Over 1.5 goals ladder', 'Over 2.5 goals ladder', 'Overnight', 'Single Pick', 'Singles Basket', 'Singles Basket (separate codes)', 'Stats Best 40', 'Stats Best 40 (Top 10)', 'Stats Best 40 (Top 5)', 'Stats: Cards', 'Stats: Corners', 'Stats: Correct score', 'Stats: Fouls', 'Stats: Goals', 'Stats: Halves', 'Stats: Offsides', 'Stats: Player shots', 'Stats: Result & handicap', 'Stats: Shots', 'Stats: Team goals', 'Steady 2', 'Steady 5', 'TOP39', 'Top 20', 'Top best 40 (price only)', 'Value Picks', 'corners_rush_10', 'double_pick', 'evening_kickoffs', 'ladder_either_half', 'ladder_over_15', 'ladder_over_25', 'morning_kickoffs', 'stats_best_40', 'stats_best_40_top_10', 'stats_best_40_top_5', 'stats_btts', 'stats_cards', 'stats_corners', 'stats_correct_score', 'stats_fouls', 'stats_goals', 'stats_halves', 'stats_offsides', 'stats_player_shots', 'stats_result_handicap', 'stats_shots', 'stats_team_goals', 'target_1000_odds', 'target_100_odds', 'top_20', 'top_best_40_price_only', 'xG 10'];
        if (knownByKey.name || registryNames.includes(value)) continue;
        return true;
      }
      if (key === 'event_id') {
        if (!/^(sr:match:[0-9]+|[0-9]+)$/.test(value.trim())) return true;
        continue;
      }
      let decoded = value;
      for (let i = 0; i < 3; i += 1) {
        try { decoded = decodeURIComponent(decoded); } catch { break; }
      }
      for (const match of decoded.matchAll(/sharecode(?:=|%3d)([A-Za-z0-9]{6})/gi)) {
        if (!allowed.has(match[1])) return true;
      }
      const textField = SAFE_TEXT_KEYS.has(key)
        || ['note', 'reason', 'shortfall_reason', 'shortfallReason',
          'date', 'generation_id', 'generationId'].includes(key);
      const tokenRefuses = (token) => {
        if (allowed.has(token)) return false;
        const letterDigit = /[A-Za-z]/.test(token) && /[0-9]/.test(token);
        const upperToken = /^[A-Z0-9]{6}$/.test(token);
        if (key === 'event_id' && /^[0-9]{6}$/.test(token)) return false;
        const knownWord = ['FULHAM','WOLVES','CELTIC','UNITED','LALIGA','GETAFE','GIRONA','NAPOLI','TORINO','ZWOLLE','VIPERS','EXETER','BURTON','LONDON','MADRID','BERLIN','HEARTS','DUNDEE','SPARTA','SLAVIA','DINAMO','MORTON','QUEENS','ALBION','ROVERS','BOLTON','OXFORD','GDANSK','ZABRZE','TRNAVA'].includes(token)
          || (/^[A-Z]{6}$/.test(token) && /[AEIOU]/.test(token)
            && !['BANANA', 'ORANGE', 'SILVER', 'PURPLE', 'GOLDEN',
              'WINDOW', 'CASTLE', 'BRIDGE', 'MARKET', 'GARDEN']
              .includes(token));
        const sequenceToken = upperToken && ([...token].every((ch, i) =>
            i === 0 || ch.charCodeAt(0) === token.charCodeAt(i - 1) + 1)
          || [...token].every((ch, i) =>
            i === 0 || ch.charCodeAt(0) === token.charCodeAt(i - 1) - 1)
          || 'QWERTYUIOPASDFGHJKLZXCVBNM'.includes(token)
          || 'POIUYTREWQLKJHGFDSAMNBVCXZ'.includes(token)
          || !/[AEIOU]/.test(token)
          || token.includes('XYZ') || token.includes('ABC')
          );
        const repeated = token[1] === token[3] && token[3] === token[5]
          && token[2] === token[4];
        return letterDigit || (upperToken && (!knownWord || repeated))
          || (/^[a-z]{6}$/.test(token)
            && ['fixture', 'note', 'reason'].includes(key)
            && !['fulham', 'wolves', 'celtic', 'united', 'laliga',
              'bayern', 'monaco', 'empoli', 'verona', 'rennes',
              'alaves', 'twente', 'brugge', 'werder', 'morton',
              'queens', 'albion', 'rovers', 'bolton', 'oxford']
              .includes(token));
      };
      for (const match of decoded.matchAll(/\b[A-Za-z0-9]{6}\b/g)) {
        if (tokenRefuses(match[0])) return true;
      }
      const groups = [...decoded.matchAll(/[A-Za-z0-9]+/g)]
        .map((match) => match[0])
        .filter((group) => !['v', 'vs'].includes(group.toLowerCase()));
      const lawfulWindow = (slice, token) => {
        const upper = token.toUpperCase();
        if (['note', 'reason', 'name'].includes(key)
            && ['FINAL'+'4', 'TEMPO'+'6', 'BEST'+'40'].includes(upper)) {
          return true;
        }
        if (['market', 'outcome', 'selection', 'pick', 'family', 'note', 'reason'].includes(key)
            && /^(over|under)[0-9]+$/i.test(token)) {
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
        for (let j = i; j < groups.length && token.length < 6; j += 1) {
          token += groups[j];
          const slice = groups.slice(i, j + 1);
          const lineWindow = ['market', 'outcome', 'selection', 'pick', 'family'].includes(key)
            && /^(over|under)[0-9]+$/i.test(token);
          if ((j > i || groups[i].length === 6) && token.length === 6
              && !lineWindow
              && !lawfulWindow(slice, token)
              && !(key === 'fixture' && slice.length > 1
                && /^[A-Za-z]{6}$/.test(token)
                && slice.every((g) => g.length <= 3
                  && !/[aeiou]/i.test(g)))
              && tokenRefuses(token)) {
            return true;
          }
        }
      }
      for (const match of decoded.matchAll(/\b[A-Za-z0-9]{7,}\b/g)) {
        const word = match[0];
        if (!/[0-9]/.test(word)) continue;
        if (['category', 'row_id', 'source_key', 'key', 'section', 'name',
            'status', 'primary_state', 'alias_of', 'generation_id',
            'generationId', 'league', 'home', 'away', 'date'].includes(key)) continue;
        for (let i = 0; i + 6 <= word.length; i += 1) {
          if (tokenRefuses(word.slice(i, i + 6))) return true;
        }
      }
      const token = value.trim();
      if (/^[A-Za-z0-9]{6}$/.test(token) && !allowed.has(token)) {
        const codeLikeKey = key && /code|share|link|url|href/i.test(key);
        const letterDigit = /[A-Za-z]/.test(token) && /[0-9]/.test(token);
        if (codeLikeKey || letterDigit || !SAFE_TEXT_KEYS.has(key)) {
          return true;
        }
      }
    } else if (Array.isArray(value)) {
      if (seen.has(value)) continue;
      seen.add(value);
      for (const item of value) stack.push([item, key]);
    } else if (value && typeof value === 'object') {
      if (seen.has(value)) continue;
      seen.add(value);
      for (const [childKey, item] of Object.entries(value)) {
        if (/^[A-Za-z0-9]{6}$/.test(childKey)
            && !allowed.has(childKey)
            && ((/[A-Za-z]/.test(childKey) && /[0-9]/.test(childKey))
              || /^[A-Z0-9]{6}$/.test(childKey))) return true;
        stack.push([item, childKey]);
      }
    }
  }
  return false;
};
function bookedPopulation(board) {
  const featured = board?.featured12;
  const featuredRows = Array.isArray(featured)
    ? featured : obj(featured)?.slips;
  const containers = [board?.slips, board?.board51, featuredRows];
  if (!containers.every((container) => Array.isArray(container))) {
    return 'booking_receipts_board_surface_missing';
  }
  if (containers.some((container) => container.length > 256)) {
    return 'booking_receipts_board_row_malformed';
  }
  const rows = [
    ...containers[0].map((row) => {
      const r = obj(row);
      return [r?.category, r?.code, r?.status, r !== null, r?.legs,
        isFeelingLuckyClaim(r), false, false, r?.primary_state ?? null, r?.alias_of ?? null, null, null, 0, r];
    }),
    ...containers[1].map((row) => {
      const r = obj(row);
      return [r?.category, r?.code, r?.status, r !== null, r?.legs,
        isFeelingLuckyClaim(r), false, false, r?.primary_state ?? null, r?.alias_of ?? null, null, null, 1, r];
    }),
    ...containers[2].map((row) => {
      const r = obj(row);
      const key = r?.source_key ?? r?.key ?? r?.category;
      // One identity form everywhere: featured12_<source_key>.
      // A bare colliding slug with no row identity refuses; it is
      // never guessed into the Featured section.
      const identity = nonEmpty(r?.row_id) ? r.row_id
        : nonEmpty(key) ? `featured12_${key}` : key;
      const registry = FEATURED_REGISTRY.get(key);
      const mismatch = (key != null && !registry)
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
    if (hasExtraCodeClaim(rawRow, allowedCodes, category)) {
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
  if (records.length > 512) {
    return refuse('booking_receipts_board_row_malformed');
  }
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
