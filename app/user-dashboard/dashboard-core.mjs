// GOAT AI user dashboard core logic. Standalone local beta slice.
// No network, no vendor keys, no invented users, wins or slip codes.
// The board feed is wired to the delivered daily bundle through the
// public-app loader. Telegram bot, OCR and X import stay honest
// placeholders until their providers are wired at deploy. Everything
// that can run locally for real does: responsible-betting controls,
// tier meters, split and reshape maths, typed picks, export, delete.
import { randomBytes } from 'node:crypto';

export const TIMEZONE = 'Africa/Lagos';
const HOUR = 3600e3;
const DAY = 24 * HOUR;

// Tier ladder mirrors the decided public-app prices and quotas.
// Report access and queue rank are the dashboard view of that ladder.
export const TIERS = Object.freeze({
  'free-trial': Object.freeze({
    id: 'free-trial', displayName: 'Free Trial', chatDelayMs: null,
    quotas: { queriesPerDay: 0, conversionsPerDay: 0 },
    supportWindowMs: null, queueRank: 4,
    prices: [{ days: 1, naira: 0 }],
    reports: ['odds-3'],
    deliveryNote: 'Free Trial is one coded 3 odds opportunity in total. Days with no code before your first coded day do not use it up. Your first coded day is your only chance to reveal it, and it expires at the end of that Lagos board date. If you miss that day, there is no second chance. A replacement board on the same date is the same coded day. No chat.',
  }),
  jjc: Object.freeze({
    id: 'jjc', displayName: 'JJC', chatDelayMs: 60e3,
    quotas: { queriesPerDay: 10, conversionsPerDay: 1 },
    supportWindowMs: 24 * HOUR, queueRank: 3,
    prices: [{ days: 1, naira: 200 }],
    reports: ['daily-board', 'odds-2', 'odds-3'],
    deliveryNote: 'Daily board after publish. Chat replies after 60 seconds.',
  }),
  'obong-owo': Object.freeze({
    id: 'obong-owo', displayName: 'Ọbọñg Owo', chatDelayMs: 10e3,
    quotas: { queriesPerDay: 50, conversionsPerDay: 10 },
    supportWindowMs: 4 * HOUR, queueRank: 2,
    prices: [{ days: 7, naira: 1899 }, { days: 30, naira: 5999 }],
    reports: ['daily-board', 'all-fixtures', 'odds-2', 'odds-3', 'odds-5', 'goal-rush', 'specialist', 'feeling-lucky'],
    deliveryNote: 'Full board and slip categories. Chat replies after 10 seconds.',
  }),
  odogwu: Object.freeze({
    id: 'odogwu', displayName: 'Òdógwú', chatDelayMs: 0,
    quotas: { queriesPerDay: 200, conversionsPerDay: 50 },
    supportWindowMs: 0, queueRank: 1,
    prices: [{ days: 1, naira: 599 }, { days: 7, naira: 3499 }, { days: 30, naira: 9999 }],
    reports: ['early-report', 'daily-board', 'all-fixtures', 'odds-2', 'odds-3', 'odds-5', 'goal-rush', 'specialist', 'corners', 'feeling-lucky'],
    deliveryNote: 'Early report first, then the full board. Instant chat.',
  }),
});

export const REPORT_CATALOGUE = Object.freeze([
  { id: 'early-report', name: 'Early report', promise: 16, note: 'First look before the full board, for the top tier.' },
  { id: 'daily-board', name: 'Daily board', promise: 13, note: 'Every analysed fixture with a plain selection or No bet and the reason.' },
  { id: 'all-fixtures', name: 'All fixtures', promise: 14, note: 'Two picks per fixture across the full fixture list.' },
  { id: 'odds-2', name: '2 odds slip', promise: 14, note: 'Short clean slip. Ships short or empty, never padded.' },
  { id: 'odds-3', name: '3 odds slip', promise: 14, note: 'Clean slip in the 3 odds band.' },
  { id: 'odds-5', name: '5 odds slip', promise: 14, note: 'Clean slip in the 5 odds band.' },
  { id: 'goal-rush', name: 'Goal Rush', promise: 14, note: 'Goals-rich leagues first, measured-low leagues excluded.' },
  { id: 'specialist', name: 'Specialist slips', promise: 15, note: 'Themed slips where every leg agrees with the verdict.' },
  { id: 'corners', name: 'Corners slip', promise: 15, note: 'Corners slip from the daily board when it qualifies. Empty days ship empty, never padded.' },
  { id: 'feeling-lucky', name: 'Feeling Lucky', promise: 17, note: 'Once daily on WhatsApp only. It is never served in the app or dashboard.' },
  { id: 'free-trial-pick', name: 'Free Trial 3 odds code', promise: 22, note: 'Free Trial is one coded 3 odds opportunity in total. Days with no code before your first coded day do not use it up. Your first coded day is your only chance to reveal it, and it expires at the end of that Lagos board date. If you miss that day, there is no second chance. A replacement board on the same date is the same coded day. No other code. No chat.' },
]);

