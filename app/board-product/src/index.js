// Board product wiring: local read models only. No engine delivery files,
// no live bookmaker calls, no invented winners or proof. Fixture codes are
// synthetic and labelled; real booking codes are never committed.
// Board input shape mirrors codes.json. Live coded rows are all
// 63 emitted rows: Featured 12 plus adopted 51 (Oracle native 25,
// core 13, optional 8, Best 40 five). Every paid tier sees all 63;
// Free Trial sees only the revealed 3 odds slip; Overnight stays
// Odogwu only. Rows outside the 63 contract strip unknown, retired
// names never surface with a code, Feeling Lucky is WhatsApp only.
import { createHash, sign, verify, timingSafeEqual } from 'node:crypto';
import { canonicalJson } from '../../bundle-bridge/src/schema.js';
import { CATEGORIES as CHALLENGE_CATEGORIES, PRIZE_MULTIPLIERS } from '../../backend/challenge/index.js';

export const CATEGORY_DEFS = Object.freeze([
  ['steady_2', 'Double Pick'], ['steady_5', 'Steady 5'], ['bold_10', 'Bold 10'],
  ['bold_20', 'Bold 20'], ['long_50', 'Long 50'], ['long_100', 'Long 100+'],
  ['goal_rush', 'Goal Rush'], ['corners_10', 'Corners Rush 10'], ['halves_10', 'Halves 10'],
  ['value_picks', 'Value Picks'], ['banker_treble', 'Banker Treble'],
  ['clean_sheet', 'Clean Sheet'], ['lottery_ticket', 'Lottery ticket'],
].map(([category, name]) => Object.freeze({ category, name })));
export const CATEGORIES_13 = Object.freeze(CATEGORY_DEFS.map((c) => c.name));

// Lane 4674 dashboard 51 contract: the expected daily inventory in
// layer order, Oracle native 25, GOAT core 13, GOAT optional 8,
// Best 40 five. This contract names every expected row so the
// sanitiser serves every contract row with its primary state.
// Peter 1 Jan 2027: all slips emit today and the dashboard must
// serve all 63 emitted rows, no strip unknown for contract rows.
export const BOARD_51_VERSION = 'dashboard-63-v1';
// Canonical category is the engine key. Oracle native keys and
// names are the DISPLAY map in files/oracle_native_slips.py exactly.
// Aliases carry the lane 4674 invented id, retired ids, and display
// variants so old journals resolve to the canonical row. A retired
// id is an alias only, never a contract row and never served live.
// NONSENIOR is both an Oracle native engine key and the GOAT
// optional key in lower case: exact case match wins, a normalised
// match with no exact case resolves to the Oracle native row first,
// a named limit until the layer table lands.
const BOARD_51_ROWS = [
  ['STATS_BEST', 'Stats Best 40', 'oracle-native', ['stats_best_40']],
  ['STATS_BEST_TOP5', 'Stats Best 40 (Top 5)', 'oracle-native', ['stats_best_40_top_5']],
  ['STATS_BEST_TOP10', 'Stats Best 40 (Top 10)', 'oracle-native', ['stats_best_40_top_10']],
  ['STATS_GOALS', 'Stats: Goals', 'oracle-native', ['stats_goals']],
  ['STATS_BTTS', 'Both teams to score (BTTS)', 'oracle-native', ['stats_btts']],
  ['STATS_TEAM_GOALS', 'Stats: Team goals', 'oracle-native', ['stats_team_goals']],
  ['STATS_RESULT_HANDICAP', 'Stats: Result & handicap', 'oracle-native', ['stats_result_handicap']],
  ['STATS_HALVES', 'Stats: Halves', 'oracle-native', ['stats_halves']],
  ['STATS_CORRECT_SCORE', 'Stats: Correct score', 'oracle-native', ['stats_correct_score']],
  ['STATS_CORNERS', 'Stats: Corners', 'oracle-native', ['stats_corners']],
  ['STATS_CARDS', 'Stats: Cards', 'oracle-native', ['stats_cards']],
  ['STATS_SHOTS', 'Stats: Shots', 'oracle-native', ['stats_shots']],
  ['STATS_FOULS', 'Stats: Fouls', 'oracle-native', ['stats_fouls']],
  ['STATS_OFFSIDES', 'Stats: Offsides', 'oracle-native', ['stats_offsides']],
  ['STATS_PLAYER_SHOTS', 'Stats: Player shots', 'oracle-native', ['stats_player_shots']],
  ['LADDER_OVER15', 'Ladder: Over 1.5 goals', 'oracle-native', ['ladder_over_15', 'Over 1.5 goals ladder']],
  ['LADDER_OVER25', 'Ladder: Over 2.5 goals', 'oracle-native', ['ladder_over_25', 'Over 2.5 goals ladder']],
  ['LADDER_WEH', 'Ladder: Either team to win a half', 'oracle-native', ['ladder_either_half', 'Either team to win a half ladder']],
  ['STATS_TOP20', 'Top 20', 'oracle-native', ['top_20']],
  ['STATS_ODDS100', '100 odds target', 'oracle-native', ['target_100_odds']],
  ['STATS_ODDS1000', '1,000 odds target', 'oracle-native', ['target_1000_odds']],
  ['MORNING_KO', 'Morning kickoffs', 'oracle-native', ['morning_kickoffs']],
  ['EVENING_KO', 'Evening kickoffs', 'oracle-native', ['evening_kickoffs']],
  ['NONSENIOR', "Women's, youth & reserve", 'oracle-native', ['womens_youth_reserve', 'Women, youth and reserve']],
  ['TOP39_PRICE_ONLY', 'Top best 40 (price only)', 'oracle-native', ['top_best_40_price_only', 'TOP39']],
  ['three_odds', '3 odds', 'goat-core', []],
  ['lottery_ticket', 'Lottery ticket', 'goat-core', []],
  ['steady_2', 'Double Pick', 'goat-core', ['double_pick', 'Steady 2']],
  ['steady_5', 'Steady 5', 'goat-core', []],
  ['bold_10', 'Bold 10', 'goat-core', []],
  ['bold_20', 'Bold 20', 'goat-core', []],
  ['long_50', 'Long 50', 'goat-core', []],
  ['long_100', 'Long 100+', 'goat-core', []],
  ['goal_rush', 'Goal Rush', 'goat-core', []],
  ['corners_10', 'Corners Rush 10', 'goat-core', ['corners_rush_10', 'Corners 10']],
  ['banker_treble', 'Banker Treble', 'goat-core', []],
  ['single_pick', 'Single Pick', 'goat-core', []],
  ['singles_basket', 'Singles Basket', 'goat-core', ['Singles Basket (separate codes)']],
  ['three_odds_enhanced', '3.0 Odds Enhanced', 'goat-optional', []],
  ['halves_10', 'Halves 10', 'goat-optional', []],
  ['value_picks', 'Value Picks', 'goat-optional', []],
  ['clean_sheet', 'Clean Sheet', 'goat-optional', []],
  ['ev_plus_six', 'EV+ Six', 'goat-optional', []],
  ['xg_10', 'xG 10', 'goat-optional', []],
  ['nonsenior', 'NONSENIOR', 'goat-optional', ['Non-senior', 'Lower Level Fixtures']],
  ['overnight', 'Overnight', 'goat-optional', []],
  ['oracle_best_40', 'Oracle only Best 40', 'best-40', []],
  ['goat_best_40', 'GOAT only Best 40', 'best-40', []],
  ['oracle_goat_best_40', 'Oracle and GOAT Best 40', 'best-40', []],
  ['agreement_best_40', 'Oracle and GOAT Agreement 40', 'best-40', []],
  ['arbiter_best_40', 'Arbiter Best 40', 'best-40', []],
];
export const BOARD_51_DEFS = Object.freeze(BOARD_51_ROWS
  .map(([category, name, layer, aliases]) => Object.freeze({
    category, name, layer, aliases: Object.freeze([...aliases]),
  })));

export const SPECIALIST_CATEGORIES = Object.freeze(
  ['Goal Rush', 'Corners Rush 10', 'Halves 10', 'Value Picks', 'Banker Treble', 'Clean Sheet']);
// No contract row is shadow any more: xg_10 and nonsenior are
// adopted optional rows and serve like every other adopted row.
export const SHADOW_CATEGORIES = Object.freeze([]);
const SHADOW_DEFS = [];
const EARLY_DEF = ['overnight', 'Overnight'];
const FREE_TRIAL_DEF = ['three_odds', '3 odds'];
const RETIRED_DEFS = [
  ['hundred_odds', '100 odds'], ['thousand_odds', '1000 odds'],
  ['twenty_thousand_odds', '20,000 odds'], ['defensible_10', 'Defensible 10'],
  ['match_result_10', 'Match result 10'], ['top_5', 'Top 5'],
];
const kindFor51 = (category) => category === 'three_odds'
  ? 'free-trial' : category === 'overnight' ? 'early' : 'user';
const ALL_DEFS = [
  ...BOARD_51_DEFS.map((d) => [d.category, d.name, kindFor51(d.category), d.layer]),
  ...RETIRED_DEFS.map(([a, b]) => [a, b, 'retired']),
];
export const ROW_STATES = Object.freeze(['booked', 'alias', 'short',
  'lawful-empty', 'named-exception', 'empty', 'locked']);
export const normaliseRowState = (value) => {
  const t = typeof value === 'string'
    ? value.trim().toLowerCase().replace(/[ _]+/g, '-') : '';
  if (t === 'short-shipped') return 'short';
  if (t === 'unavailable') return 'named-exception';
  return ROW_STATES.includes(t) ? t : null;
};
// Length bound first: a huge hostile value costs nothing and
// matches no id or name, every real one is far below 128 chars.
const norm = (v) => {
  const t = String(v ?? '');
  return t.length > 128 ? '' : t.toLowerCase().replace(/[^a-z0-9]/g, '');
};
// Safe snapshot of the three naming fields: a hostile getter
// yields null for that field, never a throw that takes the
// board down. Values are read once, here.
function snapRow(entry) {
  const out = { category: null, display_name: null, name: null };
  if (!entry || typeof entry !== 'object') return out;
  for (const field of Object.keys(out)) {
    try {
      const v = entry[field];
      out[field] = typeof v === 'string' && v.length <= 256 ? v : null;
    } catch { out[field] = null; }
  }
  return out;
}
// Internal category id wins first, so a renamed thin slip still lands on
// its row and its display name is what the user sees. Old input with no
// id falls back to the display name.
export function resolveDef(entry) {
  const snap = snapRow(entry);
  const raw = `${snap.category ?? ''} ${snap.display_name ?? snap.name ?? ''}`;
  if (/feeling.?lucky/i.test(raw) || rowFeelingClaim(entry)) return null;
  // Contract first with exact case, so NONSENIOR (Oracle native)
  // and nonsenior (optional) stay two different served rows.
  const def51 = resolve51(entry);
  if (def51) return [def51.category, def51.name,
    kindFor51(def51.category), def51.layer];
  const byId = ALL_DEFS.find(([id]) => snap.category && norm(snap.category) === norm(id));
  if (byId) return byId;
  const label = snap.display_name ?? snap.name;
  return ALL_DEFS.find(([, name]) => label && norm(label) === norm(name)) ?? null;
}
// Exact case NONSENIOR is the Oracle native engine key, a
// different row from the lower case optional key. Both serve.
const isOracleNonsenior = () => false;
const strippedRow = ([category, name, kind]) => ({
  category, name, code: null, legs: 0, status: `${kind}-stripped`,
  label: kind === 'shadow'
    ? 'Shadow category: stripped before signing, reported here, never counted or shown with a code.'
    : 'Retired category: stripped, reported here, never shown with a code.',
});
function mergeStripped(existing, found, kind) {
  const byId = new Map();
  for (const row of [...snapshotRows(existing, 512), ...snapshotRows(found, 512)]) {
    const def = resolveDef(row);
    if (def && def[2] === kind && !byId.has(def[0])) byId.set(def[0], strippedRow(def));
  }
  return ALL_DEFS.filter(([id, , k]) => k === kind && byId.has(id)).map((def) => byId.get(def[0]));
}

// Unknown row naming: a category the live rows cannot serve is
// named here with its code stripped, never dropped silently and
// never shown with a code. A row inside the 51 contract carries
// its layer, so not yet live is visible as a named gap.
function resolve51(entry) {
  const snap = snapRow(entry);
  const cat = snap.category?.trim() ?? '';
  const label = (snap.display_name ?? snap.name)?.trim() ?? '';
  // Exact case first: NONSENIOR and nonsenior are different rows.
  if (cat) {
    const exact = BOARD_51_DEFS.find((d) => d.category === cat
      || d.aliases.includes(cat));
    if (exact) return exact;
  }
  if (label) {
    const exact = BOARD_51_DEFS.find((d) => d.name === label
      || d.aliases.includes(label));
    if (exact) return exact;
  }
  if (cat) {
    const byNorm = BOARD_51_DEFS.find((d) => norm(cat) === norm(d.category)
      || d.aliases.some((a) => norm(cat) === norm(a)));
    if (byNorm) return byNorm;
    // Singles basket numbered rows belong to the basket contract
    // row; the number stays on the named row, see below.
    if (/^singles_basket_\d+$/.test(cat)) {
      return BOARD_51_DEFS.find((d) => d.category === 'singles_basket');
    }
  }
  if (label) {
    return BOARD_51_DEFS.find((d) => norm(label) === norm(d.name)
      || d.aliases.some((a) => norm(label) === norm(a))) ?? null;
  }
  return null;
}
// Bounded unknown naming: a raw category or name is printed back
// only inside a safe shape. A booking code placed in either field,
// markup, or an over-long value becomes a fixed placeholder, never
// the raw value, so code stripped holds for the name fields too.
// A kept value must carry no code shaped token anywhere inside
// it: a bare code, a separator or single letter form, a code
// inside a longer name, a share link, or a script shaped name
// all refuse, so code stripped holds for the name fields too.
// Confusable lookalikes fold to their Latin twins before any
// code-shape or identity check, so a Cyrillic or Greek spelling
// of a code or name cannot slip past a Latin-only pattern.
// Case is preserved: an uppercase lookalike folds uppercase.
const CONFUSABLES = { '\u0410':'A','\u0412':'B','\u0415':'E','\u041a':'K','\u041c':'M','\u041d':'H','\u041e':'O','\u0420':'P','\u0421':'C','\u0422':'T','\u0425':'X','\u0406':'I','\u0408':'J','\u0405':'S','\u04ba':'H','\u0430':'a','\u0432':'b','\u0435':'e','\u043a':'k','\u043c':'m','\u043d':'h','\u043e':'o','\u0440':'p','\u0441':'c','\u0442':'t','\u0445':'x','\u0443':'y','\u0456':'i','\u0457':'i','\u0458':'j','\u0455':'s','\u04bb':'h','\u0391':'A','\u0392':'B','\u0395':'E','\u0397':'H','\u0399':'I','\u039a':'K','\u039c':'M','\u039d':'N','\u039f':'O','\u03a1':'P','\u03a4':'T','\u03a7':'X','\u0396':'Z','\u03b1':'a','\u03b5':'e','\u03b9':'i','\u03ba':'k','\u03bd':'v','\u03bf':'o','\u03c1':'p','\u03c4':'t','\u03c5':'u','\u03c7':'x','\u03c9':'w' };
const DIGIT_BASES = [0x660, 0x6f0, 0x7c0, 0x966, 0x9e6, 0xa66,
  0xae6, 0xb66, 0xbe6, 0xc66, 0xce6, 0xd66, 0xde6, 0xe50, 0xed0,
  0xf20, 0x1040, 0x1090, 0x17e0, 0x1810, 0x1946, 0x19d0, 0x1a80,
  0x1a90, 0x1b50, 0x1bb0, 0x1c40, 0x1c50, 0xa620, 0xa8d0, 0xa900,
  0xa9d0, 0xa9f0, 0xaa50, 0xabf0, 0xff10, 0x104a0, 0x10d30,
  0x11066, 0x110f0, 0x11136, 0x111d0, 0x112f0, 0x11450, 0x114d0,
  0x11650, 0x116c0, 0x11730, 0x118e0, 0x11950, 0x11c50, 0x11d50,
  0x11da0, 0x11f50, 0x16a60, 0x16ac0, 0x16b50, 0x1d7ce, 0x1d7d8,
  0x1d7e2, 0x1d7ec, 0x1d7f6, 0x1e140, 0x1e2f0, 0x1e950,
  0x1fbf0, 0x11e50];
const foldDigit = (c) => {
  const cp = c.codePointAt(0);
  for (const base of DIGIT_BASES) {
    if (cp >= base && cp <= base + 9) return String(cp - base);
  }
  return c;
};
const SMALL_CAPS = { '\u1d00': 'A', '\u0299': 'B', '\u1d04': 'C',
  '\u1d05': 'D', '\u1d07': 'E', '\ua730': 'F', '\u0262': 'G',
  '\u029c': 'H', '\u026a': 'I', '\u1d0a': 'J', '\u1d0b': 'K',
  '\u029f': 'L', '\u1d0d': 'M', '\u0274': 'N', '\u1d0f': 'O',
  '\u1d18': 'P', '\ua7af': 'Q', '\u0280': 'R', '\ua731': 'S',
  '\u1d1b': 'T', '\u1d1c': 'U', '\u1d20': 'V', '\u1d21': 'W',
  '\u028f': 'Y', '\u1d22': 'Z' };
const foldSmallCaps = (v) => v
  .replace(/[\u{1f1e6}-\u{1f1ff}]/gu,
    (c) => String.fromCharCode(65 + c.codePointAt(0) - 0x1f1e6))
  .replace(/[\u1d00\u0299\u1d04\u1d05\u1d07\ua730\u0262\u029c\u026a\u1d0a\u1d0b\u029f\u1d0d\u0274\u1d0f\u1d18\ua7af\u0280\ua731\u1d1b\u1d1c\u1d20\u1d21\u028f\u1d22]/g,
    (c) => SMALL_CAPS[c] ?? c);
const foldConfusables = (v) => typeof v === 'string'
  ? foldSmallCaps(v).normalize('NFKC').normalize('NFD').replace(/\p{Nd}/gu, foldDigit)
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/ø/g, 'o').replace(/Ø/g, 'O').replace(/æ/g, 'ae')
    .replace(/Æ/g, 'Ae').replace(/å/g, 'a').replace(/Å/g, 'A')
    .replace(/đ/g, 'd').replace(/Đ/g, 'D').replace(/ł/g, 'l')
    .replace(/Ł/g, 'L').replace(/þ/g, 'th').replace(/Þ/g, 'Th')
    .replace(/ð/g, 'd').replace(/Ð/g, 'D').replace(/ß/g, 'ss')
    .replace(/œ/g, 'oe').replace(/Œ/g, 'Oe')
    .replace(/ı/g, 'i').replace(/İ/g, 'I')
    .replace(/[\u0391-\u03c9\u0406\u0408\u0405\u0410-\u044f\u0456\u0457\u0458\u0455\u04ba\u04bb]/g,
    (c) => CONFUSABLES[c] ?? c)
    .replace(/[\u061c\u115f\u1160\u17b4\u17b5\u180b-\u180f\u200b-\u200f\u202a-\u202e\u2060-\u206f\u3164\ufe00-\ufe0f\ufeff\uffa0\u00ad]/g, '').replace(/[\u{e0001}\u{e0020}-\u{e007f}\u{e0100}-\u{e01ef}]/gu, '')
  : v;
// Shared fail-closed board status: present status that is not
// published blocks serving. Absent status is the boardFromCodes
// case and keeps serving.
export const boardStatusBlocked = (board) => {
  let status;
  try {
    status = board && typeof board === 'object' ? board.status : null;
  } catch { return true; }
  return status != null && !(typeof status === 'string'
    && status.trim().toLowerCase() === 'published');
};
// Shared Feeling Lucky identity claim: confusable folded,
// separator tolerant, across every identity field a row carries.
const collectIdentityText = (values) => {
  const parts = [];
  const keyParts = [];
  const stack = values.map((v) => [v, 0]).reverse();
  let budget = 512;
  while (stack.length) {
    const [value, depth] = stack.pop();
    if (budget-- <= 0 || depth > 32) return null;
    if (typeof value === 'string') { parts.push(value); continue; }
    if (!value || typeof value !== 'object') continue;
    try {
      if (Array.isArray(value)) {
        for (let i = value.length - 1; i >= 0; i -= 1) {
          stack.push([value[i], depth + 1]);
        }
      } else {
        const keys = Object.keys(value);
        for (const k of keys) keyParts.push(k);
        for (let i = keys.length - 1; i >= 0; i -= 1) {
          stack.push([value[keys[i]], depth + 1]);
        }
      }
    } catch { return null; }
  }
  const valuesText = parts.join(' ');
  const keysText = keyParts.join(' ');
  return [valuesText, keysText, keysText + valuesText,
    valuesText + keysText];
};
export const feelingClaimText = (value) => {
  const text = collectIdentityText([value]);
  return text === null || text.some((t) => foldConfusables(t)
    .toLowerCase().replace(/[^a-z]/g, '')
    .includes('feelinglucky'));
};
export const rowFeelingClaim = (row) => {
  const fields = ['category', 'key', 'id', 'slug', 'name',
    'display_name', 'displayName', 'label', 'row_id', 'rowId',
    'source_key', 'sourceKey', 'section', 'type', 'title',
    'heading', 'alias', 'kind', 'displayTitle', 'display_title',
    'source_id', 'row_key', 'category_key', 'slip_id', 'group',
    'variant', 'caption'];
  const perField = [];
  for (const f of fields) {
    let value;
    try {
      value = row && typeof row === 'object' ? row[f] : null;
    } catch {
      try {
        const desc = Object.getOwnPropertyDescriptor(row, f);
        if (!desc || desc.enumerable) return true;
      } catch { return true; }
      value = null;
    }
    const texts = collectIdentityText([value]);
    if (texts === null) return true;
    perField.push(texts);
  }
  const squash = (t) => foldConfusables(t).toLowerCase()
    .replace(/[^a-z]/g, '');
  const squashed = perField.map((texts) => texts.map(squash));
  const claim = (t) => t.includes('feelinglucky');
  if (squashed.some((texts) => texts.some(claim))) return true;
  for (let i = 0; i < squashed.length; i += 1) {
    for (let j = 0; j < squashed.length; j += 1) {
      if (i === j) continue;
      for (const a of squashed[i]) {
        for (const b of squashed[j]) {
          if (claim(a + b)) return true;
        }
      }
    }
  }
  const fragments = squashed.flatMap((texts) => texts)
    .filter((t) => t && t.length <= 12);
  const target = 'feelinglucky';
  const segment = (pos, used) => {
    if (pos === target.length) return true;
    for (let i = 0; i < fragments.length; i += 1) {
      if (used.has(i)) continue;
      const f = fragments[i];
      if (target.startsWith(f, pos)
        || f.startsWith(target.slice(pos))) {
        used.add(i);
        if (segment(Math.min(target.length, pos + f.length),
          used)) return true;
        used.delete(i);
      }
    }
    return false;
  };
  if (segment(0, new Set())) return true;
  const joined = squashed.map((texts) => texts[0]).join('');
  const joinedKeys = squashed.map((texts) => texts[1]).join('');
  return claim(joined) || claim(joinedKeys)
    || claim(joinedKeys + joined);
};
// A strict six code is six uppercase letters or digits, and
// padding it cannot print it back: a kept value carrying six
// or more uppercase letters or digits in total, in order,
// refuses however lowercase filler, separators or padding
// split them, ABCDEF, ABCDEF7, ABCDEFx, AB CD EF, ABC xDEF,
// ABC and DEF, ABC Fans DEF, A1 B2 C3. An unknown name
// carrying six or more uppercase letters or digits in total
// names a placeholder instead of printing, which fails
// closed on a row never shown with a code.
// Honest names carry short numbers only, Top 20 Fans, xG 10,
// Mystery, and contract names resolve before this guard is
// reached, so a contract name is never refused by it.
function codeShaped(v) {
  v = foldConfusables(v);
  if (/:\/\/|www\.|sharecode|sportybet|javascript:|data:|vbscript:/i.test(v)) return true;
  if (/=/.test(v)) return true;
  // Total count: six or more uppercase letters or digits in
  // the whole value refuse, in order, however lowercase
  // filler, separators or padding split them, ABC xDEF,
  // ABC and DEF, ABC Fans DEF, AxB CxD ExF. Counting pieces
  // in runs let one lowercase letter reset the scan, so the
  // exact code pieces printed back. Honest names carry
  // fewer in total, GOAT Fans, AI Mode Fans, U21 Fans, and
  // contract names resolve before this guard is reached.
  if ((v.match(/[A-Z0-9]/g) ?? []).length >= 6) return true;
  const tokens = v.split(/[^A-Za-z0-9]+/).filter(Boolean);
  for (let i = 0; i < tokens.length; i += 1) {
    const t = tokens[i];
    const letters = ((t || '').match(/[A-Za-z]/g) ?? []).length;
    const digits = ((t || '').match(/\d/g) ?? []).length;
    // Short mixed tokens are codes too, A123 and AB12, not only
    // length five and up. Honest short forms carry one digit,
    // xG 10 resolves in the contract, U21 stays a name.
    if (letters >= 1 && digits >= 2 && t.length >= 4) return true;
    if (/^\d{4,}$/.test(t)) return true;
    // Separator form: short letter segment then a digit segment,
    // ABC-1234, ABC 1234, and the short forms AB.12 and ABC 12.
    // A two digit segment refuses when the letter segment is
    // short all caps, or ends the value after a letter segment
    // of three or fewer, abc_12. Honest names keep longer words
    // or numbers mid name, Top 20 Fans and xG Fans 10, and
    // contract names resolve before this guard is reached.
    const next = tokens[i + 1];
    if (/^[A-Za-z]{1,4}$/.test(t) && next && /^\d{3,}$/.test(next)) return true;
    if (next && /^\d{2}$/.test(next)
      && (/^[A-Z]{1,4}$/.test(t)
        || (/^[A-Za-z]{1,3}$/.test(t) && i + 1 === tokens.length - 1))) {
      return true;
    }
  }
  return false;
}
function safeCategory(v) {
  if (typeof v !== 'string' || v.length > 256) return null;
  const t = v.trim();
  if (!t || t.length > 64 || codeShaped(t)) return null;
  return /^[A-Za-z][A-Za-z0-9_-]*$/.test(t) ? t : null;
}
function safeName(v) {
  if (typeof v !== 'string' || v.length > 256) return null;
  const t = v.trim();
  if (!t || t.length > 80 || codeShaped(t)) return null;
  return /^[\x20-\x7E]+$/.test(t) && !/[<>]/.test(t) ? t : null;
}
const upperDigitCount = (v) => (v?.match(/[A-Z0-9]/g) ?? []).length;
// The honest title form of a category is the same words in
// the same order read without case, top_20_fans beside
// Top 20 Fans, xg_fans_10 beside xG Fans 10, u21_fans
// beside U21 Fans. Only that form earns the repeated digit
// run discount below. A name carrying different words, a
// longer digit run, or several separate digit runs is not
// the same honest number printed twice.
const titleTokens = (v) => v.toLowerCase().split(/[^a-z0-9]+/).filter(Boolean);
function honestTitleForm(category, name) {
  const a = titleTokens(category);
  const b = titleTokens(name);
  return a.length > 0 && a.length === b.length
    && a.every((token, i) => token === b[i]);
}
// Approved display names get the same bound as unknown names.
// Markup, code shaped, over-long, or non-string values fall back
// to the approved or contract name, so a hostile display_name
// never reaches a dashboard surface.
export function safeDisplayName(value, fallback) {
  const name = safeName(value);
  if (!name || codePhrasing(name)) return fallback;
  return name;
}
// SportyBet load link, rebuilt from the code only. The shape is
// the booker recorded shareURL shape, the same rule the report
// builder uses. A recorded link is never trusted here: forged,
// off domain, script shaped, or different code links cannot ride
// through, because the link is always rebuilt or null.
// One strict SportyBet grammar, shared with the Python
// booking links _CODE_RE so dashboard and report never
// disagree. Census of 352 real codes (lane 4920): every one
// is exactly six uppercase alphanumeric, 72 all letter, none
// lowercase, hyphen or underscore. Anything else strips to
// no code and no link with the invalid reason. Grammar never
// proves a code was booked: a six letter word passes.
const CODE_SHAPE = /^[A-Z0-9]{6}$/;
// Only a shape valid code counts as booked anywhere on this
// surface. Anything else is not a code: it strips to null with
// an honest reason, never served verbatim to a consumer.
export function validBookingCode(code) {
  return typeof code === 'string' && CODE_SHAPE.test(code) ? code : null;
}
export const INVALID_CODE_LABEL =
  'Empty today: the recorded code was invalid, so no code or link is shown. Ships empty, never padded.';
