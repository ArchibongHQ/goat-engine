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

// Forbidden Featured identity at any nesting depth, same
// canonicalisation as the served surface: confusable and accent
// fold, compact form, leet-aware patterns for Feeling Lucky,
// WhatsApp, slot 12, external dispatch and named exception.
// Free text and top identity fields bound elsewhere are
// excluded; an unlisted-script letter in the identity region
// also refuses. A forged row earns no booking receipt.
const CONFUSABLES = { '\u0410':'A','\u0412':'B','\u0415':'E','\u041a':'K','\u041c':'M','\u041d':'H','\u041e':'O','\u0420':'P','\u0421':'C','\u0422':'T','\u0425':'X','\u0406':'I','\u0408':'J','\u0405':'S','\u04ba':'H','\u0430':'a','\u0432':'b','\u0435':'e','\u043a':'k','\u043c':'m','\u043d':'h','\u043e':'o','\u0440':'p','\u0441':'c','\u0442':'t','\u0445':'x','\u0443':'y','\u0456':'i','\u0457':'i','\u0458':'j','\u0455':'s','\u04bb':'h','\u0391':'A','\u0392':'B','\u0395':'E','\u0397':'H','\u0399':'I','\u039a':'K','\u039c':'M','\u039d':'N','\u039f':'O','\u03a1':'P','\u03a4':'T','\u03a7':'X','\u0396':'Z','\u03b1':'a','\u03b5':'e','\u03b9':'i','\u03ba':'k','\u03bd':'v','\u03bf':'o','\u03c1':'p','\u03c4':'t','\u03c5':'u','\u03c7':'x','\u03c9':'w' };
const foldConfusables = (v) => typeof v === 'string'
  ? v.normalize('NFKC').normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/[\u0391-\u03c9\u0406\u0408\u0405\u0410-\u044f\u0456\u0457\u0458\u0455\u04ba\u04bb]/g,
      (c) => CONFUSABLES[c] ?? c)
    .replace(/[\u200b-\u200d\u2060\ufeff\u180e\u00ad]/g, '')
  : v;
const IDENTITY_TARGETS = [['feeling', 1], ['whatsapp', 2],
  ['slottwelve', 2], ['twelfthslot', 2], ['externaldispatch', 2],
  ['namedexception', 2]];