export const BOOKMAKERS = Object.freeze(['SportyBet', 'Bet9ja', '1xBet', 'Betway', 'BetKing', 'MSport', 'Other']);

export const STRATEGIES = Object.freeze([
  { id: 'story-first', name: 'Story-first market', risk: 'balanced', description: 'The combined data story assigns the market, then the best pick inside that market set wins.' },
  { id: 'goals-rich', name: 'Goals-rich priority', risk: 'balanced', description: 'Goals markets drawn first from leagues measured goals-rich, low-scoring leagues excluded.' },
  { id: 'short-clean', name: 'Short clean slip', risk: 'low', description: 'Few legs, negative value legs excluded, ships short or empty rather than padded.' },
  { id: 'lottery-labelled', name: 'Lottery ticket', risk: 'high', description: 'Long slip, labelled lottery, honest hit rate shown. Negative value legs live here only.' },
  { id: 'asian-handicap-pivot', name: 'Asian Handicap pivot', risk: 'balanced', description: 'Never an Under selection. Where Under looks right, pivot to the dominant team on Asian Handicap.' },
]);

const fail = (reason, extra = {}) => ({ ok: false, reason, ...extra });
// Exact own-key tier lookup: arrays, objects and prototype keys never coerce.
const tierById = (tierId) => (typeof tierId === 'string' && Object.hasOwn(TIERS, tierId) ? TIERS[tierId] : null);
const SECRET_KEY = /password|token|secret|apikey|linkcode|pendingcode/;
function stripSecrets(value) {
  if (Array.isArray(value)) return value.map(stripSecrets);
  if (!value || typeof value !== 'object') return value;
  const out = {};
  for (const [k, v] of Object.entries(value)) {
    if (SECRET_KEY.test(k.toLowerCase().replace(/[^a-z]/g, ''))) continue;
    out[k] = stripSecrets(v);
  }
  return out;
}
const isNum = (v) => typeof v === 'number' && Number.isFinite(v);
export const round2 = (v) => Math.round(v * 100) / 100;

// Next midnight in Africa/Lagos. WAT is UTC+1 with no daylight saving,
// so the offset maths is exact.
export function nextLagosMidnight(nowMs) {
  const lagos = new Date(nowMs + HOUR);
  const next = Date.UTC(lagos.getUTCFullYear(), lagos.getUTCMonth(), lagos.getUTCDate() + 1) - HOUR;
  return next;
}
export function lagosDayKey(nowMs) {
  const lagos = new Date(nowMs + HOUR);
  return lagos.toISOString().slice(0, 10);
}
export function formatWAT(ms) {
  return new Intl.DateTimeFormat('en-GB', {
    timeZone: TIMEZONE, day: '2-digit', month: 'short', year: 'numeric',
    hour: '2-digit', minute: '2-digit', hour12: false,
  }).format(new Date(ms)) + ' WAT';
}

const REPORT_SLIP_MATCH = {
  'odds-2': /steady_2|steady 2|double|\b2 odds/i,
  'odds-3': /^three_odds$/i,
  'odds-5': /steady_5|steady 5|\b5 odds/i,
  'goal-rush': /goal_rush|goal rush/i,
  specialist: /banker|verified|non-under|singles|short|top|bold|lottery|halves|value|clean/i,
  corners: /corners/i,
};
// boardView is the tier-fenced view from the public-app board loader
// (boardForTier). Without it, or without a published board, reports
// say so plainly and no code is shown. Codes only ever come from the
// delivered bundle, and only for reports the tier includes.
export function reportsForTier(tierId, boardView = null) {
  const tier = tierById(tierId);
  if (!tier) return null;
  const published = boardView?.status === 'published';
  const slips = published && Array.isArray(boardView.slips) ? boardView.slips : [];
  return REPORT_CATALOGUE.map((r) => {
    const included = tier.reports.includes(r.id);
    let status; let slipCode = null;
    if (!included) status = 'not-in-tier';
    else if (r.id === 'feeling-lucky') status = 'whatsapp-only';
    else if (!published) status = 'included-awaiting-board';
    else if (r.id === 'free-trial-pick') status = 'not-in-tier';
    else if (r.id === 'daily-board' || r.id === 'all-fixtures' || r.id === 'early-report') {
      status = (boardView.counts?.fixtures || 0) > 0 ? 'available' : 'included-empty-today';
    } else {
      const match = REPORT_SLIP_MATCH[r.id];
      const slip = match ? slips.find((x) => x.code && (r.id === 'odds-3'
        ? match.test(x.category || '')
        : match.test(`${x.category || ''} ${x.name || ''}`))) : null;
      slipCode = slip?.code || null;
      status = slipCode ? 'available'
        : tierId === 'free-trial' && boardView.freeTrialRevealState === 'already-revealed'
          ? 'already-revealed' : 'included-empty-today';
    }
    return { ...r, included, status, slipCode };
  });
}