export function sportyBetLoadUrl(code) {
  const valid = validBookingCode(code);
  return valid ? `https://www.sportybet.com/ng/?shareCode=${valid}` : null;
}
// Lane 4801 hybrid extraction from DeepSeek PR 1151: the
// recorded link is compared against the rebuilt canonical link
// and the outcome named on the row, never echoed or trusted.
// canonical: recorded link already exact, or none recorded.
// rebuilt_mismatch: a recorded link differed and was rebuilt.
// no_code: no code on the row. code_refused: a code was present
// but failed the shape check. A prior rebuilt_mismatch naming
// survives re-fencing, so later passes do not wash the evidence
// away, and a claimed canonical cannot hide a recorded mismatch.
export function linkStatusFor(rawCode, recorded, prior = null) {
  if (rawCode === null || rawCode === undefined || rawCode === '') {
    return 'no_code';
  }
  const code = validBookingCode(rawCode);
  if (!code) return 'code_refused';
  // Lane 4826: every recorded source present is checked, so a
  // canonical spelling in one field cannot mask a forged link
  // in another, and a present non-string recorded link is a
  // mismatch by shape, never canonical by silence. Recorded
  // values are compared only, never echoed.
  // Lane 4904: Array.isArray throws on a revoked proxy, so the
  // shape read is guarded. A throwing shape names mismatch,
  // never a crash out of a served row.
  let sources;
  try {
    sources = Array.isArray(recorded) ? recorded : [recorded];
  } catch { return 'rebuilt_mismatch'; }
  const canonical = sportyBetLoadUrl(code);
  try {
    for (const value of sources) {
      if (value === null || value === undefined || value === '') continue;
      if (value !== canonical) return 'rebuilt_mismatch';
    }
  } catch { return 'rebuilt_mismatch'; }
  if (prior === 'rebuilt_mismatch') return 'rebuilt_mismatch';
  return 'canonical';
}
// All recorded link spellings on a row, both field names, plus
// any extra sources a caller collected into recordedLinks.
// Each field is read once. Bounded and fail closed: a hostile
// container names rebuilt_mismatch through a sentinel, never
// canonical by silence. Exported so board-feed and the user
// dashboard share this one helper instead of re-reading fields.
export const recordedLinkSources = (row) => {
  const out = [readField(row, 'loadUrl'), readField(row, 'load_url')];
  const extra = readField(row, 'recordedLinks');
  // Lane 4904: Array.isArray throws on a revoked proxy. A
  // throwing shape read names mismatch through the sentinel.
  let extraIsArray = false;
  let extraShapeThrew = false;
  try { extraIsArray = Array.isArray(extra); } catch {
    extraShapeThrew = true;
    out.push({});
  }
  if (extraIsArray) {
    // Lane 4848: every source present is checked. The snapshot
    // bound only guards hostile size: sources past it name
    // rebuilt_mismatch through a sentinel.
    // Lane 4864: one consistent bound decision, so a proxy
    // whose length shrinks between reads cannot hide a forged
    // source past the bound.
    // Lane 4890: length is never trusted for inclusion. Indices
    // up to the bound are read directly, so a length lying low,
    // negative, or shrinking inside a snapshot cannot hide a
    // forged source inside the bound. A present entry at or
    // past the claimed length, a throwing index read, or a
    // claimed length that is negative, non-integer, non-finite,
    // or past the bound names mismatch through a sentinel.
    let len = null;
    try { len = extra.length; } catch { len = null; }
    let pastBound = !Number.isInteger(len) || len < 0 || len > 2000;
    for (let i = 0; i <= 2000; i += 1) {
      let value;
      try { value = extra[i]; } catch { pastBound = true; continue; }
      if (value === undefined) continue;
      if (i >= 2000 || (Number.isInteger(len) && i >= len)) {
        pastBound = true;
      }
      if (i < 2000) out.push(value);
    }
    if (pastBound) out.push({});
  } else if (!extraShapeThrew
    && extra !== null && extra !== undefined && extra !== '') {
    out.push(extra);
  }
  return out;
};
const recordedLinks = recordedLinkSources;
// Reason labels are bounded the same way, with room for a full
// plain sentence. A label carrying markup or a code shaped token
// falls back to the fixed reason for that row state.
// Lane 4824: script scheme detector with a word boundary, so
// honest Metadata: text passes while java script: obfuscation
// and a scheme after punctuation still refuse.
const scriptScheme = (value) => /(?:^|[^A-Za-z0-9])(?:j[\x00-\x20\x7f]*a[\x00-\x20\x7f]*v[\x00-\x20\x7f]*a[\x00-\x20\x7f]*s[\x00-\x20\x7f]*c[\x00-\x20\x7f]*r[\x00-\x20\x7f]*i[\x00-\x20\x7f]*p[\x00-\x20\x7f]*t|d[\x00-\x20\x7f]*a[\x00-\x20\x7f]*t[\x00-\x20\x7f]*a|v[\x00-\x20\x7f]*b[\x00-\x20\x7f]*s[\x00-\x20\x7f]*c[\x00-\x20\x7f]*r[\x00-\x20\x7f]*i[\x00-\x20\x7f]*p[\x00-\x20\x7f]*t)[\x00-\x20\x7f]*:/i.test(value);
// Lane 4824: guarded array snapshot by index, never iterator
// or slice, so proxy traps fail closed to the rows read so far.
// Lane 4835: exported so board-feed served paths share the
// same snapshot instead of raw map, slice, or iteration.
export const snapshotRows = (value, max = 2000) => {
  const out = [];
  try {
    if (!Array.isArray(value)) return out;
    const len = Math.min(value.length, max);
    for (let i = 0; i < len; i += 1) {
      try { out.push(value[i]); } catch { out.push(null); }
    }
  } catch { return out; }
  return out;
};
// Option B, coordinator decision 1 January 2027: text checking
// judges actual code carriage, not cue synonyms. A cue word
// beside an honest word is honest copy. Only an explicit code
// shaped token, a share link, or the exact forbidden Feeling
// Lucky identity refuses here; real board codes carried in
// free text are scrubbed by sanitizeBoardPayload against the
// codes that board actually carries, split or fused.
const CONFUSABLE = { '\u0410': 'A', '\u0412': 'B',
  '\u0421': 'C', '\u0415': 'E', '\u041d': 'H', '\u041a': 'K',
  '\u041c': 'M', '\u041e': 'O', '\u0420': 'P', '\u0422': 'T',
  '\u0425': 'X', '\u0391': 'A', '\u0392': 'B',
  '\u0395': 'E', '\u0396': 'Z', '\u0397': 'H',
  '\u0399': 'I', '\u039a': 'K', '\u039c': 'M',
  '\u039d': 'N', '\u039f': 'O', '\u03a1': 'P',
  '\u03a4': 'T', '\u03a7': 'X', '\u0555': 'O',
  '\u0585': 'O', '\u0561': 'A', '\u0578': 'N',
  '\u057d': 'S', '\u057f': 'T', '\u0581': 'C' };
export const squashConfusable = (v) => typeof v === 'string'
  ? [...v.normalize('NFKD').toUpperCase()]
    .map((c) => CONFUSABLE[c] ?? c)
    .join('').replace(/[^A-Z0-9]/g, '') : '';
const codePhrasing = (t) => {
  if (typeof t !== 'string') return false;
  if (/sharecode\s*=|sportybet\.com/i.test(t)) return true;
  const squashed = squashConfusable(t);
  if (squashed.includes('FEELINGLUCKY')
    && !t.includes('Feeling Lucky is sent on WhatsApp')) return true;
  return t.split(/[^A-Za-z0-9]+/).filter(Boolean).some((tok) =>
    /^[A-Z0-9]{6}$/.test(tok) && /[0-9]/.test(tok));
};
export const carriesBoardCode = (text, codes) => {
  if (typeof text !== 'string' || !codes?.size) return false;
  const squashed = squashConfusable(text);
  return [...codes].some((code) => squashed.includes(code));
};
// Split carriage: pieces of a real code or the exact Feeling
// Lucky identity, in any order, fused anywhere inside a field,
// separated by filler inside one field or by honest fields,
// still carry the target. Repeated halves need distinct owner
// fields. Bounded scan: texts and targets are capped by the
// caller surfaces, each target has a fixed chunk set, and each
// text is scanned once per chunk. Returns contributing indexes
// so only those fields scrub.
export const splitTargetContributors = (texts, targets) => {
  const squash = squashConfusable;
  const squashed = texts.map(squash);
  const found = new Set();
  const orderedTargets = [...new Set(['FEELINGLUCKY', ...targets])];
  if (orderedTargets.length > 512) {
    return new Set(texts.keys());
  }
  for (const target of orderedTargets) {
    const minChunk = target.length > 6 ? 2 : 1;
    const chunks = [];
    for (let at = 0; at < target.length; at += 1) {
      for (let len = minChunk;
        len < target.length && at + len <= target.length; len += 1) {
        chunks.push([at, target.slice(at, at + len)]);
      }
    }
    // Occurrences: target position, chunk, owner text, range.
    const occ = [];
    squashed.forEach((sq, i) => {
      if (!sq) return;
      if (sq.length < minChunk) {
        let at = target.indexOf(sq);
        while (at >= 0) {
          occ.push({ at, len: sq.length, owner: i, from: 0, to: sq.length });
          at = target.indexOf(sq, at + 1);
        }
        return;
      }
      for (const [at, chunk] of chunks) {
        if (target.length > 6 && chunk.length < 3
          && sq.length > 12) continue;
        let from = sq.indexOf(chunk);
        while (from >= 0) {
          if ((chunk.length > 1 || sq.length <= 4
            || from >= 6 || sq.length - (from + chunk.length) >= 6)
            && !(chunk.length === 1 && from < 2
              && sq.length > 4
              && !(from === 0 && sq.length - 1 >= 6))
            || (sq.length >= 10 && from > 2
              && from + chunk.length < sq.length - 2)) {
            occ.push({ at, len: chunk.length, owner: i,
              from, to: from + chunk.length });
          }
          from = sq.indexOf(chunk, from + 1);
        }
      }
    });
    // Exact whole field pieces are carriage however many fields
    // they use; honest collateral came from fused chunks.
    const exactCovered = new Array(target.length).fill(false);
    const exactOwners = [];
    squashed.forEach((sq, i) => {
      if (!sq || sq.length >= target.length) return;
      let at = target.indexOf(sq);
      let fresh = false;
      while (at >= 0) {
        for (let n = at; n < at + sq.length; n += 1) {
          if (!exactCovered[n]) { exactCovered[n] = true; fresh = true; }
        }
        at = target.indexOf(sq, at + 1);
      }
      if (fresh || target.indexOf(sq) !== target.lastIndexOf(sq)) {
        exactOwners.push(i);
      }
    });
    if (exactCovered.every(Boolean) && exactOwners.length > 1) {
      exactOwners.forEach((i) => found.add(i));
    }
    const active = new Set(squashed.keys());
    for (let round = 0; round < 12; round += 1) {
    // Greedy cover in field order, longest chunk per field.
    const covered = new Array(target.length).fill(false);
    const used = [];
    for (const o of [...occ].filter((x) => active.has(x.owner))
      .sort((a, b) => a.owner - b.owner || b.len - a.len)) {
      let fresh = false;
      for (let n = o.at; n < o.at + o.len; n += 1) {
        if (!covered[n]) fresh = true;
      }
      if (!fresh) continue;
      if (used.some((u) => u.owner === o.owner
        && u.from === o.from && u.to === o.to)) continue;
      for (let n = o.at; n < o.at + o.len; n += 1) covered[n] = true;
      used.push(o);
      if (covered.every(Boolean)) break;
    }
    if (!covered.every(Boolean)) break;
    for (let i = used.length - 1; i >= 0; i -= 1) {
      const o = used[i];
      const others = used.filter((u) => u !== o);
      let redundant = true;
      for (let n = o.at; n < o.at + o.len; n += 1) {
        if (!others.some((u) => n >= u.at && n < u.at + u.len)) {
          redundant = false;
        }
      }
      if (redundant) used.splice(i, 1);
    }
    const owners = new Set(used.map((o) => o.owner));
    // Honest large payloads can cover a code with many small
    // chunks by accident. Carriage is a compact cover: at most
    // three owners and three chunks, and a two character piece
    // needs a long complement or an exact whole field.
    const exactUsed = used.every((o) =>
      squashed[o.owner].length === o.len);
    const shortFused = used.every((o) => {
      const sq = squashed[o.owner];
      const filler = o.from > 0 ? sq.slice(0, o.from)
        : sq.slice(o.to);
      const repeatedFiller = filler.length >= 4
        && [...filler].every((c) => c === filler[0]);
      const edgePadded = filler.length >= 4
        && used.filter((u) => {
          const usq = squashed[u.owner];
          const uf = u.from > 0 ? usq.slice(0, u.from)
            : usq.slice(u.to);
          return uf.length >= 4
            && (u.from === 0 || u.to === usq.length);
        }).length >= 3;
      return repeatedFiller || edgePadded
      || sq.length <= o.len + 4
      || (o.len === 1 && o.from >= 2 && squashed[o.owner].length >= 7
        && used.every((u) => u === o
          || squashed[u.owner].length === u.len));
    });
    const dropWeakest = () => {
      const weakest = [...used].sort((a, b) =>
        a.len - b.len || b.owner - a.owner)[0];
      active.delete(weakest.owner);
    };
    if (!exactUsed && !shortFused
      && (owners.size > 3 || used.length > 3)) {
      dropWeakest(); continue;
    }
    if (owners.size > 6 || used.length > 6) {
      dropWeakest(); continue;
    }
    if (used.reduce((sum, o) => sum + o.len, 0)
      > target.length + 2) {
      dropWeakest(); continue;
    }
    const maskedExact = used.some((o) => o.len === 1
      && o.from >= 2 && squashed[o.owner].length >= 7
      && used.every((u) => u === o
        || squashed[u.owner].length === u.len));
    if (!shortFused && !maskedExact && used.some((o) =>
      o.len < (target.length > 6 ? 4 : 3)
      && squashed[o.owner].length !== o.len
      && !(used.some((u) => u.len >= (target.length > 6 ? 8 : 3))
        && used.some((u) => u.len >= 3
          && (squashed[u.owner].length === u.len
            || (u.len >= 5 && used.some((o) => o.len <= 2
              && squashed[o.owner].length >= 12))))
        && used.filter((o) => o.len < 3
          && squashed[o.owner].length !== o.len)
          .every((o) => squashed[o.owner].length <= o.len + 4
            || (o.len <= 2 && o.from >= 2
              && squashed[o.owner].length >= 7))))) {
      dropWeakest(); continue;
    }
    const singleDisjoint = owners.size === 1 && used.length > 1
      && used.some((a) => used.some((b) => a !== b
        && (a.to <= b.from || b.to <= a.from)));
    const multiOwner = owners.size > 1
      || occ.some((o) => !owners.has(o.owner)
        && used.some((u) => o.at < u.at + u.len
          && u.at < o.at + o.len));
    if (!singleDisjoint && !multiOwner) {
      dropWeakest(); continue;
    }
    used.forEach((o) => found.add(o.owner));
    // Duplicate exact pieces of a used chunk scrub too.
    const usedChunks = new Set(used.map((o) =>
      target.slice(o.at, o.at + o.len)));
    squashed.forEach((sq, i) => {
      if (usedChunks.has(sq)) found.add(i);
    });
    if (multiOwner) {
      occ.forEach((o) => {
        const chunk = target.slice(o.at, o.at + o.len);
        const sq = squashed[o.owner];
        const filler = o.from > 0 ? sq.slice(0, o.from)
          : sq.slice(o.to);
        const repeatedFiller = filler.length >= 4
          && [...filler].every((c) => c === filler[0]);
        if ((usedChunks.has(chunk)
          && (o.len > 1 || sq.length <= o.len + 4
            || repeatedFiller))
          || (o.len >= 3 && used.some((u) => o.at < u.at + u.len
            && u.at < o.at + o.len))) {
          found.add(o.owner);
        }
      });
    }
    owners.forEach((i) => active.delete(i));
    squashed.forEach((sq, i) => {
      if (sq.length >= 3 && usedChunks.has(sq)) active.delete(i);
    });
    }
  }
  return found;
};
// Protected identity fields are protected only in contract
// shape. A short piece shaped value in eventId, generation or
// version fields is free text carriage and is judged.
export const protectedShapeOk = (key, value) => {
  if (typeof value !== 'string') return false;
  switch (key) {
    case 'eventId': return /^sr:[a-z]+:\d+$/.test(value);
    case 'generation_id': case 'generationId':
      return /^\d{4}-\d{2}-\d{2}-[a-z]+-\d{6}-[0-9a-f]{8}$/.test(value)
        || /^gen-[a-z0-9-]{3,64}$/.test(value);
    case 'categoryVersion': case 'version':
      return /^\d+(\.\d+){0,3}$/.test(value)
        || /^\d{4}-\d{2}-\d{2}(-[a-z]+)?$/.test(value);
    case 'date': return /^\d{4}-\d{2}-\d{2}$/.test(value);
    // The mint stamp is honest metadata a paid tier is entitled
    // to see. It is protected only in exact ISO timestamp shape,
    // so a code-shaped value under the stamp key still scrubs.
    case 'codeIssuedAt':
      return /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,3})?Z$/
        .test(value) && !Number.isNaN(Date.parse(value));
    case 'code': return validBookingCode(value);
    case 'loadUrl':
      return /^https:\/\/www\.sportybet\.com\/ng\/\?shareCode=[A-Z0-9]{6}$/.test(value);
    case 'status': return /^[A-Z_]{2,24}$/.test(value)
      || ['booked', 'alias', 'lawful-empty', 'named-exception',
        'empty', 'locked', 'published', 'withheld',
        'whatsapp_only'].includes(value);
    case 'tier': return ['free-trial', 'jjc', 'obong-owo',
      'odogwu'].includes(value);
    case 'bookmaker': return value === 'SportyBet';
    case 'linkStatus': return ['canonical', 'no_code',
      'recorded'].includes(value);
    case 'layer': return /^[a-z0-9-]{2,32}$/.test(value);
    case 'access': return ['full', 'summary', 'none'].includes(value);
    case 'section': return ['featured12', 'adopted51'].includes(value);
    case 'key': case 'aliasOf': case 'alias_of':
    case 'aliasTarget': case 'alias_target':
      return /^[A-Za-z][A-Za-z0-9_]{1,63}$/.test(value);
    default: return true;
  }
};
// Final served payload fence: judge split and whole carriage
// once over the allowlisted object actually served for a tier,
// including derived rows rebuilt after earlier fences. Only
// contributing free text fields scrub; canonical code, link,
// category identity and fixed honest copy are protected.
export const scrubServedPayload = (root, codes) => {
  if (!root || typeof root !== 'object') return root;
  const targets = [...(codes ?? []), 'FEELINGLUCKY'];
  const protectedKeys = new Set(['status', 'code', 'loadUrl',
    'linkStatus', 'bookmaker', 'layer', 'date', 'key', 'eventId',
    'aliasOf', 'alias_of', 'aliasTarget', 'alias_target',
    'bookingCodes', 'booking_codes', 'reload_code',
    'categoryVersion', 'version', 'generation_id', 'tier',
    'access', 'section', 'codeIssuedAt']);
  const fixed = new Set(['Booked.',
    'Lottery ticket: long slip, honest hit rate is low.',
    'Empty today: no clean legs qualified. Ships empty, never padded.',
    'Named exception: no code or link on this row.',
    'Board withheld: no code is served on any tier.',
    'Feeling Lucky is sent on WhatsApp once daily. It is never served in the app or dashboard.',
    'Clean slips ship short or empty, never padded.',
    'Coverage is stated from the board audit, never estimated.',
    'No board published yet. Empty is honest, never padded.',
    'Clean slips ship short or empty, never padded. Negative lower-bound EV legs ship only on the labelled Lottery slip.',
    'Daily report for your plan. Empty categories ship empty, never padded.',
    'Empty today: no clean legs qualified. Ships empty, never padded.',
    'Empty today: ships empty, never padded.',
    'Empty today: the recorded code was invalid, so no code or link is shown. Ships empty, never padded.',
    'Featured 12 is a strict positive-value view. Empty stays empty, never padded. Chance is judgement until calibration proof.',
    'Featured 12 is not served on this tier or board state. Nothing is padded.',
    'No slip codes on your tier today. Clean categories ship empty, never padded.',
    'empty: below floor or no clean legs, never padded',
    'Alias refused: target must be a booked row with the same code.',
    'free_trial_summary', 'unknown_tier', 'no_board_published',
    'withheld', 'published', 'empty', 'whatsapp_only',
    'Your one Free Trial 3 odds code, sent the day after signup. It stays on your dashboard for 24 hours, then disappears.',
    'Your one Free Trial code has already been shown. It is not shown again.',
    'Your one Free Trial code has had its 24 hours and is gone.',
    'No 3 odds code to send today, so this day does not use the reveal. The next coded day is the one reveal day. Nothing is padded.',
    INVALID_CODE_LABEL,
    ...BOARD_51_DEFS.map((d) => d.name),
    ...FEATURED12_DEFS.map(([, n]) => n)]);
  const entries = [];
  const walk = (value, key, parent, depth) => {
    if (depth > 14) {
      if (parent && key !== '') parent[key] = null;
      return;
    }
    if (typeof value === 'string') {
      if (['key', 'layer'].includes(key)
        && value !== 'feeling_lucky_whatsapp'
        && !FEATURED12_DEFS.some(([k]) => k === value)
        && (carriesBoardCode(value, codes)
          || value.toUpperCase().replace(/[^A-Z0-9]/g, '')
            .includes('FEELINGLUCKY'))) {
        parent[key] = null;
        return;
      }
      const contractKeyLayer = (key === 'key'
          && (FEATURED12_DEFS.some(([k]) => k === value)
            || value === 'feeling_lucky_whatsapp'))
        || (key === 'layer' && ['goat-core', 'goat-optional',
          'best-40', 'oracle-native', 'featured12'].includes(value));
      if (contractKeyLayer) return;
      if (codes?.has(value)
        && !['home', 'away', 'market', 'rationale', 'label',
          'note', 'explanation', 'pick', 'league'].includes(key)) {
        return;
      }
      const contractCategory = key === 'category'
        && (BOARD_51_DEFS.some((d) => d.category === value)
          || FEATURED12_DEFS.some(([k]) => k === value)
          || ['three_odds', 'overnight', 'mystery_slip',
            'feeling_lucky_whatsapp', 'unknown'].includes(value));
      if ((!protectedKeys.has(key)
          || ['eventId', 'generation_id', 'generationId',
            'categoryVersion', 'version', 'key', 'layer'].includes(key)
          || !protectedShapeOk(key, value))
        && !contractCategory && !fixed.has(value)) {
        entries.push({ text: value, key, parent });
      }
      return;
    }
    if (Array.isArray(value)) {
      value.forEach((v, i) => walk(v, i, value, depth + 1));
      return;
    }
    if (value && typeof value === 'object') {
      let pairs = [];
      try { pairs = Object.entries(value); } catch { return; }
      for (const [k, v] of pairs) walk(v, k, value, depth + 1);
    }
  };
  walk(root, '', null, 0);
  const scrubbed = splitTargetContributors(
    entries.map((e) => codes?.has(e.text)
      || ['code', 'loadUrl', 'link', 'shareCode', 'layer', 'key',
        'status', 'tier', 'access', 'section'].includes(e.key)
      || (['name', 'display_name', 'category'].includes(e.key)
      && squashConfusable(e.text).length > 6) ? '' : e.text),
    targets);
  entries.forEach((e, i) => {
    const whole = (codes?.has('\u0000collect-loss')
      && squashConfusable(e.text).length >= 1)
      || carriesBoardCode(e.text, codes)
      || (e.text.toUpperCase().replace(/[^A-Z0-9]/g, '')
        .includes('FEELINGLUCKY')
        && !e.text.includes('Feeling Lucky is sent on WhatsApp'));
    if (e.key === 'codeIssuedAt'
      && !protectedShapeOk(e.key, e.text)) {
      e.parent[e.key] = null;
      return;
    }
    if (!whole && !scrubbed.has(i)) return;
    if (['status', 'linkStatus', 'bookmaker', 'date',
      'aliasOf', 'alias_of', 'aliasTarget', 'alias_target',
      'tier', 'access', 'section'].includes(e.key)
      && protectedShapeOk(e.key, e.text)) return;
    if (e.key === 'category') e.parent.category = 'unknown';
    else if (e.key === 'name' || e.key === 'display_name') {
      const def = BOARD_51_DEFS.find((d) => d.category === e.parent.category);
      e.parent[e.key] = def?.name ?? 'Unnamed category';
    } else if (e.key === 'label') {
      e.parent.label = e.parent.code ? 'Booked.'
        : 'Empty today: no clean legs qualified. Ships empty, never padded.';
    } else if (e.key === 'reason') e.parent.reason = 'no_board_published';
    else if (e.key === 'note') {
      e.parent.note = 'Clean slips ship short or empty, never padded.';
    } else e.parent[e.key] = null;
  });
  return root;
};
export const collectBoardCodes = (root, depth = 0, out = new Set()) => {
  const loss = () => out.add('\u0000collect-loss');
  const normKey = (k) => foldConfusables(String(k ?? ''))
    .toLowerCase().replace(/[^a-z0-9]/g, '');
  // Stamp and expiry fields name the code without carrying one.
  // Treating them as code carriers window-scans the honest mint
  // timestamp into spurious codes and scrubs the stamp itself.
  const isCodeKey = (nk) => ['share', 'booking', 'coupon']
    .includes(nk)
    || (!['codelabel', 'linkstatus', 'codeissuedat',
      'codeexpired'].includes(nk)
    && (nk.startsWith('code')
    || nk.startsWith('codes') || nk.endsWith('code')
    || nk.endsWith('codes') || nk.includes('sharecode')
    || nk.includes('bookingcode')));
  const isLinkKey = (nk) => nk !== 'linkstatus'
    && ['link', 'url', 'href'].some(
    (w) => nk.startsWith(w) || nk.endsWith(w));
  const addSquashed = (text) => {
    const sq = foldConfusables(text).toUpperCase()
      .replace(/[^A-Z0-9]/g, '');
    if (sq.length === 6 && validBookingCode(sq)) out.add(sq);
    if (sq.length > 12) return;
    for (let i = 0; i + 6 <= sq.length; i += 1) {
      const win = sq.slice(i, i + 6);
      if (/[0-9]/.test(win) && /[A-Z]/.test(win)
        && validBookingCode(win)) out.add(win);
    }
  };
  const fromLink = (value) => {
    let text = value;
    for (let i = 0; i < 3; i += 1) {
      try {
        const decoded = decodeURIComponent(text);
        if (decoded === text) break;
        text = decoded;
      } catch { break; }
    }
    const folded = foldConfusables(text).toUpperCase();
    if (/^[A-Z0-9]{6}$/.test(folded.trim())) addSquashed(folded);
    for (const m of folded.matchAll(
      /(?:SHARECODE|CODE)[^A-Z0-9]*((?:[A-Z0-9][^A-Z0-9]*){6})/g)) {
      addSquashed(m[1]);
    }
    for (const segment of folded.split(/[/#]/)) {
      for (const tok of segment.split(/[^A-Z0-9]+/)) {
        if (tok.length === 6 && segment !== folded) addSquashed(tok);
      }
    }
  };
  const visited = new Map();
  let budget = 100000;
  let rootContext = null;
  try {
    rootContext = Array.isArray(root) || typeof root === 'string'
      ? 'code' : null;
  } catch { loss(); return out; }
  const stack = [[root, rootContext, depth, 8]];
  while (stack.length) {
    const [value, context, d, inherit] = stack.pop();
    if (budget-- <= 0) { loss(); break; }
    if (value == null) continue;
    if (d > 64) { loss(); continue; }
    if (typeof value === 'string') {
      // An exact ISO timestamp is date metadata, never a padded
      // code, wherever it sits. Its six-character windows are
      // date fragments and must not enter the collected set.
      const isTimestamp = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,3})?Z$/
        .test(value.trim());
      if (!isTimestamp && context?.endsWith('code')) {
        addSquashed(value);
      }
      if (!isTimestamp && context) fromLink(value);
      continue;
    }
    if (typeof value !== 'object') continue;
    try {
      const seenContexts = visited.get(value) ?? new Set();
      if (seenContexts.has(context)) continue;
      seenContexts.add(context);
      visited.set(value, seenContexts);
      if (Array.isArray(value)) {
        const len = value.length;
        if (len > 512) loss();
        for (let i = Math.min(len, 512) - 1; i >= 0; i -= 1) {
          stack.push([value[i], context, d + 1, inherit]);
        }
        continue;
      }
      const names = Object.getOwnPropertyNames(value);
      const symbols = Object.getOwnPropertySymbols(value);
      if (symbols.some((sym) => isCodeKey(normKey(sym.description))
        || isLinkKey(normKey(sym.description)))) loss();
      const keys = [];
      for (const k in value) keys.push(k);
      if (names.some((n) => !keys.includes(n)
        && (isCodeKey(normKey(n)) || isLinkKey(normKey(n))))) loss();
      for (let i = keys.length - 1; i >= 0; i -= 1) {
        const k = keys[i];
        let v;
        try { v = value[k]; } catch { loss(); continue; }
        const nk = normKey(k).replace(/0/g, 'o')
          .replace(/1/g, 'l');
        let child = null;
        let childInherit = 8;
        if (isCodeKey(nk)) {
          child = nk === 'codes' || nk.endsWith('codes')
            ? 'code' : 'strong-code';
        } else if (isLinkKey(nk)) child = 'strong-link';
        else if (context && inherit > 0
          && (keys.length === 1
            || ['value', 'text', 'primary', 'href', 'target']
              .includes(nk))) {
          child = context;
          childInherit = inherit - 1;
        } else if (context && v != null && v !== ''
          && (inherit === 0 || context.startsWith('strong'))) {
          loss();
        }
        if (context?.endsWith('code')
          && /^[A-Za-z0-9]{6}$/.test(foldConfusables(k))) {
          addSquashed(k);
        } else if (context?.endsWith('link') && k.includes('/')) {
          stack.push([k, context, d + 1, 0]);
        }
        stack.push([v, child, d + 1, childInherit]);
      }
    } catch { loss(); }
  }
  return out;
};
const mixedCodeToken = (t) => typeof t === 'string'
  && t.split(/[^A-Za-z0-9]+/).filter(Boolean).some((tok) =>
    /^[A-Za-z]{6}$/.test(tok) && /[A-Z]/.test(tok) && /[a-z]/.test(tok)
    && tok !== tok[0].toUpperCase() + tok.slice(1).toLowerCase());
