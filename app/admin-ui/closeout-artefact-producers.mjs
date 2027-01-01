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
    .replace(/[\u200b-\u200d\u2060\ufeff\u180e\u00ad]/g, '')
  : v;
const editWithinCache = new Map();
const editWithin = (a, b, limit) => {
  const key = a + '|' + b + '|' + limit;
  if (editWithinCache.has(key)) {
    return editWithinCache.get(key);
  }
  const result = editWithinRaw(a, b, limit);
  if (editWithinCache.size > 32768) {
    editWithinCache.clear();
  }
  editWithinCache.set(key, result);
  return result;
};
const IDENTITY_TARGETS = [['feeling', 1], ['whatsapp', 2],
  ['slottwelve', 2], ['twelfthslot', 2], ['externaldispatch', 2],
  ['namedexception', 2]];
const editWithinRaw = (a, b, limit) => {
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
const FRAGMENT_HONEST = new Set(['pool', 'at', 'live', 'left', 'legs',
  'only', 'three', 'today', 'never', 'below', 'joint', 'floor', 'odds',
  'value', 'strict', 'lawful', 'padded', 'target', 'rebind', 'source',
  'within', 'before', 'market', 'single', 'double', 'chance', 'steady',
  'basket', 'filled', 'closed', 'united', 'madrid', 'bolton', 'oxford',
  'celtic', 'fulham', 'wolves', 'palace', 'forest', 'hearts', 'galaxy',
  'munich', 'over', 'under', 'draw', 'home', 'away', 'both', 'team',
  'half', 'first', 'second', 'clean', 'sheet', 'goals', 'score',
  'match', 'winner', 'totals', 'halves', 'result', 'cards', 'corners',
  'handicap', 'asian', 'bayer', 'leverkusen', 'dortmund', 'borussia', 'date', 'range', 'xg', 'goal', 'odd', 'even', 'throw', 'fouls', 'kicks', 'ins', 'men', 'one', 'season', 'form', 'wins', 'weak', 'dates', 'fair', 'sheets', 'against', 'del', 'copa', 'rey', 'de', 'da', 'do', 'dos', 'das', 'di', 'du', 'des', 'le', 'les', 'la', 'las', 'los', 'el', 'bin', 'ibn', 'van', 'von', 'der', 'den', 'ter', 'ten', 'het', 'pokal', 'cup', 'price', 'closing', 'line', 'value', 'break', 'implied', 'positive', 'money', 'strong', 'both', 'teams', 'score', 'often', 'january', 'jan', 'won', 'to', 'is', 'bratislava', 'zilina', 'sheet', 'rate', 'draw', 'loss', 'last', 'in', 'of', 'gg', 'division', 'group', 'round', 'versus', 'with', 'from', 'into', 'this', 'that', 'will',
  'as', 'roma', 'rc', 'lens', 'og', 'nice', 'ain', 'fc', 'ac', 'sv', 'cd', 'us', 'az', 'real', 'west', 'ham', 'vale', 'york', 'city', 'town', 'bury', 'elche', 'eibar', 'inter', 'milan', 'aston', 'villa', 'leeds', 'barca', 'betis', 'porto', 'lecce', 'genoa', 'parma', 'como', 'pisa', 'bari', 'lazio', 'monza', 'hull', 'luton', 'stoke', 'derby', 'ross', 'dundee', 'st', 'mirren', 'county', 'albion',
  'been', 'have', 'more', 'than', 'then', 'when', 'what', 'your', 'miami', 'new', 'red', 'bulls', 'san', 'jose', 'timbers', 'salt', 'lake', 'rapids', 'union', 'teams', 'to', 'time', 'full', 'nil', 'win', 'bodo', 'glimt', 'molde', 'young', 'boys', 'basel', 'rapid', 'wien', 'salzburg', 'celta', 'vigo', 'girona', 'brest', 'reims', 'paok', 'aris', 'brann', 'paris', 'laval', 'jong', 'man', 'shots', 'on', 'super', 'lig', 'hove', 'saint', 'gent', 'koln', 'ajax', 'ahli', 'mainz', 'genk', 'sofia', 'ahly', 'lech', 'nassr', 'zenit', 'legia']);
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
        && !['drawno', 'homeor', 'ordraw', 'alahli', 'ahlial', 'betbet', 'drawal', 'noahli', 'asroma', 'rclens', 'ognice', 'aldraw', 'ahlino', 'fckoln']
          .includes(joined)) return true;
    }
  }
  for (let i = 0; i < words.length; i++) {
    for (let j = Math.max(0, i - 3); j <= i + 3; j++) {
      if (j === i || !words[j]) continue;
      const joined = words[i] + words[j];
      if (['whatsapp', 'externaldispatch', 'namedexception',
        'slottwelve', 'twelfthslot'].some((target) =>
        joined === target || editWithin(joined, target, 1))) {
        return true;
      }
      const slotJoined = slotWords[i] + (slotWords[j] || '');
      if (slotJoined === 'slot12' || slotJoined === '510t12') {
        return true;
      }
    }
  }
  return false;
};
// Identity matching by subsequence: an ordinary word between
// fragments does not break the join, so feel today ing lucky and
// whats value app still refuse. Words are capped before scanning.
const forbiddenText = (text) => {
  if (typeof text !== 'string') return false;
  if (text.length > 20000) return true;
  const folded = foldConfusables(text).toLowerCase();
  const leet = { 0: 'o', 1: 'l', 3: 'e', 4: 'a', 5: 's', 6: 'g',
    7: 't', 9: 'g', '@': 'a', $: 's', '!': 'i', '+': 't', z: 's' };
  const words = folded.split(/[^a-z0-9@$!+]+/).filter(Boolean)
    .map((w) => w.replace(/ph/g, 'f').replace(/vv/g, 'w')
      .split('').map((c) => leet[c] || c).join('')
      .replace(/[^a-z]/g, ''))
    .filter(Boolean);
  if (words.length > 1200) return true;
  const slotWords = folded.split(/[^a-z0-9]+/).filter(Boolean)
    .map((w) => w.replace(/l/g, '1').replace(/z/g, '2')
      .replace(/o/g, '0').replace(/s/g, '5'));
  const targets = IDENTITY_TARGETS;
  const hitCache = new Map(); const prefixCache = new Map();
  const hit = (joined) => {
    if (hitCache.has(joined)) return hitCache.get(joined);
    const result = hitInner(joined); hitCache.set(joined, result);
    return result;
  };
  const hitInner = (joined) => targets.some(([target, limit]) =>
    joined.includes(target)
    || (Math.abs(joined.length - target.length) <= limit + 1
      && (joined[0] === target[0]
        || joined[joined.length - 1] === target[target.length - 1])
      && editWithin(joined, target, limit)));
  const prefixClose = (joined) => {
    if (prefixCache.has(joined)) return prefixCache.get(joined);
    const result = targets.some(([target]) =>
      target.includes(joined)
      || editWithin(joined, target.slice(0, joined.length),
        joined.length >= 6 ? 3 : 2));
    prefixCache.set(joined, result);
    return result;
  };
  for (let i = 0; i < words.length; i++) {
    if (words[i].length > 10) continue;
    if (!prefixClose(words[i]) && !hit(words[i])
      && !targets.some(([target, limit]) =>
        editWithin(words[i], target, limit + 1))
      && editWithin(words[i], 'slot', 1) === false
      && editWithin(words[i], 'twelve', 2) === false) {
      continue;
    }
    const stack = [[i, '', 0]];
    while (stack.length) {
      const [j, joined, count] = stack.pop();
      if (j >= words.length || j > i + 12) continue;
      const next = joined + words[j];
      if (next.length > 18) continue;
      if (hit(next)) return true;
      stack.push([j + 1, joined, count]);
      if (prefixClose(next)) stack.push([j + 1, next, count + 1]);
    }
    const slotStack = [[i, '']];
    while (slotStack.length) {
      const [j, joined] = slotStack.pop();
      if (j >= slotWords.length || j > i + 12) continue;
      const next = joined + slotWords[j];
      if (next.length > 8) continue;
      if (next.includes('slot12') || next.includes('510t12')
        || (/[A-Za-z]/.test(next)
          && Math.abs(next.length - 6) <= 2
          && (editWithin(next, 'slot12', 1)
            || editWithin(next, '510t12', 1)))) return true;
      slotStack.push([j + 1, joined]);
      if ('slot12'.includes(next) || '510t12'.includes(next)
        || editWithin(next, 'slot12'.slice(0, next.length), 2)) {
        slotStack.push([j + 1, next]);
      }
    }
  }
  const isSubsequence = (small, big) => {
    let k = 0;
    for (const c of big) if (c === small[k]) k++;
    return k >= small.length;
  };
  for (let i = 0; i < words.length; i++) {
    const feelingLike = editWithin(words[i], 'feeling', 2)
      || (words[i].length >= 3 && isSubsequence(words[i], 'feeling'));
    if (!feelingLike) continue;
    for (let j = Math.max(0, i - 3); j <= i + 3; j++) {
      if (j !== i && words[j] && editWithin(words[j], 'lucky', 1)) {
        return true;
      }
    }
  }
  return false;
};
// Alias code scan, schema aware. Known structural fields carry
// honest vocabulary and timestamps, so they are identity scanned
// only. Unknown fields and free text are code scanned whole and
// split, with an ordinary filler word between fragments unable
// to break the join. Leg free text exempts titlecase club and
// market words; reason and unknown fields do not.
const HONEST_SIX = new Set(['castle', 'bolton', 'oxford', 'fulham', 'palace',
  'united', 'madrid', 'celtic', 'wolves', 'forest', 'hearts',
  'galaxy', 'munich', 'market', 'closed', 'before', 'single',
  'double', 'chance', 'steady', 'basket', 'lawful', 'strict',
  'filled', 'target', 'source', 'within', 'padded', 'rebind', 'strong',
  'county', 'albion', 'dundee', 'mirren', 'pinnacle', 'sharp',
  'oracle', 'arbiter', 'guidance', 'booking', 'script', 'supported',
  'identity', 'completeness', 'strength', 'fotmob', 'totals',
  'league', 'senior', 'junior', 'signed', 'halves', 'winner',
  'reason', 'family', 'final', 'other', 'active', 'weakly',
  'result', 'second', 'exceed', 'demand', 'supply', 'rushes', 'zvezda', 'poznan', 'alert1', 'season', 'sheets']);
const HONEST_LONG = new Set(['combined', 'expected', 'motivation', 'publicly', 'available',
  'judgement', 'calibration', 'multiplicative', 'pinnacle', 'supported',
  'arbiter', 'guidance', 'booking', 'identity', 'completeness',
  'strength', 'stronger', 'defined', 'parameter', 'verified', 'terms',
  'required', 'otherwise', 'pending', 'category', 'exception',
  'featured', 'minimum', 'dashboard', 'whatsapp', 'telegram',
  'subscriber', 'understat', 'sofascore', 'football', 'sportybet',
  'oddspapi', 'missing', 'folder', 'presentation', 'probability',
  'narrative', 'summary', 'literal', 'signal', 'method', 'reason',
  'source', 'channel', 'family', 'level', 'provider', 'bookmaker',
  'winner', 'verdict', 'evidence', 'audit', 'status', 'sharp',
  'bonus', 'adjusted', 'shortfall', 'expected', 'goals', 'proof',
  'support', 'defined', 'parameter', 'stronger', 'verified', 'terms',
  'promotion', 'survival', 'battles', 'repetitions', 'title',
  'event', 'mismatch', 'specifier', 'target', 'partition',
  'incomplete', 'undeclared', 'inactive', 'timestamp', 'kickoff',
  'after', 'stale', 'bookmaker', 'historical', 'repetition', 'relegation', 'battle', 'champions',
  'league', 'race', 'record', 'approved', 'qualified', 'recorded', 'example', 'invalid', 'empty', 'today', 'ships', 'against', 'shown', 'eligible', 'fixture', 'ambiguous', 'found', 'arsenal', 'chelsea', 'barcelona', 'liverpool', 'tottenham', 'newcastle', 'manchester', 'juventus', 'leverkusen', 'marseille', 'feyenoord', 'galatasaray', 'lager', 'san', 'diego', 'taca', 'portugal', 'thai', 'lyga', 'nike', 'persha', 'liha', 'canada', 'gor', 'mahia', 'leopards', 'dimayor', 'malaysia', 'singapore', 'saudi', 'roshn', 'persian', 'gulf', 'nashville', 'philadelphia', 'colorado', 'earthquakes', 'portland', 'percent', 'stepped',
  'required', 'otherwise', 'publicly', 'available', 'motivation',
  'combined', 'expected', 'judgement', 'calibration', 'pending',
  'championship', 'closing', 'implied', 'positive', 'january']);
const FRAGMENT_WORDS = new Set([...FRAGMENT_HONEST].filter(
  (w) => !['as', 'rc', 'og', 'fc', 'ac', 'sv', 'cd', 'us',
    'az', 'st', 'ain'].includes(w)).concat(['no', 'bet',
  'yes', 'btts', 'not', 'race', 'title', 'sharp', 'event', 'after',
  'proof', 'bonus', 'terms', 'empty', 'today', 'shown', 'ships',
  'code', 'link', 'invalid', 'recorded', 'final', 'signed', 'league', 'senior', 'other', 'or',
  'active', 'weakly', 'result', 'second', 'alert', 'and']));
const CLUB_ABBREV = new Set(['kv', 'ca', 'rs', 'far', 'fus', 'ts', 'am', 'ec', 'kcb', 'rfs', 'zed', 'kmc', 'jkt', 'adt', 'utc', 'ii', 'losc', 'ogc', 'ssc', 'acf', 'cfc', 'usm', 'uanl', 'ss', 'bc', 'tp', 'cr', 'mc', 'js', 'sd', 'as', 'rc', 'og', 'fc', 'ac',
  'sv', 'cd', 'us', 'az', 'st', 'ain', 'al', 'hb', 'cp', 'sl', 'gd', 'ud', 'cf', 'sk', 'gnk', 'hnk', 'nk', 'ff', 'bk', 'il', 'aek', 'paok', 'efl', 'dfb', 'msk', 'dc', 'vfl', 'rb', 'tsg', 'vfb', 'sc', 'ifk', 'aik', 'kaa', 'krc', 'fsv', 'tsv', 'rsc', 'psv', 'afc', 'pfc', 'fk', 'cska', 'if', 'la', 'uefa', 'caf', 'uae', 'fcsb', 'cfr', 'hjk', 'kups', 'lafc', 'ado', 'ldu', 'hd', 'lask', 'bsc', 'agf', 'ob', 'aab', 'kfum', 'aif', 'gais', 'sjk', 'vps', 'eif', 'gks', 'mfk', 'dac', 'kfc', 'vsc', 'mtk', 'te', 'vtk', 'eto', 'osk', 'uta', 'csm', 'tsc', 'imt', 'ofk', 'ofi', 'nfc', 'apoel', 'ael', 'en', 'paeek', 'lnz', 'belaz', 'bate', 'agmk', 'psm', 'psis', 'pss', 'psbs', 'bg', 'pdrm', 'dpmm', 'hkfc', 'msv', 'kf', 'hsv', 'ssv', 'bsv', 'fcu', 'scp', 'slb', 'fcp', 'kvc']);
const HONEST_JOINS = new Set(['drawno', 'homeor', 'ordraw', 'alahli',
  'ahlial', 'betbet', 'drawal', 'noahli', 'asroma', 'rclens',
  'ognice', 'aldraw', 'ahlino', 'alert1']);
const HONEST_PADDED_JOINS = new Set(['sandiego', 'diegofc', 'sanfcdc', 'diegodc', 'fcdcover', 'sandcover', 'dcoverover', 'diegodcover', 'dcunited', 'unitedover', 'fairprice', 'fairand', 'andline', 'fairline', 'priceline', 'andvalue', 'closingvalue', 'fairvalue', 'priceand', 'andclosing', 'closingline', 'linevalue', 'goalsnot', 'bonusterms', 'bonusnot', 'termsnot', 'emptytoday', 'emptycode', 'emptyshown', 'emptyships', 'emptyempty', 'emptynever', 'todaycode', 'todayshown', 'todayships', 'todayempty', 'todaynever', 'recordedcode', 'codeshown', 'codeships', 'codeempty', 'codenever', 'invalidshown', 'invalidships', 'invalidempty', 'invalidnever', 'shownships', 'shownempty', 'shownnever', 'shipsempty', 'shipsnever', 'belowlegs', 'belownever', 'legsnever', '80race', '80title', 'titlerace', 'sharpevent', 'sharpfixture', 'fixturenot', 'notfound', 'sharpfound', 'fixtureambiguous', 'sharpafter', 'sharpstale', 'sharpnot', 'westham', 'westman', 'westcity', 'hamman', 'hamcity', 'mancity', 'astonvilla', 'astonleeds', 'villaleeds', 'romarc', 'romalens', 'asrc', 'aslens', 'nicefc', 'nicekoln', 'ogfc', 'ogkoln', 'alal', 'ahlinassr', 'alnassr', 'psvafc', 'psvajax', 'afcajax', 'cskafk', 'cskarostov', 'fkrostov', 'rbvfl', 'kaagent', 'kaarsc', 'gentrsc', 'drawbet', 'nobet', 'overunder', 'bothteams', 'bothscore', 'teamsscore', 'cleansheet', 'firsthalf', 'totalgoals', 'seriea', 'laliga', 'ligue1', 'novalue', 'notoday', 'valuetoday', 'emptyno', 'emptyclean', 'emptylegs', 'emptyships', 'todayno', 'todayclean', 'todaylegs', 'todayships', 'noclean', 'nolegs', 'noships', 'noempty', 'nonever', 'cleanlegs', 'cleanships', 'cleanempty', 'cleannever', 'legsships', 'legsempty', 'legsnever', 'shipsnever', 'bragaporto', 'intermilan', 'goals80', '80not', 'pfcpfc', 'pfccska', 'pfcsofia', 'cskasofia', 'fczenit', 'fcpfc', 'fccska', 'zenitpfc', 'zenitcska', 'pfcmoscow', 'legialech', 'goalsrace', 'goalstitle', '80goals', 'notrace', 'nottitle', 'emptythe', 'todaythe', 'thecode', 'codewas', 'wasso', 'sono', 'nocode', 'codeor', 'orlink', 'linkis', 'isshown', 'thetoday', 'thewas', 'theso', 'theno', 'theor', 'thelink', 'theis', 'theshown', 'theships', 'theempty', 'thenever', 'wasno', 'wascode', 'wasor', 'waslink', 'wasis', 'wasshown', 'wasships', 'wasempty', 'wasnever', 'socode', 'soor', 'solink', 'sois', 'soshown', 'soships', 'soempty', 'sonever', 'noor', 'nolink', 'nois', 'noshown', 'oris', 'orshown', 'orships', 'orempty', 'ornever', 'linkships', 'linkempty', 'linknever', 'isships', 'isempty', 'isnever', 'goalsgoals', 'notgoals', 'racegoals', 'titlegoals', '280not', '580not', 'emptywas', 'todaywas', 'thewas', '25race', '25title', 'emptyso', 'todayso', '2title', '5title', '2race', '5race', 'emptyor', 'todayor', 'codeso', 'linkso', 'shownso', 'shipsso', 'emptyis', 'todayis', '0goals', '2goals', '3goals', '5goals', 'codecode', 'codeis', 'codelink', 'codeno', 'goals0', 'goals2', 'goals3', 'goals5', 'linkshown', 'notnot', 'proofnot', 'bonusproof', 'termsproof', 'goalsproof', 'finalproof', 'weakproof', 'bproof', 'already', 'proofb', 'bbonus', 'bterms', 'homeform', 'onlylegs', 'under13', 'under14', 'under15', 'under16', 'under17', 'under18', 'under19', 'under20', 'under21', 'under22', 'under23', 'under24', 'legs12', '12never', 'below12', 'legs0', '0never']);
const isTitleWord = (w) => /^[A-Z][a-z]+$/.test(w);
const hasVowel = (w) => /[aeiou]/i.test(w);
const sequenceWord = (w) => {
  const letters = [...w.toLowerCase()].filter((c) => /[a-z]/.test(c))
    .map((c) => c.charCodeAt(0) - 97);
  return letters.length >= 3 && letters.every((v, i) =>
    i === 0 || (v - letters[i - 1] + 26) % 26 === 1);
};
const titleHonest = (w) => w.length >= 4 && isTitleWord(w)
  && hasVowel(w) && !sequenceWord(w);