export function tierMeters({ tierId, usage = {}, nowMs } = {}) {
  const tier = tierById(tierId);
  if (!tier) return null;
  const resetAtMs = nextLagosMidnight(nowMs);
  const meter = (used, limit) => ({
    used: Math.max(0, used || 0), limit,
    remaining: Math.max(0, limit - (used || 0)),
    percentUsed: limit === 0 ? 100 : Math.min(100, round2(((used || 0) / limit) * 100)),
    resetAt: new Date(resetAtMs).toISOString(), resetAtWAT: formatWAT(resetAtMs),
  });
  return {
    tier: tier.id, displayName: tier.displayName, timezone: TIMEZONE,
    chatDelayMs: tier.chatDelayMs, supportWindowMs: tier.supportWindowMs,
    queueRank: tier.queueRank, deliveryNote: tier.deliveryNote,
    queries: meter(usage.queries, tier.quotas.queriesPerDay),
    conversions: meter(usage.conversions, tier.quotas.conversionsPerDay),
  };
}

// ---- Ticket maths (real local logic) ----

export function validateLegs(legs, { min = 1, max = 50 } = {}) {
  if (!Array.isArray(legs)) return fail('legs_must_be_array');
  if (legs.length < min) return fail('too_few_legs', { min, got: legs.length });
  if (legs.length > max) return fail('too_many_legs', { max, got: legs.length });
  for (let i = 0; i < legs.length; i++) {
    const leg = legs[i] || {};
    if (!leg.fixture || typeof leg.fixture !== 'string' || !leg.fixture.trim()) return fail('leg_fixture_required', { index: i });
    if (!leg.market || typeof leg.market !== 'string' || !leg.market.trim()) return fail('leg_market_required', { index: i });
    if (!isNum(leg.odds) || leg.odds <= 1 || leg.odds > 1000) return fail('leg_odds_invalid', { index: i });
    if (leg.confidence !== undefined && (!isNum(leg.confidence) || leg.confidence < 0 || leg.confidence > 100)) {
      return fail('leg_confidence_invalid', { index: i });
    }
  }
  return { ok: true };
}

export const combinedOdds = (legs) => round2(legs.reduce((acc, l) => acc * l.odds, 1));

// Split a slip into parts with balanced combined odds. Greedy by log
// odds: biggest leg first into the currently lightest part. Stake is
// split evenly across parts. Maths only; no new code is issued.
export function splitSlip({ legs, parts, stakeNaira = 0 } = {}) {
  const v = validateLegs(legs, { min: 2 });
  if (!v.ok) return v;
  if (!Number.isInteger(parts) || parts < 2) return fail('parts_must_be_integer_at_least_2');
  if (parts > legs.length) return fail('parts_exceed_legs', { parts, legs: legs.length });
  if (!isNum(stakeNaira) || stakeNaira < 0) return fail('stake_invalid');
  const buckets = Array.from({ length: parts }, () => ({ legs: [], logSum: 0 }));
  const sorted = [...legs].sort((a, b) => Math.log(b.odds) - Math.log(a.odds));
  for (const leg of sorted) {
    const target = buckets.reduce((light, b) => (b.logSum < light.logSum ? b : light), buckets[0]);
    target.legs.push(leg);
    target.logSum += Math.log(leg.odds);
  }
  const stakeEach = round2(stakeNaira / parts);
  const slips = buckets.map((b, i) => {
    const odds = combinedOdds(b.legs);
    return {
      part: i + 1, legs: b.legs, legCount: b.legs.length, combinedOdds: odds,
      stakeNaira: stakeEach, potentialReturnNaira: round2(stakeEach * odds),
      slipCode: null, note: 'Rebook these legs on your bookmaker to get a real code. None is invented here.',
    };
  });
  return {
    ok: true, parts, originalLegCount: legs.length,
    originalCombinedOdds: combinedOdds(legs),
    originalPotentialReturnNaira: round2(stakeNaira * combinedOdds(legs)),
    totalStakeNaira: round2(stakeEach * parts), slips,
  };
}

