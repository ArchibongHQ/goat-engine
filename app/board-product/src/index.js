// Board product wiring: local read models only. No engine delivery files,
// no live bookmaker calls, no invented winners or proof. Fixture codes are
// synthetic and labelled; real booking codes are never committed.
// Board input shape mirrors codes.json. Live coded rows are the approved
// 13 strategy categories below plus 3 odds and Overnight, with the
// Lottery ticket labelled. The dashboard 51 surface names every contract
// row in layer order; rows that are not live coded rows print their
// reason with no code and no link. Shadow categories are stripped and
// reported, never carried with a code. Overnight is an early Odogwu row
// only. Retired names never surface with a code.
import { createHash, sign, verify, timingSafeEqual } from 'node:crypto';
import { canonicalJson } from '../../bundle-bridge/src/schema.js';
import { CATEGORIES as CHALLENGE_CATEGORIES, PRIZE_MULTIPLIERS } from '../../backend/challenge/index.js';

export const CATEGORY_DEFS = Object.freeze([
  ['steady_2', 'Steady 2'], ['steady_5', 'Steady 5'], ['bold_10', 'Bold 10'],
  ['bold_20', 'Bold 20'], ['long_50', 'Long 50'], ['long_100', 'Long 100+'],
  ['goal_rush', 'Goal Rush'], ['corners_10', 'Corners 10'], ['halves_10', 'Halves 10'],
  ['value_picks', 'Value Picks'], ['banker_treble', 'Banker Treble'],
  ['clean_sheet', 'Clean Sheet'], ['lottery_ticket', 'Lottery ticket'],
].map(([category, name]) => Object.freeze({ category, name })));
export const CATEGORIES_13 = Object.freeze(CATEGORY_DEFS.map((c) => c.name));

// Lane 4674 dashboard 51 contract: the expected daily inventory in
// layer order, Oracle native 25, GOAT core 13, GOAT optional 8,
// Best 40 five. This contract names every expected row so the
// sanitiser can name a row it cannot serve yet instead of dropping
// it silently. Live rows stay the approved 13 plus 3 odds and
// Overnight until Peter layer and tier table lands; naming a row
// here never serves it with a code.
export const BOARD_51_VERSION = 'dashboard-51-v2';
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
  ['Goal Rush', 'Corners 10', 'Halves 10', 'Value Picks', 'Banker Treble', 'Clean Sheet']);