const codeTokens = (text) => foldConfusables(String(text)).replace(/\b([A-Za-z])\.([A-Za-z])\./g, '$1$2').split(/[^A-Za-z0-9]+/)
  .filter(Boolean);

// Honest league or competition name, abbreviations included.
// Every token must be a known league abbreviation, honest
// vocabulary, a titlecase word with a vowel, a single letter,
// a youth or letter-digit division, a named digit-suffix
// league, or a lawful year or division number. An unknown
// uppercase fragment such as XYZ is not a league name, so a
// split alias code cannot hide in the league field. Identity
// fragments are still refused by the identity scan, which
// collects every string in the row.
const LEAGUE_ABBREV = new Set(["3f", "abff", "acl", "act", "ae", "afa", "afc", "afcon", "aff", "affa", "aiff", "al", "aleague", "am", "anfp", "ao", "apf", "ar", "asean", "at", "au", "auf", "az", "azam", "ba", "bc", "bd", "be", "betway", "bff", "bfu", "bg", "bgl", "bh", "bkt", "bo", "bov", "bp", "bpi", "bpl", "br", "bri", "bw", "by", "ca", "caf", "caffa", "cbf", "cecafa", "cfa", "cfl", "ch", "chan", "cl", "cm", "cn", "co", "concacaf", "conmebol", "cosafa", "cpl", "crdb", "csl", "cy", "cz", "dbu", "de", "dfb", "dfl", "dk", "do", "dr", "dstv", "dz", "ea", "eaff", "ec", "efa", "eff", "efl", "eg", "ejl", "epl", "es", "et", "euro", "fa", "facr", "faf", "fai", "fam", "fas", "fat", "faw", "faz", "fbf", "fcf", "fecafoot", "fecofa", "fecofoot", "fef", "femafoot", "ffa", "fff", "ffm", "fgf", "fhf", "fi", "fif", "fifa", "figc", "fkf", "fmf", "fnb", "fnl", "fpf", "fr", "frf", "frmf", "fscg", "fsf", "fshf", "fss", "ftf", "fufa", "fvf", "gb", "ge", "gfa", "gff", "gh", "gpl", "gr", "hff", "hkfa", "hkpl", "hnl", "hns", "hr", "hu", "id", "ie", "ifa", "ifc", "ii", "iii", "il", "ileague", "iq", "ir", "is", "isl", "it", "iv", "jd", "jfa", "jff", "jleague", "jo", "jp", "ke", "kfa", "kff", "kleague", "knvb", "kpl", "kr", "ksi", "kw", "kz", "laliga", "lb", "lfa", "lff", "lfp", "ligamx", "lk", "lnfp", "loi", "lpf", "lu", "ly", "ma", "me", "mfl", "mg", "mk", "mls", "mlsz", "msl", "mt", "mtn", "mx", "my", "mz", "na", "nb", "nbc", "next", "nff", "nfs", "ng", "nifl", "nl", "nlo", "nm", "nnl", "no", "np", "npfl", "npl", "nsw", "nt", "nwfl", "nwsl", "nz", "nzf", "obos", "ofa", "ofb", "ofc", "olimpbet", "om", "otp", "pe", "pff", "pfl", "ph", "pk", "pko", "pl", "psl", "pssi", "pt", "py", "pzpn", "qa", "qfa", "qld", "qsl", "rbfa", "rfef", "rfs", "ro", "rpl", "rs", "ru", "rw", "sa", "safa", "safc", "saff", "se", "sfa", "sfv", "sfz", "sg", "sk", "sky", "sleague", "sn", "spfl", "spl", "sse", "supersport", "svff", "swpl", "tas", "tff", "th", "tim", "tn", "tpl", "tr", "ttfa", "tz", "ua", "uae", "uaefa", "uaf", "ucl", "uecl", "uefa", "uel", "ufa", "ug", "uk", "upl", "us", "usa", "usl", "uslc", "uwcl", "uy", "uyl", "uz", "vbet", "ve", "vff", "vic", "vn", "vpl", "wafcon", "waff", "wc", "wnl", "wpl", "wsl", "za", "zifa", "zm", "zpl", "zpsl", "zw", "wwin", "topsport", "epremier", "proleague", "superleague", "premierleague", "championsleague", "europaleague", "conferenceleague", "footballleague", "betpawa", "betplay", "startimes", "ebay", "we", "wk", "ligapro", "ldf", "tt", "alg", "ago", "bwa", "zan", "mys", "sgp", "sau", "irn", "tha", "ltu", "svk", "hrv", "rou", "mwi", "mdg"]);
const LEAGUE_COUNTRY_CODES = new Set(["ae", "afg", "aia", "al", "alb", "am", "and", "ang", "ao", "ar", "arg", "arm", "aru", "asa", "at", "atg", "au", "aus", "aut", "az", "aze", "ba", "bah", "ban", "bd", "bdi", "be", "bel", "ben", "ber", "bfa", "bg", "bh", "bhr", "bhu", "bih", "blr", "blz", "bo", "bol", "bot", "br", "bra", "brb", "bru", "bul", "bw", "by", "ca", "can", "cay", "cgo", "ch", "cha", "chi", "chn", "civ", "cl", "cm", "cmr", "cn", "co", "cod", "cok", "col", "com", "cpv", "crc", "cro", "cta", "cub", "cuw", "cy", "cyp", "cz", "cze", "de", "den", "dji", "dk", "dma", "dom", "dz", "dza", "ec", "ecu", "eg", "egy", "eng", "eqg", "eri", "es", "esp", "est", "et", "eth", "fi", "fij", "fin", "fr", "fra", "fro", "fsm", "gab", "gam", "gb", "ge", "geo", "ger", "gh", "gha", "gib", "gnb", "gr", "gre", "grn", "gua", "gui", "gum", "guy", "hai", "hkg", "hon", "hr", "hu", "hun", "id", "idn", "ie", "il", "ind", "iq", "ir", "irl", "irq", "is", "isl", "isr", "it", "ita", "ivb", "jam", "jo", "jor", "jp", "jpn", "kaz", "ke", "ken", "kgz", "khm", "kor", "kos", "kr", "ksa", "kuw", "kw", "kz", "lao", "lb", "lbn", "lbr", "lby", "lca", "les", "lie", "lk", "ltu", "lu", "lux", "lva", "ly", "ma", "mad", "mar", "mas", "maw", "mco", "mda", "mdv", "me", "mex", "mk", "mkd", "mli", "mlt", "mne", "mng", "moz", "mri", "msr", "mt", "mtn", "mx", "my", "mya", "mz", "na", "nam", "nca", "ncl", "ned", "nep", "ng", "nga", "nig", "nir", "nl", "no", "nor", "np", "nz", "nzl", "om", "oma", "pak", "pan", "par", "pe", "per", "ph", "phi", "pk", "pl", "ple", "png", "pol", "por", "prk", "pt", "pur", "py", "qa", "qat", "ro", "rou", "rs", "rsa", "ru", "rus", "rw", "rwa", "sa", "sam", "sco", "sdn", "se", "sen", "sey", "sg", "sin", "sk", "skn", "sle", "slv", "smr", "sn", "sol", "som", "srb", "sri", "ssd", "stp", "sui", "sur", "svk", "svn", "swe", "swz", "sxm", "syr", "tah", "tan", "tca", "tga", "th", "tha", "tjk", "tkm", "tls", "tn", "tog", "tpe", "tr", "tri", "tun", "tur", "tz", "ua", "uae", "ug", "uga", "uk", "ukr", "uru", "us", "usa", "uy", "uz", "uzb", "van", "ve", "ven", "vie", "vin", "vir", "vn", "wal", "yem", "za", "zam", "zim", "zm", "zw", "alg", "ago", "zaf", "tza", "zwe", "ner", "tgo", "vnm", "phl", "brn", "mmr", "bgd", "lka", "btn", "bgr", "hrv", "svk", "ukr", "rou", "mwi", "mdg", "gbr", "deu", "fra", "prt", "nld", "bel", "che", "aut", "dnk", "irl", "pol", "cze", "hun", "grc", "tur", "rus", "isr", "cyp", "mlt", "lux", "srb", "bih", "mne", "alb", "lva", "est", "blr", "geo", "arm", "aze", "kaz", "uzb", "kgz", "tjk", "tkm", "afg", "pak", "ind", "mdv", "chn", "jpn", "kor", "prk", "idn", "mys", "khm", "tls", "aus", "nzl", "fji", "png", "sol", "van", "ncl", "tah", "sam", "ton", "kir", "mhl", "plw", "nru", "tuv", "kna", "grd", "atg", "dma", "guy", "sur", "guf", "ven", "col", "ecu", "bra", "bol", "pry", "ury", "arg", "chl", "mex", "gtm", "hnd", "slv", "nic", "cri", "pan", "cub", "jam", "hti", "dom", "bhs", "blz", "tto", "gmb", "gnb", "gin", "sle", "lbr", "civ", "bfa", "mli", "ben", "cmr", "gab", "cog", "zmb", "bwa", "nam", "moz", "mus", "syc", "com", "ken", "uga", "rwa", "bdi", "eth", "eri", "dji", "som", "sdn", "ssd", "egy", "lby", "tun", "dza", "mar", "mrt", "cpv", "stp", "gnq", "caf", "tcd", "swz", "lso", "are", "rom", "zar", "en", "sc", "wa"]);
const LEAGUE_ASSOCIATION_FIRST = new Set(["afc", "caf", "concacaf", "conmebol", "fa", "fifa", "ofc", "uefa"]);
const LEAGUE_DIGIT_TOKENS = new Set(["bundesliga2", "laliga1", "laliga2", "league1", "liga1", "liga2", "liga3", "ligue1", "ligue2", "seriea", "serieb"]);
const LEAGUE_SPONSORS = new Set(["nike", "betplay", "3f",  "azam", "betway", "bgl", "bkt", "bov", "bp", "bri", "crdb", "dstv", "ea", "fnb", "jd", "mg", "mtn", "nbc", "obos", "olimpbet", "otp", "pko", "sky", "sse", "supersport", "tim", "vbet", "betpawa", "startimes", "ebay"]);
const LEAGUE_ASSOCIATIONS = new Set(["abff", "afa", "afc", "affa", "aiff", "anfp", "apf", "auf", "bff", "bfu", "caf", "caffa", "cbf", "cfa", "concacaf", "conmebol", "dbu", "dfb", "dfl", "eaff", "efa", "eff", "ejl", "fa", "facr", "faf", "fai", "fam", "fas", "fat", "faw", "faz", "fbf", "fcf", "fecafoot", "fecofa", "fecofoot", "fef", "femafoot", "ffa", "fff", "ffm", "fgf", "fhf", "fif", "fifa", "figc", "fkf", "fmf", "fpf", "frf", "frmf", "fscg", "fsf", "fshf", "fss", "ftf", "fufa", "fvf", "gfa", "gff", "hff", "hkfa", "hns", "ifa", "jfa", "jff", "kfa", "kff", "knvb", "ksi", "lfa", "lff", "lfp", "lnfp", "mlsz", "nff", "nfs", "nzf", "ofa", "ofb", "ofc", "pff", "pssi", "pzpn", "qfa", "rbfa", "rfef", "rfs", "safa", "saff", "sfa", "sfv", "sfz", "svff", "tff", "ttfa", "uaefa", "uaf", "uefa", "ufa", "vff", "zifa"]);
const LEAGUE_COMPETITIONS = new Set(["acl", "afcon", "aff", "aleague", "asean", "bpi", "bpl", "bundesliga2", "cecafa", "cfl", "chan", "cosafa", "cpl", "csl", "epl", "euro", "fnl", "gpl", "hkpl", "hnl", "ileague", "isl", "jleague", "kleague", "kpl", "laliga", "laliga1", "laliga2", "league1", "liga1", "liga2", "liga3", "ligamx", "ligue1", "ligue2", "loi", "mfl", "mls", "msl", "mx", "nb", "nifl", "nlo", "nm", "nnl", "npfl", "npl", "nwfl", "nwsl", "pfl", "psl", "qsl", "rpl", "safc", "seriea", "serieb", "sleague", "spfl", "spl", "swpl", "tpl", "ucl", "uecl", "uel", "upl", "usl", "uslc", "uwcl", "uyl", "vpl", "wafcon", "waff", "wc", "wnl", "wpl", "wsl", "zpl", "zpsl", "we", "wk", "ligapro", "lpf", "ldf", "tt"]);
const LEAGUE_COUNTRY_LEAGUES = {
  zaf: ["psl", "betway", "mtn", "mtn8", "abc"], are: ["uae", "uaefa"], rom: ["frf", "liga1", "ii"], zar: ["psl", "betway", "mtn", "mtn8", "abc"], bul: ["bfu", "first"], tza: ["nbc"], zwe: ["psl"], ner: ["ligue"], tgo: ["championnat"], vnm: ["vleague"], phl: ["pfl"], brn: ["super"], mmr: ["national"], bgd: ["premier"], lka: ["sri"], btn: ["premier"], bgr: ["bfu", "first"],"ae": ["uae", "uaefa"], "al": ["fshf"], "alb": ["fshf"], "am": ["ffa"], "ar": ["afa"], "arg": ["afa"], "arm": ["ffa"], "at": ["ofb"], "au": ["aleague", "fa"], "aus": ["aleague", "fa"], "aut": ["ofb"], "az": ["affa"], "aze": ["affa"], "ba": ["nfs"], "bd": ["bpl"], "be": ["rbfa"], "bel": ["rbfa"], "bg": ["bfu"], "bh": ["bfa"], "bhr": ["bfa"], "bih": ["nfs"], "blr": ["abff"], "bo": ["fbf"], "bol": ["fbf"], "br": ["cbf", "seriea", "serieb"], "bra": ["cbf", "seriea", "serieb"], "bul": ["bfu"], "gam": ["gfa"], "bw": ["bpl", "fnb"], "bot": ["fnb"], "bwa": ["fnb"], "by": ["abff"], "ca": ["cpl"], "can": ["cpl", "league1"], "cgo": ["ligue1"], "chi": ["anfp"], "chn": ["cfa", "csl"], "civ": ["ligue1"], "cl": ["anfp"], "cn": ["cfa", "csl"], "co": ["fcf"], "cod": ["ligue1"], "col": ["fcf", "betplay"], "cro": ["hnl", "hns", "supersport", "nl"], "hrv": ["hnl", "supersport", "nl"], "cy": ["cfa"], "cyp": ["cfa"], "cz": ["facr", "fnl"], "cze": ["facr", "fnl"], "de": ["bundesliga2", "dfb", "dfl"], "den": ["3f", "dbu"], "dk": ["3f", "dbu"], "dz": ["ligue1"], "dza": ["ligue1"], "ec": ["fef", "ligapro"], "ecu": ["fef", "ligapro"], "ee": ["ejl"], "eg": ["epl"], "egy": ["epl"], "eng": ["efl", "epl", "fa", "wnl", "wsl"], "en": ["efl", "epl", "fa", "wnl", "wsl"], "es": ["laliga", "laliga2", "rfef"], "esp": ["laliga", "laliga2", "rfef"], "est": ["ejl"], "et": ["epl"], "fi": ["sfv"], "fin": ["sfv"], "fr": ["fff", "ligue1", "ligue2"], "fra": ["fff", "ligue1", "ligue2"], "gb": ["efl", "epl", "wnl", "wsl"], "ge": ["gff"], "geo": ["gff"], "ger": ["bundesliga2", "dfb", "dfl"], "gh": ["gpl", "betpawa"], "gha": ["gpl", "betpawa"], "gr": ["hff"], "gre": ["hff"], "hai": ["fhf"], "hkg": ["hkfa", "hkpl"], "hr": ["hnl", "hns", "supersport"], "hu": ["mlsz", "nb", "nb1", "otp"], "hun": ["mlsz", "nb", "nb1", "otp"], "id": ["bri", "liga1", "pssi"], "idn": ["bri", "liga1", "pssi"], "ie": ["fai", "loi"], "il": ["ifa"], "ind": ["aiff", "isl"], "iq": ["ifa"], "ir": ["ffa"], "irl": ["fai", "loi"], "irn": ["ffa"], "irq": ["ifa"], "is": ["isl", "ksi"], "isl": ["isl", "ksi"], "isr": ["ifa"], "it": ["figc", "seriea", "serieb", "tim", "ebay"], "ita": ["figc", "seriea", "serieb", "tim", "ebay"], "jam": ["jff"], "jo": ["jfa"], "jor": ["jfa"], "jp": ["jfa", "jleague", "j1", "j2", "we"], "jpn": ["jfa", "jleague", "j1", "j2", "j3", "we"], "kaz": ["kff", "kpl", "olimpbet"], "ke": ["fkf", "kpl"], "ken": ["fkf", "kpl"], "kor": ["kfa", "kleague", "wk"], "kr": ["kfa", "kleague", "wk"], "ksa": ["saff", "spl"], "kw": ["kfa"], "kwt": ["kfa"], "kz": ["kff", "kpl", "olimpbet"], "lb": ["lfa"], "lbn": ["lfa"], "lk": ["slc"], "lt": ["lff"], "ltu": ["lff"], "lu": ["bgl"], "lux": ["bgl"], "lv": ["lff"], "lva": ["lff"], "me": ["cfl", "fscg"], "mex": ["ligamx", "mx"], "mk": ["ffm"], "mkd": ["ffm"], "mlt": ["bov"], "mne": ["cfl", "fscg"], "mt": ["bov"], "mx": ["ligamx", "mx"], "my": ["fam", "msl"], "mys": ["fam", "msl"], "na": ["npl"], "ned": ["knvb"], "ng": ["nlo", "nnl", "npfl", "nwfl"], "nga": ["nlo", "nnl", "npfl", "nwfl"], "nir": ["ifa", "nifl"], "nl": ["knvb"], "no": ["nff", "obos"], "nor": ["nff", "obos"], "np": ["npl"], "nz": ["nzf"], "nzl": ["nzf"], "om": ["ofa"], "oma": ["ofa"], "par": ["apf"], "pe": ["fpf", "liga1"], "per": ["fpf", "liga1"], "ph": ["pfl"], "phi": ["pfl"], "pk": ["ppl"], "pl": ["pko", "pzpn"], "ple": ["pfa"], "pol": ["pko", "pzpn"], "por": ["bpi", "fpf"], "pt": ["bpi", "fpf"], "py": ["apf"], "qa": ["qfa", "qsl"], "qat": ["qfa", "qsl"], "ro": ["frf", "liga1"], "rou": ["frf", "liga1", "ii"], "rs": ["fss"], "rsa": ["psl", "betway", "mtn", "mtn8", "abc"], "ru": ["rfs", "rpl"], "rus": ["rfs", "rpl"], "rw": ["rpl"], "sa": ["npl", "psl", "saff", "spl"], "sco": ["sfa", "spfl", "spl", "swpl", "fa"], "se": ["svff", "obos"], "sen": ["ligue1"], "sg": ["fas", "spl"], "sgp": ["fas", "spl"], "sk": ["sfz"], "sn": ["ligue1"], "srb": ["fss"], "svk": ["sfz"], "swe": ["svff", "obos"], "syr": ["sfa"], "th": ["fat", "tpl"], "tha": ["fat", "tpl"], "tn": ["ligue1"], "tr": ["tff"], "tri": ["ttfa", "tt"], "tun": ["ligue1"], "tur": ["tff"], "ua": ["uaf", "upl", "vbet"], "uae": ["uae", "uaefa"], "ug": ["upl", "startimes"], "uga": ["upl", "startimes", "fufa"], "uk": ["efl", "epl", "wnl", "wsl"], "ukr": ["uaf", "upl", "vbet"], "uru": ["auf"], "us": ["mls", "nwsl", "usl", "uslc"], "usa": ["mls", "nwsl", "usl", "uslc"], "uy": ["auf"], "uz": ["ufa"], "uzb": ["ufa"], "ve": ["fvf"], "ven": ["fvf"], "vie": ["vff", "vpl"], "vn": ["vff", "vpl"], "wal": ["faw", "jd"], "za": ["psl", "betway", "mtn", "mtn8", "abc"], "zam": ["zpl", "mtn"], "zim": ["psl"], "zm": ["zpl", "mtn"], "zw": ["psl"], "tan": ["nbc"], "tz": ["nbc"], "alg": ["ligue1"], "ago": ["girabola"], "ang": ["girabola"], "pan": ["lpf"], "dom": ["ldf"]};