// Edit or swap one market on a typed slip. Returns the edited slip and
// the odds movement. The old code, if any, no longer matches the legs.
export function editSwapMarket({ legs, index, market, selection, odds } = {}) {
  const v = validateLegs(legs);
  if (!v.ok) return v;
  if (!Number.isInteger(index) || index < 0 || index >= legs.length) return fail('index_out_of_range');
  if (!market || typeof market !== 'string' || !market.trim()) return fail('market_required');
  if (!isNum(odds) || odds <= 1 || odds > 1000) return fail('odds_invalid');
  const before = combinedOdds(legs);
  const edited = legs.map((leg, i) => (i === index
    ? { ...leg, market: market.trim(), selection: (selection || '').trim() || leg.selection || null, odds }
    : leg));
  const after = combinedOdds(edited);
  return {
    ok: true, legs: edited, changedIndex: index,
    combinedOddsBefore: before, combinedOddsAfter: after,
    oddsRatio: round2(after / before), slipCode: null,
    note: 'Edited locally. Rebook to get a matching code; the old code no longer fits these legs.',
  };
}

// Reshape: keep the subset of legs whose combined odds land closest to
// the target, preferring higher confidence on ties. Exact subset search
// up to 20 legs, greedy above that.
export function reshapeSlip({ legs, targetOdds, maxLegs = 50 } = {}) {
  const v = validateLegs(legs, { min: 1 });
  if (!v.ok) return v;
  if (!isNum(targetOdds) || targetOdds <= 1) return fail('target_odds_invalid');
  if (!Number.isInteger(maxLegs) || maxLegs < 1 || maxLegs > 50) return fail('max_legs_invalid');
  const conf = (l) => (isNum(l.confidence) ? l.confidence : 50);
  let best = null;
  const consider = (subset) => {
    if (!subset.length || subset.length > maxLegs) return;
    const odds = subset.reduce((a, l) => a * l.odds, 1);
    const distance = Math.abs(Math.log(odds / targetOdds));
    const confidence = subset.reduce((a, l) => a + conf(l), 0);
    if (!best || distance < best.distance - 1e-9
      || (Math.abs(distance - best.distance) <= 1e-9 && confidence > best.confidence)) {
      best = { subset, odds, distance, confidence };
    }
  };
  if (legs.length <= 20) {
    for (let mask = 1; mask < (1 << legs.length); mask++) {
      consider(legs.filter((_, i) => mask & (1 << i)));
    }
  } else {
    const sorted = [...legs].sort((a, b) => conf(b) - conf(a));
    const picked = [];
    let odds = 1;
    for (const leg of sorted) {
      if (picked.length >= maxLegs) break;
      if (odds * leg.odds <= targetOdds * 1.5 || !picked.length) { picked.push(leg); odds *= leg.odds; }
      consider([...picked]);
    }
    consider(picked);
  }
  const kept = best.subset;
  const removed = legs.filter((l) => !kept.includes(l));
  return {
    ok: true, targetOdds, keptLegs: kept, removedLegs: removed,
    keptCount: kept.length, removedCount: removed.length,
    combinedOdds: round2(best.odds),
    withinTenPercent: Math.abs(best.odds / targetOdds - 1) <= 0.1,
    slipCode: null,
    note: 'Reshaped locally. Rebook the kept legs to get a real code.',
  };
}

// Typed picks, one per line: Fixture | Market | Selection | Odds
// Selection may be blank. Errors are reported per line, never guessed.
export function parseTypedPicks(text) {
  if (typeof text !== 'string' || !text.trim()) return fail('picks_text_required');
  const legs = [];
  const errors = [];
  text.split('\n').map((l) => l.trim()).filter(Boolean).forEach((line, i) => {
    const parts = line.split('|').map((p) => p.trim());
    if (parts.length < 3 || parts.length > 4) {
      errors.push({ line: i + 1, reason: 'expected_fixture_market_selection_odds', text: line });
      return;
    }
    const [fixture, market, third, fourth] = parts;
    const oddsText = parts.length === 4 ? fourth : third;
    const selection = parts.length === 4 ? third : '';
    const odds = Number(oddsText);
    if (!fixture || !market) { errors.push({ line: i + 1, reason: 'fixture_and_market_required', text: line }); return; }
    if (!Number.isFinite(odds) || odds <= 1 || odds > 1000) { errors.push({ line: i + 1, reason: 'odds_invalid', text: line }); return; }
    legs.push({ fixture, market, selection: selection || null, odds });
  });
  if (errors.length) return { ok: false, reason: 'typed_picks_invalid', errors, parsedLegs: legs };
  if (legs.length > 50) return fail('too_many_legs', { max: 50, got: legs.length });
  return { ok: true, legs, legCount: legs.length, combinedOdds: combinedOdds(legs) };
}