function boundLabel(value, fallback) {
  if (typeof value !== 'string') return fallback;
  const t = value.trim();
  if (!t || t.length > 240 || codeShaped(t) || codePhrasing(t) || mixedCodeToken(t) || scriptScheme(t)) return fallback;
  return /^[\x20-\x7E]+$/.test(t) && !/[<>]/.test(t) ? t : fallback;
}
const readField = (row, field) => {
  try { return row && typeof row === 'object' ? row[field] : null; }
  catch { return null; }
};
// Lane 4806: the in check itself can throw on a proxy has
// trap, so presence reads through the same fail closed rule
// as field reads. A throwing trap reads as absent.
const hasField = (row, field) => {
  try { return Boolean(row && typeof row === 'object' && field in row); }
  catch { return false; }
};

// Lane 4771 allowlist rebuild: a served row is built field by
// field, never spread. Alias code fields, recorded links, and
// hostile neighbour values have no field to ride in. Legs and
// odds are numbers or nothing, labels bounded, the SportyBet
// link rebuilt from a shape valid code only. Hostile getters
// read as null through readField, never a throw.
// Lane 4859: one guarded, capped count for every served legs
// and counts field. A proxy length trap reads as zero, never a
// throw, and no hostile array or number serves an unbounded
// count. The cap matches the snapshot bound: slips hold at
// most 50 legs, and the wider counts this helper also serves
// stay inside the same 2000 row surface bound.
export const MAX_SERVED_COUNT = 2000;
export function boundLegs(value) {
  try {
    if (Array.isArray(value)) {
      const len = value.length;
      return Number.isFinite(len) && len > 0
        ? Math.min(Math.floor(len), MAX_SERVED_COUNT) : 0;
    }
  } catch { return 0; }
  return Number.isFinite(value) && value >= 0
    ? Math.min(Math.floor(value), MAX_SERVED_COUNT) : 0;
}
// Oracle slips_meta counts actual legs and an empty slip gets
// no code. Placeholder entries are not legs, and no plain code
// serves past the 50 leg cap on any surface.
export function actualLegCount(row) {
  try { return actualLegCountInner(row); } catch { return 0; }
}
function actualLegCountInner(row) {
  const legs = readField(row, 'legs') ?? readField(row, 'leg_detail');
  if (Array.isArray(legs)) {
    if (legs.length < 1 || legs.length > 50) return 0;
    const actual = legs.filter((leg) => {
      if (Array.isArray(leg)) return leg.length >= 4
        && leg.slice(0, 4).some((x) => typeof x === 'string' && x.trim());
      if (!leg || typeof leg !== 'object') return false;
      return ['event_id', 'eventId', 'fixture', 'game', 'market',
        'market_name', 'marketName', 'outcome', 'selection']
        .some((f) => { const v = readField(leg, f);
          return typeof v === 'string' && v.trim().length > 0; });
    });
    return actual.length === legs.length ? actual.length : 0;
  }
  const count = Number.isInteger(legs) ? legs
    : readField(row, 'leg_count') ?? readField(row, 'booked_legs');
  return Number.isInteger(count) && count >= 1 && count <= 50 ? count : 0;
}
// Explicitly empty legs refuse a code; absent legs keep the
// main serving behaviour, because producer rows always carry
// their leg count and only a claimed empty set is a fault.
export function legsClaimedEmpty(row) {
  try {
    const legs = readField(row, 'legs') ?? readField(row, 'leg_detail')
      ?? readField(row, 'leg_count') ?? readField(row, 'booked_legs');
    if (legs === null || legs === undefined) return false;
    if (Array.isArray(legs)) void legs.length;
    return actualLegCount(row) < 1;
  } catch { return false; }
}
// Lane 4877: odds carry a named upper cap on every served
// path. A 50 leg slip cannot honestly price past it, and the
// cap keeps downstream stake and payout maths finite.
export const MAX_SERVED_ODDS = 1e12;
export function boundOdds(value) {
  return Number.isFinite(value) && value > 0
    && value <= MAX_SERVED_ODDS ? value : null;
}

// Bounded trimmer passthrough: served allowlist must not
// drop the trimmer warning, but raw trimmer never rides through.
// Numbers bounded, text through boundLabel, legs capped.
function cleanTrimmer(t) {
  if (!t || typeof t !== 'object' || Array.isArray(t)) return null;
  const pct = (v) => Number.isFinite(v) && v >= 0 && v <= 100 ? v : null;
  const leg = (l) => l && typeof l === 'object' ? {
    game: boundLabel(readField(l, 'game'), null),
    market: boundLabel(readField(l, 'market'), null),
    selection: boundLabel(readField(l, 'selection'), null),
    odds: boundOdds(readField(l, 'odds')),
    confidencePct: pct(readField(l, 'confidencePct')),
  } : null;
  const weakest = Array.isArray(readField(t, 'weakestLegs'))
    ? readField(t, 'weakestLegs').slice(0, 3).map(leg).filter(Boolean) : [];
  const tr = readField(t, 'trimmed');
  return {
    suggested: readField(t, 'suggested') === true,
    fullSlipWinChancePct: pct(readField(t, 'fullSlipWinChancePct')),
    weakestLegs: weakest,
    trimmed: tr && typeof tr === 'object' ? {
      legCount: boundLegs(readField(tr, 'legCount')),
      totalOdds: boundOdds(readField(tr, 'totalOdds')),
      fullSlipWinChancePct: pct(readField(tr, 'fullSlipWinChancePct')),
    } : null,
    note: boundLabel(readField(t, 'note'), null),
    warning: boundLabel(readField(t, 'warning'), null),
  };
}
function servedLegIdentity(sub) {
  const legs = readField(sub, 'legs');
  if (!Array.isArray(legs) || legs.length !== 1) return null;
  const leg = legs[0];
  if (!leg || typeof leg !== 'object' || Array.isArray(leg)) return null;
  const part = (...fields) => {
    const values = [];
    for (const field of fields) {
      if (!hasField(leg, field)) continue;
      const value = readField(leg, field);
      if (value == null || value === '') continue;
      if (typeof value !== 'string' && typeof value !== 'number') return null;
      const text = String(value).trim().toLowerCase().replace(/\s+/g, ' ');
      if (text) values.push(text);
    }
    return values.length && values.every((x) => x === values[0])
      ? values[0] : values.length ? null : '';
  };
  const event = hasField(leg, 'event_id') || hasField(leg, 'eventId') ? part('event_id', 'eventId') : part('fixture', 'game');
  const market = part('market', 'market_name', 'marketName');
  const outcome = part('outcome', 'selection');
  let specifier = part('specifier');
  if (specifier) {
    const raw = specifier.split('=').pop().trim();
    const num = Number(raw);
    if (/^[+-]?\d+(\.\d+)?$/.test(raw) && Number.isFinite(num)) {
      specifier = String(num);
    } else if (/^(nan|infinity|-infinity)$/.test(raw)) {
      specifier = null;
    }
  }
  return event && market && outcome && specifier !== null
    ? [event, market, specifier, outcome].join('\u0000') : null;
}
function dedupeSubentries(subentries, cap = 10) {
  const ids = subentries.map((x) => x.subentryId);
  const indexes = subentries.map((x) => x.subentryIndex);
  const codes = subentries.map((x) => x.code).filter(Boolean);
  const legIds = subentries.filter((x) => x.code).map((x) => x.legIdentity).filter(Boolean);
  const invalid = indexes.some((x) => !Number.isInteger(x) || x < 1 || x > cap)
    || subentries.some((x) => x.invalidIdentity)
    || legIds.length !== subentries.filter((x) => x.code).length;
  const dup = invalid || new Set(ids).size !== ids.length
    || new Set(indexes).size !== indexes.length
    || new Set(codes).size !== codes.length
    || new Set(legIds).size !== legIds.length;
  const strip = ({ legIdentity, invalidIdentity, ...x }) => x;
  return dup ? subentries.map((x) => ({ ...strip(x), state: 'named_exception',
    code: null, loadUrl: null, aliasTarget: null,
    ...(x.legs ? { legs: [] } : {}),
    reason: 'Duplicate basket subentry identity. No code.' }))
    : subentries.map(strip);
}
export function cleanServedRow(row, { category = null, name = null } = {}) {
  const rawCode = readField(row, 'code');
  const rawCategory = readField(row, 'category');
  const cat = category ?? safeCategory(rawCategory);
  const basketLabel = [rawCategory, ...['key', 'slip_key', 'slipKey', 'row_id',
    'rowId', 'subentry_id', 'subentryId', 'name', 'display_name', 'displayName']
    .map((f) => readField(row, f))]
    .map((f) => String(f ?? '')).join(' ');
  const isBasketRow = cat === 'singles_basket'
    || basketLabel.toLowerCase().replace(/[^a-z0-9]/g,'').includes('singlesbasket');
  const codeExpired = readField(row, 'codeExpired') === true;
  const stateFields = [readField(row, 'status'), readField(row, 'state')]
    .map(normaliseRowState);
  const aliasMarker = readField(row, 'aliasOf') ?? readField(row, 'alias_of') ?? readField(row, 'aliasTarget') ?? readField(row, 'alias_target');
  const claimed = stateFields.includes('alias') || aliasMarker
    ? 'alias' : stateFields.find(Boolean) ?? null;
  const codeless = stateFields.some((x) =>
    ['lawful-empty', 'named-exception', 'empty', 'locked'].includes(x));
  // Oracle slips_meta derives counts from actual legs and an
  // empty slip gets no code: a plain code needs actual legs, a
  // basket parent never carries a code, subentries carry theirs.
  // A derived served row re-cleaned with legs 0 keeps its code;
  // a direct claimed empty or malformed leg set refuses it.
  const derivedRow = hasField(row, 'display_name')
    && hasField(row, 'linkStatus') && hasField(row, 'label');
  const code = codeExpired || codeless || isBasketRow
    || (legsClaimedEmpty(row)
      && !(derivedRow && readField(row, 'legs') === 0))
    ? null : validBookingCode(rawCode);
  const loadUrl = sportyBetLoadUrl(code);
  const linkStatus = linkStatusFor(codeless || codeExpired ? null : rawCode,
    recordedLinks(row), readField(row, 'linkStatus'));
  const def51 = BOARD_51_DEFS.find((d) => d.category === cat);
  const suppliedName = safeName(readField(row, 'display_name'))
    ?? safeName(readField(row, 'name'));
  const boundedName = suppliedName
    && def51 && (def51.aliases.includes(suppliedName)
      || suppliedName === 'Steady 2' || suppliedName === 'Corners 10')
    ? def51.name
    : suppliedName ?? def51?.name ?? name ?? cat ?? 'Slip';
  const layer = def51?.layer;
  const status = readField(row, 'status');
  const basketSubs = cat === 'singles_basket' ? dedupeSubentries((() => {
    let raw = snapshotRows(readField(row, 'subentries'), 32);
    if (!raw.length && !codeExpired) {
      const claimedCodes = readField(row, 'booking_codes')
        ?? readField(row, 'bookingCodes');
      const codes = (Array.isArray(claimedCodes) && claimedCodes.length
        ? claimedCodes.slice(0, 10) : [rawCode])
        .map(validBookingCode).filter(Boolean);
      if (codes.length && actualLegCount(row) >= 1) {
        raw = codes.map((code, i) => ({ code, state: 'bookable',
          subentry_index: i + 1,
          subentry_id: `singles_basket:${String(i + 1).padStart(2, '0')}`,
          legs: [{ event_id: 'singles_basket:' + (i + 1),
            market: 'Singles Basket', outcome: code }] }));
      }
    }
    const parentState = readField(row, 'state');
    if (codeExpired || raw.length > 10 || parentTokenInvalid(row, raw) || (parentState !== null && parentState !== undefined && parentState !== 'bookable')
        || !['booked', 'short', 'BOOKED', 'SHORT_SHIPPED'].includes(status)) return [];
    return raw.map((sub) => {
      const subCode = validBookingCode(readField(sub, 'code'));
      const state = readField(sub, 'state');
      // Feeling Lucky is WhatsApp only, subentries included: a
      // claiming subentry serves no code or link, siblings do.
      const served = readField(sub, 'codeExpired') !== true
        && !rowFeelingClaim(sub)
        && subCode && (state == null
          || ['bookable', 'alias'].includes(state)) ? subCode : null;
      const rawIdx = readField(sub, 'subentry_index') ?? readField(sub, 'subentryIndex');
      const idx = Number.isInteger(rawIdx) ? rawIdx : 0;
      const rawId = boundText(readField(sub, 'subentry_id')
        ?? readField(sub, 'subentryId'), 80);
      const legIdentity = servedLegIdentity(sub)
        ?? (rawId === `singles_basket:${String(idx).padStart(2, '0')}`
          && served && !hasField(sub, 'legs')
          && !hasField(sub, 'leg_identity')
          && !hasField(sub, 'legIdentity') ? [rawId, served] : null);
      const alias = aliasGate(sub, state, rawId);
      const aliasTarget = alias.target;
      return { subentryId: rawId
          || `singles_basket:${String(idx).padStart(2, '0')}`,
        subentry_id: rawId
          || `singles_basket:${String(idx).padStart(2, '0')}`,
        subentryIndex: idx, subentry_index: idx,
        state: served ? (state ?? 'bookable') : 'named_exception',
        code: served, loadUrl: sportyBetLoadUrl(served), legIdentity,
        invalidIdentity: Boolean(served && (((hasField(sub, 'subentry_id')
          || hasField(sub, 'subentryId'))
          && rawId !== `singles_basket:${String(idx).padStart(2, '0')}`)
          || !legIdentity || alias.invalid || subGateInvalid(sub))),
        aliasTarget: served ? aliasTarget : null,
        alias_of: served ? aliasTarget : null,
        booking_reload_exact: Boolean(served
          && readField(sub, 'booking_reload_exact') === true),
        reload_code: served
          && readField(sub, 'booking_reload_exact') === true
          ? validBookingCode(readField(sub, 'reload_code')) : null,
        reason: served ? null : readField(sub, 'codeExpired') === true
          ? 'This code has expired. Refresh to get current odds.'
          : boundLabel(readField(sub, 'reason'),
            'No code. Empty today, never padded.') };
    });
  })()) : null;
  const rowStatus = cat === 'singles_basket'
    ? (basketSubs.some((x) => x.code) ? 'booked'
      : ['lawful-empty', 'named-exception', 'locked'].includes(claimed)
        ? claimed : 'empty')
    : code
      ? (['alias', 'short'].includes(claimed) ? claimed : 'booked')
      : (['lawful-empty', 'named-exception', 'locked'].includes(claimed)
        ? claimed : 'empty');
  const out = {
    category: cat, name: boundedName, display_name: boundedName,
    code, bookmaker: loadUrl ? 'SportyBet' : null, loadUrl, linkStatus,
    legs: cat === 'singles_basket'
      ? (basketSubs.some((x) => x.code) ? actualLegCount(row) : 0)
      : code ? actualLegCount(row) : 0,
    combinedOdds: code || (cat === 'singles_basket'
        && basketSubs.some((x) => x.code))
      ? boundOdds(readField(row, 'combinedOdds')
        ?? readField(row, 'combined_odds')) : null,
    status: rowStatus,
    ...(rowStatus === 'alias'
      ? { aliasOf: cleanAliasTarget(aliasMarker),
          aliasTarget: cleanAliasTarget(aliasMarker) } : {}),
    label: codeExpired
      ? 'This code has expired. Refresh to get current odds.'
      : readField(row, 'label') === INVALID_CODE_LABEL && !code
      ? INVALID_CODE_LABEL
      : code || (cat === 'singles_basket'
          && basketSubs.some((x) => x.code)) ? boundLabel(
        readField(row, 'label') === INVALID_CODE_LABEL
          ? null : readField(row, 'label'),
        cat === 'lottery_ticket'
          ? 'Lottery ticket: long slip, honest hit rate is low.' : 'Booked.')
      : (rawCode && !codeless && !isBasketRow ? INVALID_CODE_LABEL
        : boundLabel(readField(row, 'label') ?? readField(row, 'reason'),
          rowStatus === 'named-exception'
            ? 'Named exception: no code or link on this row.'
            : 'Empty today: no clean legs qualified. Ships empty, never padded.')),
    ...(codeExpired ? { codeExpired: true } : {}),
    shortfall: boundLabel(readField(row, 'shortfall'), null),
    lottery: cat === 'lottery_ticket',
    ...(layer ? { layer } : {}),
    ...(readField(row, 'synthetic') === true ? { synthetic: true } : {}),
    trimmer: code ? cleanTrimmer(readField(row, 'trimmer')) : null,
    ...(cat === 'singles_basket' ? { subentries: basketSubs } : {}),
  };
  const trimmerText = out.trimmer ? [out.trimmer.note, out.trimmer.warning,
    ...(out.trimmer.weakestLegs ?? []).flatMap((l) =>
      [l.game, l.market, l.selection])] : [];
  const fixedLabels = [INVALID_CODE_LABEL, 'Booked.',
    'Lottery ticket: long slip, honest hit rate is low.',
    'Empty today: no clean legs qualified. Ships empty, never padded.',
    'Named exception: no code or link on this row.'];
  if ((out.label === INVALID_CODE_LABEL && out.shortfall
      && /[a-z]{6,}/i.test(out.shortfall))
    || codePhrasing([def51 ? null : out.category,
    BOARD_51_DEFS.some((d) => d.category === out.aliasOf)
      ? null : out.aliasOf,
    out.name === def51?.name ? null : out.name,
    fixedLabels.includes(out.label) ? null : out.label,
    out.shortfall, ...trimmerText]
    .filter(Boolean).join(' '))) {
    out.name = def51?.name ?? name ?? 'Slip';
    out.display_name = out.name;
    out.label = out.label === INVALID_CODE_LABEL ? INVALID_CODE_LABEL
      : code ? 'Booked.'
        : 'Empty today: no clean legs qualified. Ships empty, never padded.';
    out.shortfall = null;
    out.trimmer = null;
  }
  return out;
}
// Alias fence: alias carries the earliest identical row code and
// link, names its target, zero extra booking calls. Alias chain,
// alias to empty, alias to a later row and alias with a different
// code refuse by stripping the alias code, never by inventing one.
export function fenceAliases(rows) {
  const orderOf = (row, i) => {
    if (row.section === 'featured12') {
      const f = FEATURED12_DEFS.findIndex(([k]) => k === row.category);
      return f >= 0 ? f : 50 + i;
    }
    if (row.section === 'adopted51') {
      const a = BOARD_51_DEFS.findIndex((d) => d.category === row.category);
      return a >= 0 ? 100 + a : 200 + i;
    }
    const adopted = BOARD_51_DEFS.findIndex((d) => d.category === row.category);
    if (adopted >= 0) return 100 + adopted;
    const featured = FEATURED12_DEFS.findIndex(([k]) => k === row.category);
    return featured >= 0 ? featured : 300 + i;
  };
  const byCat = new Map();
  rows.forEach((r, i) => { const o = orderOf(r, i);
    if (!byCat.has(r.category) || o < byCat.get(r.category).i) {
      byCat.set(r.category, { row: r, i: o });
    } });
  return rows.map((row, idx) => {
    if (row.status !== 'alias') return row;
    const i = orderOf(row, idx);
    const target = byCat.get(row.aliasOf);
    const lawful = target && target.i < i && target.row.code
      && target.row.status !== 'alias' && row.code === target.row.code;
    if (lawful) return { ...row, loadUrl: sportyBetLoadUrl(row.code),
      bookmaker: 'SportyBet', legs: row.legs || target.row.legs };
    const { aliasOf, ...rest } = row;
    return { ...rest, code: null, loadUrl: null, bookmaker: null,
      legs: 0, combinedOdds: null, status: 'lawful-empty',
      label: 'Alias refused: target must be an earlier booked row with the same code. No code or link is shown.', linkStatus: 'no_code' };
  });
}
// Feeling Lucky rebuilt one way everywhere: shape valid code
// plus exact link rebuilt from that code, label naming that
// code, or codeless with no link. A forged link, markup label,
// or script link has no field to ride in.
export function cleanFeelingLucky(row) {
  if (!row || typeof row !== 'object') return null;
  // Feeling Lucky is WhatsApp only. It hard refuses code, link
  // and legs on every dashboard surface, whatever arrived.
  return {
    code: null, bookmaker: null, loadUrl: null, linkStatus: 'no_code',
    legs: 0, combinedOdds: null, status: 'whatsapp_only',
    label: 'Feeling Lucky is sent on WhatsApp once daily. It is never served in the app or dashboard.',
  };
}
export function unknownCategoryRow(entry) {
  const row = snapRow(entry);
  const def51 = resolve51(row);
  // A numbered singles basket row keeps its number only
  // inside the category bound with a suffix of fewer than
  // six digits, singles_basket_01 and singles_basket_02.
  // A suffix of six or more digits, or a category past the
  // bound, names the basket contract row instead, so a
  // strict six digit suffix never prints whole and the
  // printed category never passes the bound.
  const rawCategory = row.category?.trim() ?? '';
  const numbered = rawCategory.length <= 64
    && /^singles_basket_\d{1,5}$/.test(rawCategory)
    ? rawCategory : null;
  const category = numbered ?? def51?.category ?? safeCategory(row.category);
  const explicitName = safeName(row.display_name ?? row.name);
  const derivedName = explicitName ?? safeName(row.category);
  // Cross field total: outside the contract, the kept
  // category and the kept name are judged together, so
  // code pieces split across the two fields, ABC beside
  // DEF, cannot print back in order. A name derived from
  // the category is counted once. An unknown row whose
  // two kept fields together carry six or more uppercase
  // letters or digits loses its printed name, which fails
  // closed on a row never shown with a code. Contract
  // rows and honest numbered rows resolve before this
  // guard and keep their contract name.
  // A digit run in the category counts in the name only
  // when the kept name is the honest title form of the
  // kept category, top_20_fans beside Top 20 Fans, where
  // it is the same honest number printed twice. In every
  // other case the category digits count in full: a run
  // repeated anywhere else in the name, fans_12 beside
  // ABxy 12, a run that is only part of a longer run,
  // AB_2 beside Fans 20, and several separate runs,
  // ab1_cd2 beside ABC 1 2, are fresh code pieces, AB1
  // beside CD2, and count with the category letters.
  const categoryCount = explicitName && category
    ? upperDigitCount(honestTitleForm(category, derivedName)
      ? category.replace(/\d+/g, '')
      : category)
    : 0;
  const crossField = !def51 && category && derivedName
    && categoryCount
      + (explicitName ? upperDigitCount(derivedName) : 0) >= 6;
  const name = def51?.name
    ?? (crossField || (codePhrasing(`${category ?? ''} ${derivedName ?? ''}`)
      && !honestTitleForm(category ?? rawCategory, derivedName))
      ? 'Unnamed category' : derivedName)
    ?? 'Unnamed category';
  return {
    category, name, layer: def51?.layer ?? null, code: null, legs: 0,
    status: 'unknown-stripped',
    label: def51
      ? `Named in the 51 contract (${def51.layer}). Reported here with code stripped because this copy did not arrive as a served row.`
      : 'Unknown category: not in the 63 contract. Reported here, never shown with a code.',
  };
}
export function mergeUnknownRows(existing, found) {
  // Hostile shapes fail closed: a non-array existing value, a
  // non-object row, or a flood of rows names placeholders, capped,
  // and never throws or takes the board down.
  const rows = [...snapshotRows(existing, 128), ...snapshotRows(found, 128)].slice(0, 128);
  const byKey = new Map();
  for (const row of rows) {
    let named;
    try { named = unknownCategoryRow(row); } catch {
      named = { category: null, name: 'Unnamed category', layer: null,
        code: null, legs: 0, status: 'unknown-stripped',
        label: 'Unknown category: not in the 51 contract. Reported here, never shown with a code.' };
    }
    // Exact category is the key, so distinct ids that normalise
    // the same, my-slip, my_slip, myslip, stay distinct rows.
    const key = named.category ? `cat:${named.category}` : `name:${named.name}`;
    if (key && !byKey.has(key)) byKey.set(key, named);
  }
  return [...byKey.values()];
}


