// Board feed: daily bundle into the dashboard, local beta.
// Reads the delivered run folder (codes.json + verdicts.json) from
// GOAT_BOARD_DIR, or the newest daily-runs date with a final-* run.
// Honest states only: missing or withheld board returns empty with a
// reason, never invented picks, codes or wins. Feeling Lucky is
// WhatsApp only and is never served in app, dashboard or chat.
import { existsSync, readFileSync, readdirSync, statSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createHash, verify } from 'node:crypto';
import { BOARD_51_DEFS, boundLegs, boundOdds, boundTimestamp, CATEGORY_DEFS, canonicalFeatured12, cleanFeatured12, cleanServedRow, dashboard51Surface, dashboard63Surface, emptyFeatured12, fenceAliases, fingerprint, INVALID_CODE_LABEL, linkStatusFor, mergeUnknownRows, normaliseRowState, parseCodesList, recordedLinkSources, resolveDef, safeDisplayName, snapshotRows, sportyBetLoadUrl, validBookingCode } from '../board-product/src/index.js';

export { cleanFeatured12, emptyFeatured12 };
import { canonicalJson } from '../bundle-bridge/src/schema.js';
import { runDateNames } from './public-record.mjs';
import { parseStrictTimestampMs } from './strict-timestamp.mjs';
import { codeFreshness } from '../qqueue/ux-eng-legal/src/states.mjs';

// Mint stamp origin: strict timestamp with explicit zone only.
// A stamp more than five minutes in the future is absent, never
// fresh, so it cannot hide expiry.
function issuedStamp(slip, code, mapCode = null,
  slipCode = validBookingCode(field(slip, 'code'))) {
  const stamp = field(slip, 'booked_at_utc');
  const bound = slipCode && slipCode === code
    && (!mapCode || slipCode === mapCode);
  const issuedMs = bound && typeof stamp === 'string'
    ? parseStrictTimestampMs(stamp) : NaN;
  if (Number.isNaN(issuedMs) || issuedMs > Date.now() + 5 * 60e3) {
    return { booked_at_utc: null, codeIssuedAt: null, codeExpired: false };
  }
  return {
    booked_at_utc: stamp,
    codeIssuedAt: new Date(issuedMs).toISOString(),
    codeExpired: codeFreshness(issuedMs, Date.now()).expired,
  };
}
import { slipTrimmer } from './slip-tools.mjs';

// Signed bundle contract for deployed mode (W0-05). The publisher
// signs one envelope holding the board date, this category version,
// the adopted 51 category rows (legacy 13 still reads), codes and verdicts documents,
// and featured 12, at the top level or inside either document,
// rebuilt through the shared featured allowlist before signing.
// Anything else reads unknown and serves no codes.
export const BOARD_CATEGORY_VERSION = 'dashboard-63-v1';
export const SIGNED_BUNDLE_FILE = 'signed-bundle.json';

// All 63 emitted rows serve: Featured 12 plus adopted 51, shared
// resolver from board-product so feed and dashboard never drift.
// Retired rows strip reported. Overnight is Odogwu only.
const RETIRED_DEFS = [['hundred_odds', '100 odds'],
  ['thousand_odds', '1000 odds'], ['twenty_thousand_odds', '20,000 odds'],
  ['defensible_10', 'Defensible 10'], ['match_result_10', 'Match result 10'],
  ['top_5', 'Top 5']];
const ALL_DEFS = [
  ...BOARD_51_DEFS.map((d) => [d.category, d.name,
    d.category === 'three_odds' ? 'free-trial'
      : d.category === 'overnight' ? 'early' : 'user']),
  ...RETIRED_DEFS.map(([a, b]) => [a, b, 'retired']),
];
const FREE_TRIAL_DEF = ['three_odds', '3 odds'];
const field = (row, key) => {
  try { return row && typeof row === 'object' ? row[key] : null; }
  catch { return null; }
};
const strippedRow = ([category, name, kind]) => ({ category, name, code: null,
  status: `${kind}-stripped`,
  label: 'Stripped and reported here. Never counted, never shown with a code.' });

const clean = (v) => typeof v === 'string' ? v.replace(/[\u2014\u2013]/g, '-') : v;

// Promise 25: research coverage label from bundle fields only. Form,
// head-to-head and injuries each read present or not publicly
// available. A gap is named, never filled in. Only presence is
// reported, raw research text never ships in the label.
const RESEARCH_FIELDS = [
  ['form', 'form', ['form', 'recentForm', 'recent_form', 'formGuide']],
  ['h2h', 'head-to-head', ['h2h', 'headToHead', 'head_to_head']],
  ['injuries', 'injuries', ['injuries', 'injuryNews', 'absentees']],
];
const hasValue = (v) => (typeof v === 'string' && v.trim().length > 0)
  || (Array.isArray(v) && v.length > 0)
  || (typeof v === 'number' && Number.isFinite(v))
  || (v !== null && typeof v === 'object' && Object.keys(v).length > 0);
export function researchCoverage(f) {
  const sources = [f, f?.research, f?.coverage].filter(
    (s) => s && typeof s === 'object');
  const present = [];
  const gaps = [];
  const parts = [];
  for (const [key, label, aliases] of RESEARCH_FIELDS) {
    const found = sources.some((s) => aliases.some(
      (a) => s[a] === true || hasValue(s[a])));
    (found ? present : gaps).push(key);
    parts.push(`${label} ${found ? 'present' : 'not publicly available'}`);
  }
  return { present, gaps,
    label: `Research coverage: ${parts.join(', ')}. Gaps are stated, never filled in.` };
}

// Promise 4: pick explanation from bundle fields only. Probability is the
// bundle confidence, value is the bundle lower-bound EV, story is the
// bundle rationale. Absent fields stay null and are named, never filled.
export function explainPick(f) {
  const probabilityPct = num(f?.confidencePct);
  const lowerBoundEv = num(f?.lbEv);
  // Lane 4806: a script scheme story reads as absent, named
  // in missing, never echoed verbatim.
  const storyText = clean(f?.rationale || null);
  const story = typeof storyText === 'string'
    && !scriptScheme(storyText) ? storyText : null;
  const altText = clean(f?.runnerUp || null);
  const alternative = typeof altText === 'string'
    && !scriptScheme(altText) ? altText : null;
  const missing = [
    ...(probabilityPct === null ? ['probability'] : []),
    ...(lowerBoundEv === null ? ['lowerBoundEv'] : []),
    ...(story ? [] : ['story']),
  ];
  const coverage = researchCoverage(f);
  return {
    probabilityPct, lowerBoundEv, story, alternative,
    odds: num(f?.odds), missing, coverage, coverageLabel: coverage.label,
    note: missing.length
      ? `Not publicly available in today's bundle: ${missing.join(', ')}. Nothing is estimated to fill the gap.`
      : 'Probability, value and story come from today bundle fields only.',
  };
}
const num = (v) => typeof v === 'number' && Number.isFinite(v) ? v : null;


// CP-19: every fixture offered must be accounted for exactly once,
// as a whole selection (market, odds, confidence, value, story) or a
// No bet with a reason. Without the fixture universe, coverage is
// not proven and this says so instead of claiming complete.
export function boardCoverage(fixtures = [], expectedEventIds = null) {
  // Bad shapes fail closed. A non-list fixture set judged as empty,
  // or invalid universe ids filtered away, could claim complete
  // coverage for a board nobody actually audited.
  const problems = [];
  const add = (eventId, issue) => problems.push({ eventId: eventId ?? null, issue });
  const rows = Array.isArray(fixtures) ? fixtures : [];
  if (!Array.isArray(fixtures)) add(null, 'fixtures-not-a-list');
  const universeSupplied = expectedEventIds !== null && expectedEventIds !== undefined;
  const expected = [];
  if (universeSupplied && !Array.isArray(expectedEventIds)) {
    add(null, 'universe-not-a-list');
  } else if (universeSupplied) {
    for (const id of expectedEventIds) {
      if (typeof id !== 'string' || !id.trim() || id !== id.trim()) {
        add(null, 'invalid-universe-id');
      } else {
        // Never truncate: two long ids sharing a prefix are two
        // fixtures, and an over-long id is a named problem.
        if (id.length > 64) add(id, 'event-id-too-long');
        expected.push(id);
      }
    }
  }
  const seen = new Map();
  let selections = 0; let noBets = 0;
  const text = (v) => typeof v === 'string' && v.trim().length > 0;
  for (const f of rows) {
    const id = typeof f?.eventId === 'string' && f.eventId.trim()
      && f.eventId === f.eventId.trim() ? f.eventId : null;
    if (!id) add(null, 'missing-event-id');
    else {
      if (id.length > 64) add(id, 'event-id-too-long');
      seen.set(id, (seen.get(id) ?? 0) + 1);
    }
    if (f?.decision === 'selection') {
      selections += 1;
      if (!text(f.pick)) add(id, 'selection-missing-pick');
      if (!(typeof f.odds === 'number' && Number.isFinite(f.odds) && f.odds > 1)) {
        add(id, 'selection-invalid-odds');
      }
      if (!(typeof f.confidencePct === 'number' && f.confidencePct > 0 && f.confidencePct <= 100)) {
        add(id, 'selection-invalid-confidence');
      }
      if (typeof f.lbEv !== 'number' || !Number.isFinite(f.lbEv)) add(id, 'selection-missing-value');
      if (!text(f.rationale)) add(id, 'selection-missing-story');
    } else if (f?.decision === 'no_bet') {
      noBets += 1;
      if (!text(f.rationale)) add(id, 'no-bet-missing-reason');
    } else add(id, 'unknown-decision');
  }
  // An empty universe proves nothing: a zero floor must never read
  // as complete coverage of a real board.
  if (universeSupplied && Array.isArray(expectedEventIds) && expected.length === 0) {
    add(null, 'universe-empty');
  }
  const duplicateEventIds = [...seen].filter(([, n]) => n > 1).map(([id]) => id);
  for (const id of duplicateEventIds) add(id, 'duplicate-event-id');
  const expectedSet = new Set(expected);
  if (expectedSet.size !== expected.length) add(null, 'duplicate-universe-id');
  const missingEventIds = universeSupplied ? [...expectedSet].filter((id) => !seen.has(id)) : [];
  const extraEventIds = universeSupplied ? [...seen.keys()].filter((id) => !expectedSet.has(id)) : [];
  for (const id of missingEventIds) add(id, 'missing-from-board');
  for (const id of extraEventIds) add(id, 'not-in-universe');
  const complete = universeSupplied && problems.length === 0;
  return {
    status: complete ? 'complete' : universeSupplied ? 'incomplete' : 'universe-not-supplied',
    complete, universeSupplied,
    counts: { expected: expectedSet.size, accounted: seen.size, selections, noBets,
      problems: problems.length },
    missingEventIds: missingEventIds.slice(0, 100),
    extraEventIds: extraEventIds.slice(0, 100),
    duplicateEventIds: duplicateEventIds.slice(0, 100),
    problems: problems.slice(0, 100),
    truncated: problems.length > 100 || missingEventIds.length > 100
      || extraEventIds.length > 100 || duplicateEventIds.length > 100,
    note: complete
      ? 'Every fixture in the supplied universe is accounted for once.'
      : universeSupplied
        ? 'Coverage is incomplete. Missing, extra and hollow rows are named above.'
        : 'No fixture universe supplied, so every-fixture coverage is not proven.',
  };
}