export const SHADOW_CATEGORIES = Object.freeze(['xG 10', 'NONSENIOR']);
const SHADOW_DEFS = [['xg_10', 'xG 10'], ['nonsenior', 'NONSENIOR']];
const EARLY_DEF = ['overnight', 'Overnight'];
const FREE_TRIAL_DEF = ['three_odds', '3 odds'];
const RETIRED_DEFS = [
  ['hundred_odds', '100 odds'], ['thousand_odds', '1000 odds'],
  ['twenty_thousand_odds', '20,000 odds'], ['defensible_10', 'Defensible 10'],
  ['match_result_10', 'Match result 10'], ['top_5', 'Top 5'],
];
const ALL_DEFS = [
  ...CATEGORY_DEFS.map((c) => [c.category, c.name, 'user']),
  ...SHADOW_DEFS.map(([a, b]) => [a, b, 'shadow']),
  [FREE_TRIAL_DEF[0], FREE_TRIAL_DEF[1], 'free-trial'],
  [EARLY_DEF[0], EARLY_DEF[1], 'early'],
  ...RETIRED_DEFS.map(([a, b]) => [a, b, 'retired']),
];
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
  const byId = ALL_DEFS.find(([id]) => snap.category && norm(snap.category) === norm(id));
  if (byId) return byId;
  const label = snap.display_name ?? snap.name;
  return ALL_DEFS.find(([, name]) => label && norm(label) === norm(name)) ?? null;
}
// Exact case NONSENIOR is the Oracle native engine key, a
// different row from the lower case GOAT optional shadow key.
// It routes to unknown naming, where the 51 resolver gives it
// its oracle-native layer, before case blind shadow matching.
const isOracleNonsenior = (entry) => snapRow(entry).category?.trim() === 'NONSENIOR';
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
  return safeName(value) ?? fallback;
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
function boundLabel(value, fallback) {
  if (typeof value !== 'string') return fallback;
  const t = value.trim();
  if (!t || t.length > 240 || codeShaped(t) || scriptScheme(t)) return fallback;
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
    warning: (() => { const w = readField(t, 'warning'); return typeof w === 'string' && w.length <= 1000 && !/[<>]/.test(w) && !scriptScheme(w) ? w : null; })(),
  };
}
export function cleanServedRow(row, { category = null, name = null } = {}) {
  const rawCode = readField(row, 'code');
  const code = validBookingCode(rawCode);
  const loadUrl = sportyBetLoadUrl(code);
  const linkStatus = linkStatusFor(rawCode, recordedLinks(row),
    readField(row, 'linkStatus'));
  const cat = category ?? safeCategory(readField(row, 'category'));
  const boundedName = safeName(readField(row, 'display_name'))
    ?? safeName(readField(row, 'name')) ?? name ?? cat ?? 'Slip';
  const status = readField(row, 'status');
  const layer = BOARD_51_DEFS.find((d) => d.category === cat)?.layer;
  return {
    category: cat, name: boundedName, display_name: boundedName,
    code, bookmaker: loadUrl ? 'SportyBet' : null, loadUrl, linkStatus,
    legs: boundLegs(readField(row, 'legs')),
    combinedOdds: code ? boundOdds(readField(row, 'combinedOdds')
      ?? readField(row, 'combined_odds')) : null,
    status: code ? 'booked'
      : (['empty', 'short', 'alias'].includes(status) ? status : 'empty'),
    label: code ? boundLabel(readField(row, 'label'),
        cat === 'lottery_ticket'
          ? 'Lottery ticket: long slip, honest hit rate is low.' : 'Booked.')
      : (rawCode ? INVALID_CODE_LABEL
        : boundLabel(readField(row, 'label'),
          'Empty today: no clean legs qualified. Ships empty, never padded.')),
    shortfall: boundLabel(readField(row, 'shortfall'), null),
    lottery: cat === 'lottery_ticket',
    ...(layer ? { layer } : {}),
    ...(readField(row, 'synthetic') === true ? { synthetic: true } : {}),
    trimmer: code ? cleanTrimmer(readField(row, 'trimmer')) : null,
  };
}
// Feeling Lucky rebuilt one way everywhere: shape valid code
// plus exact link rebuilt from that code, label naming that
// code, or codeless with no link. A forged link, markup label,
// or script link has no field to ride in.
export function cleanFeelingLucky(row) {
  if (!row || typeof row !== 'object') return null;
  const rawCode = readField(row, 'code');
  const code = validBookingCode(rawCode);
  const loadUrl = sportyBetLoadUrl(code);
  return {
    code, bookmaker: loadUrl ? 'SportyBet' : null, loadUrl,
    linkStatus: linkStatusFor(rawCode, recordedLinks(row),
      readField(row, 'linkStatus')),
    legs: boundLegs(readField(row, 'legs')),
    combinedOdds: code ? boundOdds(readField(row, 'combinedOdds')
      ?? readField(row, 'totalOdds')) : null,
    status: code ? 'booked' : 'empty',
    label: code
      ? `Feeling Lucky: ${code}. Once daily, never invented.`
      : (rawCode ? INVALID_CODE_LABEL
        : boundLabel(readField(row, 'label'),
          'Feeling Lucky: no code issued on this board. Once daily, never invented.')),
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
    ?? (crossField ? 'Unnamed category' : derivedName)
    ?? 'Unnamed category';
  return {
    category, name, layer: def51?.layer ?? null, code: null, legs: 0,
    status: 'unknown-stripped',
    label: def51
      ? `Named in the 51 contract (${def51.layer}) but not a live dashboard row yet. Reported here, never shown with a code.`
      : 'Unknown category: not in the 51 contract. Reported here, never shown with a code.',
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
  && /^[A-Za-z0-9._:-]{1,128}$/.test(value)
  && !scriptScheme(value) ? value : null;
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
// slot 12 is Signed Final 4, and a claimed Feeling Lucky slip is
// refused, never served. An actual code or link claimed for
// slot 12 under any other identity refuses the whole board, so
// slot 12 carries a code or link only as Signed Final 4. Every
// served row carries row_id, section, slot and source_key
// together, all read from this one registry; a bare colliding
// slug claim with no section or row identity is refused, never
// guessed into the Featured section. Codes ride only when shape valid on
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
    'NAMED_EXCEPTION']);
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
const normaliseIdentityText = (value) => {
  if (typeof value !== 'string') return '';
  const text = value.trim().slice(0, 4096).toLowerCase()
    .replace(/[^a-z0-9]+/g, ' ').trim().replace(/\s+/g, ' ');
  return text.length <= 4096 ? text : text.slice(0, 4096);
};
const isFeelingLuckyClaim = (value) => [
  'feeling lucky', 'feeling lucky whatsapp',
  'featured12 feeling lucky',
  'featured12 feeling lucky whatsapp',
].some((form) => typeof value === 'string'
  && value.toLowerCase().replace(/[^a-z0-9]/g, '')
    .includes(form.replace(/ /g, '')));
const slipHasFeelingLuckyClaim = (slip) => {
  const seen = new WeakSet();
  const stack = [slip];
  let nodes = 0;
  while (stack.length) {
    const value = stack.pop();
    nodes += 1;
    if (nodes > 100000) return true;
    if (typeof value === 'string') {
      if (isFeelingLuckyClaim(value)) return true;
    } else if (Array.isArray(value)) {
      if (seen.has(value)) continue;
      seen.add(value);
      for (const item of value) stack.push(item);
    } else if (value && typeof value === 'object') {
      if (seen.has(value)) continue;
      seen.add(value);
      try {
        for (const [key, item] of Object.entries(value)) {
          stack.push(key, item);
        }
      } catch { return true; }
    }
  }
  return false;
};
const FEATURED_COLLIDING = new Set(['single_pick', 'singles_basket',
  'steady_5', 'goal_rush', 'lottery_ticket']);
const featuredIdentity = (key, slot) => ({
  row_id: 'featured12_' + key, section: 'featured12', slot,
  source_key: key });
// Structural convergence (coordinator decision 1 Jan 2027,
// reversible by Peter exact words, never Peter approval):
// free text is bounded and markup-free only. Honest club and
// league names serve; a league, fixture, market, reason or
// generation spelling never refuses a row by itself. Refusal
// binds to registry identity and to actual code or link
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
  return t && !actualCodeOrLink(t) ? boundText(t, max) : null;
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
  // Honest club and league names serve. Leg text is bounded
  // and an actual code or link token in it refuses the text,
  // and a code serves only when the reload record proves the
  // exact leg tuple (fixture, market, outcome, specifier,
  // event_id). Identity shape only here: the fixture names two
  // sides, the event identity matches its grammar. A
  // single-token fixture is not a fixture identity.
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
  let feelingClaimed = false;
  // Origin slot 12 hard refusal, adapted to the named twelfth
  // row: more than 256 claimed slips, or an actual code, link
  // or booked status claimed for slot 12 under the pending
  // identity, a featured slot 12 alias, or the slot number
  // alone with no registry identity, refuses every row. Slot
  // 12 carries a code or link only as Signed Final 4.
  const rawSlipsAll = readField(doc0, 'slips');
  const overCap = Array.isArray(rawSlipsAll)
    && rawSlipsAll.length > 256;
  const canonClaim = (v) => typeof v === 'string'
    ? foldConfusables(v).trim().replace(/([a-z0-9])([A-Z])/g, '$1_$2')
      .replace(/[^a-zA-Z0-9]+/g, '_').replace(/^_+|_+$/g, '')
      .toLowerCase().replace('slot12', 'slot_12')
      .replace(/^featured12_/, '') : '';
  const codeLinkFields = ['booking_code', 'bookingCode', 'code',
    'shareCode', 'share_code', 'booking_codes', 'bookingCodes',
    'loadUrl', 'load_url', 'loadURL', 'url', 'link', 'href',
    'booking_link', 'sportybet_link', 'sportyBetLink',
    'sportybetLink', 'share_url', 'booking_url'];
  const hasCodeLinkOrBooked = (slip) =>
    ['BOOKED', 'SHORT_SHIPPED'].includes(readField(slip, 'status'))
    || codeLinkFields.some((f) => { const v = readField(slip, f);
      return v !== undefined && v !== null && v !== ''
        && !(Array.isArray(v) && v.length === 0); });
  const identityClaimFields = ['key', 'category', 'source_key',
    'sourceKey', 'row_id', 'rowId', 'id', 'slug', 'name'];
  const forgedSlot12 = snapshotRows(rawSlipsAll, 256).some((slip) => {
    if (!slip || typeof slip !== 'object') return false;
    const keyField = readField(slip, 'key');
    if (typeof keyField === 'string'
        && FEATURED_BY_KEY.has(keyField)) return false;
    const pendingClaim = identityClaimFields.some((f) =>
      ['slot_12_pending_category', 'featured_slot_12']
        .includes(canonClaim(readField(slip, f))));
    const namesRegistry = identityClaimFields.some((f) => {
      const v = readField(slip, f);
      return typeof v === 'string' && (FEATURED_BY_KEY.has(v)
        || (v.startsWith('featured12_')
          && FEATURED_BY_KEY.has(v.slice('featured12_'.length)))
        || FEATURED12_DEFS.some(([, n]) => n === v));
    });
    const slotClaim = [12, '12'].includes(readField(slip, 'slot'))
      && !namesRegistry;
    return (pendingClaim || slotClaim) && hasCodeLinkOrBooked(slip);
  });
  if (overCap || forgedSlot12) {
    for (const [k] of FEATURED12_DEFS) {
      refused.set(k, overCap ? 'FEATURED_SLIP_CAP_REFUSED'
        : 'SLOT_TWELVE_CODE_LINK_REFUSED');
    }
  }
  for (const rawSlip of snapshotRows(readField(doc, 'slips'), 32)) {
    // Hostile shapes never reach identity or rendering: the
    // claim is replaced by its key alone, so it can serve no
    // code, link or legs. Plain claims are deep cloned, so a
    // getter or prototype cannot change identity mid-read.
    let slip;
    try {
      if (rawSlip && typeof rawSlip === 'object'
        && (hasHostileValue(rawSlip)
          || Object.keys(rawSlip).length > 100
          || (() => { const d = Object.getOwnPropertyDescriptor(
            rawSlip, 'guidance');
            return d && d.value && typeof d.value === 'object'
              && Object.keys(d.value).length > 50; })())) {
        slip = { key: readField(rawSlip, 'key')
          ?? readField(rawSlip, 'category'), note: 'TEST99' };
      } else slip = JSON.parse(JSON.stringify(rawSlip));
    } catch {
      const badKey = readField(rawSlip, 'key')
        ?? readField(rawSlip, 'category');
      if (typeof badKey === 'string' && FEATURED_BY_KEY.has(badKey)
          && !refused.has(badKey)) {
        refused.set(badKey, 'ROW_IDENTITY_MISMATCH_REFUSED');
        byKey.delete(badKey);
      }
      continue;
    }
    if (!slip || typeof slip !== 'object') continue;
    const fields = {
      row_id: readField(slip, 'row_id'),
      rowId: readField(slip, 'rowId'),
      source_key: readField(slip, 'source_key'),
      sourceKey: readField(slip, 'sourceKey'),
      key: readField(slip, 'key'),
      category: readField(slip, 'category'),
      id: readField(slip, 'id'),
      slug: readField(slip, 'slug'),
      name: readField(slip, 'name'),
      section: readField(slip, 'section'),
      slot: readField(slip, 'slot'),
      type: readField(slip, 'type'),
    };
    if (slipHasFeelingLuckyClaim(slip)) {
      feelingClaimed = true;
      continue;
    }
    // Identity is read from the one registry only. A row id,
    // source key, key, category, id, slug or exact registry
    // name may name the row; every identity field present is
    // then checked against that same registry entry below, so
    // no field carries a second identity opinion.
    let key = null;
    const rowIdClaim = typeof fields.row_id === 'string'
      ? fields.row_id : fields.rowId;
    if (typeof rowIdClaim === 'string'
        && rowIdClaim.startsWith('featured12_')) {
      key = rowIdClaim.slice('featured12_'.length);
    } else {
      key = fields.source_key ?? fields.sourceKey ?? fields.key
        ?? fields.category ?? fields.id ?? fields.slug
        ?? FEATURED12_DEFS.find(([, n]) => n === fields.name)?.[0];
    }
    if (typeof key !== 'string' || !FEATURED_BY_KEY.has(key)) {
      continue;
    }
    const def = FEATURED_BY_KEY.get(key);
    // Every identity field present must agree with the registry.
    // A mismatch, a wrong slot or a bare colliding claim refuses
    // the row by name; identity is never rewritten into place.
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
      || bookingCodesRefuse({ ...slip, key }, rowCode)
      || (fields.row_id == null && fields.rowId == null
        && fields.section !== 'featured12'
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
      // unless it is byte identical to the first claim.
      let identical = false;
      try {
        identical = JSON.stringify(byKey.get(key))
          === JSON.stringify(slip);
      } catch { identical = false; }
      if (!identical) {
        if (!refused.has(key)) {
          refused.set(key, 'DUPLICATE_ROW_ID_REFUSED');
        }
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
    if (key === 'signed_final_4' && feelingClaimed
        && !byKey.has(key)) {
      return { key, ...identity, name, status: 'NAMED_EXCEPTION',
        primary_state: 'named_exception', alias_of: null,
        code: null, loadUrl: null, legs: [], legsCount: 0,
        combinedOdds: null,
        shortfallReason: 'FEELING_LUCKY_BOARD_REFUSED' };
    }
    const slip = byKey.get(key) || {};
    const statusRaw = readField(slip, 'status');
    const claimed = FEATURED_STATUSES.has(statusRaw) ? statusRaw : 'EMPTY';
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
    const claimedCode = (claimed === 'BOOKED'
      || claimed === 'SHORT_SHIPPED') && lawfulLegs && reloadExact
      ? validBookingCode(rawCode) : null;
    const cleanedLegs = claimedCode
      ? snapshotRows(readField(slip, 'legs'), 50)
        .map(cleanFeaturedLeg).filter(Boolean) : [];
    const code = claimedCode && cleanedLegs.length ? claimedCode : null;
    // Legs and combined odds are a pick only when the slip booked
    // with a valid code. An empty, unavailable or refused-code row
    // serves no legs, so subscribers never see selections with no
    // code to load, and a refused code downgrades the status with
    // the same invalid-code label the adopted surface uses.
    const status = code ? claimed
      : claimed === 'UNAVAILABLE' || claimed === 'NAMED_EXCEPTION'
        ? claimed : 'EMPTY';
    const legs = code ? cleanedLegs : [];
    const shortfallReason = !code && rawCode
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
    const rawBookingCodes = snapshotRows(
      readField(slip, 'booking_codes')
        ?? readField(slip, 'bookingCodes'), 50);
    const bookingCodes = code
      ? rawBookingCodes.map(validBookingCode).filter(Boolean) : [];
    const rawSubentries = snapshotRows(
      readField(slip, 'subentries'), 50);
    const subentries = code && key === 'singles_basket'
      ? rawSubentries.map((entry, entryIndex) => {
          const aliasRaw = readField(entry, 'alias_of');
          return {
            subentry_id: identity.row_id + '#' + entryIndex,
            row_id: identity.row_id, index: entryIndex,
            code: validBookingCode(readField(entry, 'code')),
            alias_of: typeof aliasRaw === 'string'
              && aliasRaw.startsWith('featured12_')
              && FEATURED_BY_KEY.has(
                aliasRaw.slice('featured12_'.length))
              ? aliasRaw : null,
            booking_reload_exact:
              readField(entry, 'booking_reload_exact') === true,
            reload_code: readField(entry, 'booking_reload_exact') === true
              ? validBookingCode(readField(entry, 'reload_code')) : null,
            aliasValid: aliasRaw == null
              || (typeof aliasRaw === 'string'
                && aliasRaw.startsWith('featured12_')
                && FEATURED_BY_KEY.has(
                  aliasRaw.slice('featured12_'.length))),
          };
        })
      : [];
    // Basket codes bind to the leg set: one code per leg in
    // order, headline code first, subentries naming the same
    // codes. Anything else refuses the row by name below.
    const basketBound = primaryState !== 'named_exception' && (!code || (key === 'singles_basket'
      ? bookingCodes.length === legs.length
        && bookingCodes[0] === code
        && rawBookingCodes.length === bookingCodes.length
        && subentries.length === legs.length
        && subentries.every((entry, entryIndex) =>
          entry.code === bookingCodes[entryIndex]
          && entry.aliasValid)
      : bookingCodes.length <= 1
        && (bookingCodes.length === 0 || bookingCodes[0] === code)
        && rawSubentries.length === 0));
    return { key, ...identity,
      name, status, primary_state: primaryState, alias_of: aliasOf,
      code, basketBound, booking_reload_exact: Boolean(code),
      bookingCodes: bookingCodes.length ? bookingCodes
        : code ? [code] : [],
      subentries: subentries.map(({ aliasValid, ...entry }) => entry),
      loadUrl: sportyBetLoadUrl(code), legs,
      legsCount: legs.length,
      combinedOdds: code ? boundOdds(readField(slip, 'combined_odds')
        ?? readField(slip, 'combinedOdds')) : null,
      shortfallReason };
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
      row.subentries = row.subentries.filter(
        (entry) => entry.booking_reload_exact);
      row.bookingCodes = [row.code,
        ...row.subentries.slice(1).map((entry) => entry.code)]
        .filter(Boolean);
      if (row.subentries.length !== row.legs.length) {
        row.subentries = [];
        row.bookingCodes = [row.code];
      }
    }
  }
  const booked = slips.filter((x) => x.code).length; // rule-map: D36 effect=filter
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
    return { ...r, subentries,
      booking_reload_exact: Boolean(code && entry
        && entry.code === code && legsExact) };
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
  return cleaned.find((x) => x.slips.some((s) => s.code))
    ?? cleaned[0] ?? cleanFeatured12(null);
}
export const emptyFeatured12 = (reason) => ({
  status: 'empty', reason,
  slips: cleanFeatured12(null).slips.map((x) => ({
    ...x, code: null, loadUrl: null, legs: [], legsCount: 0,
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
  for (const f of ['home', 'away', 'fixture', 'market', 'pick', 'story']) {
    put(f, boundText(readField(selection, f), 160));
  }
  for (const f of ['odds', 'confidence', 'probability', 'ev']) {
    put(f, boundNum(readField(selection, f)));
  }
  put('rationale', boundText(readField(selection, 'rationale'), 1000) ?? '');
  put('labels', boundStrings(readField(selection, 'labels')) ?? []);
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
    return {
      eventId: boundId(readField(leg, 'eventId')
        ?? readField(leg, 'event_id') ?? readField(leg, 'fixtureId')),
      market: boundText(readField(leg, 'market')
        ?? readField(leg, 'market_name'), 120),
      specifier: Number.isFinite(specifier) ? specifier
        : boundText(specifier, 60),
      outcome: boundText(readField(leg, 'outcome')
        ?? readField(leg, 'selection'), 120),
      confidencePct: (() => {
        const value = readField(leg, 'confidencePct');
        return Number.isFinite(value) && value > 1 && value <= 100
          ? value : null;
      })(),
    };
  });
}
function cleanCodesDoc(doc) {
  if (!doc || typeof doc !== 'object' || Array.isArray(doc)) return null;
  const codes = {};
  const rawCodes = readField(doc, 'codes');
  if (rawCodes && typeof rawCodes === 'object' && !Array.isArray(rawCodes)) {
    const { keys: codeKeys, excess } = boundedOwnKeys(rawCodes, 128);
    if (excess) return null;
    for (const key of codeKeys) {
      const def = resolveDef({ category: key }) ?? resolveDef({ name: key });
      if (!def || !['user', 'free-trial', 'early'].includes(def[2])) continue;
      let value = null;
      try { value = validBookingCode(rawCodes[key]); } catch { value = null; }
      if (value && !hasField(codes, def[0])) codes[def[0]] = value;
    }
  }
  const slips = [];
  const seen = new Set();
  for (const slip of snapshotRows(readField(doc, 'slips'), 256)) {
    if (isOracleNonsenior(slip)) continue;
    const def = resolveDef(slip);
    if (!def || !['user', 'free-trial', 'early'].includes(def[2])) continue;
    if (seen.has(def[0])) continue;
    seen.add(def[0]);
    const row = cleanServedRow(slip, { category: def[0], name: def[1] });
    // Per-slip mint stamp survives the signed bundle allowlist so
    // the feed can derive codeIssuedAt from it. Bounded timestamp
    // only; absent or hostile stays absent.
    const booked = row.code
      && (!codes[def[0]] || row.code === codes[def[0]])
      ? boundTimestamp(readField(slip, 'booked_at_utc')) : null;
    if (booked) row.booked_at_utc = booked;
    const tuples = cleanLegTuples(readField(slip, 'legs'))
      ?? cleanLegTuples(readField(slip, 'leg_detail'));
    slips.push(tuples ? { ...row, legs: tuples } : row);
  }
  const out = { date: boundDate(readField(doc, 'date')), codes, slips };
  for (const f of ['generation_id', 'generationId', 'board_generation']) {
    const v = boundId(readField(doc, f));
    if (v) out[f] = v;
  }
  const generated = boundTimestamp(readField(doc, 'generated_at_utc'));
  if (generated) out.generated_at_utc = generated;
  const universe = boundIds(readField(doc, 'fixture_universe_event_ids'));
  if (universe) out.fixture_universe_event_ids = universe;
  if (readField(doc, 'synthetic') === true) out.synthetic = true;
  // Featured 12 is canonicalised once at the payload top level
  // by sanitizeBoardPayload; nested copies never ride along.
  return out;
}
function cleanVerdictsDoc(doc) {
  if (!doc || typeof doc !== 'object' || Array.isArray(doc)) return null;
  const verdicts = snapshotRows(readField(doc, 'verdicts'), 2000).map((v) => ({
    eventId: boundId(readField(v, 'eventId') ?? readField(v, 'event_id')),
    home: boundText(readField(v, 'home'), 120),
    away: boundText(readField(v, 'away'), 120),
    league: boundText(readField(v, 'league'), 120),
    kickoff_wat: boundText(readField(v, 'kickoff_wat'), 64),
    verdict: boundText(readField(v, 'verdict'), 32),
    market: boundText(readField(v, 'market'), 120),
    outcome: boundText(readField(v, 'outcome'), 120),
    odds: boundNum(readField(v, 'odds')),
    c_hat: boundNum(readField(v, 'c_hat')),
    confidence_market_shrunk_pct: boundNum(
      readField(v, 'confidence_market_shrunk_pct')),
    lb_ev: boundNum(readField(v, 'lb_ev')),
    thin_data: readField(v, 'thin_data') === true,
    gate_labels: boundStrings(readField(v, 'gate_labels')) ?? [],
    rationale: boundText(readField(v, 'rationale'), 1000),
    no_bet_reason: boundText(readField(v, 'no_bet_reason'), 1000),
    story_runner_up: boundText(readField(v, 'story_runner_up'), 1000),
  }));
  const out = { date: boundDate(readField(doc, 'date')), verdicts };
  for (const f of ['generation_id', 'generationId']) {
    const v = boundId(readField(doc, f));
    if (v) out[f] = v;
  }
  const generated = boundTimestamp(readField(doc, 'generated_at_utc'));
  if (generated) out.generated_at_utc = generated;
  const universe = boundIds(readField(doc, 'fixture_universe_event_ids'));
  if (universe) out.fixture_universe_event_ids = universe;
  return out;
}

// One fence for every surface: approved user rows only, Overnight moved
// to its early row, shadow and retired codes dropped and reported.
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
      if (isOracleNonsenior(row)) { unknown.push(row); continue; }
      const def = resolveDef(row);
      if (!def) { unknown.push(row); continue; }
      if (def[2] === 'shadow') { shadow.push(row); continue; }
      if (def[2] === 'retired') { retired.push(row); continue; }
      const cleanRow = cleanServedRow(row,
        { category: def[0], name: def[1] });
      if (def[2] === 'early') { early = early ?? cleanRow; continue; }
      if (def[2] === 'free-trial') { trial = trial ?? cleanRow; continue; }
      collect(cleanRow);
    }
  };
  fenceRows(readField(payload, 'categories'), (cleanRow) => {
    if (seen.has(cleanRow.category)) return;
    seen.add(cleanRow.category);
    categories.push(cleanRow);
  });
  out.categories = categories;
  if (hasField(payload, 'slips')) {
    const slips = [];
    const slipSeen = new Set();
    fenceRows(readField(payload, 'slips'), (cleanRow) => {
      if (slipSeen.has(cleanRow.category)) return;
      slipSeen.add(cleanRow.category);
      slips.push(cleanRow);
    });
    out.slips = slips;
  }
  // A preexisting early or trial row gets the same allowlist
  // rebuild as a category row, so a hostile code or alias
  // field cannot ride in beside them.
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
  out.unknownRows = mergeUnknownRows(readField(payload, 'unknownRows'), unknown);
  out.shadowStripped = mergeStripped(
    readField(payload, 'shadowStripped'), shadow, 'shadow');
  out.retiredStripped = mergeStripped(
    readField(payload, 'retiredStripped'), retired, 'retired');
  return out;
}
export const BOOKMAKER_WALL = Object.freeze([
  'SportyBet', 'Bet9ja', '1xBet', 'Betway', 'BetKing', 'MSport', 'Betano', 'Premier Bet',
].map((name) => Object.freeze({ name, conversion: 'mock-adapter', liveCalls: 'gated-mock-only' })));