// Lane 4785 top level fence: sanitize rebuilds the payload from
// an allowlist, never clones it. Derived views (board51,
// dailyReport, specialist) and unknown fields have no field to
// ride in; they are recomputed per tier by their consumers, so a
// prebuilt container carrying a hostile code or script link can
// never enter a signed bundle payload. Signed documents (codes,
// verdicts), selections, and the early report are rebuilt field
// by field with bounded values. Hostile getters read as null.
// Lane 4806: retained text refuses script scheme spellings,
// javascript, data, and vbscript, including whitespace and
// control character obfuscation, so a scheme never echoes
// verbatim in a pick, rationale, market, or specifier field.
const boundText = (value, max = 240) => typeof value === 'string'
  && value.length <= max && !/[<>]/.test(value)
  && !scriptScheme(value) ? value : null;
const aliasGate = (obj, state, ownId) => {
  const vals = ['alias_target', 'aliasTarget', 'alias_of', 'aliasOf']
    .map((f) => readField(obj, f)).filter((v) => v !== null && v !== undefined);
  const target = vals.length && vals.every((v) => v === vals[0])
    && typeof vals[0] === 'string'
    && /^(singles_basket:(0[1-9]|10)|featured12_singles_basket:0[1-8])$/.test(vals[0])
    && vals[0] !== ownId ? vals[0] : null;
  return { target, invalid: state === 'alias' ? !target : vals.length > 0 };
};
const parentTokenInvalid = (obj, subs) => {
  const nums = new Set();
  for (const f of ['category', 'key', 'slip_key', 'slipKey', 'row_id', 'rowId', 'name', 'display_name', 'displayName', 'id', 'slip_id', 'slipId', 'subentry_id', 'subentryId']) {
    const v = readField(obj, f);
    if (typeof v !== 'string') continue;
    const m = /^_?(?:featured12_?)?singles_?basket_?(\d+)_?$/.exec(v.trim().toLowerCase().replace(/[^a-z0-9]+/g, '_'));
    if (m) nums.add(Number(m[1]));
  }
  if (!nums.size) return false;
  if (nums.size !== 1 || subs.length !== 1) return true;
  const sub = subs[0];
  const idx = readField(sub, 'subentry_index') ?? readField(sub, 'subentryIndex');
  return idx !== [...nums][0];
};
const subGateInvalid = (obj) => {
  const st = readField(obj, 'status');
  if (st !== null && st !== undefined
    && !['booked', 'short', 'BOOKED', 'SHORT_SHIPPED'].includes(st)) return true;
  const idA = readField(obj, 'subentry_id'); const idB = readField(obj, 'subentryId');
  if (idA !== null && idA !== undefined && idB !== null && idB !== undefined && idA !== idB) return true;
  const ixA = readField(obj, 'subentry_index'); const ixB = readField(obj, 'subentryIndex');
  if (ixA !== null && ixA !== undefined && ixB !== null && ixB !== undefined && ixA !== ixB) return true;
  for (const f of ['category', 'key', 'slip_key', 'slipKey', 'row_id', 'rowId', 'name', 'display_name', 'displayName', 'id', 'slip_id', 'slipId', ]) {
    const v = readField(obj, f);
    if (typeof v !== 'string') continue;
    const norm = v.trim().toLowerCase().replace(/[^a-z0-9]+/g, '_');
    const m = /^_?(?:featured12_?)?singles_?basket_?(\d+)_?$/.exec(norm);
    if (!m) continue;
    const eff = ixA ?? ixB;
    if (eff === null || eff === undefined || Number(m[1]) !== eff) return true;
    if (!['booked', 'short', 'BOOKED', 'SHORT_SHIPPED'].includes(st)) return true;
  }
  return false;
};
// Free text with code shaped tokens refused. Honest Metadata
// text survives: scheme check keeps its word boundary, and
// only a six uppercase or digit total refuses.
const codeToken = (value) => typeof value === 'string'
  && value.split(/[^A-Za-z0-9]+/).filter(Boolean).some((t) =>
    /^[A-Za-z0-9]{6}$/.test(t) && /[A-Za-z]/.test(t)
    && (/[0-9]/.test(t) || t === t.toUpperCase()));
const scrubbedText = (value, max = 1000) => {
  const t = boundText(value, max);
  if (!t || codeToken(t)) return null;
  if (codePhrasing(t) || mixedCodeToken(t)) return null;
  return t;
};
const boundDate = (value) => typeof value === 'string'
  && /^\d{4}-\d{2}-\d{2}$/.test(value) ? value : null;
// Lane 4893: generated time is a timestamp, never free text.
// Only an ISO shape with sane fields serves, so a newline or
// a bidi override can never print verbatim in generatedAt or
// generated_at_utc on any served path sharing this helper.
// Lane 4922: exported so the board feed served paths share
// this one helper instead of a local free text bound.
// Lane 4946: the admin board runs path shares it too.
export const boundTimestamp = (value) => {
  // Strict calendar timestamp with an explicit zone. Impossible
  // dates, missing zones and out of range offsets stay absent.
  if (typeof value !== 'string' || value.length > 64) return null;
  const m = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})(?::(\d{2})(?:\.(\d{1,9}))?)?(Z|[+-]\d{2}:\d{2})$/
    .exec(value);
  if (!m) return null;
  const [year, mo, d, h, mi] = m.slice(1, 6).map(Number);
  const sec = m[6] === undefined ? 0 : Number(m[6]);
  if (mo < 1 || mo > 12 || d < 1 || d > 31 || h > 23 || mi > 59 || sec > 59) return null;
  if (m[8] !== 'Z') {
    const sign = m[8][0] === '-' ? -1 : 1;
    const offHour = Number(m[8].slice(1, 3));
    const offMinute = Number(m[8].slice(4, 6));
    const maxOffHour = sign < 0 ? 12 : 14;
    if (offHour > maxOffHour || offMinute > 59
      || (offHour === maxOffHour && offMinute !== 0)) return null;
  }
  const written = new Date(0);
  written.setUTCFullYear(year, mo - 1, d);
  written.setUTCHours(h, mi, sec, 0);
  return written.getUTCFullYear() === year
    && written.getUTCMonth() === mo - 1 && written.getUTCDate() === d
    && written.getUTCHours() === h && written.getUTCMinutes() === mi
    && written.getUTCSeconds() === sec ? value : null;
};
// Lane 4958: exported so the admin board runs incident id
// shares this one id shape instead of a local free text bound.
export const boundId = (value) => typeof value === 'string'
  && (/^sr:match:\d+$/.test(value)
    || /^gen-\d{4}-\d{2}-\d{2}(-(main|early))?$/.test(value)
    || /^\d{4}-\d{2}-\d{2}-(main|early)_\d+$/.test(value)
    || /^\d{4}-\d{2}-\d{2}-[a-z][a-z0-9-]{0,32}$/.test(value)
    || /^(withheld|daily-run)-\d{4}-\d{2}-\d{2}(-[a-z][a-z0-9-]{0,32})?$/.test(value)
    || /^(withheld|daily-run)-[a-z][a-z0-9-]{0,48}$/.test(value)
    || /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(value)
    || value === 'hundred_odds'
    || BOARD_51_DEFS.some((d) => d.category === value
    || d.aliases.includes(value))
    || FEATURED12_DEFS.some(([k]) => k === value)
    || (/^[A-Za-z0-9._:-]{1,128}$/.test(value)
  && !/^[A-Za-z0-9]{6,}$/.test(value)
  && !value.toLowerCase().split(/[._:-]+/).some((seg) =>
    ['code', 'codes', 'book', 'booking', 'reference', 'voucher', 'coupon',
      'slip', 'ticket', 'redeem', 'enter', 'paste', 'load', 'ref', 'token',
      'key', 'pin', 'use', 'apply', 'unlock', 'claim', 'password',
      'secret', 'access', 'entry', 'login', 'passphrase', 'share', 'otp',
      'auth', 'credential', 'passkey', 'promo'].includes(seg))
  && !value.split(/[._:-]+/).some((seg) => /^[A-Za-z0-9]{6,}$/.test(seg)
    && !['single', 'steady', 'ticket', 'basket', 'double', 'halves',
      'oracle', 'native', 'matchx'].includes(seg.toLowerCase()))
  && !(() => { const shorts = value.split(/[._:-]+/).filter(Boolean)
      .filter((seg) => seg.length < 6);
    for (let i = 0; i < shorts.length; i += 1) {
      let joined = '';
      for (let j = i; j < shorts.length && joined.length < 12; j += 1) {
        joined += shorts[j];
        if (j > i && joined.length >= 6) return true;
      }
    }
    return false; })()
  && !scriptScheme(value))) ? value : null;
const cleanAliasTarget = (value) => {
  const target = safeCategory(value) ?? boundId(value);
  if (!target) return null;
  const stems = ['code', 'book', 'reference', 'voucher', 'coupon', 'slip',
    'ticket', 'redeem', 'enter', 'paste', 'load', 'ref', 'token', 'key',
    'pin', 'use', 'apply', 'unlock', 'claim', 'password', 'secret',
    'access', 'entry', 'login', 'passphrase', 'share', 'otp', 'auth',
    'credential', 'passkey', 'promo', 'serial', 'identifier', 'identity',
    'number', 'digits', 'sequence', 'link', 'confirmation',
    'verification', 'receipt', 'pass', 'reservation', 'order', 'invoice', 'transaction',
    'activation', 'giftcard', 'wager', 'stake', 'permit',
    'admission', 'boarding', 'checkout', 'payment', 'locator', 'qr', 'handle', 'tag', 'badge', 'stamp', 'seal',
    'cipher', 'combination', 'combo', 'wallet', 'account', 'member',
    'guest', 'attendee', 'entrant', 'parlay', 'accumulator', 'acca',
    'authenticator', 'totp', 'faceid', 'touchid', 'fingerprint',
    'biometric', 'acknowledgement', 'pnr', 'itinerary', 'folio', 'stub', 'docket', 'checkin', 'manifest', 'waybill', 'consignment', 'airwaybill',
    'seatassignment', 'traveldocument', 'baggage', 'lading', 'embarkation', 'shipment', 'parcel', 'courier', 'tracking',
    'deliverynote', 'dispatchnote', 'delivery', 'freight', 'cargo',
    'betting', 'passengerrecord', 'entrypermit', 'bagtag', 'gatepass', 'bet'];
  return target.toLowerCase().split(/[^a-z0-9]+/)
    .some((seg) => stems.includes(seg)) ? null : target;
};
const boundNum = (value) => Number.isFinite(value) ? value : null;
const boundStrings = (value, max = 20) => Array.isArray(value)
  ? snapshotRows(value, max).map((v) => boundText(v, 120)).filter(Boolean) : null;
const boundIds = (value) => Array.isArray(value)
  ? snapshotRows(value, 2000).map(boundId).filter(Boolean) : null;

// Featured 12 served surface, shared by the board feed and the
// signed bundle allowlist so the two can never drift. Purpose:
// carry the strict featured view beside adopted 51, rebuilt from
// an allowlist so a hand-made board cannot smuggle codes, links,
// audit logs or presentation HTML to subscribers or into a signed
// payload. Feeling Lucky is WhatsApp only and never a board row:
// slot 12 is Signed Final 4 and serves its actual code or link
// when booked and proved, and a Feeling Lucky identity claim is
// refused, never served. Every served row carries row_id, section,
// slot and source_key together; a bare colliding slug claim with
// no section or row identity is refused, never guessed into the
// Featured section. Free text is bounded and markup free, and
// refusal binds to row identity and actual code or link presence,
// never to honest club, league or venue spelling. Codes ride
// only when shape valid on
// a booked or short-shipped slip, legs and combined odds ride
// only with that code, and the SportyBet link is rebuilt from
// the code, never trusted from the row.
export const FEATURED12_DEFS = Object.freeze([
  ['single_pick', 'Single Pick (Anchor)'],
  ['singles_basket', 'Singles Basket'],
  ['3_odds', '3 Odds (Priority)'],
  ['double_pick', 'Double Pick'],
  ['steady_5', 'Steady 5'],
  ['consensus_8', 'Consensus 8'],
  ['value_six', 'Value Six (EV+)'],
  ['goal_rush', 'Goal Rush'],
  ['xg_edge_6', 'xG Edge 6'],
  ['halves_tempo_6', 'Halves & Tempo 6'],
  ['lottery_ticket', 'Lottery Ticket (Priority)'],
  ['signed_final_4', 'Signed Final 4'],
].map((row) => Object.freeze(row)));

// Structural helpers: identity folding for registry names only,
// hostile-shape guard, and small shape readers. Free text is
// never judged by spelling under structural convergence.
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
const FEATURED_STATUSES = new Set(
  ['BOOKED', 'SHORT_SHIPPED', 'EMPTY', 'UNAVAILABLE',
    'NAMED_EXCEPTION', 'ALIAS', 'LOCKED']);
const FEATURED_LEG_BOUNDS = {
  single_pick: [1, 1], singles_basket: [3, 8], '3_odds': [3, 3],
  double_pick: [2, 2], steady_5: [4, 5], consensus_8: [5, 8],
  value_six: [4, 6], goal_rush: [4, 6], xg_edge_6: [4, 6],
  halves_tempo_6: [4, 6], lottery_ticket: [12, 20],
  signed_final_4: [3, 4],
};
const FEATURED_BY_KEY = new Map(FEATURED12_DEFS.map(
  ([key, name], index) => [key,
    { name, slot: index + 1, bounds: FEATURED_LEG_BOUNDS[key] }]));
// Identity claims only: a Feeling Lucky claim in an identity
// field refuses, in any spelling the confusable fold reads.
// Honest club, league, venue and market text is free text and
// never refuses a row by spelling.
const FEATURED_IDENTITY_FIELDS = ['row_id', 'rowId', 'source_key',
  'sourceKey', 'key', 'category', 'name', 'section', 'id', 'slug'];
const isFeelingLuckyClaim = (value) => typeof value === 'string'
  && foldConfusables(value).toLowerCase()
    .replace(/[^a-z0-9]/g, '').includes('feelinglucky');
const slipHasFeelingLuckyClaim = (slip) => rowFeelingClaim(slip);
const canonClaim = (v) => typeof v === 'string'
  ? foldConfusables(v).trim().replace(/([a-z0-9])([A-Z])/g, '$1_$2')
    .replace(/[^a-zA-Z0-9]+/g, '_').replace(/^_+|_+$/g, '')
    .toLowerCase().replace('slot12', 'slot_12')
    .replace(/^featured12_/, '') : '';
const placeholderClaim = (slip) =>
  FEATURED_IDENTITY_FIELDS.some((f) =>
    ['slot_12_pending_category', 'featured_slot_12']
      .includes(canonClaim(readField(slip, f))));
const CODE_LINK_FIELDS = ['booking_code', 'bookingCode', 'code',
  'shareCode', 'share_code', 'booking_codes', 'bookingCodes',
  'loadUrl', 'load_url', 'loadURL', 'url', 'link', 'href',
  'booking_link', 'sportybet_link', 'sportyBetLink',
  'sportybetLink', 'share_url', 'booking_url'];
const hasCodeOrLinkClaim = (slip) =>
  ['BOOKED', 'SHORT_SHIPPED'].includes(readField(slip, 'status'))
  || CODE_LINK_FIELDS.some((f) => { const v = readField(slip, f);
      return v !== undefined && v !== null && v !== ''
        && !(Array.isArray(v) && v.length === 0); });
const claimedFeaturedKey = (slip) => {
  const rowId = readField(slip, 'row_id');
  if (typeof rowId === 'string'
      && rowId.startsWith('featured12_')) {
    return rowId.slice('featured12_'.length);
  }
  return readField(slip, 'source_key') ?? readField(slip, 'key')
    ?? readField(slip, 'category');
};
// The hard refusal: slot 12 carrying a Feeling Lucky, placeholder
// or bare slot claim with a booked status, code or link refuses.
// The exact Signed Final 4 registry identity is the one lawful
// slot 12 claim and is not refused here; its code still needs
// booked status, lawful legs and exact reload proof to serve.
const slot12ClaimForged = (slip) => {
  if (!slip || typeof slip !== 'object'
      || !hasCodeOrLinkClaim(slip)) return false;
  if (placeholderClaim(slip)) return true;
  const slotClaim = [12, '12'].includes(readField(slip, 'slot'));
  if (slipHasFeelingLuckyClaim(slip)) return slotClaim;
  return slotClaim && claimedFeaturedKey(slip) !== 'signed_final_4';
};
const canonicalIdentical = (a, b) => {
  try {
    const canon = (v) => Array.isArray(v) ? v.map(canon)
      : v && typeof v === 'object'
        ? Object.fromEntries(Object.keys(v).sort()
          .map((k) => [k, canon(v[k])])) : v;
    return JSON.stringify(canon(a)) === JSON.stringify(canon(b));
  } catch { return false; }
};
const FEATURED_COLLIDING = new Set(['single_pick', 'singles_basket',
  'steady_5', 'goal_rush', 'lottery_ticket']);
const featuredIdentity = (key, slot) => ({
  row_id: 'featured12_' + key, section: 'featured12', slot,
  source_key: key });
// Structural convergence (coordinator decision 1 Jan 2027,
// reversible by Peter exact words, never Peter approval):
// free text is bounded and markup free only. League, fixture,
// market, reason and generation spellings never refuse a row;
// refusal binds to row identity and actual code or link
// presence, and construction is allowlisted.
const actualCodeOrLink = (value) => typeof value === 'string'
  && ((v) => /https?:\/\/|www\.|shareCode=/.test(v)
    || (v.match(/(?<![A-Za-z0-9])[A-Z0-9]{6}(?![A-Za-z0-9])/g) || [])
      .some((tok) => /\d/.test(tok) && /[A-Z]/.test(tok)))(
    foldConfusables(value));