export function findBoardDir(env = process.env, runsDir = null) {
  if (env.GOAT_BOARD_DIR) return env.GOAT_BOARD_DIR;
  const runs = runsDir
    ?? join(dirname(fileURLToPath(import.meta.url)), '..', '..', '..', 'daily-runs');
  if (!existsSync(runs)) return null;
  // Lane800: an impossible date directory is never the board day,
  // however late it sorts.
  const dates = runDateNames(runs).names.reverse();
  for (const date of dates) {
    const day = join(runs, date);
    const finals = readdirSync(day).filter((d) => d.startsWith('final-'))
      .filter((d) => existsSync(join(day, d, 'codes.json')))
      .sort((a, b) => statSync(join(day, b)).mtimeMs - statSync(join(day, a)).mtimeMs);
    if (finals.length) return join(day, finals[0]);
    if (existsSync(join(day, 'codes.json'))) return day;
  }
  return null;
}

function readJson(path) {
  try { return JSON.parse(readFileSync(path, 'utf8')); } catch { return null; }
}

// B30: the daily run folder itself carries the fixture universe, in
// the same shape merge_main.py writes into verdicts.json: the six
// batch assignment eventIds, then the early overnight verdict ids,
// deduplicated in order. A later writer that rewrites verdicts.json
// without the universe key must not make coverage unprovable when
// the run folder still holds the assignments. Fail honest: no batch
// files and no early file means no universe (null). A partial or
// unreadable assignment set returns a non-list marker, so the audit
// reports incomplete instead of judging against a partial universe
// and claiming complete.
export function runFolderUniverse(dir) {
  const batchPaths = [1, 2, 3, 4, 5, 6]
    .map((i) => join(dir, 'analysis_batches', `batch_${i}.json`));
  const earlyPath = join(dir, 'early_verdicts.json');
  const present = batchPaths.filter((p) => existsSync(p));
  if (!present.length && !existsSync(earlyPath)) return null;
  if (present.length !== batchPaths.length || !existsSync(earlyPath)) {
    return 'universe-incomplete-in-run-folder';
  }
  const ids = [];
  for (const p of batchPaths) {
    const doc = readJson(p);
    if (!doc || !Array.isArray(doc.eventIds)) return 'universe-unreadable-in-run-folder';
    ids.push(...doc.eventIds);
  }
  const early = readJson(earlyPath);
  if (!early || !Array.isArray(early.verdicts)) return 'universe-unreadable-in-run-folder';
  for (const v of early.verdicts) if (v?.eventId) ids.push(v.eventId);
  const universe = [...new Set(ids)];
  return universe.length ? universe : null;
}


// Canonical expected-goals label, stamped by the Python builder
// (files/xg_label.py verdict_label). The dashboard never trusts the
// stamp alone: it derives the expected sentence from the verdict
// provenance with the same rules and serves the stamp only on exact
// equality, the same equality the report applies. A forged measured
// stamp, markup, or a label without provenance is dropped, never
// rendered. Keep this derivation in lockstep with verdict_label;
// the dashboard label tests pin both against the builder shapes.
const XG_SOURCE_NAMES = { understat: 'Understat', fotmob: 'FotMob',
  sofascore: 'Sofascore', fbref: 'FBref', 'football-data': 'football-data',
  google_ai: 'Google AI Mode gapfill' };
const XG_WEIGHTS = { real: 1.0, proxy: 0.5, mirrored: 0.25, unavailable: 0.0 };
function xgSourceKey(name) {
  if (typeof name !== 'string') return null;
  let key = name.trim().toLowerCase().replace(/_/g, '-');
  const aliases = { footballdata: 'football-data',
    'google-ai-mode': 'google_ai', 'google-ai': 'google_ai',
    aimode: 'google_ai', 'ai-mode-gapfill': 'google_ai' };
  if (key !== 'football-data') {
    key = aliases[key] ?? key.replace(/-/g, '');
  }
  if (['understat', 'fotmob', 'sofascore', 'fbref', 'football-data',
    'googleai', 'google-ai', 'google_ai'].includes(key)) {
    return { googleai: 'google_ai', 'google-ai': 'google_ai' }[key] ?? key;
  }
  return null;
}
const xgIsGoogle = (source) => {
  const text = String(source ?? '').toLowerCase().replace(/[^a-z0-9+]/g, '');
  return text.includes('googleai') || text.includes('aimode')
    || xgSourceKey(source) === 'google_ai';
};
function xgSideText(side, kindRaw, source) {
  let kind = String(kindRaw ?? 'unavailable').trim().toLowerCase();
  kind = { measured: 'real', proxy_shots: 'proxy',
    'shots-proxy': 'proxy', copied: 'mirrored' }[kind] ?? kind;
  if (kind === 'google_ai' || xgIsGoogle(source)) {
    return `${side} Google AI Mode gapfill low confidence, weight 0.50, not measured`;
  }
  let srcKey = xgSourceKey(source);
  if (srcKey === null && typeof source === 'string' && source.includes('+')) {
    const parts = source.split('+').map(xgSourceKey);
    if (parts.length && parts.every(Boolean)) srcKey = parts[0];
  }
  if (srcKey === null || !(kind in XG_WEIGHTS) || kind === 'unavailable') {
    return `${side} Not publicly available weight 0.00 not measured`;
  }
  return `${side} ${kind} from ${XG_SOURCE_NAMES[srcKey]} weight ${XG_WEIGHTS[kind].toFixed(2)} ${kind === 'real' ? 'measured' : 'not measured'}`;
}
function expectedXgLabel(v) {
  const overallKind = String(v.xg_kind ?? '').trim().toLowerCase();
  if (overallKind === 'google_ai' || xgIsGoogle(v.xg_source)
    || v.low_confidence === true || v.xg_low_confidence === true) {
    return `Expected goals data: ${xgSideText('basis', 'google_ai', 'google_ai')}.`;
  }
  const homeKind = v.xg_home_low_confidence === true ? 'google_ai'
    : v.xg_home_kind || (xgIsGoogle(v.xg_home_source) ? 'google_ai' : null);
  const homeSource = v.xg_home_low_confidence === true ? 'google_ai'
    : v.xg_home_source;
  const awayKind = v.xg_away_low_confidence === true ? 'google_ai'
    : v.xg_away_kind || (xgIsGoogle(v.xg_away_source) ? 'google_ai' : null);
  const awaySource = v.xg_away_low_confidence === true ? 'google_ai'
    : v.xg_away_source;
  if (v.xg_home_kind || v.xg_away_kind
    || v.xg_home_low_confidence === true
    || v.xg_away_low_confidence === true
    || xgIsGoogle(v.xg_home_source) || xgIsGoogle(v.xg_away_source)) {
    if (overallKind && !['real', 'measured'].includes(overallKind)) {
      return `Expected goals data: ${xgSideText('basis', overallKind, v.xg_source)}.`;
    }
    if (['real', 'measured'].includes(overallKind)
      && xgSourceKey(v.xg_source) === null
      && !(typeof v.xg_source === 'string' && v.xg_source.includes('+')
        && v.xg_source.split('+').every((x) => xgSourceKey(x)))) {
      return `Expected goals data: ${xgSideText('basis', 'unavailable', null)}.`;
    }
    return `Expected goals data: ${xgSideText('home', homeKind, homeSource)}; ${xgSideText('away', awayKind, awaySource)}.`;
  }
  let kind = String(v.xg_kind ?? 'unavailable').trim().toLowerCase();
  if (kind === 'none') kind = 'unavailable';
  return `Expected goals data: ${xgSideText('basis', kind, v.xg_source)}.`;
}
const XG_PROVENANCE_FIELDS = ['xg_kind', 'xg_source', 'xg_home_kind',
  'xg_home_source', 'xg_away_kind', 'xg_away_source'];
function xgProvenance(v) {
  const out = {};
  for (const key of XG_PROVENANCE_FIELDS) {
    out[key] = typeof v?.[key] === 'string'
      && /^[A-Za-z0-9 _+\-]{1,80}$/.test(v[key])
      && !codePhrasing(v[key]) ? v[key] : null;
  }
  for (const key of ['low_confidence', 'xg_low_confidence',
    'xg_home_low_confidence', 'xg_away_low_confidence']) {
    out[key] = v?.[key] === true;
  }
  return out;
}
function xgLabelForVerdict(v) {
  if (!v || v.verdict !== 'SELECTION') return null;
  return typeof v.xg_label === 'string'
    && v.xg_label === expectedXgLabel(v) ? v.xg_label : null;
}
function xgLabelShape(value, decision, provenance) {
  // Hand-built fixtures carry no provenance, so no label rides in.
  // Build-board fixtures carry bounded provenance and the stamp
  // must still equal the derived sentence at this fence.
  if (decision !== 'selection' || typeof value !== 'string'
    || !provenance || typeof provenance !== 'object') return null;
  const clean = xgProvenance(provenance);
  return value === expectedXgLabel(clean) ? value : null;
}