const lagosDate = (ms) => new Date(ms + 3600e3).toISOString().slice(0, 10);

export function boardFromCodes(codesJson, { selections = [], feelingLucky = null, earlyReport = null } = {}) {
  // Lane 4859: date and codes read through the guarded field
  // reader, so a throwing getter gives the named refusal
  // below, never its own trap error.
  // Lane 4877: date bounded like every other served date, so
  // markup, huge, or object dates refuse by name instead of
  // echoing into the board and the freshness label. An array
  // codes value refuses by name too, never unknown rows.
  const date = boundDate(readField(codesJson, 'date'));
  const codes = readField(codesJson, 'codes');
  if (!date || !codes || typeof codes !== 'object'
      || Array.isArray(codes)) {
    throw new Error('codesJson with date and codes required');
  }
  const slipById = new Map();
  const present = new Map();
  const unknown = [];
  for (const slip of snapshotRows(readField(codesJson, 'slips'), 512)) {
    if (isOracleNonsenior(slip)) { unknown.push(slip); continue; }
    const def = resolveDef(slip);
    if (!def) { unknown.push(slip); continue; }
    present.set(def[0], def);
    if (!slipById.has(def[0])) slipById.set(def[0], slip);
  }
  const codeById = new Map();
  // Lane 4859: codes entries read by guarded keys, capped like
  // every served container. An ownKeys trap fails closed to no
  // map codes, slips still serve, and one throwing value
  // getter drops only its own entry. Lane 4877: keys past the
  // cap refuse by name, never a silent codeless shrink.
  const { keys: codeKeys, excess: codesExcess } =
    boundedOwnKeys(codes, 512);
  if (codesExcess) {
    throw new Error('codesJson has too many codes entries');
  }
  for (const key of codeKeys) {
    const code = readField(codes, key);
    if (key.trim() === 'NONSENIOR') { unknown.push({ category: key, name: key }); continue; }
    const def = resolveDef({ category: key }) ?? resolveDef({ name: key });
    if (!def) { unknown.push({ category: key, name: key }); continue; }
    present.set(def[0], def);
    if (code && !codeById.has(def[0])) codeById.set(def[0], code);
  }
  const rowFor = ([category, approvedName]) => {
    const slip = slipById.get(category);
    const snap = snapRow(slip);
    const rawCode = validBookingCode(readField(slip, 'code'))
      ?? validBookingCode(codeById.get(category))
      ?? readField(slip, 'code') ?? codeById.get(category) ?? null;
    return cleanServedRow({
      category, name: snap.display_name ?? snap.name, code: rawCode,
      loadUrl: readField(slip, 'loadUrl'),
      load_url: readField(slip, 'load_url'),
      // Lane 4848: forward the slip own recordedLinks too, so a
      // forged entry cannot hide beside a canonical loadUrl.
      recordedLinks: [...recordedLinks(slip),
        readField(readField(codesJson, 'loadUrls'), category),
        readField(readField(codesJson, 'load_urls'), category),
      ],
      linkStatus: readField(slip, 'linkStatus'),
      legs: readField(slip, 'legs'),
      combinedOdds: readField(slip, 'combined_odds')
        ?? readField(slip, 'combinedOdds'),
      label: category === 'lottery_ticket'
        ? 'Lottery ticket: long slip, honest hit rate is low.' : null,
    }, { category, name: approvedName });
  };
  const categories = CATEGORY_DEFS.map((c) => rowFor([c.category, c.name]));
  const synthetic = readField(codesJson, 'synthetic') === true;
  return {
    date, generatedAt: boundTimestamp(
      readField(codesJson, 'generated_at_utc')),
    synthetic,
    codeLabel: synthetic
      ? 'Synthetic fixture codes. Not real booking codes, not bookable.'
      : null,
    categories,
    unknownRows: mergeUnknownRows([], unknown),
    freeTrialSlip: rowFor(FREE_TRIAL_DEF),
    earlyOvernight: present.has(EARLY_DEF[0]) ? rowFor(EARLY_DEF) : null,
    shadowStripped: mergeStripped([], [...present.values()].filter((d) => d[2] === 'shadow')
      .map(([category, name]) => ({ category, name })), 'shadow'),
    retiredStripped: mergeStripped([], [...present.values()].filter((d) => d[2] === 'retired')
      .map(([category, name]) => ({ category, name })), 'retired'),
    selections: snapshotRows(selections, 2000)
      .map(cleanSelection).filter(Boolean),
    feelingLucky: cleanFeelingLucky(feelingLucky),
    earlyReport: cleanEarlyReport(earlyReport
      ?? { date, note: 'Early report: first look before the full board.' }),
  };
}