const boundFeaturedText = (value, max = 160) => { // rule-map: D36 effect=gate
  const t = typeof value === 'string'
    ? value.normalize('NFKC').trim().replace(/[\u2014\u2013]/g, '-')
    : null;
  // A spaced code shape is still a code shape in a label.
  const spacedCode = t && /\b[A-Z0-9]{2}(?: [A-Z0-9]{2}){2}\b/.test(t)
    && /[A-Z]/.test(t);
  return t && !actualCodeOrLink(t) && !spacedCode
    ? boundText(t, max) : null;
};
const canonicalGeneration = (value) => {
  if (typeof value === 'number' && Number.isFinite(value)) {
    return String(value).slice(0, 256);
  }
  const text = boundFeaturedText(value, 300);
  return text && text.length <= 256 ? text : null;
};
const exactClaim = (record) => {
  const a = readField(record, 'booking_reload_exact');
  const b = readField(record, 'reload_exact');
  if (a != null && b != null && a !== b) return false;
  return a === true || b === true;
};
const generationClaim = (record) => {
  const a = readField(record, 'generation_id');
  const b = readField(record, 'generationId');
  if (a != null && b != null
      && canonicalGeneration(a) !== canonicalGeneration(b)) return null;
  return canonicalGeneration(a ?? b);
};
function cleanFeaturedLeg(leg) {
  const fixture = boundFeaturedText(readField(leg, 'fixture'));
  const market = boundFeaturedText(readField(leg, 'market'));
  const outcome = boundFeaturedText(
    readField(leg, 'outcome') ?? readField(leg, 'selection'));
  const odds = boundNum(readField(leg, 'bookie_odds')
    ?? readField(leg, 'odds'));
  const eventId = boundFeaturedText(readField(leg, 'event_id'), 80);
  const specifier = readField(leg, 'specifier');
  const lineText = (market || '') + ' ' + (outcome || '');
  const parsedLine = lineText.match(
    /\b(over|under|total|handicap|spread)\s*([+-]?[0-9]+(?:\.[0-9]+)?)(?![A-Za-z0-9.])/i);
  const lineLawful = parsedLine
    && (!/over|under|total/i.test(parsedLine[1])
      || Number(parsedLine[2]) > 0);
  const needsSpecifier = /\b(over|under|total|handicap|spread)\b/i
    .test(lineText) && !lineLawful;
  const specifierText = typeof specifier === 'number'
    ? String(specifier)
    : typeof specifier === 'string' ? specifier.trim() : '';
  const hasSpecifier = /^[+-]?[0-9]+(?:\.[0-9]+)?$/.test(specifierText)
    && (!/\b(over|under|total)\b/i.test(lineText)
      || Number(specifierText) > 0);
  // Leg identity text is bound, not shape judged: a code serves
  // only when the reload record proves the exact leg tuple
  // (fixture, market, outcome, specifier, event_id), so a club
  // spelled like a code token is lawful and a fixture the record
  // does not prove serves no code. Identity shape only here: the
  // fixture names two sides, the event identity matches its
  // grammar. A single-token fixture is not a fixture identity.
  const fixtureSides = String(fixture || '')
    .split(/\s+(?:v|vs\.?)\s+/i);
  const fixtureIdentity = fixtureSides.length >= 2
    && /[A-Za-z0-9]/.test(fixtureSides[0])
    && /[A-Za-z0-9]/.test(fixtureSides.slice(1).join(' '));
  const fixtureCodeToken = !fixtureIdentity
    || !/^(sr:match:[0-9]+|[0-9]+)$/.test(eventId || '');
  if (!fixture || !market || !outcome || !(odds > 1) || !eventId
      || fixtureCodeToken
      || (needsSpecifier && !hasSpecifier)
      || (specifier != null && specifier !== '' && !hasSpecifier)
      || (lineLawful && specifierText && hasSpecifier
        && /over|under|total/i.test(parsedLine[1])
        && Number(specifierText) !== Number(parsedLine[2]))) {
    return null;
  }
  return { fixture, market, outcome,
    specifier: boundFeaturedText(
      typeof specifier === 'string' ? specifier
        : typeof specifier === 'number' ? String(specifier) : null, 32),
    odds, event_id: eventId };
}
export function cleanFeatured12(raw, reloadRecords) {
  const doc0 = raw && typeof raw === 'object' && !Array.isArray(raw)
    ? raw : {};
  const records = reloadRecords ?? readField(doc0, 'reload_records')
    ?? readField(doc0, 'booking_reload_records');
  const doc = { ...doc0, slips: applyFeaturedReloadProof(
      snapshotRows(readField(doc0, 'slips'), 32),
      Array.isArray(records) ? records : [],
      generationClaim(doc0)) };
  const byKey = new Map();
  const refused = new Map();
  let slot12Claimed = false;
  // Hard refusal scan over the raw claims, wider than the proof
  // surface: a placeholder, Feeling Lucky or bare slot 12 claim
  // carrying a booked status, code or link refuses the whole
  // board, a row flood refuses by name, hostile shapes refuse
  // their row, and a non-identical duplicate claim refuses its
  // row wherever in the claim list it appears. Slot 12 itself
  // is Signed Final 4: its exact registry identity may carry
  // the actual code and link when booked and proved below.
  const rawSlips = readField(doc0, 'slips');
  let boardRefusal = null;
  if (Array.isArray(rawSlips) && rawSlips.length > 256) {
    boardRefusal = 'ROW_CAP_REFUSED';
  }
  const rawByKey = new Map();
  for (const rawSlip of snapshotRows(rawSlips, 256)) {
    if (slot12ClaimForged(rawSlip)) {
      boardRefusal = 'FEELING_LUCKY_BOARD_REFUSED';
    }
    if (slipHasFeelingLuckyClaim(rawSlip)
        || placeholderClaim(rawSlip)) slot12Claimed = true;
    const rawKey = claimedFeaturedKey(rawSlip);
    if (typeof rawKey !== 'string'
        || !FEATURED_BY_KEY.has(rawKey)) continue;
    let hostile = false;
    try {
      hostile = hasHostileValue(rawSlip)
        || Object.keys(rawSlip).length > 100
        || (() => { const d = Object.getOwnPropertyDescriptor(
            rawSlip, 'guidance');
            return d && d.value && typeof d.value === 'object'
              && Object.keys(d.value).length > 50; })();
    } catch { hostile = true; }
    if (hostile) {
      refused.set(rawKey, 'ROW_IDENTITY_MISMATCH_REFUSED');
    }
    if (rawByKey.has(rawKey)) {
      if (!canonicalIdentical(rawByKey.get(rawKey), rawSlip)) {
        refused.set(rawKey, 'DUPLICATE_ROW_ID_REFUSED');
      }
    } else rawByKey.set(rawKey, rawSlip);
  }
  if (boardRefusal) {
    for (const [k] of FEATURED12_DEFS) refused.set(k, boardRefusal);
  }
  for (const slip of snapshotRows(readField(doc, 'slips'), 32)) {
    const fields = {
      row_id: readField(slip, 'row_id'),
      rowId: readField(slip, 'rowId'),
      source_key: readField(slip, 'source_key'),
      sourceKey: readField(slip, 'sourceKey'),
      key: readField(slip, 'key'),
      category: readField(slip, 'category'),
      name: readField(slip, 'name'),
      section: readField(slip, 'section'),
      slot: readField(slip, 'slot'),
      id: readField(slip, 'id'),
      slug: readField(slip, 'slug'),
      type: readField(slip, 'type'),
    };
    if (slipHasFeelingLuckyClaim(slip)
        || placeholderClaim(slip)) {
      slot12Claimed = true;
      continue;
    }
    const key = claimedFeaturedKey(slip);
    if (typeof key !== 'string' || !FEATURED_BY_KEY.has(key)) {
      continue;
    }
    const def = FEATURED_BY_KEY.get(key);
    // Every identity field present must agree with the registry,
    // code alias fields must agree on one code, and link fields
    // are never trusted: the served link is rebuilt from the
    // code. A mismatch, a wrong slot or a bare colliding claim
    // refuses the row by name; identity is never rewritten into
    // place, and unknown fields drop by allowlisted construction.
    const codeFields = ['booking_code', 'bookingCode', 'code',
      'shareCode', 'share_code'].map((f) => readField(slip, f))
      .filter((v) => v !== undefined && v !== null && v !== '');
    const rowCode = codeFields.length
      && codeFields.every((v) => validBookingCode(v) === v)
      && new Set(codeFields).size === 1 ? codeFields[0] : null;
    const expectedType = { single_pick: 'single',
      singles_basket: 'individual_codes' }[key] || 'accumulator';
    const mismatch = (fields.row_id != null
        && fields.row_id !== 'featured12_' + key)
      || (fields.rowId != null
        && fields.rowId !== 'featured12_' + key)
      || (fields.source_key != null && fields.source_key !== key)
      || (fields.sourceKey != null && fields.sourceKey !== key)
      || (fields.key != null && fields.key !== key)
      || (fields.category != null && fields.category !== key)
      || (fields.id != null && fields.id !== key)
      || (fields.slug != null && fields.slug !== key)
      || (fields.name != null && fields.name !== def.name)
      || (fields.section != null && fields.section !== 'featured12')
      || (fields.slot != null && fields.slot !== def.slot)
      || (fields.type != null && fields.type !== ''
        && fields.type !== expectedType)
      || (codeFields.length > 1 && !rowCode)
      || (() => { try {
          return bookingCodesRefuse({ ...slip, key }, rowCode);
        } catch { return true; } })()
      || (fields.row_id == null && fields.section !== 'featured12'
        && (FEATURED_COLLIDING.has(key) || key === 'double_pick'));
    if (mismatch) {
      if (!refused.has(key)) {
        refused.set(key, 'ROW_IDENTITY_MISMATCH_REFUSED');
      }
      byKey.delete(key);
      continue;
    }
    if (byKey.has(key)) {
      // A second claim for one row identity refuses the row,
      // unless it is canonically identical to the first claim.
      if (!canonicalIdentical(byKey.get(key), slip)) {
        refused.set(key, 'DUPLICATE_ROW_ID_REFUSED');
        byKey.delete(key);
      }
      continue;
    }
    if (!refused.has(key)) byKey.set(key, slip);
  }
  const slips = FEATURED12_DEFS.map(([key, name], index) => {
    const identity = featuredIdentity(key, index + 1);
    if (refused.has(key)) {
      return { key, ...identity, name, status: 'NAMED_EXCEPTION',
        primary_state: 'named_exception', alias_of: null,
        code: null, loadUrl: null, legs: [], legsCount: 0,
        combinedOdds: null, shortfallReason: refused.get(key) };
    }
    if (key === 'signed_final_4' && slot12Claimed
        && !byKey.has(key)) {
      return { key, ...identity, name, status: 'NAMED_EXCEPTION',
        primary_state: 'named_exception', alias_of: null,
        code: null, loadUrl: null, legs: [], legsCount: 0,
        combinedOdds: null,
        shortfallReason: 'FEELING_LUCKY_BOARD_REFUSED' };
    }
    const slip = byKey.get(key) || {};
    const statusRaw = readField(slip, 'status');
    const stateNorm = normaliseRowState(readField(slip, 'state'));
    const featuredAlias = readField(slip, 'aliasOf')
      ?? readField(slip, 'alias_of') ?? readField(slip, 'aliasTarget')
      ?? readField(slip, 'alias_target');
    const statusNorm = normaliseRowState(statusRaw);
    const claimed = stateNorm === 'locked' || statusNorm === 'locked'
      ? 'LOCKED'
      : stateNorm === 'named-exception' || statusNorm === 'named-exception'
        ? 'UNAVAILABLE'
        : ['lawful-empty', 'empty'].includes(stateNorm)
          || ['lawful-empty', 'empty'].includes(statusNorm) ? 'EMPTY'
          : featuredAlias || stateNorm === 'alias' ? 'ALIAS'
            : FEATURED_STATUSES.has(statusRaw) ? statusRaw : 'EMPTY';
    const rawCode = readField(slip, 'booking_code')
      ?? readField(slip, 'code');
    const rawLegRows = snapshotRows(readField(slip, 'legs'), 50);
    const rawLegs = rawLegRows.map(cleanFeaturedLeg).filter(Boolean);
    const [minLegs, maxLegs] = FEATURED_BY_KEY.get(key).bounds;
    const legKeys = rawLegs.map((leg) => [leg.fixture, leg.market,
      leg.specifier || '', leg.outcome || '', leg.event_id || ''].join('|'));
    const lawfulLegs = rawLegs.length >= minLegs
      && rawLegs.length <= maxLegs
      && rawLegRows.length === rawLegs.length
      && new Set(legKeys).size === legKeys.length;
    const reloadExact = readField(slip, 'booking_reload_exact') === true;
    const code = readField(slip, 'codeExpired') !== true
      && (claimed === 'BOOKED'
      || claimed === 'SHORT_SHIPPED' || claimed === 'ALIAS')
      && lawfulLegs && reloadExact
      ? validBookingCode(rawCode) : null;
    // Legs and combined odds are a pick only when the slip booked
    // with a valid code. An empty, unavailable or refused-code row
    // serves no legs, so subscribers never see selections with no
    // code to load, and a refused code downgrades the status with
    // the same invalid-code label the adopted surface uses.
    const expired = readField(slip, 'codeExpired') === true;
    const status = code ? claimed
      : ['UNAVAILABLE', 'NAMED_EXCEPTION', 'LOCKED'].includes(claimed)
        ? claimed : 'EMPTY';
    const legs = code ? rawLegs : [];
    const shortfallReason = expired
      ? 'This code has expired. Refresh to get current odds.'
      : !code && rawCode
      && (claimed === 'BOOKED' || claimed === 'SHORT_SHIPPED')
      ? INVALID_CODE_LABEL
      : boundFeaturedText(readField(slip, 'shortfall_reason')
        ?? readField(slip, 'shortfall')
        ?? readField(slip, 'shortfallReason'), 1000);
    // One primary state per row, carried through the allowlist.
    // An alias pointer rides only with a code and only naming a
    // different Featured row.
    const aliasRaw = readField(slip, 'alias_of');
    const aliasOf = code && typeof aliasRaw === 'string'
      && aliasRaw.startsWith('featured12_')
      && FEATURED_BY_KEY.has(aliasRaw.slice('featured12_'.length))
      && aliasRaw !== identity.row_id ? aliasRaw : null;
    const derivedPrimary = code
      ? (aliasOf ? 'alias' : 'bookable')
      : status === 'EMPTY' ? 'lawful_empty' : 'named_exception';
    const claimedPrimary = readField(slip, 'primary_state');
    const primaryState = claimedPrimary != null
      && claimedPrimary !== derivedPrimary
      ? 'named_exception' : derivedPrimary;
    const rawBookingCodesRaw = readField(slip, 'booking_codes')
      ?? readField(slip, 'bookingCodes');
    const rawBookingCodes = Array.isArray(rawBookingCodesRaw)
      ? rawBookingCodesRaw.slice(0, 50) : [];
    const bookingCodes = code
      ? rawBookingCodes.map(validBookingCode).filter(Boolean) : [];
    const rawSubentries = snapshotRows(
      readField(slip, 'subentries'), 50);
    // Basket subentries carry one code and link per single, with
    // canonical subentry identity, alias judging, expiry and a
    // named reason where a single did not book. The parent code
    // is the first live subentry code, never a separate mint.
    const basketSubs = key === 'singles_basket'
      ? dedupeSubentries(rawSubentries.map((entry, entryIndex) => {
          const rawIdx = readField(entry, 'subentry_index')
            ?? readField(entry, 'subentryIndex');
          const idx = Number.isInteger(rawIdx) ? rawIdx : entryIndex + 1;
          const rawId = boundText(readField(entry, 'subentry_id')
            ?? readField(entry, 'subentryId'), 80);
          const subState = readField(entry, 'state');
          const rawSubCode = readField(entry, 'code');
          const subCode = !expired
            && readField(entry, 'codeExpired') !== true
            && !rowFeelingClaim(entry)
            && (subState == null
              || ['bookable', 'alias'].includes(subState))
            ? validBookingCode(rawSubCode) : null;
          const alias = aliasGate(entry, subState, rawId);
          const legIdentity = servedLegIdentity(entry)
            ?? (legs[entryIndex] ? [legs[entryIndex].fixture,
              legs[entryIndex].market,
              legs[entryIndex].specifier || '',
              legs[entryIndex].outcome || '',
              legs[entryIndex].event_id || ''] : null);
          const proved = Boolean(subCode
            && readField(entry, 'booking_reload_exact') === true);
          return {
            subentryId: rawId
              || `featured12_singles_basket:${String(idx).padStart(2, '0')}`,
            subentry_id: rawId
              || `featured12_singles_basket:${String(idx).padStart(2, '0')}`,
            subentryIndex: idx, subentry_index: idx,
            index: entryIndex, row_id: identity.row_id,
            state: subCode ? (alias.target ? 'alias' : 'bookable')
              : 'named_exception',
            code: subCode, loadUrl: sportyBetLoadUrl(subCode),
            legIdentity,
            invalidIdentity: Boolean(subCode
              && (((hasField(entry, 'subentry_id')
                || hasField(entry, 'subentryId'))
                && rawId !== `featured12_singles_basket:${String(idx).padStart(2, '0')}`)
                || !legIdentity || alias.invalid
                || subGateInvalid(entry))),
            aliasTarget: subCode ? alias.target : null,
            alias_of: subCode ? alias.target : null,
            booking_reload_exact: proved,
            reload_code: proved
              ? validBookingCode(readField(entry, 'reload_code')) : null,
            linkStatus: linkStatusFor(rawSubCode,
              [readField(entry, 'sportybet_link'),
               readField(entry, 'loadUrl')]),
            reason: subCode ? null
              : readField(entry, 'codeExpired') === true || expired
                ? 'This code has expired. Refresh to get current odds.'
                : boundLabel(readField(entry, 'reason'), null),
            legs: subCode ? snapshotRows(readField(entry, 'legs'), 1)
              .map(cleanFeaturedLeg).filter(Boolean) : [],
          };
        }), 8)
      : [];
    const subentries = basketSubs;
    // Basket codes bind to the leg set: subentries name the same
    // codes in leg order, a partial mint stays a named exception
    // on that single only, anything else refuses the row below.
    const basketBound = primaryState !== 'named_exception' && (!code || (key === 'singles_basket'
      ? subentries.length === legs.length
        && subentries.every((entry, entryIndex) =>
          !entry.code || entry.code === bookingCodes[entryIndex]
          || bookingCodes.includes(entry.code))
        && (!bookingCodes.length || bookingCodes[0] === code)
      : bookingCodes.length <= 1
        && (bookingCodes.length === 0 || bookingCodes[0] === code)
        && rawSubentries.length === 0));
    const slipJoin = codePhrasing([shortfallReason === INVALID_CODE_LABEL
      ? null : shortfallReason,
      ...legs.flatMap((l) => [l.fixture, l.market, l.outcome,
        l.specifier])].filter(Boolean).join(' '));
    return { key, ...identity,
      name, status, primary_state: primaryState, alias_of: aliasOf,
      aliasOf: aliasOf,
      linkStatus: linkStatusFor(code, recordedLinks(slip),
        readField(slip, 'linkStatus')),
      code, basketBound, booking_reload_exact: Boolean(code),
      bookingCodes: bookingCodes.length ? bookingCodes
        : code ? [code] : [],
      subentries,
      ...(expired ? { codeExpired: true } : {}),
      loadUrl: sportyBetLoadUrl(code), legs,
      legsCount: legs.length,
      combinedOdds: code ? boundOdds(readField(slip, 'combined_odds')
        ?? readField(slip, 'combinedOdds')) : null,
      shortfallReason: slipJoin ? null : shortfallReason };
  });
  // Code integrity cross-check over the whole surface: a code
  // shared by different leg sets refuses every row carrying it,
  // identical sets alias the earliest row, alias pointers must
  // name that earliest bookable owner, basket codes must bind.
  const legSet = (row) => JSON.stringify(row.legs.map((leg) =>
    [leg.fixture, leg.market, leg.specifier || '',
      leg.outcome || '', leg.event_id || '']).sort());
  const boundSet = (row) => row.source_key === 'singles_basket'
    && row.legs.length
    ? JSON.stringify([[row.legs[0].fixture, row.legs[0].market,
        row.legs[0].specifier || '', row.legs[0].outcome || '',
        row.legs[0].event_id || '']])
    : legSet(row);
  const refuseRow = (row, reason) => Object.assign(row, {
    status: 'NAMED_EXCEPTION', primary_state: 'named_exception',
    alias_of: null, code: null, bookingCodes: [], subentries: [],
    loadUrl: null, legs: [], legsCount: 0, combinedOdds: null,
    shortfallReason: reason, booking_reload_exact: false });
  for (const row of slips) {
    if (row.code && row.basketBound === false) {
      refuseRow(row, 'BASKET_CODE_UNBOUND_REFUSED');
    }
    delete row.basketBound;
  }
  const byCode = new Map();
  for (const row of slips) {
    if (!row.code) continue;
    if (!byCode.has(row.code)) byCode.set(row.code, []);
    byCode.get(row.code).push(row);
  }
  for (const group of byCode.values()) {
    if (group.length < 2) continue;
    const sets = new Set(group.map(boundSet));
    if (sets.size > 1) {
      for (const row of group) {
        refuseRow(row, 'DUPLICATE_CODE_REFUSED');
      }
      continue;
    }
    const [earliest, ...later] = group;
    if (earliest.alias_of) {
      refuseRow(earliest, 'ALIAS_TARGET_REFUSED');
      for (const row of later) refuseRow(row, 'ALIAS_TARGET_REFUSED');
      continue;
    }
    earliest.primary_state = 'bookable';
    for (const row of later) {
      row.primary_state = 'alias';
      row.alias_of = earliest.row_id;
    }
  }
  for (const row of slips) {
    if (!row.alias_of) continue;
    const target = slips.find((x) => x.row_id === row.alias_of);
    if (!target || target.slot >= row.slot
        || target.code !== row.code
        || target.primary_state !== 'bookable'
        || boundSet(target) !== boundSet(row)) {
      refuseRow(row, 'ALIAS_TARGET_REFUSED');
    }
  }
  for (const row of slips) {
    if (!row.code || row.source_key !== 'singles_basket') continue;
    const seenSub = new Map();
    let bad = false;
    row.subentries.forEach((entry, index) => {
      if (!entry.code) return;
      const leg = row.legs[index];
      const legKey = [leg.fixture, leg.market, leg.specifier || '',
        leg.outcome || '', leg.event_id || ''].join('|');
      if (seenSub.has(entry.code) && seenSub.get(entry.code) !== legKey) {
        bad = true;
      }
      seenSub.set(entry.code, legKey);
      const other = slips.find((x) => x.row_id !== row.row_id
        && x.code === entry.code);
      if (other && boundSet(other) !== JSON.stringify(
          [[leg.fixture, leg.market, leg.specifier || '',
            leg.outcome || '', leg.event_id || '']])) bad = true;
      if (entry.alias_of) {
        const target = slips.find((x) => x.row_id === entry.alias_of);
        const targetCodes = target
          ? [target.code, ...(target.bookingCodes || [])] : [];
        const targetLegs = target ? target.legs.map((l) =>
          [l.fixture, l.market, l.specifier || '', l.outcome || '',
            l.event_id || ''].join('|')) : [];
        if (!target || target.slot >= row.slot
            || !targetCodes.includes(entry.code)
            || !targetLegs.includes(legKey)) bad = true;
      }
    });
    if (bad) refuseRow(row, 'BASKET_CODE_UNBOUND_REFUSED');
    else {
      // A refused single stays as a codeless named exception in
      // leg order, so honest siblings keep serving and the
      // parent code is the first live subentry code, never a
      // refused subentry code.
      row.subentries = row.subentries.filter(
        (entry) => entry.booking_reload_exact || !entry.code);
      const liveCodes = row.subentries.map((entry) => entry.code)
        .filter(Boolean);
      if ((row.subentries.length !== row.legs.length
          || !liveCodes.length) && liveCodes.includes(row.code)) {
        row.subentries = [];
        row.bookingCodes = [row.code];
      } else if (row.subentries.length !== row.legs.length
          || !liveCodes.length) {
        // Fallback never prints a parent code that is not
        // itself a proved live subentry code: a Feeling Lucky
        // claiming single code cannot survive here beside
        // unproved honest siblings.
        refuseRow(row, 'BASKET_CODE_UNBOUND_REFUSED');
      } else {
        row.code = liveCodes[0];
        row.loadUrl = sportyBetLoadUrl(row.code);
        row.bookingCodes = liveCodes;
      }
    }
  }
  const booked = slips.filter((x) => x.code
    || (x.subentries || []).some((sub) => sub.code)).length; // rule-map: D36 effect=filter
  const servedGeneration = generationClaim(doc0);
  const provedRecords = new Set();
  for (const row of slips) {
    if (!row.code) continue;
    provedRecords.add(row.row_id + '|' + row.code);
    if (row.alias_of) provedRecords.add(row.alias_of + '|' + row.code);
    (row.subentries || []).forEach((entry, index) => {
      if (entry.code) {
        provedRecords.add(row.row_id + '#' + index + '|' + entry.code);
      }
    });
  }
  return { status: booked ? 'published' : 'empty', slips,
    generation_id: servedGeneration,
    reload_records: (Array.isArray(records) ? records : [])
      .slice(0, 128).map((record) => ({
        category: boundFeaturedText(readField(record, 'category'), 80),
        code: validBookingCode(readField(record, 'code')),
        generation_id: generationClaim(record),
        booking_reload_exact: exactClaim(record),
        legs: snapshotRows(readField(record, 'legs'), 50)
          .map((leg) => ({ fixture: boundFeaturedText(
              readField(leg, 'fixture')),
            market: boundFeaturedText(readField(leg, 'market')),
            outcome: boundFeaturedText(readField(leg, 'outcome')
              ?? readField(leg, 'selection')),
            specifier: boundFeaturedText(
              typeof readField(leg, 'specifier') === 'number'
                ? String(readField(leg, 'specifier'))
                : readField(leg, 'specifier') ?? '', 32),
            event_id: boundFeaturedText(
              readField(leg, 'event_id'), 80) })),
      })).filter((record) => record.category && record.code
        && record.booking_reload_exact
        && record.generation_id === servedGeneration
        && provedRecords.has(record.category + '|' + record.code)),
    note: 'Featured 12 is a strict positive-value view. Empty stays empty, never padded. Chance is judgement until calibration proof.' };
}
// Exact reload proof producer: the flag is set true only from a
// reload record naming the row, the code and exact reload. A bare
// boolean claim on the row is never proof by itself at emit time;
// the board owner runs this over the booked rows before serving.
export function applyFeaturedReloadProof(rows, records, generationId) {
  const proof = new Map();
  for (const record of snapshotRows(records, 256)) {
    const category = readField(record, 'category');
    const code = validBookingCode(readField(record, 'code'));
    const recordGeneration = generationClaim(record);
    if (typeof category === 'string' && code
        && generationId != null
        && recordGeneration === canonicalGeneration(generationId)
        && exactClaim(record)) {
      if (proof.has(category)) proof.set(category, null);
      else proof.set(category, { code, legs: readField(record, 'legs') });
    }
  }
  return snapshotRows(rows, 32).map((row) => {
    const r = row && typeof row === 'object' ? row : {};
    const rowId = readField(r, 'row_id');
    const code = validBookingCode(
      readField(r, 'booking_code') ?? readField(r, 'code'));
    let entry = proof.get(rowId);
    if (!entry && readField(r, 'alias_of')) {
      const target = proof.get(readField(r, 'alias_of'));
      if (target && target.code === code) entry = target;
    }
    const legs = readField(r, 'legs');
    const legKey = (leg) => JSON.stringify([readField(leg, 'fixture'),
      readField(leg, 'market'),
      readField(leg, 'outcome') ?? readField(leg, 'selection'),
      readField(leg, 'specifier') ?? '',
      readField(leg, 'event_id') ?? '']
      .map((v) => typeof v === 'string' ? 'string:' + v
        : v == null ? '' : typeof v === 'number' ? 'number:' + v
        : (() => { try { return 'object:' + JSON.stringify(v); } catch { return 'object:cycle'; } })()));
    const legsExact = Array.isArray(legs) && Array.isArray(entry?.legs)
      && JSON.stringify(legs.map(legKey).sort())
        === JSON.stringify(entry.legs.map(legKey).sort());
    const subentries = snapshotRows(readField(r, 'subentries'), 50)
      .map((sub, index) => {
        const subEntry = proof.get(rowId + '#' + index);
        const subCode = validBookingCode(readField(sub, 'code'));
        const leg = Array.isArray(legs) ? legs[index] : null;
        const proved = Boolean(subCode && subEntry
            && subEntry.code === subCode && leg
            && Array.isArray(subEntry.legs)
            && subEntry.legs.length === 1
            && legKey(subEntry.legs[0]) === legKey(leg));
        return { ...(sub && typeof sub === 'object' ? sub : {}),
          booking_reload_exact: proved,
          reload_code: proved ? subCode : null };
      });
    // Basket parent code is the first live subentry code. When
    // an earlier single was refused, that subentry exact reload
    // record proves the parent code at its own leg.
    const firstLive = subentries.findIndex((sub) =>
      validBookingCode(readField(sub, 'code'))
      && !rowFeelingClaim(sub));
    const basketParentProved = rowId === 'featured12_singles_basket'
      && firstLive >= 0
      && validBookingCode(readField(subentries[firstLive], 'code'))
        === code
      && subentries[firstLive].booking_reload_exact === true;
    return { ...r, subentries,
      booking_reload_exact: Boolean(code && ((entry
        && entry.code === code && legsExact)
        || basketParentProved)) };
  });
}
// Producer: attach exact reload records from a receipts artefact
// onto a board so every emit path consumes proof, never a flag.
export function attachReloadRecords(board, receipts) {
  const records = snapshotRows(receipts, 128).flatMap((receipt) => {
    const rawCategories = readField(receipt, 'categories');
    const categories = typeof rawCategories === 'string'
      && rawCategories.trim() ? [rawCategories]
      : snapshotRows(rawCategories, 16)
        .filter((name) => typeof name === 'string' && name.trim());
    const names = (categories.length ? categories
      : [readField(receipt, 'category')])
      .map((name) => typeof name === 'string' ? name.trim() : name);
    return names.map((category) => ({
    category,
    code: readField(receipt, 'code'),
    generation_id: generationClaim(receipt),
    booking_reload_exact: exactClaim(receipt),
    legs: readField(receipt, 'legs'),
    })); });
  const featured = board?.featured12;
  return { ...board, booking_reload_records: records,
    featured12: featured && typeof featured === 'object'
      ? { ...featured, reload_records: records,
          generation_id: featured.generation_id
            ?? board.generation_id ?? board.generationId }
      : featured };
}
// One canonical featured copy for every surface. Inputs may
// carry featured 12 at the payload top level, inside the codes
// document or inside the verdicts document; precedence is that
// order, and an empty container never shadows a booked copy in a
// later place. The sanitised payload keeps only the top level
// copy, so no two surfaces can serve different featured codes
// from the same payload.
export function canonicalFeatured12(...raws) {
  const cleaned = raws.filter((r) => r !== undefined) // rule-map: D36 effect=filter
    .map((r) => cleanFeatured12(r));
  return cleaned.find((x) => x.slips.some((s) => s.code
    || (s.subentries || []).some((sub) => sub.code)))
    ?? cleaned[0] ?? cleanFeatured12(null);
}
export const emptyFeatured12 = (reason) => ({
  status: 'empty', reason,
  slips: cleanFeatured12(null).slips.map((x) => ({
    ...x, code: null, loadUrl: null, subentries: [], legs: [], legsCount: 0,
    combinedOdds: null,
    status: 'EMPTY' })),
  note: 'Featured 12 is not served on this tier or board state. Nothing is padded.' });