const LEAGUE_ASSOCIATION_COMPETITIONS = {"afc": ["acl"], "caf": ["afcon", "chan", "wafcon"], "concacaf": [], "conmebol": [], "dfb": [], "fa": ["wnl", "wsl"], "faw": [], "fifa": ["wc"], "fkf": [], "knvb": [], "ofb": [], "ofc": ["acl"], "uefa": ["euro", "ucl", "uecl", "uel", "uwcl", "uyl"]};
const LEAGUE_NAMED_PAIRS = new Set(["nb ii", "nb iii", "betway psl", "bri liga1", "cro supersport", "den 3f", "dstv psl", "eng sky", "hun otp", "irl sse", "ita tim", "kaz olimpbet", "laliga ea", "league1 bc", "ligue2 bkt", "lux bgl", "mlt bov", "mtn fa", "nor obos", "npl act", "npl nsw", "npl nt", "npl qld", "npl tas", "npl vic", "pko bp", "pol pko", "supersport hnl", "ukr vbet", "vbet upl", "wal jd", "rsa abc", "sa abc"]);
const LEAGUE_GENERIC_WORDS = new Set(["bank", "bet", "bowl", "challenge", "champions", "championship", "county", "cup", "district", "division", "elite", "first", "five", "football", "four", "friendly", "grand", "group", "international", "league", "level", "liga", "ligue", "men", "national", "nationwide", "next", "one", "open", "plate", "premier", "premiership", "pro", "regional", "round", "season", "second", "serie", "series", "shield", "soccer", "sport", "sports", "state", "super", "third", "three", "tier", "trophy", "two", "women", "youth", "expansion", "prva", "big", "top", "last", "stage", "phase", "class", "championnat", "castle", "play", "off", "offs", "playoff", "playoffs", "matchday", "match", "day", "week", "leg", "stars"]);
const LEAGUE_PARTICLES = new Set(["and", "bin", "da", "das", "de", "den", "der", "des", "di", "do", "dos", "du", "el", "het", "ibn", "la", "las", "le", "les", "los", "next", "of", "ten", "ter", "the", "van", "von"]);
// Coded fragment token in a league name, any case.
// Abbreviations, country codes, digit-suffix forms such
// as MLS1 and letter-digit divisions such as T1 count in
// any case, so case, a title filler or a digit suffix
// cannot turn a fragment join into a league name. Youth
// divisions and name particles do not count.
const leagueCodedToken = (tok) => {
  const low = tok.toLowerCase();
  if (LEAGUE_PARTICLES.has(low)) return false;
  if (/^[Uu](1[3-9]|2[0-4])$/.test(tok)) return false;
  if (LEAGUE_ABBREV.has(low) || LEAGUE_COUNTRY_CODES.has(low)
      || LEAGUE_DIGIT_TOKENS.has(low)) return true;
  const digitSuffix = /^([A-Za-z]{2,6})\d$/.exec(tok);
  if (digitSuffix
      && LEAGUE_ABBREV.has(digitSuffix[1].toLowerCase())) {
    return true;
  }
  return /^[A-Za-z]\d{1,3}$/.test(tok);
};
// Two coded tokens that belong together in one name:
// country and its league, association and its
// competition, or a named sponsor pair.
const leaguePairLawful = (a, b) => a === b ||
  LEAGUE_NAMED_PAIRS.has(a + ' ' + b)
  || (LEAGUE_COUNTRY_LEAGUES[a] || []).includes(b)
  || (LEAGUE_ASSOCIATION_COMPETITIONS[a] || []).includes(b);
// Forbidden identity or code phrase in a league name.
const leaguePhraseRefuse = (text, league = false) => {
  if (league && /[^\x20-\x7e\u00c0-\u024f\u0300-\u036f]/.test(text)) return true;
  if (/[\u200b\u200c\u200d\u2060\u00ad\ufeff\u180e\u034f\u061c\u200e\u200f\u202a\u202e\u2066\u2069\u17b4\u17b5\ufe00-\ufe0f\u2800\u3164\uffa0\u115f\u1160\p{Cf}]/u.test(text)) {
    return true;
  }
  const toks = codeTokens(text).map((t) => t.toLowerCase());
  if (/\bgeo:/i.test(text) || /[A-Za-z]+:(?![0-9])/.test(text)
      || (league && /[()]/.test(text))
      || toks.some((t) => ['javascript', 'vbscript',
        'foo', 'bar', 'baz', 'tes', 't09', 'qwerty', 'asdfgh', 'foobar', 'lorem', 'ipsum', 'acme', 'hosts', 'visitors', 'guest', 'guests', 'tba', 'anon', 'unnamed', 'pending', 'blank', 'opponent', 'dummy', 'placeholder', 'bazqux', 'sample', 'example', 'test', 'demo', 'examples', 'samples', 'dummies', 'placeholders', 'foobars', 'bazquxes', 'testing', 'tbd', 'unknown', 'anonymous', 'mock', 'stub', 'trial', 'fake', 'host', 'squad', 'winner', 'generic', 'default', 'null', 'void', 'testers', 'fakers', 'mockers', 'anons', 'acmes', 'testleague', 'fakeleague', 'acmeleague', 'bundesligatest', 'tester', 'dummyleague', 'mockleague', 'sampleleague', 'exampleleague', 'placeholderleague', 'foobarleague', 'loremleague', 'unknownleague', 'guestleague', 'hostleague', 'testersleague','dummies','noname','vacant','named','undecided','runner','up','contestant','other','someone','telegram','signal','champion','fictional','imaginary','bogus','simulated','virtual','fantasy','substitute','wildcard','opposition','smith','mocking','walkover','untitled','xi','cpu','entry','athletic','reserve','standin','w1','w2'].includes(t))
      || (league && toks.some((t) => ['data', 'chrome',
        'about', 'intent', 'market'].includes(t)))
      || ['qwerty', 'asdfgh', 'zxcvbn']
        .some((row) => toks.join('').includes(row))) return true;
  const targets = ['whatsapp', 'feelinglucky', 'sharecode',
    'sportybet', 'slot12', 'slottwelve', 'namedexception',
    'externaldispatch'];
  if (toks.some((t) => targets.includes(t))) return true;
  if (toks.some((a, i) => i + 1 < toks.length
    && [['share', 'code'], ['sporty', 'bet'], ['whats', 'app'],
      ['feeling', 'lucky'], ['slot', 'twelve'],
      ['named', 'exception'], ['external', 'dispatch']]
      .some(([x, y]) => a === x && toks[i + 1] === y))) {
    return true;
  }
  const compact = toks.join('');
  const collapsed = collapseRepeats(compact);
  if (targets.some((target) => {
    const folded = collapseRepeats(target);
    return [folded.length - 1, folded.length,
      folded.length + 1].some((width) => {
      for (let i = 0; i + width <= collapsed.length; i++) {
        if (editWithin(collapsed.slice(i, i + width),
            folded, 1)) return true;
      }
      return false;
    });
  })) return true;
  return targets.some((target) =>
    [target.length - 1, target.length, target.length + 1]
      .some((width) => {
        for (let i = 0; i + width <= compact.length; i++) {
          if (editWithin(compact.slice(i, i + width),
              target, 1)) return true;
        }
        return false;
      }));
};
// Honest league or competition name, abbreviations
// included. Coded tokens count in any case: at most two
// may join in one name, and two only as a named pair
// that belongs together. Three coded tokens, case
// joins, title-filler joins, digit-suffix joins and
// association or country beside another competition
// are fragment joins, never league names, and refuse.
const honestLeague = (text) => {
  if (typeof text !== 'string' || !text.trim()
      || text.length > 80) return false;
  if (leaguePhraseRefuse(text, true)) return false;
  let toks = codeTokens(text);
  if (toks.length >= 3 && /^\d+$/.test(toks[toks.length - 1])
      && /^\d+$/.test(toks[toks.length - 2])
      && toks[toks.length - 1].length === 2
      && toks[toks.length - 2].length <= 2
      && Number(toks[toks.length - 2]) < 24
      && Number(toks[toks.length - 1]) < 60
      && text.includes(':')) {
    toks = toks.slice(0, -2);
  }
  if (!toks.length || toks.length > 8
      || !toks.some((t) => /[A-Za-z]/.test(t))) return false;
  if (toks.length === 2 && toks[0].toLowerCase() === 'group'
      && /^[A-Za-z]$/.test(toks[1])) return true;
  const vowelWord = (w) => /[aeiouy]/i.test(w);
  if (!toks.every((tok, i) => {
    const low = tok.toLowerCase();
    if (LEAGUE_ABBREV.has(low)
        || LEAGUE_COUNTRY_CODES.has(low)
        || FRAGMENT_WORDS.has(low) || HONEST_LONG.has(low)
        || HONEST_SIX.has(low) || LEAGUE_DIGIT_TOKENS.has(low)
        || LEAGUE_PARTICLES.has(low) || LEAGUE_SPONSORS.has(low)
        || LEAGUE_GENERIC_WORDS.has(low)) return true;
    const digitSuffix = /^([A-Za-z]{2,6})\d$/.exec(tok);
    if (digitSuffix
        && LEAGUE_ABBREV.has(digitSuffix[1].toLowerCase())) {
      return true;
    }
    if (low === 'abc' && i + 1 < toks.length
        && toks[i + 1].toLowerCase() === 'motsepe') return true;
    if (tok.length === 1 && /^[A-Za-z]$/.test(tok)) {
      return i === 0 || ['serie','ligue','division',,
        'class','stage','phase','league','liga','lyga','a']
        .includes(toks[i - 1].toLowerCase())
        || (tok === 'I' && ['liga', 'serie', 'nb']
          .includes(toks[i - 1].toLowerCase()))
        || (tok === 's'
          && toks[i - 1].toLowerCase() === 'mcdonald')
        || (['A', 'K', 'J', 'I', 'S', 'V'].includes(tok)
          && i + 1 < toks.length && ['league', 'liga', 'lyga']
            .includes(toks[i + 1].toLowerCase()));
    }
    if (tok.length === 2 && /^[A-Za-z]+$/.test(tok)
        && !['de','la','le','el','da','do','di','of','in','on','at','st','fc','sc','ac','sv','cd','us','az','we','wk','tt','jd','mx','nb','ii','iii']
          .includes(tok.toLowerCase())) return false;
    if (tok.length >= 3 && isTitleWord(tok) && vowelWord(tok)
        && !sequenceWord(tok)) return true;
    if (/^(?:Mc[A-Z][a-z]+|Super[A-Z][a-z]+|[A-Z][a-z]+Liga|HaAl)$/.test(tok)
        && vowelWord(tok) && !sequenceWord(tok)) return true;
    if (/^[A-Z]+$/.test(tok) && tok.length >= 4
        && vowelWord(tok) && !sequenceWord(tok)) return true;
    if (/^[a-z]+$/.test(tok) && tok.length >= 4
        && vowelWord(tok) && !sequenceWord(tok)) return true;
    if (/^([Uu](1[3-9]|2[0-4])|\d+(st|nd|rd|th)|[A-Za-z]\d{1,3}|\d{1,3}[A-Za-z])$/
        .test(tok)) return true;
    if (/^\d+$/.test(tok)) {
      const prev = i > 0 ? toks[i - 1].toLowerCase() : '';
      if (/^(18|19|20)\d{2}$/.test(tok)) return true;
      if (tok.length === 2 && i > 0
          && /^(18|19|20)\d{2}$/.test(toks[i - 1])
          && Number(tok) === (Number(toks[i - 1]) + 1) % 100) {
        return true;
      }
      if (/^(18|19|20)\d{2}$/.test(tok) && i > 0
          && /^(18|19|20)\d{2}$/.test(toks[i - 1])
          && Number(tok) === Number(toks[i - 1]) + 1) {
        return true;
      }
      if (tok.length === 1) return true;
      if (tok.length <= 4 && tok.startsWith('0')
          && Number(tok) <= 99 && ['league', 'division', 'group',
            'round', 'tier', 'level', 'of', 'last', 'stage', 'phase',
            'class', 'matchday', 'match', 'day', 'week', 'leg'].includes(prev)) return true;
      if (tok.length <= 3 && ['under', 'league', 'division',
          'group', 'round', 'tier', 'level', 'liga', 'ligue',
          'serie', 'grupo', 'laliga', 'premier', 'of', 'last', 'stage', 'phase', 'class', 'matchday', 'match', 'day', 'week', 'leg'].includes(prev)) {
        return true;
      }
    }
    return false;
  })) return false;
  const singles = toks.map((t, i) => [t, i])
    .filter(([t]) => t.length === 1 && /^[A-Za-z]$/.test(t))
    .map(([, i]) => i);
  if (singles.length > 2) return false;
  if (singles.length === 2 && (singles[1] - singles[0] < 2
      || !toks.some((t) => t.length >= 3 && isTitleWord(t)))) {
    return false;
  }
  if (toks.length === 1 && toks[0].length === 1) return false;
  if (!toks.some((t) => t.length >= 2 && !/^\d+$/.test(t)
      && (!LEAGUE_COUNTRY_CODES.has(t.toLowerCase())
        || ['isl', 'mtn', 'usa', 'uae'].includes(t.toLowerCase()))
      && !/^[Uu](1[3-9]|2[0-4])$/.test(t))) return false;
  if ([['esp', 'la', 'liga'], ['es', 'la', 'liga']]
      .some((x) => x.length === toks.length && x.every((v, i) =>
        v === (toks[i] || '').toLowerCase()))) return true;
  let coded = toks.filter((t, i) => leagueCodedToken(t)
      || (t.toLowerCase() === 'abc' && i + 1 < toks.length
        && toks[i + 1].toLowerCase() === 'motsepe'))
    .map((t) => t.toLowerCase());
  const specific = toks.filter((t) => t.length >= 3
    && /^[A-Za-z]+$/.test(t)
    && !LEAGUE_GENERIC_WORDS.has(t.toLowerCase())
    && !LEAGUE_PARTICLES.has(t.toLowerCase())
    && !leagueCodedToken(t));
  if (!specific.length && !toks.some((t) =>
      LEAGUE_GENERIC_WORDS.has(t.toLowerCase()) && t.length >= 4)) {
    coded = toks.filter((t) => leagueCodedToken(t)
      || ['do', 'dr', 'de', 'la', 'el', 'le']
        .includes(t.toLowerCase()))
      .map((t) => t.toLowerCase());
  }
  const codedAt = toks.map((t, i) => [t, i])
    .filter(([t, i]) => leagueCodedToken(t)
      || (t.toLowerCase() === 'abc' && i + 1 < toks.length
        && toks[i + 1].toLowerCase() === 'motsepe'))
    .map(([, i]) => i);
  if (codedAt.length >= 2
      && toks.slice(codedAt[0] + 1, codedAt[codedAt.length - 1])
        .some((t) => t.length >= 3 && /^[A-Za-z]+$/.test(t)
          && !LEAGUE_GENERIC_WORDS.has(t.toLowerCase())
          && !LEAGUE_PARTICLES.has(t.toLowerCase())
          && !leagueCodedToken(t))) return false;
  if (codedAt.length >= 2
      && toks.slice(codedAt[0] + 1, codedAt[codedAt.length - 1])
        .some((t) => LEAGUE_GENERIC_WORDS.has(t.toLowerCase())
          && !['serie', 'division', 'liga', 'ligue', 'first',
            'second', 'expansion', 'prva']
            .includes(t.toLowerCase()))) return false;
  if (coded.length && toks.some((t) => t.length >= 2
      && !(t.toLowerCase() === 'abc' && toks.some((x) =>
        x.toLowerCase() === 'motsepe'))
      && t.length <= 3 && /^[A-Za-z]+$/.test(t)
      && !LEAGUE_GENERIC_WORDS.has(t.toLowerCase())
      && !LEAGUE_PARTICLES.has(t.toLowerCase())
      && !FRAGMENT_WORDS.has(t.toLowerCase())
      && !HONEST_LONG.has(t.toLowerCase())
      && !HONEST_SIX.has(t.toLowerCase())
      && !LEAGUE_SPONSORS.has(t.toLowerCase())
      && !leagueCodedToken(t))) return false;
  if (!coded.length && toks.length && toks.every((t) =>
      LEAGUE_GENERIC_WORDS.has(t.toLowerCase())
      || LEAGUE_PARTICLES.has(t.toLowerCase())
      || (t.length <= 3 && /^[A-Za-z]+$/.test(t)
        && !FRAGMENT_WORDS.has(t.toLowerCase())
        && !HONEST_LONG.has(t.toLowerCase())
        && !HONEST_SIX.has(t.toLowerCase())
        && !LEAGUE_SPONSORS.has(t.toLowerCase())))
      && toks.some((t) => t.length >= 2 && t.length <= 3
        && /^[A-Za-z]+$/.test(t)
        && !LEAGUE_GENERIC_WORDS.has(t.toLowerCase())
        && !LEAGUE_PARTICLES.has(t.toLowerCase())
        && !FRAGMENT_WORDS.has(t.toLowerCase())
        && !HONEST_LONG.has(t.toLowerCase())
        && !HONEST_SIX.has(t.toLowerCase())
        && !LEAGUE_SPONSORS.has(t.toLowerCase()))) return false;
  if (toks.filter((t) => t.length >= 4 && /^[A-Z]+$/.test(t)
      && vowelWord(t)
      && !LEAGUE_ABBREV.has(t.toLowerCase())
      && !LEAGUE_GENERIC_WORDS.has(t.toLowerCase())
      && !FRAGMENT_WORDS.has(t.toLowerCase())
      && !HONEST_LONG.has(t.toLowerCase())
      && !HONEST_SIX.has(t.toLowerCase()))
      .some((t, i, arr) => arr.length >= 2 || t.length >= 6)) {
    return false;
  }
  if (coded.length >= 3) {
    if (coded.length === 3 && (
        ((LEAGUE_COUNTRY_LEAGUES[coded[0]] || [])
          .includes(coded[1])
          && (LEAGUE_ASSOCIATION_COMPETITIONS[coded[1]] || [])
            .includes(coded[2]))
        || [['esp', 'laliga', 'ea'],
          ['cro', 'supersport', 'hnl'],
          ['hrv', 'supersport', 'hnl']]
          .some((x) => x.every((v, i) => v === coded[i]))
        || (leaguePairLawful(coded[0], coded[1])
          && LEAGUE_NAMED_PAIRS.has(coded[1] + ' ' + coded[2])))) {
      return true;
    }
    return false;
  }
  if (coded.length === 2
      && !leaguePairLawful(coded[0], coded[1])) return false;
  return true;
};
// League value carrying a coded fragment join or
// phrase. A dishonest league name with two or more
// coded tokens refuses the row outright, so scrubbing
// alone cannot let it mint, link, render or receipt.
const leagueRefuse = (text) => {
  if (typeof text !== 'string' || !text.trim()) return false;
  if (text.length > 80) return true;
  if (leaguePhraseRefuse(text, true)) return true;
  const toks = codeTokens(text);
  // Bundesliga beside a club suffix refuses in any order or
  // spacing, so inserted words cannot evade the fence. No
  // honest Bundesliga league name carries United or Rovers.
  const words = toks.filter((t) => !/^[0-9]+$/.test(t));
  const lower = words.map((t) => t.toLowerCase());
  if (lower.includes('bundesliga')
      && lower.some((t) => ['united', 'rovers', 'utd'].includes(t)))
    return true;
  // Glued league names refuse as one token, a kickoff word
  // inserted in the Group League fence refuses, and the
  // reversed two-word League Group refuses. Honest longer
  // names such as Group Stage Premier League and Champions
  // League Group Stage still serve.
  if (lower.some((t) => ['bundesligaunited', 'bundesligarovers',
        'unitedbundesliga', 'roversbundesliga', 'groupleague',
        'chatleague'].includes(t))) return true;
  if (lower.length === 2 && lower[0] === 'league'
      && lower[1] === 'group') return true;
  if (words.some((t, i) => ['group', 'chat'].includes(
        t.toLowerCase()) && i + 1 < words.length
      && words[i + 1].toLowerCase() === 'league')) return true;
  if (lower.some((t, i) => t === 'group' && lower[i + 1] === 'kickoff'
      && lower[i + 2] === 'league')) return true;
  if (toks.some((t) => t.toLowerCase() === 'bot')
      && !(toks[0] === 'BOT' && toks.length > 1
        && ['premier','first','premiership','league','division','fnb']
          .includes(toks[1].toLowerCase()))) return true;
  if (toks.length > 1 && toks[0].length === 1 && /^[A-Za-z]$/.test(toks[0])
      && !(['A','K','J','I','S','V'].includes(toks[0])
        && ['league','liga','lyga']
          .includes(toks[1].toLowerCase()))) return true;
  if (toks.length > 1 && ['wa','nb']
        .includes(toks[toks.length - 1].toLowerCase())
      && toks[0].toLowerCase() === 'bundesliga') return true;
  if (toks.length > 1 && toks[0].toLowerCase() === 'nb'
      && !['i','ii','iii']
        .includes(toks[1].toLowerCase())) return true;
  if (honestLeague(text)) return false;
  if (toks.some((t) => t.length === 2 && /^[A-Za-z]+$/.test(t)
      && !LEAGUE_ABBREV.has(t.toLowerCase())
      && !LEAGUE_COUNTRY_CODES.has(t.toLowerCase())
      && !LEAGUE_PARTICLES.has(t.toLowerCase())
      && !LEAGUE_SPONSORS.has(t.toLowerCase())
      && !LEAGUE_GENERIC_WORDS.has(t.toLowerCase()))) return true;
  if (toks.length > 1 && toks[toks.length - 1].length === 1
      && !['serie','ligue','division','group','class','stage',
        'phase','league','liga','lyga','a']
        .includes(toks[toks.length - 2].toLowerCase())
      && !(toks[toks.length - 1] === 'I'
        && ['liga', 'serie']
          .includes(toks[toks.length - 2].toLowerCase()))
      && !(toks[toks.length - 1] === 's'
        && toks[toks.length - 2].toLowerCase() === 'mcdonald'))
      return true;
  if (toks.some((t, i) => t.length === 1 && i > 0
      && !['serie','ligue','division','group','class','stage',
        'phase','league','liga','lyga','a']
        .includes(toks[i - 1].toLowerCase())
      && !(t === 'I' && ['liga','serie','nb']
        .includes(toks[i - 1].toLowerCase()))
      && !(t === 's' && toks[i - 1].toLowerCase() === 'mcdonald')
      && !(['A','K','J','I','S','V'].includes(t)
        && i + 1 < toks.length
        && ['league','liga','lyga']
          .includes(toks[i + 1].toLowerCase()))
      // A single digit that is the hour of a time in the league
      // text, as in Kickoff 9:05 League, is honest time text,
      // not a split code fragment.
      && !(/^[0-9]$/.test(t) && i + 1 < toks.length
        && /^[0-9]{2}$/.test(toks[i + 1])
        && text.includes(t + ':' + toks[i + 1])))) return true;
  if (toks.length > 1 && toks[0].length === 1
      && !(['A','K','J','I','S','V'].includes(toks[0])
        && ['league','liga','lyga']
          .includes(toks[1].toLowerCase()))) return true;
  if (toks.length > 1 && ['wa','nb']
        .includes(toks[toks.length - 1].toLowerCase())
      && toks[0].toLowerCase() === 'bundesliga') return true;
  if (toks.length > 1 && toks[0].toLowerCase() === 'nb'
      && !['i','ii','iii']
        .includes(toks[1].toLowerCase())) return true;
  if (toks.filter(leagueCodedToken).length >= 2) return true;
  if (toks.some(leagueCodedToken) && toks.some((t) =>
      !(t.toLowerCase() === 'abc' && toks.some((x) =>
        x.toLowerCase() === 'motsepe'))
      && t.length >= 2 && t.length <= 3 && /^[A-Za-z]+$/.test(t)
      && !LEAGUE_GENERIC_WORDS.has(t.toLowerCase())
      && !LEAGUE_PARTICLES.has(t.toLowerCase())
      && !FRAGMENT_WORDS.has(t.toLowerCase())
      && !HONEST_LONG.has(t.toLowerCase())
      && !HONEST_SIX.has(t.toLowerCase())
      && !LEAGUE_SPONSORS.has(t.toLowerCase())
      && !leagueCodedToken(t))) return true;
  if (toks.length && toks.every((t) =>
      LEAGUE_GENERIC_WORDS.has(t.toLowerCase())
      || LEAGUE_PARTICLES.has(t.toLowerCase())
      || leagueCodedToken(t)
      || (t.length <= 4 && /^[A-Za-z]+$/.test(t)
        && !FRAGMENT_WORDS.has(t.toLowerCase())
        && !HONEST_LONG.has(t.toLowerCase())
        && !HONEST_SIX.has(t.toLowerCase())
        && !LEAGUE_SPONSORS.has(t.toLowerCase())))
      && toks.some((t) => leagueCodedToken(t)
        || (t.length <= 4 && /^[A-Za-z]+$/.test(t)
          && !LEAGUE_GENERIC_WORDS.has(t.toLowerCase())
          && !LEAGUE_PARTICLES.has(t.toLowerCase())
          && !FRAGMENT_WORDS.has(t.toLowerCase())
          && !HONEST_LONG.has(t.toLowerCase())
          && !HONEST_SIX.has(t.toLowerCase())
          && !LEAGUE_SPONSORS.has(t.toLowerCase())))
      && !toks.some((t) => t.length >= 5 && /^[A-Za-z]+$/.test(t)
        && !LEAGUE_GENERIC_WORDS.has(t.toLowerCase()))) return true;
  if (toks.some((t) => t.length >= 6 && /^[A-Z]+$/.test(t)
      && !LEAGUE_ABBREV.has(t.toLowerCase())
      && !LEAGUE_GENERIC_WORDS.has(t.toLowerCase())
      && !FRAGMENT_WORDS.has(t.toLowerCase())
      && !HONEST_LONG.has(t.toLowerCase())
      && !HONEST_SIX.has(t.toLowerCase()))) return true;
  const specific = toks.filter((t) => t.length >= 3
    && /^[A-Za-z]+$/.test(t)
    && !LEAGUE_GENERIC_WORDS.has(t.toLowerCase())
    && !LEAGUE_PARTICLES.has(t.toLowerCase())
    && !leagueCodedToken(t));
  return !specific.length && toks.filter((t) =>
    leagueCodedToken(t)
    || ['do', 'dr', 'de', 'la', 'el', 'le']
      .includes(t.toLowerCase())).length >= 2;
};
const shortFragment = (tok) => tok.length >= 1 && tok.length <= 5
  && !/^(v|vs)$/i.test(tok)
  && !FRAGMENT_WORDS.has(tok.toLowerCase())
  && !HONEST_LONG.has(tok.toLowerCase())
  && !HONEST_SIX.has(tok.toLowerCase())
  && !CLUB_ABBREV.has(tok.toLowerCase())
  && !(tok.length >= 4 && isTitleWord(tok))
  && ((/[A-Za-z]/.test(tok) && tok.length >= 2)
    || (tok.length === 1 && /^\d$/.test(tok)));
