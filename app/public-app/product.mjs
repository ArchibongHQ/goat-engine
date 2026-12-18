// Product surfaces decided 17 Dec 2026 (Decisions 41 to 48), wired
// into the subscriber app: 1 day trial with one-time Steady 2 and
// Banker slips, referral give 3 get 3, founding badge and price
// lock, cancellation hard wall, live scores by AI search shape, and
// conversion fan-out shape. Local beta only: no money moves, no live
// bookmaker call, no score or code is ever invented here.
import { createHash, randomBytes } from 'node:crypto';
import { createMappingTable } from '../conversion/src/mapping.js';
import { createAdapterRegistry, createLocalStubAdapter } from '../conversion/src/adapter.js';
import { createConversionService, createQuotaLedger } from '../conversion/src/service.js';
import { BOOKMAKER_WALL } from '../board-product/src/index.js';
import { createFanOutJobs, wallHealth, PROVEN_WORDING } from '../conversion/src/spike.js';
import { trackSlip } from './live-tracking.mjs';
import { createTrackingAlerts } from './tracking-alerts.mjs';

export const TRIAL_DAYS = 1;
export const REFERRAL_DAYS = 3;
export const REFERRAL_CAP = 10;
export const FOUNDING_CAP = 50;
// CP-02: a guest gets one free conversion a day, no sign up. One is
// the whole offer, so the cap is visible before and after the run.
export const GUEST_DAILY_CAP = 1;
const DAY = 24 * 3600e3;
// Proven wording: 8 bookies plus Betway by link. Betway never gets
// an adapter here, it stays a link-only direction in the fan-out.
export const FANOUT_TARGETS = Object.freeze(BOOKMAKER_WALL.map((b) => b.name));