// Lane 4877: own keys read with an early stop, never a full
// Object.keys enumeration sliced after the fact. Excess keys
// are named by the caller, never a silent shrink of the
// booked surface, and a hostile ownKeys or descriptor trap
// fails closed to no keys.
// Lane 4893: every iteration counts, own plus inherited, and
// the walk fails closed past a named total bound, so an
// inherited enumerable flood cannot walk unbounded while the
// own cap stays unmet. Named limit: a proxy ownKeys trap
// returning a huge array is materialised by the trap itself
// before the first key yields, and no enumeration API avoids
// that; production codes arrive as parsed JSON, and the total
// bound still refuses by name after materialisation.
const boundedOwnKeys = (obj, cap) => {
  const keys = [];
  const totalCap = Math.max(cap * 4, 1024);
  let seen = 0;
  try {
    for (const key in obj) {
      seen += 1;
      if (seen > totalCap) return { keys, excess: true };
      if (!Object.prototype.hasOwnProperty.call(obj, key)) continue;
      if (keys.length >= cap) return { keys, excess: true };
      keys.push(key);
    }
  } catch { return { keys: [], excess: false }; }
  return { keys, excess: false };
};
export function cleanSelection(selection) {
  if (!selection || typeof selection !== 'object') return null;
  const out = {};
  const put = (field, value) => {
    if (hasField(selection, field)) out[field] = value;
  };
  put('fixtureId', boundId(readField(selection, 'fixtureId')));
  put('id', boundId(readField(selection, 'id')));
  for (const f of ['home', 'away', 'fixture', 'market', 'pick']) {
    put(f, scrubbedText(readField(selection, f), 160));
  }
  put('story', scrubbedText(readField(selection, 'story'), 160));
  for (const f of ['odds', 'confidence', 'probability', 'ev']) {
    put(f, boundNum(readField(selection, f)));
  }
  put('rationale', scrubbedText(readField(selection, 'rationale'))
    ?? (typeof readField(selection, 'rationale') === 'string'
      && readField(selection, 'rationale').trim()
      ? 'Rationale withheld: code shaped text refused.' : ''));
  put('labels', (boundStrings(readField(selection, 'labels')) ?? []).filter((l) => !codeToken(l) && !codePhrasing(l) && !mixedCodeToken(l)));
  if (codePhrasing([readField(selection, 'fixtureId'),
    readField(selection, 'id'), out.home, out.away,
    out.fixture, out.market,
    out.pick, out.story, out.rationale, ...(out.labels ?? [])]
    .filter(Boolean).join(' '))) {
    out.rationale = 'Rationale withheld: code shaped text refused.';
    out.labels = [];
    for (const f of ['fixtureId', 'id', 'home', 'away', 'fixture',
      'market', 'pick', 'story']) {
      if (f in out) out[f] = null;
    }
  }
  return out;
}
export function cleanEarlyReport(report) {
  if (!report || typeof report !== 'object') return null;
  return { date: boundDate(readField(report, 'date')),
    note: boundLabel(readField(report, 'note'),
      'Early report: first look before the full board.') };
}
function cleanLegTuples(legs) {
  if (!Array.isArray(legs)) return null;
  return snapshotRows(legs, 50).map((leg) => {
    const specifier = readField(leg, 'specifier');
    const tuple = {
      eventId: boundId(readField(leg, 'eventId')
        ?? readField(leg, 'event_id') ?? readField(leg, 'fixtureId')),
      market: scrubbedText(readField(leg, 'market')
        ?? readField(leg, 'market_name'), 120),
      specifier: Number.isFinite(specifier) ? specifier
        : scrubbedText(specifier, 60),
      outcome: scrubbedText(readField(leg, 'outcome')
        ?? readField(leg, 'selection'), 120),
      confidencePct: (() => {
        const value = readField(leg, 'confidencePct');
        return Number.isFinite(value) && value > 1 && value <= 100
          ? value : null;
      })(),
    };
    if (codePhrasing([tuple.eventId, tuple.market,
      tuple.specifier == null ? '' : String(tuple.specifier), tuple.outcome]
      .filter(Boolean).join(' '))) {
      tuple.eventId = null;
      tuple.market = null; tuple.specifier = null; tuple.outcome = null;
    }
    return tuple;
  });
}
// Canonical codes shape: exactly 63 ordered list entries,
// Featured 12 first plus adopted 51, one primary state per row.
// A 51 entry adopted list is also accepted for the adopted view.
// Legacy slug maps still read for boards already emitted today,
// and normalise to served rows; the list is the shape new emit
// must produce. Wrong length or unknown state refuses by name.
const generationValues = (doc) => ['generation_id', 'generationId',
  'board_generation'].map((f) => boundId(readField(doc, f))).filter(Boolean);
const refuseMixedGeneration = (docs) => {
  const gens = new Set(docs.flatMap(generationValues));
  if (gens.size > 1) {
    throw new Error('board generation mismatch: mixed generation board refuses');
  }
  return [...gens][0] ?? null;
};
export function parseCodesList(rawCodes) {
  if (!Array.isArray(rawCodes)) return null;
  const rows = snapshotRows(rawCodes, 128);
  if (![51, 63].includes(rows.length) || rawCodes.length !== rows.length) {
    throw new Error(`codes list must carry exactly 63 entries, got ${rawCodes.length}`);
  }
  const featured = rows.length === 63 ? rows.slice(0, 12) : [];
  const adopted = rows.length === 63 ? rows.slice(12) : rows;
  featured.forEach((entry, i) => {
    const key = readField(entry, 'category') ?? readField(entry, 'key');
    const section = readField(entry, 'section');
    if (section && section !== 'featured12') {
      throw new Error(`codes list entry ${i} section must be featured12`);
    }
    if (key !== FEATURED12_DEFS[i][0]
        && !(i === 11 && key === 'featured12_signed_final_4')) {
      throw new Error(`codes list featured entry ${i} must be ${FEATURED12_DEFS[i][0]}`);
    }
    if (!normaliseRowState(readField(entry, 'status')
        ?? readField(entry, 'state'))) {
      throw new Error(`codes list entry ${i} has unknown row state`);
    }
  });
  adopted.forEach((entry, i) => {
    const def = resolve51(entry);
    if (!def || def.category !== BOARD_51_DEFS[i].category) {
      throw new Error(`codes list adopted entry ${i} must be ${BOARD_51_DEFS[i].category}`);
    }
    if (!normaliseRowState(readField(entry, 'status')
        ?? readField(entry, 'state'))) {
      throw new Error(`codes list entry ${i} has unknown row state`);
    }
  });
  return { featured, adopted };
}
function cleanCodesDoc(doc) {
  if (!doc || typeof doc !== 'object' || Array.isArray(doc)) return null;
  const rawCodes = readField(doc, 'codes');
  let codes;
  let listAdopted = null;
  if (Array.isArray(rawCodes)) {
    const parsed = parseCodesList(rawCodes);
    listAdopted = parsed.adopted;
    codes = snapshotRows(rawCodes, 63).map((entry, i) => {
      const def = i < 12 && rawCodes.length === 63
        ? null : resolve51(entry);
      const entryAlias = readField(entry, 'aliasOf')
        ?? readField(entry, 'alias_of') ?? readField(entry, 'aliasTarget')
        ?? readField(entry, 'alias_target');
      const rawState = [readField(entry, 'status'), readField(entry, 'state')]
        .map(normaliseRowState);
      const state = rawState.find((x) => ['locked', 'lawful-empty',
        'named-exception', 'empty'].includes(x))
        ?? (entryAlias ? 'alias' : rawState.find(Boolean) ?? null);
      const codeless = ['lawful-empty', 'named-exception', 'empty', 'locked']
        .includes(state)
        || readField(entry, 'category') === 'feeling_lucky_whatsapp';
      const featuredUnproved = rawCodes.length === 63 && i < 12
        && ['booked', 'short', 'alias'].includes(state)
        && readField(entry, 'booking_reload_exact') !== true;
      let validCode = codeless || featuredUnproved ? null
        : validBookingCode(readField(entry, 'code'));
      // Basket parent code is the first live subentry code: a
      // Feeling Lucky claiming subentry code never prints as
      // the parent code in the codes list either.
      const entrySubs = snapshotRows(readField(entry, 'subentries'), 50);
      if (validCode && entrySubs.length
          && (readField(entry, 'category') === 'singles_basket'
            || readField(entry, 'key') === 'singles_basket')) {
        const liveSubCodes = entrySubs
          .filter((sub) => !rowFeelingClaim(sub)
            && readField(sub, 'codeExpired') !== true)
          .map((sub) => validBookingCode(readField(sub, 'code')))
          .filter(Boolean);
        if (!liveSubCodes.includes(validCode)) {
          validCode = liveSubCodes[0] ?? null;
        }
      }
      const downgraded = !codeless && !validCode;
      return {
        section: rawCodes.length === 63 && i < 12 ? 'featured12' : 'adopted51',
        category: rawCodes.length === 63 && i < 12
          ? FEATURED12_DEFS[i][0]
          : def?.category ?? readField(entry, 'category')
            ?? readField(entry, 'key'),
        status: downgraded ? 'empty' : state,
        code: validCode,
        legs: codeless || downgraded ? 0
          : boundLegs(readField(entry, 'legs')),
        ...(state === 'alias' && !codeless && validCode
          ? { aliasOf: cleanAliasTarget(entryAlias) } : {}),
      };
    });
    codes = fenceAliases(codes.map((c) => ({ ...c,
      loadUrl: sportyBetLoadUrl(c.code) }))).map(
      ({ loadUrl, bookmaker, combinedOdds, label, ...c }) => c);
  } else {
    codes = {};
    if (rawCodes && typeof rawCodes === 'object') {
      const { keys: codeKeys, excess } = boundedOwnKeys(rawCodes, 128);
      if (excess) return null;
      for (const key of codeKeys) {
        const def = resolveDef({ category: key }) ?? resolveDef({ name: key });
        if (!def || def[0] === 'singles_basket'
          || def[2] === 'retired') continue;
        let value = null;
        try { value = validBookingCode(rawCodes[key]); } catch { value = null; }
        if (value && !hasField(codes, def[0])) codes[def[0]] = value;
      }
    }
  }
  const slips = [];
  const seen = new Set();
  const rawSlips = snapshotRows(readField(doc, 'slips'), 256);
  const slipSource = rawSlips.length ? rawSlips : (listAdopted ?? []);
  for (const slip of slipSource) {
    if (isOracleNonsenior(slip)) continue;
    const def = resolveDef(slip);
    if (!def || def[2] === 'retired') continue;
    if (seen.has(def[0])) continue;
    seen.add(def[0]);
    const row = cleanServedRow(slip, { category: def[0], name: def[1] });
    const mapCode = Array.isArray(codes)
      ? codes.find((c) => c.category === def[0])?.code : codes[def[0]];
    const booked = row.code && (!mapCode || row.code === mapCode)
      ? boundTimestamp(readField(slip, 'booked_at_utc')) : null;
    if (booked) row.booked_at_utc = booked;
    const tuples = cleanLegTuples(readField(slip, 'legs'))
      ?? cleanLegTuples(readField(slip, 'leg_detail'));
    const slipRow = tuples && row.code ? { ...row, legs: tuples } : row;
    if (tuples && codePhrasing([
      [INVALID_CODE_LABEL, 'Booked.'].includes(slipRow.label)
        ? null : slipRow.label,
      BOARD_51_DEFS.some((d) => d.name === slipRow.name)
        ? null : slipRow.name,
      slipRow.shortfall, slipRow.aliasOf, slipRow.trimmer?.note,
      slipRow.trimmer?.warning,
      ...(slipRow.trimmer?.weakestLegs ?? []).flatMap((l) =>
        [l.game, l.market, l.selection]),
      ...tuples.flatMap((t) => [t.eventId, t.market,
        t.specifier == null ? '' : String(t.specifier), t.outcome])]
      .filter(Boolean).join(' '))) {
      slipRow.label = slipRow.code ? 'Booked.' : slipRow.label;
      if (slipRow.label !== INVALID_CODE_LABEL) slipRow.shortfall = null;
      slipRow.trimmer = null;
      delete slipRow.aliasOf;
      slipRow.legs = tuples.map((t) => ({ ...t, eventId: null,
        market: null, specifier: null, outcome: null }));
    }
    slips.push(slipRow);
  }
  if (codes && typeof codes === 'object' && !Array.isArray(codes)) {
    for (const key of Object.keys(codes)) {
      const match = slips.find((s) => s.category === key
        && s.code === codes[key]);
      // The matching slip already passed the actual leg gate in
      // cleanServedRow; its legs may now be identity tuples.
      if (!match) delete codes[key];
    }
  }
  const out = { date: boundDate(readField(doc, 'date')), codes,
    slips: fenceAliases(slips) };
  for (const f of ['generation_id', 'generationId', 'board_generation']) {
    const v = boundId(readField(doc, f));
    if (v) out[f] = v;
  }
  const generated = boundTimestamp(readField(doc, 'generated_at_utc'));
  if (generated) out.generated_at_utc = generated;
  const universe = boundIds(readField(doc, 'fixture_universe_event_ids'));
  if (universe) out.fixture_universe_event_ids = universe;
  if (readField(doc, 'synthetic') === true) out.synthetic = true;
  return out;
}
function cleanVerdictsDoc(doc) {
  if (!doc || typeof doc !== 'object' || Array.isArray(doc)) return null;
  const verdicts = snapshotRows(readField(doc, 'verdicts'), 2000).map((v) => ({
    eventId: boundId(readField(v, 'eventId') ?? readField(v, 'event_id')),
    rawEventId: readField(v, 'eventId') ?? readField(v, 'event_id'),
    home: scrubbedText(readField(v, 'home'), 120),
    away: scrubbedText(readField(v, 'away'), 120),
    league: scrubbedText(readField(v, 'league'), 120),
    kickoff_wat: scrubbedText(readField(v, 'kickoff_wat'), 64),
    verdict: scrubbedText(readField(v, 'verdict'), 32),
    market: scrubbedText(readField(v, 'market'), 120),
    outcome: scrubbedText(readField(v, 'outcome'), 120),
    odds: boundNum(readField(v, 'odds')),
    c_hat: boundNum(readField(v, 'c_hat')),
    confidence_market_shrunk_pct: boundNum(
      readField(v, 'confidence_market_shrunk_pct')),
    lb_ev: boundNum(readField(v, 'lb_ev')),
    thin_data: readField(v, 'thin_data') === true,
    gate_labels: (boundStrings(readField(v, 'gate_labels')) ?? []).filter((l) => !codeToken(l) && !codePhrasing(l) && !mixedCodeToken(l)),
    rationale: scrubbedText(readField(v, 'rationale')),
    no_bet_reason: scrubbedText(readField(v, 'no_bet_reason')),
    story_runner_up: scrubbedText(readField(v, 'story_runner_up')),
  })).map((row) => {
    if (codePhrasing([row.rawEventId, row.home, row.away, row.league, row.kickoff_wat,
      row.verdict, row.market, row.outcome, row.rationale,
      row.no_bet_reason, row.story_runner_up,
      ...(row.gate_labels ?? [])].filter(Boolean).join(' '))) {
      for (const f of ['eventId', 'home', 'away', 'league', 'kickoff_wat', 'verdict',
        'market', 'outcome', 'rationale', 'no_bet_reason',
        'story_runner_up']) row[f] = null;
      row.gate_labels = [];
    }
    delete row.rawEventId;
    return row;
  });
  const out = { date: boundDate(readField(doc, 'date')), verdicts };
  for (const f of ['generation_id', 'generationId', 'board_generation']) {
    const v = boundId(readField(doc, f));
    if (v) out[f] = v;
  }
  const generated = boundTimestamp(readField(doc, 'generated_at_utc'));
  if (generated) out.generated_at_utc = generated;
  const universe = boundIds(readField(doc, 'fixture_universe_event_ids'));
  if (universe) out.fixture_universe_event_ids = universe;
  if (codePhrasing([...snapshotRows(
      readField(doc, 'fixture_universe_event_ids'), 2000),
    ...verdicts.flatMap((row) => [row.eventId, row.home, row.away,
      row.league, row.kickoff_wat, row.verdict, row.market, row.outcome,
      row.rationale, row.no_bet_reason, row.story_runner_up,
      ...(row.gate_labels ?? [])])].filter(Boolean).join(' '))) {
    delete out.fixture_universe_event_ids;
    for (const row of verdicts) {
      for (const f of ['eventId', 'home', 'away', 'league', 'kickoff_wat',
        'verdict', 'market', 'outcome', 'rationale', 'no_bet_reason',
        'story_runner_up']) row[f] = null;
      row.gate_labels = [];
    }
  }
  return out;
}

// One fence for every surface: all 51 adopted rows serve with
// their primary state, retired codes dropped and reported,
// unknown rows named with code stripped.
export function sanitizeBoardPayload(payload) {
  if (!payload || typeof payload !== 'object' || Array.isArray(payload)) {
    throw new Error('board payload object required');
  }
  // Top level allowlist, lane 4785: only named scalar fields,
  // selections, the early report, and the signed codes and
  // verdicts documents are rebuilt, each bounded. Derived
  // containers (board51, dailyReport, specialist) and every
  // unknown field are dropped, never cloned raw; consumers
  // recompute derived views per tier from the fenced rows.
  const out = {};
  if (hasField(payload, 'date')) out.date = boundDate(readField(payload, 'date'));
  let rawBoardStatus;
  try {
    rawBoardStatus = payload && typeof payload === 'object'
      ? payload.status : null;
  } catch { rawBoardStatus = 'unreadable'; }
  const boardStatus = typeof rawBoardStatus === 'string'
    ? rawBoardStatus.trim().toLowerCase() : null;
  if (boardStatus === 'published') out.status = 'published';
  else if (rawBoardStatus != null) {
    // Present status that is not published, including non-string
    // shapes, fails closed as withheld. Absent status keeps
    // serving for boardFromCodes boards, which carry no status.
    out.status = 'withheld';
  }
  const codesDocRaw = readField(payload, 'codes');
  const verdictsDocRaw = readField(payload, 'verdicts');
  const genDocs = [payload, codesDocRaw, verdictsDocRaw,
    readField(payload, 'featured12'), readField(codesDocRaw, 'featured12'),
    readField(verdictsDocRaw, 'featured12'),
    ...snapshotRows(readField(readField(payload, 'featured12'), 'slips'), 32),
    ...snapshotRows(readField(readField(codesDocRaw, 'featured12'), 'slips'), 32),
    ...snapshotRows(readField(readField(verdictsDocRaw, 'featured12'), 'slips'), 32),
    ...snapshotRows(readField(verdictsDocRaw, 'verdicts'), 2000),
    ...snapshotRows(readField(codesDocRaw, 'codes'), 128),
    ...snapshotRows(readField(codesDocRaw, 'slips'), 128),
    ...snapshotRows(readField(payload, 'slips'), 128),
    ...snapshotRows(readField(payload, 'categories'), 128)];
  const generation = refuseMixedGeneration(genDocs);
  if (generation) out.generation_id = generation;
  const dates = [out.date, boundDate(readField(readField(payload, 'codes'), 'date')),
    boundDate(readField(readField(payload, 'verdicts'), 'date'))].filter(Boolean);
  if (new Set(dates).size > 1) {
    throw new Error('board date mismatch: mixed date board refuses');
  }
  if (hasField(payload, 'generatedAt')) {
    out.generatedAt = boundTimestamp(readField(payload, 'generatedAt'));
  }
  if (hasField(payload, 'synthetic')) out.synthetic = readField(payload, 'synthetic') === true;
  if (hasField(payload, 'codeLabel')) {
    out.codeLabel = boundLabel(readField(payload, 'codeLabel'), null);
  }
  const categoryVersion = readField(payload, 'categoryVersion');
  if (typeof categoryVersion === 'string'
    && /^[A-Za-z0-9._-]{1,64}$/.test(categoryVersion)) {
    out.categoryVersion = categoryVersion;
  }
  if (hasField(payload, 'selections')) {
    out.selections = snapshotRows(readField(payload, 'selections'), 2000)
      .map(cleanSelection).filter(Boolean);
  }
  if (hasField(payload, 'earlyReport')) {
    out.earlyReport = cleanEarlyReport(readField(payload, 'earlyReport'));
  }
  const rawGeneration = readField(payload, 'generation_id')
    ?? readField(payload, 'generationId')
    ?? readField(payload, 'board_generation');
  const topJoin = codePhrasing([rawGeneration, out.codeLabel,
    out.categoryVersion, out.earlyReport?.note]
    .filter(Boolean).join(' '));
  if (topJoin) {
    delete out.generation_id;
    out.codeLabel = null;
    delete out.categoryVersion;
    if (out.earlyReport) out.earlyReport.note = null;
  }
  for (const sel of out.selections ?? []) {
    if (codePhrasing([rawGeneration, sel.fixtureId, sel.id, sel.home,
      sel.away, sel.fixture,
      sel.market, sel.pick, sel.story, sel.rationale,
      ...(sel.labels ?? [])]
      .filter(Boolean).join(' '))) {
      delete out.generation_id;
      for (const f of ['home', 'away', 'fixture', 'market', 'pick',
        'story']) if (f in sel) sel[f] = null;
      sel.rationale = 'Rationale withheld: code shaped text refused.';
      sel.labels = [];
    }
  }
  if (hasField(payload, 'codes')) out.codes = cleanCodesDoc(readField(payload, 'codes'));
  if (hasField(payload, 'verdicts')) {
    out.verdicts = cleanVerdictsDoc(readField(payload, 'verdicts'));
  }
  // Featured 12 rides in the signed envelope contract at the
  // top level only, rebuilt through the same allowlist as the
  // served surface. Copies inside the codes or verdicts
  // documents are folded into that one canonical copy by the
  // shared precedence, never kept beside it, so surfaces cannot
  // disagree. Feeling Lucky stays codeless.
  const featuredRaws = [
    hasField(payload, 'featured12')
      ? readField(payload, 'featured12') : undefined,
    hasField(readField(payload, 'codes'), 'featured12')
      ? readField(readField(payload, 'codes'), 'featured12')
      : undefined,
    hasField(readField(payload, 'verdicts'), 'featured12')
      ? readField(readField(payload, 'verdicts'), 'featured12')
      : undefined,
  ];
  if (featuredRaws.some((r) => r !== undefined)) {
    out.featured12 = canonicalFeatured12(...featuredRaws);
  }
  const seen = new Set();
  const categories = [];
  const shadow = [], retired = [], unknown = [];
  let early = readField(payload, 'earlyOvernight');
  let trial = readField(payload, 'freeTrialSlip');
  // One fence for category rows and top level slip rows alike:
  // approved rows rebuilt, shadow and retired stripped and
  // reported, unknown named with code stripped.
  const fenceRows = (rows, collect) => {
    for (const row of snapshotRows(rows, 512)) {
      const def = resolveDef(row);
      if (!def) { unknown.push(row); continue; }
      if (def[2] === 'retired') { retired.push(row); continue; }
      const cleanRow = cleanServedRow(row,
        { category: def[0], name: def[1] });
      if (def[2] === 'early') early = early ?? cleanRow;
      if (def[2] === 'free-trial') trial = trial ?? cleanRow;
      collect(cleanRow);
    }
  };
  fenceRows(readField(payload, 'categories'), (cleanRow) => {
    if (seen.has(cleanRow.category)) return;
    seen.add(cleanRow.category);
    categories.push(cleanRow);
  });
  out.categories = fenceAliases(categories);
  if (hasField(payload, 'slips')) {
    const slips = [];
    const slipSeen = new Set();
    fenceRows(readField(payload, 'slips'), (cleanRow) => {
      if (slipSeen.has(cleanRow.category)) return;
      slipSeen.add(cleanRow.category);
      slips.push(cleanRow);
    });
    out.slips = fenceAliases(slips);
  }
  // A preexisting early or trial row gets the same allowlist
  // rebuild as a category row, so a hostile code or alias
  // field cannot ride in beside them.
  if (early && rowFeelingClaim(early)) early = null;
  if (trial && rowFeelingClaim(trial)) trial = null;
  out.earlyOvernight = early && typeof early === 'object'
    ? cleanServedRow(early, { category: 'overnight', name: 'Overnight' })
    : null;
  if (trial && typeof trial === 'object') {
    out.freeTrialSlip = cleanServedRow(trial,
      { category: 'three_odds', name: '3 odds' });
  }
  if (hasField(payload, 'feelingLucky')) {
    out.feelingLucky = cleanFeelingLucky(readField(payload, 'feelingLucky'));
  }
  if (out.status === 'withheld') {
    const strip = (row) => row ? { ...row, code: null, loadUrl: null,
      bookmaker: null, legs: 0, combinedOdds: null, status: 'empty',
      trimmer: null, linkStatus: 'no_code', aliasOf: undefined,
      label: 'Board withheld: no code is served on any tier.' } : row;
    out.categories = out.categories.map(strip);
    if (out.slips) out.slips = out.slips.map(strip);
    out.earlyOvernight = strip(out.earlyOvernight);
    if (out.freeTrialSlip) out.freeTrialSlip = strip(out.freeTrialSlip);
    if (out.codes) out.codes = { ...out.codes,
      codes: Array.isArray(out.codes.codes)
        ? out.codes.codes.map((c) => ({ ...c, code: null, legs: 0, status: 'empty' }))
        : {}, slips: (out.codes.slips ?? []).map(strip) };
    if (out.featured12) out.featured12 = emptyFeatured12('withheld');
    if (out.feelingLucky) out.feelingLucky = cleanFeelingLucky(null);
  }
  out.unknownRows = mergeUnknownRows(readField(payload, 'unknownRows'), unknown);
  out.shadowStripped = mergeStripped(
    readField(payload, 'shadowStripped'), shadow, 'shadow');
  out.retiredStripped = mergeStripped(
    readField(payload, 'retiredStripped'), retired, 'retired');
  // Option B actual code fence: free text is scrubbed only
  // when it carries a real code from this board, exact, split
  // across separators or fields, or fused inside a longer
  // token, or the exact forbidden Feeling Lucky identity.
  // Cue synonyms beside honest words survive whole. Canonical
  // code and link fields are protected and rebuilt from row
  // identity above, never copied from free text.
  const fixedText = new Set([INVALID_CODE_LABEL, 'Booked.',
    'Lottery ticket: long slip, honest hit rate is low.',
    'Empty today: no clean legs qualified. Ships empty, never padded.',
    'Named exception: no code or link on this row.',
    'Board withheld: no code is served on any tier.',
    'Rationale withheld: code shaped text refused.',
    'Feeling Lucky is sent on WhatsApp once daily. It is never served in the app or dashboard.',
    'Synthetic fixture codes. Not real booking codes, not bookable.',
    ...BOARD_51_DEFS.map((d) => d.name),
    ...FEATURED12_DEFS.map(([, n]) => n)]);
  const protectedKeys = new Set(['category', 'status', 'code', 'loadUrl',
    'linkStatus', 'bookmaker', 'layer', 'date', 'key', 'eventId',
    'aliasOf', 'alias_of', 'aliasTarget', 'alias_target',
    'bookingCodes', 'booking_codes', 'reload_code',
    'categoryVersion', 'version', 'generation_id']);
  const entries = [];
  const collect = (value, key = '', path = []) => {
    if (typeof value === 'string') {
      if ((!protectedKeys.has(key)
          || ['eventId', 'generation_id', 'generationId',
            'categoryVersion', 'version', 'key', 'layer'].includes(key)
          || !protectedShapeOk(key, value)
          || (['unknownRows', 'shadowStripped', 'retiredStripped']
            .includes(path[0]) && ['category', 'name'].includes(key)))
        && !fixedText.has(value)
        && !(path[0] === 'codes' && path[1] === 'codes')) {
        entries.push({ path, value });
      }
      return;
    }
    if (Array.isArray(value)) {
      value.forEach((v, i) => collect(v, key, [...path, i]));
      return;
    }
    if (value && typeof value === 'object') {
      Object.entries(value)
        .forEach(([k, v]) => collect(v, k, [...path, k]));
    }
  };
  collect(out);
  const boardCodes = collectBoardCodes(payload);
  collectBoardCodes(out, 0, boardCodes);
  const squash = (v) => v.toUpperCase().replace(/[^A-Z0-9]/g, '');
  const scrubPaths = new Set();
  for (const e of entries) {
    if ((boardCodes.has('\u0000collect-loss')
        && squashConfusable(e.value).length >= 1)
      || carriesBoardCode(e.value, boardCodes)
      || squash(e.value).includes('FEELINGLUCKY')) {
      scrubPaths.add(e.path.join('.'));
    }
  }
  // Split across fields: join squashed free text in order and
  // scrub every entry overlapping a real code occurrence.
  if (boardCodes.size) {
    let joined = '';
    const owner = [];
    entries.forEach((e, i) => {
      const key = e.path[e.path.length - 1];
      if (boardCodes.has(e.value)
        || (['name', 'display_name', 'category'].includes(key)
          && squashConfusable(e.value).length > 6)) return;
      const sq = squash(e.value);
      joined += sq;
      for (let n = 0; n < sq.length; n += 1) owner.push(i);
    });
    for (const code of boardCodes) {
      let at = joined.indexOf(code);
      while (at >= 0) {
        for (let n = at; n < at + code.length; n += 1) {
          scrubPaths.add(entries[owner[n]].path.join('.'));
        }
        at = joined.indexOf(code, at + 1);
      }
    }
  }
  for (const i of splitTargetContributors(
    entries.map((e) => boardCodes.has(e.value)
      || ['code', 'loadUrl', 'link', 'shareCode', 'layer', 'key',
        'status', 'tier', 'access', 'section']
        .includes(e.path[e.path.length - 1])
      || (['name', 'display_name', 'category']
      .includes(e.path[e.path.length - 1])
      && squashConfusable(e.value).length > 6) ? '' : e.value),
    [...boardCodes, 'FEELINGLUCKY'])) {
    scrubPaths.add(entries[i].path.join('.'));
  }
  if (scrubPaths.size) {
    const scrub = (value, key = '', path = []) => {
      if (typeof value === 'string') {
        if (['category', 'status', 'linkStatus', 'bookmaker',
          'layer', 'date', 'key', 'aliasOf', 'alias_of',
          'aliasTarget', 'alias_target'].includes(key)
          && protectedShapeOk(key, value)
          && !(['unknownRows', 'shadowStripped', 'retiredStripped']
            .includes(path[0]) && key === 'category'
            && !BOARD_51_DEFS.some((d) => d.category === value))) {
          return value;
        }
        return scrubPaths.has(path.join('.')) ? null : value;
      }
      if (Array.isArray(value)) {
        return value.map((v, i) => scrub(v, key, [...path, i]))
          .filter((v) => v !== null || typeof v === 'object');
      }
      if (value && typeof value === 'object') {
        for (const k of Object.keys(value)) {
          value[k] = scrub(value[k], k, [...path, k]);
        }
      }
      return value;
    };
    scrub(out);
  }
  return out;
}
export const BOOKMAKER_WALL = Object.freeze([
  'SportyBet', 'Bet9ja', '1xBet', 'Betway', 'BetKing', 'MSport', 'Betano', 'Premier Bet',
].map((name) => Object.freeze({ name, conversion: 'mock-adapter', liveCalls: 'gated-mock-only' })));