// Dashboard 51 surface: exactly the contract rows, in layer
// order, every row with a state a user can read. Only a live
// coded row already served to this tier carries a code, and its
// SportyBet link is rebuilt from that code. Empty, short, alias
// without a code, shadow, retired, unknown and not yet live
// rows print their reason with no code and
// no link, never padded and never invented. Tier fencing holds
// exactly as today until the layer and tier table lands: Free
// Trial names locked except the one revealed 3 odds slip passed
// in explicitly, Overnight code Odogwu only.
const SHADOW_IDS = new Set(SHADOW_DEFS.map(([id]) => id));
export function dashboard51Surface(board, { tier = 'jjc', freeTrialSlip = null } = {}) {
  const rowsOf = (value) => snapshotRows(value, 512);
  const live = new Map();
  for (const row of [...rowsOf(readField(board, 'categories')),
    ...rowsOf(readField(board, 'slips'))]) {
    const category = readField(row, 'category');
    if (typeof category === 'string' && !live.has(category)) live.set(category, row);
  }
  const named = (value) => new Map(rowsOf(value)
    .map((row) => [readField(row, 'category'), row])
    .filter(([category]) => typeof category === 'string'));
  const unknown = named(readField(board, 'unknownRows'));
  const shadow = named(readField(board, 'shadowStripped'));
  const retired = named(readField(board, 'retiredStripped'));
  const trialRow = readField(readField(board, 'freeTrialSlip'), 'category') === 'three_odds'
    ? readField(board, 'freeTrialSlip') : live.get('three_odds');
  const earlyRow = readField(readField(board, 'earlyOvernight'), 'category') === 'overnight'
    ? readField(board, 'earlyOvernight') : live.get('overnight');
  return BOARD_51_DEFS.map((def) => {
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
    const source = def.category === 'three_odds'
      ? (tier === 'free-trial' ? freeTrialSlip : trialRow)
      : def.category === 'overnight' ? earlyRow : live.get(def.category);
    if (source && typeof source === 'object') {
      const code = readField(source, 'code');
      // Lane 4859: surface legs route through the same guarded
      // capped helper as every other served row.
      const legs = boundLegs(readField(source, 'legs'));
      if (validBookingCode(code)) {
        const loadUrl = sportyBetLoadUrl(code);
        const odds = readField(source, 'combinedOdds')
          ?? readField(source, 'combined_odds');
        return { ...base, status: 'booked', code,
          bookmaker: loadUrl ? 'SportyBet' : null, loadUrl,
          linkStatus: linkStatusFor(code, recordedLinks(source),
            readField(source, 'linkStatus')), legs,
          combinedOdds: boundOdds(odds),
          trimmer: cleanTrimmer(readField(source, 'trimmer')),
          label: boundLabel(readField(source, 'label'),
            def.category === 'lottery_ticket'
              ? 'Lottery ticket: long slip, honest hit rate is low.' : 'Booked.') };
      }
      const status = readField(source, 'status');
      return { ...base,
        linkStatus: linkStatusFor(code, recordedLinks(source),
          readField(source, 'linkStatus')),
        status: ['empty', 'short', 'alias'].includes(status) ? status : 'empty',
        label: code ? INVALID_CODE_LABEL
          : boundLabel(readField(source, 'label')
            ?? readField(source, 'shortfall'),
            'Empty today: no clean legs qualified. Ships empty, never padded.') };
    }
    if (unknown.has(def.category)) {
      return { ...base, status: 'unknown-stripped',
        label: boundLabel(readField(unknown.get(def.category), 'label'),
          'Named in the 51 contract but not a live dashboard row yet. Reported here, never shown with a code.') };
    }
    if (shadow.has(def.category) || retired.has(def.category)) {
      const kind = shadow.has(def.category) ? 'shadow' : 'retired';
      return { ...base, status: `${kind}-stripped`,
        label: boundLabel(readField((shadow.get(def.category)
          ?? retired.get(def.category)), 'label'),
          'Stripped and reported here. Never counted, never shown with a code.') };
    }
    return { ...base, status: 'not-live',
      label: `Named in the 51 contract (${def.layer}) but not a live dashboard row yet. Reported here, never shown with a code.` };
  });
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
  if (c.status === 'booked') {
    if (!isText(c.code)) throw new Error(`booked category ${c.name} has empty code`);
    if (!Number.isInteger(c.legs) || c.legs < 1)
      throw new Error(`booked category ${c.name} has no legs`);
  } else if (c.status === 'empty') {
    if (c.code !== null || c.legs !== 0)
      throw new Error(`empty category ${c.name} must carry code null and legs 0`);
  } else {
    throw new Error(`category ${c.name} has unknown status ${c.status}`);
  }
}
function validatePayload(p) {
  if (!p || !/^\d{4}-\d{2}-\d{2}$/.test(p.date ?? '')
      || Number.isNaN(Date.parse(p.date))
      || new Date(p.date).toISOString().slice(0, 10) !== p.date)
    throw new Error('bundle payload needs a real YYYY-MM-DD date');
  if (!Array.isArray(p.categories)) throw new Error('bundle payload needs categories');
  if (!Array.isArray(p.selections)) throw new Error('bundle payload needs selections array');
  for (const s of p.selections)
    if (!isText(s?.rationale)) throw new Error('selection missing rationale');
  const ids = p.categories.map((c) => c.category);
  const approved = CATEGORY_DEFS.map((c) => c.category);
  if (ids.length !== approved.length
      || approved.some((id) => ids.filter((x) => x === id).length !== 1))
    throw new Error('bundle payload must carry the approved 13 categories, each once');
  for (const c of p.categories) checkRow(c);
  if (p.earlyOvernight) checkRow(p.earlyOvernight);
  if (p.feelingLucky?.code != null && !isText(p.feelingLucky.code))
    throw new Error('feeling lucky code is empty');
}