function buildBoard(codes, verdictsDoc, dir, source, featuredRaw = null) {
  const verdicts = Array.isArray(verdictsDoc.verdicts) ? verdictsDoc.verdicts : [];
  const slipById = new Map();
  const present = new Map();
  const unknown = [];
  for (const slip of codes.slips || []) {
    if (/feeling.?lucky/i.test(`${slip.category || ''} ${slip.display_name || slip.name || ''}`)) continue;
    const def = resolveDef(slip);
    if (!def) { unknown.push(slip); continue; }
    present.set(def[0], def);
    if (slipById.has(def[0])) {
      const first = slipById.get(def[0]);
      if (validBookingCode(field(slip, 'code'))
          !== validBookingCode(field(first, 'code'))
          || normaliseRowState(field(slip, 'status'))
            !== normaliseRowState(field(first, 'status'))
          || boundLegs(field(slip, 'legs')) !== boundLegs(field(first, 'legs'))
          || (field(slip, 'aliasOf') ?? field(slip, 'alias_of') ?? field(slip, 'aliasTarget') ?? field(slip, 'alias_target') ?? null)
            !== (field(first, 'aliasOf') ?? field(first, 'alias_of') ?? field(first, 'aliasTarget') ?? field(first, 'alias_target') ?? null)) {
        throw new Error(`duplicate slip disagree for ${def[0]}`);
      }
    } else slipById.set(def[0], slip);
  }
  const codeById = new Map();
  const entryById = new Map();
  if (Array.isArray(codes.codes)) {
    const parsed = parseCodesList(codes.codes);
    if (parsed.featured.length && !featuredRaw) {
      featuredRaw = { slips: parsed.featured.map((entry, i) => ({
        key: ['single_pick', 'singles_basket', '3_odds', 'double_pick',
          'steady_5', 'consensus_8', 'value_six', 'goal_rush',
          'xg_edge_6', 'halves_tempo_6', 'lottery_ticket',
          'feeling_lucky_whatsapp'][i],
        status: { booked: 'BOOKED', short: 'SHORT_SHIPPED',
          alias: 'ALIAS', locked: 'LOCKED',
          'named-exception': 'UNAVAILABLE' }[field(entry, 'status')] ?? 'EMPTY',
        code: i === 11 ? null : field(entry, 'code'),
        legs: field(entry, 'legs'),
        legsCount: boundLegs(field(entry, 'legs')),
        aliasOf: field(entry, 'aliasOf') ?? field(entry, 'alias_of') ?? field(entry, 'aliasTarget') ?? field(entry, 'alias_target'),
        combinedOdds: field(entry, 'combinedOdds'),
        reason: field(entry, 'reason') ?? field(entry, 'label'),
      })) };
    }
    for (const entry of parsed.adopted) {
      const def = resolveDef(entry);
      present.set(def[0], def);
      entryById.set(def[0], entry);
      if (field(entry, 'code')) codeById.set(def[0], field(entry, 'code'));
      const slip = slipById.get(def[0]);
      if (slip && slip !== entry) {
        const listState = normaliseRowState(field(entry, 'status')
          ?? field(entry, 'state'));
        const slipState = normaliseRowState(field(slip, 'status')
          ?? field(slip, 'state'));
        const listCode = validBookingCode(field(entry, 'code'));
        const slipCode = validBookingCode(field(slip, 'code'));
        const listAlias = field(entry, 'aliasOf') ?? field(entry, 'alias_of') ?? field(entry, 'aliasTarget') ?? field(entry, 'alias_target');
        const slipAlias = field(slip, 'aliasOf') ?? field(slip, 'alias_of') ?? field(slip, 'aliasTarget') ?? field(slip, 'alias_target');
        const listLegs = boundLegs(field(entry, 'legs'));
        const slipLegs = boundLegs(field(slip, 'legs'));
        if ((slipState && listState && slipState !== listState)
            || (slipCode && listCode && slipCode !== listCode)
            || (listState === 'alias' && slipAlias !== listAlias)
            || (listCode && slipCode && listLegs && slipLegs
              && listLegs !== slipLegs)
            || (slipCode && !listCode && ['lawful-empty',
              'named-exception', 'empty', 'locked'].includes(listState))) {
          throw new Error(`codes list and slip disagree for ${def[0]}`);
        }
      }
      if (!slipById.has(def[0])) slipById.set(def[0], entry);
    }
  } else {
    for (const [key, code] of Object.entries(codes.codes || {})) {
      const def = resolveDef({ category: key }) ?? resolveDef({ name: key });
      if (!def) { unknown.push({ category: key, name: key }); continue; }
      present.set(def[0], def);
      if (code && !codeById.has(def[0])) codeById.set(def[0], code);
    }
  }
  // Category id first, bounded display name shown, old name-only
  // input as fallback. The SportyBet link is rebuilt from a
  // shape-valid code, never joined from a raw code or trusted
  // from a recorded link.
  const rowFor = ([category, approvedName]) => {
    const slip = slipById.get(category) || {};
    const slipCode = validBookingCode(field(slip, 'code'));
    const mapCode = validBookingCode(codeById.get(category));
    const code = slipCode ?? mapCode;
    // Lane 4826: every recorded source is checked, so a
    // canonical slip link cannot mask a forged codes map link.
    // Lane 4848: forward the slip own recordedLinks too.
    // Lane 4864: one shared helper, each field read once, so a
    // shrinking-length proxy cannot hide a source past bound.
    const recorded = [...recordedLinkSources(slip),
      field(field(codes, 'loadUrls'), category),
      field(field(codes, 'load_urls'), category)];
    // codeIssuedAt is the per-slip mint stamp only. No fallback to
    // the document generatedAt: merge writes refresh that stamp,
    // so it would hide exactly the expired codes. Absent or
    // unparseable stays null and never flags expired.
    const issued = issuedStamp(slip, code, mapCode, slipCode);
    const rawLegs = field(slip, 'legs');
    const row = cleanServedRow({
      category,
      name: clean(field(slip, 'display_name') || field(slip, 'name') || null),
      code: code ?? field(slip, 'code') ?? codeById.get(category) ?? null,
      recordedLinks: recorded,
      linkStatus: field(slip, 'linkStatus'),
      legs: rawLegs,
      combinedOdds: field(slip, 'combined_odds')
        ?? field(slip, 'combinedOdds'),
      status: field(slip, 'status') ?? field(slip, 'state')
        ?? field(entryById.get(category), 'status')
        ?? (code ? 'booked' : 'empty'),
      aliasOf: field(slip, 'aliasOf') ?? field(slip, 'alias_of') ?? field(slip, 'aliasTarget') ?? field(slip, 'alias_target')
        ?? field(entryById.get(category), 'aliasOf') ?? field(entryById.get(category), 'alias_of') ?? field(entryById.get(category), 'aliasTarget') ?? field(entryById.get(category), 'alias_target'),
      shortfall: code ? clean(field(slip, 'shortfall') || null)
        : ((field(slip, 'code') || codeById.get(category))
          ? INVALID_CODE_LABEL
          : 'empty: below floor or no clean legs, never padded'),
      label: category === 'lottery_ticket'
        ? 'Lottery ticket: long slip, honest hit rate is low.' : null,
    }, { category, name: approvedName });
    // BG-02: trimmer only when the run folder carries leg detail
    // with confidence. Count-only slips stay null, never guessed.
    // Leg inputs are read once through field and bounded before the
    // shared maths runs, matching the rest of this served row.
    const bounded = (v) => typeof v === 'string' ? clean(v.slice(0, 200)) : null;
    const trimmer = code && Array.isArray(rawLegs) && rawLegs.length <= 200
      ? slipTrimmer(rawLegs.map((l) => ({
          game: bounded(field(l, 'game')),
          home: bounded(field(l, 'home')),
          away: bounded(field(l, 'away')),
          market: bounded(field(l, 'market')),
          pick: bounded(field(l, 'pick')),
          selection: bounded(field(l, 'selection')),
          outcome: bounded(field(l, 'outcome')),
          odds: num(field(l, 'odds')),
          confidencePct: num(field(l, 'confidencePct') ?? field(l, 'c_hat')),
        })))
      : null;
    return { ...row, ...issued, trimmer };
  };
  const slips = fenceAliases(BOARD_51_DEFS.map((d) => rowFor([d.category, d.name])));
  // The 3 odds slip is the one Free Trial code, shown one time only
  // through the account reveal. It is kept apart from the thirteen
  // paid categories so no surface can serve it by accident. The
  // enhanced variant is a different slip and never substitutes.
  const freeTrialSlip = rowFor(FREE_TRIAL_DEF);
  // B8 claim identity, computed from the raw slip legs before
  // rowFor strips them to a count. Hashes only; the code itself
  // never enters the identity. Missing generation, leg identity,
  // or code leaves identity null and the claim refuses
  // board_identity_unbound without consuming the reveal.
  const rawTrial = slipById.get('three_odds');
  const generationId = codes.generation_id || codes.generationId
    || codes.board_generation || verdictsDoc.generation_id
    || verdictsDoc.generationId || null;
  const genOf = (doc) => ['generation_id', 'generationId',
    'board_generation'].map((f) => field(doc, f)).filter(Boolean);
  const gens = new Set([codes, verdictsDoc,
    field(codes, 'featured12'), field(verdictsDoc, 'featured12'),
    ...(Array.isArray(field(field(codes, 'featured12'), 'slips'))
      ? field(field(codes, 'featured12'), 'slips') : []),
    ...(Array.isArray(field(field(verdictsDoc, 'featured12'), 'slips'))
      ? field(field(verdictsDoc, 'featured12'), 'slips') : []),
    ...(Array.isArray(field(featuredRaw, 'slips'))
      ? field(featuredRaw, 'slips') : []),
    ...(Array.isArray(codes.codes) ? codes.codes : []),
    ...(codes.slips || []), ...(verdictsDoc.verdicts || []),
  ].flatMap(genOf).map(String));
  if (gens.size > 1) {
    throw new Error('board generation mismatch: mixed generation board refuses');
  }
  const boardDate = verdictsDoc.date || codes.date || null;
  let freeTrialClaim = null;
  if (validBookingCode(rawTrial?.code) && generationId && boardDate
    && Array.isArray(rawTrial.legs) && rawTrial.legs.length) {
    const tuples = [];
    let bound = true;
    for (const leg of rawTrial.legs) {
      const event = leg?.eventId ?? leg?.event_id ?? leg?.fixtureId;
      const market = leg?.market ?? leg?.market_name;
      const outcome = leg?.outcome ?? leg?.selection;
      if (!event || !market || !('specifier' in (leg || {})) || !outcome) {
        bound = false; break;
      }
      tuples.push([String(event), String(market),
        String(leg.specifier ?? ''), String(outcome)]);
    }
    if (bound) {
      tuples.sort((a, b) => JSON.stringify(a).localeCompare(JSON.stringify(b)));
      const hash = (kind, value) => createHash('sha256')
        .update(`free-trial-b8:${kind}:${value}`).digest('hex');
      freeTrialClaim = { category: 'three_odds', boardDate,
        generationId: String(generationId),
        legIdentityHash: hash('legs', JSON.stringify(tuples)),
        codeHash: hash('code', String(rawTrial.code)),
        legCount: rawTrial.legs.length,
        combinedOdds: num(rawTrial.combined_odds ?? rawTrial.combinedOdds) };
    }
  }
  const earlyOvernight = present.has('overnight') ? rowFor(['overnight', 'Overnight']) : null;
  const stripped = (kind) => ALL_DEFS
    .filter(([id, , k]) => k === kind && present.has(id)).map(strippedRow);
  const shadowStripped = stripped('shadow');
  const retiredStripped = stripped('retired');
  const fixtures = verdicts.map((v) => ({
    eventId: v.eventId || null,
    home: clean(v.home || ''), away: clean(v.away || ''), league: clean(v.league || ''),
    kickoffWat: v.kickoff_wat || null,
    decision: v.verdict === 'SELECTION' ? 'selection' : 'no_bet',
    pick: v.verdict === 'SELECTION' ? clean([v.market, v.outcome].filter(Boolean).join(' ') || null) : null,
    market: v.verdict === 'SELECTION' ? clean(v.market || null) : null,
    selection: v.verdict === 'SELECTION' ? clean(v.outcome || null) : null,
    odds: num(v.odds), confidencePct: num(v.c_hat),
    marketShrunkPct: num(v.confidence_market_shrunk_pct),
    lbEv: num(v.lb_ev), thinData: Boolean(v.thin_data),
    labels: Array.isArray(v.gate_labels) ? v.gate_labels : [],
    xgLabel: xgLabelForVerdict(v), xgProvenance: xgProvenance(v),
    rationale: boundFeedText(clean(v.rationale || v.no_bet_reason || null), 1000),
    runnerUp: v.story_runner_up ? boundFeedText(clean(typeof v.story_runner_up === 'string' ? v.story_runner_up : JSON.stringify(v.story_runner_up)), 1000) : null,
    // Promise 25: presence only, raw research text stays in the bundle.
    research: Object.fromEntries(RESEARCH_FIELDS.map(([key]) => [key,
      researchCoverage(v).present.includes(key)])),
  })).map((f) => ({ ...f, explanation: explainPick(f) }));
  const feelingLucky = { status: 'whatsapp_only', available: false, date: null, code: null, loadUrl: null, linkStatus: 'no_code', totalOdds: null, legs: [], note: 'Feeling Lucky is sent on WhatsApp once daily. It is never served in the app or dashboard.' };
  const selections = fixtures.filter((f) => f.decision === 'selection');
  return {
    status: 'published',
    date: verdictsDoc.date || codes.date || null,
    run: codes.date || null,
    // Lane 4922: generated time through the shared timestamp
    // bound, never the raw codes or verdicts value.
    generatedAt: boundTimestamp(codes.generated_at_utc)
      ?? boundTimestamp(verdictsDoc.generated_at_utc),
    // Generation identity for closeout binding. A board without a
    // recorded generation stays null and readiness callers refuse
    // it by name instead of binding date and source alone.
    generationId: generationId ? String(generationId) : null,
    source,
    slips, freeTrialSlip, freeTrialClaim, earlyOvernight, shadowStripped, retiredStripped,
    // Same canonical precedence as the signed allowlist: top
    // level, then codes, then verdicts, empty never shadowing
    // a booked copy.
    featured12: canonicalFeatured12(featuredRaw,
      field(codes, 'featured12'),
      field(verdictsDoc, 'featured12')),
    unknownRows: mergeUnknownRows([], unknown), fixtures, feelingLucky,
    // Internal full surface. boardForTier always recomputes it
    // per tier before serving, so no tier reads this copy.
    board51: dashboard51Surface({ categories: slips, freeTrialSlip,
      earlyOvernight, shadowStripped, retiredStripped,
      unknownRows: mergeUnknownRows([], unknown) }, { tier: 'odogwu' }),
    board63: dashboard63Surface({ categories: slips, freeTrialSlip,
      earlyOvernight, featured12: canonicalFeatured12(featuredRaw,
        field(codes, 'featured12'), field(verdictsDoc, 'featured12')),
      unknownRows: mergeUnknownRows([], unknown) }, { tier: 'odogwu' }),
    coverage: boardCoverage(fixtures,
      Array.isArray(verdictsDoc.fixture_universe_event_ids)
        ? verdictsDoc.fixture_universe_event_ids
        : Array.isArray(codes.fixture_universe_event_ids)
          ? codes.fixture_universe_event_ids
          : dir ? runFolderUniverse(dir) : null),
    counts: { fixtures: fixtures.length, selections: selections.length, noBets: fixtures.length - selections.length, bookedSlips: slips.filter((s) => s.code).length },
    note: 'Clean slips ship short or empty, never padded. Negative lower-bound EV legs ship only on the labelled Lottery slip.',
  };
}