const lagosDate = (ms) => new Date(ms + 3600e3).toISOString().slice(0, 10);

export function boardFromCodes(codesJson, { selections = [], feelingLucky = null, earlyReport = null } = {}) {
  const date = boundDate(readField(codesJson, 'date'));
  const codes = readField(codesJson, 'codes');
  if (!date || !codes || typeof codes !== 'object') {
    throw new Error('codesJson with date and codes required');
  }
  const generation = refuseMixedGeneration([codesJson,
    readField(codesJson, 'featured12'),
    ...snapshotRows(readField(readField(codesJson, 'featured12'), 'slips'), 32),
    ...(Array.isArray(codes) ? codes : []),
    ...snapshotRows(readField(codesJson, 'slips'), 512)]);
  const slipById = new Map();
  const present = new Map();
  const unknown = [];
  let featuredRaw = readField(codesJson, 'featured12');
  const codeById = new Map();
  const entryById = new Map();
  if (Array.isArray(codes)) {
    const parsed = parseCodesList(codes);
    if (parsed.featured.length) {
      featuredRaw = {
        generation_id: readField(codesJson, 'generation_id')
          ?? readField(codesJson, 'generationId'),
        reload_records: readField(codesJson, 'reload_records'),
        slips: parsed.featured.map((entry, i) => {
        const st = normaliseRowState(readField(entry, 'status')
          ?? readField(entry, 'state'));
        const aliasRaw = readField(entry, 'aliasOf')
          ?? readField(entry, 'alias_of')
          ?? readField(entry, 'aliasTarget')
          ?? readField(entry, 'alias_target');
        return {
        key: FEATURED12_DEFS[i][0],
        row_id: 'featured12_' + FEATURED12_DEFS[i][0],
        section: 'featured12', slot: i + 1,
        source_key: FEATURED12_DEFS[i][0],
        status: { booked: 'BOOKED', short: 'SHORT_SHIPPED',
          alias: 'ALIAS', locked: 'LOCKED',
          'named-exception': 'NAMED_EXCEPTION' }[st] ?? 'EMPTY',
        code: readField(entry, 'code'),
        booking_reload_exact:
          readField(entry, 'booking_reload_exact') === true,
        booking_codes: readField(entry, 'booking_codes')
          ?? readField(entry, 'bookingCodes'),
        subentries: readField(entry, 'subentries'),
        legs: readField(entry, 'legs'),
        legsCount: boundLegs(readField(entry, 'legs')),
        alias_of: typeof aliasRaw === 'string'
          && !aliasRaw.startsWith('featured12_')
          ? 'featured12_' + aliasRaw : aliasRaw,
        aliasOf: aliasRaw,
        combinedOdds: readField(entry, 'combinedOdds')
          ?? readField(entry, 'combined_odds'),
        shortfall_reason: readField(entry, 'reason')
          ?? readField(entry, 'label'),
        reason: readField(entry, 'reason') ?? readField(entry, 'label'),
        };
      }) };
    }
    for (const entry of parsed.adopted) {
      const def = resolveDef(entry);
      present.set(def[0], def);
      entryById.set(def[0], entry);
      if (readField(entry, 'code')) codeById.set(def[0], readField(entry, 'code'));
      if (!slipById.has(def[0])) slipById.set(def[0], entry);
    }
  } else {
    const { keys: codeKeys, excess: codesExcess } =
      boundedOwnKeys(codes, 512);
    if (codesExcess) throw new Error('codesJson has too many codes entries');
    for (const key of codeKeys) {
      const code = readField(codes, key);
      const def = resolveDef({ category: key }) ?? resolveDef({ name: key });
      if (!def) { unknown.push({ category: key, name: key }); continue; }
      present.set(def[0], def);
      if (code && !codeById.has(def[0])) codeById.set(def[0], code);
    }
  }
  for (const slip of snapshotRows(readField(codesJson, 'slips'), 512)) {
    const slipDef = resolveDef(slip);
    if (slipDef && !Array.isArray(codes)) {
      const mapCode = validBookingCode(codeById.get(slipDef[0]));
      const slipCode = validBookingCode(readField(slip, 'code'));
      if (mapCode && slipCode && mapCode !== slipCode) {
        throw new Error(`codes map and slip disagree for ${slipDef[0]}`);
      }
    }
    const listEntry = slipDef ? entryById.get(slipDef[0]) : null;
    if (listEntry) {
      const listState = normaliseRowState(readField(listEntry, 'status')
        ?? readField(listEntry, 'state'));
      const slipState = normaliseRowState(readField(slip, 'status')
        ?? readField(slip, 'state'));
      const listCode = validBookingCode(readField(listEntry, 'code'));
      const slipCode = validBookingCode(readField(slip, 'code'));
      if ((slipState && listState && slipState !== listState)
          || (slipCode && listCode && slipCode !== listCode)
          || (slipCode && !listCode
            && ['lawful-empty', 'named-exception', 'empty', 'locked']
              .includes(listState))) {
        throw new Error(`codes list and slip disagree for ${slipDef[0]}`);
      }
    }
    const def = resolveDef(slip);
    if (!def) { unknown.push(slip); continue; }
    present.set(def[0], def);
    if (!slipById.has(def[0])
        || readField(slip, 'legs') !== undefined) slipById.set(def[0], slip);
  }
  const rowFor = ([category, approvedName]) => {
    const slip = slipById.get(category);
    const entry = entryById.get(category);
    const snap = snapRow(slip);
    const rawCode = validBookingCode(readField(slip, 'code'))
      ?? validBookingCode(codeById.get(category))
      ?? readField(slip, 'code') ?? codeById.get(category) ?? null;
    return cleanServedRow({
      category, name: snap.display_name ?? snap.name, code: rawCode,
      status: readField(slip, 'status') ?? readField(slip, 'state')
        ?? readField(entry, 'status') ?? readField(entry, 'state')
        ?? (rawCode ? 'booked' : 'empty'),
      aliasOf: readField(slip, 'aliasOf') ?? readField(slip, 'alias_of') ?? readField(slip, 'aliasTarget') ?? readField(slip, 'alias_target')
        ?? readField(entry, 'aliasOf') ?? readField(entry, 'alias_of') ?? readField(entry, 'aliasTarget') ?? readField(entry, 'alias_target'),
      loadUrl: readField(slip, 'loadUrl'),
      load_url: readField(slip, 'load_url'),
      recordedLinks: [...recordedLinks(slip),
        readField(readField(codesJson, 'loadUrls'), category),
        readField(readField(codesJson, 'load_urls'), category),
      ],
      linkStatus: readField(slip, 'linkStatus'),
      legs: (() => {
        const legs = readField(slip, 'legs')
          ?? readField(entry, 'legs');
        // A code from the codes map with leg detail placeholders
        // publishes by count; direct malformed detail refuses.
        return Array.isArray(legs) && legs.length >= 1
          && legs.length <= 50 && codeById.has(category)
          && !validBookingCode(readField(slip, 'code'))
          && actualLegCount({ legs }) < 1 ? legs.length : legs;
      })(),
      combinedOdds: readField(slip, 'combined_odds')
        ?? readField(slip, 'combinedOdds')
        ?? readField(entry, 'combinedOdds'),
      label: readField(slip, 'label') ?? readField(entry, 'label')
        ?? (category === 'lottery_ticket'
          ? 'Lottery ticket: long slip, honest hit rate is low.' : null),
      reason: readField(slip, 'reason') ?? readField(entry, 'reason'),
      trimmer: readField(slip, 'trimmer'),
      state: readField(slip, 'state') ?? readField(entry, 'state'),
      codeExpired: readField(slip, 'codeExpired')
        ?? readField(entry, 'codeExpired'),
      subentries: readField(slip, 'subentries')
        ?? readField(entry, 'subentries'),
    }, { category, name: approvedName });
  };
  const categories = fenceAliases(BOARD_51_DEFS.map(
    (d) => rowFor([d.category, d.name])));
  const byCat = new Map(categories.map((r) => [r.category, r]));
  const synthetic = readField(codesJson, 'synthetic') === true;
  return {
    date, generatedAt: boundTimestamp(
      readField(codesJson, 'generated_at_utc')),
    generation_id: generation,
    synthetic,
    codeLabel: synthetic
      ? 'Synthetic fixture codes. Not real booking codes, not bookable.'
      : null,
    categories,
    slips: categories,
    featured12: canonicalFeatured12(featuredRaw),
    unknownRows: mergeUnknownRows([], unknown),
    freeTrialSlip: byCat.get('three_odds'),
    earlyOvernight: present.has(EARLY_DEF[0])
      ? byCat.get('overnight') : null,
    shadowStripped: [],
    retiredStripped: mergeStripped([], [...present.values()]
      .filter((d) => d[2] === 'retired')
      .map(([category, name]) => ({ category, name })), 'retired'),
    selections: snapshotRows(selections, 2000)
      .map(cleanSelection).filter(Boolean),
    feelingLucky: cleanFeelingLucky(feelingLucky),
    earlyReport: cleanEarlyReport(earlyReport
      ?? { date, note: 'Early report: first look before the full board.' }),
  };
}

// Dashboard 51 surface: exactly the contract rows, in layer
// order, every row with one primary state a user can read.
// Booked, alias and short rows carry code and rebuilt link.
// Lawful empty, named exception, locked and unknown rows print
// their reason with no code and no link, never padded. Every
// paid tier sees all rows; Free Trial locked except the one
// revealed 3 odds slip; Overnight Odogwu only.
const SHADOW_IDS = new Set(SHADOW_DEFS.map(([id]) => id));
export function dashboard51Surface(board, { tier = 'jjc', freeTrialSlip = null } = {}) {
  const withheld = boardStatusBlocked(board);
  const knownTier = ['free-trial', 'jjc', 'obong-owo', 'odogwu'].includes(tier)
    && !withheld ? tier : 'free-trial';
  if (withheld || knownTier !== tier
      || (freeTrialSlip && rowFeelingClaim(freeTrialSlip))) {
    freeTrialSlip = null;
  }
  tier = knownTier;
  const rowsOf = (value) => snapshotRows(value, 512);
  const live = new Map();
  for (const row of [...rowsOf(readField(board, 'categories')),
    ...rowsOf(readField(board, 'slips'))]) {
    const category = readField(row, 'category');
    if (rowFeelingClaim(row)) continue;
    if (typeof category === 'string' && !live.has(category)) live.set(category, row);
  }
  const named = (value) => new Map(rowsOf(value)
    .map((row) => [readField(row, 'category'), row])
    .filter(([category]) => typeof category === 'string'));
  const unknown = named(readField(board, 'unknownRows'));
  const shadow = named(readField(board, 'shadowStripped'));
  const retired = named(readField(board, 'retiredStripped'));
  const preferBooked = (special, liveRow) => {
    if (special && rowFeelingClaim(special)) special = null;
    if (!special) return liveRow;
    if (validBookingCode(readField(special, 'code'))) return special;
    return validBookingCode(readField(liveRow, 'code')) ? liveRow : special;
  };
  const trialRow = preferBooked(
    readField(readField(board, 'freeTrialSlip'), 'category') === 'three_odds'
      ? readField(board, 'freeTrialSlip') : null, live.get('three_odds'));
  const earlyRow = preferBooked(
    readField(readField(board, 'earlyOvernight'), 'category') === 'overnight'
      ? readField(board, 'earlyOvernight') : null, live.get('overnight'));
  const rows = fenceAliases(BOARD_51_DEFS.map((def) => {
    const base = { category: def.category, name: def.name, layer: def.layer,
      code: null, bookmaker: null, loadUrl: null, linkStatus: 'no_code', legs: 0,
      combinedOdds: null, lottery: def.category === 'lottery_ticket', trimmer: null };
    if (tier === 'free-trial' && def.category !== 'three_odds') {
      return { ...base, status: 'locked',
        label: 'Locked on Free Trial. Paid plans see the board rows.' };
    }
    if (def.category === 'overnight' && tier !== 'odogwu') {
      return { ...base, status: 'locked',
        label: 'Overnight is an early Odogwu row only.' };
    }
    // Peter, 1 Jan 2027: NONSENIOR and TOP39_PRICE_ONLY book
    // with exact reload; no print-only dashboard row remains.
    if (SHADOW_IDS.has(def.category)) {
      return { ...base, status: 'shadow-stripped',
        label: 'Shadow category: stripped before signing, reported here, never counted or shown with a code.' };
    }
    if (def.category === 'singles_basket') {
      const numbered = [...live.entries()]
        .filter(([cat]) => /^singles_basket_\d+$/.test(cat))
        .sort(([a], [b]) => Number(a.split('_').pop()) - Number(b.split('_').pop()))
        .map(([, row]) => row);
      const sourceRow = live.get('singles_basket');
      const rawSubs = snapshotRows(readField(sourceRow, 'subentries'), 32);
      const allRows = rawSubs.length ? rawSubs : numbered;
      const parentStatus = readField(sourceRow, 'status');
      const parentState = readField(sourceRow, 'state');
      const eligible = readField(sourceRow, 'codeExpired') !== true
        && (!sourceRow || ['booked', 'short', 'BOOKED', 'SHORT_SHIPPED'].includes(parentStatus))
        && !(sourceRow && parentTokenInvalid(sourceRow, allRows))
        && (parentState === null || parentState === undefined || parentState === 'bookable');
      const rows = eligible && allRows.length <= 10 ? allRows : [];
      const subentries = rows.map((row, i) => {
        const rawCode = readField(row, 'code');
        const state = readField(row, 'state');
        const code = readField(row, 'codeExpired') !== true
          && ['bookable', 'alias'].includes(state)
          ? validBookingCode(rawCode) : null;
        const aliasVals = ['alias_target', 'aliasTarget', 'alias_of', 'aliasOf']
          .map((f) => readField(row, f)).filter((v) => v !== null && v !== undefined);
        const aliasTarget = aliasVals.length && aliasVals.every((v) => v === aliasVals[0])
          && typeof aliasVals[0] === 'string'
          && /^(singles_basket:(0[1-9]|10)|featured12_singles_basket:0[1-8])$/.test(aliasVals[0])
          ? aliasVals[0] : null;
        const aliasInvalid = state === 'alias' ? !aliasTarget : aliasVals.length > 0;
        const rawIdx = readField(row, 'subentry_index') ?? readField(row, 'subentryIndex')
          ?? Number(String(readField(row, 'category') || '').split('_').pop());
        const idx = Number.isInteger(rawIdx) ? rawIdx : 0;
        const rawId = boundText(readField(row, 'subentry_id')
          ?? readField(row, 'subentryId'), 80);
        const catMatch = /^singles_basket_(\d+)$/.exec(
          String(readField(row, 'category') || ''));
        const numberedId = Boolean(catMatch);
        const flatBad = numberedId && (Number(catMatch[1]) !== idx
          || !['booked', 'short', 'BOOKED', 'SHORT_SHIPPED'].includes(readField(row, 'status'))
          || subGateInvalid(row));
        const legIdentity = servedLegIdentity(row)
          ?? (rawId === `singles_basket:${String(idx).padStart(2, '0')}`
            && code && !hasField(row, 'legs')
            && !hasField(row, 'leg_identity')
            && !hasField(row, 'legIdentity') ? [rawId, code] : null);
        return { subentryId: rawId
            || `singles_basket:${String(idx).padStart(2, '0')}`,
          subentryIndex: idx, legIdentity,
          invalidIdentity: Boolean(code
            && ((rawId !== `singles_basket:${String(idx).padStart(2, '0')}`
              && !(numberedId && !rawId)) || !legIdentity || flatBad
              || subGateInvalid(row) || aliasInvalid
              || (aliasTarget !== null && aliasTarget === (rawId || `singles_basket:${String(idx).padStart(2, '0')}`)))),
          state: code ? (aliasTarget ? 'alias' : 'bookable') : 'named_exception',
          code, loadUrl: sportyBetLoadUrl(code),
          linkStatus: linkStatusFor(rawCode, recordedLinks(row)),
          aliasTarget: code ? aliasTarget : null,
          reason: code ? null : readField(row, 'codeExpired') === true
            ? 'This code has expired. Refresh to get current odds.'
            : boundLabel(readField(row, 'reason'), 'No code. Empty today, never padded.') };
      });
      const cleanSubs = dedupeSubentries(subentries);
      const anyCode = cleanSubs.some((x) => x.code);
      const parentExpired = readField(sourceRow, 'codeExpired') === true;
      return { ...base, status: anyCode ? 'booked' : 'empty',
        code: null, loadUrl: null, subentries: cleanSubs,
        ...(parentExpired ? { codeExpired: true } : {}),
        legs: cleanSubs.filter((x) => x.code).length,
        label: anyCode ? 'Booked.' : parentExpired
          ? 'This code has expired. Refresh to get current odds.'
          : allRows.length > 10
            ? 'Singles Basket cap 10 exceeded. No subentry code is served.'
            : 'Empty today: no clean legs qualified. Ships empty, never padded.' };
    }
    let source = def.category === 'three_odds'
      ? (tier === 'free-trial' ? freeTrialSlip : trialRow)
      : def.category === 'overnight' ? earlyRow : live.get(def.category);
    if (tier === 'free-trial' && def.category === 'three_odds'
      && source && (readField(source, 'category') !== 'three_odds'
        || ['alias', 'locked', 'lawful-empty', 'named-exception', 'empty']
          .includes(normaliseRowState(readField(source, 'status')
            ?? readField(source, 'state'))))) source = null;
    if (source && typeof source === 'object') {
      const code = readField(source, 'code');
      // Lane 4859: surface legs route through the same guarded
      // capped helper as every other served row.
      const legs = actualLegCount(source);
      const legsOk = legs >= 1 || !legsClaimedEmpty(source)
        || ['booked', 'short', 'alias'].includes(
          normaliseRowState(readField(source, 'status')));
      if (readField(source, 'codeExpired') === true) {
        return { ...base, status: 'empty', codeExpired: true,
          label: 'This code has expired. Refresh to get current odds.' };
      }
      const claimedState = [readField(source, 'status'),
        readField(source, 'state')].map(normaliseRowState)
        .find((x) => ['locked', 'lawful-empty', 'named-exception',
          'empty', 'alias'].includes(x))
        ?? normaliseRowState(readField(source, 'status'));
      if (legsOk && validBookingCode(code)
        && !['locked', 'lawful-empty', 'named-exception', 'empty']
          .includes(claimedState)) {
        const loadUrl = sportyBetLoadUrl(code);
        const odds = readField(source, 'combinedOdds')
          ?? readField(source, 'combined_odds');
        const claimed = (readField(source, 'aliasOf') ?? readField(source, 'alias_of')
          ?? readField(source, 'aliasTarget') ?? readField(source, 'alias_target')) ? 'alias' : claimedState;
        const surfaceTrimmer = cleanTrimmer(readField(source, 'trimmer'));
        const surfaceLabel = boundLabel(readField(source, 'label'),
          def.category === 'lottery_ticket'
            ? 'Lottery ticket: long slip, honest hit rate is low.' : 'Booked.');
        const surfaceText = [
          ['Booked.', 'Lottery ticket: long slip, honest hit rate is low.']
            .includes(surfaceLabel) ? null : surfaceLabel,
          surfaceTrimmer?.note, surfaceTrimmer?.warning,
          ...(surfaceTrimmer?.weakestLegs ?? []).flatMap((l) =>
            [l.game, l.market, l.selection])].filter(Boolean).join(' ');
        const surfaceJoin = codePhrasing(surfaceText)
          || carriesBoardCode(surfaceText, collectBoardCodes(board));
        return { ...base,
          status: ['alias', 'short'].includes(claimed) ? claimed : 'booked',
          ...(claimed === 'alias'
            ? { aliasOf: cleanAliasTarget(readField(source, 'aliasOf')
                ?? readField(source, 'alias_of')
                ?? readField(source, 'aliasTarget')
                ?? readField(source, 'alias_target')) } : {}),
          code,
          bookmaker: loadUrl ? 'SportyBet' : null, loadUrl,
          linkStatus: linkStatusFor(code, recordedLinks(source),
            readField(source, 'linkStatus')), legs,
          combinedOdds: boundOdds(odds),
          trimmer: surfaceJoin ? null : surfaceTrimmer,
          label: surfaceJoin ? 'Booked.' : surfaceLabel };
      }
      const status = readField(source, 'status');
      return { ...base,
        linkStatus: linkStatusFor(code, recordedLinks(source),
          readField(source, 'linkStatus')),
        status: code ? 'empty'
          : (['lawful-empty', 'named-exception', 'locked', 'empty']
            .includes(normaliseRowState(status))
            ? normaliseRowState(status) : 'empty'),
        label: code ? INVALID_CODE_LABEL
          : readField(source, 'label') === INVALID_CODE_LABEL
            ? INVALID_CODE_LABEL
          : boundLabel(readField(source, 'label')
            ?? readField(source, 'shortfall'),
            'Empty today: no clean legs qualified. Ships empty, never padded.') };
    }
    if (unknown.has(def.category)) {
      return { ...base, status: 'lawful-empty',
        label: boundLabel(readField(unknown.get(def.category), 'label'),
          'Empty today: no clean legs qualified. Ships empty, never padded.') };
    }
    if (shadow.has(def.category) || retired.has(def.category)) {
      const kind = shadow.has(def.category) ? 'shadow' : 'retired';
      return { ...base, status: `${kind}-stripped`,
        label: boundLabel(readField((shadow.get(def.category)
          ?? retired.get(def.category)), 'label'),
          'Stripped and reported here. Never counted, never shown with a code.') };
    }
    return { ...base, status: 'lawful-empty',
      label: 'Empty today: no clean legs qualified. Ships empty, never padded.' };
  }));
  return scrubServedPayload(rows,
    collectBoardCodes(freeTrialSlip, 0, collectBoardCodes(board)));
}