const longSpaceCode = (text, leg = false, field = '') => {
  const folded = foldConfusables(String(text)).replace(/\b([A-Za-z])\.([A-Za-z])\./g, '$1$2');
  const toks = [...folded.matchAll(/[A-Za-z0-9]+/g)]
    .map((m) => [m[0], m.index, m.index + m[0].length]);
  for (let i = 0; i + 1 < toks.length; i++) {
    for (const [longTok, shortTok] of [[toks[i][0], toks[i + 1]],
        [toks[i + 1][0], toks[i]]]) {
      const [shortText, ss, se] = shortTok;
      if (/^([Uu](1[3-9]|2[0-4])|\d+(st|nd|rd|th)|1[xX]2|1[xX]|[xX]2)$/i
          .test(shortText)) continue;
      if (field === 'league' && /^[A-Za-z]\d$/.test(shortText)) continue;
      if (/^\d$/.test(shortText)
          && (!['fixture', 'ambiguous', 'missing', 'provider',
            'bookmaker', 'source', 'family', 'channel', 'level',
            'verdict'].includes(longTok.toLowerCase())
            || folded[ss - 1] === '.' || folded[se] === '.')) continue;
      if (longTok.length >= 6
          && (HONEST_LONG.has(longTok.toLowerCase())
            || HONEST_SIX.has(longTok.toLowerCase()))
          && shortFragment(shortText)
          && !(leg && /^[A-Za-z]+$/.test(shortText)
            && hasVowel(shortText) && !sequenceWord(shortText)
            && shortText.length >= 3
            && (isTitleWord(shortText)
              || shortText === shortText.toUpperCase()))) return true;
      if (['fixture', 'ambiguous', 'missing', 'provider', 'bookmaker',
          'source', 'family', 'channel', 'level', 'verdict']
          .includes(longTok.toLowerCase())
          && ((shortText.length === 1 && /^[A-Za-z]$/.test(shortText))
            || (/^\d+$/.test(shortText) && shortText.length >= 2))) {
        return true;
      }
      if (leg && shortText.length >= 2 && shortText.length <= 5
          && /[A-Za-z]/.test(shortText) && /\d/.test(shortText)
          && !FRAGMENT_WORDS.has(shortText.toLowerCase())
          && !HONEST_LONG.has(shortText.toLowerCase())
          && !HONEST_SIX.has(shortText.toLowerCase())
          && !CLUB_ABBREV.has(shortText.toLowerCase())
          && !/^([Uu](1[3-9]|2[0-4])|\d+(st|nd|rd|th)|1[xX]2|1[xX]|[xX]2|[A-Z]\d{2})$/i.test(shortText)
          && (/^([Uu](1[3-9]|2[0-4])|\d+(st|nd|rd|th)|1[xX]2|1[xX]|[xX]2)$/i.test(longTok)
            || FRAGMENT_WORDS.has(longTok.toLowerCase())
            || HONEST_LONG.has(longTok.toLowerCase())
            || HONEST_SIX.has(longTok.toLowerCase())
            || CLUB_ABBREV.has(longTok.toLowerCase())
            || (longTok.length >= 4 && isTitleWord(longTok))
            || /^[A-Za-z]{3,}$/.test(longTok))) {
        return true;
      }
    }
  }
  if (leg) {
    const fragShape = (q) => q.length >= 1 && q.length <= 5
      && !['v', 'vs'].includes(q.toLowerCase())
      && !FRAGMENT_WORDS.has(q.toLowerCase())
      && !HONEST_LONG.has(q.toLowerCase())
      && !HONEST_SIX.has(q.toLowerCase())
      && !CLUB_ABBREV.has(q.toLowerCase())
      && !(q.length >= 4 && isTitleWord(q) && hasVowel(q)
        && !sequenceWord(q))
      && !(q.length >= 3 && isTitleWord(q) && hasVowel(q)
        && !sequenceWord(q))
      && !(q.length >= 4 && /^[A-Za-z]+$/.test(q) && hasVowel(q)
        && !sequenceWord(q))
      && !/^([Uu](1[3-9]|2[0-4])|\d+(st|nd|rd|th)|1[xX]2|1[xX]|[xX]2)$/i.test(q);
    const words = toks.map((t) => t[0]);
    for (let i = 0; i + 1 < words.length; i++) {
      const a = words[i]; const b = words[i + 1];
      if (field === 'league' && (/^[A-Za-z]\d$/.test(a)
          || /^[A-Za-z]\d$/.test(b))) continue;
      if (fragShape(a) && fragShape(b)
          && (/\d/.test(a + b)
            || (/^[A-Za-z]+$/.test(a) && /^[A-Za-z]+$/.test(b)))) {
        return true;
      }
    }
  }
  return false;
};
const hyphenPairCode = (text) => {
  for (const m of foldConfusables(String(text))
      .match(/[A-Za-z0-9]+(?:[-_][A-Za-z0-9]+)+/g) || []) {
    const parts = m.split(/[-_]/);
    const honestPart = parts.some((q) => FRAGMENT_WORDS.has(q.toLowerCase())
      || HONEST_LONG.has(q.toLowerCase())
      || HONEST_SIX.has(q.toLowerCase())
      || CLUB_ABBREV.has(q.toLowerCase())
      || (q.length >= 6 && /^[A-Za-z]+$/.test(q)));
    if (honestPart && parts.some((q) => q.length >= 6
        && /^[A-Za-z]+$/.test(q)
        && (!hasVowel(q) || sequenceWord(q)))) return true;
    if (honestPart && parts.some((q) => q.length >= 2 && q.length <= 5
        && !(/^\d+$/.test(q) && Number(q) >= 13 && Number(q) <= 24
          && parts[0].toLowerCase() === 'under')
        && !FRAGMENT_WORDS.has(q.toLowerCase())
        && !HONEST_LONG.has(q.toLowerCase())
        && !HONEST_SIX.has(q.toLowerCase())
        && !CLUB_ABBREV.has(q.toLowerCase())
        && !(/^[A-Za-z]+$/.test(q) && hasVowel(q)
          && !sequenceWord(q) && q.length >= 4
          && q !== q.toUpperCase()))) return true;
  }
  return false;
};
const pairCode = (text) => {
  const toks = [];
  for (const raw of codeTokens(text)) {
    const parts = raw.split(/(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])/)
      .filter(Boolean);
    toks.push(...(parts.every((q) => q.length >= 3) ? parts : [raw]));
  }
  const pairToks = toks.filter(
    (t) => !['v', 'vs', 'x'].includes(t.toLowerCase()));
  const honest = (q) => FRAGMENT_WORDS.has(q.toLowerCase())
    || HONEST_LONG.has(q.toLowerCase()) || HONEST_SIX.has(q.toLowerCase())
    || CLUB_ABBREV.has(q.toLowerCase())
    || (q.length >= 6 && /^[A-Za-z]+$/.test(q))
    || (q.length >= 4 && isTitleWord(q));
  const short = (q) => !/^[A-Z]\d{2}$/.test(q)
    && !(q.length >= 2 && q.length <= 4 && /^[A-Z]+$/.test(q)
      && !sequenceWord(q)
      && !['qwerty', 'asdfgh', 'zxcvbn'].includes(q.toLowerCase()))
    && !['of', 'the', 'and', 'for', 'de', 'da', 'do', 'la', 'le',
      'el', 'van', 'von', 'der', 'den', 'ter', 'ten']
      .includes(q.toLowerCase())
    && q.length >= 2 && q.length <= 5
    && !FRAGMENT_WORDS.has(q.toLowerCase())
    && !HONEST_LONG.has(q.toLowerCase())
    && !HONEST_SIX.has(q.toLowerCase())
    && !CLUB_ABBREV.has(q.toLowerCase())
    && !(/^[A-Za-z]+$/.test(q) && hasVowel(q) && !sequenceWord(q)
      && ((q.length >= 2 && isTitleWord(q)) || q.length >= 4))
    && (/^[A-Za-z]+$/.test(q) || /^\d{3}$/.test(q));
  return pairToks.some((a, i) => i + 1 < pairToks.length
    && ((honest(a) && short(pairToks[i + 1]))
      || (short(a) && honest(pairToks[i + 1]))));
};
const builderShortfall = (text) => /^(pool exhausted at \d{1,3} lawful legs, never padded|live rebind left \d{1,3} lawful legs below target \d{1,2}|Featured slot 12 category not named yet; named exception row, never padded\.?)$/
  .test(String(text));

const LEG_STRUCT_FIELDS = new Set(['fixture', 'home', 'away', 'market',
  'league', 'outcome', 'selection', 'target_outcome', 'specifier']);