export function signBundle({ payload, privateKeyPem, keyId, sequence, issuedAt, expiresAt, now }) {
  // Refuse a raw booked row with a missing or whitespace code by name
  // before sanitising can turn it into an empty row and hide the fault.
  const rawRows = [
    ...(Array.isArray(payload?.categories) ? payload.categories : []),
    ...(payload?.earlyOvernight ? [payload.earlyOvernight] : []),
  ];
  for (const c of rawRows) {
    if (c?.status === 'booked' && !isText(c.code))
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
  const fresh = board.date === today;
  const base = {
    tier, date: board.date,
    synthetic: board.synthetic === true,
    codeLabel: board.synthetic === true
      ? (board.codeLabel ?? 'Synthetic fixture codes. Not real booking codes, not bookable.')
      : null,
    freshness: fresh
      ? { state: 'fresh', label: `Board for ${board.date} (WAT).` }
      : { state: 'stale', label: `Stale: last verified board is ${board.date}, not today. Showing it labelled, never as today.` },
  };
  if (tier === 'free-trial') {
    // Peter's correction of 20 Dec 2026: the only Free Trial value
    // is the 3 odds slip code, shown one time only through the
    // account reveal. Without an explicitly revealed slip, this
    // read model serves no code and no pick.
    const revealed = freeTrialSlip?.category === 'three_odds'
      && validBookingCode(freeTrialSlip?.code) ? freeTrialSlip : null;
    return { ...base, pick: null,
      pickLabel: revealed
        ? 'Free Trial is simple: sign up, and the next day 3 odds code is sent to your dashboard one time only if you have never received it. It stays visible for 24 hours, then disappears.'
        : freeTrialRevealState === 'already-revealed'
          ? 'Your one Free Trial code has already been shown. It is not shown again.'
          : 'No 3 odds slip code qualified today. The one time reveal is not used, and nothing is padded.',
      freeTrialRevealState: revealed ? 'revealed' : freeTrialRevealState || 'empty-today',
      featured12: emptyFeatured12('free_trial_summary'),
      board51: dashboard51Surface(board,
        { tier: 'free-trial', freeTrialSlip: revealed }),
      slips: revealed ? [{ category: 'three_odds',
        name: safeDisplayName(revealed.name, '3 odds'),
        code: validBookingCode(revealed.code), bookmaker: 'SportyBet',
        loadUrl: sportyBetLoadUrl(revealed.code),
        linkStatus: linkStatusFor(revealed.code, recordedLinks(revealed),
          readField(revealed, 'linkStatus')),
        legs: boundLegs(revealed.legs),
        synthetic: board.synthetic === true,
        label: 'Free Trial is simple: sign up, and the next day 3 odds code is sent to your dashboard one time only if you have never received it. It stays visible for 24 hours, then disappears.' }] : [] };
  }
  const clean = sanitizeBoardPayload(board);
  const paidCategories = clean.categories;
  const overnight = tier === 'odogwu' ? clean.earlyOvernight : null;
  const threeOdds = clean.freeTrialSlip?.category === 'three_odds'
    && validBookingCode(clean.freeTrialSlip?.code) ? clean.freeTrialSlip : null;
  const slipRows = [...paidCategories, ...(threeOdds ? [threeOdds] : []),
    ...(overnight ? [overnight] : [])];
  const rm = { ...base, categories: structuredClone(paidCategories),
    featured12: clean.featured12 ?? cleanFeatured12(null),
    board51: dashboard51Surface(clean, { tier }),
    slips: slipRows.filter((c) => validBookingCode(c.code)).map((c) => ({
      category: c.category, name: safeDisplayName(c.name,
        BOARD_51_DEFS.find((d) => d.category === c.category)?.name ?? c.category),
      code: validBookingCode(c.code), bookmaker: 'SportyBet',
      loadUrl: sportyBetLoadUrl(c.code),
      linkStatus: linkStatusFor(c.code, recordedLinks(c),
        readField(c, 'linkStatus')),
      legs: boundLegs(c.legs),
      lottery: c.category === 'lottery_ticket',
      synthetic: board.synthetic === true,
      label: board.synthetic === true
        ? `${boundLabel(c.label, 'Booked.')} Synthetic fixture code, not bookable.`
        : boundLabel(c.label, 'Booked.'),
    })),
    selections: snapshotRows(readField(board, 'selections'), 2000)
      .map(publicSelection).filter(Boolean),
    bookmakerWall: structuredClone(BOOKMAKER_WALL) };
  if (tier === 'jjc') return rm;
  rm.feelingLucky = cleanFeelingLucky(board.feelingLucky)
    ?? cleanFeelingLucky({ code: null });
  const specialistIds = CATEGORY_DEFS.filter((c) => SPECIALIST_CATEGORIES.includes(c.name)).map((c) => c.category);
  rm.specialist = { categories: structuredClone(
    specialistIds.map((id) => paidCategories.find((c) => c.category === id)).filter(Boolean)) };
  if (tier === 'odogwu') {
    rm.earlyReport = cleanEarlyReport(board.earlyReport);
    rm.earlyOvernight = structuredClone(overnight);
  }
  return rm;
}

export function dashboardView(board, tier, { now, history = [], freeTrialSlip = null, freeTrialRevealState = null } = {}) {
  const rm = tierReadModel(board, tier, { now, freeTrialSlip, freeTrialRevealState });
  return {
    today: { date: rm.date, freshness: rm.freshness, pick: rm.pick ?? null, categories: rm.categories ?? [] },
    featured12: rm.featured12,
    board51: rm.board51 ?? [],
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