const esc = (v) => String(v ?? '').replace(/[&<>"']/g,
  (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const page = (title, body) => '<!doctype html><html lang="en"><head><meta charset="utf-8">'
  + `<meta name="viewport" content="width=device-width,initial-scale=1"><title>${esc(title)}</title></head>`
  + `<body><main>${body}</main></body></html>`;

export function referralPage() {
  return page('Refer a friend, get 3 days', '<h1>Refer a friend. You both get 3 days.</h1>'
    + '<p><strong>Give 3, get 3.</strong> Your friend gets 3 extra days when they join with your code. '
    + 'You get 3 extra days for every friend who joins, up to 10 friends.</p>'
    + '<ul><li>Extra days add to the pass you already have.</li>'
    + '<li>No cash, no points trick. Days only.</li>'
    + '<li>One claim per person. You cannot claim your own code.</li></ul>'
    + '<p>Sign in to see your code and link on <a href="/api/referral">your referral page data</a>.</p>'
    + '<p>18+ only. Analysis only, no profit promise.</p>');
}

export function cancelPage() {
  return page('How to cancel', '<h1>How to cancel</h1>'
    + '<p>Cancellation is done in support chat, not with a button. '
    + 'Open support chat, say you want to cancel, and support confirms it in the same thread with a reference.</p>'
    + '<p>Your pass keeps working until the days you paid for run out. '
    + 'There are no refunds. Unused value becomes credit where the terms allow it.</p>'
    + '<p><a href="/api/billing/cancel-info">Cancellation details</a></p>');
}

// CP-15 and CP-16: what each listed route can really do today.
// Flags follow the wiring, not the wish. Adapter targets run the
// local conversion shape only, so book, view and track stay false
// and no code is minted. Betway is by link. A market carries only
// when the mapping table holds a row for it; every other market
// family stays behind until a row and a pair fixture prove it.
export const MARKETS_STAY = Object.freeze(['over-under', 'btts',
  'double-chance', 'draw-no-bet', 'asian-handicap', 'corners',
  'cards', 'team-goals', 'half-goals']);

export function bookmakerCoverage(mappingTable) {
  const carryFor = (name) => [...mappingTable.index.values()]
    .filter((e) => e.targetBookmaker === name && e.equivalence !== 'none')
    .map((e) => e.sourceMarket);
  const bookmakers = FANOUT_TARGETS.map((name) => {
    if (name === 'SportyBet') {
      return { name, role: 'source', codeMinted: false,
        flags: { convert: 'source', book: true, view: true, track: false },
        marketsCarry: [], marketsStay: [],
        note: 'Source bookmaker. Daily board slips book and view here.' };
    }
    if (name === 'Betway') {
      return { name, role: 'link-only', codeMinted: false,
        flags: { convert: 'link-only', book: false, view: false, track: false },
        marketsCarry: [], marketsStay: [...MARKETS_STAY],
        note: 'Betway is by link. No conversion runs to Betway here.' };
    }
    const marketsCarry = carryFor(name);
    return { name, role: 'conversion-target', codeMinted: false,
      flags: { convert: 'local-shape', book: false, view: false, track: false },
      marketsCarry,
      marketsStay: MARKETS_STAY.filter((m) => !marketsCarry.includes(m)),
      note: 'Local conversion shape only. No live bookmaker call, no code minted.' };
  });
  return { ok: true, sourceBookmaker: 'SportyBet', bookmakers,
    counts: { listed: bookmakers.length, liveProvenRoutes: 0 },
    label: `Proven wording: ${PROVEN_WORDING}. The list shows what works today. `
      + 'No route is live proven yet, so no count above the proven wording is claimed. '
      + 'Betway is by link.' };
}

export function bookmakersPage(mappingTable) {
  const c = bookmakerCoverage(mappingTable);
  const rows = c.bookmakers.map((b) => '<li><strong>' + esc(b.name) + '</strong>: '
    + esc(b.flags.convert)
    + (b.marketsCarry.length ? '. Markets that carry: ' + esc(b.marketsCarry.join(', ')) : '')
    + '. ' + esc(b.note) + '</li>').join('');
  return page('Supported bookmakers', '<h1>Supported bookmakers</h1>'
    + '<p>' + esc(c.label) + '</p><ul>' + rows + '</ul>'
    + '<p>Markets not named as carrying stay behind. A market joins the carry list '
    + 'only when its mapping and pair test prove it.</p>'
    + '<p><a href="/api/bookmakers/coverage">Coverage data</a></p>'
    + '<p><a href="/bookmakers/finder">Bookmaker finder and help guides</a></p>'
    + '<p>18+ only. Analysis only, no profit promise.</p>');
}

// CP-27: bookmaker finder and help guides. USSD, minimum stake,
// app and licence facts are as supplied by the reader, each with
// an https source and a checked date, or they stay unknown. A
// claimed fact with no source or date refuses the whole pack, and
// an unknown fact never passes a filter. Nothing is fetched from
// a bookmaker, nothing is stored, and no contact is invented: the
// guides send the reader to the bookmaker official channels.
export const FINDER_GUIDES = Object.freeze({
  withdrawal: Object.freeze([
    'Open the bookmaker official app or website yourself. Do not '
      + 'follow a withdrawal link from a message or a search ad.',
    'Check the name on the bookmaker account matches the name on '
      + 'the bank or wallet account you withdraw to.',
    'Read the withdrawal limits, fees and processing time on the '
      + 'withdrawal page before you confirm. A bonus balance can '
      + 'carry wagering rules that block a withdrawal.',
    'Keep the reference number, amount, date and time from the '
      + 'confirmation screen. You need them if the money is late.',
    'If the stated processing time passes, contact customer care '
      + 'through the official channel with that reference. Never '
      + 'share your password or a one-time code with anyone who '
      + 'asks, including anyone claiming to be support.',
  ]),
  customerCare: Object.freeze([
    'Use the help or contact page inside the bookmaker official '
      + 'app or website. A number or handle from a comment or a '
      + 'message is not proof it belongs to the bookmaker.',
    'State the problem in one message: account name, what '
      + 'happened, the date and time in WAT, the amount, and any '
      + 'reference number.',
    'Keep screenshots of the bet, the balance and the error. '
      + 'Send copies, never your password or a one-time code.',
    'Ask for a reference number for the case and the time by '
      + 'which they will reply. Write both down.',
    'If the reply does not resolve it, ask for escalation in the '
      + 'same thread, then check the licence named on the '
      + 'bookmaker site for its complaints route.',
  ]),
});

const FINDER_LABEL = 'Facts are as supplied by you, with the source '
  + 'and checked date you gave. They are not fetched from a '
  + 'bookmaker and not verified here. Unknown means not verified '
  + 'here, so check the bookmaker official site before you deposit. '
  + 'Analysis only. Picks can lose. 18+';

export function bookmakerFinder(input = {}) {
  if (!input || typeof input !== 'object' || Array.isArray(input)) {
    return { ok: false, reason: 'unknown_fields' };
  }
  if (Object.keys(input).some((k) => !['profiles', 'filters'].includes(k))) {
    return { ok: false, reason: 'unknown_fields' };
  }
  const filters = input.filters ?? {};
  if (!filters || typeof filters !== 'object' || Array.isArray(filters)) {
    return { ok: false, reason: 'filter_invalid' };
  }
  if (Object.keys(filters).some((k) => !['ussd', 'maxMinStakeNaira',
    'app', 'licence'].includes(k))) {
    return { ok: false, reason: 'unknown_filter_fields' };
  }
  if (('ussd' in filters && typeof filters.ussd !== 'boolean')
    || ('app' in filters && typeof filters.app !== 'boolean')
    || ('maxMinStakeNaira' in filters
      && !(Number.isFinite(filters.maxMinStakeNaira)
        && filters.maxMinStakeNaira > 0
        && filters.maxMinStakeNaira <= 1_000_000))
    || ('licence' in filters
      && !(typeof filters.licence === 'string'
        && filters.licence.trim().length >= 2
        && filters.licence.trim().length <= 80))) {
    return { ok: false, reason: 'filter_invalid' };
  }
  const profilesIn = input.profiles ?? [];
  if (!Array.isArray(profilesIn)
    || profilesIn.length > FANOUT_TARGETS.length) {
    return { ok: false, reason: 'profiles_invalid' };
  }
  const byName = new Map();
  for (const p of profilesIn) {
    if (!p || typeof p !== 'object' || Array.isArray(p)) {
      return { ok: false, reason: 'unknown_profile_fields' };
    }
    if (Object.keys(p).some((k) => !['bookmaker', 'ussd',
      'minStakeNaira', 'app', 'licence', 'source',
      'checkedAt'].includes(k))) {
      return { ok: false, reason: 'unknown_profile_fields' };
    }
    const name = typeof p.bookmaker === 'string' && FANOUT_TARGETS.find(
      (n) => n.toLowerCase() === p.bookmaker.trim().toLowerCase());
    if (!name) {
      return { ok: false, reason: 'unknown_bookmaker',
        bookmaker: typeof p.bookmaker === 'string'
          ? p.bookmaker.trim().slice(0, 40) : null,
        listed: [...FANOUT_TARGETS] };
    }
    if (byName.has(name)) {
      return { ok: false, reason: 'duplicate_bookmaker', bookmaker: name };
    }
    const ussd = p.ussd ?? null;
    if (ussd !== null && typeof ussd !== 'boolean'
      && !(typeof ussd === 'string' && /^\*[\d*#]{2,18}#$/.test(ussd.trim()))) {
      return { ok: false, reason: 'ussd_invalid', bookmaker: name };
    }
    const minStakeNaira = p.minStakeNaira ?? null;
    if (minStakeNaira !== null
      && !(Number.isFinite(minStakeNaira) && minStakeNaira > 0
        && minStakeNaira <= 1_000_000)) {
      return { ok: false, reason: 'min_stake_invalid', bookmaker: name };
    }
    const app = p.app ?? null;
    if (app !== null && typeof app !== 'boolean') {
      return { ok: false, reason: 'app_invalid', bookmaker: name };
    }
    const licence = typeof p.licence === 'string'
      ? p.licence.trim() : (p.licence ?? null);
    if (licence !== null
      && !(typeof licence === 'string' && licence.length >= 2
        && licence.length <= 80)) {
      return { ok: false, reason: 'licence_invalid', bookmaker: name };
    }
    const claimed = [ussd, minStakeNaira, app, licence]
      .some((v) => v !== null);
    let source = null;
    if (p.source != null) {
      try {
        const url = new URL(String(p.source));
        if (url.protocol !== 'https:') {
          return { ok: false, reason: 'source_must_be_https', bookmaker: name };
        }
        source = url.href;
      } catch {
        return { ok: false, reason: 'source_must_be_https', bookmaker: name };
      }
    } else if (claimed) {
      return { ok: false, reason: 'source_required', bookmaker: name };
    }
    let checkedAt = null;
    if (p.checkedAt != null) {
      const t = Date.parse(String(p.checkedAt));
      if (!Number.isFinite(t) || t > Date.now() + 24 * 3600e3) {
        return { ok: false, reason: 'checked_at_invalid', bookmaker: name };
      }
      checkedAt = new Date(t).toISOString().slice(0, 10);
    } else if (claimed) {
      return { ok: false, reason: 'checked_at_required', bookmaker: name };
    }
    byName.set(name, { name,
      ussd: typeof ussd === 'string' ? ussd.trim() : ussd,
      minStakeNaira, app, licence, source, checkedAt,
      factStatus: claimed ? 'as_supplied' : 'not_verified_here' });
  }
  const rows = FANOUT_TARGETS.map((name) => byName.get(name) ?? {
    name, ussd: null, minStakeNaira: null, app: null, licence: null,
    source: null, checkedAt: null, factStatus: 'not_verified_here' });
  const reasonsFor = (b) => {
    const reasons = [];
    if ('ussd' in filters) {
      if (b.ussd === null) reasons.push('ussd_unknown');
      else if (Boolean(b.ussd) !== filters.ussd) reasons.push('ussd_mismatch');
    }
    if ('maxMinStakeNaira' in filters) {
      if (b.minStakeNaira === null) reasons.push('min_stake_unknown');
      else if (b.minStakeNaira > filters.maxMinStakeNaira) {
        reasons.push('min_stake_above_filter');
      }
    }
    if ('app' in filters) {
      if (b.app === null) reasons.push('app_unknown');
      else if (b.app !== filters.app) reasons.push('app_mismatch');
    }
    if ('licence' in filters) {
      if (b.licence === null) reasons.push('licence_unknown');
      else if (b.licence.toLowerCase()
        !== filters.licence.trim().toLowerCase()) {
        reasons.push('licence_mismatch');
      }
    }
    return reasons;
  };
  const matched = [];
  const excluded = [];
  for (const b of rows) {
    const reasons = reasonsFor(b);
    if (reasons.length) excluded.push({ ...b, reasons });
    else matched.push(b);
  }
  const factLine = (b) => {
    if (b.factStatus === 'not_verified_here') {
      return `${b.name}: USSD, minimum stake, app and licence not verified here.`;
    }
    const ussd = b.ussd === null ? 'USSD unknown'
      : b.ussd === false ? 'no USSD'
        : `USSD ${b.ussd === true ? 'yes' : b.ussd}`;
    const stake = b.minStakeNaira === null ? 'minimum stake unknown'
      : `minimum stake ₦${b.minStakeNaira}`;
    const app = b.app === null ? 'app unknown'
      : b.app ? 'has an app' : 'no app';
    const licence = b.licence === null ? 'licence unknown'
      : `licence ${b.licence}`;
    return `${b.name}: ${ussd}, ${stake}, ${app}, ${licence} `
      + `(as supplied, checked ${b.checkedAt}).`;
  };
  return { ok: true, matched, excluded,
    counts: { listed: rows.length, matched: matched.length,
      excluded: excluded.length },
    filters, guides: FINDER_GUIDES,
    lines: [...matched.map(factLine),
      ...excluded.map((b) => `${b.name}: left out (${b.reasons.join(', ')}).`)],
    label: FINDER_LABEL };
}

export function bookmakerFinderPage() {
  const r = bookmakerFinder({});
  const rows = r.matched.map((b) => '<li><strong>' + esc(b.name)
    + '</strong>: USSD, minimum stake, app and licence not verified here.</li>')
    .join('');
  const guide = (title, steps) => '<h2>' + esc(title) + '</h2><ol>'
    + steps.map((s) => '<li>' + esc(s) + '</li>').join('') + '</ol>';
  return page('Bookmaker finder', '<h1>Bookmaker finder</h1>'
    + '<p>' + esc(r.label) + '</p><ul>' + rows + '</ul>'
    + '<p>Filter by USSD, minimum stake, app and licence in the '
    + 'finder card on the home page, with facts you supply from a '
    + 'source you name. A fact with no source and checked date is '
    + 'refused, and an unknown fact never passes a filter.</p>'
    + guide('Withdrawal guide', FINDER_GUIDES.withdrawal)
    + guide('Customer care guide', FINDER_GUIDES.customerCare)
    + '<p><a href="/api/bookmakers/finder">Finder data</a> · '
    + '<a href="/bookmakers">Supported bookmakers</a></p>'
    + '<p>18+ only. Analysis only, no profit promise.</p>');
}

export function liveScoresPage() {
  return page('Live scores', '<h1>Live scores</h1>'
    + '<p>Live scores come from AI search on day one. That is not a licensed live feed, '
    + 'so every score shows its source and the time it was seen, and stale scores are labelled stale.</p>'
    + '<p><a href="/api/live-scores">Live scores data</a></p>');
}

// AI search rows are untrusted input. A row ships only with teams,
// whole-number goals, an https source and a seen-at time. Anything
// else drops with a count, never a guess.
export function normalizeAiSearchScores(rows, nowMs = Date.now()) {
  const scores = [];
  let dropped = 0;
  for (const r of Array.isArray(rows) ? rows : []) {
    const goals = (v) => Number.isInteger(v) && v >= 0 && v <= 30;
    const seen = Date.parse(r?.observedAt || '');
    let source = null;
    try { source = new URL(r?.sourceUrl || ''); } catch { source = null; }
    if (!r?.home || !r?.away || !goals(r.homeGoals) || !goals(r.awayGoals)
      || !Number.isFinite(seen) || seen > nowMs + 60e3 || source?.protocol !== 'https:') {
      dropped += 1;
      continue;
    }
    const ageSeconds = Math.max(0, Math.round((nowMs - seen) / 1000));
    scores.push({
      home: String(r.home).slice(0, 80), away: String(r.away).slice(0, 80),
      homeGoals: r.homeGoals, awayGoals: r.awayGoals,
      minute: Number.isInteger(r.minute) && r.minute >= 0 && r.minute <= 130 ? r.minute : null,
      sourceUrl: source.href, observedAt: new Date(seen).toISOString(),
      ageSeconds, stale: ageSeconds > 180, finished: r.finished === true,
    });
  }
  return { scores, dropped };
}

export function createProduct({ db, prices, now = () => Date.now(), getBoard, tierPolicy, liveScoreProvider = null, trackingSender = null }) {
  const trackingAlerts = createTrackingAlerts({ db, now, provider: liveScoreProvider, sender: trackingSender });
  for (const key of ['trials', 'referrals', 'founding', 'supportThreads', 'guestConversions']) {
    db.data[key] = db.data[key] || [];
  }
  const audit = (action, detail) => db.audit(action, detail, now());

  // Referral and trial days extend a live pass in place. With no live
  // pass they start a JJC pass, named by source so founding and paid
  // checks can tell free days from paid days.
  function grantDays(userId, days, source) {
    const t = now();
    const live = db.data.entitlements.find((e) => e.userId === userId && t < e.expiresAt);
    if (live) {
      live.expiresAt += days * DAY;
      db.save();
      return { tier: live.tier, expiresAt: live.expiresAt, extended: true };
    }
    const entitlement = { userId, tier: 'jjc', reference: `${source}_${randomBytes(6).toString('hex')}`,
      provider: 'local', grantedAt: t, expiresAt: t + days * DAY, source };
    db.data.entitlements = db.data.entitlements.filter((e) => e.userId !== userId);
    db.data.entitlements.push(entitlement);
    db.save();
    return { tier: 'jjc', expiresAt: entitlement.expiresAt, extended: false };
  }

  const trialRow = (userId) => db.data.trials.find((x) => x.userId === userId) || null;
  const trialView = (row) => row && {
    startedAt: row.startedAt, expiresAt: row.expiresAt,
    active: now() < row.expiresAt, days: TRIAL_DAYS, cardRequired: false,
    chat: false, fullBoard: true,
    oneTimeSlips: row.oneTimeSlips,
    note: 'One day, no card, full board, no chat. Steady 2 and Banker are given once, at trial start.',
  };

  function referralRow(userId) {
    let row = db.data.referrals.find((x) => x.userId === userId);
    if (!row) {
      row = { userId, code: `REF-${randomBytes(5).toString('hex').toUpperCase()}`,
        claimedBy: [], claimedCode: null, createdAt: now() };
      db.data.referrals.push(row);
      db.save();
    }
    return row;
  }

  // Founding: first 50 paid users. Assignment is idempotent and the
  // price lock is a snapshot of the decided prices at assignment, so
  // a later price rise cannot move a founding member.
  function foundingFor(userId) {
    const existing = db.data.founding.find((x) => x.userId === userId);
    if (existing) return { founding: true, ...existing };
    const paid = db.data.entitlements.find((e) => e.userId === userId
      && ['webhook', 'paystack_webhook_verified'].includes(e.source));
    if (!paid || db.data.founding.length >= FOUNDING_CAP) {
      return { founding: false, cap: FOUNDING_CAP, taken: db.data.founding.length,
        note: 'Founding badge and locked prices go to the first 50 paid members.' };
    }
    const row = { userId, seq: db.data.founding.length + 1, badge: 'Founding member',
      priceLock: structuredClone(prices), lockedAt: now() };
    db.data.founding.push(row);
    audit('founding.assigned', { userId, seq: row.seq });
    db.save();
    return { founding: true, ...row };
  }

  // Fan-out shape on the real conversion service with local stub
  // adapters: per-direction outcomes, one quota charge per attempt,
  // code always null until a live gated adapter exists.
  const mappingTable = createMappingTable({ version: 1, entries: FANOUT_TARGETS
    .filter((name) => name !== 'SportyBet' && name !== 'Betway')
    .map((name) => ({ sourceBookmaker: 'SportyBet', targetBookmaker: name,
      sourceMarket: '1x2', targetMarket: '1x2', equivalence: 'exact', flags: [] })) });
  const registry = createAdapterRegistry();
  for (const name of FANOUT_TARGETS) {
    if (name !== 'SportyBet' && name !== 'Betway') {
      registry.register(createLocalStubAdapter({ bookmaker: name, availableMarkets: [] }));
    }
  }
  // One ledger per user, seeded once at the tier daily allowance.
  // Restart resets it, which is fine for the local beta shape.
  const conversionByUser = new Map();
  const conversionFor = (userId, allowance) => {
    if (!conversionByUser.has(userId)) {
      conversionByUser.set(userId, createConversionService({ mappingTable, registry,
        quotaLedger: createQuotaLedger({ [userId]: allowance }),
        sleeper: async () => {}, minDelayMs: 0 }));
    }
    return conversionByUser.get(userId);
  };
  const jobsByUser = new Map();
  const jobMeta = new Map();
  const jobsFor = (userId, allowance) => {
    if (!jobsByUser.has(userId)) jobsByUser.set(userId, createFanOutJobs(conversionFor(userId, allowance)));
    return jobsByUser.get(userId);
  };
  const wallService = createConversionService({ mappingTable, registry,
    quotaLedger: createQuotaLedger({}), sleeper: async () => {}, minDelayMs: 0 });


  const lagosDay = (ms) => new Date(ms + 3600e3).toISOString().slice(0, 10);
  const guestDayKey = (visitorKey) => {
    const day = lagosDay(now());
    const storedKey = createHash('sha256')
      .update(`${day}|${String(visitorKey || 'unknown')}`).digest('hex');
    return { day, storedKey };
  };
  const guestCap = (visitorKey) => {
    const { day, storedKey } = guestDayKey(visitorKey);
    const used = db.data.guestConversions
      .filter((r) => r.day === day && r.visitorHash === storedKey).length;
    return { dailyCap: GUEST_DAILY_CAP, used,
      remaining: Math.max(0, GUEST_DAILY_CAP - used), day,
      resetsAt: new Date(Date.parse(`${day}T00:00:00Z`) + 23 * 3600e3).toISOString(),
      timezone: 'Africa/Lagos' };
  };
  const guestLabel = (cap, status) => `Guest conversion finished with status ${status}. No account was needed and no code is minted here, `
    + `the local adapters make no live bookmaker call. ${cap.used} of ${cap.dailyCap} free guest conversions used today, ${cap.remaining} left. `
    + `Proven wording: ${PROVEN_WORDING}. Betway is by link.`;

  return {
    trialStatus(userId) {
      const row = trialRow(userId);
      return row ? { ok: true, trial: trialView(row) }
        : { ok: true, trial: null, note: 'Trial not started. One day, no card, full board, no chat, plus one-time Steady 2 and Banker slips.' };
    },
    startTrial(userId) {
      if (trialRow(userId)) return { ok: false, reason: 'trial_already_used' };
      const board = getBoard();
      const pick = (category) => {
        const slip = (board.slips || []).find((s) => s.category === category);
        return slip
          ? { category, name: slip.name, code: slip.code, loadUrl: slip.loadUrl,
            status: slip.status, combinedOdds: slip.combinedOdds }
          : { category, name: category, code: null, loadUrl: null,
            status: 'empty', combinedOdds: null };
      };
      const t = now();
      const row = { userId, startedAt: t, expiresAt: t + TRIAL_DAYS * DAY,
        boardDate: board.date || null,
        oneTimeSlips: [pick('steady_2'), pick('banker_treble')] };
      db.data.trials.push(row);
      audit('trial.started', { userId, boardDate: row.boardDate });
      db.save();
      return { ok: true, trial: trialView(row) };
    },
    trialActive(userId) {
      const row = userId && trialRow(userId);
      return Boolean(row && now() < row.expiresAt);
    },
    referral(userId) {
      const row = referralRow(userId);
      return { ok: true, code: row.code, link: `/referral?ref=${row.code}`,
        giveDays: REFERRAL_DAYS, getDays: REFERRAL_DAYS, cap: REFERRAL_CAP,
        joined: row.claimedBy.length, daysEarned: row.claimedBy.length * REFERRAL_DAYS,
        claimed: Boolean(row.claimedCode),
        note: 'Give 3 days, get 3 days per friend, up to 10 friends. Days only, never cash.' };
    },
    claimReferral(userId, code) {
      const mine = referralRow(userId);
      if (mine.claimedCode) return { ok: false, reason: 'referral_already_claimed' };
      const owner = db.data.referrals.find((x) => x.code === String(code || '').trim().toUpperCase());
      if (!owner) return { ok: false, reason: 'referral_code_unknown' };
      if (owner.userId === userId) return { ok: false, reason: 'referral_self_claim' };
      if (owner.claimedBy.length >= REFERRAL_CAP) return { ok: false, reason: 'referral_cap_reached' };
      owner.claimedBy.push(userId);
      mine.claimedCode = owner.code;
      const friend = grantDays(userId, REFERRAL_DAYS, 'referral');
      const referrer = grantDays(owner.userId, REFERRAL_DAYS, 'referral');
      audit('referral.claimed', { userId, referrerId: owner.userId });
      db.save();
      return { ok: true, giveDays: REFERRAL_DAYS, getDays: REFERRAL_DAYS, friend, referrer };
    },
    foundingFor,
    cancelInfo() {
      return { ok: true, selfServeCancel: false, route: 'support-chat',
        faq: 'How to cancel: open support chat, say you want to cancel, support confirms in the same thread with a reference. Your pass runs to the end of the days you paid for. No refunds, credit only where the terms allow.',
        page: '/cancel' };
    },
    requestCancel(userId) {
      // Decision 48 hard wall, but the request is a real support
      // thread: reference, message and pending status, so the admin
      // queue can answer it and the user can quote it back. The pass
      // itself is never touched here. A repeat tap while one request
      // is open reuses it instead of flooding the queue.
      db.reloadCollection?.('supportThreads');
      const open = db.data.supportThreads.find((t) => t.userId === userId
        && t.kind === 'cancellation' && t.reference
        && ['pending', 'answered'].includes(t.status));
      if (open) {
        return { ok: false, reason: 'cancellation_support_chat_only', hardWall: true,
          entitlementChanged: false, thread: open, ...this.cancelInfo() };
      }
      const at = new Date(now()).toISOString();
      const summary = 'Cancellation request. Please cancel my plan and confirm here.';
      const thread = { id: `cancel-${randomBytes(6).toString('hex')}`,
        reference: `SUP-${randomBytes(3).toString('hex').toUpperCase()}`,
        userId, kind: 'cancellation', tag: 'account', summary,
        status: 'pending', createdAt: at, updatedAt: at,
        messages: [{ from: 'user', text: summary, at }] };
      db.data.supportThreads.push(thread);
      audit('billing.cancel_requested',
        { userId, threadId: thread.id, reference: thread.reference });
      db.save();
      return { ok: false, reason: 'cancellation_support_chat_only', hardWall: true,
        entitlementChanged: false, thread, ...this.cancelInfo() };
    },
    liveScores() {
      return { ok: true, status: 'ai_search_day_one', source: 'ai_search',
        licensedFeed: false, scores: [], fetchedAt: null, staleAfterSeconds: 180,
        label: 'Live scores come from AI search, not a licensed feed. No scores are shown until a search result carries a source and a seen-at time. Stale scores are labelled stale.' };
    },
    // Promise 24: wall health from canary records only. None run
    // locally, so every direction reads unknown, never healthy.
    bookmakerCoverage() { return bookmakerCoverage(mappingTable); },
    bookmakersPage() { return bookmakersPage(mappingTable); },
    bookmakerFinder(input) { return bookmakerFinder(input); },
    bookmakerFinderPage() { return bookmakerFinderPage(); },
    bookmakerWall() {
      const wall = wallHealth(wallService, [], { now: now() });
      return { ok: true, ...wall,
        bookmakers: [...FANOUT_TARGETS],
        linkOnly: ['Betway'], source: 'SportyBet',
        label: `Proven wording: ${PROVEN_WORDING}. Health is unknown until a canary runs against a live route. Betway is by link.` };
    },
    // Promise 7 tracking: no provider wired means unavailable, legs
    // unknown, nothing invented.
    async liveScoresTracked(legs) {
      const r = await trackSlip(legs, { provider: liveScoreProvider });
      return { ok: true, ...r };
    },
    // CP-11: watch supplied legs and raise kick-off, goal, cut,
    // stale and full-time alerts from sourced score changes. No
    // sender wired means alerts are stored as not sent.
    trackingWatch(userId, body) { return trackingAlerts.watch(userId, body); },
    trackingWatches(userId) { return trackingAlerts.list(userId); },
    trackingUnwatch(userId, id) { return trackingAlerts.unwatch(userId, id); },
    trackingPoll(userId) { return trackingAlerts.poll(userId); },
    // Promise 18 as a pollable job. One quota charge, partial
    // directions visible while it runs, Betway stays link only.
    startFanOutJob(userId, tier, body = {}) {
      const policy = tierPolicy(tier);
      if (!policy?.capabilities?.convert) return { ok: false, reason: 'tier_cannot_convert' };
      const legs = Array.isArray(body.legs) ? body.legs.slice(0, 50) : [];
      if (!legs.length || legs.some((l) => !l?.fixtureId || !l?.market || !l?.selection)) {
        return { ok: false, reason: 'legs_required' };
      }
      const targets = Array.isArray(body.targetBookmakers) && body.targetBookmakers.length
        ? [...new Set(body.targetBookmakers)] : [...FANOUT_TARGETS];
      const unknown = targets.filter((t) => !FANOUT_TARGETS.includes(t));
      if (unknown.length) return { ok: false, reason: 'unknown_bookmaker', unknown };
      const adapterTargets = targets.filter((t) => t !== 'SportyBet' && t !== 'Betway');
      if (!adapterTargets.length) return { ok: false, reason: 'no_adapter_targets' };
      const job = jobsFor(userId, policy.quotas.conversionsPerDay || 0).start({
        userId, idempotencyKey: String(body.idempotencyKey || randomBytes(8).toString('hex')),
        sourceBookmaker: 'SportyBet', targetBookmakers: adapterTargets,
        authMode: 'logged-out', legs });
      jobMeta.set(job.id, { userId, targets });
      audit('conversion.fan_out_job', { userId, tier, targets, jobId: job.id });
      return { ok: true, job: this.fanOutJob(userId, job.id).job };
    },
    fanOutJob(userId, jobId) {
      const meta = jobMeta.get(jobId);
      if (!meta || meta.userId !== userId) return { ok: false, reason: 'job_not_found' };
      const job = jobsByUser.get(userId)?.get(jobId, userId);
      if (!job) return { ok: false, reason: 'job_not_found' };
      const directions = meta.targets.map((name) => {
        if (name === 'Betway') return { targetBookmaker: name, status: 'link-only', code: null, flags: ['betway-by-link'], legs: [] };
        if (name === 'SportyBet') return { targetBookmaker: name, status: 'source', code: null, flags: [], legs: [] };
        return job.directions.find((d) => d.targetBookmaker === name)
          || { targetBookmaker: name, status: 'pending', code: null, flags: [], legs: [] };
      });
      return { ok: true, job: { ...job, directions,
        label: `Local fan-out job. Stub adapters make no live bookmaker call and never mint a code. Betway is by link. Proven wording: ${PROVEN_WORDING}.` } };
    },

    // CP-02 guest conversion. The visitor key arrives hashed from
    // the server and is hashed again with the Lagos day before it
    // is stored, so no address or browser string is ever kept and
    // yesterday rows cannot match today. Rows older than today are
    // pruned on the next write. Bad input and the Betway link-only
    // target are refused before any cap moves. A replay of the same
    // key and slip returns the stored result and burns nothing.
    guestStatus(visitorKey) {
      const cap = guestCap(visitorKey);
      return { ok: true, guest: true, accountRequired: false, cap,
        sourceBookmaker: 'SportyBet',
        targetBookmakers: FANOUT_TARGETS.filter((n) => n !== 'SportyBet' && n !== 'Betway'),
        linkOnly: ['Betway'],
        label: `1 free guest conversion a day, no sign up. ${cap.remaining} left today. Proven wording: ${PROVEN_WORDING}. Betway is by link.` };
    },
    async guestConvert(visitorKey, body = {}) {
      const capNow = () => guestCap(visitorKey);
      const refuse = (reason, extra = {}) => ({ ok: false, guest: true, reason, cap: capNow(), ...extra });
      const key = typeof body.idempotencyKey === 'string' ? body.idempotencyKey.trim() : '';
      if (!key || key.length > 128) return refuse('idempotency_key_required');
      const legs = Array.isArray(body.legs) ? body.legs : [];
      const cleanLegs = legs.map((l) => ({
        fixtureId: String(l?.fixtureId ?? '').slice(0, 120),
        market: String(l?.market ?? '').slice(0, 120),
        selection: String(l?.selection ?? '').slice(0, 120),
      }));
      if (!cleanLegs.length || cleanLegs.length > 50
        || cleanLegs.some((l) => !l.fixtureId || !l.market || !l.selection)) {
        return refuse('legs_required');
      }
      const target = body.targetBookmaker;
      if (!FANOUT_TARGETS.includes(target)) return refuse('unknown_bookmaker');
      if (target === 'SportyBet') return refuse('target_is_source');
      if (target === 'Betway') return refuse('target_link_only', { linkOnly: ['Betway'] });
      const { day, storedKey } = guestDayKey(visitorKey);
      const fingerprint = createHash('sha256')
        .update(JSON.stringify({ target, legs: cleanLegs })).digest('hex');
      const prior = db.data.guestConversions.find((r) => r.day === day
        && r.visitorHash === storedKey && r.idempotencyKey === key);
      if (prior) {
        if (prior.fingerprint !== fingerprint) return refuse('idempotency_key_reused');
        if (prior.status === 'pending') return refuse('conversion_in_progress');
        return { ok: true, guest: true, idempotentReplay: true, code: null,
          status: prior.status, direction: prior.direction, cap: capNow(),
          label: guestLabel(capNow(), prior.status) };
      }
      if (capNow().remaining < 1) {
        return refuse('guest_daily_cap_reached', {
          label: 'You have used your 1 free guest conversion today. Sign up for more conversions, or come back tomorrow.' });
      }
      // Reserve the cap slot before the await, so two parallel
      // calls from one guest cannot both pass the cap check.
      db.data.guestConversions = db.data.guestConversions.filter((r) => r.day === day);
      const row = { day, visitorHash: storedKey, idempotencyKey: key,
        fingerprint, targetBookmaker: target, status: 'pending',
        direction: null, createdAt: now() };
      db.data.guestConversions.push(row);
      db.save();
      const guestId = `guest:${storedKey}`;
      let result;
      try {
        result = await conversionFor(guestId, GUEST_DAILY_CAP).convert({
          userId: guestId, idempotencyKey: key, sourceBookmaker: 'SportyBet',
          targetBookmaker: target, authMode: 'logged-out', legs: cleanLegs });
      } finally {
        conversionByUser.delete(guestId);
      }
      const direction = { targetBookmaker: target, status: result.status,
        code: null, flags: result.flags, legs: result.legs };
      row.status = result.status;
      row.direction = direction;
      audit('conversion.guest', { day, target, status: result.status });
      db.save();
      const cap = capNow();
      return { ok: true, guest: true, idempotentReplay: false, code: null,
        status: result.status, direction, cap, label: guestLabel(cap, result.status) };
    },
    async convertFanOut(userId, tier, body = {}) {
      const policy = tierPolicy(tier);
      if (!policy?.capabilities?.convert) return { ok: false, reason: 'tier_cannot_convert' };
      const legs = Array.isArray(body.legs) ? body.legs.slice(0, 50) : [];
      if (!legs.length || legs.some((l) => !l?.fixtureId || !l?.market || !l?.selection)) {
        return { ok: false, reason: 'legs_required' };
      }
      const targets = Array.isArray(body.targetBookmakers) && body.targetBookmakers.length
        ? [...new Set(body.targetBookmakers)] : [...FANOUT_TARGETS];
      const unknown = targets.filter((t) => !FANOUT_TARGETS.includes(t));
      if (unknown.length) return { ok: false, reason: 'unknown_bookmaker', unknown };
      const adapterTargets = targets.filter((t) => t !== 'SportyBet' && t !== 'Betway');
      let result = { status: 'failed', quotaCharged: 0, directions: [], flags: [] };
      if (adapterTargets.length) {
        result = await conversionFor(userId, policy.quotas.conversionsPerDay || 0)
          .convertMulti({ userId,
          idempotencyKey: String(body.idempotencyKey || randomBytes(8).toString('hex')),
          sourceBookmaker: 'SportyBet', targetBookmakers: adapterTargets,
          authMode: 'logged-out', legs });
      }
      const directions = targets.map((name) => {
        if (name === 'Betway') {
          return { targetBookmaker: name, status: 'link-only', code: null,
            flags: ['betway-by-link'], legs: [] };
        }
        if (name === 'SportyBet') {
          return { targetBookmaker: name, status: 'source', code: null, flags: [], legs: [] };
        }
        return result.directions.find((d) => d.targetBookmaker === name)
          || { targetBookmaker: name, status: 'failed', code: null, flags: ['no-result'], legs: [] };
      });
      audit('conversion.fan_out', { userId, tier, targets, status: result.status });
      return { ok: true, status: result.status, quotaCharged: result.quotaCharged,
        code: null, directions,
        label: 'Local fan-out shape. Stub adapters make no live bookmaker call and never mint a code. Betway is by link. Proven wording: 8 bookies plus Betway by link.' };
    },
  };
}