const digitSequenceLawful = (match, field) => {
  const groups = match.match(/\d+/g) || [];
  const chunks = match.match(/\D+/g) || [];
  const total = groups.reduce((n, g) => n + g.length, 0);
  const struct = LEG_STRUCT_FIELDS.has(field);
  if (chunks.length === 1 && (chunks[0] === '.' || chunks[0] === ',')) {
    const [whole, frac] = groups;
    if (['0', '00', '25', '5', '50', '75'].includes(frac)
        && (whole.length <= 2 || (whole === '100'
          && (frac === '0' || frac === '00')))) return true;
    return !struct && ((whole.length === 1 && frac.length === 2)
      || (whole === '0' && frac.length === 3));
  }
  if (struct) {
    if (field === 'specifier' && chunks.length === 1
        && chunks[0] === ':' && groups.length === 2
        && groups.every((g) => g.length <= 2)) return true;
    if (['fixture', 'home', 'away', 'league'].includes(field)
        && chunks.length === 1 && chunks[0] === ':'
        && groups.length === 2 && groups[0].length <= 2
        && groups[1].length === 2 && Number(groups[0]) < 24
        && Number(groups[1]) < 60) return true;
    if (field === 'league' && chunks.length === 1
        && (chunks[0] === '-' || chunks[0] === '/')
        && ((groups[0].length === 4 && groups[1].length === 2)
                     || (groups[0].length === 4 && groups[1].length === 4
                         && Number(groups[1]) === Number(groups[0]) + 1)
          || (groups[0].length === 2 && groups[1].length === 2
            && Number(groups[0]) >= 20))) return true;
    return chunks.length === 1 && (chunks[0] === '-' || chunks[0] === '/')
      && groups.every((g) => g.length === 1);
  }
  if (total < 4) return chunks.every((c) => c.length === 1);
  if (/^\d{4}-\d{2}(-\d{2})?$/.test(match)) return true;
  if (/^\d{4}-\d{4}$/.test(match)) return true;
  if (/^\d{4}\/\d{4}$/.test(match)) return true;
  if (/^\d{4}\/\d{2}\/\d{2}$/.test(match)) return true;
  if (/^\d{2}-\d{2}-\d{4}$/.test(match)) return true;
  if (/^\d+\.\d+\s*-\s*\d+\.\d+$/.test(match)) return true;
  if (/^\d{2}\/\d{2}\/\d{4}$/.test(match)) return true;
  if (/^\d+\.\d+-\d+\.\d+$/.test(match)) return true;
  if (new Set(chunks).size === 1 && [':', '/', '-'].includes(chunks[0])
      && groups.every((g) => g.length <= 2)) return true;
  if (chunks.length === 1 && (chunks[0] === '-' || chunks[0] === '/')
      && groups[0].length === 4 && groups[1].length === 2) return true;
  return false;
};
const digitSequenceCode = (text, field) => {
  let folded = foldConfusables(String(text))
    .replace(/\b(?:\d{1,2}\s+)?(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec|January|February|March|April|June|July|August|September|October|November|December)\s+\d{1,2}(?:,?\s+\d{4})?\b/gi, ' odds ');
  if (!LEG_STRUCT_FIELDS.has(field)) {
    folded = folded.replace(/\b\d+(?:\.\d+)?\s*(?:%|percent\b)/gi, ' odds ');
    folded = folded.replace(/\b[WDL]\d\b/g, ' odds ')
      .replace(/\b\d+\s+wins\s+from\s+\d+\b/gi, ' odds ');
  }
  return [...folded.matchAll(/(?<![A-Za-z0-9])\d+(?:\s*[.,:;/_+\-=~'|\\]+\s*\d+)+(?![A-Za-z0-9])/g)]
    .some((m) => !digitSequenceLawful(m[0], field));
};
const scrubDigitSequences = (text, field) => {
  let folded = foldConfusables(String(text));
  if (!LEG_STRUCT_FIELDS.has(field)) {
    folded = folded.replace(/\b\d+(?:\.\d+)?\s*(?:%|percent\b)/gi, ' odds ');
    folded = folded.replace(/\b[WDL]\d\b/g, ' odds ')
      .replace(/\b\d+\s+wins\s+from\s+\d+\b/gi, ' odds ')
      .replace(/(?<![\d.])\d-\d(?![\d.])/g, ' odds ')
      .replace(/\b[WDL]{3,}\b/g, ' odds ')
      .replace(/\bform\s+(?:[WDL]\s+){2,}[WDL]\b/gi, ' odds ')
      .replace(/\b\d+\s+wins?,?\s+\d+\s+draws?,?\s+\d+\s+loss(?:es)?\b/gi, ' odds ')
      .replace(/\b\d+\s+from\s+\d+\b/gi, ' odds ')
      .replace(/\bin\s+\d+\s+of\s+last\s+\d+\b/gi, ' odds ')
      .replace(/\bin\s+last\s+\d+\b/gi, ' odds ');
  }
  if (field === 'league') {
    if (honestLeague(text)) return 'odds';
    folded = folded.trim().replace(
      /^(?:[A-Za-z]\d{1,3}|(?:League|Division|Group|Round|Tier|Level)[\s-]+\d{1,3})$/i,
      'odds');
  }
  if (field === 'specifier') {
    folded = folded.trim().replace(/^(?:(?:total|hcp)=[+-]?\d{1,2}(?:\.(?:0|00|25|5|50|75))?|hcp=\d{1,2}:\d{1,2})$/i, 'odds');
  }
  folded = folded.replace(/\b\d{1,2}:\d{2}\b/g, ' odds ')
    .replace(/\b(?:\d{1,2}\s+)?(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec|January|February|March|April|June|July|August|September|October|November|December)\s+\d{1,2}(?:,?\s+\d{4})?\b/gi, ' odds ')
    .replace(/\b\d{1,2}\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec|January|February|March|April|June|July|August|September|October|November|December)\s+\d{4}\b/gi, ' odds ');
  return folded.replace(/(?<![A-Za-z0-9])\d+(?:\s*[.,:;/_+\-=~'|\\]+\s*\d+)+(?![A-Za-z0-9])/g,
    (m) => (digitSequenceLawful(m, field) ? ' odds ' : m));
};
const longSuffixCode = (text, underscore = false) => {
  const re = underscore ? /[A-Za-z0-9]+(?:[-_][A-Za-z0-9]+)+/g
    : /[A-Za-z0-9]+(?:-[A-Za-z0-9]+)+/g;
  for (const m of foldConfusables(String(text)).match(re) || []) {
    const parts = m.split(/[-_]/);
    if (parts.some((q) => q.length >= 6
        && (HONEST_LONG.has(q.toLowerCase())
          || HONEST_SIX.has(q.toLowerCase())))
      && parts.some((q) => q.length >= 1 && q.length <= 5
        && !FRAGMENT_WORDS.has(q.toLowerCase())
        && !HONEST_LONG.has(q.toLowerCase())
        && !HONEST_SIX.has(q.toLowerCase())
        && !CLUB_ABBREV.has(q.toLowerCase())
        && !(q.length === 1 && /^[A-Za-z]$/.test(q) && hasVowel(q))
        && !titleHonest(q))) return true;
  }
  return false;
};
const honestSide = (w) => FRAGMENT_WORDS.has(w.toLowerCase())
  || HONEST_LONG.has(w.toLowerCase()) || HONEST_SIX.has(w.toLowerCase())
  || CLUB_ABBREV.has(w.toLowerCase())
  || (w.length >= 4 && isTitleWord(w) && hasVowel(w)
    && !sequenceWord(w))
  || (w.length >= 4 && /^[A-Za-z]+$/.test(w) && hasVowel(w)
    && !sequenceWord(w))
  || /^([Uu](1[3-9]|2[0-4])|\d+(st|nd|rd|th)|1[xX]2|1[xX]|[xX]2)$/i.test(w);
const splitCodeIn = (rawToks, rowCode, unknown, titleExempt,
  pairOnly = false, padded = false) => {
  const toks = rawToks.filter((t) => t.length <= 5
    && !/^(v|vs)$/i.test(t)
    && !(titleExempt && /^\d$/.test(t)));
  const allAbbrev = rawToks.length >= 3 && rawToks.every((t) =>
    /^(v|vs)$/i.test(t) || CLUB_ABBREV.has(t.toLowerCase())
    || (t.length >= 2 && t.length <= 4 && /^[A-Z]+$/.test(t)));
  const row = String(rowCode || '').toUpperCase();
  for (let i = 0; i < toks.length; i++) {
    const stack = [[i, '', 0, false, 0, 0, false, false, 0, 0]];
    while (stack.length) {
      const [j, joined, count, exempt, abbrev, letterDigit, paddedExempt, honestAny, substantive, capsAbbrev] = stack.pop();
      if (j >= toks.length || j > i + 7) continue;
      stack.push([j + 1, joined, count, exempt, abbrev, letterDigit, paddedExempt, honestAny, substantive, capsAbbrev]);
      const frag = toks[j];
      if (frag.length > 5 || joined.length + frag.length > (padded ? 12 : 6)) {
        continue;
      }
      const next = joined + frag;
      const nextAbbrev = abbrev
        + (CLUB_ABBREV.has(frag.toLowerCase()) ? 1 : 0);
      const nextLetterDigit = letterDigit
        + (/^([A-Za-z][0-9]{1,2}|[0-9]{2,4})$/.test(frag) ? 1 : 0);
      const paddedNextExempt = paddedExempt || /^\d$/.test(frag)
        || (titleExempt && (CLUB_ABBREV.has(frag.toLowerCase())
          || CLUB_ABBREV.has(joined.toLowerCase())
          || (frag.length >= 3 && isTitleWord(frag) && hasVowel(frag)
            && !sequenceWord(frag))
          || (joined.length >= 3 && isTitleWord(joined)
            && hasVowel(joined) && !sequenceWord(joined))
          || titleHonest(frag) || titleHonest(joined)
          || (joined.length === 1 && /^[A-Za-z]$/.test(joined)
            && hasVowel(joined))))
        || ((FRAGMENT_WORDS.has(frag.toLowerCase())
          || HONEST_LONG.has(frag.toLowerCase())
          || HONEST_SIX.has(frag.toLowerCase()))
          && (FRAGMENT_WORDS.has(joined.toLowerCase())
            || HONEST_LONG.has(joined.toLowerCase())
            || HONEST_SIX.has(joined.toLowerCase())))
        || (titleExempt && ((/^\d{2}$/.test(frag)
            && joined.length >= 4 && isTitleWord(joined))
          || (/^\d{2}$/.test(joined)
            && frag.length >= 4 && isTitleWord(frag))
          || (/^([Uu](1[3-9]|2[0-4])|\d+(st|nd|rd|th)|1[xX]2|1[xX]|[xX]2)$/i.test(frag) && honestSide(joined))
          || (/^([Uu](1[3-9]|2[0-4])|\d+(st|nd|rd|th)|1[xX]2|1[xX]|[xX]2)$/i.test(joined) && honestSide(frag))))
        || (titleExempt && isTitleWord(frag)
          && (FRAGMENT_WORDS.has(frag.toLowerCase())
            || HONEST_LONG.has(frag.toLowerCase())
            || CLUB_ABBREV.has(frag.toLowerCase())
            || ['west', 'ham', 'man', 'city', 'aston', 'villa', 'leeds',
              'inter', 'milan', 'porto', 'braga', 'gent', 'genk', 'lens',
              'roma', 'nice', 'koln', 'ahli', 'nassr', 'mainz', 'ajax', 'legia', 'lech', 'poznan',
              'zenit', 'sofia', 'hove']
              .includes(frag.toLowerCase())));
      const nextExempt = exempt || (!unknown
        && (((titleExempt && (titleHonest(frag) || titleHonest(joined)
            || CLUB_ABBREV.has(joined.toLowerCase())
            || CLUB_ABBREV.has(frag.toLowerCase())
            || (frag.length >= 3 && isTitleWord(frag) && hasVowel(frag)
              && !sequenceWord(frag) && joined.length >= 3
              && isTitleWord(joined) && hasVowel(joined)
              && !sequenceWord(joined))))
          || (/^([Uu](1[3-9]|2[0-4])|\d+(st|nd|rd|th)|1[xX]2|1[xX]|[xX]2)$/i.test(frag) && honestSide(joined))
          || (/^([Uu](1[3-9]|2[0-4])|\d+(st|nd|rd|th)|1[xX]2|1[xX]|[xX]2)$/i.test(joined) && honestSide(frag))
          || (titleExempt && frag.length >= 4 && isTitleWord(frag))
          || (FRAGMENT_WORDS.has(frag.toLowerCase())
            && !(padded && ['not', 'race', 'title', 'sharp', 'event',
              'after', 'proof', 'bonus', 'terms', 'empty', 'today',
              'shown', 'ships', 'code', 'link', 'invalid', 'recorded']
              .includes(frag.toLowerCase()))))));
      const nextHonest = honestAny || FRAGMENT_WORDS.has(frag.toLowerCase())
        || HONEST_LONG.has(frag.toLowerCase())
        || HONEST_SIX.has(frag.toLowerCase())
        || (frag.length >= 4 && isTitleWord(frag));
      const fragSubstantive = frag.length >= 3
        && /^[A-Za-z]+$/.test(frag) && hasVowel(frag)
        && !sequenceWord(frag)
        && !['qwerty', 'asdfgh', 'zxcvbn']
          .includes(frag.toLowerCase())
        && (frag === frag.toLowerCase() || isTitleWord(frag)
          || FRAGMENT_WORDS.has(frag.toLowerCase())
          || HONEST_LONG.has(frag.toLowerCase())
          || HONEST_SIX.has(frag.toLowerCase()));
      const nextSubstantive = substantive + (fragSubstantive ? 1 : 0);
      const fragCapsAbbrev = (frag.length >= 2 && frag.length <= 4
          && /^[A-Z]+$/.test(frag))
        || CLUB_ABBREV.has(frag.toLowerCase());
      const nextCapsAbbrev = capsAbbrev + (fragCapsAbbrev ? 1 : 0);
      const honestJoin = titleExempt && nextSubstantive >= 1
        && nextSubstantive + nextCapsAbbrev >= count + 1
        && nextCapsAbbrev !== count + 1;
      if ((next.length === 6 || (padded && next.length >= 7 && (count === 1 || !nextHonest))) && count >= 1
        && (!pairOnly || count === 1)
        && !HONEST_SIX.has(next.toLowerCase())
        && !HONEST_JOINS.has(next.toLowerCase())
        && !HONEST_PADDED_JOINS.has(next.toLowerCase())
        && !honestJoin
        && (!(next.length === 6 ? nextExempt : paddedNextExempt)
          || (titleExempt && allAbbrev && count + 1 >= 3
            && nextSubstantive === 0
            && nextCapsAbbrev === count + 1))
        && (nextAbbrev !== count + 1
          || (titleExempt && allAbbrev && count + 1 >= 3
            && nextSubstantive === 0))
        && !(titleExempt && !unknown
          && nextAbbrev + nextLetterDigit === count + 1
          && !(allAbbrev && count + 1 >= 3
            && nextSubstantive === 0))) return true;
      if (next.length < (padded ? 12 : 6)) {
        stack.push([j + 1, next, count + 1, nextExempt, nextAbbrev,
          nextLetterDigit, paddedNextExempt, nextHonest,
          nextSubstantive, nextCapsAbbrev]);
      }
    }
  }
  return false;
};
const wholeCodeIn = (toks, rowCode, unknown, titleExempt) => {
  const row = String(rowCode || '').toUpperCase();
  return toks.some((tok) => (tok.length === 6
      || (tok.length > 6 && (/\d/.test(tok)
        || /[A-Z0-9]{6}/.test(tok)
        || (!titleExempt
          && !HONEST_LONG.has(tok.toLowerCase())
          && !HONEST_SIX.has(tok.toLowerCase())))))
    && (unknown
      ? (/\d/.test(tok) || tok === tok.toUpperCase()
        || tok === tok.toLowerCase()
        || !HONEST_SIX.has(tok.toLowerCase()))
      : !HONEST_SIX.has(tok.toLowerCase())
        && !HONEST_LONG.has(tok.toLowerCase())
        && (!titleExempt || /\d/.test(tok)
          || !/^[A-Za-z]+$/.test(tok) || !hasVowel(tok)
          || sequenceWord(tok)
          || ['qwerty', 'asdfgh', 'zxcvbn']
            .includes(tok.toLowerCase())
          || !(tok === tok.toUpperCase()
            || tok === tok.toLowerCase() || isTitleWord(tok)))));
};
const TOP_KNOWN = new Set(['key', 'category', 'name', 'status',
  'type', 'section', 'slot', 'source_key', 'sourceKey', 'row_id',
  'rowId', 'legs', 'legs_count', 'legsCount', 'target_legs',
  'targetLegs', 'combined_odds', 'combinedOdds', 'joint_hit_prob',
  'jointHitProb', 'slip_ev', 'slipEv', 'booking_code',
  'booking_codes', 'bookingCode', 'bookingCodes', 'code', 'loadUrl',
  'load_url', 'loadURL', 'url', 'link', 'href', 'booking_link',
  'sportybet_link', 'sportyBetLink', 'sportybetLink', 'shareCode',
  'share_code', 'share_url', 'booking_url', 'booking_eligible',
  'guidance', 'shortfall_reason', 'shortfallReason', 'shortfall',
  'id', 'slug', 'source', 'channel', 'product', 'origin', 'title',
  'kind', 'delivery', 'label', 'presentation_html', 'family', 'source', 'channel', 'audit_status', 'audit_verdict',
  'evidence_verdict', 'provider', 'bookmaker', 'xg_source',
  'sharp_source', 'level', 'arbiter_winner', 'arbiter_reason',
  'narrative_summary', 'probability_label', 'motivation_signal',
  'devig_method', 'literal_tier', 'sharp_reason', 'date', 'board_date', 'home', 'away', 'kickoff', 'kickoff_iso', 'kickoff_wat', 'generation_id', 'generationId']);
const LEG_KNOWN = new Set(['event_id', 'eventId', 'fixture', 'home',
  'away', 'league', 'kickoff_iso', 'kickoff_wat', 'kickoff', 'level',
  'family', 'channel', 'provider', 'bookmaker', 'date', 'board_date',
  'presentation_html', 'market_family', 'market', 'outcome', 'selection',
  'specifier', 'bookie_odds', 'odds', 'model_prob', 'confidence',
  'confidence_calibrated', 'c_hat', 'raw_prob', 'p_model',
  'p_model_pct', 'p_win', 'data_tier', 'thin_data', 'thin_flag',
  'is_thin_data', 'is_main_run', 'is_senior', 'senior_eligible',
  'audit_status', 'audit_verdict', 'evidence_verdict',
  'league_over15_rate', 'combined_xg', 'xg_sample_matches',
  'xg_source', 'engine_exact_match', 'oracle_prob', 'goat_prob',
  'sharp_record', 'oracle_pick', 'goat_pick', 'arbiter_scores',
  'arbiter_winner', 'arbiter_reason', 'is_signed_arbiter',
  'signed_arbiter', 'arbiter_final', 'signed_final', 'source',
  'is_simulated', 'simulated', 'simulated_reality',
  'data_completeness', 'story_strength', 'exact_identity',
  'coherence_gap', 'calibrated_ev', 'devig_prob', 'sharp_source',
  'sharp_captured_at', 'implied_probability', 'implied_prob',
  'lower_bound_ev', 'lb_ev', 'weaker_engine_prob',
  'goat_tier_preference', 'story_disagreement', 'story_disagrees',
  'goal_verifier', 'engine_selfcheck', 'evidence_audit',
  'sharp_market_odds', 'sharp_odds', 'no_bet', 'prob', 'ev',
  '_main_stamp_present', '_thin_stamp_present', 'devig_method',
  'devig_valid', 'fair_odds', 'historical_repetition_frequency',
  'literal_tier', 'motivation_signal', 'narrative_summary',
  'probability_label', 'sharp_reason', 'streak_priced_in',
  'reason', 'repetition_rate', 'repetition_frequency',]);
const SHARP_KNOWN = new Set(['event_id', 'eventId', 'provider',
  'bookmaker', 'captured_at', 'kickoff', 'market', 'specifier',
  'active', 'outcomes', 'declared_partition', 'target_outcome',
  'source', 'captured', 'sharp_source']);
const SCORE_KNOWN = new Set(['Oracle', 'GOAT', 'oracle', 'goat',
  'data', 'audit', 'coherence', 'ev', 'story', 'identity', 'prob',
  'parts']);
const VERIFIER_KNOWN = new Set(['evidence_audit', 'verdict',
  'audit_verdict', 'status', 'action', 'swap_target_audit',
  'evidence_audit_verdict', 'agreement', 'agree']);
const GUIDANCE_KNOWN = new Set(['singles_stake_pct',
  'accumulator_stake_pct', 'bonus_adjusted_ev']);
const KNOWN_BY_CTX = { top: TOP_KNOWN, leg: LEG_KNOWN,
  sharp: SHARP_KNOWN, scores: SCORE_KNOWN, verifier: VERIFIER_KNOWN,
  guidance: GUIDANCE_KNOWN };
const CONTAINER_CTX = { legs: 'leg', guidance: 'guidance',
  sharp_record: 'sharp', sharp_odds: 'odds',
  sharp_market_odds: 'odds', oracle_pick: 'leg', goat_pick: 'leg',
  arbiter_scores: 'scores', goal_verifier: 'verifier',
  engine_selfcheck: 'verifier', evidence_audit: 'verifier',
  swap_target_audit: 'verifier', agreement: 'verifier',
  parts: 'scores', outcomes: 'outcomes',
  declared_partition: 'freeArray' };
const LEG_FREE = new Set(['fixture', 'market', 'outcome',
  'selection', 'specifier', 'home', 'away', 'league',
  'target_outcome', 'reason']);
const STRICT_FREE = new Set(['family', 'source', 'channel', 'audit_status',
  'audit_verdict', 'evidence_verdict', 'provider', 'bookmaker',
  'xg_source', 'sharp_source', 'level', 'arbiter_winner',
  'arbiter_reason', 'bonus_adjusted_ev', 'presentation_html',
  'narrative_summary', 'probability_label', 'motivation_signal',
  'devig_method', 'literal_tier', 'sharp_reason',
  'shortfall_reason', 'date', 'board_date', 'home', 'away',
  'shortfallReason', 'shortfall', 'kickoff', 'kickoff_iso', 'kickoff_wat']);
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
const classifyCodeRefuse = (slip, rowCode) => {
  const unknownToks = [];
  const freeTexts = [];
  let nodes = 0;
  const ancestors = new Set();
  const walk = (v, ctx, depth) => {
    if (++nodes > 3000 || depth > 20) return true;
    if (typeof v === 'string' && (ctx === 'unknown'
        || ctx === 'freeArray') && longSuffixCode(v, true)) return true;
    if (typeof v === 'string' || typeof v === 'number') {
      if (ctx === 'unknown') unknownToks.push(...codeTokens(v));
      else if (ctx === 'freeArray') {
        freeTexts.push({ text: String(v), leg: true, field: 'reason' });
      }
      return unknownToks.length > 6000;
    }
    if (!v || typeof v !== 'object') return false;
    if (ancestors.has(v)) return true;
    ancestors.add(v);
    try {
      if (Array.isArray(v)) {
        if (v.length > 3000) return true;
        if (ctx === 'freeArray'
            && v.some((x) => typeof x === 'boolean')) return true;
        return v.some((x) => walk(x, ctx, depth + 1));
      }
      for (const k in v) {
        if (++nodes > 3000) return true;
        if (!Object.prototype.hasOwnProperty.call(v, k)) continue;
        const x = v[k];
        if ((k === 'generation_id' || k === 'generationId')
            && (typeof x === 'boolean' || (typeof x === 'string'
              && !/^(g1|\d{4}-\d{2}-\d{2}-(?:early|main|late)-\d{6}-[0-9a-f]{8}|[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}|[0-9A-HJKMNP-TV-Z]{26})$/.test(x)
              && (/(?<![A-Za-z])(?:(?:signal|telegram|whatsapp|feeling|lucky|viber|skype|imo|discord|messenger)(?:only|channel|app|s|signal|telegram|whatsapp|feeling|lucky|viber|skype|imo|discord|messenger)?|(?:only|via|channel|app)(?:signal|telegram|whatsapp|feeling|lucky|viber|skype|imo|discord|messenger))(?![A-Za-z])/i.test(x) || hyphenPairCode(x)
              || codeTokens(x).some((tok) => tok.length >= 3
                && /^[A-Za-z]+$/.test(tok) && /[A-Z]/.test(tok))
              || codeTokens(x).some((tok) => tok.length >= 6
                && /\d/.test(tok) && /[A-Z]/.test(tok))
              || codeTokens(x).some((tok) => /[A-Za-z]/.test(tok)
                && /\d/.test(tok) && !/^[0-9a-f]{8}$/.test(tok)
                && tok !== 'g1')
              || codeTokens(x).filter((tok) => tok.length >= 2
                  && !['v', 'vs', 'x', 'versus', 'at', 'and', 'the',
                    'against', 'gen', 'g1', 'early', 'main', 'late', 'board',
                    'date'].includes(tok.toLowerCase()))
                .some((tok, i, toks) => i + 1 < toks.length
                  && ((/^[A-Za-z]{2,}$/.test(tok)
                    && !['gen', 'early', 'main', 'late', 'board', 'date']
                      .includes(tok.toLowerCase())
                    && /^\d{2,}$/.test(toks[i + 1]))
                  || (/^\d{2,}$/.test(tok)
                    && /^[A-Za-z]{2,}$/.test(toks[i + 1])
                    && !['gen', 'early', 'main', 'late', 'board', 'date']
                      .includes(toks[i + 1].toLowerCase())))))))) return true;
        const known0 = KNOWN_BY_CTX[ctx];
        if (['bookingCode', 'booking_code_alias', 'alias_code'].includes(k)
            && x !== null && x !== undefined && x !== ''
            && x !== rowCode) return true;
        const shortToks = typeof x === 'string' ? codeTokens(x) : [];
        const shortVal = (typeof x === 'boolean'
            && (STRICT_FREE.has(k) || !known0 || !known0.has(k)))
          || (Array.isArray(x) && x.some((el) =>
            typeof el === 'boolean' || Array.isArray(el)
            || typeof el === 'number'
            || (typeof el === 'string' && codeTokens(el).length === 1
              && codeTokens(el)[0].length >= 1
              && codeTokens(el)[0].length <= 5
              && !FRAGMENT_WORDS.has(codeTokens(el)[0].toLowerCase())
              && !HONEST_LONG.has(codeTokens(el)[0].toLowerCase())
              && !HONEST_SIX.has(codeTokens(el)[0].toLowerCase())
              && !CLUB_ABBREV.has(codeTokens(el)[0].toLowerCase())
              && !titleHonest(codeTokens(el)[0]))))
          || typeof x === 'number'
          || (shortToks.length === 1 && shortToks[0].length >= 1
            && shortToks[0].length <= 5
            && !FRAGMENT_WORDS.has(shortToks[0].toLowerCase())
            && !HONEST_LONG.has(shortToks[0].toLowerCase())
            && !HONEST_SIX.has(shortToks[0].toLowerCase())
            && !CLUB_ABBREV.has(shortToks[0].toLowerCase())
            && !titleHonest(shortToks[0])
            && !/^([Uu](1[3-9]|2[0-4])|\d+(st|nd|rd|th)|1[xX]2|1[xX]|[xX]2|alert1)$/i.test(shortToks[0]));
        if (shortVal && !(k === 'literal_tier'
            && ['A', 'B'].includes(x)) && (STRICT_FREE.has(k)
            || ['fixture', 'market', 'outcome', 'selection',
              'target_outcome', 'home', 'away'].includes(k)
            || (typeof x === 'boolean' && ctx === 'outcomes')
            || (!['structural', 'outcomes', 'odds'].includes(ctx)
              && (!known0 || !known0.has(k))
              && !['booking_code', 'code', 'shareCode', 'share_code']
                .includes(k)))) return true;
        if (typeof x === 'number' && k !== 'bonus_adjusted_ev'
            && (STRICT_FREE.has(k)
              || ['fixture', 'market', 'outcome', 'selection',
                'target_outcome', 'home', 'away', 'league']
                .includes(k))) return true;
        if (HONEST_LONG.has(foldConfusables(k).toLowerCase())
            && (!known0 || !known0.has(k))
            && (typeof x === 'number'
              || (typeof x === 'string' && codeTokens(x).some((tok) =>
                shortFragment(tok) || (tok.length >= 1 && tok.length <= 5
                  && !FRAGMENT_WORDS.has(tok.toLowerCase())
                  && !HONEST_LONG.has(tok.toLowerCase())
                  && !HONEST_SIX.has(tok.toLowerCase())
                  && !CLUB_ABBREV.has(tok.toLowerCase())
                  && !(tok.length >= 4 && isTitleWord(tok)))))
              || (Array.isArray(x) && x.some((el) =>
                typeof el === 'number'
                || (typeof el === 'string' && codeTokens(el).some((tok) =>
                  tok.length >= 1 && tok.length <= 5
                  && !FRAGMENT_WORDS.has(tok.toLowerCase())
                  && !HONEST_LONG.has(tok.toLowerCase())
                  && !HONEST_SIX.has(tok.toLowerCase())
                  && !CLUB_ABBREV.has(tok.toLowerCase()))))))) return true;
        if (longSuffixCode(k, !known0 || !known0.has(k)) || (typeof x === 'string'
            && !(k === 'league' && honestLeague(x))
            && longSuffixCode(x, true)
            && (ctx === 'unknown' || !known0 || !known0.has(k)
              || LEG_FREE.has(k) || STRICT_FREE.has(k)
              || /link|url|href|share/i.test(k)))) return true;
        if (ctx === 'unknown') {
          unknownToks.push(...codeTokens(k));
          if (walk(x, 'unknown', depth + 1)) return true;
          continue;
        }
        if (ctx === 'outcomes' || ctx === 'odds') {
          freeTexts.push({ text: k, leg: true, field: 'reason' });
          if (walk(x, 'structural', depth + 1)) return true;
          continue;
        }
        if (CONTAINER_CTX[k] && x && typeof x === 'object') {
          if (walk(x, CONTAINER_CTX[k], depth + 1)) return true;
          continue;
        }
        const known = KNOWN_BY_CTX[ctx];
        if (known && typeof x === 'string'
            && (LEG_FREE.has(k) || STRICT_FREE.has(k))) {
          if (LEG_FREE.has(k)) freeTexts.push({ text: x, leg: true, field: k });
          else freeTexts.push({ text: x, leg: false, field: k,
            reason: k.startsWith('shortfall') });
          continue;
        }
        if (known && known.has(k)) {
          if (typeof x === 'string' && LEG_FREE.has(k)) {
            freeTexts.push({ text: x, leg: true, field: k });
          } else if (typeof x === 'string' && STRICT_FREE.has(k)) {
            freeTexts.push({ text: x, leg: false, field: k,
              reason: k.startsWith('shortfall') });
          } else if (x && typeof x === 'object'
            && walk(x, ['booking_codes', 'bookingCodes',
              'singles_stake_pct', 'accumulator_stake_pct']
              .includes(k) ? 'structural' : 'unknown',
              depth + 1)) return true;
          continue;
        }
        unknownToks.push(...codeTokens(k));
        if (walk(x, 'unknown', depth + 1)) return true;
      }
      return false;
    } finally {
      ancestors.delete(v);
    }
  };
  if (walk(slip, 'top', 0)) return true;
  const unknownDigits = unknownToks.filter((t) => /^\d+$/.test(t));
  if (unknownDigits.length >= 2
      && unknownDigits.reduce((n, t) => n + t.length, 0) >= 4) return true;
  if (wholeCodeIn(unknownToks, rowCode, true, false)
    || splitCodeIn(unknownToks, rowCode, true, false, false, true)) return true;
  const legToks = [];
  const strictToks = [];
  for (const entry of freeTexts) {
    if (entry.reason && builderShortfall(entry.text)) continue;
    if (entry.reason && slip.key === 'slot12_pending_category'
        && entry.text.toLowerCase().match(/[a-z0-9]+/g)
          ?.every((w) => ['featured', 'slot', '12', 'category',
            'not', 'named', 'yet', 'exception', 'row', 'never', 'awaiting', 'waiting', 'for', 'name', 'pending', 'a', 'the', 'naming', 'awaited', 'to', 'be',
            'padded'].includes(w))) continue;
    if (entry.reason && entry.text.length > 500) return true;
    if (entry.text.length > 2000) return true;
    if (!entry.leg && /^\d{4}-\d{2}-\d{2}([T ]\d{2}:\d{2}(:\d{2}(\.\d+)?)?([+-]\d{2}:?\d{2}|Z)?)?$/.test(entry.text)) continue;
    if (digitSequenceCode(entry.text, entry.field)) return true;
    entry.text = scrubDigitSequences(entry.text, entry.field);
    if (longSpaceCode(entry.text, entry.leg, entry.field)
        || hyphenPairCode(entry.text)) return true;
    if (['fixture', 'home', 'away', 'market', 'league', 'outcome',
        'selection', 'target_outcome', 'reason'].includes(entry.field)
        && pairCode(entry.text)) return true;
    const toks = codeTokens(entry.text);
    if (toks.length > 200) return true;
    for (let ti = 0; ti < toks.length; ti++) {
      const tok = toks[ti];
      if (entry.field === 'specifier' && /^[A-Za-z]+$/.test(tok)
          && tok !== 'odds') return true;
      if (/^0(st|nd|rd|th)$/i.test(tok)) return true;
      const ordinal = /^(\d+)(st|nd|rd|th)$/i.exec(tok);
      if (LEG_STRUCT_FIELDS.has(entry.field) && ordinal
          && Number(ordinal[1]) > 4) return true;
      if (/[A-Za-z]/.test(tok) && /\d/.test(tok)
          && tok.toLowerCase() !== 'alert1'
          && !/^([Uu](1[3-9]|2[0-4])|\d+(st|nd|rd|th)|1[xX]2|1[xX]|[xX]2)$/i.test(tok)
          && !(entry.field === 'league' && /^([A-Za-z]\d{1,3}|\d{1,3}[A-Za-z])$/.test(tok))
          && !(['fixture', 'home', 'away'].includes(entry.field)
            && /^[A-Z]\d{2}$/.test(tok))
          && !(['fixture', 'home', 'away', 'league'].includes(entry.field)
            && /^[A-Za-z]\d$/.test(tok))) return true;
      if (/^\d+$/.test(tok)
          && ['market', 'outcome', 'selection', 'target_outcome']
            .includes(entry.field) && Number(tok) > 20) return true;
      if (/^\d+$/.test(tok)
          && ['fixture', 'home', 'away'].includes(entry.field)
          && tok.length >= 2
          && !/^(0\d|96|(18|19|20)\d{2})$/.test(tok)
          && !(Number(tok) >= 13 && Number(tok) <= 24 && ti > 0
            && toks[ti - 1].toLowerCase() === 'under')) return true;
      if (/^\d+$/.test(tok) && entry.field === 'league'
          && tok.length >= 2
          && !/^(18|19|20)\d{2}$/.test(tok)
          && !(ti > 0 && (tok.length <= 3
            || (tok.length <= 4 && tok.startsWith('0')
              && Number(tok) <= 99))
            && ['under', 'league', 'division', 'group', 'round',
              'tier', 'level', 'of', 'last', 'stage', 'phase',
              'class'].includes(
              toks[ti - 1].toLowerCase()))) return true;
    }
    if (toks.length === 1 && !(entry.field === 'specifier'
        && (/^\d+$/.test(toks[0]) || toks[0] === 'odds'))
        && toks[0].length >= 1 && toks[0].length <= 5
        && !FRAGMENT_WORDS.has(toks[0].toLowerCase())
        && !HONEST_LONG.has(toks[0].toLowerCase())
        && !HONEST_SIX.has(toks[0].toLowerCase())
        && !CLUB_ABBREV.has(toks[0].toLowerCase())
        && !titleHonest(toks[0])
        && !/^([Uu](1[3-9]|2[0-4])|\d+(st|nd|rd|th)|1[xX]2|1[xX]|[xX]2|alert1)$/i.test(toks[0])
        && !(entry.field === 'literal_tier' && ['A', 'B'].includes(toks[0]))
        && !(['fixture', 'home', 'away', 'league'].includes(entry.field)
          && /^([A-Za-z]\d|[A-Z]\d{2})$/.test(toks[0]))) {
      return true;
    }
    if (!entry.leg || entry.field === 'reason') {
      const digitToks = toks.filter((t) => /^\d+$/.test(t));
      if (digitToks.length >= 2
          && digitToks.reduce((n, t) => n + t.length, 0) >= 4) {
        return true;
      }
    }
    if (wholeCodeIn(toks, rowCode, false, entry.leg)
      || splitCodeIn(toks, rowCode, false, entry.leg, false, true)) return true;
    if (entry.leg) legToks.push(...toks);
    else strictToks.push(...toks.filter((tok) => tok.length >= 2
      && tok.length <= 5 && !/^\d+$/.test(tok)
      && !FRAGMENT_WORDS.has(tok.toLowerCase())
      && !HONEST_LONG.has(tok.toLowerCase())
      && !HONEST_SIX.has(tok.toLowerCase())));
  }
  if (splitCodeIn(strictToks, rowCode, false, false, false, true)) {
    return true;
  }
  return splitCodeIn([...unknownToks, ...legToks,
    ...freeTexts.filter((e) => !e.leg && !(e.reason && builderShortfall(e.text)) && !/^\d{4}-\d{2}-\d{2}([T ]\d{2}:\d{2}(:\d{2}(\.\d+)?)?([+-]\d{2}:?\d{2}|Z)?)?$/.test(e.text))
      .flatMap((e) => codeTokens(scrubDigitSequences(e.text, e.field)))]
    .filter((t) => !/^\d$/.test(t) && !/^(v|vs)$/i.test(t)), rowCode, false, true);
};
const legTextValid = (v) => typeof v === 'string' && v.trim()
  && v.length <= 240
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
const structuralRefuse = (slip) => {
  try {
    const g = slip && slip.guidance;
    if (g && typeof g === 'object' && !Array.isArray(g)) {
      for (const k of ['singles_stake_pct', 'accumulator_stake_pct']) {
        const v = g[k];
        const vals = Array.isArray(v) ? v : [v];
        if (v !== undefined && v !== null
          && vals.some((x) => !Number.isFinite(x) || x < 0 || x > 100)) {
          return true;
        }
      }
    }
    const containers = new Set(['guidance', 'sharp_record',
      'oracle_pick', 'goat_pick', 'arbiter_scores', 'goal_verifier',
      'engine_selfcheck', 'evidence_audit']);
    const codeKeys = new Set(['booking_code', 'code', 'booking_codes',
      'bookingCodes', 'key', 'category', 'name', 'status', 'type',
      'section', 'source_key', 'sourceKey', 'row_id', 'rowId']);
    const honestUpper = new Set(['SUPPORTED', 'WEAKLY', 'STRONG',
      'BOLTON', 'OXFORD', 'FULHAM', 'PALACE', 'UNITED', 'MADRID',
      'CELTIC', 'WOLVES', 'FOREST', 'HEARTS', 'GALAXY', 'MUNICH', 'FOTMOB', 'ORACLE',
      'SENIOR', 'JUNIOR', 'TOTALS']);
    const seen = new Set();
    const walk = (v, depth, parent) => {
      if (!v || typeof v !== 'object' || depth > 20 || seen.has(v)) {
        return false;
      }
      seen.add(v);
      for (const k in v) {
        if (!Object.prototype.hasOwnProperty.call(v, k)) continue;
        const x = v[k];
        if (containers.has(k) && x !== undefined && x !== null
          && (typeof x !== 'object' || Array.isArray(x))) return true;
        if (typeof x === 'string' && x.length > 5000
          && !['presentation_html', 'presentationHtml'].includes(k)) {
          return true;
        }
        if (['generation_id', 'generationId'].includes(k)
          && typeof x === 'string' && x
          && !/^(g1|\d{4}-\d{2}-\d{2}-(early|main|late)-\d{6}-[0-9a-f]{8}|[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}|[0-9A-HJKMNP-TV-Z]{26})$/.test(x)
          && (x.length > 64 || x.trim().split(/\s+/).length > 8)) {
          return true;
        }
        if (typeof x === 'string' && !codeKeys.has(k)
          && !codeKeys.has(parent)
          && !(k === 'league' && honestLeague(x))) {
          const folded = foldConfusables(x).toUpperCase();
          if (/^[A-Z0-9]{6}$/.test(folded)
            && (/\d/.test(folded) || !honestUpper.has(folded))
            && !(['fixture', 'home', 'away', 'league', 'market',
              'outcome', 'selection'].includes(k)
              && /^[A-Za-z]+$/.test(x) && hasVowel(x)
              && !sequenceWord(x)
              && !['qwerty', 'asdfgh', 'zxcvbn']
                .includes(x.toLowerCase()))) {
            return true;
          }
          const compact = folded.replace(/[^A-Z0-9]/g, '');
          if (compact.length >= 6
            && ((/\d/.test(compact) && /[A-Z]/.test(compact))
            || /^\d{6}$/.test(compact)
            || (/[A-Z]{6}/.test(compact) && !honestUpper.has(compact)))
            && !['declared_partition', 'partition', 'outcomes', 'markets']
            .includes(parent)
          && !['fixture', 'market', 'outcome', 'selection',
              'shortfall_reason', 'shortfallReason', 'presentation_html',
              'home', 'away', 'league', 'reason', 'target_outcome',
            'target_market', 'family', 'source', 'channel',
            'audit_status', 'audit_verdict', 'evidence_verdict',
            'provider', 'bookmaker', 'xg_source', 'sharp_source',
            'level', 'arbiter_winner', 'arbiter_reason',
            'bonus_adjusted_ev', 'narrative_summary',
            'probability_label', 'motivation_signal', 'devig_method',
            'literal_tier', 'sharp_reason', 'sportybet_link', 'sportyBetLink',
            'sportybetLink', 'booking_link', 'loadUrl', 'load_url',
            'loadURL', 'url', 'link', 'href', 'share_url',
            'booking_url', 'shareCode', 'share_code', 'event_id', 'eventId',
              'sharp_captured_at', 'captured_at', 'kickoff', 'kickoff_iso',
              'kickoff_wat', 'board_date', 'date', 'generation_id',
              'generationId', 'specifier',...['target_legs','joint_hit_prob','slip_ev','bookingCode','bookingCodes','loadURL','booking_link','sportybet_link','sportyBetLink','share_url','booking_url','sportybetLink','targetLegs','jointHitProb','slipEv']].includes(k)) return true;
        }
        if (depth === 0 && ['id', 'slug', 'source', 'channel', 'product',
          'origin', 'title', 'kind', 'delivery', 'label', 'name',
          'category', 'key', 'status', 'type', 'section', 'source_key',
          'sourceKey', 'row_id', 'rowId'].includes(k)
          && x !== undefined && x !== null && typeof x !== 'string') return true;
        if (['presentation_html', 'presentationHtml', 'presentation',
          'html', 'render_html', 'markup', 'display_html'].includes(k)
          && x !== undefined && x !== null
          && (typeof x !== 'string'
            || /&#x?[0-9a-f]+;?/i.test(x))) return true;
        if (k === 'specifier' && x !== undefined && x !== null
          && typeof x !== 'string') return true;
        if (k === 'section' && x !== undefined && x !== null
          && (typeof x !== 'string' || x !== x.trim())) return true;
        if (depth === 1 && ['key', 'category', 'row_id', 'rowId',
            'source_key', 'sourceKey'].includes(k)
            && typeof x === 'string' && x !== x.trim()) return true;
        if ((k === 'event_id' || k === 'eventId') && x !== undefined
          && x !== null && typeof x !== 'string') return true;
        if ((k === 'event_id' || k === 'eventId')
          && typeof x === 'string' && x
          && !/^sr:match:\d+$/.test(x)
          && !/^[a-z]\d+$/.test(x) && !/^[a-z]{2,3}\d{3,}$/.test(x)) return true;
        if (['sharp_captured_at', 'captured_at', 'kickoff', 'kickoff_iso',
          'kickoff_wat'].includes(k) && typeof x === 'string' && x
          && !/^\d{4}-\d{2}-\d{2}([T ]\d{2}:\d{2}(:\d{2}(\.\d+)?)?([+-]\d{2}:?\d{2}|Z)?)?$/.test(x)) {
          return true;
        }
        if (['fixture', 'market', 'outcome', 'selection'].includes(k)
          && typeof x === 'string'
          && /[\u0530-\u058F\u10A0-\u10FF\u13A0-\u13FF\uAB70-\uABBF\u1400-\u167F\u2FFF-\uFFFF]/.test(x)) {
          return true;
        }
        if (typeof x === 'number') {
          if (!Number.isFinite(x) || Math.abs(x) >= 100000) return true;
          if (['p_win', 'raw_prob', 'implied_probability',
            'confidence_calibrated', 'p_model_pct', 'weaker_engine_prob',
            'coherence_gap', 'story_strength', 'data_completeness',
            'league_over15_rate', 'repetition_rate',
            'historical_repetition_frequency'].includes(k)
            && (x < 0 || x > 100)) return true;
          if (k === 'fair_odds' && (x < 0 || x > 1000)) return true;
          if (k.endsWith('_ev') && Math.abs(x) > 10) return true;
          if (['combined_odds', 'combinedOdds'].includes(k)
            && x > 10000) return true;
          if (['odds', 'bookie_odds'].includes(k) && x > 1000) {
            return true;
          }
          if (['legs_count', 'legsCount', 'target_legs',
            'targetLegs'].includes(k)
            && (!Number.isInteger(x) || x < 0 || x > 50)) return true;
          if (['slip_ev', 'slipEv', 'ev', 'calibrated_ev',
            'lower_bound_ev', 'lb_ev'].includes(k)
            && Math.abs(x) > 10) return true;
          if (['joint_hit_prob', 'jointHitProb'].includes(k)
            && (x < 0 || x > 100)) return true;
          if (k === 'combined_xg' && (x < 0 || x > 20)) {
            return true;
          }
          if (['confidence', 'c_hat', 'oracle_prob', 'goat_prob',
            'model_prob', 'devig_prob', 'prob', 'oracle', 'goat']
            .includes(k) && (x < 0 || x > 100)) return true;
          if (['specifier', 'outcome'].includes(k) && x > 1000) {
            return true;
          }
        }
        if (['confidence', 'c_hat', 'oracle_prob', 'combined_odds',
          'combinedOdds', 'legs_count', 'legsCount', 'target_legs',
          'targetLegs', 'slip_ev', 'slipEv', 'joint_hit_prob',
          'jointHitProb', 'combined_xg', 'ev', 'p_win', 'raw_prob',
          'fair_odds', 'model_prob', 'odds', 'bookie_odds'].includes(k)
          && x !== undefined && x !== null
          && typeof x !== 'number') return true;
        if (walk(x, depth + 1, k)) return true;
      }
      return false;
    };
    if (slip && slip.code && slip.booking_code
      && slip.code !== slip.booking_code) return true;
    return walk(slip, 0);
  } catch { return true; }
};
const IDENTITY_FRAGMENT_PAIRS = [['whats', 'app'], ['what', 'sapp'],
  ['slot', 'twelve'], ['named', 'exception'],
  ['external', 'dispatch'], ['feeling', 'lucky'],
  ['share', 'code'], ['sporty', 'bet']];
const fragmentMatches = (word, part) => word === part
  || (word.length >= 3 && part.startsWith(word))
  || (part === 'app' && word === 'ap')
  || (word.length >= 3 && editWithin(word, part, 1));
const IDENTITY_TARGETS_JOINED = ['whatsapp', 'slottwelve', 'slot12',
  'namedexception', 'externaldispatch', 'feelinglucky',
  'sharecode', 'sportybet'];
// Collapse repeated letters: whaaaats and appp read as
// whats and ap, so extra repeats cannot break a fragment.
const collapseRepeats = (word) => {
  let out = '';
  for (const c of word) {
    if (!out || out[out.length - 1] !== c) out += c;
  }
  return out;
};
const IDENTITY_TARGETS_COLLAPSED = IDENTITY_TARGETS_JOINED
  .map(collapseRepeats);
const IDENTITY_PAIRS_COLLAPSED = IDENTITY_FRAGMENT_PAIRS
  .map(([a, b]) => [collapseRepeats(a), collapseRepeats(b)]);
// Candidate fragment of a forbidden identity. A word is
// collected when it matches a pair half, when it is any
// substring of a joined target of at least two letters
// (one and two letter split points and middle pieces such
// as fe, eling and on), when it is a single letter at
// either end of a target, or when its repeat-collapsed
// form does any of these. Collection alone refuses
// nothing; a pair or triple must still join to a target
// within one edit.
const isIdentityFragment = (word) => {
  const collapsed = collapseRepeats(word);
  return word === 'ing'
    || IDENTITY_FRAGMENT_PAIRS.some(([a, b]) =>
      fragmentMatches(word, a) || fragmentMatches(word, b))
    || IDENTITY_PAIRS_COLLAPSED.some(([a, b]) =>
      fragmentMatches(collapsed, a)
      || fragmentMatches(collapsed, b))
    || IDENTITY_TARGETS_JOINED.some((target, i) =>
      (word.length >= 2 && target.includes(word))
      || (collapsed.length >= 2
        && IDENTITY_TARGETS_COLLAPSED[i].includes(collapsed))
      || (word.length === 1 && target.includes(word)));
};
const fragmentPairClaim = (a, b) => {
  for (const [p1, p2] of IDENTITY_FRAGMENT_PAIRS) {
    for (const [x, y] of [[a, b], [b, a]]) {
      if (x.length + y.length >= 3 && p1.startsWith(x)
          && p2.startsWith(y)) return true;
    }
  }
  const ca = collapseRepeats(a);
  const cb = collapseRepeats(b);
  // A single letter piece must join exactly: x beside a
  // whole whatsapp target is an honest initial, not a
  // split claim, while f beside eelinglucky joins
  // exactly and refuses.
  if (Math.min(ca.length, cb.length) === 1) {
    return IDENTITY_TARGETS_COLLAPSED.includes(ca + cb)
      || IDENTITY_TARGETS_COLLAPSED.includes(cb + ca);
  }
  return IDENTITY_FRAGMENT_PAIRS.some(
    ([p1, p2]) => (fragmentMatches(a, p1)
        && fragmentMatches(b, p2))
      || (fragmentMatches(a, p2) && fragmentMatches(b, p1)))
    || IDENTITY_PAIRS_COLLAPSED.some(
      ([p1, p2]) => (fragmentMatches(ca, p1)
          && fragmentMatches(cb, p2))
        || (fragmentMatches(ca, p2)
          && fragmentMatches(cb, p1)))
    || [a + b, b + a].some((joined) =>
      IDENTITY_TARGETS_JOINED.some((target) =>
        Math.abs(joined.length - target.length) <= 1
        && editWithin(joined, target, 1)))
    || [ca + cb, cb + ca].some((joined) =>
      IDENTITY_TARGETS_COLLAPSED.some((target) =>
        Math.abs(joined.length - target.length) <= 1
        && editWithin(joined, target, 1)));
};
// Any number of fragments, in collected order, joining to
// a target repeat-collapsed within one edit. Bounded
// dynamic programming over target position, edits used
// and pieces used, so four-way, six-way and filler
// separated splits refuse the same way pairs and triples
// do, and a long fragment list cannot make it slow.
const fragmentSequenceClaimOrdered = (fragments) => {
  const collapsed = fragments.map(collapseRepeats);
  return IDENTITY_TARGETS_COLLAPSED.some((target) => {
    let states = new Set(['0,0,0']);
    for (const frag of collapsed) {
      const nxt = new Set(states);
      for (const state of states) {
        const [pos, edits, pieces] = state.split(',').map(Number);
        for (const k of [frag.length - 1, frag.length,
            frag.length + 1]) {
          if (k < 0 || pos + k > target.length) continue;
          const sub = target.slice(pos, pos + k);
          let cost;
          if (sub === frag) cost = 0;
          else if (edits === 0 && frag.length >= 2
              && editWithin(frag, sub, 1)) cost = 1;
          else continue;
          nxt.add([pos + k, edits + cost,
            Math.min(2, pieces + 1)].join(','));
        }
      }
      states = nxt;
      for (const state of states) {
        const [pos, edits, pieces] = state.split(',').map(Number);
        if (pieces >= 2
            && edits + (target.length - pos) <= 1) return true;
      }
    }
    return false;
  });
};
// A split read backwards across rows spells the same
// forbidden identity, so the reversed list is checked too.
const fragmentSequenceClaim = (fragments) =>
  fragmentSequenceClaimOrdered(fragments)
  || fragmentSequenceClaimOrdered([...fragments].reverse());
// Row keys whose fragments join to a target in order.
// Same bounded programming, carrying the union of rows in
// every witness reaching each state, so every row
// carrying a piece of a cross-row split is marked.
const fragmentSequenceRowsOrdered = (fragments) => {
  const marked = new Set();
  for (const target of IDENTITY_TARGETS_COLLAPSED) {
    let states = new Map([['0,0,0', new Set()]]);
    for (const [word, , key] of fragments) {
      const frag = collapseRepeats(word);
      const nxt = new Map([...states].map(
        ([state, rows]) => [state, new Set(rows)]));
      for (const [state, rows] of states) {
        const [pos, edits, pieces] = state.split(',').map(Number);
        for (const k of [frag.length - 1, frag.length,
            frag.length + 1]) {
          if (k < 0 || pos + k > target.length) continue;
          const sub = target.slice(pos, pos + k);
          let cost;
          if (sub === frag) cost = 0;
          else if (edits === 0 && frag.length >= 2
              && editWithin(frag, sub, 1)) cost = 1;
          else continue;
          const nextState = [pos + k, edits + cost,
            Math.min(2, pieces + 1)].join(',');
          if (!nxt.has(nextState)) nxt.set(nextState, new Set());
          rows.forEach((r) => nxt.get(nextState).add(r));
          nxt.get(nextState).add(key);
        }
      }
      states = nxt;
      for (const [state, rows] of states) {
        const [pos, edits, pieces] = state.split(',').map(Number);
        if (pieces >= 2
            && edits + (target.length - pos) <= 1) {
          rows.forEach((r) => marked.add(r));
        }
      }
    }
  }
  return marked;
};
const fragmentSequenceRows = (fragments) => new Set([
  ...fragmentSequenceRowsOrdered(fragments),
  ...fragmentSequenceRowsOrdered([...fragments].reverse())]);
const shuffledDp = (words) => {
  let claim = false; const witnesses = new Set();
  for (const target of IDENTITY_TARGETS_COLLAPSED) {
    const transitions = new Map();
    for (const word of words) {
      if (word.length > target.length + 1) continue;
      for (let pos = 0; pos < target.length; pos++) {
        for (const k of [word.length - 1, word.length,
            word.length + 1]) {
          if (k < 1 || pos + k > target.length) continue;
          const sub = target.slice(pos, pos + k);
          let cost;
          if (sub === word) cost = 0;
          else if (word.length >= 2
              && editWithin(word, sub, 1)) cost = 1;
          else continue;
          if (!transitions.has(pos)) transitions.set(pos, []);
          transitions.get(pos).push([k, word, cost]);
        }
      }
    }
    const states = new Map([['0,0,0', new Set([''])]]);
    for (let pos = 0; pos <= target.length; pos++) {
      for (const [state, wits] of [...states]) {
        const [p, edits, pieces] = state.split(',').map(Number);
        if (p !== pos) continue;
        if (pieces >= 2 && edits + (target.length - pos) <= 1) {
          claim = true; wits.forEach((w) => witnesses.add(w));
        }
        for (const [k, word, cost] of transitions.get(pos) || []) {
          if (edits + cost > 1) continue;
          const nextState = [pos + k, edits + cost,
            Math.min(2, pieces + 1)].join(',');
          if (!states.has(nextState)) states.set(nextState, new Set());
          const bucket = states.get(nextState);
          for (const wit of wits) {
            if (bucket.size < 64) {
              bucket.add(wit ? wit + ',' + word : word);
            }
          }
        }
      }
    }
    for (const [state, wits] of states) {
      const [p, edits, pieces] = state.split(',').map(Number);
      if (pieces >= 2 && edits + (target.length - p) <= 1) {
        claim = true; wits.forEach((w) => witnesses.add(w));
      }
    }
  }
  return [claim, witnesses];
};
const fragmentShuffledClaim = (fragments) => {
  const counts = new Map();
  for (const frag of fragments) {
    const word = collapseRepeats(frag);
    counts.set(word, (counts.get(word) || 0) + 1);
  }
  const [claim, witnesses] = shuffledDp([...counts.keys()]);
  return claim && [...witnesses].some((wit) =>
    wit.split(',').every((w) => counts.get(w) >= 1));
};
const fragmentShuffledRows = (fragments) => {
  const counts = new Map();
  const rowsByWord = new Map();
  for (const [word, , key] of fragments) {
    const collapsed = collapseRepeats(word);
    counts.set(collapsed, (counts.get(collapsed) || 0) + 1);
    if (!rowsByWord.has(collapsed)) {
      rowsByWord.set(collapsed, new Set());
    }
    rowsByWord.get(collapsed).add(key);
  }
  const [claim, witnesses] = shuffledDp([...counts.keys()]);
  const marked = new Set();
  if (claim) {
    for (const wit of witnesses) {
      for (const word of wit.split(',')) {
        (rowsByWord.get(word) || []).forEach((k) => marked.add(k));
      }
    }
  }
  return marked;
};
const crossSegmentIdentity = (slip) => {
  if (slip && slip.key === 'slot12_pending_category') return false;
  const fragments = [];
  const uniqueFragments = new Set();
  let overCap = false;
  let wordsSeen = 0;
  const collect = (v, depth = 0, parent = null) => {
    if (depth > 20 || overCap) return;
    if (typeof v === 'string') {
      if (v.length > 20000) { overCap = true; return; }
      if (['narrative_summary', 'shortfall_reason',
          'shortfallReason', 'reason', 'name', 'title', 'label']
          .includes(parent)) {
        for (const d of v.match(/(?<![A-Za-z0-9])(?:12|[12])(?![A-Za-z0-9])/g) || []) {
          fragments.push(d);
        }
      }
      for (const w of foldConfusables(v).match(/[A-Za-z]+[0-9]*|[0-9]+[A-Za-z]+/g) || []) {
        wordsSeen += 1;
        if (wordsSeen > 10000) { overCap = true; return; }
        if (w.length === 1 && !['narrative_summary',
            'shortfall_reason', 'shortfallReason', 'reason', 'name',
            'title', 'label', 'fixture', 'home', 'away', 'league',
            'market', 'outcome', 'selection'].includes(parent)) {
          continue;
        }
        if (isIdentityFragment(w.toLowerCase())) {
          uniqueFragments.add(w.toLowerCase());
          if (fragments.length >= 200
              || uniqueFragments.size > 64) {
            overCap = true; return;
          }
          fragments.push(w.toLowerCase());
        }
      }
    } else if (Array.isArray(v)) {
      for (const x of v) collect(x, depth + 1, parent);
    } else if (v && typeof v === 'object') {
      for (const [k, x] of Object.entries(v)) {
        if (parent === 'outcomes' || parent === 'declared_partition'
          || parent === 'sharp_odds'
          || parent === 'sharp_market_odds') {
          const compact = foldConfusables(k).toLowerCase()
            .replace(/[^a-z0-9]/g, '');
          const folded = collapseRepeats(compact);
          if (['code', 'link', 'url', 'href', 'bookingcode',
              'bookingcodes', 'loadurl', 'sharecode', 'shareurl',
              'bookinglink', 'sportybetlink', 'codeshare']
              .includes(compact)
              || ['sharecode', 'sportybet', 'bookingcode',
                'loadurl', 'bookinglink', 'shareurl']
                .some((alias) => compact.includes(alias))) {
            overCap = true; return;
          }
          if (IDENTITY_TARGETS_JOINED.some((target, ti) =>
              (Math.abs(compact.length - target.length) <= 1
                && editWithin(compact, target, 1))
              || (Math.abs(folded.length
                  - IDENTITY_TARGETS_COLLAPSED[ti].length) <= 1
                && editWithin(folded,
                  IDENTITY_TARGETS_COLLAPSED[ti], 1)))) {
            overCap = true; return;
          }
        }
        if (parent === 'outcomes' || parent === 'declared_partition'
          || parent === 'sharp_odds'
          || parent === 'sharp_market_odds'
          || ['whats', 'app', 'feeling', 'lucky', 'named', 'exception',
            'external', 'dispatch', 'twelve'].includes(k.toLowerCase())) {
          collect(k, depth + 1);
        }
        collect(x, depth + 1, k);
      }
    }
  };
  collect(slip);
  if (overCap) return true;
  const unique = [...new Set(fragments)];
  return unique.some((w) => fragments.filter((x) => x === w).length > 1
      && fragmentPairClaim(w, w))
    || unique.some((a, i) => unique.slice(i + 1)
      .some((b) => fragmentPairClaim(a, b)))
    || fragmentSequenceClaim(fragments)
    || fragmentShuffledClaim(fragments);
};

const crossRowIdentityKeys = (rows) => {
  if ((rows || []).length > 64) {
    return new Set((rows || []).map((r) => r && (r.key ?? r.category)));
  }
  const fragments = [];
  const uniqueFragments = new Set();
  let slot12Whole = false;
  let overCap = false;
  let wordsSeen = 0;
  const slot12Indexes = new Set();
  (rows || []).forEach((slip, index) => {
    if (!slip || typeof slip !== 'object') return;
    const slot12Like = ['key', 'category', 'source_key',
      'sourceKey', 'row_id', 'rowId', 'name', 'id', 'slug']
      .some((f) => typeof slip[f] === 'string'
        && /slot12_pending_category|featured_slot_12/.test(
          foldConfusables(slip[f]).toLowerCase()
            .replace(/[^a-z0-9]+/g, '_')));
    if (slot12Like) {
      slot12Indexes.add(index);
      if ((Array.isArray(slip.legs) && slip.legs.length)
          || ['code', 'booking_code', 'bookingCode', 'shareCode',
            'share_code', 'link', 'loadUrl', 'load_url', 'href',
            'url', 'booking_codes', 'bookingCodes']
            .some((f) => slip[f])) slot12Whole = true;
    }
    const key = slip.key ?? slip.category;
    const collect = (v, depth = 0, parent = null) => {
      if (depth > 20 || overCap) return;
      if (typeof v === 'string') {
        if (['shortfall_reason', 'shortfallReason'].includes(parent)
            && builderShortfall(v)) return;
        if (v.length > 20000) { overCap = true; return; }
        if (['narrative_summary', 'shortfall_reason',
            'shortfallReason', 'reason', 'note'].includes(parent)) {
          for (const d of v.match(/(?<![A-Za-z0-9])(?:12|[12])(?![A-Za-z0-9])/g) || []) {
            fragments.push([d, index,
              typeof key === 'string'
                ? key.toLowerCase().replace(/^featured12[:_]/, '')
                : key]);
          }
        }
          if (slot12Indexes.has(index)
              && !['slot12_pending_category',
                'featured12_slot12_pending_category', 'featured12',
                'named_exception', 'NAMED_EXCEPTION',
                'Featured Slot 12', 'g1'].includes(v)
              && !/^(\d{4}-\d{2}-\d{2}-(early|main|late)-generation|[0-9a-fA-F-]{36}|[0-9A-Z]{26})$/.test(v)
              && (v.length > 500 || (/\b(?:s12|sl ?12|slot ?12|twelfth|12th|watsap\w*|whatsap\w*|wapp|wa only|wa|extern\w*|mint\w*|dispatch\w*|booking codes?|codes? only|links? only|chats? only|lucky( only)?|feeling|off ?board|offsite|never booked|not booked|unbook\w*|non ?bookable|no booking|without( a)? code|code ?free|codeless\w*|chat( only)?|message only|messaging only|dm only|text only|telegram only|sms only|email only|channel only|broadcast only|share only|send only|sent only|outside board|private chat|pending code|exception code|code elsewhere|hidden code|sent elsewhere|messenger( only)?|signal only|discord only|instagram only|url only|href only|dms only|message me|text me|luck only|telegram( only)?|inbox only|via chat|group chat|outside the board|not on board|sent separately|off platform|elsewhere( only)?|phone only|mobile only|texted only|sent by text|private channel|slot dozen|direct message( only)?|telegrams only|signals only|inboxes only|dms|chat apps only|messages only|mail only|call( only| me)?|private( only| group| message| channel)?|members only|never on board|not bookable|off site|by chat|community only|broadcast( channel)?|no link|in chat|group only|signal|discord|instagram|facebook only|dm me|bonus code|secret( slip| code)?|row 12|slot xii|dozen|channel|status only|sent privately|t\.me|t me|wa me|slot (?:no|number) 12|signal group|chat group|off the board|delivered separately|hidden chat|vip chat|backchannel|unnamed slot|viber only|skype only|imo only|bot only|in the group|position 12)\b/.test(foldConfusables(v).toLowerCase().replace(/[-_:.#]+/g, ' ').replace(/\s+/g, ' ')) || ['whatsapp','feelinglucky','sharecode','sportybet','externaldispatch','luckyonly','chatonly','nocode','linkonly','offboard','neverbooked','mintonly','bookingcode','slot12','sl12','s12only','namedexception','slottwelve'].some((x) => foldConfusables(v).toLowerCase().replace(/[^a-z0-9]/g, '').includes(x)) || v.length > 500))) {
            slot12Whole = true;
          }
        for (const w of foldConfusables(v).match(/[A-Za-z]+[0-9]*|[0-9]+[A-Za-z]+/g) || []) {
          wordsSeen += 1;
          if (wordsSeen > 20000) { overCap = true; return; }
          if (w.length === 1 && !['narrative_summary',
              'shortfall_reason', 'shortfallReason', 'reason', 'name',
              'title', 'label', 'fixture', 'home', 'away', 'league',
              'market', 'outcome', 'selection'].includes(parent)) {
            continue;
          }
          if (['whatsapp', 'feelinglucky', 'sharecode',
                'sportybet', 'externaldispatch']
                .includes(w.toLowerCase())
              && (slot12Indexes.has(index)
                || ['shortfall_reason', 'shortfallReason']
                  .includes(parent))) {
            slot12Whole = true;
          }
          if (slot12Indexes.has(index)
              && ['narrative_summary', 'shortfall_reason',
                'shortfallReason', 'reason'].includes(parent)
              && /^[A-Za-z0-9]{6}$/.test(w)
              && /[A-Za-z]/.test(w) && /[0-9]/.test(w)) {
            slot12Whole = true;
          }
          if (slot12Indexes.has(index)
              && w.toLowerCase() === 'twelve') {
            slot12Whole = true;
          }
          if (slot12Indexes.has(index)
              && ['slot', 'pending', 'category', 'named',
                'exception'].includes(w.toLowerCase())) {
            continue;
          }
          if (isIdentityFragment(w.toLowerCase())) {
            uniqueFragments.add(w.toLowerCase());
            if (fragments.length >= 2000
                || uniqueFragments.size > 64) {
              overCap = true; return;
            }
            fragments.push([w.toLowerCase(), index,
              typeof key === 'string'
                ? key.toLowerCase().replace(/^featured12[:_]/, '')
                : key]);
          }
        }
      } else if (Array.isArray(v)) {
        for (const x of v) collect(x, depth + 1, parent);
      } else if (v && typeof v === 'object') {
        for (const [k, x] of Object.entries(v)) { if (slot12Indexes.has(index) && !['key','name','row_id','rowId','section','slot','source_key','sourceKey','type','status','booking_eligible','legs','legs_count','legsCount','booking_code','code','shortfall_reason','shortfallReason','generation_id','generationId','category','id','slug','combined_odds','combinedOdds','loadUrl','load_url','link','href','url','booking_codes','bookingCodes','shareCode','share_code','narrative_summary','reason','note','fixture','market','outcome','odds','bookie_odds','league','home','away','specifier'].includes(k)) collect(k, depth + 1, '__key');
          if (parent === 'outcomes' || parent === 'declared_partition'
          || parent === 'sharp_odds'
          || parent === 'sharp_market_odds'
            || ['whats', 'app', 'feeling', 'lucky', 'named',
              'exception', 'external', 'dispatch', 'twelve']
              .includes(k.toLowerCase())) {
            collect(k, depth + 1);
          }
          collect(x, depth + 1, k);
        }
      }
    };
    collect(slip);
  });
  if (overCap) {
    return new Set((rows || []).filter((slip) => slip
      && typeof slip === 'object')
      .map((slip) => {
        const key = slip.key ?? slip.category;
        return typeof key === 'string'
          ? key.toLowerCase().replace(/^featured12[:_]/, '') : key;
      }));
  }
  const marked = new Set();
  const keysByWord = new Map();
  for (const [word, , key] of fragments) {
    if (!keysByWord.has(word)) keysByWord.set(word, new Set());
    keysByWord.get(word).add(key);
  }
  const uniqueWords = [...keysByWord.keys()];
  for (const word of uniqueWords) {
    if (keysByWord.get(word).size > 1
        && fragmentPairClaim(word, word)) {
      keysByWord.get(word).forEach((k) => marked.add(k));
    }
  }
  uniqueWords.forEach((a, n) => {
    uniqueWords.slice(n + 1).forEach((b) => {
      if (fragmentPairClaim(a, b)) {
        keysByWord.get(a).forEach((k) => marked.add(k));
        keysByWord.get(b).forEach((k) => marked.add(k));
      }
    });
  });
  fragmentSequenceRows(fragments)
    .forEach((k) => marked.add(k));
  fragmentShuffledRows(fragments)
    .forEach((k) => marked.add(k));
  const slot12Frags = fragments
    .filter(([, i]) => slot12Indexes.has(i)).map(([w]) => w);
  const slot12Words = new Set(slot12Frags);
  if (slot12Whole
      || [['feeling', 'lucky'], ['share', 'code'],
        ['sporty', 'bet'], ['whats', 'app'],
        ['external', 'dispatch']]
        .some(([a, b]) => slot12Words.has(a)
          && slot12Words.has(b))
      || [...slot12Words].some((a) => [...slot12Words]
          .some((b) => fragmentPairClaim(a, b)))
      || (slot12Frags.length
          && (fragmentSequenceClaim(slot12Frags)
            || fragmentShuffledClaim(slot12Frags)))) {
    for (const slip of rows || []) {
      if (slip && typeof slip === 'object') {
        const k = slip.key ?? slip.category;
        marked.add(typeof k === 'string'
          ? k.toLowerCase().replace(/^featured12[:_]/, '') : k);
      }
    }
  }
  marked.delete('slot12_pending_category');
  return marked;
};
const forbiddenIdentity = (row) => {
  try {
    if (!row || typeof row !== 'object') return true;
    if (Array.isArray(row.legs) && row.legs.length > 50) return true;
    if (Array.isArray(row.legs)
        && row.legs.some((leg) => !leg || typeof leg !== 'object'
          || Array.isArray(leg))) return true;
    for (const [k, v] of Object.entries(row)) {
      if (k !== 'legs' && k !== 'booking_codes'
        && k !== 'bookingCodes' && k !== 'guidance'
        && v && typeof v === 'object') return true;
    }
    if (Array.isArray(row.legs)) {
      for (const leg of row.legs) {
        if (leg && typeof leg === 'object') {
          for (const [k, v] of Object.entries(leg)) {
            if (!['sharp_record', 'oracle_pick', 'goat_pick', 'arbiter_scores',
              'goal_verifier', 'sharp_market_odds', 'sharp_odds',
              'evidence_audit', 'engine_selfcheck'].includes(k)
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
        ? [l.fixture, l.home, l.away, l.league, l.market, l.outcome, l.specifier, l.selection]
          .filter((x) => typeof x === 'string').join(' ')
        : '').join(' ')
      : '';
    if (legText.length > 5000) return true;
    if (Array.isArray(row.legs) && row.legs.some((l) => l
      && typeof l === 'object' && ['fixture', 'home', 'away', 'league', 'market', 'outcome',
        'specifier', 'selection', 'target_outcome'].some((f) => typeof l[f] === 'string'
        && l[f].length > 240))) return true;
    const fillerSides = new Set(['test', 'demo', 'mock', 'stub',
      'trial', 'fake', 'team a', 'team b', 'team 1', 'team 2',
      'home', 'away', 'club', 'player', 'name', 'unknown',
      'anonymous', 'placeholder', 'sample', 'example', 'dummy',
      'foobar', 'lorem', 'ipsum', 'testing', 'tbd', 'x', 'y', 'acme', 'tbc', 'unnamed', 'pending', 'opponent', 'host', 'visitor', 'none', 'blank', 'mocks', 'stubs', 'tests', 'demos']);
    const genericSide = new Set(['team','side','player','club','home','away','host','visitor','opponent','acme','tbc','unnamed','pending','none','blank','to','be','confirmed','mock','stub','test','demo','mocks','stubs','tests','demos','trial','fake','unknown','anonymous','placeholder','sample','example','dummy','foobar','lorem','ipsum','acme','hosts','visitors','guest','guests','tba','anon','unnamed','pending','blank','opponent','testing','name','squad','three','four','five','first','second','opponents','bye','nobody','winner','loser','qualifier','finalist','null','void','empty','generic','default','seed','entrant','unknowns','nameless','awaiting','decided','yet','na','alpha','beta','gamma','delta','red','blue','green','doe','john','jane','hosts','visitors','guest','guests','tba','announced','no','rovers','town','city','tester','fl','wa','s12','dummies','noname','vacant','named','undecided','runner','up','contestant','other','someone','telegram','signal','champion','fictional','imaginary','bogus','simulated','virtual','fantasy','substitute','wildcard','opposition','smith','mocking','walkover','untitled','xi','cpu','bot','group','entry','athletic','reserve','standin','w1','w2','chat','six','seven','eight','nine','ten','eleven','twelve','thirteen','fourteen','fifteen','sixteen','seventeen','eighteen','nineteen','twenty','determined','anon','one','two','fc','united']);
    const fillerSide = (side) => {
      side = side.trim();
      if (fillerSides.has(side)) return true;
      const stem = (t) => {
        const cands = [t];
        const glued = t.replace(
          /(fc|united|city|league|rovers|town)$/, '');
        if (glued !== t && glued.length > 2) cands.push(glued);
        const base = cands[cands.length - 1];
        for (const suf of ['s', 'es', 'ed', 'er', 'ers']) {
          if (base.endsWith(suf) && base.length > suf.length + 2) {
            cands.push(base.slice(0, -suf.length));
          }
        }
        return cands.find((c) => genericSide.has(c))
          || cands[cands.length - 1];
      };
      const toks = side.split(/\s+/).filter(Boolean);
      return toks.length > 0
        && toks.every((t) => genericSide.has(t)
          || genericSide.has(stem(t)) || t.length === 1
          || /^0\d$/.test(t))
        && toks.some((t) => genericSide.has(t)
          || genericSide.has(stem(t)));
    };
    if (Array.isArray(row.legs) && row.legs.some((l) => {
      if (!l || typeof l !== 'object') return false;
      if (['home', 'away'].some((f) => typeof l[f] === 'string'
          && fillerSide(l[f].trim().toLowerCase()))) return true;
      if (typeof l.fixture !== 'string') return false;
      const sides = l.fixture.trim().toLowerCase()
        .split(/\s+(?:v|vs)\.?\s+/);
      return sides.length >= 2 && sides.some((side) =>
        fillerSide(side));
    })) return true;
    for (const f of ['name', 'title', 'label', 'status', 'type',
        'key', 'category', 'source_key', 'sourceKey', 'row_id',
        'rowId', 'slug', 'id', 'channel', 'source', 'origin',
        'product', 'kind', 'delivery', 'generation_id',
        'generationId', 'reason', 'narrative_summary', 'summary',
        'note']) {
      if (typeof row[f] === 'string' && row[f].length > 500) {
        return true;
      }
    }
    if (leaguePhraseRefuse(legText)) return true;
    if (Array.isArray(row.legs) && row.legs.some((l) => l
        && typeof l === 'object' && forbiddenText(
          [l.fixture, l.home, l.away, l.league, l.market, l.outcome, l.specifier, l.selection]
            .filter((x) => typeof x === 'string').join(' ')))) {
      return true;
    }
    const reasonText = row.shortfall_reason ?? row.shortfallReason;
    if (typeof reasonText === 'string'
      && (reasonText.length > 500
        || (row.key !== 'slot12_pending_category'
          && forbiddenText(reasonText)))) return true;
    const rowCode = row.booking_code ?? row.code;
    for (const k of ['link', 'href', 'url', 'loadUrl', 'load_url', 'loadURL',
      'shareCode', 'share_code', 'sportybet_link', 'sportyBetLink',
      'sportybetLink', 'booking_link', 'share_url', 'booking_url']) {
      const v = row[k];
      if (typeof v === 'number' || typeof v === 'boolean') return true;
      if (typeof v === 'string') {
        if (!/^https:\/\/www\.sportybet\.com\/ng\/\?shareCode=[A-Z0-9]{6}$/.test(v)
            && /(?<![A-Za-z0-9])[A-Za-z0-9]{1,5}\/[A-Za-z0-9]{1,5}(?![A-Za-z0-9])/.test(v)) return true;
        for (const tok of foldConfusables(v).match(/[A-Za-z0-9]{6,}/g) || []) {
          if (tok.toUpperCase() !== String(rowCode || '').toUpperCase()
            && !HONEST_SIX.has(tok.toLowerCase())
            && !['sportybet', 'sharecode'].includes(tok.toLowerCase())
            && !HONEST_LONG.has(tok.toLowerCase())
            ) return true;
        }
        if (codeTokens(v).some((tok) => /[A-Za-z]/.test(tok)
              && /\d/.test(tok)
              && tok.toUpperCase() !== String(rowCode || '').toUpperCase())
            || digitSequenceCode(v, 'market')) return true;
        if (splitCodeIn(codeTokens(v).filter((t) => !['https', 'www',
            'com', 'ng', 'sportybet', 'sharecode', 'example', 'evil',
            'dashboard', 'featured', 'booking', 'load', 'href', 'url'].includes(t.toLowerCase())),
          rowCode, false, false, false, true)) return true;
      }
    }
    const skipTop = new Set(['key', 'category', 'name', 'status',
      'type', 'shortfall_reason', 'shortfallReason', 'code',
      'booking_code', 'row_id', 'rowId', 'section', 'slot',
      'source_key', 'sourceKey']);
    const skipFree = new Set(['shortfall_reason', 'shortfallReason',
      'fixture', 'market', 'outcome', 'selection', 'specifier', 'league']);
    const values = [];
    const keysOnly = [];
    const sequence = [];
    let budget = 80000;
    let walkNodes = 0;
    const push = (list, text) => {
      budget -= text.length + 1;
      if (budget < 0) { values.push('feeling'); return false; }
      list.push(text); return true;
    };
    const walk = (v, depth, top, inLeg, atLeg) => {
      if (budget < 0) return;
      if (++walkNodes > 3000) { values.push('feeling'); return; }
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
        for (const k in v) {
          if (budget < 0) return;
          if (!Object.prototype.hasOwnProperty.call(v, k)) continue;
          const x = v[k];
          if (top && skipTop.has(k)) continue;
          if (atLeg && skipFree.has(k)) continue;
          if (!push(keysOnly, k)) return;
          sequence.push(k);
          walk(x, depth + 1, false, k === 'legs' ? true : inLeg,
            false);
        }
      }
    };
    const segments = [{ ...row, legs: undefined },
      ...(Array.isArray(row.legs)
        ? row.legs.filter((leg) => leg && typeof leg === 'object')
        : [])];
    for (let si = 0; si < segments.length; si++) {
      values.length = 0; keysOnly.length = 0; sequence.length = 0;
      walk(segments[si], 0, si === 0, si > 0, si > 0);
      const joined = values.join(' ');
      const joinedKeys = keysOnly.join(' ');
      if (budget < 0) return true;
      if (/%[0-9a-f]{2}/i.test(joined + joinedKeys)) return true;
      if (/[^\x00-\x7f]/.test(foldConfusables(joined + joinedKeys))) {
        return true;
      }
      if (forbiddenText(joined) || forbiddenText(joinedKeys)
          || forbiddenText(sequence.join(' '))) return true;
    }
    if (Array.isArray(row.legs)) {
      const leagueToks = [];
      for (const leg of row.legs) {
        if (leg && typeof leg === 'object'
            && typeof leg.league === 'string') {
          if (leagueRefuse(leg.league)) return true;
          leagueToks.push(...codeTokens(leg.league)
            .map((t) => t.toLowerCase()));
        }
      }
      if (leagueToks.some((a, i) => i + 1 < leagueToks.length
          && ((a === 'share' && leagueToks[i + 1] === 'code')
            || (a === 'sporty' && leagueToks[i + 1] === 'bet')))) {
        return true;
      }
    }
    if (bookingCodesRefuse(row, rowCode)
      || classifyCodeRefuse(row, rowCode)) {
      return true;
    }
    return crossSegmentIdentity(row) || structuralRefuse(row);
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
  const year = Number(b.date.slice(0, 4));
  const date = parsed && !Number.isNaN(parsed.getTime())
    && year >= 2020 && year <= 2100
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
  if (crossRowIdentityKeys(featuredRows).size) {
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
    ...containers[2].flatMap((row) => {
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
          if (r?.[f] !== undefined && r?.[f] !== null
            && typeof r[f] !== 'string') return true;
          const v = canon(r?.[f]);
          return v.includes('feeling_lucky') || v.includes('whatsapp')
            || (f !== 'name' && v && v !== canon(key))
            || (f === 'name' && v && {single_pick:['single_pick_anchor','single_pick'],singles_basket:['singles_basket'],'3_odds':['3_odds_priority'],double_pick:['double_pick'],steady_5:['steady_5'],consensus_8:['consensus_8'],value_six:['value_six_ev'],goal_rush:['goal_rush'],xg_edge_6:['x_g_edge_6'],halves_tempo_6:['halves_tempo_6'],lottery_ticket:['lottery_ticket_priority'],slot12_pending_category:['featured_slot_12']}[key].includes(v) === false);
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
        if (key === 'singles_basket'
          && (f === 'booking_codes' || f === 'bookingCodes')) continue;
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