const editWithin = (a, b, limit) => {
  if (Math.abs(a.length - b.length) > limit) return false;
  let prev = Array.from({ length: b.length + 1 }, (_, i) => i);
  let prev2 = null;
  for (let i = 1; i <= a.length; i++) {
    const cur = [i];
    let rowMin = i;
    for (let j = 1; j <= b.length; j++) {
      let cost = Math.min(prev[j] + 1, cur[j - 1] + 1,
        prev[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
      if (prev2 && i > 1 && j > 1 && a[i - 1] === b[j - 2]
        && a[i - 2] === b[j - 1]) {
        cost = Math.min(cost, prev2[j - 2] + 1);
      }
      cur.push(cost); rowMin = Math.min(rowMin, cost);
    }
    if (rowMin > limit) return false;
    prev2 = prev; prev = cur;
  }
  return prev[b.length] <= limit;
};
const forbiddenText = (text) => {
  if (typeof text !== 'string') return false;
  const folded = foldConfusables(text).toLowerCase()
    .replace(/\b(fans|market|and|the|legs|leg|slip|slips|pool|channel|note|only)\b/g, ' ');
  const leet = { 0: 'o', 1: 'l', 3: 'e', 4: 'a', 5: 's', 6: 'g',
    7: 't', 9: 'g', '@': 'a', $: 's', '!': 'i', '+': 't', z: 's' };
  const words = folded.split(/[^a-z0-9@$!+]+/).filter(Boolean)
    .map((w) => w.replace(/ph/g, 'f').replace(/vv/g, 'w')
      .split('').map((c) => leet[c] || c).join('')
      .replace(/[^a-z]/g, ''))
    .filter(Boolean);
  const slotWords = folded.split(/[^a-z0-9]+/).filter(Boolean)
    .map((w) => w.replace(/l/g, '1').replace(/z/g, '2')
      .replace(/o/g, '0').replace(/s/g, '5'));
  for (let i = 0; i < words.length; i++) {
    let joined = '';
    for (let k = 0; k < 6 && i + k < words.length; k++) {
      joined += words[i + k];
      for (const [target, limit] of IDENTITY_TARGETS) {
        if (joined.includes(target)) return true;
        if (Math.abs(joined.length - target.length) <= limit + 1
          && editWithin(joined, target, limit)) return true;
      }
    }
    let slotJoined = '';
    for (let k = 0; k < 6 && i + k < slotWords.length; k++) {
      slotJoined += slotWords[i + k];
      if (slotJoined.includes('slot12')
        || slotJoined.includes('510t12')) return true;
      if (Math.abs(slotJoined.length - 6) <= 2
        && (editWithin(slotJoined, 'slot12', 1)
          || editWithin(slotJoined, '510t12', 1))) return true;
    }
  }
  for (let i = 0; i < words.length; i++) {
    if (editWithin(words[i], 'feeling', 2)
      && ((words[i + 1] && editWithin(words[i + 1], 'lucky', 1))
        || (words[i - 1] && editWithin(words[i - 1], 'lucky', 1)))) {
      return true;
    }
  }
  return false;
};
const FRAGMENT_HONEST = new Set(['pool', 'at', 'live', 'left', 'legs',
  'only', 'three', 'today', 'never', 'below', 'joint', 'floor', 'odds',
  'value', 'strict', 'lawful', 'padded', 'target', 'rebind', 'source',
  'within', 'before', 'market', 'single', 'double', 'chance', 'steady',
  'basket', 'filled', 'closed', 'united', 'madrid', 'bolton', 'oxford',
  'celtic', 'fulham', 'wolves', 'palace', 'forest', 'hearts', 'galaxy',
  'munich', 'over', 'under', 'draw', 'home', 'away', 'both', 'team',
  'half', 'first', 'second', 'clean', 'sheet', 'goals', 'score',
  'match', 'winner', 'totals', 'halves', 'result', 'cards', 'corners',
  'handicap', 'versus', 'with', 'from', 'into', 'this', 'that', 'will',
  'as', 'roma', 'rc', 'lens', 'og', 'nice', 'ain', 'fc', 'ac', 'sv', 'cd', 'us', 'az', 'real', 'west', 'ham', 'vale', 'york', 'city', 'town', 'bury', 'elche', 'eibar', 'inter', 'milan', 'aston', 'villa', 'leeds', 'barca', 'betis', 'porto', 'lecce', 'genoa', 'parma', 'como', 'pisa', 'bari', 'lazio', 'monza', 'hull', 'luton', 'stoke', 'derby', 'ross', 'dundee', 'st', 'mirren', 'county', 'albion',
  'been', 'have', 'more', 'than', 'then', 'when', 'what', 'your']);
const fragmentPair = (text) => {
  const toks = String(text).split(/[^A-Za-z0-9]+/).filter(Boolean);
  const frags = toks.filter((w) => w.length >= 2 && w.length <= 5
    && /[A-Za-z]/.test(w)

    && !FRAGMENT_HONEST.has(w.toLowerCase()));
  if (frags.length > 80) return true;
  for (let i = 0; i < frags.length; i++) {
    for (let j = i + 1; j < frags.length; j++) {
      const joined = (frags[i] + frags[j]).toLowerCase();
      if (joined.length === 6
        && !['drawno', 'homeor', 'ordraw', 'alahli', 'ahlial', 'betbet', 'drawal', 'noahli', 'asroma', 'rclens', 'ognice', 'aldraw', 'ahlino']
          .includes(joined)) return true;
    }
  }
  return false;
};
const forbiddenIdentity = (row) => {
  try {
    if (!row || typeof row !== 'object') return true;
    if (Array.isArray(row.legs) && row.legs.length > 50) return true;
    for (const [k, v] of Object.entries(row)) {
      if (k !== 'legs' && k !== 'booking_codes' && k !== 'guidance'
        && v && typeof v === 'object') return true;
    }
    if (Array.isArray(row.legs)) {
      for (const leg of row.legs) {
        if (leg && typeof leg === 'object') {
          for (const [k, v] of Object.entries(leg)) {
            if (!['sharp_record', 'oracle_pick', 'goat_pick', 'arbiter_scores',
              'goal_verifier', 'sharp_market_odds'].includes(k)
              && v && typeof v === 'object') {
              return true;
            }
          }
        }
      }
    }
    if (Array.isArray(row.legs) && row.legs.length > 50) return true;
    const legText = Array.isArray(row.legs)
      ? row.legs.map((l) => l && typeof l === 'object'
        ? [l.fixture, l.market, l.outcome, l.specifier, l.selection]
          .filter((x) => typeof x === 'string').join(' ')
        : '').join(' ')
      : '';
    if (legText.length > 5000) return true;
    if (Array.isArray(row.legs) && row.legs.some((l) => l
      && typeof l === 'object' && ['fixture', 'market', 'outcome',
        'specifier', 'selection'].some((f) => typeof l[f] === 'string'
        && l[f].length > 240))) return true;
    if (forbiddenText(legText) || fragmentPair(legText)) return true;
    const reasonText = row.shortfall_reason ?? row.shortfallReason;
    if (row.key !== 'slot12_pending_category'
      && typeof reasonText === 'string'
      && (forbiddenText(reasonText) || fragmentPair(reasonText)
        || (reasonText.match(/\b[A-Za-z0-9]{6}\b/g) || []).some(
          (tok) => !['market', 'closed', 'before', 'single', 'double',
            'chance', 'steady', 'basket', 'lawful', 'strict', 'filled',
            'target', 'source', 'within', 'padded', 'rebind', 'county',
            'albion', 'dundee', 'mirren', 'bolton', 'oxford', 'fulham',
            'palace', 'united', 'madrid', 'celtic', 'wolves', 'forest',
            'hearts', 'galaxy', 'munich', 'booking']
            .includes(tok.toLowerCase())))) {
      return true;
    }
    const rowCode = row.booking_code ?? row.code;
    for (const k of ['link', 'href', 'url', 'loadUrl', 'load_url',
      'shareCode', 'share_code', 'sportybet_link']) {
      const v = row[k];
      if (typeof v === 'string') {
        for (const tok of v.match(/\b[A-Z0-9]{6}\b/g) || []) {
          if (tok !== rowCode) return true;
        }
      }
    }
    const skipTop = new Set(['key', 'category', 'name', 'status',
      'type', 'shortfall_reason', 'shortfallReason', 'code',
      'booking_code', 'row_id', 'rowId', 'section', 'slot',
      'source_key', 'sourceKey']);
    const skipFree = new Set(['shortfall_reason', 'shortfallReason',
      'fixture', 'market', 'outcome', 'selection', 'specifier']);
    const values = [];
    const keysOnly = [];
    const sequence = [];
    let budget = 80000;
    const push = (list, text) => {
      budget -= text.length + 1;
      if (budget < 0) { values.push('feeling'); return false; }
      list.push(text); return true;
    };
    const walk = (v, depth, top, inLeg, atLeg) => {
      if (budget < 0) return;
      if (depth > 20) { values.push('feeling'); return; }
      if (typeof v === 'string' || typeof v === 'number') {
        if (push(values, String(v))) sequence.push(String(v));
        return;
      }
      if (Array.isArray(v)) {
        budget -= v.length;
        if (budget < 0) { values.push('feeling'); return; }
        for (const x of v) walk(x, depth + 1, false, inLeg, inLeg);
        return;
      }
      if (v && typeof v === 'object') {
        for (const [k, x] of Object.entries(v)) {
          if (budget < 0) return;
          if (top && skipTop.has(k)) continue;
          if (atLeg && skipFree.has(k)) continue;
          if (!push(keysOnly, k)) return;
          sequence.push(k);
          walk(x, depth + 1, false, k === 'legs' ? true : inLeg,
            false);
        }
      }
    };
    walk(row, 0, true, false, false);
    const joined = values.join(' ');
    const joinedKeys = keysOnly.join(' ');
    if (budget < 0) return true;
    if (/%[0-9a-f]{2}/i.test(joined + joinedKeys)) return true;
    if (/[^\x00-\x7f]/.test(foldConfusables(joined + joinedKeys))) {
      return true;
    }
    const codeScan = values.slice();
    if (row.key === 'singles_basket'
      && Array.isArray(row.booking_codes)) {
      const basketCodes = new Set(row.booking_codes.map(String));
      for (let i = codeScan.length - 1; i >= 0; i--) {
        if (basketCodes.has(codeScan[i])) codeScan.splice(i, 1);
      }
    }
    const honestSix = new Set(['bolton', 'oxford', 'fulham',
      'palace', 'united', 'madrid', 'celtic', 'wolves', 'forest',
      'hearts', 'galaxy', 'munich', 'market', 'closed', 'before',
      'single', 'double', 'chance', 'steady', 'basket', 'lawful',
      'strict', 'filled', 'target', 'source', 'within', 'padded',
      'rebind', 'county', 'albion', 'dundee', 'mirren', 'pinnacle',
      'sharp', 'oracle', 'arbiter', 'guidance', 'booking', 'script',
      'supported', 'identity', 'completeness', 'strength', 'fotmob', 'totals']);
    for (const value of codeScan) {
      for (const tok of value.match(/\b[A-Za-z0-9]{6}\b/g) || []) {
        if (tok.toUpperCase() !== String(rowCode || '').toUpperCase()
          && !honestSix.has(tok.toLowerCase())) return true;
      }
    }
    const codeToks = codeScan.join(' ').toLowerCase()
      .split(/[^a-z0-9]+/).filter(Boolean)
      .filter((w) => !['pool', 'channel', 'note', 'fans', 'market',
        'and', 'the', 'legs', 'leg', 'slip', 'slips'].includes(w));
    for (let i = 0; i < codeToks.length; i++) {
      let joinedTok = '';
      for (let k = i; k < codeToks.length && joinedTok.length < 6; k++) {
        joinedTok += codeToks[k];
        if (joinedTok.length === 6 && k > i
          && /[a-z]/.test(joinedTok)
          && joinedTok.toUpperCase()
            !== String(rowCode || '').toUpperCase()
          && !honestSix.has(joinedTok)
          && !['drawno', 'homeor', 'ordraw', 'alahli', 'ahlial',
            'betbet', 'drawal', 'noahli', 'asroma', 'rclens', 'ognice',
            'alert1'].includes(joinedTok)) return true;
      }
    }
    return forbiddenText(joined) || forbiddenText(joinedKeys)
      || forbiddenText(sequence.join(' '));
  } catch { return true; }
};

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
  const parsed = nonEmpty(b.date)
    && /^\d{4}-\d{2}-\d{2}$/.test(b.date)
    ? new Date(b.date + 'T00:00:00Z') : null;
  const date = parsed && !Number.isNaN(parsed.getTime())
    && parsed.toISOString().slice(0, 10) === b.date ? b.date : null;
  const generation = b.generation_id ?? b.generationId;
  if (!date || !nonEmpty(generation)) return null;
  if (forbiddenText(generation)) return null;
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
    ...containers.slice(0, 2).flatMap((container) => container.map((row) => {
      const r = obj(row);
      const cat = typeof r?.category === 'string'
        ? r.category.toLowerCase().replace(/[^a-z0-9]+/g, '_') : '';
      const forged = forbiddenText(r?.category)
        || forbiddenText(r?.status)
        || cat.includes('feeling_lucky')
        || cat.includes('feelinglucky')
        || cat.includes('slot12_pending_category')
        || cat.includes('slot_12_pending_category')
        || /slot_?12|whatsapp|whats_app|external_dispatch|named_exception/.test(cat)
        || ['name', 'sourceKey', 'source_key', 'channel', 'product',
          'origin'].some((f) => typeof r?.[f] === 'string'
          && /feeling|whatsapp|whats_app/i.test(r[f]))
        || forbiddenIdentity(r);
      return [forged ? `forged:${r?.category}` : r?.category,
        r?.code, r?.status, r !== null, r?.legs];
    })),
    ...containers[2].map((row) => {
      const r = obj(row);
      const key = r?.key ?? r?.category;
      // A featured row outside the twelve-row registry, or a
      // codeless-status row carrying a code, is a forged board
      // row: mark it so the population refuses by name instead
      // of earning a booking receipt. Feeling Lucky is never a
      // featured row.
      const aliasFields = ['code', 'booking_code', 'bookingCode',
        'booking_codes', 'bookingCodes', 'loadUrl', 'load_url',
        'loadURL', 'link', 'href', 'url', 'sportybet_link',
        'sportybetLink', 'sportyBetLink', 'booking_link', 'shareCode',
        'share_code', 'share_url', 'booking_url'];
      const hasAlias = Object.values(r || {}).some((v) =>
          typeof v === 'string' && /^[A-Za-z0-9]{6}$/.test(v)
          && v !== r?.code && v !== key)
        || JSON.stringify(r || {}).match(
          /"(code|link|url|href|share)[^"]*"\s*:\s*"[A-Za-z0-9]{6}"/i)
        || Object.keys(r || {}).some((f) => {
        const c = f.replace(/([a-z0-9])([A-Z])/g, '$1_$2')
          .toLowerCase();
        if (!aliasFields.includes(f)
          && !/(code|link|url|href|share|promo|voucher|redirect|ticket|coupon|token|reference|betslip|slip_?id|booking_ref|load|bet_id|qr|pin|ref|info|note)/.test(c)) return false;
        const v = r?.[f];
        return v !== null && v !== undefined && v !== ''
          && !(Array.isArray(v) && v.length === 0);
      });
      const canon = (v) => typeof v === 'string'
        ? foldConfusables(v).trim().replace(/([a-z0-9])([A-Z])/g, '$1_$2')
          .replace(/[^a-zA-Z0-9]+/g, '_').replace(/^_+|_+$/g, '')
          .toLowerCase().replace('feelinglucky', 'feeling_lucky').replace('slot12', 'slot_12').replace('whats_app', 'whatsapp')
          .replace(/^featured12_/, '') : '';
      const registrySlot = [...FEATURED12_KEYS].indexOf(key) + 1;
      const identityConflict = forbiddenIdentity(r)
        || ['source_key', 'sourceKey', 'row_id',
        'rowId', 'category', 'name', 'id', 'slug', 'source', 'channel',
        'product', 'origin', 'title', 'kind', 'delivery', 'label'].some((f) => {
          const v = canon(r?.[f]);
          return v.includes('feeling_lucky') || v.includes('whatsapp')
            || (f !== 'name' && v && v !== canon(key))
            || (f === 'name' && v && v !== {single_pick:'single_pick_anchor',singles_basket:'singles_basket','3_odds':'3_odds_priority',double_pick:'double_pick',steady_5:'steady_5',consensus_8:'consensus_8',value_six:'value_six_ev',goal_rush:'goal_rush',xg_edge_6:'x_g_edge_6',halves_tempo_6:'halves_tempo_6',lottery_ticket:'lottery_ticket_priority',slot12_pending_category:'featured_slot_12'}[key]);
        })
        || (canon(r?.section) && canon(r?.section) !== 'featured12')
        || (r?.slot !== undefined && r?.slot !== null
          && r?.slot !== registrySlot)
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
        || (canon(r?.name).includes('featured_slot_12')
          && key !== 'slot12_pending_category')
        || ['whatsapp', 'external_dispatch', 'named_exception'].some(
          (w) => canon(r?.status).includes(w)
            && !(key === 'slot12_pending_category'
              && canon(r?.status) === 'named_exception'));
      const aliasCodes = new Set();
      for (const [f, v] of Object.entries(r || {})) {
        const c = f.replace(/([a-z0-9])([A-Z])/g, '$1_$2').toLowerCase();
        if (!/(code|link|url|href|share|promo|voucher|redirect|ticket|coupon|token|reference|betslip|slip_?id|booking_ref|load|bet_id|qr|pin|ref|info|note)/.test(c)) continue;
        const seen = new Set();
        const walk = (x, d = 0) => { if (d > 50) { aliasCodes.add('DEEP00'); return; }
          if (x && typeof x === 'object') { if (seen.has(x)) return; seen.add(x); }
          if (typeof x === 'number' && /^[0-9]{6}$/.test(String(x))) {
            aliasCodes.add(String(x));
          } else if (typeof x === 'string') {
            for (const m of x.matchAll(/(?<![A-Za-z0-9])[A-Za-z0-9]{6}(?![A-Za-z0-9])/g)) {
              aliasCodes.add(m[0].toUpperCase());
            }
          } else if (Array.isArray(x)) x.forEach((y) => walk(y, d + 1));
          else if (x && typeof x === 'object') Object.values(x).forEach((y) => walk(y, d + 1));
        };
        walk(v);
      }
      const malformedLegs = Array.isArray(r?.legs)
        && r.legs.some((l) => !l || typeof l !== 'object');
      const forged = identityConflict || aliasCodes.size > 1 || malformedLegs
        || (!nonEmpty(key) && hasAlias)
        || (nonEmpty(key) && (!FEATURED12_KEYS.has(key)
          || (key === 'slot12_pending_category'
            && (hasAlias || r?.status !== 'NAMED_EXCEPTION'))
          || (EMPTY_ROW_STATUSES.has(r?.status) && hasAlias)));
      return [
        forged ? `featured12:forged:${key ?? 'unnamed'}`
          : nonEmpty(key) ? `featured12:${key}` : key,
        r?.code, r?.status, r !== null, r?.legs,
      ];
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