const unknownBoard = (reason) => ({ status: 'unknown', reason, date: null,
  slips: [], fixtures: [], coverage: boardCoverage([]),
  counts: { fixtures: 0, selections: 0, noBets: 0, bookedSlips: 0 },
  note: 'Board state is unknown. No codes are served from an unverified board.' });

// Deployed means staging or production in any mode slot, the same
// spellings the environment gate accepts, or the explicit signed
// board switch. Local mode keeps the labelled run folder read.
export function boardRequiresSignedBundle(env = {}) {
  if (['1', 'true', 'yes', 'on'].includes(
    String(env.GOAT_BOARD_REQUIRE_SIGNED ?? '').trim().toLowerCase())) return true;
  return ['NODE_ENV', 'GOAT_ENV', 'APP_ENV', 'ENVIRONMENT'].some((slot) =>
    ['production', 'prod', 'staging', 'stage', 'preview'].includes(
      String(env[slot] ?? '').trim().toLowerCase()));
}

const lagosDate = (ms) => new Date(ms + 3600e3).toISOString().slice(0, 10);

// Verify before any field is read. Signature, fingerprint, key id,
// issue and expiry times, board date for today in Lagos, category
// version and the exact thirteen category ids all sit inside or
// beside the signed payload. One failure means unknown, no codes.
// Reads never consume the sequence, so a second read of the same
// genuine bundle still serves instead of reading as a replay.
function loadSignedBoard(dir, env, now) {
  const path = dir ? join(dir, SIGNED_BUNDLE_FILE) : null;
  if (!path || !existsSync(path)) return unknownBoard('signed_bundle_missing');
  const publicKey = String(env.BUNDLE_SIGNING_PUBLIC_KEY || '')
    .replace(/\\n/g, '\n').trim();
  if (!publicKey) return unknownBoard('signed_bundle_key_missing');
  const envelope = readJson(path);
  const payload = envelope?.payload;
  const nowMs = (now instanceof Date ? now : new Date(now ?? Date.now())).getTime();
  // Lane807: strict parse. An overflow expiry inside the signed
  // string must never extend validity by rolling forward.
  const issuedMs = parseStrictTimestampMs(envelope?.issuedAt);
  const expiresMs = parseStrictTimestampMs(envelope?.expiresAt);
  const categoryIds = Array.isArray(payload?.categories)
    ? payload.categories.map((c) => c?.category) : [];
  const ok = envelope && payload && typeof payload === 'object'
    && envelope.algorithm === 'Ed25519'
    && typeof envelope.signature === 'string' && envelope.signature
    && (!env.BUNDLE_SIGNING_KEY_ID || envelope.keyId === env.BUNDLE_SIGNING_KEY_ID)
    && Number.isInteger(envelope.sequence) && envelope.sequence >= 1
    && Number.isFinite(issuedMs) && issuedMs <= nowMs + 5 * 60 * 1000
    && Number.isFinite(expiresMs) && expiresMs > nowMs
    && payload.date === lagosDate(nowMs)
    && [BOARD_CATEGORY_VERSION, 'approved-13-v1']
      .includes(payload.categoryVersion)
    && ((categoryIds.length === BOARD_51_DEFS.length
        && BOARD_51_DEFS.every((c, i) => categoryIds[i] === c.category))
      || (categoryIds.length === CATEGORY_DEFS.length
        && CATEGORY_DEFS.every((c) => categoryIds.includes(c.category))))
    && payload.codes && typeof payload.codes === 'object'
    && payload.codes.date === payload.date
    && payload.verdicts && typeof payload.verdicts === 'object'
    && (!payload.verdicts.date || payload.verdicts.date === payload.date)
    && envelope.fingerprint === fingerprint(payload);
  if (!ok) return unknownBoard('signed_bundle_unverified');
  const { signature, algorithm, ...signed } = envelope;
  let verified = false;
  try {
    verified = verify(null, Buffer.from(canonicalJson(signed)), publicKey,
      Buffer.from(signature, 'base64'));
  } catch { verified = false; }
  if (!verified) return unknownBoard('signed_bundle_unverified');
  return { ...buildBoard(payload.codes, payload.verdicts, null,
      'signed-bundle', field(payload, 'featured12')),
    bundleSequence: envelope.sequence, bundleKeyId: envelope.keyId ?? null };
}

export function loadBoard({ dir = findBoardDir(), env = process.env, now = new Date() } = {}) {
  if (boardRequiresSignedBundle(env)) return loadSignedBoard(dir, env, now);
  if (!dir || !existsSync(join(dir, 'codes.json'))) {
    return { status: 'empty', reason: 'no_board_published', date: null, slips: [], fixtures: [], coverage: boardCoverage([]), counts: { fixtures: 0, selections: 0, noBets: 0, bookedSlips: 0 } };
  }
  const codes = readJson(join(dir, 'codes.json'));
  if (!codes) return { status: 'withheld', reason: 'board_unreadable', date: null, slips: [], fixtures: [], coverage: boardCoverage([]), counts: { fixtures: 0, selections: 0, noBets: 0, bookedSlips: 0 } };
  const verdictsDoc = readJson(join(dir, 'verdicts.json')) || {};
  return buildBoard(codes, verdictsDoc, dir, 'local-run-folder');
}