export function searchStrategies(query = '', risk = null) {
  const q = String(query || '').trim().toLowerCase();
  return STRATEGIES.filter((s) => (!risk || s.risk === risk)
    && (!q || `${s.name} ${s.description}`.toLowerCase().includes(q)));
}

// Scored performance from entries the user records locally. Empty stays
// empty: no hit rate is shown until real scored entries exist.
export function scorePerformance(entries = []) {
  if (!Array.isArray(entries)) return fail('entries_must_be_array');
  for (let i = 0; i < entries.length; i++) {
    const e = entries[i] || {};
    if (!isNum(e.claimedConfidence) || e.claimedConfidence < 0 || e.claimedConfidence > 100) return fail('claimed_confidence_invalid', { index: i });
    if (typeof e.won !== 'boolean') return fail('won_must_be_boolean', { index: i });
    if (e.odds !== undefined && (!isNum(e.odds) || e.odds <= 1)) return fail('odds_invalid', { index: i });
  }
  if (!entries.length) {
    return { ok: true, scored: 0, hitRate: null, meanClaimedConfidence: null, brierScore: null, note: 'No scored picks yet. Nothing is invented to fill this page.' };
  }
  const wins = entries.filter((e) => e.won).length;
  const meanClaimed = entries.reduce((a, e) => a + e.claimedConfidence, 0) / entries.length;
  const brier = entries.reduce((a, e) => a + ((e.claimedConfidence / 100) - (e.won ? 1 : 0)) ** 2, 0) / entries.length;
  return {
    ok: true, scored: entries.length, wins, losses: entries.length - wins,
    hitRate: round2((wins / entries.length) * 100),
    meanClaimedConfidence: round2(meanClaimed),
    calibrationGap: round2((wins / entries.length) * 100 - meanClaimed),
    brierScore: Math.round(brier * 10000) / 10000,
    note: 'Hit rate against claimed confidence is the first measure. Closing-line value needs a closing-odds feed, not wired locally.',
  };
}

// ---- Account store (single local beta account) ----

