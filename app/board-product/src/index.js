// Board product wiring: local read models only. No engine delivery files,
// no live bookmaker calls, no invented winners or proof. Fixture codes are
// synthetic and labelled; real booking codes are never committed.
// Board input shape mirrors codes.json. The user board is the approved 13
// strategy categories below, with the Lottery ticket labelled. Shadow
// categories are stripped and reported, never carried with a code.
// Overnight is an early Odogwu row only. Retired names never surface.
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
export const SPECIALIST_CATEGORIES = Object.freeze(
  ['Goal Rush', 'Corners 10', 'Halves 10', 'Value Picks', 'Banker Treble', 'Clean Sheet']);
export const SHADOW_CATEGORIES = Object.freeze(['xG 10', 'NONSENIOR']);
const SHADOW_DEFS = [['xg_10', 'xG 10'], ['nonsenior', 'NONSENIOR']];
const EARLY_DEF = ['overnight', 'Overnight'];
const RETIRED_DEFS = [
  ['three_odds', '3 odds'], ['hundred_odds', '100 odds'], ['thousand_odds', '1000 odds'],
  ['twenty_thousand_odds', '20,000 odds'], ['defensible_10', 'Defensible 10'],
  ['match_result_10', 'Match result 10'], ['top_5', 'Top 5'],
];
const ALL_DEFS = [
  ...CATEGORY_DEFS.map((c) => [c.category, c.name, 'user']),
  ...SHADOW_DEFS.map(([a, b]) => [a, b, 'shadow']),
  [EARLY_DEF[0], EARLY_DEF[1], 'early'],
  ...RETIRED_DEFS.map(([a, b]) => [a, b, 'retired']),
];
const norm = (v) => String(v ?? '').toLowerCase().replace(/[^a-z0-9]/g, '');
// Internal category id wins first, so a renamed thin slip still lands on
// its row and its display name is what the user sees. Old input with no
// id falls back to the display name.
export function resolveDef(entry) {
  if (!entry || typeof entry !== 'object') return null;
  const byId = ALL_DEFS.find(([id]) => entry.category && norm(entry.category) === norm(id));
  if (byId) return byId;
  const label = entry.display_name ?? entry.name;
  return ALL_DEFS.find(([, name]) => label && norm(label) === norm(name)) ?? null;
}
const strippedRow = ([category, name, kind]) => ({
  category, name, code: null, legs: 0, status: `${kind}-stripped`,
  label: kind === 'shadow'
    ? 'Shadow category: stripped before signing, reported here, never counted or shown with a code.'
    : 'Retired category: stripped, reported here, never shown with a code.',
});
function mergeStripped(existing, found, kind) {
  const byId = new Map();
  for (const row of [...(existing ?? []), ...found]) {
    const def = resolveDef(row);
    if (def && def[2] === kind && !byId.has(def[0])) byId.set(def[0], strippedRow(def));
  }
  return ALL_DEFS.filter(([id, , k]) => k === kind && byId.has(id)).map((def) => byId.get(def[0]));
}
// One fence for every surface: approved user rows only, Overnight moved
// to its early row, shadow and retired codes dropped and reported.
export function sanitizeBoardPayload(payload) {
  const out = structuredClone(payload);
  const seen = new Set();
  const categories = [];
  const shadow = [], retired = [];
  let early = out.earlyOvernight ?? null;
  for (const row of out.categories ?? []) {
    const def = resolveDef(row);
    if (!def) continue;
    if (def[2] === 'shadow') { shadow.push(row); continue; }
    if (def[2] === 'retired') { retired.push(row); continue; }
    if (def[2] === 'early') { early = early ?? { ...row, category: def[0], name: row.display_name ?? row.name ?? def[1] }; continue; }
    if (seen.has(def[0])) continue;
    seen.add(def[0]);
    categories.push({ ...row, category: def[0], name: row.display_name ?? row.name ?? def[1] });
  }
  out.categories = categories;
  out.earlyOvernight = early;
  out.shadowStripped = mergeStripped(out.shadowStripped, shadow, 'shadow');
  out.retiredStripped = mergeStripped(out.retiredStripped, retired, 'retired');
  return out;
}
export const BOOKMAKER_WALL = Object.freeze([
  'SportyBet', 'Bet9ja', '1xBet', 'Betway', 'BetKing', 'MSport', 'Betano', 'Premier Bet',
].map((name) => Object.freeze({ name, conversion: 'mock-adapter', liveCalls: 'gated-mock-only' })));

const lagosDate = (ms) => new Date(ms + 3600e3).toISOString().slice(0, 10);