// Promise 13: tiered daily report shape. Sections name what the tier
// gets; codes only ride in slips for paid tiers, never in a preview.
const REPORT_SECTIONS = {
  'free-trial': ['free-trial-three-odds'],
  jjc: ['daily-board', 'slip-categories'],
  'obong-owo': ['daily-board', 'all-fixtures', 'slip-categories', 'specialist'],
  odogwu: ['early-report', 'daily-board', 'all-fixtures', 'slip-categories', 'specialist'],
};
function dailyReport(board, tier, slips, freeTrialSlip = null, board51 = []) {
  const preview = tier === 'free-trial';
  return {
    tier, date: board.date, access: preview ? 'preview' : 'full',
    sections: REPORT_SECTIONS[tier] ?? REPORT_SECTIONS['free-trial'],
    counts: board.counts, coverage: cleanCoverage(board.coverage,
      snapshotRows(field(board, 'fixtures'), 2000)
        .map(cleanFixture).filter(Boolean)),
    // Promise 14: all 13 categories listed. Preview rows are locked
    // names only, with no code, legs or odds to leak.
    board51,
    categories: preview
      ? [{ category: 'three_odds', name: '3 odds',
          code: validBookingCode(freeTrialSlip?.code),
          bookmaker: sportyBetLoadUrl(freeTrialSlip?.code) ? 'SportyBet' : null,
          loadUrl: sportyBetLoadUrl(freeTrialSlip?.code),
          linkStatus: linkStatusFor(freeTrialSlip?.code,
            recordedLinkSources(freeTrialSlip),
            field(freeTrialSlip, 'linkStatus')),
          legs: validBookingCode(freeTrialSlip?.code) ? boundLegs(freeTrialSlip?.legs) : 0,
          combinedOdds: validBookingCode(freeTrialSlip?.code)
            ? boundOdds(freeTrialSlip?.combinedOdds) : null,
          status: validBookingCode(freeTrialSlip?.code) ? 'booked' : 'empty',
          locked: !validBookingCode(freeTrialSlip?.code) },
        ...CATEGORY_DEFS.map((c) => ({ category: c.category, name: c.name, code: null,
          bookmaker: null, loadUrl: null, linkStatus: 'no_code', locked: true }))]
      : slips.filter((x) => resolveDef(x)
          && resolveDef(x)[2] !== 'retired')
          .map((x) => ({ category: x.category,
            name: safeDisplayName(x.name, BOARD_51_DEFS.find((d) => d.category === x.category)?.name ?? x.category),
            code: validBookingCode(x.code),
            bookmaker: sportyBetLoadUrl(x.code) ? 'SportyBet' : null,
            loadUrl: sportyBetLoadUrl(x.code),
            linkStatus: linkStatusFor(x.code,
              recordedLinkSources(x),
              field(x, 'linkStatus')),
            legs: validBookingCode(x.code) ? boundLegs(x.legs) : 0,
            combinedOdds: validBookingCode(x.code) ? boundOdds(x.combinedOdds) : null,
            status: validBookingCode(x.code)
              ? (['alias', 'short'].includes(x.status) ? x.status : 'booked')
              : (['empty', 'lawful-empty', 'named-exception', 'locked']
                .includes(x.status) ? x.status : 'empty'),
            ...(x.status === 'alias' && validBookingCode(x.code)
              ? { aliasOf: field(x, 'aliasOf') ?? field(x, 'alias_of') ?? field(x, 'aliasTarget') ?? field(x, 'alias_target') } : {}),
            codeIssuedAt: field(x, 'codeIssuedAt') ?? null,
            codeExpired: field(x, 'codeExpired') === true,
            locked: false, trimmer: x.trimmer ?? null })),
    note: preview
      ? 'Free Trial is simple: sign up, and the next day 3 odds code is sent to your dashboard one time only if you have never received it. It stays visible for 24 hours, then disappears. Every other code and the full fixtures need a paid plan.'
      : 'Daily report for your plan. Empty categories ship empty, never padded.',
  };
}


// Lane 4785 top level fence for the published view: fixtures,
// coverage, and the free trial claim are rebuilt from allowlists,
// never carried raw from a hand built board. A hostile code,
// link, or markup value in any of them has no field to ride in.
// Lane 4806: retained feed text refuses script scheme
// spellings, javascript, data, and vbscript, including
// whitespace and control character obfuscation, so a scheme
// never echoes in a fixture rationale or coverage issue.
// Lane 4824: scheme boundary, honest Metadata: passes,
// java script: obfuscation refuses.
const scriptScheme = (value) => /(?:^|[^A-Za-z0-9])(?:j[\x00-\x20\x7f]*a[\x00-\x20\x7f]*v[\x00-\x20\x7f]*a[\x00-\x20\x7f]*s[\x00-\x20\x7f]*c[\x00-\x20\x7f]*r[\x00-\x20\x7f]*i[\x00-\x20\x7f]*p[\x00-\x20\x7f]*t|d[\x00-\x20\x7f]*a[\x00-\x20\x7f]*t[\x00-\x20\x7f]*a|v[\x00-\x20\x7f]*b[\x00-\x20\x7f]*s[\x00-\x20\x7f]*c[\x00-\x20\x7f]*r[\x00-\x20\x7f]*i[\x00-\x20\x7f]*p[\x00-\x20\x7f]*t)[\x00-\x20\x7f]*:/i.test(value);
const codeShapedText = (value) =>
  value.split(/[^A-Za-z0-9]+/).filter(Boolean).some((t) =>
    /^[A-Za-z0-9]{6}$/.test(t) && /[A-Za-z]/.test(t)
    && (/[0-9]/.test(t) || t === t.toUpperCase()));
const boundFeedText = (value, max = 240) => typeof value === 'string'
  && value.length <= max && !/[<>]/.test(value)
  && !scriptScheme(value) && !codeShapedText(value) && !codePhrasing(value)
  && !value.split(/[^A-Za-z0-9]+/).filter(Boolean).some((tok) =>
    /^[A-Za-z]{6}$/.test(tok) && /[A-Z]/.test(tok) && /[a-z]/.test(tok)
    && tok !== tok[0].toUpperCase() + tok.slice(1).toLowerCase())
  ? value : null;
// Exact shape researchCoverage generates: three named fields, each
// present or not publicly available, fixed closing sentence.
const COVERAGE_LABEL_SHAPE = /^Research coverage: form (?:present|not publicly available), head-to-head (?:present|not publicly available), injuries (?:present|not publicly available)\. Gaps are stated, never filled in\.$/;
const coverageLabelShape = (value) => typeof value === 'string'
  && COVERAGE_LABEL_SHAPE.test(value) ? value : null;