export function createDashboardStore({ now = () => Date.now() } = {}) {
  const state = {
    deleted: false,
    profile: {
      displayName: 'Local beta account', email: null, tier: 'free-trial',
      foundingBadge: false, foundingNote: 'Founding cohort of 50 is a beta gate. No badge is granted locally.',
      createdAt: new Date(now()).toISOString(),
    },
    settings: { boardAlerts: true, feelingLuckyAlerts: true, emailDigest: false, language: 'en', timezone: TIMEZONE },
    responsible: {
      pausedUntil: null, selfExcludedUntil: null,
      limits: { dailyNaira: null, weeklyNaira: null, monthlyNaira: null },
      pendingLimitRaise: null,
    },
    usageByDay: {}, slips: [], history: [], scored: [], queue: [],
    freeTrialCodeReveal: null,
    telegram: { linked: false, handle: null, pendingCode: null, pendingExpiresAt: null },
    audit: [],
  };
  const log = (action, detail = {}) => {
    const entry = { id: state.audit.length + 1, action, at: new Date(now()).toISOString(), atWAT: formatWAT(now()), detail };
    state.audit.push(entry);
    state.history.unshift(entry);
    return entry;
  };
  const usageToday = () => {
    const key = lagosDayKey(now());
    if (!state.usageByDay[key]) state.usageByDay[key] = { queries: 0, conversions: 0 };
    return state.usageByDay[key];
  };
  const accessBlock = () => {
    const t = now();
    if (state.deleted) return 'account_deleted';
    if (state.responsible.selfExcludedUntil && t < state.responsible.selfExcludedUntil) return 'self_excluded';
    if (state.responsible.pausedUntil && t < state.responsible.pausedUntil) return 'paused';
    return null;
  };

  return {
    state,
    now,
    accessBlock,
    meters() { return tierMeters({ tierId: state.profile.tier, usage: usageToday(), nowMs: now() }); },
    // The one time Free Trial reveal for this local account. The
    // record lives on the account store, so a second read in this
    // account never returns the code again. This local beta has one
    // account and no identity proof beyond it, and a server restart
    // clears the in-memory record. That limit is named honestly
    // rather than dressed up as identity proof the product lacks.
    revealFreeTrialCode(board) {
      if (state.deleted) return { slip: null, state: 'account_deleted' };
      if (state.freeTrialCodeReveal) return { slip: null, state: 'already-revealed' };
      const slip = board?.freeTrialSlip || (board?.slips || []).find((x) => x.category === 'three_odds');
      if (!slip || slip.category !== 'three_odds' || !slip.code) {
        return { slip: null, state: 'empty-today' };
      }
      state.freeTrialCodeReveal = { category: 'three_odds',
        boardDate: board.date || null, revealedAt: new Date(now()).toISOString() };
      log('trial.free_trial_code_revealed', { boardDate: state.freeTrialCodeReveal.boardDate });
      return { slip, state: 'revealed' };
    },
    setTier(tierId) {
      if (state.deleted) return fail('account_deleted');
      if (!tierById(tierId)) return fail('unknown_tier');
      state.profile.tier = tierId;
      log('profile.tier_preview', { tier: tierId, note: 'Local preview only. Real entitlement comes from the signed payment webhook in the public app.' });
      return { ok: true, tier: tierId, note: 'Local preview only. No entitlement granted, no money moved.' };
    },
    updateProfile({ displayName, email } = {}) {
      if (state.deleted) return fail('account_deleted');
      if (displayName !== undefined) {
        if (typeof displayName !== 'string' || !displayName.trim() || displayName.length > 80) return fail('display_name_invalid');
        state.profile.displayName = displayName.trim();
      }
      if (email !== undefined && email !== null && email !== '') {
        if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)) return fail('invalid_email');
        state.profile.email = email.toLowerCase();
      }
      log('profile.updated', {});
      return { ok: true, profile: { ...state.profile } };
    },
    updateSettings(patch = {}) {
      if (state.deleted) return fail('account_deleted');
      for (const key of ['boardAlerts', 'feelingLuckyAlerts', 'emailDigest']) {
        if (patch[key] !== undefined) {
          if (typeof patch[key] !== 'boolean') return fail('setting_must_be_boolean', { key });
          state.settings[key] = patch[key];
        }
      }
      if (patch.language !== undefined) {
        if (!['en', 'pcm'].includes(patch.language)) return fail('language_not_supported', { supported: ['en', 'pcm'] });
        state.settings.language = patch.language;
      }
      log('settings.updated', { ...state.settings });
      return { ok: true, settings: { ...state.settings } };
    },
    // Responsible-betting controls. Real local state, fail closed.
    pause({ days } = {}) {
      if (state.deleted) return fail('account_deleted');
      if (!Number.isInteger(days) || days < 1 || days > 90) return fail('pause_days_must_be_1_to_90');
      const until = now() + days * DAY;
      if (state.responsible.pausedUntil && state.responsible.pausedUntil > until) return fail('pause_cannot_be_shortened');
      state.responsible.pausedUntil = until;
      log('responsible.pause', { days, until: new Date(until).toISOString() });
      return { ok: true, pausedUntil: new Date(until).toISOString(), pausedUntilWAT: formatWAT(until), note: 'A pause cannot be shortened or undone early. Reports, chat and ticket tools stay blocked until it ends.' };
    },
    selfExclude({ months, confirm } = {}) {
      if (state.deleted) return fail('account_deleted');
      if (![6, 12, 60].includes(months)) return fail('self_exclude_months_must_be_6_12_or_60');
      if (confirm !== 'SELF EXCLUDE') return fail('confirm_phrase_required', { confirmPhrase: 'SELF EXCLUDE' });
      const until = now() + months * 30 * DAY;
      if (state.responsible.selfExcludedUntil && state.responsible.selfExcludedUntil > until) return fail('self_exclusion_cannot_be_shortened');
      state.responsible.selfExcludedUntil = until;
      log('responsible.self_exclude', { months, until: new Date(until).toISOString() });
      return { ok: true, selfExcludedUntil: new Date(until).toISOString(), selfExcludedUntilWAT: formatWAT(until), note: 'Self-exclusion cannot be undone early, here or by support. Export and delete stay available.' };
    },
    setLimits(patch = {}) {
      if (state.deleted) return fail('account_deleted');
      if (!patch || typeof patch !== 'object' || Array.isArray(patch)) return fail('limit_patch_invalid');
      // Lowers (and new limits) apply at once. Raises and removals cool
      // for 24 hours, even inside a mixed patch.
      const immediate = { ...state.responsible.limits };
      const pending = { ...state.responsible.limits };
      let isRaise = false;
      for (const key of ['dailyNaira', 'weeklyNaira', 'monthlyNaira']) {
        if (patch[key] === undefined) continue;
        if (patch[key] !== null && (!isNum(patch[key]) || patch[key] < 0 || patch[key] > 100000000)) return fail('limit_invalid', { key });
        const current = state.responsible.limits[key];
        if (current !== null && (patch[key] === null || patch[key] > current)) {
          isRaise = true;
          pending[key] = patch[key];
        } else {
          immediate[key] = patch[key];
          pending[key] = patch[key];
        }
      }
      for (const next of [immediate, pending]) {
        if (next.dailyNaira !== null && next.weeklyNaira !== null && next.weeklyNaira < next.dailyNaira) return fail('weekly_limit_below_daily');
        if (next.weeklyNaira !== null && next.monthlyNaira !== null && next.monthlyNaira < next.weeklyNaira) return fail('monthly_limit_below_weekly');
      }
      state.responsible.limits = immediate;
      if (isRaise) {
        const appliesAt = now() + DAY;
        state.responsible.pendingLimitRaise = { limits: pending, appliesAt: new Date(appliesAt).toISOString() };
        log('responsible.limit_raise_pending', { appliesAt: new Date(appliesAt).toISOString() });
        return { ok: true, applied: false, pending: JSON.parse(JSON.stringify(state.responsible.pendingLimitRaise)), limits: { ...immediate }, note: 'Raising or removing a limit takes effect after a 24 hour cooling period. Lowering applies at once.' };
      }
      state.responsible.pendingLimitRaise = null;
      log('responsible.limits_set', { ...immediate });
      return { ok: true, applied: true, limits: { ...immediate } };
    },
    applyPendingLimitRaise() {
      if (state.deleted) return fail('account_deleted');
      const pending = state.responsible.pendingLimitRaise;
      if (!pending) return { ok: true, applied: false };
      if (now() < Date.parse(pending.appliesAt)) return { ok: true, applied: false, appliesAt: pending.appliesAt };
      state.responsible.limits = { ...pending.limits };
      state.responsible.pendingLimitRaise = null;
      log('responsible.limit_raise_applied', {});
      return { ok: true, applied: true, limits: { ...state.responsible.limits } };
    },
    checkSpend(amountNaira, period = 'dailyNaira') {
      if (state.deleted) return fail('account_deleted', { allowed: false });
      if (!isNum(amountNaira) || amountNaira < 0) return fail('amount_invalid', { allowed: false });
      if (!['dailyNaira', 'weeklyNaira', 'monthlyNaira'].includes(period)) return fail('period_invalid', { allowed: false });
      const limit = state.responsible.limits[period];
      if (limit === null || limit === undefined) return { ok: true, allowed: true, limit: null };
      return { ok: true, allowed: amountNaira <= limit, limit, amountNaira };
    },
    exportData() {
      if (state.deleted) return fail('account_deleted');
      log('account.export', {});
      return {
        ok: true,
        export: stripSecrets({
          format: 'goat-ai-user-export-v1', exportedAt: new Date(now()).toISOString(),
          exportedAtWAT: formatWAT(now()), timezone: TIMEZONE,
          profile: { ...state.profile }, settings: { ...state.settings },
          responsible: JSON.parse(JSON.stringify(state.responsible)),
          usageByDay: JSON.parse(JSON.stringify(state.usageByDay)),
          slips: JSON.parse(JSON.stringify(state.slips)),
          scored: JSON.parse(JSON.stringify(state.scored)),
          telegram: { linked: state.telegram.linked, handle: state.telegram.handle },
          audit: JSON.parse(JSON.stringify(state.audit)),
          note: 'Local beta export. Passwords and session tokens are never included.',
        }),
      };
    },
    deleteAccount({ confirm } = {}) {
      if (state.deleted) return fail('account_already_deleted');
      if (confirm !== 'DELETE') return fail('confirm_phrase_required', { confirmPhrase: 'DELETE' });
      const auditCount = state.audit.length;
      state.deleted = true;
      state.profile = { displayName: null, email: null, tier: null, foundingBadge: false, deletedAt: new Date(now()).toISOString() };
      state.slips = []; state.scored = []; state.queue = []; state.usageByDay = {};
      state.telegram = { linked: false, handle: null, pendingCode: null, pendingExpiresAt: null };
      state.history = [];
      state.audit = [{ id: 1, action: 'account.deleted', at: new Date(now()).toISOString(), atWAT: formatWAT(now()), detail: { priorAuditEntriesErased: auditCount } }];
      return { ok: true, deleted: true, note: 'Local account data erased. At deploy this also queues erasure across Neon, Clerk and backups under the retention policy.' };
    },
    saveSlip({ bookmaker, code = null, legs = [], label = '' } = {}) {
      const block = accessBlock();
      if (block) return fail(block);
      if (!bookmaker || !BOOKMAKERS.includes(bookmaker)) return fail('bookmaker_required', { bookmakers: BOOKMAKERS });
      if (code !== null && (typeof code !== 'string' || !/^[A-Za-z0-9-]{4,32}$/.test(code.trim()))) return fail('code_format_invalid');
      if (!Array.isArray(legs)) return fail('legs_must_be_array');
      if (legs.length) { const v = validateLegs(legs); if (!v.ok) return v; }
      if (!code && !legs.length) return fail('code_or_legs_required');
      const cleanLegs = legs.map((l) => ({
        fixture: l.fixture, market: l.market,
        ...(l.selection !== undefined ? { selection: l.selection } : {}),
        odds: l.odds,
        ...(l.confidence !== undefined ? { confidence: l.confidence } : {}),
      }));
      const slip = {
        id: `slip_${randomBytes(6).toString('hex')}`, bookmaker,
        code: code ? code.trim() : null, legs: cleanLegs, label: String(label || '').slice(0, 80),
        combinedOdds: legs.length ? combinedOdds(legs) : null,
        source: 'user-entered', savedAt: new Date(now()).toISOString(), savedAtWAT: formatWAT(now()),
      };
      state.slips.unshift(slip);
      log('slip.saved', { id: slip.id, bookmaker, hasCode: Boolean(slip.code) });
      return { ok: true, slip };
    },
    recordUsage(kind) {
      if (state.deleted) return fail('account_deleted');
      const usage = usageToday();
      if (kind === 'queries') usage.queries += 1;
      if (kind === 'conversions') usage.conversions += 1;
      return usage;
    },
    addScored(entry) {
      if (state.deleted) return fail('account_deleted');
      const check = scorePerformance([entry]);
      if (!check.ok) return check;
      const row = {
        claimedConfidence: entry.claimedConfidence, won: entry.won,
        ...(entry.odds !== undefined ? { odds: entry.odds } : {}),
        recordedAt: new Date(now()).toISOString(),
      };
      state.scored.push(row);
      log('performance.scored_recorded', { won: entry.won });
      return { ok: true, entry: row, performance: scorePerformance(state.scored) };
    },
    // Priority queue by tier: higher tier first, first in first out
    // inside a tier. Local ordering only, no worker runs yet.
    enqueue({ kind } = {}) {
      const block = accessBlock();
      if (block) return fail(block);
      if (!['chat', 'analyse', 'convert', 'book'].includes(kind)) return fail('queue_kind_invalid');
      const tier = tierById(state.profile.tier);
      if (!tier) return fail('unknown_tier');
      const job = {
        id: `job_${randomBytes(6).toString('hex')}`, kind, tier: tier.id,
        queueRank: tier.queueRank, chatDelayMs: tier.chatDelayMs,
        enqueuedAt: new Date(now()).toISOString(), status: 'queued-local-placeholder',
      };
      state.queue.push(job);
      const ordered = [...state.queue].sort((a, b) => a.queueRank - b.queueRank || a.enqueuedAt.localeCompare(b.enqueuedAt));
      log('queue.enqueued', { id: job.id, kind, tier: tier.id });
      return { ok: true, job, position: ordered.findIndex((j) => j.id === job.id) + 1, queueLength: ordered.length, note: 'Ordering is real. Workers plug in at deploy; nothing runs or charges locally.' };
    },
    telegramLinkStart() {
      if (state.deleted) return fail('account_deleted');
      const code = String(Math.floor(100000 + (randomBytes(2).readUInt16BE(0) % 900000)));
      state.telegram.pendingCode = code;
      state.telegram.pendingExpiresAt = now() + 10 * 60e3;
      log('telegram.link_started', {});
      return {
        ok: true, linkCode: code, expiresAt: new Date(state.telegram.pendingExpiresAt).toISOString(),
        steps: ['Open the GOAT AI bot in Telegram (bot not connected in local beta).', `Send /link ${code} within 10 minutes.`, 'Confirm the same account, tier and quotas on the card the bot shows.'],
        note: 'Local placeholder for the /link flow. The code links accounts only; it is not a slip code.',
      };
    },
    telegramLinkConfirm({ code, handle } = {}) {
      if (state.deleted) return fail('account_deleted');
      if (!state.telegram.pendingCode) return fail('no_pending_link');
      if (now() > state.telegram.pendingExpiresAt) { state.telegram.pendingCode = null; return fail('link_code_expired'); }
      if (code !== state.telegram.pendingCode) return fail('link_code_mismatch');
      if (!handle || typeof handle !== 'string' || !/^@?[A-Za-z0-9_]{5,32}$/.test(handle.trim())) return fail('telegram_handle_invalid');
      state.telegram = { linked: true, handle: handle.trim().replace(/^@?/, '@'), pendingCode: null, pendingExpiresAt: null };
      log('telegram.linked', { handle: state.telegram.handle });
      return { ok: true, telegram: { linked: true, handle: state.telegram.handle }, note: 'Linked locally. Same account, entitlement and quotas apply on both surfaces once the bot is connected.' };
    },
    log,
  };
}