export function boardFromCodes(codesJson, { selections = [], feelingLucky = null, earlyReport = null } = {}) {
  if (!codesJson?.date || !codesJson?.codes) throw new Error('codesJson with date and codes required');
  const slipById = new Map();
  const present = new Map();
  for (const slip of codesJson.slips ?? []) {
    const def = resolveDef(slip);
    if (!def) continue;
    present.set(def[0], def);
    if (!slipById.has(def[0])) slipById.set(def[0], slip);
  }
  const codeById = new Map();
  for (const [key, code] of Object.entries(codesJson.codes)) {
    const def = resolveDef({ category: key }) ?? resolveDef({ name: key });
    if (!def) continue;
    present.set(def[0], def);
    if (code && !codeById.has(def[0])) codeById.set(def[0], code);
  }
  const rowFor = ([category, approvedName]) => {
    const slip = slipById.get(category);
    const name = slip?.display_name ?? slip?.name ?? approvedName;
    const code = slip?.code || codeById.get(category) || null;
    const legs = Array.isArray(slip?.legs) ? slip.legs.length : (slip?.legs ?? null);
    return code
      ? { category, name, code, legs, combinedOdds: slip?.combined_odds ?? slip?.combinedOdds ?? null,
          status: 'booked',
          label: category === 'lottery_ticket'
            ? 'Lottery ticket: long slip, honest hit rate is low.' : 'Booked.' }
      : { category, name, code: null, legs: 0, combinedOdds: null, status: 'empty',
          label: 'Empty today: no clean legs qualified. Ships empty, never padded.' };
  };
  const categories = CATEGORY_DEFS.map((c) => rowFor([c.category, c.name]));
  const synthetic = codesJson.synthetic === true;
  return {
    date: codesJson.date, generatedAt: codesJson.generated_at_utc ?? null,
    synthetic,
    codeLabel: synthetic
      ? 'Synthetic fixture codes. Not real booking codes, not bookable.'
      : null,
    categories,
    earlyOvernight: present.has(EARLY_DEF[0]) ? rowFor(EARLY_DEF) : null,
    shadowStripped: mergeStripped([], [...present.values()].filter((d) => d[2] === 'shadow')
      .map(([category, name]) => ({ category, name })), 'shadow'),
    retiredStripped: mergeStripped([], [...present.values()].filter((d) => d[2] === 'retired')
      .map(([category, name]) => ({ category, name })), 'retired'),
    selections: structuredClone(selections),
    feelingLucky: structuredClone(feelingLucky),
    earlyReport: structuredClone(earlyReport ?? { date: codesJson.date, note: 'Early report: first look before the full board.' }),
  };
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
const SELECTION_FIELDS = ['fixtureId', 'home', 'away', 'market', 'pick', 'odds', 'confidence', 'rationale', 'labels'];
const publicSelection = (s) => s == null ? null
  : Object.fromEntries(SELECTION_FIELDS.filter((f) => f in s).map((f) => [f, structuredClone(s[f])]));

// Q69 per-tier read model, precomputed shape. Fencing is by construction:
// fields a tier may not see are never added to its object.
export function tierReadModel(board, tier, { now = new Date().toISOString() } = {}) {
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
    // D22: one queued pick, no slips, no codes, no chat surface.
    return { ...base, pick: publicSelection(board.selections[0]),
      pickLabel: board.selections[0] ? 'Your Free Trial pick for today.' : 'No pick qualified today. Nothing invented.',
      slips: [] };
  }
  const clean = sanitizeBoardPayload(board);
  const paidCategories = clean.categories;
  const overnight = tier === 'odogwu' ? clean.earlyOvernight : null;
  const slipRows = [...paidCategories, ...(overnight ? [overnight] : [])];
  const rm = { ...base, categories: structuredClone(paidCategories),
    slips: slipRows.filter((c) => c.code).map((c) => ({
      category: c.category, name: c.name, code: c.code, legs: c.legs,
      synthetic: board.synthetic === true,
      label: board.synthetic === true ? `${c.label} Synthetic fixture code, not bookable.` : c.label,
    })),
    selections: board.selections.map(publicSelection),
    bookmakerWall: structuredClone(BOOKMAKER_WALL) };
  if (tier === 'jjc') return rm;
  rm.feelingLucky = structuredClone(board.feelingLucky ?? { code: null, label: 'Feeling Lucky: no code issued on this board. Once daily, never invented.' });
  const specialistIds = CATEGORY_DEFS.filter((c) => SPECIALIST_CATEGORIES.includes(c.name)).map((c) => c.category);
  rm.specialist = { categories: structuredClone(
    specialistIds.map((id) => paidCategories.find((c) => c.category === id)).filter(Boolean)) };
  if (tier === 'odogwu') {
    rm.earlyReport = structuredClone(board.earlyReport);
    rm.earlyOvernight = structuredClone(overnight);
  }
  return rm;
}

export function dashboardView(board, tier, { now, history = [] } = {}) {
  const rm = tierReadModel(board, tier, { now });
  return {
    today: { date: rm.date, freshness: rm.freshness, pick: rm.pick ?? null, categories: rm.categories ?? [] },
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