// One ordered 63 row view: Featured 12 first, then adopted 51,
// bound to the same board. Paid tiers see all 63 codes except
// Overnight, which stays Odogwu only. Free Trial sees only the
// revealed 3 odds slip; every other row is locked codeless.
export function dashboard63Surface(board,
  { tier = 'jjc', freeTrialSlip = null } = {}) {
  const known = ['free-trial', 'jjc', 'obong-owo', 'odogwu'].includes(tier)
    && !boardStatusBlocked(board);
  const featured = !known || tier === 'free-trial'
    ? emptyFeatured12('free_trial_summary')
    : cleanFeatured12(readField(board, 'featured12'));
  if (!known) { tier = 'free-trial'; freeTrialSlip = null; }
  const featuredRows = featured.slips.map((slip, i) => ({
    section: 'featured12', slot: i + 1, category: slip.key,
    name: slip.name, layer: 'featured12',
    status: slip.key === 'feeling_lucky_whatsapp'
      ? 'named-exception'
      : tier === 'free-trial' ? 'locked'
        : slip.status === 'BOOKED' ? 'booked'
          : slip.status === 'SHORT_SHIPPED' ? 'short'
            : slip.status === 'ALIAS' ? 'alias'
              : slip.status === 'LOCKED' ? 'locked'
                 : ['UNAVAILABLE','NAMED_EXCEPTION'].includes(slip.status) ? 'named-exception'
                  : 'lawful-empty',
    ...(slip.status === 'ALIAS' && tier !== 'free-trial'
      ? { aliasOf: String(slip.aliasOf).replace(/^featured12_/, '') } : {}),
    code: tier === 'free-trial' ? null : slip.code,
    bookmaker: tier === 'free-trial' ? null
      : slip.code ? 'SportyBet' : null,
    loadUrl: tier === 'free-trial' ? null : slip.loadUrl,
    linkStatus: tier === 'free-trial' ? 'no_code' : slip.linkStatus ?? 'no_code',
    legs: tier === 'free-trial' ? 0 : slip.legsCount,
    combinedOdds: tier === 'free-trial' ? null : slip.combinedOdds,
    label: slip.shortfallReason
      ?? (slip.code ? 'Booked.' : 'Empty today: ships empty, never padded.'),
    lottery: slip.key === 'lottery_ticket', trimmer: null,
    ...(slip.key === 'singles_basket' && tier !== 'free-trial'
      ? { subentries: slip.subentries || [] } : {}),
  }));
  const adopted = dashboard51Surface(board, { tier, freeTrialSlip })
    .map((row) => {
      if (row.category !== 'singles_basket' || tier === 'free-trial') {
        return { section: 'adopted51', ...row };
      }
      const liveSub = (row.subentries || []).find((x) => x.code);
      return { section: 'adopted51', ...row,
        code: liveSub ? liveSub.code : null,
        bookmaker: liveSub ? 'SportyBet' : null,
        loadUrl: liveSub ? sportyBetLoadUrl(liveSub.code) : null };
    });
  return scrubServedPayload([...featuredRows, ...adopted],
    collectBoardCodes(freeTrialSlip, 0, collectBoardCodes(board)));
}

export const fingerprint = (payload) =>
  createHash('sha256').update(canonicalJson(payload)).digest('hex');

const isText = (v) => typeof v === 'string' && v.trim().length > 0;
// Strict time parse: garbage must reject, never pass as NaN comparisons.
const parseTime = (v, field) => {
  const ms = typeof v === 'string' ? Date.parse(v) : NaN;
  if (Number.isNaN(ms)) throw new Error(`${field} is not a valid time`);
  return ms;
};
function checkRow(c) {
  const status = normaliseRowState(c.status);
  if (!status) throw new Error(`category ${c.name} has unknown status ${c.status}`);
  if (['booked', 'short'].includes(status)) {
    const basketLive = c.category === 'singles_basket'
      && (c.subentries || []).some((x) => validBookingCode(x.code));
    if (!validBookingCode(c.code) && !basketLive) {
      throw new Error(`booked category ${c.name} has empty code`);
    }
    if (!Number.isInteger(c.legs) || c.legs < 0) {
      throw new Error(`booked category ${c.name} has no legs`);
    }
  } else if (status === 'alias') {
    if (!validBookingCode(c.code) || !c.aliasOf) {
      throw new Error(`alias category ${c.name} needs code and aliasOf`);
    }
  } else if (c.code !== null && c.code !== undefined || c.legs !== 0) {
    throw new Error(`empty category ${c.name} must carry code null and legs 0`);
  }
}
function validatePayload(p) {
  if (!p || !/^\d{4}-\d{2}-\d{2}$/.test(p.date ?? '')
      || Number.isNaN(Date.parse(p.date))
      || new Date(p.date).toISOString().slice(0, 10) !== p.date) {
    throw new Error('bundle payload needs a real YYYY-MM-DD date');
  }
  if (!Array.isArray(p.categories)) throw new Error('bundle payload needs categories');
  if (!Array.isArray(p.selections)) throw new Error('bundle payload needs selections array');
  for (const s of p.selections) {
    if (!isText(s?.rationale)) throw new Error('selection missing rationale');
  }
  const ids = p.categories.map((c) => c.category);
  const adopted = BOARD_51_DEFS.map((c) => c.category);
  const legacy = CATEGORY_DEFS.map((c) => c.category);
  const exact = (expected) => ids.length === expected.length
    && expected.every((id, i) => ids[i] === id);
  const legacySet = ids.length === legacy.length
    && legacy.every((id) => ids.filter((x) => x === id).length === 1);
  if (!exact(adopted) && !legacySet && ids.length !== 63) {
    throw new Error('bundle payload must carry the adopted 51 categories in order, or the legacy 13');
  }
  if (ids.length === 63) {
    const adoptedIds = ids.slice(12);
    if (!adopted.every((id, i) => adoptedIds[i] === id)) {
      throw new Error('bundle payload 63 rows must end with adopted 51 in order');
    }
  }
  for (const c of p.categories) checkRow(c);
  const aliasRows = fenceAliases(p.categories);
  aliasRows.forEach((row, i) => {
    if (p.categories[i].status === 'alias' && row.status !== 'alias') {
      throw new Error(`alias category ${row.name} refused`);
    }
  });
  if (p.earlyOvernight) checkRow(p.earlyOvernight);
  if (p.feelingLucky?.code != null) {
    throw new Error('feeling lucky must never carry a code on the dashboard');
  }
}

export function signBundle({ payload, privateKeyPem, keyId, sequence, issuedAt, expiresAt, now }) {
  // Refuse a raw booked row with a missing or whitespace code by name
  // before sanitising can turn it into an empty row and hide the fault.
  const rawRows = [
    ...(Array.isArray(payload?.categories) ? payload.categories : []),
    ...(payload?.earlyOvernight ? [payload.earlyOvernight] : []),
  ];
  for (const c of rawRows) {
    const basketLive = c?.category === 'singles_basket'
      && (c.subentries || []).some((x) => isText(x.code));
    if (c?.status === 'booked' && !isText(c.code) && !basketLive)
      throw new Error(`booked category ${c?.name} has empty code`);
  }
  payload = sanitizeBoardPayload(payload);
  validatePayload(payload);
  if (!Number.isInteger(sequence) || sequence < 1) throw new Error('sequence must be a positive integer');
  if (!isText(keyId)) throw new Error('keyId required');
  const issuedMs = parseTime(issuedAt, 'issuedAt');
  const expiresMs = parseTime(expiresAt, 'expiresAt');
  if (expiresMs <= issuedMs) throw new Error('expiresAt must be after issuedAt');
  // Expired-at-sign is enforced when the caller supplies sign time.
  // The publish gate always does. Direct test signers with fixture
  // dates omit it, so frozen tests stay date independent.
  if (now !== undefined && expiresMs <= parseTime(now, 'now'))
    throw new Error('bundle already expired at sign time');
  const envelope = { keyId, sequence, issuedAt, expiresAt, fingerprint: fingerprint(payload), payload: structuredClone(payload) };
  envelope.signature = sign(null, Buffer.from(canonicalJson(envelope)), privateKeyPem).toString('base64');
  envelope.algorithm = 'Ed25519';
  return envelope;
}

// Q43/Q10 consumer: sequence, expiry, key overlap window, anti-replay.
// A rejected bundle never consumes its sequence.
export function createBundleConsumer({ keyring }) {
  let lastSequence = 0;
  return {
    get lastSequence() { return lastSequence; },
    consume(envelope, { now = new Date().toISOString() } = {}) {
      const nowMs = parseTime(now, 'now');
      if (!envelope?.payload || !envelope.signature) throw new Error('missing envelope/signature');
      if (envelope.algorithm !== 'Ed25519') throw new Error('unsupported signature algorithm');
      const issuedMs = parseTime(envelope.issuedAt, 'issuedAt');
      const expiresMs = parseTime(envelope.expiresAt, 'expiresAt');
      if (expiresMs <= issuedMs) throw new Error('expiresAt must be after issuedAt');
      if (issuedMs > nowMs + 5 * 60e3) throw new Error('bundle issued in the future');
      if (expiresMs <= nowMs) throw new Error('bundle expired');
      const key = keyring.find((k) => k.keyId === envelope.keyId);
      if (!key) throw new Error(`unknown key ${envelope.keyId}`);
      if (nowMs < parseTime(key.notBefore, 'key notBefore')
          || nowMs > parseTime(key.notAfter, 'key notAfter'))
        throw new Error(`key ${key.keyId} outside its validity window`);
      if (!Number.isInteger(envelope.sequence) || envelope.sequence <= lastSequence)
        throw new Error(`replay or out-of-order sequence ${envelope.sequence}`);
      if (envelope.fingerprint !== fingerprint(envelope.payload)) throw new Error('fingerprint mismatch');
      const { signature, algorithm, ...signed } = envelope;
      if (!verify(null, Buffer.from(canonicalJson(signed)), key.publicKeyPem, Buffer.from(signature, 'base64')))
        throw new Error('signature verification failed');
      const payload = sanitizeBoardPayload(envelope.payload);
      validatePayload(payload);
      lastSequence = envelope.sequence;
      return { payload, fingerprint: envelope.fingerprint, sequence: envelope.sequence };
    },
  };
}

const TIERS = ['free-trial', 'jjc', 'obong-owo', 'odogwu'];

// Fence by allowlist: a selection may carry slip or code fields upstream,
// and those must never ride into a tier view nested inside the pick.
const publicSelection = (s) => cleanSelection(s);

// Q69 per-tier read model, precomputed shape. Fencing is by construction:
// fields a tier may not see are never added to its object.
export function tierReadModel(board, tier, { now = new Date().toISOString(), freeTrialSlip = null, freeTrialRevealState = null } = {}) {
  if (!TIERS.includes(tier)) throw new Error(`unknown tier ${tier}`);
  const today = lagosDate(Date.parse(now));
  const boardDate = boundDate(readField(board, 'date'));
  const synthetic = readField(board, 'synthetic') === true;
  const fresh = boardDate === today;
  const base = {
    tier, date: boardDate,
    synthetic,
    codeLabel: synthetic
      ? 'Synthetic fixture codes. Not real booking codes, not bookable.'
      : null,
    freshness: fresh
      ? { state: 'fresh', label: `Board for ${boardDate} (WAT).` }
      : { state: 'stale', label: `Stale: last verified board is ${boardDate}, not today. Showing it labelled, never as today.` },
  };
  if (tier === 'free-trial') {
    // Peter's correction of 20 Dec 2026: the only Free Trial value
    // is the 3 odds slip code, shown one time only through the
    // account reveal. Without an explicitly revealed slip, this
    // read model serves no code and no pick.
    const trialSnap = freeTrialSlip && typeof freeTrialSlip === 'object'
      ? { category: readField(freeTrialSlip, 'category'),
        status: readField(freeTrialSlip, 'status') ?? readField(freeTrialSlip, 'state'),
        code: readField(freeTrialSlip, 'code'),
        legs: readField(freeTrialSlip, 'legs'),
        name: readField(freeTrialSlip, 'name'),
        label: readField(freeTrialSlip, 'label'),
        trimmer: readField(freeTrialSlip, 'trimmer'),
        state: readField(freeTrialSlip, 'state'),
        aliasOf: readField(freeTrialSlip, 'aliasOf') ?? readField(freeTrialSlip, 'alias_of')
          ?? readField(freeTrialSlip, 'aliasTarget') ?? readField(freeTrialSlip, 'alias_target'),
        linkStatus: readField(freeTrialSlip, 'linkStatus'),
        codeExpired: readField(freeTrialSlip, 'codeExpired'),
        recordedLinks: recordedLinks(freeTrialSlip) } : null;
    const revealed = !boardStatusBlocked(board)
      && !rowFeelingClaim(freeTrialSlip)
      && !trialSnap?.aliasOf
      && ![trialSnap?.status, trialSnap?.state].map(normaliseRowState)
        .some((x) => ['alias', 'locked', 'lawful-empty',
          'named-exception', 'empty'].includes(x))
      && trialSnap?.category === 'three_odds'
      && !legsClaimedEmpty(freeTrialSlip)
      && trialSnap.codeExpired !== true
      && validBookingCode(trialSnap.code) ? trialSnap : null;
    return scrubServedPayload({ ...base, pick: null,
      pickLabel: revealed
        ? 'Free Trial is simple: sign up, and the next day 3 odds code is sent to your dashboard one time only if you have never received it. It stays visible for 24 hours, then disappears.'
        : freeTrialRevealState === 'already-revealed'
          ? 'Your one Free Trial code has already been shown. It is not shown again.'
          : 'No 3 odds slip code qualified today. The one time reveal is not used, and nothing is padded.',
      freeTrialRevealState: revealed ? 'revealed' : freeTrialRevealState || 'empty-today',
      featured12: emptyFeatured12('free_trial_summary'),
      board51: dashboard51Surface(board,
        { tier: 'free-trial', freeTrialSlip: revealed }),
      board63: dashboard63Surface(board,
        { tier: 'free-trial', freeTrialSlip: revealed }),
      slips: revealed ? [{ category: 'three_odds',
        name: safeDisplayName(revealed.name, '3 odds'),
        code: validBookingCode(revealed.code), bookmaker: 'SportyBet',
        loadUrl: sportyBetLoadUrl(revealed.code),
        linkStatus: linkStatusFor(revealed.code, recordedLinks(revealed),
          readField(revealed, 'linkStatus')),
        legs: boundLegs(revealed.legs),
        synthetic: synthetic,
        label: 'Free Trial is simple: sign up, and the next day 3 odds code is sent to your dashboard one time only if you have never received it. It stays visible for 24 hours, then disappears.' }] : [] },
    collectBoardCodes(freeTrialSlip, 0, collectBoardCodes(board)));
  }
  const clean = sanitizeBoardPayload(board);
  const paidCategories = fenceAliases(clean.categories.filter(
    (c) => tier === 'odogwu' || c.category !== 'overnight'));
  const overnight = tier === 'odogwu' ? clean.earlyOvernight : null;
  const threeOdds = clean.freeTrialSlip?.category === 'three_odds'
    && validBookingCode(clean.freeTrialSlip?.code) ? clean.freeTrialSlip : null;
  const basketRows = (clean.slips || [])
    .filter((c) => c.category === 'singles_basket');
  const slipByCat = new Map();
  for (const row of [...paidCategories, ...basketRows,
    ...(threeOdds ? [threeOdds] : []),
    ...(overnight ? [overnight] : [])]) {
    if (!slipByCat.has(row.category)) slipByCat.set(row.category, row);
  }
  const slipRows = [...slipByCat.values()];
  const rm = { ...base, categories: structuredClone(paidCategories),
    featured12: clean.featured12 ?? cleanFeatured12(null),
    board51: dashboard51Surface(clean, { tier }),
    board63: dashboard63Surface(clean, { tier }),
    slips: slipRows.filter((c) => validBookingCode(c.code)
      || (c.subentries || []).some((x) => x.code)).map((c) => ({
      category: c.category, status: c.status,
      ...(c.status === 'alias' ? { aliasOf: c.aliasOf } : {}),
      name: safeDisplayName(c.name,
        BOARD_51_DEFS.find((d) => d.category === c.category)?.name ?? c.category),
      code: validBookingCode(c.code), bookmaker: 'SportyBet',
      loadUrl: sportyBetLoadUrl(c.code),
      linkStatus: linkStatusFor(c.code, recordedLinks(c),
        readField(c, 'linkStatus')),
      legs: boundLegs(c.legs), status: c.status || (c.code ? 'booked' : 'empty'),
      subentries: c.subentries || [],
      lottery: c.category === 'lottery_ticket',
      synthetic: synthetic,
      label: synthetic
        ? `${boundLabel(c.label, 'Booked.')} Synthetic fixture code, not bookable.`
        : boundLabel(c.label, 'Booked.'),
    })),
    selections: boardStatusBlocked(board) ? []
      : snapshotRows(readField(board, 'selections'), 2000)
        .map(publicSelection).filter(Boolean)
        .map((sel) => ({ ...sel,
          rationale: scrubbedText(sel.rationale) ?? '' })),
    bookmakerWall: structuredClone(BOOKMAKER_WALL) };
  if (tier === 'jjc') return scrubServedPayload(rm,
    collectBoardCodes(freeTrialSlip, 0, collectBoardCodes(board)));
  rm.feelingLucky = cleanFeelingLucky(readField(board, 'feelingLucky'))
    ?? cleanFeelingLucky({ code: null });
  const specialistIds = CATEGORY_DEFS.filter((c) => SPECIALIST_CATEGORIES.includes(c.name)).map((c) => c.category);
  rm.specialist = { categories: structuredClone(
    specialistIds.map((id) => paidCategories.find((c) => c.category === id)).filter(Boolean)) };
  if (tier === 'odogwu') {
    rm.earlyReport = cleanEarlyReport(readField(board, 'earlyReport'));
    rm.earlyOvernight = structuredClone(overnight);
  }
  return scrubServedPayload(rm,
    collectBoardCodes(freeTrialSlip, 0, collectBoardCodes(board)));
}

export function dashboardView(board, tier, { now, history = [], freeTrialSlip = null, freeTrialRevealState = null } = {}) {
  const rm = tierReadModel(board, tier, { now, freeTrialSlip, freeTrialRevealState });
  return {
    today: { date: rm.date, freshness: rm.freshness, pick: rm.pick ?? null, categories: rm.categories ?? [] },
    featured12: rm.featured12,
    board51: rm.board51 ?? [],
    board63: rm.board63 ?? [],
    slips: rm.slips,
    feelingLucky: rm.feelingLucky ?? null,
    history: history.map((h) => ({ ...h, hitRate: h.settled ? h.hits / h.settled : null })),
  };
}

// Product read-model surfaces for engine honesty data. Input is data the
// engine already produced; absent data stays labelled, never filled in.
export function surfaces(input = {}) {
  const xg = input.xg ?? { covered: 0, total: 0 };
  const cal = input.calibration ?? { scoredDays: 0, bins: [] };
  const corners = input.corners ?? { scoredDays: 0, requiredDays: 30 };
  const gr = input.goalsRich ?? { harm: null, settled: 0 };
  const ledger = input.ledger ?? [];
  const scored = ledger.filter((l) => l.scored != null).length;
  return {
    xg: { ...xg, label: xg.covered === 0
      ? `xG coverage 0 of ${xg.total}: Not publicly available for these fixtures. No xG slip ships on absent data.`
      : `xG coverage ${xg.covered} of ${xg.total} fixtures.` },
    calibration: { scoredDays: cal.scoredDays,
      label: cal.scoredDays < 30 ? `Calibration is interim: ${cal.scoredDays} scored days, band map in use until 30.` : 'Calibration fitted on scored days.',
      bins: cal.bins.map((b) => ({ ...b, hitRate: b.settled ? b.hits / b.settled : null })) },
    corners: { ...corners, shadow: false, flag: 'ON',
      label: `Corners 10 is a specialist category on the board. APWin stays shadow, gated on scored days (${corners.scoredDays} of ${corners.requiredDays}).` },
    goalsRich: { ...gr, label: gr.harm == null || gr.settled < 30
      ? `Goals-rich harm: INSUFFICIENT (${gr.settled}/30 settled). No claim made.` : `Goals-rich harm ${gr.harm} over ${gr.settled} settled.` },
    models: (input.models ?? []).map((m) => ({ ...m, label: 'Shadow row: measured, not shipped.' })),
    hypotheses: (input.hypotheses ?? []).map((h) => ({ ...h, verifier: false, label: 'Hypothesis registry: keeps revalidated, never the verifier.' })),
    ledger: { entries: ledger, scoredShare: ledger.length ? scored / ledger.length : null,
      label: 'Signed ledger: fingerprint published before kickoff, scored against it after results.' },
    review: { items: input.review ?? [], open: (input.review ?? []).filter((r) => r.status !== 'implemented').length,
      label: 'Board review loop: recommendations tracked to implemented or open.' },
    karpathy: { ...(input.karpathy ?? {}), verifier: false,
      label: 'Karpathy Loop: nightly hypothesis keeps, never verifier role.' },
    scoredPerformance: { settled: ledger.reduce((a, l) => a + (l.scored ?? 0), 0),
      hits: ledger.reduce((a, l) => a + (l.hits ?? 0), 0),
      label: 'Scored performance: public aggregates from the signed ledger only.' },
  };
}

export function challengeView(store, { at = new Date().toISOString() } = {}) {
  return {
    categories: CHALLENGE_CATEGORIES.map((c) => ({ ...c, prizeMultiplier: PRIZE_MULTIPLIERS[c.id] })),
    leaderboard: store.leaderboard({ period: 'day', at }),
    prize: { label: 'Prize budget and final rules gated: no prize is promised until rules and budget are signed.', amounts: null },
    rules: 'One entry per category per day. Every leg kicks off at least 30 minutes after submit. No invented winners.',
  };
}

export function codeHubView(hub, opts = {}) {
  return { entries: hub.list(opts), note: 'Bookmaker is compulsory. Today only (Africa/Lagos), newest first. Report any wrong code.' };
}

export function rewardsView(ledger, userId, { at = Date.now() } = {}) {
  const account = ledger.getAccount(userId, at);
  return { ...account, catalogue: ledger.catalogue(),
    expiryNote: 'Points expire on the ledger schedule; available balance already excludes aged-out points. Earn is participation only.' };
}

// Q34 audit + Q63 sandbox: wraps the local conversion service, records the
// attempt, and keeps live calls behind a kill switch that defaults off.
export function createConversionAudit({ service, liveCallsEnabled = false }) {
  const records = [];
  const carriesCredentials = (value) => {
    if (!value || typeof value !== 'object') return false;
    return Object.entries(value).some(([key, nested]) =>
      /credential|password|session|secret|token/i.test(key) || carriesCredentials(nested));
  };
  return {
    // Callers get copies: the stored audit trail cannot be edited or
    // deleted through a returned reference.
    get records() { return structuredClone(records); },
    async convert(request) {
      if (carriesCredentials(request))
        throw new Error('conversion requests must never carry credentials');
      const started = Date.now();
      let out;
      try {
        out = await service.convert(request);
      } catch (error) {
        records.push({
          source: request?.sourceBookmaker ?? null, target: request?.targetBookmaker ?? null,
          status: 'error', legs: [], oddsMove: null, oddsMoveNote: 'Not measured in mock sandbox.',
          durationMs: Date.now() - started, quotaCharged: null,
          liveCalls: liveCallsEnabled ? 'enabled' : 'gated-mock-only',
          attestation: 'No credential custody: logged-out only, no external MCP in subscriber path.',
        });
        throw error;
      }
      const audit = {
        source: request.sourceBookmaker, target: request.targetBookmaker, status: 'ok',
        legs: out.legs.map((l) => ({ fixtureId: l.fixtureId, ok: l.ok, flags: structuredClone(l.flags) })),
        oddsMove: null, oddsMoveNote: 'Not measured in mock sandbox.',
        durationMs: Date.now() - started, quotaCharged: out.quotaCharged,
        liveCalls: liveCallsEnabled ? 'enabled' : 'gated-mock-only',
        attestation: 'No credential custody: logged-out only, no external MCP in subscriber path.',
      };
      records.push(structuredClone(audit));
      return { ...out, audit };
    },
  };
}

// Q67 webhook contract + Q96 parity and failure behaviour. Same tier read
// model as the app, so Telegram can never show more than the tier allows.
export function telegramParity({ board, secretToken, killSwitch = { enabled: false } }) {
  const seen = new Set();
  return {
    webhook({ headers = {}, update, tier = 'free-trial', now } = {}) {
      if (killSwitch.enabled) return { status: 503, reply: null, reason: 'kill_switch' };
      const given = headers['x-telegram-bot-api-secret-token'] ?? '';
      const a = Buffer.from(String(given)), b = Buffer.from(String(secretToken ?? ''));
      if (!secretToken || a.length !== b.length || !timingSafeEqual(a, b)) return { status: 401, reply: null };
      if (seen.has(update?.update_id)) return { status: 200, deduped: true, reply: null };
      seen.add(update?.update_id);
      const text = String(update?.message?.text ?? '').trim();
      const rm = tierReadModel(board, tier, { now });
      const stalePrefix = rm.freshness.state === 'stale' ? `${rm.freshness.label}\n` : '';
      let reply;
      if (text.startsWith('/slips')) reply = stalePrefix + (rm.slips.length
        ? rm.slips.map((s) => `${s.name}: ${s.code} (${s.legs} legs)`).join('\n')
          + (rm.synthetic ? `\n${rm.codeLabel}` : '')
        : 'No slip codes on your tier today. Clean categories ship empty, never padded.');
      else if (text.startsWith('/today')) reply = `${rm.freshness.label} ${rm.pick ? `Pick: ${rm.pick.pick}.` : `${rm.slips.length} booked slip(s).`}`;
      else if (text.startsWith('/lucky')) reply = stalePrefix + (rm.feelingLucky?.label
        ? rm.feelingLucky.label + (rm.synthetic && rm.feelingLucky.code ? `\n${rm.codeLabel}` : '')
        : 'Feeling Lucky is not on your tier.');
      else reply = 'Commands: /today, /slips, /lucky. 18+ only. Analysis is not a promise of winnings.';
      return { status: 200, deduped: false, reply, confirmCard: text.startsWith('/convert') ? 'Quota is charged on any attempt, including failed or partial. Confirm before converting.' : null };
    },
    onSendFailure({ errorCode } = {}) {
      if (errorCode === 403) return { unreachable: true, fallback: 'email', retry: false };
      return { unreachable: false, fallback: null, retry: true };
    },
  };
}

// WhatsApp auto-reply: shape only, gated. No send path exists here.
export function whatsappAutoReply({ text = '' } = {}) {
  return { status: 'shape-only-gated', channel: 'whatsapp',
    reply: 'GOAT AI on WhatsApp is not live yet. Daily board delivery continues as scheduled. 18+ only.',
    echo: String(text).slice(0, 80) };
}