const boundFeedId = (value) => typeof value === 'string'
  && (/^sr:match:\d+$/.test(value)
    || /^gen-\d{4}-\d{2}-\d{2}(-(main|early))?$/.test(value)
    || /^\d{4}-\d{2}-\d{2}-(main|early)_\d+$/.test(value)
    || /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(value)
    || value === 'hundred_odds'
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
function cleanFixture(f) {
  if (!f || typeof f !== 'object') return null;
  const explanation = field(f, 'explanation');
  const out = {
    eventId: boundFeedId(field(f, 'eventId')),
    home: boundFeedText(field(f, 'home'), 120),
    away: boundFeedText(field(f, 'away'), 120),
    league: boundFeedText(field(f, 'league'), 120),
    kickoffWat: boundFeedText(field(f, 'kickoffWat'), 64),
    decision: ['selection', 'no_bet'].includes(field(f, 'decision'))
      ? field(f, 'decision') : 'no_bet',
    pick: boundFeedText(field(f, 'pick'), 160),
    odds: num(field(f, 'odds')),
    confidencePct: num(field(f, 'confidencePct')),
    marketShrunkPct: num(field(f, 'marketShrunkPct')),
    lbEv: num(field(f, 'lbEv')),
    thinData: field(f, 'thinData') === true,
    labels: snapshotRows(field(f, 'labels'), 20)
      .map((v) => boundFeedText(v, 120)).filter(Boolean),
    xgLabel: xgLabelShape(field(f, 'xgLabel'), field(f, 'decision'), field(f, 'xgProvenance')),
    xgProvenance: field(f, 'xgProvenance') && typeof field(f, 'xgProvenance') === 'object' ? xgProvenance(field(f, 'xgProvenance')) : null,
    rationale: boundFeedText(field(f, 'rationale'), 1000),
    runnerUp: boundFeedText(field(f, 'runnerUp'), 1000),
    explanation: explanation && typeof explanation === 'object' ? {
      probabilityPct: num(field(explanation, 'probabilityPct')),
      lowerBoundEv: num(field(explanation, 'lowerBoundEv')),
      story: boundFeedText(field(explanation, 'story'), 1000),
      alternative: boundFeedText(field(explanation, 'alternative'), 1000),
      odds: num(field(explanation, 'odds')),
      missing: snapshotRows(field(explanation, 'missing'), 20)
        .map((v) => boundFeedText(v, 60)).filter(Boolean),
      note: boundFeedText(field(explanation, 'note')),
      // Promise 25: only the exact generated coverage label shape
      // survives the fence. Arbitrary text planted in that field
      // is refused, so raw research can never ride in as a label.
      coverageLabel: coverageLabelShape(field(explanation, 'coverageLabel')),
    } : null,
  };
  if (codePhrasing([field(f, 'eventId'), out.home, out.away, out.league, out.pick,
    out.kickoffWat, out.rationale, out.runnerUp, out.explanation?.story,
    out.explanation?.alternative, out.explanation?.note,
    ...(out.explanation?.missing ?? []),
    ...Object.values(out.xgProvenance ?? {}),
    ...(out.labels ?? [])].filter(Boolean).join(' '))) {
    for (const f of ['eventId', 'home', 'away', 'league', 'pick',
      'kickoffWat', 'rationale', 'runnerUp']) out[f] = null;
    out.labels = [];
    out.xgProvenance = null;
    out.xgLabel = null;
    if (out.explanation) {
      out.explanation.story = null;
      out.explanation.alternative = null;
      out.explanation.note = null;
      out.explanation.missing = [];
    }
  }
  return out;
}
function cleanCoverage(coverage, fixtures) {
  if (!coverage || typeof coverage !== 'object') return boardCoverage(fixtures);
  const counts = field(coverage, 'counts');
  const ids = (value) => snapshotRows(value, 100)
    .map(boundFeedId).filter(Boolean);
  const out = {
    status: ['complete', 'incomplete', 'universe-not-supplied']
      .includes(field(coverage, 'status'))
      ? field(coverage, 'status') : 'universe-not-supplied',
    complete: field(coverage, 'complete') === true,
    universeSupplied: field(coverage, 'universeSupplied') === true,
    counts: {
      expected: boundLegs(field(counts, 'expected')),
      accounted: boundLegs(field(counts, 'accounted')),
      selections: boundLegs(field(counts, 'selections')),
      noBets: boundLegs(field(counts, 'noBets')),
      problems: boundLegs(field(counts, 'problems')),
    },
    missingEventIds: ids(field(coverage, 'missingEventIds')),
    extraEventIds: ids(field(coverage, 'extraEventIds')),
    duplicateEventIds: ids(field(coverage, 'duplicateEventIds')),
    problems: snapshotRows(field(coverage, 'problems'), 100)
      .map((problem) => ({
      eventId: boundFeedId(field(problem, 'eventId')),
      issue: boundFeedText(field(problem, 'issue'), 80),
    })),
    truncated: field(coverage, 'truncated') === true,
    note: boundFeedText(field(coverage, 'note'))
      ?? 'Coverage is stated from the board audit, never estimated.',
  };
  if (codePhrasing([out.note,
    ...snapshotRows(field(coverage, 'missingEventIds'), 100),
    ...snapshotRows(field(coverage, 'extraEventIds'), 100),
    ...snapshotRows(field(coverage, 'duplicateEventIds'), 100),
    ...snapshotRows(field(coverage, 'problems'), 100)
      .flatMap((problem) => [field(problem, 'eventId'),
        field(problem, 'issue')])]
    .filter(Boolean).join(' '))) {
    out.note = 'Coverage is stated from the board audit, never estimated.';
    out.missingEventIds = [];
    out.extraEventIds = [];
    out.duplicateEventIds = [];
    out.problems = out.problems.map((problem) => (
      { eventId: null, issue: null }));
  }
  return out;
}
function cleanFreeTrialClaim(claim) {
  if (!claim || typeof claim !== 'object') return null;
  const hash = (value) => typeof value === 'string'
    && /^[a-f0-9]{64}$/.test(value) ? value : null;
  const legIdentityHash = hash(field(claim, 'legIdentityHash'));
  const codeHash = hash(field(claim, 'codeHash'));
  const generationId = boundFeedId(field(claim, 'generationId'));
  const boardDate = typeof field(claim, 'boardDate') === 'string'
    && /^\d{4}-\d{2}-\d{2}$/.test(field(claim, 'boardDate'))
    ? field(claim, 'boardDate') : null;
  if (field(claim, 'category') !== 'three_odds'
    || !legIdentityHash || !codeHash || !generationId || !boardDate) return null;
  return { category: 'three_odds', boardDate, generationId,
    legIdentityHash, codeHash,
    legCount: boundLegs(field(claim, 'legCount')),
    combinedOdds: boundOdds(field(claim, 'combinedOdds')) };
}

// Tiered delivery: the Free Trial user sees the 3 odds slip code one
// time only, and no other code. The account layer records the reveal
// and passes the revealed slip in explicitly. Without that explicit
// slip this fence serves no code at all, so a repeated read, a chat
// prompt, or an anonymous read can never show the code a second time.
// Paid tiers see slips and all fixtures. Entitlement decides, never client.
const codePhrasing = (t) => {
  if (typeof t !== 'string') return false;
  const words = t.toLowerCase().split(/[^a-z0-9]+/).filter(Boolean);
  const stems = ['code', 'book', 'reference', 'voucher', 'coupon',
    'slip', 'ticket', 'redeem', 'enter', 'paste', 'load', 'ref',
    'token', 'key', 'pin', 'use', 'apply', 'unlock', 'claim',
    'password', 'secret', 'access', 'entry', 'login', 'passphrase', 'share',
    'otp', 'auth', 'credential', 'passkey', 'promo', 'serial', 'identifier', 'identity',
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
  const isTrigger = (w) => w.includes('code')
    || stems.some((stem) => w.startsWith(stem)
      || (w.length - stem.length <= 2 && (w.includes(stem)
        || w.replace(/[0-9]/g, (d) => ({ 0: 'o', 3: 'e' }[d] ?? ''))
          .includes(stem))));
  if (words.some((w) => w.length >= 9
    && stems.some((stem) => w.includes(stem)))) return true;
  if (!words.some(isTrigger)) return false;
  if (words.some((w) => w.length >= 6 && !isTrigger(w))) return true;
  const shorts = words.filter((w) => w.length < 6 && !isTrigger(w));
  for (let i = 0; i < shorts.length; i += 1) {
    let joined = '';
    for (let j = i; j < shorts.length && joined.length < 12; j += 1) {
      joined += shorts[j];
      if (j > i && joined.length >= 6) return true;
    }
  }
  return false;
};
const scrubFeedText = (t) => t && !/\b[A-Z0-9]{6}\b/.test(t)
  && !codePhrasing(t)
  && !t.split(/[^A-Za-z0-9]+/).filter(Boolean).some((tok) =>
    /^[A-Za-z]{6}$/.test(tok) && /[A-Z]/.test(tok) && /[a-z]/.test(tok)
    && tok !== tok[0].toUpperCase() + tok.slice(1).toLowerCase())
  ? t : null;
export function boardForTier(board, tier = 'free-trial', { freeTrialSlip = null, freeTrialRevealState = null } = {}) {
  const feelingLucky = { status: 'whatsapp_only', available: false, code: null, loadUrl: null, linkStatus: 'no_code', legs: [], note: 'Feeling Lucky is sent on WhatsApp once daily. It is never served in the app or dashboard.' };
  // Allowlist, never denylist: a corrupt or renamed entitlement tier
  // must fall to the free summary, not unlock the full board. The
  // old check granted full access to any non-empty unknown string.
  const knownTier = typeof tier === 'string' && Object.hasOwn(REPORT_SECTIONS, tier) ? tier : 'free-trial';
  if (knownTier !== tier) freeTrialSlip = null;
  const safe = board && typeof board === 'object' && !Array.isArray(board) ? board : null;
  const boundCounts = (value) => ({
    fixtures: boundLegs(field(value, 'fixtures')),
    selections: boundLegs(field(value, 'selections')),
    noBets: boundLegs(field(value, 'noBets')),
    bookedSlips: boundLegs(field(value, 'bookedSlips')),
  });
  const boundText = (value, fallback) => {
    const t = typeof value === 'string' ? clean(value).trim() : '';
    return t && t.length <= 240 && !/[<>]/.test(t)
      && !scriptScheme(t) ? t : fallback;
  };
  const boundDate = (value) => typeof value === 'string'
    && /^\d{4}-\d{2}-\d{2}$/.test(value) ? value : null;
  if (!safe || field(safe, 'status') !== 'published') {
    // Unpublished means no codes served, whatever a hand built
    // board object carries. The view is rebuilt from an
    // allowlist, so raw categories, slips, and Feeling Lucky
    // have no field to ride in, published or not.
    const status = ['withheld', 'empty', 'unknown']
      .includes(field(safe, 'status')) ? field(safe, 'status') : 'unknown';
    const counts = boundCounts(field(safe, 'counts'));
    return { status,
      reason: (() => { const r = boundText(field(safe, 'reason'),
        'no_board_published');
        return scrubFeedText(r) ?? 'no_board_published'; })(),
      date: boundDate(field(safe, 'date')), counts,
      coverage: boardCoverage([]),
      note: 'No board published yet. Empty is honest, never padded.',
      tier: knownTier, access: 'none', feelingLucky,
      categories: [], slips: [], fixtures: [],
      freeTrialSlip: null, earlyOvernight: null,
      unknownRows: (() => { const rows = mergeUnknownRows([], field(safe, 'unknownRows'));
        const text = rows.flatMap((r) => [r.category, r.name]).join(' ');
        return codePhrasing(text) ? rows.map((r) => ({ ...r, category: 'unknown', name: 'Unnamed category' })) : rows; })(),
      shadowStripped: [], retiredStripped: [],
      featured12: emptyFeatured12('no_board_published'),
      board51: dashboard51Surface({}, { tier: 'free-trial' }),
      board63: dashboard63Surface({}, { tier: 'free-trial' }),
      dailyReport: { tier: knownTier,
        date: boundDate(field(safe, 'date')), access: 'none',
        sections: [], categories: [], counts,
        board51: dashboard51Surface({}, { tier: 'free-trial' }),
        note: 'No board published yet. Empty is honest, never padded.' } };
  }
  // Served slip rows are rebuilt from the shared allowlist:
  // bounded name, label, legs and odds, link rebuilt from the
  // code, alias fields dropped, even on a hand built board
  // that never went through buildBoard.
  let wholeJoinClear = false;
  const cleanSlip = (slip) => {
    const def = resolveDef(slip);
    const cleaned = cleanServedRow(slip,
      { category: def?.[0] ?? null, name: def?.[1] ?? null });
    // codeIssuedAt is the per-slip mint stamp only. A board row
    // from buildBoard carries booked_at_utc itself; a hand built
    // board carrying only codeIssuedAt exposes null. Never
    // fall back to the document generatedAt. Absent or
    // unparseable stays null and never flags expired.
    if (wholeJoinClear) {
      cleaned.shortfall = null;
      cleaned.label = cleaned.code ? 'Booked.'
        : 'Empty today: no clean legs qualified. Ships empty, never padded.';
      if (def) { cleaned.name = def[1]; cleaned.display_name = def[1]; }
    }
    return {
      ...cleaned,
      ...issuedStamp(slip, cleaned.code),
    };
  };
  const boardSlips = snapshotRows(field(safe, 'slips'), 512)
    .map(cleanSlip);
  const boardFixtures = snapshotRows(field(safe, 'fixtures'), 2000)
    .map(cleanFixture).filter(Boolean);
  const counts = field(safe, 'counts')
    && typeof field(safe, 'counts') === 'object'
    ? boundCounts(field(safe, 'counts'))
    : { fixtures: boardFixtures.length, selections: 0, noBets: 0, bookedSlips: 0 };
  // Board level allowlist: raw categories, selections, and
  // Feeling Lucky from a hand built board never ride through.
  // Categories served are the fenced user slips, added below.
  const view = {
    status: 'published', date: boundDate(field(safe, 'date')),
    run: boundDate(field(safe, 'run')),
    // Lane 4922: same shared timestamp bound as every other
    // served path, so bidi or newline text reads null here.
    generatedAt: boundTimestamp(field(safe, 'generatedAt')),
    source: scrubFeedText(boundText(field(safe, 'source'), null)),
    slips: boardSlips, fixtures: boardFixtures, counts,
    coverage: cleanCoverage(field(safe, 'coverage'), boardFixtures),
    synthetic: field(safe, 'synthetic') === true,
    codeLabel: field(safe, 'synthetic') === true
      ? 'Synthetic fixture codes. Not real booking codes, not bookable.'
      : null,
    note: (() => { const n = boundText(field(safe, 'note'),
      'Clean slips ship short or empty, never padded.');
      return scrubFeedText(n)
        ?? 'Clean slips ship short or empty, never padded.'; })(),
    unknownRows: mergeUnknownRows([], field(safe, 'unknownRows')),
    shadowStripped: mergeUnknownRows([], field(safe, 'shadowStripped'))
      .map((r) => ({ ...r, status: 'shadow-stripped' })),
    retiredStripped: mergeUnknownRows([], field(safe, 'retiredStripped'))
      .map((r) => ({ ...r, status: 'retired-stripped' })),
    freeTrialClaim: cleanFreeTrialClaim(field(safe, 'freeTrialClaim')),
    bundleSequence: Number.isInteger(field(safe, 'bundleSequence'))
      ? field(safe, 'bundleSequence') : null,
    bundleKeyId: scrubFeedText(boundText(field(safe, 'bundleKeyId'), null)),
    featured12: cleanFeatured12(field(safe, 'featured12')),
  };
  const suppliedNote = view.note
    === 'Clean slips ship short or empty, never padded.' ? null : view.note;
  const splitTexts = [...boardFixtures.flatMap((f) => [f.home, f.away,
      f.league, f.pick, f.rationale, f.runnerUp, ...(f.labels ?? [])]),
    ...boardSlips.flatMap((s) => [s.label, s.shortfall]),
    ...view.unknownRows.flatMap((r) => [r.category, r.name]),
    ...view.shadowStripped.flatMap((r) => [r.category, r.name]),
    ...view.retiredStripped.flatMap((r) => [r.category, r.name]),
    view.source, view.note, view.bundleKeyId, view.coverage?.note,
    ...boardFixtures.flatMap((f) => [f.kickoffWat, f.explanation?.story,
      f.explanation?.alternative, f.explanation?.note,
      ...(f.explanation?.missing ?? [])]),
    ...boardSlips.flatMap((s) => [s.name, s.trimmer?.note,
      s.trimmer?.warning,
      ...(s.trimmer?.weakestLegs ?? []).flatMap((l) => [l.game, l.market,
        l.selection])]),
    ...(view.coverage?.problems ?? []).flatMap((p) => [p.eventId,
      p.issue === 'no-bet-missing-reason' ? null : p.issue]),
    ...(view.coverage?.missingEventIds ?? []),
    ...(view.coverage?.extraEventIds ?? []),
    ...(view.coverage?.duplicateEventIds ?? []),
    ...boardFixtures.flatMap((f) => [f.eventId, f.xgProvenance?.xg_kind,
      f.xgProvenance?.xg_source]),
    field(field(field(safe, 'earlyOvernight'), 'trimmer'), 'note'),
    field(field(field(safe, 'earlyOvernight'), 'trimmer'), 'warning'),
    field(field(field(safe, 'freeTrialSlip'), 'trimmer'), 'note'),
    field(field(field(safe, 'freeTrialSlip'), 'trimmer'), 'warning'),
    field(field(safe, 'freeTrialSlip'), 'name'),
    ...(view.featured12?.slips ?? []).flatMap((s) => [s.shortfallReason,
      ...(s.legs ?? []).flatMap((l) => [l.fixture, l.market, l.outcome])]),
    field(field(safe, 'earlyOvernight'), 'name'),
    field(field(safe, 'earlyOvernight'), 'label'),
    field(field(safe, 'earlyOvernight'), 'shortfall'),
    field(field(safe, 'freeTrialSlip'), 'label'),
    field(field(safe, 'freeTrialSlip'), 'shortfall')];
  const splitPieces = splitTexts
    .filter((t) => typeof t === 'string')
    .flatMap((t) => t.toLowerCase().split(/[^a-z0-9]+/).filter(Boolean))
    .filter((w) => w.length <= 15
      && !['empty', 'today', 'clean', 'legs', 'qualified', 'ships',
        'never', 'padded', 'booked', 'lottery', 'ticket', 'long', 'slip',
        'honest', 'hit', 'rate', 'low', 'plain', 'strong', 'home', 'form']
        .includes(w));
  let boardSplitCue = false;
  for (let i = 0; i < splitPieces.length; i += 1) {
    let acc = '';
    for (let j = i; j < Math.min(i + 12, splitPieces.length); j += 1) {
      acc += splitPieces[j].toLowerCase();
      if (j > i && /^(code|book|reference|voucher|coupon|slip|ticket|redeem|enter|paste|load|ref|token|key|pin|use|apply|unlock|claim|password|secret|access|entry|login|passphrase|share|otp|auth|credential|passkey|promo|serial|identifier|identity|number|digits|sequence|link|confirmation|verification|receipt|id)$/.test(acc)) boardSplitCue = true;
    }
  }
  {
    const stemList = ['code', 'book', 'reference', 'voucher', 'coupon',
      'slip', 'ticket', 'redeem', 'enter', 'paste', 'load', 'ref', 'token',
      'key', 'pin', 'use', 'apply', 'unlock', 'claim', 'password', 'secret',
      'access', 'entry', 'login', 'passphrase', 'share', 'otp', 'auth',
      'credential', 'passkey', 'promo', 'serial', 'identifier', 'identity',
      'number', 'digits', 'sequence', 'link', 'confirmation',
      'verification', 'receipt', 'pass', 'reservation', 'order', 'invoice',
      'transaction', 'activation', 'giftcard', 'wager', 'stake',
      'permit', 'admission', 'boarding', 'checkout', 'payment', 'locator',
      'qr', 'handle', 'tag', 'badge', 'stamp', 'seal', 'cipher',
      'combination', 'combo', 'wallet', 'account', 'member', 'guest',
      'attendee', 'entrant', 'parlay', 'accumulator', 'acca',
      'authenticator', 'totp', 'faceid', 'touchid', 'fingerprint',
      'biometric', 'acknowledgement', 'pnr', 'itinerary', 'folio', 'stub', 'docket', 'checkin', 'manifest', 'waybill', 'consignment', 'airwaybill',
    'seatassignment', 'traveldocument', 'baggage', 'lading', 'embarkation', 'shipment', 'parcel', 'courier', 'tracking',
    'deliverynote', 'dispatchnote', 'delivery', 'freight', 'cargo',
    'betting', 'passengerrecord', 'entrypermit', 'bagtag', 'gatepass', 'bet', 'id'];
    let partials = new Set(['']);
    for (const w of splitPieces) {
      const next = new Set(partials);
      for (const acc of partials) {
        const joined = acc + w;
        if (acc && stemList.includes(joined)) boardSplitCue = true;
        if (stemList.some((stem) => stem.startsWith(joined))) next.add(joined);
      }
      partials = next;
    }
    const counts = new Map();
    const addCount = (w) => { if (w) counts.set(w, (counts.get(w) ?? 0) + 1); };
    for (const w of splitPieces) {
      addCount(w);
      addCount(w.replace(/[0-9]/g, (d) => ({ 0: 'o', 3: 'e' }[d] ?? '')));
      addCount(w.replace(/[0-9]/g, ''));
      const normW = w.replace(/[0-9]/g, (d) => ({ 0: 'o', 3: 'e' }[d] ?? ''));
      for (let i = 0; i < normW.length; i += 1) {
        for (let j = i + 3; j <= normW.length; j += 1) {
          const sub = normW.slice(i, j);
          if (normW.length - sub.length <= 3 && stemList.some((stem) => stem.startsWith(sub)
              || stem.endsWith(sub))) addCount(sub);
        }
      }
    }
    const canSegment = (stem) => {
      const go = (pos, used) => {
        if (pos === stem.length) return used.length > 1;
        for (let end = pos + 1; end <= stem.length; end += 1) {
          const piece = stem.slice(pos, end);
          const have = counts.get(piece) ?? 0;
          const taken = used.filter((x) => x === piece).length;
          if (have > taken && go(end, [...used, piece])) return true;
        }
        return false;
      };
      return go(0, []);
    };
    if (stemList.some(canSegment)) boardSplitCue = true;
  }
  if ((boardSplitCue && splitTexts.some((t) => typeof t === 'string'
      && /[a-z]{6,}/i.test(t)))
    || codePhrasing([view.source, suppliedNote, view.bundleKeyId,
    view.coverage?.note, view.freeTrialClaim?.generationId,
    field(field(safe, 'freeTrialClaim'), 'generationId'),
    ...snapshotRows(field(field(safe, 'coverage'), 'missingEventIds'), 100),
    ...snapshotRows(field(field(safe, 'coverage'), 'extraEventIds'), 100),
    ...snapshotRows(field(field(safe, 'coverage'), 'duplicateEventIds'), 100),
    ...snapshotRows(field(safe, 'fixtures'), 2000)
      .flatMap((fixture) => [field(fixture, 'home'), field(fixture, 'away'),
        field(fixture, 'league'), field(fixture, 'rationale')]),
    ...boardFixtures.flatMap((fixture) => [fixture.home, fixture.away,
      fixture.league, fixture.pick, fixture.rationale, fixture.runnerUp,
      fixture.kickoffWat, ...(fixture.labels ?? []),
      fixture.explanation?.story, fixture.explanation?.alternative,
      fixture.explanation?.note,
      ...(fixture.explanation?.missing ?? [])]),
    ...view.unknownRows.filter((row) => !(row.category === 'mystery_slip'
      && row.name === 'Mystery Slip'))
      .flatMap((row) => [row.category, row.name]),
    ...view.shadowStripped.flatMap((row) => [row.category, row.name]),
    ...view.retiredStripped.flatMap((row) => [row.category, row.name]),
    ...(view.featured12?.slips ?? []).flatMap((slip) => [
      slip.shortfallReason, slip.label,
      ...(slip.legs ?? []).flatMap((leg) => [leg.game, leg.fixture,
        leg.market, leg.selection, leg.outcome, leg.specifier])]),
    field(field(safe, 'earlyOvernight'), 'shortfall'),
    field(field(safe, 'earlyOvernight'), 'label'),
    field(field(safe, 'earlyOvernight'), 'name'),
    field(field(safe, 'freeTrialSlip'), 'shortfall'),
    field(field(safe, 'freeTrialSlip'), 'label'),
    field(field(safe, 'freeTrialSlip'), 'name'),
    ...boardSlips.flatMap((slip) => [
      ['Booked.', 'Lottery ticket: long slip, honest hit rate is low.']
        .includes(slip.label) ? null : slip.label,
      BOARD_51_DEFS.some((d) => d.name === slip.name) ? null : slip.name,
      slip.shortfall,
      slip.trimmer?.note, slip.trimmer?.warning,
      ...(slip.trimmer?.weakestLegs ?? []).flatMap((l) =>
        [l.game, l.market, l.selection])]),
    ...(view.coverage?.problems ?? []).flatMap((problem) =>
      [problem.eventId, problem.issue])]
    .filter(Boolean).join(' '))) {
    view.source = null;
    view.bundleKeyId = null;
    view.note = 'Clean slips ship short or empty, never padded.';
    if (view.coverage) {
      view.coverage.note =
        'Coverage is stated from the board audit, never estimated.';
      view.coverage.problems = (view.coverage.problems ?? [])
        .map(() => ({ eventId: null, issue: null }));
      view.coverage.missingEventIds = [];
      view.coverage.extraEventIds = [];
      view.coverage.duplicateEventIds = [];
      view.freeTrialClaim = null;
    }
    for (const fixture of boardFixtures) {
      fixture.home = null; fixture.away = null; fixture.league = null;
      fixture.pick = null; fixture.rationale = null;
      fixture.runnerUp = null; fixture.labels = [];
      fixture.explanation = null; fixture.kickoffWat = null;
    }
    for (const slip of boardSlips) {
      slip.label = slip.code ? 'Booked.'
        : 'Empty today: no clean legs qualified. Ships empty, never padded.';
      slip.shortfall = null; slip.trimmer = null;
      const def = resolveDef(slip);
      if (def) { slip.name = def[1]; slip.display_name = def[1]; }
    }
    view.unknownRows = view.unknownRows.map((row) => (
      { ...row, category: 'unknown', name: 'Unnamed category' }));
    view.shadowStripped = view.shadowStripped.map((row) => (
      { ...row, category: 'unknown', name: 'Unnamed category' }));
    view.retiredStripped = view.retiredStripped.map((row) => (
      { ...row, category: 'unknown', name: 'Unnamed category' }));
    if (view.featured12?.slips) {
      for (const slip of view.featured12.slips) {
        slip.shortfallReason = null; slip.label = null; slip.legs = [];
      }
    }
    wholeJoinClear = true;
    view.fixtures = boardFixtures;
    view.slips = boardSlips;
  }
  // Fence even a hand built board: adopted 51 rows, Overnight Odogwu only.
  const userSlips = fenceAliases(boardSlips.filter(
    (slip) => resolveDef(slip) && resolveDef(slip)[2] !== 'retired'
      && slip.category !== 'overnight'));
  const overnightRaw = field(safe, 'earlyOvernight')
    ?? boardSlips.find((slip) => resolveDef(slip)?.[2] === 'early') ?? null;
  const overnight = overnightRaw ? cleanSlip(overnightRaw) : null;
  const trialRaw = field(field(safe, 'freeTrialSlip'), 'category') === 'three_odds'
    ? field(safe, 'freeTrialSlip') : null;
  const surfaceFor = (tier, revealed = null) => dashboard51Surface({
    categories: userSlips, freeTrialSlip: trialRaw ? cleanSlip(trialRaw) : null,
    earlyOvernight: overnight, unknownRows: view.unknownRows,
    shadowStripped: view.shadowStripped, retiredStripped: view.retiredStripped,
  }, { tier, freeTrialSlip: revealed ? cleanSlip(revealed) : null });
  if (knownTier !== 'free-trial') {
    const threeOdds = trialRaw ? cleanSlip(trialRaw)
      : userSlips.find((x) => x.category === 'three_odds') || null;
    const paidSlips = threeOdds?.code && !userSlips.some((x) => x.category === 'three_odds' && x.code) ? [...userSlips, threeOdds] : userSlips;
    const slips = knownTier === 'odogwu' && overnight ? [...paidSlips, overnight] : paidSlips;
    const board51 = surfaceFor(knownTier);
    return { ...view, categories: userSlips, tier: knownTier, access: 'full', slips, board51,
      board63: dashboard63Surface({ categories: slips,
        freeTrialSlip: trialRaw ? cleanSlip(trialRaw) : null,
        earlyOvernight: overnight, featured12: view.featured12,
        unknownRows: view.unknownRows }, { tier: knownTier }),
      freeTrialSlip: trialRaw ? cleanSlip(trialRaw) : null,
      dailyReport: dailyReport(view, knownTier, userSlips, null, board51),
      earlyOvernight: knownTier === 'odogwu' ? overnight : null, feelingLucky };
  }
  const revealedSnap = freeTrialSlip && typeof freeTrialSlip === 'object'
    ? { category: field(freeTrialSlip, 'category'),
      code: field(freeTrialSlip, 'code'),
      legs: field(freeTrialSlip, 'legs'),
      name: field(freeTrialSlip, 'name'),
      label: field(freeTrialSlip, 'label'),
      status: field(freeTrialSlip, 'status'),
      state: field(freeTrialSlip, 'state'),
      aliasOf: field(freeTrialSlip, 'aliasOf') ?? field(freeTrialSlip, 'alias_of')
        ?? field(freeTrialSlip, 'aliasTarget') ?? field(freeTrialSlip, 'alias_target'),
      trimmer: field(freeTrialSlip, 'trimmer') } : null;
  const revealed = revealedSnap?.category === 'three_odds'
    && ![revealedSnap.status, revealedSnap.state].map(normaliseRowState)
      .some((x) => ['alias', 'locked', 'lawful-empty',
        'named-exception', 'empty'].includes(x))
    && !revealedSnap.aliasOf
    && validBookingCode(revealedSnap.code) ? cleanSlip(revealedSnap) : null;
  const revealState = revealed ? 'revealed'
    : freeTrialRevealState || ((validBookingCode(field(field(safe, 'freeTrialSlip'), 'code')) || boardSlips.some((x) => x.category === 'three_odds' && x.code)) ? 'not-revealed' : 'empty-today');
  return {
    status: view.status, date: view.date, run: view.run, generatedAt: view.generatedAt,
    tier: 'free-trial', access: 'summary', counts: view.counts, note: view.note,
    synthetic: view.synthetic, codeLabel: view.codeLabel,
    coverage: view.coverage ?? boardCoverage(boardFixtures),
    featured12: emptyFeatured12('free_trial_summary'),
    slips: revealed ? [revealed] : [], earlyOvernight: null,
    fixtures: [],
    freeTrialPick: null,
    freeTrialSlip: revealed,
    freeTrialRevealState: revealState,
    freeTrialNote: revealed
      ? 'Your one Free Trial 3 odds code, sent the day after signup. It stays on your dashboard for 24 hours, then disappears.'
      : revealState === 'already-revealed'
        ? 'Your one Free Trial code has already been shown. It is not shown again.'
        : revealState === 'trial_expired'
          ? 'Your one Free Trial code has had its 24 hours and is gone.'
          : 'No 3 odds code to send today, so this day does not use the reveal. The next coded day is the one reveal day. Nothing is padded.',
    board51: surfaceFor('free-trial', revealed),
    board63: dashboard63Surface({ categories: userSlips,
      freeTrialSlip: revealed, featured12: view.featured12,
      unknownRows: view.unknownRows },
    { tier: 'free-trial', freeTrialSlip: revealed }),
    dailyReport: dailyReport(view, 'free-trial', [], revealed,
      surfaceFor('free-trial', revealed)),
    feelingLucky,
  };
}

// Grounded chat prompt: the model may only use this bundle. Every
// fixture claim must cite [S#] selection or [N#] no-bet. Relevant
// fixtures first, then strongest selections, capped for prompt size.
export function groundedChatPrompt(board, message = '') {
  const q = String(message).toLowerCase();
  const relevant = (f) => q && [f.home, f.away, f.league].some((x) => x && q.includes(String(x).toLowerCase().split(' ')[0]));
  const rank = (a, b) => (relevant(b) - relevant(a)) || ((b.lbEv ?? -9) - (a.lbEv ?? -9)) || ((b.confidencePct ?? 0) - (a.confidencePct ?? 0));
  const sels = (board?.fixtures || []).filter((f) => f.decision === 'selection').sort(rank).slice(0, 60);
  const noBets = (board?.fixtures || []).filter((f) => f.decision !== 'selection').sort(rank).slice(0, 30);
  const line = (tag, f) => `[${tag}] ${f.home} vs ${f.away} (${f.league || 'league not listed'})` +
    (f.pick ? ` pick ${f.pick}` : ' no bet') +
    (f.odds ? ` odds ${f.odds}` : '') + (f.confidencePct ? ` confidence ${f.confidencePct}%` : '') +
    (f.rationale ? ` reason: ${String(f.rationale).replace(/shareCode=[A-Za-z0-9]+/g, 'shareCode=[redacted]').replace(/\b[A-Z0-9]{6,12}\b/g, '[redacted]')}` : '');
  return [
    `Today's board bundle, date ${board?.date || 'unknown'}, counts ${JSON.stringify(board?.counts || {})}.`,
    'Answer only from the bundle below. Cite [S#] or [N#] for every fixture, pick, odds or reason you mention.',
    "If a fixture, team, market or code is not in the bundle, say it is not in today's board. Never invent fixtures, picks, odds, codes, results or analysis.",
    'Feeling Lucky is WhatsApp only. Never give its code or legs here.',
    'Selections:', ...sels.map((f, i) => line(`S${i + 1}`, f)),
    'No-bets:', ...noBets.map((f, i) => line(`N${i + 1}`, f)),
    `User question: ${message}`,
  ].join('\n');
}
