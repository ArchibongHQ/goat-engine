// Product surfaces decided 17 Dec 2026 (Decisions 41 to 48), wired
// into the subscriber app, with Peter's correction of 20 Dec 2026:
// the Free Trial value is the 3 odds slip code shown one time only.
// Referral give 3 get 3, founding badge and price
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
import { parseStrictTimestampMs } from './strict-timestamp.mjs';

export const TRIAL_DAYS = 1;
export const REFERRAL_DAYS = 3;
export const REFERRAL_CAP = 10;
// A claim only records who invited whom. It grants nothing. The
// invited friend must start a first paid pass within this window
// for both sides to receive 3 access days.
export const REFERRAL_PENDING_DAYS = 30;
export const REFERRAL_MAX_REFERRER_DAYS = REFERRAL_DAYS * REFERRAL_CAP;
export const REFERRAL_MAX_TOTAL_ACCESS_DAYS = REFERRAL_MAX_REFERRER_DAYS * 2;
// Farming brake: at most this many rewarded friends per referrer in
// any rolling day. A fourth first paid pass stays pending and is
// rewarded when the rolling window opens, so the reward is deferred
// rather than lost.
export const REFERRAL_DAILY_CAP = 3;
// C-20 desk structure: cancellation and credit claims carry a named
// reason from a fixed list, so the desk can count why people leave
// or claim instead of mining free text. Free text still rides in
// the thread message.
export const CANCEL_REASONS = Object.freeze(['too-expensive', 'not-using',
  'board-quality', 'payment-problem', 'taking-a-break', 'other']);
export const CREDIT_REASONS = Object.freeze(['duplicate-payment',
  'board-missed', 'pass-not-applied', 'wrong-plan', 'other']);
export const FOUNDING_CAP = 50;
// CP-02: a guest gets one free conversion a day, no sign up. One is
// the whole offer, so the cap is visible before and after the run.
export const GUEST_DAILY_CAP = 1;
const DAY = 24 * 3600e3;
// Proven wording lives in PROVEN_WORDING (conversion spike):
// SportyBet source, 6 local shape targets, Betway refused with
// no link offered, 0 live routes proven. Betway never gets an
// adapter here, it stays a refused direction in the fan-out.
export const FANOUT_TARGETS = Object.freeze(BOOKMAKER_WALL.map((b) => b.name));

const esc = (v) => String(v ?? '').replace(/[&<>"']/g,
  (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const page = (title, body) => '<!doctype html><html lang="en"><head><meta charset="utf-8">'
  + `<meta name="viewport" content="width=device-width,initial-scale=1"><title>${esc(title)}</title></head>`
  + `<body><main>${body}</main></body></html>`;

export function referralPage() {
  return page('Refer a friend, get 3 days', '<h1>Refer a friend. You both get 3 days.</h1>'
    + '<p><strong>Give 3 days, get 3 days.</strong> Your friend claims your code before '
    + 'their first paid pass. When that first paid pass starts, you each receive 3 extra '
    + 'days of access, for up to 10 friends per account.</p>'
    + '<ul><li>Claiming a code alone grants no days. The reward starts only when the '
    + 'invited friend starts a first paid pass.</li>'
    + '<li>The claim stays pending for 30 days. If the first paid pass has not started '
    + 'by then, the claim expires and grants nothing.</li>'
    + '<li>Extra days extend the pass you already have. If you have no live pass, the '
    + '3 referral days start as JJC access.</li>'
    + '<li>Referral credit is access time only, never cash. It cannot be withdrawn '
    + 'or transferred.</li>'
    + '<li>If that first paid pass is refunded or disputed, the referral days from '
    + 'it are removed.</li>'
    + '<li>One claim per person. You cannot claim your own code, and a person who has '
    + 'already started a first paid pass cannot claim later.</li>'
    + '<li>At most 3 friends can be rewarded in one rolling day. A later reward stays '
    + 'pending until the window opens.</li></ul>'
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
// and no code is minted. Betway conversion is refused and no Betway link is offered. A market carries only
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
      return { name, role: 'refused', codeMinted: false,
        flags: { convert: 'refused', book: false, view: false, track: false },
        marketsCarry: [], marketsStay: [...MARKETS_STAY],
        note: 'Betway conversion is refused and no Betway link is offered. No conversion runs to Betway here.' };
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
      + 'No count above the proven wording is claimed.' };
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
    const seen = parseStrictTimestampMs(r?.observedAt);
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

export function createProduct({ db, prices, now = () => Date.now(), getBoard, tierPolicy, liveScoreProvider = null, trackingSender = null, supportWindowHours = null, externalEntitlementFor = null, extendExternalEntitlement = null,
  revokeExternalExtension = null, restoreExternalExtension = null,
  referralEmailSender = null, hasExternalPaidPassHistory = null,
  externalPaidPassEvidence = null }) {
  const trackingAlerts = createTrackingAlerts({ db, now, provider: liveScoreProvider, sender: trackingSender });
  for (const key of ['trials', 'referrals', 'referralEmails', 'founding', 'supportThreads', 'guestConversions']) {
    db.data[key] = db.data[key] || [];
  }
  // A row left in sending state by a crashed process is retryable.
  // The stable idempotency key protects the provider send.
  for (const row of db.data.referralEmails) {
    if (row.status === 'sending') row.status = 'pending';
  }
  let referralEmailFlush = null;
  const audit = (action, detail) => db.audit(action, detail, now());

  // Referral days extend the stronger live pass in place, whichever
  // checkout store granted it. With no live pass they start a JJC
  // pass, named by source so founding and paid checks can tell free
  // days from paid days. The idempotency key makes a replayed paid
  // event or a deferred settlement retry grant each side once only.
  const TIER_RANK = { 'free-trial': 0, jjc: 1, 'obong-owo': 2, odogwu: 3 };
  const keyHash = (key) => createHash('sha256').update(String(key)).digest('hex');
  const grantKeyMatches = (stored, key) => stored === key || stored === keyHash(key);
  const transact = (fn) => (typeof db.transaction === 'function' ? db.transaction(fn) : fn());
  function planGrant(userId, days, source, idempotencyKey = null) {
    const t = now();
    const reference = idempotencyKey
      ? `${source}_${createHash('sha256').update(`${idempotencyKey}:${userId}`).digest('hex').slice(0, 24)}`
      : `${source}_${randomBytes(6).toString('hex')}`;
    if (String(userId).startsWith('deleted-')) {
      return { userId, days, source, idempotencyKey, reference: null, store: 'deleted_referrer', tier: null };
    }
    const live = db.data.entitlements.find((e) => e.userId === userId && !e.revoked
      && (t < e.expiresAt
        || (['webhook', 'paystack_webhook_verified'].includes(e.source)
          && !e.noGrace && t < e.expiresAt + 7 * DAY)));
    const external = externalEntitlementFor?.(userId) || null;
    const externalWins = external && extendExternalEntitlement && (!live
      || (TIER_RANK[external.tier] ?? 0) > (TIER_RANK[live.tier] ?? 0)
      || ((TIER_RANK[external.tier] ?? 0) === (TIER_RANK[live.tier] ?? 0)
        && external.expiresAt >= live.expiresAt));
    return { userId, days, source, idempotencyKey, reference,
      store: externalWins ? 'billing' : 'local',
      tier: externalWins ? external.tier : (live?.tier || 'jjc') };
  }
  function executeGrant(plan) {
    const { userId, days, source, idempotencyKey, reference } = plan;
    if (plan.store === 'deleted_referrer' || String(userId).startsWith('deleted-')) {
      return { ok: true, tier: null, expiresAt: null, extended: false,
        reference: null, deduped: false, store: 'deleted_referrer' };
    }
    const t = now();
    if (plan.store === 'billing') {
      if (!extendExternalEntitlement) {
        return { ok: false, reason: 'referral_extension_failed' };
      }
      const extended = extendExternalEntitlement({
        userId, days, reference, source, idempotencyKey,
      });
      if (extended?.ok) {
        return { ok: true, tier: extended.tier || plan.tier,
          expiresAt: extended.expiresAt, extended: true, reference,
          deduped: Boolean(extended.deduped), store: 'billing' };
      }
      return { ok: false, reason: extended?.reason || 'referral_extension_failed' };
    }
    const priorGrant = idempotencyKey && db.data.entitlements.find((e) => e.userId === userId
      && (e.referralGrantKeys || []).some((stored) => grantKeyMatches(stored, idempotencyKey)));
    if (priorGrant) {
      return { ok: true, tier: priorGrant.tier, expiresAt: priorGrant.expiresAt,
        extended: true, reference, deduped: true, store: 'local' };
    }
    const live = db.data.entitlements.find((e) => e.userId === userId && !e.revoked
      && (t < e.expiresAt
        || (['webhook', 'paystack_webhook_verified'].includes(e.source)
          && !e.noGrace && t < e.expiresAt + 7 * DAY)));
    if (live) {
      live.referralGrantKeys = live.referralGrantKeys || [];
      if (idempotencyKey && live.referralGrantKeys.some((stored) => grantKeyMatches(stored, idempotencyKey))) {
        return { ok: true, tier: live.tier, expiresAt: live.expiresAt,
          extended: true, reference, deduped: true, store: 'local' };
      }
      if (['webhook', 'paystack_webhook_verified'].includes(live.source)
        && idempotencyKey) {
        live.referralGraceRestoreByKey = live.referralGraceRestoreByKey || {};
        live.referralGraceRestoreByKey[keyHash(idempotencyKey)] = live.expiresAt + 7 * DAY;
      }
      live.expiresAt += days * DAY;
      if (idempotencyKey) live.referralGrantKeys.push(keyHash(idempotencyKey));
      return { ok: true, tier: live.tier, expiresAt: live.expiresAt,
        extended: true, reference, deduped: false, store: 'local' };
    }
    const entitlement = { userId, tier: 'jjc', reference,
      provider: 'local', grantedAt: t, expiresAt: t + days * DAY, source,
      referralGrantKeys: idempotencyKey ? [keyHash(idempotencyKey)] : [] };
    db.data.entitlements = db.data.entitlements.filter((e) => e.userId !== userId);
    db.data.entitlements.push(entitlement);
    return { ok: true, tier: 'jjc', expiresAt: entitlement.expiresAt,
      extended: false, reference, deduped: false, store: 'local' };
  }
  function grantDays(userId, days, source, idempotencyKey = null) {
    const plan = planGrant(userId, days, source, idempotencyKey);
    return plan.store === 'billing'
      ? executeGrant(plan)
      : transact(() => executeGrant(plan));
  }

  function queueReferralEmails(owner, refereeId, key, netDays = REFERRAL_DAYS) {
    db.data.referralEmails = db.data.referralEmails || [];
    for (const userId of [refereeId, owner.userId]) {
      if (String(userId).startsWith('deleted-')) continue;
      const user = (db.data.users || []).find((entry) => entry.id === userId);
      if (!user?.email) continue;
      const id = keyHash(`referral-email:${key}:${userId}`);
      if (db.data.referralEmails.some((row) => row.id === id)) continue;
      db.data.referralEmails.push({ id, userId, to: user.email, referralKey: key,
        template: 'referral_credit', days: netDays,
        idempotencyKey: `referral-credit:${id}`, status: 'pending',
        attempts: 0, createdAt: now(), sentAt: null, lastError: null });
    }
  }
  async function flushReferralEmails(options = {}) {
    if (referralEmailFlush) {
      await referralEmailFlush;
      return flushReferralEmails(options);
    }
    referralEmailFlush = flushReferralEmailsOnce(options)
      .finally(() => { referralEmailFlush = null; });
    return referralEmailFlush;
  }
  async function flushReferralEmailsOnce({ limit = 20, userIds = null } = {}) {
    db.data.referralEmails = db.data.referralEmails || [];
    const pruneBefore = now() - 30 * DAY;
    const keptEmails = db.data.referralEmails.filter((row) =>
      !((['sent', 'cancelled'].includes(row.status)
        && (row.sentAt || row.createdAt || 0) < pruneBefore)
        || (row.status === 'failed'
          && (row.failedAt || row.createdAt || 0) < pruneBefore)));
    if (keptEmails.length !== db.data.referralEmails.length) {
      transact(() => { db.data.referralEmails = keptEmails; });
    }
    const exhausted = db.data.referralEmails.filter((row) =>
      ['pending', 'sending'].includes(row.status) && row.attempts >= 5);
    if (exhausted.length) {
      transact(() => {
        for (const row of db.data.referralEmails) {
          if (!['pending', 'sending'].includes(row.status) || row.attempts < 5) continue;
          row.status = 'failed';
          row.failedAt = now();
          row.nextAttemptAt = null;
          row.lastError = row.lastError || 'attempts_exhausted';
          audit('referral.email_dead_letter', { userId: row.userId,
            referralEmailId: row.id, attempts: row.attempts });
        }
      });
    }
    if (!referralEmailSender) {
      return { ok: false, status: 'sender_not_configured',
        pending: db.data.referralEmails
          .filter((row) => ['pending', 'sending'].includes(row.status)).length,
        dead: db.data.referralEmails.filter((row) => row.status === 'failed').length };
    }
    let sent = 0;
    let failed = 0;
    let attempted = 0;
    for (const queued of [...db.data.referralEmails]) {
      if (attempted >= limit) break;
      if (userIds && !userIds.includes(queued.userId)) continue;
      if (queued.status === 'sent' || queued.status === 'failed'
        || queued.attempts >= 5 || (queued.nextAttemptAt || 0) > now()) continue;
      const row = transact(() => {
        const current = db.data.referralEmails.find((entry) => entry.id === queued.id);
        if (!current || current.status === 'sent' || current.status === 'failed'
          || current.status === 'cancelled'
          || current.attempts >= 5 || (current.nextAttemptAt || 0) > now()) return null;
        const hashedReferralKey = current.referralKey
          ? createHash('sha256').update(current.referralKey).digest('hex') : null;
        const claimEntry = current.referralKey
          ? db.data.referrals.flatMap((owner) => owner.claimLog || [])
            .find((entry) => entry.idempotencyKey === current.referralKey
              || entry.idempotencyKey === hashedReferralKey)
          : null;
        if (claimEntry) {
          if (claimEntry.revokedAt
            || (claimEntry.partialRevokedMs || 0) >= REFERRAL_DAYS * DAY) {
            current.status = 'cancelled';
            current.to = null;
            return null;
          }
          current.days = REFERRAL_DAYS
            - (claimEntry.partialRevokedMs || 0) / DAY;
        }
        current.status = 'sending';
        current.attempts += 1;
        current.lastAttemptAt = now();
        return { ...current };
      });
      if (!row) continue;
      attempted += 1;
      let result;
      try {
        result = await referralEmailSender({ to: row.to, template: row.template,
          vars: { days: row.days }, idempotencyKey: row.idempotencyKey });
      } catch {
        result = { ok: false, reason: 'sender_failed' };
      }
      const delivered = result?.ok === true || result?.status === 'queued';
      transact(() => {
        const current = db.data.referralEmails.find((entry) => entry.id === row.id);
        if (!current) return;
        current.status = delivered ? 'sent'
          : (current.attempts >= 5 ? 'failed' : 'pending');
        if (current.status === 'failed') current.failedAt = now();
        current.sentAt = delivered ? now() : null;
        if (delivered) current.to = null;
        current.nextAttemptAt = delivered || current.status === 'failed' ? null
          : now() + Math.min(60 * 60e3, 60e3 * (2 ** (current.attempts - 1)));
        current.lastError = delivered ? null : (result?.reason || 'sender_failed');
        current.providerMode = result?.mode || null;
        if (current.status === 'failed') {
          audit('referral.email_dead_letter', { userId: current.userId,
            referralEmailId: current.id, attempts: current.attempts });
        }
      });
      if (delivered) sent += 1; else failed += 1;
    }
    const pending = db.data.referralEmails.filter((row) => ['pending', 'sending'].includes(row.status)).length;
    const dead = db.data.referralEmails.filter((row) => row.status === 'failed').length;
    return { ok: failed === 0 && dead === 0,
      status: dead ? 'dead_letter' : (failed ? 'partial_failure' : 'flushed'),
      sent, failed, pending, dead };
  }
  const trialRow = (userId) => db.data.trials.find((x) => x.userId === userId) || null;
  const trialView = (row) => {
    if (!row) return row;
    const ft = row.freeTrialCode?.version === 2 ? row.freeTrialCode : null;
    const lastUnavailable = ft?.unavailableDays?.length
      ? ft.unavailableDays[ft.unavailableDays.length - 1] : null;
    return {
      startedAt: row.startedAt, expiresAt: row.expiresAt,
      active: now() < row.expiresAt, days: TRIAL_DAYS, cardRequired: false,
      chat: false, fullBoard: false,
      freeTrialCode: {
        category: 'three_odds', name: '3 odds',
        state: ft?.state || (row.freeTrialCodeRevealedAt ? 'revealed'
          : 'awaiting_coded_day'),
        eligibleCodedBoardDate: ft?.eligibleCodedBoardDate || null,
        revealDeadlineDate: ft?.revealDeadlineDate || null,
        carryoverPending: Boolean(ft?.carryoverPending),
        carryoverUsed: Boolean(ft?.carryoverUsed),
        unavailableReason: ft?.state === 'awaiting_coded_day' && lastUnavailable
          ? 'That board day had no coded 3 odds slip, so the reveal was not used. The next coded day is the one reveal day.'
          : null,
        revealed: Boolean(row.freeTrialCodeRevealedAt),
        revealedAt: row.freeTrialCodeRevealedAt || null,
        boardDate: row.freeTrialCodeBoardDate || null,
      },
      note: 'One coded 3 odds day only, no card, no chat. Withheld, empty, or unknown days before that coded day do not use the reveal. If the coded day passes unrevealed, it does not carry to another coded day.',
    };
  };

  function referralRow(userId) {
    const user = (db.data.users || []).find((entry) => entry.id === userId);
    let row = db.data.referrals.find((x) => x.userId === userId);
    if (!row) {
      row = { userId, code: `REF-${randomBytes(5).toString('hex').toUpperCase()}`,
        claimedBy: [], pendingBy: [], claimLog: [], claimedCode: null,
        claimedReferrerId: null, claimedAt: null, claimExpiresAt: null,
        claimStatus: null, createdAt: now(),
        priorRewardedCount: user?.referralRewardedBeforeDeletion || 0,
        priorRewardedAt: user?.referralRewardedAtBeforeDeletion || [],
        claimUsedBeforeDeletion: Boolean(user?.referralClaimUsedBeforeDeletion) };
      db.data.referrals.push(row);
      db.save();
    }
    row.claimedBy = row.claimedBy || [];
    row.pendingBy = row.pendingBy || [];
    row.claimLog = row.claimLog || [];
    if (row.priorRewardedCount === undefined)
      row.priorRewardedCount = user?.referralRewardedBeforeDeletion || 0;
    if (row.priorRewardedAt === undefined)
      row.priorRewardedAt = user?.referralRewardedAtBeforeDeletion || [];
    if (row.claimUsedBeforeDeletion === undefined)
      row.claimUsedBeforeDeletion = Boolean(user?.referralClaimUsedBeforeDeletion);
    // Rows written by the old grant-on-claim path have a claimed
    // code and no status. Those days were already granted, so the
    // account must not claim a second reward under the paid rule.
    if (row.claimedCode && !row.claimStatus) row.claimStatus = 'rewarded';
    if (row.claimUsedBeforeDeletion && row.claimStatus !== 'pending')
      row.claimStatus = 'rewarded';
    return row;
  }

  const rewardedTodayCount = (owner) => (owner.claimLog || [])
    .filter((entry) => now() - entry.at < DAY).length
    + (owner.priorRewardedAt || []).filter((at) => now() - at < DAY).length;

  const referralKey = (referrerId, refereeId) => `referral:${referrerId}:${refereeId}`;
  const pendingReferralFor = (refereeId) => {
    for (const owner of db.data.referrals) {
      owner.pendingBy = owner.pendingBy || [];
      const pending = owner.pendingBy.find((entry) => entry.userId === refereeId);
      if (pending) return { owner, pending };
    }
    return null;
  };

  function paidPassEvidence(userId) {
    const rows = [];
    for (const checkout of db.data.checkouts || []) {
      if (checkout.userId !== userId
        || !['paid', 'partially_refunded', 'refunded', 'disputed'].includes(checkout.status)) continue;
      const entitlement = db.data.entitlements.find((e) => e.userId === userId
        && e.reference === checkout.reference);
      rows.push({ reference: checkout.reference, status: checkout.status,
        paidAt: checkout.paidAt || entitlement?.grantedAt || checkout.createdAt,
        tier: checkout.tier, days: checkout.days, store: 'local',
        amountMinor: checkout.amountMinor, refundedMinor: checkout.refundedMinor || 0 });
    }
    for (const entitlement of db.data.entitlements) {
      if (entitlement.userId !== userId
        || !['webhook', 'paystack_webhook_verified'].includes(entitlement.source)
        || rows.some((row) => row.reference === entitlement.reference)) continue;
      rows.push({ reference: entitlement.reference,
        status: entitlement.revoked ? 'refunded' : 'paid',
        paidAt: entitlement.grantedAt, tier: entitlement.tier, store: 'local' });
    }
    const external = externalPaidPassEvidence?.(userId);
    if (external) rows.push({ ...external, store: 'billing' });
    return rows.filter((row) => Number.isFinite(row.paidAt))
      .sort((a, b) => a.paidAt - b.paidAt)[0] || null;
  }

  function expirePendingReferrals() {
    const t = now();
    let changed = false;
    for (const owner of db.data.referrals) {
      owner.pendingBy = owner.pendingBy || [];
      const kept = [];
      for (const pending of owner.pendingBy) {
        const evidence = paidPassEvidence(pending.userId);
        const qualifying = evidence && ['paid', 'partially_refunded'].includes(evidence.status)
          && evidence.paidAt >= pending.claimedAt
          && evidence.paidAt <= pending.expiresAt;
        const reversedFirstPass = evidence && !['paid', 'partially_refunded'].includes(evidence.status)
          && evidence.paidAt >= pending.claimedAt
          && evidence.paidAt <= pending.expiresAt;
        if (!qualifying && (reversedFirstPass
          || (!pending.paidPassStartedAt && pending.expiresAt <= t))) {
          const pendingKey = pending.idempotencyKey
            || keyHash(referralKey(owner.userId, pending.userId));
          const friendClawback = pending.friendGrant
            ? revokeGrant(pending.userId, pending.friendGrant, pendingKey)
            : { ok: true, revoked: false };
          const referrerClawback = pending.referrerGrant
            ? revokeGrant(owner.userId, pending.referrerGrant, pendingKey)
            : { ok: true, revoked: false };
          if (!friendClawback.ok || !referrerClawback.ok) {
            kept.push(pending);
            continue;
          }
          if (evidence?.status === 'disputed') {
            owner.referralReversals = owner.referralReversals || [];
            if (!owner.referralReversals.some((row) => row.paidReference === evidence.reference
              && row.pending?.userId === pending.userId && !row.restoredAt)) {
              owner.referralReversals.push({ paidReference: evidence.reference,
                action: 'payment.disputed', pending: structuredClone(pending),
                at: now(), restoredAt: null });
            }
          }
          const referee = db.data.referrals.find((row) => row.userId === pending.userId);
          if (referee && referee.claimStatus === 'pending'
            && (referee.claimedReferrerId === owner.userId
              || !referee.claimedReferrerId)) {
            referee.claimStatus = evidence?.status === 'disputed' ? 'disputed' : 'expired';
            if (evidence?.status !== 'disputed') {
              referee.claimedCode = null;
              referee.claimedReferrerId = null;
              referee.claimedAt = null;
              referee.claimExpiresAt = null;
            }
          }
          audit('referral.expired', { userId: pending.userId, refereeId: pending.userId, referrerId: owner.userId,
            idempotencyKey: keyHash(pending.idempotencyKey
              || referralKey(owner.userId, pending.userId)) });
          changed = true;
        } else {
          kept.push(pending);
        }
      }
      owner.pendingBy = kept;
    }
    for (const row of db.data.referrals) {
      if (row.claimStatus === 'pending' && !pendingReferralFor(row.userId)) {
        row.claimStatus = 'expired';
        row.claimedCode = null;
        row.claimedReferrerId = null;
        row.claimedAt = null;
        row.claimExpiresAt = null;
        audit('referral.expired', { userId: row.userId, refereeId: row.userId,
          referrerId: null, reason: 'referrer_missing' });
        changed = true;
      }
    }
    if (changed) db.save();
    return changed;
  }

  function hasPaidPassHistory(userId) {
    return Boolean(paidPassEvidence(userId))
      || Boolean(hasExternalPaidPassHistory?.(userId));
  }

  // Settlement is the only referral grant path. A verified first
  // paid pass calls it with forcePaid. A later referral read calls
  // it without force, so a reward deferred by the daily cap lands
  // when the rolling window opens and paid history proves the pass.
  // Deferred paid rewards are first in first out by paid time, then
  // claim time. Reading a newer friend first settles the older
  // friend first when a daily slot is open.
  const pendingOrder = (a, b) =>
    ((a.paidPassStartedAt || Number.MAX_SAFE_INTEGER)
      - (b.paidPassStartedAt || Number.MAX_SAFE_INTEGER))
    || (a.claimedAt - b.claimedAt)
    || ((a.claimSeq || 0) - (b.claimSeq || 0))
    || String(a.userId).localeCompare(String(b.userId));
  function settleReferral(refereeId, { reference = null, source = null, forcePaid = false } = {}, seen = new Set()) {
    expirePendingReferrals();
    const found = pendingReferralFor(refereeId);
    if (!found) {
      const mine = db.data.referrals.find((row) => row.userId === refereeId);
      return { ok: true, status: mine?.claimStatus === 'rewarded' ? 'already_rewarded' : 'none',
        giveDays: 0, getDays: 0, cash: 0 };
    }
    const { owner, pending } = found;
    const refereeUser = (db.data.users || []).find((entry) => entry.id === refereeId);
    if (refereeUser?.referralClaimUsedBeforeDeletion) {
      return transact(() => {
        owner.pendingBy = owner.pendingBy.filter((entry) => entry.userId !== refereeId);
        const mine = referralRow(refereeId);
        mine.claimStatus = 'rewarded';
        audit('referral.reward_refused_prior_identity', {
          userId: refereeId, refereeId, referrerId: owner.userId,
          idempotencyKey: keyHash(pending.idempotencyKey || ''),
        });
        return { ok: false, status: 'already_rewarded', giveDays: 0, getDays: 0, cash: 0 };
      });
    }
    if (!pending.paidPassStartedAt) {
      const evidence = paidPassEvidence(refereeId);
      if (!evidence && !forcePaid) {
        return { ok: true, status: 'pending_first_paid_pass', giveDays: 0, getDays: 0, cash: 0,
          claimedAt: pending.claimedAt, expiresAt: pending.expiresAt };
      }
      if (evidence && (!['paid', 'partially_refunded'].includes(evidence.status)
        || evidence.paidAt < pending.claimedAt
        || evidence.paidAt > pending.expiresAt)) {
        expirePendingReferrals();
        return { ok: true, status: 'expired', giveDays: 0, getDays: 0, cash: 0,
          claimedAt: pending.claimedAt, expiresAt: pending.expiresAt };
      }
      if (evidence) {
        pending.paidPassStartedAt = evidence.paidAt;
        pending.paidReference = evidence.reference;
        if (evidence.status === 'partially_refunded') {
          pending.partialRefundMinor = evidence.refundedMinor || pending.partialRefundMinor || 0;
          pending.paidAmountMinor = evidence.amountMinor || pending.paidAmountMinor || null;
        }
      }
    }
    pending.paidPassStartedAt = pending.paidPassStartedAt || now();
    pending.paidReference = pending.paidReference || reference;
    owner.claimLog = owner.claimLog || [];

    for (const entry of owner.pendingBy) {
      if (entry.paidPassStartedAt) continue;
      const evidence = paidPassEvidence(entry.userId);
      if (evidence && ['paid', 'partially_refunded'].includes(evidence.status)
        && evidence.paidAt >= entry.claimedAt && evidence.paidAt <= entry.expiresAt) {
        entry.paidPassStartedAt = evidence.paidAt;
        entry.paidReference = evidence.reference;
        if (evidence.status === 'partially_refunded') {
          entry.partialRefundMinor = evidence.refundedMinor || entry.partialRefundMinor || 0;
          entry.paidAmountMinor = evidence.amountMinor || entry.paidAmountMinor || null;
        }
      }
    }
    const paidQueue = [...owner.pendingBy]
      .filter((entry) => entry.paidPassStartedAt)
      .sort(pendingOrder);
    const earlier = paidQueue.filter((entry) => entry.userId !== refereeId
      && pendingOrder(entry, pending) < 0 && !seen.has(entry.userId));
    if (earlier.length && rewardedTodayCount(owner) < REFERRAL_DAILY_CAP) {
      seen.add(refereeId);
      seen.add(earlier[0].userId);
      const olderResult = settleReferral(earlier[0].userId, {}, seen);
      if (pendingReferralFor(earlier[0].userId)
        && olderResult.status !== 'rewarded') {
        return { ok: olderResult.ok !== false, status: 'pending_fifo',
          giveDays: 0, getDays: 0, cash: 0,
          claimedAt: pending.claimedAt, expiresAt: pending.expiresAt,
          paidPassStartedAt: pending.paidPassStartedAt,
          blockedBy: earlier[0].userId, olderStatus: olderResult.status };
      }
      if (!pendingReferralFor(refereeId)) {
        return { ok: true, status: 'already_rewarded', giveDays: 0, getDays: 0, cash: 0 };
      }
      if (rewardedTodayCount(owner) >= REFERRAL_DAILY_CAP) {
        return transact(() => {
          pending.deferredAt = pending.deferredAt || now();
          return { ok: true, status: 'pending_daily_limit', giveDays: 0, getDays: 0, cash: 0,
            claimedAt: pending.claimedAt, expiresAt: pending.expiresAt,
            paidPassStartedAt: pending.paidPassStartedAt, queuePosition: paidQueue.indexOf(pending) + 1 };
        });
      }
      return settleReferral(refereeId, { reference, source, forcePaid }, seen);
    }
    if (rewardedTodayCount(owner) >= REFERRAL_DAILY_CAP) {
      return transact(() => {
        if (!pending.deferredAt || now() - pending.deferredAt >= DAY) {
          pending.deferredAt = now();
          audit('referral.reward_deferred_daily_limit', {
            userId: refereeId, refereeId, referrerId: owner.userId,
            idempotencyKey: keyHash(pending.idempotencyKey || ''),
          });
        }
        return { ok: true, status: 'pending_daily_limit', giveDays: 0, getDays: 0, cash: 0,
          claimedAt: pending.claimedAt, expiresAt: pending.expiresAt,
          paidPassStartedAt: pending.paidPassStartedAt };
      });
    }

    const key = pending.idempotencyKey || keyHash(referralKey(owner.userId, refereeId));
    // Grant intent is durable before any billing-store extension.
    // The reference is deterministic, so a crash after the billing
    // extension and before the local record retries into the same
    // contribution and dedupes instead of granting twice.
    if (!pending.grantIntent) {
      transact(() => {
        pending.idempotencyKey = key;
        pending.grantIntent = {
          friend: planGrant(refereeId, REFERRAL_DAYS, 'referral', key),
          referrer: planGrant(owner.userId, REFERRAL_DAYS, 'referral', key),
          recordedAt: now(),
        };
      });
    }
    const friendPlan = pending.grantIntent.friend;
    let referrerPlan = pending.grantIntent.referrer;
    if (referrerPlan.userId !== owner.userId) {
      referrerPlan = planGrant(owner.userId, REFERRAL_DAYS, 'referral', key);
      transact(() => { pending.grantIntent.referrer = referrerPlan; });
    }
    const finalise = (friend, referrer) => {
      owner.pendingBy = owner.pendingBy.filter((entry) => entry.userId !== refereeId);
      if (!owner.claimedBy.includes(refereeId)) owner.claimedBy.push(refereeId);
      const entry = { userId: refereeId, at: now(), claimSeq: pending.claimSeq || null,
        paidReference: pending.paidReference || reference,
        idempotencyKey: key, friendGrant: friend, referrerGrant: referrer,
        partialRevokedMs: Math.max(pending.friendPartialRevokedMs || 0,
          pending.referrerPartialRevokedMs || 0),
        friendPartialRevokedMs: pending.friendPartialRevokedMs || 0,
        referrerPartialRevokedMs: pending.referrerPartialRevokedMs || 0,
        partialRefundMinor: pending.partialRefundMinor || 0,
        paidAmountMinor: pending.paidAmountMinor || null };
      owner.claimLog.push(entry);
      const mine = referralRow(refereeId);
      mine.claimStatus = 'rewarded';
      mine.rewardedAt = now();
      mine.rewardedReferrerId = owner.userId;
      mine.rewardedPaidReference = pending.paidReference || reference;
      mine.rewardedIdempotencyKey = key;
      const netDays = pending.partialRefundMinor > 0 && pending.paidAmountMinor > 0
        ? REFERRAL_DAYS * (1 - pending.partialRefundMinor / pending.paidAmountMinor)
        : REFERRAL_DAYS;
      queueReferralEmails(owner, refereeId, key, netDays);
      audit('referral.rewarded', { userId: refereeId, refereeId, referrerId: owner.userId,
        giveDays: REFERRAL_DAYS, getDays: REFERRAL_DAYS, cash: 0,
        idempotencyKey: keyHash(key), paidReference: pending.paidReference || reference, source });
      return entry;
    };

    let friend = pending.friendGrant || null;
    let referrer = pending.referrerGrant || null;
    if (!friend && !referrer && friendPlan.store !== 'billing' && referrerPlan.store !== 'billing') {
      // Both grants, pending removal, reward ledger, claim state,
      // email queue and audit land in one atomic local commit.
      const result = transact(() => {
        const friendGrant = executeGrant(friendPlan);
        if (!friendGrant.ok) return { ok: false, status: 'pending_grant_failed', reason: friendGrant.reason };
        const referrerGrant = executeGrant(referrerPlan);
        if (!referrerGrant.ok) return { ok: false, status: 'pending_grant_failed', reason: referrerGrant.reason };
        pending.friendGrant = friendGrant;
        pending.referrerGrant = referrerGrant;
        finalise(friendGrant, referrerGrant);
        return { ok: true, status: 'rewarded', giveDays: REFERRAL_DAYS,
          getDays: REFERRAL_DAYS, cash: 0, friend: friendGrant,
          referrer: referrerGrant, idempotencyKey: key, userIds: [refereeId, owner.userId] };
      });
      if (result.ok && pending.partialRefundMinor > 0 && pending.paidAmountMinor > 0) {
        revokeReferralForPaidReference(pending.paidReference || reference,
          'payment.partially_refunded', { refundMinor: pending.partialRefundMinor,
            amountMinor: pending.paidAmountMinor,
            cumulativeRefundMinor: pending.partialRefundMinor,
            eventId: `pending-partial:${key}` });
      }
      return result;
    }
    if (!friend) {
      friend = friendPlan.store === 'billing'
        ? executeGrant(friendPlan)
        : transact(() => {
          const grant = executeGrant(friendPlan);
          if (grant.ok) pending.friendGrant = grant;
          return grant;
        });
      if (!friend.ok) return { ok: false, status: 'pending_grant_failed', reason: friend.reason };
      if (!pending.friendGrant) transact(() => { pending.friendGrant = friend; });
    }
    if (!referrer) {
      referrer = referrerPlan.store === 'billing'
        ? executeGrant(referrerPlan)
        : transact(() => {
          const grant = executeGrant(referrerPlan);
          if (grant.ok) pending.referrerGrant = grant;
          return grant;
        });
      if (!referrer.ok) return { ok: false, status: 'pending_grant_failed', reason: referrer.reason };
      if (!pending.referrerGrant) transact(() => { pending.referrerGrant = referrer; });
    }
    transact(() => finalise(friend, referrer));
    if (pending.partialRefundMinor > 0 && pending.paidAmountMinor > 0) {
      revokeReferralForPaidReference(pending.paidReference || reference,
        'payment.partially_refunded', { refundMinor: pending.partialRefundMinor,
          amountMinor: pending.paidAmountMinor,
          cumulativeRefundMinor: pending.partialRefundMinor,
          eventId: `pending-partial:${key}` });
    }
    return { ok: true, status: 'rewarded', giveDays: REFERRAL_DAYS,
      getDays: REFERRAL_DAYS, cash: 0, friend, referrer, idempotencyKey: key,
      userIds: [refereeId, owner.userId] };
  }

  function revokeGrantAmount(userId, grant, key, ms, eventKey) {
    const targetMs = Math.max(0, Math.min(REFERRAL_DAYS * DAY, Math.round(ms || 0)));
    if (!targetMs || grant?.store === 'deleted_referrer'
      || String(userId).startsWith('deleted-')) {
      return { ok: true, revoked: false, clawedBackMs: 0, deduped: true };
    }
    if (grant?.store === 'billing' && revokeExternalExtension) {
      return revokeExternalExtension({ userId, reference: grant.reference,
        ms: targetMs, eventKey });
    }
    const entitlement = db.data.entitlements.find((entry) => entry.userId === userId
      && ((entry.referralGrantKeys || []).some((stored) => grantKeyMatches(stored, key))
        || (grant?.reference && entry.reference === grant.reference
          && entry.source === 'referral')));
    if (!entitlement) return { ok: true, revoked: false, clawedBackMs: 0, deduped: true };
    entitlement.referralPartialRevokedByKey = entitlement.referralPartialRevokedByKey || {};
    const state = entitlement.referralPartialRevokedByKey[keyHash(key)]
      || { ms: 0, events: [] };
    if (eventKey && state.events.includes(eventKey)) {
      return { ok: true, revoked: false, clawedBackMs: 0, deduped: true,
        expiresAt: entitlement.expiresAt };
    }
    const delta = Math.max(0, Math.min(targetMs, REFERRAL_DAYS * DAY - state.ms));
    entitlement.expiresAt -= delta;
    state.ms += delta;
    if (eventKey) state.events.push(eventKey);
    entitlement.referralPartialRevokedByKey[keyHash(key)] = state;
    entitlement.referralRevokedKeys = entitlement.referralRevokedKeys || [];
    if (state.ms >= REFERRAL_DAYS * DAY
      && !entitlement.referralRevokedKeys.some((stored) => grantKeyMatches(stored, key))) {
      entitlement.referralRevokedKeys.push(keyHash(key));
    }
    const graceRestoreUntil = entitlement.referralGraceRestoreByKey?.[keyHash(key)]
      || entitlement.referralGraceRestoreByKey?.[key]
      || entitlement.referralGraceRestoreUntil || 0;
    if (delta > 0 && (entitlement.source === 'referral' || entitlement.revoked
      || (entitlement.expiresAt <= now() && !(graceRestoreUntil > now())))) {
      entitlement.noGrace = true;
    }
    return { ok: true, revoked: delta > 0, clawedBackMs: delta,
      deduped: delta === 0, expiresAt: entitlement.expiresAt };
  }
  function revokeGrant(userId, grant, key, eventKey = `full:${keyHash(key)}`) {
    return revokeGrantAmount(userId, grant, key, REFERRAL_DAYS * DAY, eventKey);
  }
  function restoreGrantAmount(userId, grant, key, ms, eventKey) {
    const targetMs = Math.max(0, Math.min(REFERRAL_DAYS * DAY, Math.round(ms || 0)));
    if (!targetMs || grant?.store === 'deleted_referrer'
      || String(userId).startsWith('deleted-')) {
      return { ok: true, restored: false, restoredMs: 0, deduped: true };
    }
    if (grant?.store === 'billing' && restoreExternalExtension) {
      return restoreExternalExtension({ userId, reference: grant.reference,
        ms: targetMs, eventKey, tier: grant.tier || null });
    }
    const entitlement = db.data.entitlements.find((entry) => entry.userId === userId
      && ((entry.referralGrantKeys || []).some((stored) => grantKeyMatches(stored, key))
        || (grant?.reference && entry.reference === grant.reference
          && entry.source === 'referral')));
    if (!entitlement) return { ok: false, restored: false, restoredMs: 0,
      reason: 'referral_grant_missing' };
    entitlement.referralPartialRevokedByKey = entitlement.referralPartialRevokedByKey || {};
    const state = entitlement.referralPartialRevokedByKey[keyHash(key)]
      || { ms: REFERRAL_DAYS * DAY, events: [] };
    state.restoreEvents = state.restoreEvents || [];
    if (eventKey && state.restoreEvents.includes(eventKey)) {
      return { ok: true, restored: false, restoredMs: 0, deduped: true,
        expiresAt: entitlement.expiresAt };
    }
    const delta = Math.max(0, Math.min(targetMs, state.ms));
    entitlement.expiresAt += delta;
    state.ms -= delta;
    if (eventKey) state.restoreEvents.push(eventKey);
    entitlement.referralPartialRevokedByKey[keyHash(key)] = state;
    if (state.ms < REFERRAL_DAYS * DAY) {
      entitlement.referralRevokedKeys = (entitlement.referralRevokedKeys || [])
        .filter((stored) => !grantKeyMatches(stored, key));
    }
    if (entitlement.expiresAt > now()) entitlement.noGrace = false;
    return { ok: true, restored: delta > 0, restoredMs: delta,
      deduped: delta === 0, expiresAt: entitlement.expiresAt };
  }

  function revokeReferralForPaidReference(reference, action = 'payment.refunded', detail = {}) {
    if (!reference) return { ok: true, status: 'none', giveDays: 0, getDays: 0, cash: 0 };
    const amountMinor = Number(detail.amountMinor) || null;
    const cumulativeRefundMinor = Number(detail.cumulativeRefundMinor ?? detail.refundMinor) || null;
    const partial = action === 'payment.partially_refunded'
      || (action === 'payment.refunded' && amountMinor > 0
        && cumulativeRefundMinor > 0 && cumulativeRefundMinor < amountMinor);
    const targetMs = partial && amountMinor > 0 && cumulativeRefundMinor > 0
      ? Math.round(REFERRAL_DAYS * DAY * Math.min(1, cumulativeRefundMinor / amountMinor))
      : REFERRAL_DAYS * DAY;
    const eventKey = detail.eventId ? `provider:${detail.eventId}`
      : `provider:${action}:${reference}:${cumulativeRefundMinor || 0}`;
    for (const owner of db.data.referrals) {
      const pending = (owner.pendingBy || []).find((entry) => entry.paidReference === reference);
      if (pending) {
        const pendingKey = pending.idempotencyKey
          || keyHash(referralKey(owner.userId, pending.userId));
        if (partial) {
          const friend = pending.friendGrant
            ? revokeGrantAmount(pending.userId, pending.friendGrant, pendingKey,
              targetMs - (pending.friendPartialRevokedMs || 0), eventKey)
            : { ok: true, revoked: false, clawedBackMs: 0 };
          const referrer = pending.referrerGrant
            ? revokeGrantAmount(owner.userId, pending.referrerGrant, pendingKey,
              targetMs - (pending.referrerPartialRevokedMs || 0), eventKey)
            : { ok: true, revoked: false, clawedBackMs: 0 };
          if (!friend.ok || !referrer.ok) {
            return { ok: false, status: 'pending_clawback_failed',
              giveDays: 0, getDays: 0, cash: 0, friend, referrer };
          }
          return transact(() => {
            if (pending.friendGrant) {
              pending.friendPartialRevokedMs = Math.max(
                pending.friendPartialRevokedMs || 0, targetMs);
            }
            if (pending.referrerGrant) {
              pending.referrerPartialRevokedMs = Math.max(
                pending.referrerPartialRevokedMs || 0, targetMs);
            }
            pending.partialRevokedMs = Math.max(
              pending.friendPartialRevokedMs || 0,
              pending.referrerPartialRevokedMs || 0);
            pending.partialRefundMinor = cumulativeRefundMinor;
            pending.paidAmountMinor = amountMinor;
            audit('referral.reward_partially_revoked', {
              userId: pending.userId, refereeId: pending.userId,
              referrerId: owner.userId, paidReference: reference, action,
              clawedBackMs: targetMs,
            });
            return { ok: true, status: 'partially_revoked',
              giveDays: -targetMs / DAY, getDays: -targetMs / DAY, cash: 0,
              clawedBackMs: targetMs, friend, referrer };
          });
        }
        const friend = pending.friendGrant
          ? revokeGrant(pending.userId, pending.friendGrant, pendingKey, eventKey)
          : { ok: true, revoked: false };
        const referrer = pending.referrerGrant
          ? revokeGrant(owner.userId, pending.referrerGrant, pendingKey, eventKey)
          : { ok: true, revoked: false };
        if (!friend.ok || !referrer.ok) {
          return { ok: false, status: 'pending_clawback_failed',
            giveDays: 0, getDays: 0, cash: 0, friend, referrer };
        }
        return transact(() => {
          owner.pendingBy = owner.pendingBy.filter((entry) => entry !== pending);
          if (action === 'payment.disputed') {
            owner.referralReversals = owner.referralReversals || [];
            if (!owner.referralReversals.some((row) => row.paidReference === reference
              && row.pending?.userId === pending.userId && !row.restoredAt)) {
              owner.referralReversals.push({ paidReference: reference, action,
                pending: structuredClone(pending), at: now(), restoredAt: null });
            }
          }
          const mine = referralRow(pending.userId);
          mine.claimStatus = action === 'payment.disputed' ? 'disputed' : 'expired';
          if (action !== 'payment.disputed') {
            mine.claimedCode = null;
            mine.claimedReferrerId = null;
            mine.claimedAt = null;
            mine.claimExpiresAt = null;
          }
          audit('referral.reward_cancelled_paid_pass_reversed', {
            userId: pending.userId, refereeId: pending.userId,
            referrerId: owner.userId, paidReference: reference, action,
          });
          return { ok: true, status: 'cancelled_before_reward', giveDays: 0, getDays: 0, cash: 0,
            friend, referrer };
        });
      }
      const reversal = (owner.referralReversals || []).find((row) =>
        row.paidReference === reference && !row.restoredAt);
      if (reversal && action !== 'payment.disputed') {
        return transact(() => {
          reversal.pending.partialRefundMinor = cumulativeRefundMinor;
          reversal.pending.paidAmountMinor = amountMinor;
          if (!partial) {
            reversal.restoredAt = now();
            reversal.cancelledByRefundAt = now();
            const mine = referralRow(reversal.pending.userId);
            mine.claimStatus = 'expired';
            mine.claimedCode = null;
            mine.claimedReferrerId = null;
            mine.claimedAt = null;
            mine.claimExpiresAt = null;
          }
          audit(partial ? 'referral.reward_partially_revoked' : 'referral.reward_revoked', {
            userId: reversal.pending.userId, refereeId: reversal.pending.userId,
            referrerId: owner.userId, paidReference: reference, action,
            clawedBackMs: targetMs,
          });
          return { ok: true, status: partial ? 'partially_revoked' : 'revoked',
            giveDays: -targetMs / DAY, getDays: -targetMs / DAY, cash: 0,
            clawedBackMs: targetMs };
        });
      }
      const entry = (owner.claimLog || []).find((row) => row.paidReference === reference);
      if (!entry) continue;
      if (entry.revokedAt && partial && entry.revokedAction === 'payment.disputed') {
        return transact(() => {
          entry.partialRefundMinor = cumulativeRefundMinor;
          entry.paidAmountMinor = amountMinor;
          entry.refundRevokedMs = targetMs;
          entry.disputeRevokedMs = Math.max(0, REFERRAL_DAYS * DAY - targetMs);
          audit('referral.reward_partially_revoked', {
            userId: entry.userId, refereeId: entry.userId, referrerId: owner.userId,
            paidReference: reference, action, clawedBackMs: targetMs,
          });
          return { ok: true, status: 'partially_revoked',
            giveDays: -targetMs / DAY, getDays: -targetMs / DAY, cash: 0,
            clawedBackMs: targetMs };
        });
      }
      if (entry.revokedAt && !partial && action !== 'payment.disputed') {
        return { ok: true, status: 'already_revoked', giveDays: 0, getDays: 0, cash: 0 };
      }
      const alreadyMs = entry.partialRevokedMs || (entry.revokedAt ? REFERRAL_DAYS * DAY : 0);
      const friendAlreadyMs = entry.friendPartialRevokedMs ?? alreadyMs;
      const referrerAlreadyMs = entry.referrerPartialRevokedMs ?? alreadyMs;
      const friendDeltaMs = Math.max(0, targetMs - friendAlreadyMs);
      const referrerDeltaMs = Math.max(0, targetMs - referrerAlreadyMs);
      const deltaMs = Math.max(friendDeltaMs, referrerDeltaMs);
      if (deltaMs === 0) {
        return { ok: true, status: partial ? 'already_partially_revoked' : 'already_revoked',
          giveDays: 0, getDays: 0, cash: 0, clawedBackMs: alreadyMs };
      }
      const key = entry.idempotencyKey || keyHash(referralKey(owner.userId, entry.userId));
      const friend = revokeGrantAmount(entry.userId, entry.friendGrant, key, friendDeltaMs, eventKey);
      const referrer = revokeGrantAmount(owner.userId, entry.referrerGrant, key, referrerDeltaMs, eventKey);
      if (!friend.ok || !referrer.ok) {
        return { ok: false, status: 'clawback_failed', giveDays: 0, getDays: 0,
          cash: 0, friend, referrer };
      }
      return transact(() => {
        entry.friendPartialRevokedMs = friendAlreadyMs + friendDeltaMs;
        entry.referrerPartialRevokedMs = referrerAlreadyMs + referrerDeltaMs;
        entry.partialRevokedMs = Math.max(entry.friendPartialRevokedMs,
          entry.referrerPartialRevokedMs);
        entry.partialRefundMinor = cumulativeRefundMinor || entry.partialRefundMinor || 0;
        entry.paidAmountMinor = amountMinor || entry.paidAmountMinor || null;
        if (action === 'payment.disputed') {
          entry.disputeRevokedMs = deltaMs;
          entry.restoredAt = null;
        }
        if (!partial || entry.partialRevokedMs >= REFERRAL_DAYS * DAY) {
          entry.revokedAt = now();
          entry.revokedAction = action;
        }
        audit(partial ? 'referral.reward_partially_revoked' : 'referral.reward_revoked', {
          userId: entry.userId, refereeId: entry.userId, referrerId: owner.userId,
          paidReference: reference, action, idempotencyKey: keyHash(key),
          giveDays: -deltaMs / DAY, getDays: -deltaMs / DAY, cash: 0,
          clawedBackMs: entry.partialRevokedMs,
        });
        return { ok: true, status: partial ? 'partially_revoked' : 'revoked',
          giveDays: -deltaMs / DAY, getDays: -deltaMs / DAY, cash: 0,
          clawedBackMs: entry.partialRevokedMs, friend, referrer };
      });
    }
    return { ok: true, status: 'none', giveDays: 0, getDays: 0, cash: 0 };
  }

  function restoreReferralForPaidReference(reference, detail = {}) {
    if (!reference) return { ok: true, status: 'none', giveDays: 0, getDays: 0, cash: 0 };
    const eventKey = detail.eventId ? `provider:${detail.eventId}` : `dispute-won:${reference}`;
    for (const owner of db.data.referrals) {
      const reversal = (owner.referralReversals || []).find((row) =>
        row.paidReference === reference && row.action === 'payment.disputed' && !row.restoredAt);
      if (reversal) {
        const pending = structuredClone(reversal.pending);
        const key = pending.idempotencyKey
          || keyHash(referralKey(owner.userId, pending.userId));
        const refundTargetMs = pending.partialRefundMinor > 0 && pending.paidAmountMinor > 0
          ? Math.round(REFERRAL_DAYS * DAY
            * Math.min(1, pending.partialRefundMinor / pending.paidAmountMinor)) : 0;
        const restoreMs = pending.friendGrant || pending.referrerGrant
          ? Math.max(0, REFERRAL_DAYS * DAY
            - Math.max(pending.partialRevokedMs || 0, refundTargetMs)) : 0;
        const friend = pending.friendGrant
          ? restoreGrantAmount(pending.userId, pending.friendGrant, key, restoreMs, eventKey)
          : { ok: true, restored: false, restoredMs: 0 };
        const referrer = pending.referrerGrant
          ? restoreGrantAmount(owner.userId, pending.referrerGrant, key, restoreMs, eventKey)
          : { ok: true, restored: false, restoredMs: 0 };
        if (!friend.ok || !referrer.ok) {
          return { ok: false, status: 'restore_failed', giveDays: 0, getDays: 0,
            cash: 0, friend, referrer };
        }
        transact(() => {
          reversal.restoredAt = now();
          if (pending.friendGrant) {
            pending.friendPartialRevokedMs = Math.max(
              pending.friendPartialRevokedMs || 0, refundTargetMs);
          }
          if (pending.referrerGrant) {
            pending.referrerPartialRevokedMs = Math.max(
              pending.referrerPartialRevokedMs || 0, refundTargetMs);
          }
          if (!owner.pendingBy.some((entry) => entry.userId === pending.userId)) {
            owner.pendingBy.push(pending);
          }
          const mine = referralRow(pending.userId);
          mine.claimStatus = 'pending';
          audit('referral.dispute_won_pending_restored', {
            userId: pending.userId, refereeId: pending.userId,
            referrerId: owner.userId, paidReference: reference,
          });
        });
        if (detail.checkoutStatus === 'pending') {
          return { ok: true, status: 'restored', giveDays: 0, getDays: 0,
            cash: 0, friend, referrer, pendingRestored: true };
        }
        const settled = settleReferral(pending.userId,
          { reference, source: 'payment.dispute_won', forcePaid: true });
        return { ok: settled.ok, status: settled.status === 'rewarded' ? 'restored' : settled.status,
          giveDays: REFERRAL_DAYS, getDays: REFERRAL_DAYS, cash: 0,
          friend, referrer, settlement: settled };
      }
      const entry = (owner.claimLog || []).find((row) => row.paidReference === reference);
      if (!entry) continue;
      if (entry.revokedAction !== 'payment.disputed' || entry.restoredAt) {
        return { ok: true, status: entry.restoredAt ? 'already_restored' : 'none',
          giveDays: 0, getDays: 0, cash: 0 };
      }
      const restoreMs = Number.isFinite(entry.disputeRevokedMs)
        ? entry.disputeRevokedMs
        : Math.max(0, REFERRAL_DAYS * DAY - (entry.partialRevokedMs || 0));
      const key = entry.idempotencyKey || keyHash(referralKey(owner.userId, entry.userId));
      const friend = restoreGrantAmount(entry.userId, entry.friendGrant, key, restoreMs, eventKey);
      const referrer = restoreGrantAmount(owner.userId, entry.referrerGrant, key, restoreMs, eventKey);
      if (!friend.ok || !referrer.ok) {
        return { ok: false, status: 'restore_failed', giveDays: 0, getDays: 0,
          cash: 0, friend, referrer };
      }
      return transact(() => {
        entry.friendPartialRevokedMs = Math.max(0,
          (entry.friendPartialRevokedMs ?? entry.partialRevokedMs ?? 0) - restoreMs);
        entry.referrerPartialRevokedMs = Math.max(0,
          (entry.referrerPartialRevokedMs ?? entry.partialRevokedMs ?? 0) - restoreMs);
        entry.partialRevokedMs = Math.max(entry.friendPartialRevokedMs,
          entry.referrerPartialRevokedMs);
        entry.disputeRevokedMs = 0;
        entry.revokedAt = null;
        entry.revokedAction = null;
        entry.restoredAt = now();
        audit('referral.dispute_won_restored', {
          userId: entry.userId, refereeId: entry.userId, referrerId: owner.userId,
          paidReference: reference, idempotencyKey: keyHash(key),
          giveDays: restoreMs / DAY, getDays: restoreMs / DAY, cash: 0,
        });
        return { ok: true, status: 'restored', giveDays: restoreMs / DAY,
          getDays: restoreMs / DAY, cash: 0, restoredMs: restoreMs, friend, referrer };
      });
    }
    return { ok: true, status: 'none', giveDays: 0, getDays: 0, cash: 0 };
  }

  function settleOwnedPendingReferrals(referrerId) {
    const owner = referralRow(referrerId);
    for (const pending of [...owner.pendingBy].sort(pendingOrder)) {
      settleReferral(pending.userId);
    }
  }

  function settleAllPendingReferrals() {
    const pending = db.data.referrals
      .flatMap((owner) => (owner.pendingBy || []).map((entry) => entry))
      .sort(pendingOrder);
    const refereeIds = [...new Set(pending.map((entry) => entry.userId))];
    return refereeIds.map((refereeId) => settleReferral(refereeId));
  }

  // Founding: first 50 paid users. Assignment is idempotent and the
  // price lock is a snapshot of the decided prices at assignment, so
  // a later price rise cannot move a founding member.
  function currentPaidPass(userId) {
    const local = db.data.entitlements.find((e) => e.userId === userId && !e.revoked
      && ['webhook', 'paystack_webhook_verified'].includes(e.source)
      && (now() < e.expiresAt
        || (!e.noGrace && now() < e.expiresAt + 7 * DAY)));
    const external = externalEntitlementFor?.(userId);
    return Boolean(local
      || (external && ['webhook', 'poller', 'paystack_webhook_verified'].includes(external.source)));
  }

  function assignFounding(userId) {
    const existing = db.data.founding.find((x) => x.userId === userId);
    if (existing) return existing;
    if (!currentPaidPass(userId)) return null;
    const user = (db.data.users || []).find((entry) => entry.id === userId);
    const priorSeq = user?.foundingSeqBeforeDeletion || null;
    if (priorSeq) {
      let row = db.data.founding.find((x) => x.seq === priorSeq);
      if (!row) {
        row = { userId, seq: priorSeq, badge: 'Founding member',
          priceLock: structuredClone(prices), lockedAt: now() };
        db.data.founding.push(row);
      } else {
        row.userId = userId;
        row.priceLock = row.priceLock || structuredClone(prices);
      }
      audit('founding.restored_after_rejoin', { userId, seq: row.seq });
      db.save();
      return row;
    }
    if (db.data.founding.length >= FOUNDING_CAP) return null;
    const row = { userId, seq: db.data.founding.length + 1, badge: 'Founding member',
      priceLock: structuredClone(prices), lockedAt: now() };
    db.data.founding.push(row);
    audit('founding.assigned', { userId, seq: row.seq });
    db.save();
    return row;
  }

  function foundingFor(userId) {
    const row = assignFounding(userId);
    if (!row) {
      return { founding: false, cap: FOUNDING_CAP, taken: db.data.founding.length,
        note: 'Founding badge and locked prices go to the first 50 paid members.' };
    }
    if (!currentPaidPass(userId)) {
      return { founding: false, seq: row.seq, cap: FOUNDING_CAP,
        taken: db.data.founding.length,
        note: 'Founding badge and price lock apply while the paid membership stays current.' };
    }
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
    + `Proven wording: ${PROVEN_WORDING}.`;

  // B8 Free Trial: one coded opportunity total. Withheld, empty,
  // unknown, and identity-unbound days before the first coded day
  // do not consume the reveal. The next coded day is the sole
  // reveal day and expires at the end of that Lagos board date if
  // unrevealed. A coded first day missed gets no second coded day.
  // Same-date replacement generation is the same coded day. The
  // registry and claim journal store hashes only, never the code.
  const lagosDateOf = (ms) => new Date(ms + 3600e3).toISOString().slice(0, 10);
  // Lane774: shape plus Date.parse is not a calendar check, because
  // Date.parse rolls overflow days forward instead of refusing, so
  // 2026-02-30 parsed as 2 March and entered the registry as a day
  // that does not exist. Round-trip: the parsed instant formatted
  // back to an ISO date must equal the input string exactly. Every
  // lexical date compare below then runs over valid dates only,
  // and a pre-existing invalid registry row is ignored by the
  // latest and first-coded compares instead of poisoning them.
  const validDate = (d) => {
    if (typeof d !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(d)) {
      return false;
    }
    const ms = Date.parse(`${d}T00:00:00Z`);
    return !Number.isNaN(ms)
      && new Date(ms).toISOString().slice(0, 10) === d;
  };
  const addDays = (d, n) => new Date(Date.parse(`${d}T00:00:00Z`) + n * DAY)
    .toISOString().slice(0, 10);
  const b8Hash = (kind, value) => createHash('sha256')
    .update(`free-trial-b8:${kind}:${value}`).digest('hex');
  // Lane759: a present non-array B8 collection is corruption, never
  // a silent reset. Resetting the registry would lose history and
  // resetting the claims journal could allow a second reveal, so
  // every B8 path refuses by name and leaves the value untouched.
  // A missing key is a fresh store and still initialises. The
  // production database adapter must enforce the same rule; that
  // adapter proof remains owed.
  const B8_COLLECTIONS = ['trials', 'codedDayRegistry', 'freeTrialClaims',
    'freeTrialClaimIntents', 'audit'];
  const b8Corrupt = (key) => {
    const e = new Error(`b8_store_corrupt: ${key} is not an array`);
    e.code = 'b8_store_corrupt';
    return e;
  };
  const isB8Corrupt = (e) => e?.code === 'b8_store_corrupt'
    || e?.code === 'local_db_corrupt';
  const assertB8Collections = (data) => {
    for (const key of B8_COLLECTIONS) {
      if (key in data && !Array.isArray(data[key])) throw b8Corrupt(key);
    }
  };
  const ensureB8 = (data) => {
    assertB8Collections(data);
    for (const key of B8_COLLECTIONS) {
      if (!Array.isArray(data[key])) data[key] = [];
    }
  };
  const appendAudit = (data, action, detail) => {
    data.audit.push({ id: data.audit.length + 1, action, detail,
      at: new Date(now()).toISOString() });
  };
  const runTransact = (mutator) => {
    if (typeof db.transact === 'function') return db.transact(mutator);
    const snapshot = structuredClone(db.data);
    try {
      const result = mutator(db.data);
      if (result?.commit === false) {
        for (const key of Object.keys(db.data)) delete db.data[key];
        Object.assign(db.data, snapshot);
      } else if (typeof db.save === 'function') db.save();
      return result;
    } catch (e) {
      for (const key of Object.keys(db.data)) delete db.data[key];
      Object.assign(db.data, snapshot);
      throw e;
    }
  };
  const legIdentityHash = (slip) => {
    if (!Array.isArray(slip?.legs) || !slip.legs.length) return null;
    const tuples = [];
    for (const leg of slip.legs) {
      const event = leg?.eventId ?? leg?.event_id ?? leg?.fixtureId;
      const market = leg?.market ?? leg?.market_name;
      const hasSpecifier = leg && ('specifier' in leg);
      const outcome = leg?.outcome ?? leg?.selection;
      if (!event || !market || !hasSpecifier || !outcome) return null;
      tuples.push([String(event), String(market),
        String(leg.specifier ?? ''), String(outcome)]);
    }
    tuples.sort((a, b) => JSON.stringify(a).localeCompare(JSON.stringify(b)));
    return b8Hash('legs', JSON.stringify(tuples));
  };
  const boardSlip = (board) => board?.freeTrialSlip
    || (Array.isArray(board?.slips) ? board.slips : [])
      .find((x) => x?.category === 'three_odds') || null;
  // A bound identity is only trusted when it agrees exactly with
  // the slip being revealed: category, board date, every stated
  // generation, code hash recomputed from the slip code, leg count
  // from the slip legs or their stripped count, combined odds
  // within a named tolerance, and leg identity hash whenever the
  // slip still carries its legs. Any disagreement is a mismatch,
  // never identity-unbound: the claim refuses by name, reveals and
  // journals nothing, consumes nothing, and leaves state unchanged.
  // The journal leg hash is never copied from the bound identity
  // alone. It is recomputed from slip legs when present, carried
  // from a corroborating registry row when the served slip strips
  // legs to a count, and null with a named limit when neither
  // source proves it. recordObservation resolves that proof
  // against the registry before any intent or journal row exists.
  const ODDS_TOLERANCE = 1e-9;
  const oddsAgree = (a, b) => (a == null && b == null)
    || (Number.isFinite(a) && Number.isFinite(b)
      && Math.abs(a - b) <= ODDS_TOLERANCE);
  const claimIdentity = (board, slip) => {
    const bound = board?.freeTrialClaim;
    if (bound) {
      const slipLegCount = Array.isArray(slip?.legs) ? slip.legs.length
        : (Number.isInteger(slip?.legs) ? slip.legs : null);
      const statedGenerations = [board?.generationId, board?.generation_id,
        slip?.generationId, slip?.generation_id]
        .filter((g) => g != null && g !== '');
      const recomputedLegHash = Array.isArray(slip?.legs)
        ? legIdentityHash(slip) : null;
      const ok = bound.category === 'three_odds'
        && slip?.category === 'three_odds'
        && bound.boardDate === board.date
        && typeof bound.generationId === 'string' && bound.generationId
        && statedGenerations.every((g) => String(g) === bound.generationId)
        && /^[0-9a-f]{64}$/.test(bound.legIdentityHash || '')
        && bound.codeHash === b8Hash('code', String(slip?.code ?? ''))
        && Number.isInteger(bound.legCount) && bound.legCount > 0
        && bound.legCount === slipLegCount
        && oddsAgree(bound.combinedOdds ?? null,
          slip?.combinedOdds ?? slip?.combined_odds ?? null)
        && (!Array.isArray(slip?.legs)
          || recomputedLegHash === bound.legIdentityHash);
      return ok ? { category: 'three_odds', boardDate: bound.boardDate,
        generationId: bound.generationId,
        legIdentityHash: recomputedLegHash,
        boundLegIdentityHash: bound.legIdentityHash,
        legIdentityHashLimit: recomputedLegHash
          ? null : 'leg_hash_unproven_stripped_slip',
        codeHash: bound.codeHash,
        legCount: bound.legCount,
        combinedOdds: bound.combinedOdds ?? null } : 'mismatch';
    }
    const generationId = board?.generationId || board?.generation_id
      || slip?.generationId || slip?.generation_id || null;
    const legsHash = legIdentityHash(slip);
    if (!generationId || !slip?.code || !legsHash) return null;
    return { category: 'three_odds', boardDate: board.date,
      generationId: String(generationId), legIdentityHash: legsHash,
      boundLegIdentityHash: legsHash, legIdentityHashLimit: null,
      codeHash: b8Hash('code', String(slip.code)),
      legCount: slip.legs.length,
      combinedOdds: slip.combinedOdds ?? slip.combined_odds ?? null };
  };
  const observeBoard = (board) => {
    const boardDate = validDate(board?.date) ? board.date : null;
    // Lane759: a truthy non-array slips value is a malformed board,
    // named and fail closed for the trial. It records nothing, so
    // a corrupt shape can never prove an unavailable day. The paid
    // tier view guards the same shape and stays readable.
    if (board && board.slips != null && !Array.isArray(board.slips)) {
      return { boardDate, status: 'malformed', reason: 'board_malformed',
        identity: null };
    }
    if (!boardDate || !board || board.status === 'unknown'
      || board.status === 'empty') {
      return { boardDate, status: 'unknown', reason: 'board_unavailable',
        identity: null };
    }
    if (board.status === 'withheld') {
      return { boardDate, status: 'withheld', reason: 'board_withheld',
        identity: null };
    }
    if (board.status !== 'published') {
      return { boardDate, status: 'unknown', reason: 'board_unavailable',
        identity: null };
    }
    const slip = boardSlip(board);
    if (!slip || !slip.code) {
      return { boardDate, status: 'empty', reason: 'three_odds_empty',
        identity: null };
    }
    if (slip.category !== 'three_odds') {
      return { boardDate, status: 'identity_mismatch',
        reason: 'board_identity_mismatch', identity: null };
    }
    const identity = claimIdentity(board, slip);
    if (identity === 'mismatch') {
      return { boardDate, status: 'identity_mismatch',
        reason: 'board_identity_mismatch', identity: null };
    }
    if (!identity) {
      return { boardDate, status: 'identity_unbound',
        reason: 'board_identity_unbound', identity: null };
    }
    return { boardDate, status: 'coded', reason: null, identity };
  };
  // Records one registry row per board date and generation, hashes
  // only. Returns true on identity mismatch: same generation bound
  // to different leg or code hashes. A replacement generation on
  // the same date is a new row on the same coded day, not mismatch.
  const recordObservation = (data, obs) => {
    if (!obs.boardDate) return false;
    // A mismatched board records nothing: recording it as an
    // unavailable day could cure a coded day that was in truth
    // missed, and the journal must never prove the wrong slip.
    if (obs.status === 'identity_mismatch'
      || obs.status === 'malformed') return true;
    if (obs.status === 'coded') {
      const same = data.codedDayRegistry.find((r) => r.status === 'coded'
        && r.boardDate === obs.boardDate
        && r.generationId === obs.identity.generationId);
      // Resolve the proven leg hash before any registry, intent,
      // or journal row is written. Recomputed from slip legs wins
      // as proof; a corroborating registry row proves a stripped
      // slip; the bound value alone proves nothing and is dropped
      // here so it can never be stored. Any pair that disagrees,
      // bound against registry or recomputed against registry, is
      // a mismatch. A registry row without a leg hash journals
      // null with the named limit, never the bound value.
      const boundLegHash = obs.identity.boundLegIdentityHash ?? null;
      const recomputedLegHash = obs.identity.legIdentityHash ?? null;
      const registryLegHash = same?.legIdentityHash ?? null;
      if (same && (same.category !== obs.identity.category
        || same.codeHash !== obs.identity.codeHash
        || same.legCount !== obs.identity.legCount
        || !oddsAgree(same.combinedOdds ?? null,
          obs.identity.combinedOdds ?? null)
        || (boundLegHash && registryLegHash
          && boundLegHash !== registryLegHash)
        || (recomputedLegHash && registryLegHash
          && recomputedLegHash !== registryLegHash))) {
        return true;
      }
      const provenLegHash = recomputedLegHash ?? registryLegHash ?? null;
      obs.identity = { ...obs.identity,
        legIdentityHash: provenLegHash,
        legIdentityHashLimit: provenLegHash ? null
          : same ? 'registry_leg_hash_absent'
            : 'leg_hash_unproven_stripped_slip' };
      delete obs.identity.boundLegIdentityHash;
      if (same) {
        // Backfill only from recomputed proof, never bound alone.
        if (!same.legIdentityHash && provenLegHash) {
          same.legIdentityHash = provenLegHash;
        }
        return false;
      }
      data.codedDayRegistry.push({ ...obs.identity, status: 'coded',
        publishedAt: now() });
      return false;
    }
    const exists = data.codedDayRegistry.some((r) => r.boardDate === obs.boardDate
      && r.status === obs.status);
    if (!exists) {
      data.codedDayRegistry.push({ boardDate: obs.boardDate, status: obs.status,
        reason: obs.reason, generationId: null, category: 'three_odds',
        publishedAt: now() });
    }
    return false;
  };
  // Publication seam, lane752. The board publication step calls
  // this after generation and before serving, once per board date
  // and generation, in date order. The serving entry calls it
  // before any trial reveal. Recording is idempotent on exact
  // republication, a same-date replacement generation is the same
  // coded day with its own row, and withheld, empty, unknown, and
  // identity-unbound days record truthfully and consume nothing.
  // A date earlier than the latest recorded registry date refuses
  // by name and records nothing, exact republication aside, so a
  // late empty record can never cure a skipped day that may in
  // truth have been the coded day that was missed. Record failure
  // fails closed by name; the caller keeps the board readable
  // without the trial code. Downside: a registry outage delays
  // the reveal until recording succeeds, and a day missed before
  // any later day is recorded can still arrive late in order,
  // because order is the only proof this seam holds. The producer
  // publication step remains the real fix for missed days.
  // Lane759 date guard: a board dated after Lagos today refuses
  // board_publication_future_date and records nothing, with no
  // complete-history exception, because one early or misdated
  // publish would poison the latest registry date and wedge every
  // later reveal behind the order rule with no correction path.
  // Downside stated plainly: a producer that generates tomorrow
  // board tonight must publish on the board date, retrying after
  // Lagos midnight. That retry is idempotent and cheap; the wedge
  // it prevents is permanent.
  // One order rule for every recording path, publication, claim,
  // and trial start alike: a date earlier than the latest
  // recorded registry date is out of order unless that exact day
  // and generation, or that exact unavailable status, is already
  // recorded. Exact republication stays idempotent.
  const publicationOutOfOrder = (data, obs) => {
    if (!obs.boardDate) return false;
    const rows = data.codedDayRegistry;
    const latest = rows.reduce((m, r) => (validDate(r.boardDate)
      && r.boardDate > m ? r.boardDate : m), '');
    if (obs.boardDate >= latest) return false;
    const exact = obs.status === 'coded'
      ? rows.some((r) => r.status === 'coded'
        && r.boardDate === obs.boardDate
        && r.generationId === obs.identity.generationId)
      : rows.some((r) => r.boardDate === obs.boardDate
        && r.status === obs.status);
    return !exact;
  };
  // Exact republication already recorded is append-only truth, so
  // repeat views take a read-only fast path: no transaction lock,
  // no whole-store save on every view. Race argument: concurrent
  // exact views both read the same recorded row and both return ok
  // recorded false; nothing writes, so nothing can double-record.
  // A changed identity for the same generation is not exact and
  // falls through to the transaction, which refuses mismatch. A
  // registry row still missing its proven leg hash is not exact
  // either, because the transaction backfill is real work.
  const exactRepublication = (data, obs) => {
    const rows = data.codedDayRegistry || [];
    if (obs.status === 'coded') {
      const same = rows.find((r) => r.status === 'coded'
        && r.boardDate === obs.boardDate
        && r.generationId === obs.identity.generationId);
      if (!same) return false;
      const boundLegHash = obs.identity.boundLegIdentityHash ?? null;
      const recomputedLegHash = obs.identity.legIdentityHash ?? null;
      const registryLegHash = same.legIdentityHash ?? null;
      return same.category === obs.identity.category
        && same.codeHash === obs.identity.codeHash
        && same.legCount === obs.identity.legCount
        && oddsAgree(same.combinedOdds ?? null,
          obs.identity.combinedOdds ?? null)
        && !(boundLegHash && registryLegHash
          && boundLegHash !== registryLegHash)
        && !(recomputedLegHash && registryLegHash
          && recomputedLegHash !== registryLegHash)
        && !(!registryLegHash && recomputedLegHash);
    }
    if (obs.status === 'identity_mismatch' || obs.status === 'malformed') {
      return false;
    }
    return rows.some((r) => r.boardDate === obs.boardDate
      && r.status === obs.status);
  };
  // Lane841: one publish observation path. The serving entry
  // observes the loaded board; the producer identity entry below
  // validates an identity-only payload against that same loaded
  // board and hands the agreed observation here. Order, future
  // date, exact republication, unavailable recording, corrupt
  // store, and record failure rules stay one rule, never a copy.
  const publishObservation = (obs) => {
    if (obs.status === 'malformed') {
      return { ok: false, recorded: false, status: obs.status,
        reason: 'board_malformed', boardDate: obs.boardDate,
        mismatch: false };
    }
    if (!obs.boardDate) {
      return { ok: false, recorded: false, status: obs.status,
        reason: 'board_unavailable', boardDate: null, mismatch: false };
    }
    if (obs.boardDate > lagosDateOf(now())) {
      return { ok: false, recorded: false, status: obs.status,
        reason: 'board_publication_future_date',
        boardDate: obs.boardDate, mismatch: false };
    }
    try {
      assertB8Collections(db.data);
      if (exactRepublication(db.data, obs)) {
        return { ok: true, recorded: false, status: obs.status,
          reason: obs.reason, boardDate: obs.boardDate, mismatch: false };
      }
    } catch (e) {
      if (isB8Corrupt(e)) {
        return { ok: false, recorded: false, status: obs.status,
          reason: 'b8_store_corrupt', boardDate: obs.boardDate,
          mismatch: false };
      }
      // A store whose data cannot be read here still gets its
      // named failure from the transaction below.
    }
    let outcome = null;
    try {
      runTransact((data) => {
        ensureB8(data);
        // Identity known mismatch names mismatch before order,
        // even on an earlier date: mismatch rows are never
        // recorded, so the exact exception can never match them.
        if (obs.status === 'identity_mismatch') {
          outcome = { ok: false, recorded: false, status: obs.status,
            reason: 'board_identity_mismatch',
            boardDate: obs.boardDate, mismatch: true };
          return { commit: false };
        }
        if (publicationOutOfOrder(data, obs)) {
          outcome = { ok: false, recorded: false, status: obs.status,
            reason: 'board_publication_out_of_order',
            boardDate: obs.boardDate, mismatch: false };
          return { commit: false };
        }
        const beforeRows = data.codedDayRegistry.length;
        const beforeJson = JSON.stringify(data.codedDayRegistry);
        const mismatch = recordObservation(data, obs);
        outcome = { ok: !mismatch, recorded: !mismatch
            && data.codedDayRegistry.length > beforeRows,
          status: obs.status,
          reason: mismatch ? 'board_identity_mismatch' : obs.reason,
          boardDate: obs.boardDate, mismatch };
        // Commit only when the registry actually changed, a new
        // row or a proven leg hash backfill. Exact republication
        // that reached the transaction saves nothing.
        return { commit: !mismatch
          && JSON.stringify(data.codedDayRegistry) !== beforeJson };
      });
    } catch (e) {
      return { ok: false, recorded: false, status: obs.status,
        reason: isB8Corrupt(e) ? 'b8_store_corrupt'
          : 'board_record_failed',
        boardDate: obs.boardDate, mismatch: false };
    }
    return outcome;
  };
  const publishBoardDay = (board) => {
    let obs;
    try {
      obs = observeBoard(board);
    } catch {
      return { ok: false, recorded: false, status: 'malformed',
        reason: 'board_malformed',
        boardDate: validDate(board?.date) ? board.date : null,
        mismatch: false };
    }
    return publishObservation(obs);
  };
  // Lane841 producer identity entry, the lane758 option one design.
  // The producer calls this at generation completion, after the
  // board bundle is signed and before the serving pointer flips,
  // once per board date and generation in date order, retry
  // idempotent. The wire payload is identity only: board date,
  // generation, status, category, code hash, leg identity hash or
  // its named limit, leg count, combined odds, and optionally the
  // generation leg tuples. The code itself and the whole board
  // never cross the boundary; a code field refuses by name. The
  // app validates every field against its own loaded signed board
  // and never trusts the payload alone, so a producer asserting a
  // different slip than the board the app serves records nothing.
  // Leg tuples are recomputed here; a tuple hash that agrees with
  // the stated leg hash and with any bound or recomputed proof is
  // proven leg identity even when the served slip strips legs to a
  // count, which ends null leg hash journalling for stamped days.
  // Failure blocks only the trial reveal path through the existing
  // publish result; the board stays readable and paid tiers are
  // unaffected. Downside named plainly: a new authenticated
  // surface, secret handling in the vault, and app store
  // availability coupled to generation. An intent file was
  // rejected because unviewed days would still wait for app
  // startup, and direct registry writes from the producer were
  // rejected because order and identity logic would drift across
  // languages. Days nobody views are recorded by this entry, which
  // is the gap the serving publish could not close.
  const IDENTITY_FIELDS = ['boardDate', 'status', 'generationId',
    'category', 'codeHash', 'legIdentityHash', 'legIdentityHashLimit',
    'legCount', 'combinedOdds', 'legTuples'];
  const IDENTITY_STATUSES = ['coded', 'withheld', 'empty', 'unknown',
    'identity_unbound'];
  const LEG_HASH_LIMITS = ['leg_hash_unproven_stripped_slip',
    'registry_leg_hash_absent'];
  const identityRefusal = (reason, boardDate = null, status = null) =>
    ({ ok: false, recorded: false, status, reason, boardDate,
      mismatch: reason === 'board_identity_mismatch' });
  const tupleLegHash = (tuples) => {
    if (!Array.isArray(tuples) || !tuples.length || tuples.length > 50) {
      return null;
    }
    const clean = [];
    for (const tuple of tuples) {
      if (!Array.isArray(tuple) || tuple.length !== 4
        || tuple.some((v) => typeof v !== 'string'
          || v.length > 500)) return null;
      if (!tuple[0] || !tuple[1] || !tuple[3]) return null;
      clean.push([...tuple]);
    }
    clean.sort((a, b) => JSON.stringify(a)
      .localeCompare(JSON.stringify(b)));
    return b8Hash('legs', JSON.stringify(clean));
  };
  const publishBoardIdentity = (identity, boardArg) => {
    let board = boardArg;
    if (board === undefined) {
      try { board = getBoard(); } catch {
        return identityRefusal('board_malformed',
          validDate(identity?.boardDate) ? identity.boardDate : null,
          typeof identity?.status === 'string' ? identity.status : null);
      }
    }
    if (!identity || typeof identity !== 'object'
      || Array.isArray(identity)) {
      return identityRefusal('board_identity_malformed');
    }
    if ('code' in identity || 'shareCode' in identity
      || 'loadUrl' in identity) {
      return identityRefusal('board_identity_code_forbidden',
        validDate(identity.boardDate) ? identity.boardDate : null,
        typeof identity.status === 'string' ? identity.status : null);
    }
    const extra = Object.keys(identity)
      .filter((k) => !IDENTITY_FIELDS.includes(k));
    if (extra.length || !validDate(identity.boardDate)
      || !IDENTITY_STATUSES.includes(identity.status)
      || identity.category !== 'three_odds'
      || !(identity.generationId === null
        || (typeof identity.generationId === 'string'
          && identity.generationId.length > 0
          && identity.generationId.length <= 200))) {
      return identityRefusal('board_identity_malformed',
        validDate(identity.boardDate) ? identity.boardDate : null,
        typeof identity.status === 'string' ? identity.status : null);
    }
    let obs;
    try {
      obs = observeBoard(board);
    } catch {
      return identityRefusal('board_malformed',
        identity.boardDate, identity.status);
    }
    if (obs.status === 'malformed') {
      return identityRefusal('board_malformed',
        identity.boardDate, identity.status);
    }
    const mismatch = () => identityRefusal('board_identity_mismatch',
      identity.boardDate, identity.status);
    if (identity.boardDate !== obs.boardDate) return mismatch();
    const statedGenerations = [board?.generationId, board?.generation_id,
      boardSlip(board)?.generationId, boardSlip(board)?.generation_id,
      board?.freeTrialClaim?.generationId]
      .filter((g) => g != null && g !== '').map(String);
    if (identity.generationId !== null
      && statedGenerations.length
      && !statedGenerations.includes(identity.generationId)) {
      return mismatch();
    }
    if (identity.status !== 'coded') {
      // Unavailable identity carries no hashes, counts, or odds. A
      // coded board behind an unavailable claim, or the reverse,
      // is a mismatch and records nothing.
      if (identity.codeHash !== null
        || identity.legIdentityHash !== null
        || identity.legIdentityHashLimit !== null
        || identity.legCount !== null
        || identity.combinedOdds !== null
        || (identity.legTuples != null)) {
        return identityRefusal('board_identity_malformed',
          identity.boardDate, identity.status);
      }
      if (identity.status !== obs.status) return mismatch();
      return publishObservation(obs);
    }
    // Coded identity is judged against the slip on the loaded
    // board itself, so a stripped slip the serving observe calls
    // identity-unbound can still be stamped by generation leg
    // tuples. Every stated proof on the board must agree.
    const slip = boardSlip(board);
    if (obs.status !== 'coded' && obs.status !== 'identity_unbound') {
      return mismatch();
    }
    if (!slip?.code || slip.category !== 'three_odds'
      || typeof identity.generationId !== 'string'
      || !/^[0-9a-f]{64}$/.test(identity.codeHash || '')
      || identity.codeHash !== b8Hash('code', String(slip.code))
      || !Number.isInteger(identity.legCount)
      || identity.legCount <= 0 || identity.legCount > 50
      || !(identity.combinedOdds === null
        || (typeof identity.combinedOdds === 'number'
          && Number.isFinite(identity.combinedOdds)
          && identity.combinedOdds > 0))
      || !oddsAgree(identity.combinedOdds ?? null,
        slip.combinedOdds ?? slip.combined_odds ?? null)) {
      return mismatch();
    }
    const slipLegCount = Array.isArray(slip.legs) ? slip.legs.length
      : (Number.isInteger(slip.legs) ? slip.legs : null);
    if (identity.legCount !== slipLegCount) return mismatch();
    const recomputed = Array.isArray(slip.legs)
      ? legIdentityHash(slip) : null;
    const boundHash = board?.freeTrialClaim?.legIdentityHash ?? null;
    if (board?.freeTrialClaim
      && (board.freeTrialClaim.category !== 'three_odds'
        || board.freeTrialClaim.boardDate !== identity.boardDate
        || String(board.freeTrialClaim.generationId)
          !== identity.generationId
        || board.freeTrialClaim.codeHash !== identity.codeHash
        || board.freeTrialClaim.legCount !== identity.legCount
        || !oddsAgree(board.freeTrialClaim.combinedOdds ?? null,
          identity.combinedOdds ?? null))) {
      return mismatch();
    }
    let provenLegHash = recomputed;
    if (identity.legTuples != null) {
      const fromTuples = tupleLegHash(identity.legTuples);
      // Lane855: tuple proof is for a stripped slip, legs reduced
      // to a count. When legs are present on the loaded board they
      // are evidence the app holds: tuples must agree with the
      // recomputed leg hash, and malformed present legs that
      // cannot recompute refuse mismatch instead of letting
      // arbitrary tuples mint proven identity over contradictory
      // board content. Impact was bounded by the secret and the
      // code hash, a wrong proven leg hash denying the later
      // reveal, never revealing a wrong code.
      if (!fromTuples || identity.legTuples.length !== identity.legCount
        || identity.legIdentityHash !== fromTuples
        || (Array.isArray(slip.legs)
          && (!recomputed || fromTuples !== recomputed))) {
        return mismatch();
      }
      provenLegHash = fromTuples;
    }
    if (identity.legIdentityHash === null) {
      if (!LEG_HASH_LIMITS.includes(identity.legIdentityHashLimit)
        || provenLegHash || boundHash) return mismatch();
    } else {
      if (!/^[0-9a-f]{64}$/.test(identity.legIdentityHash)
        || identity.legIdentityHashLimit !== null
        || (recomputed && identity.legIdentityHash !== recomputed)
        || (boundHash && identity.legIdentityHash !== boundHash)
        || (provenLegHash
          && identity.legIdentityHash !== provenLegHash)) {
        return mismatch();
      }
      // A stated leg hash with no tuple, bound, or recomputed
      // proof behind it is producer assertion only. It is kept as
      // the bound value recordObservation drops, never stored as
      // proven, and the registry row journals null with its limit
      // until a corroborating proof arrives.
      if (!provenLegHash && !boundHash) {
        provenLegHash = null;
      }
    }
    const codedObs = { boardDate: identity.boardDate, status: 'coded',
      reason: null,
      identity: { category: 'three_odds',
        boardDate: identity.boardDate,
        generationId: identity.generationId,
        legIdentityHash: provenLegHash,
        boundLegIdentityHash: boundHash ?? identity.legIdentityHash,
        legIdentityHashLimit: provenLegHash ? null
          : 'leg_hash_unproven_stripped_slip',
        codeHash: identity.codeHash,
        legCount: identity.legCount,
        combinedOdds: identity.combinedOdds ?? null } };
    return publishObservation(codedObs);
  };
  const firstCodedDate = (data, fromDate) => {
    if (!validDate(fromDate)) return null;
    const dates = data.codedDayRegistry
      .filter((r) => r.status === 'coded' && validDate(r.boardDate)
        && r.boardDate >= fromDate)
      .map((r) => r.boardDate).sort();
    return dates[0] || null;
  };
  const historyComplete = (data, row, toDate) => {
    const from = [row.freeTrialCode?.startedBoardDate, row.boardDate]
      .find((d) => validDate(d)) || lagosDateOf(row.startedAt || now());
    if (!validDate(from) || !validDate(toDate) || toDate < from) return false;
    for (let d = from; d <= toDate; d = addDays(d, 1)) {
      const known = data.codedDayRegistry.some((r) => r.boardDate === d)
        || (row.freeTrialCode?.unavailableDays || [])
          .some((u) => u.boardDate === d);
      if (!known) return false;
    }
    return true;
  };
  const blankState = (row, startedBoardDate) => ({
    version: 2, state: 'awaiting_coded_day',
    startedAt: row.startedAt, startedBoardDate,
    unavailableDays: [], carryoverPending: false,
    eligibleCodedBoardDate: null, revealDeadlineDate: null,
    carryoverUsed: false, claim: null,
  });
  // Legacy rows migrate in place. Revealed legacy never reveals
  // again. Unrevealed legacy with a passed coded date expires for
  // support review; wall expiry alone never resurrects it. Missing
  // history stays awaiting and claim refuses by name. Tombstones
  // are never touched here.
  const classifyLegacy = (data, row, today) => {
    if (row.freeTrialCode?.version === 2) return 'unchangedVersion2';
    if (row.freeTrialCodeRevealedAt) return 'legacyRevealed';
    const from = validDate(row.boardDate) ? row.boardDate
      : lagosDateOf(row.startedAt || now());
    const first = firstCodedDate(data, from);
    if (first && first < today) return 'expiredPassedCoded';
    const probe = { ...row, freeTrialCode: blankState(row, from) };
    if (!historyComplete(data, probe, today)) return 'historyUnavailable';
    if (first && first === today) return 'availableCodedDay';
    return 'awaitingCodedDay';
  };
  const applyLegacy = (data, row, kind, today) => {
    const from = validDate(row.boardDate) ? row.boardDate
      : lagosDateOf(row.startedAt || now());
    const state = blankState(row, from);
    if (kind === 'legacyRevealed') {
      state.state = 'revealed';
      state.claim = { claimId: null, category: 'three_odds',
        boardDate: validDate(row.freeTrialCodeBoardDate)
          ? row.freeTrialCodeBoardDate : null, generationId: null,
        legIdentityHash: null, codeHash: null, legCount: null,
        combinedOdds: null, revealedAt: row.freeTrialCodeRevealedAt,
        carryoverUsed: false, legacyUnbound: true };
    } else if (kind === 'expiredPassedCoded') {
      const first = firstCodedDate(data, from);
      state.state = 'expired';
      state.eligibleCodedBoardDate = first;
      state.revealDeadlineDate = first;
      state.supportReview = true;
    } else if (kind === 'availableCodedDay') {
      state.state = 'available';
      state.eligibleCodedBoardDate = today;
      state.revealDeadlineDate = today;
      state.carryoverPending = from < today;
    } else {
      state.carryoverPending = true;
      if (kind === 'historyUnavailable') state.historyUnavailable = true;
    }
    row.freeTrialCode = state;
  };
  const ensureState = (data, row) => {
    if (row.freeTrialCode?.version === 2) return row.freeTrialCode;
    const today = lagosDateOf(now());
    applyLegacy(data, row, classifyLegacy(data, row, today), today);
    return row.freeTrialCode;
  };
  const refusal = (state, reason) => ({ slip: null, state, reason });
  const claimFailed = (e) => refusal('claim_failed',
    isB8Corrupt(e) ? 'b8_store_corrupt'
      : e?.code === 'claim_outcome_unknown'
        ? 'claim_outcome_unknown' : 'claim_persistence_failed');

  return {
    trialStatus(userId) {
      const row = trialRow(userId);
      return row ? { ok: true, trial: trialView(row) }
        : { ok: true, trial: null, note: 'Trial not started. One coded 3 odds day only, no card, no chat. Withheld or empty days before that coded day do not use the reveal.' };
    },
    // Publication seam: record one board day in the coded-day
    // registry, hashes only, in date order. Claim evaluation
    // reads this history; a missing date refuses by name and
    // consumes nothing, and a late record cannot cure it.
    recordBoardDay(board) { return publishBoardDay(board); },
    publishBoardDay,
    // Lane841 producer identity entry. Identity only, validated
    // against the loaded board; see publishBoardIdentity above.
    publishBoardIdentity,
    migrateFreeTrials({ dryRun = false } = {}) {
      const today = lagosDateOf(now());
      const counts = { legacyRevealed: 0, expiredPassedCoded: 0,
        awaitingCodedDay: 0, availableCodedDay: 0, historyUnavailable: 0,
        unchangedVersion2: 0 };
      try {
        runTransact((data) => {
          ensureB8(data);
          for (const row of data.trials) {
            const kind = classifyLegacy(data, row, today);
            counts[kind] += 1;
            if (!dryRun && kind !== 'unchangedVersion2') {
              applyLegacy(data, row, kind, today);
            }
          }
          return { commit: !dryRun };
        });
      } catch (e) {
        if (isB8Corrupt(e)) {
          return { ok: false, dryRun, reason: 'b8_store_corrupt', counts };
        }
        throw e;
      }
      return { ok: true, dryRun, counts };
    },
    startTrial(userId) {
      const board = getBoard();
      let obs;
      try { obs = observeBoard(board); } catch {
        obs = { boardDate: null, status: 'malformed',
          reason: 'board_malformed', identity: null };
      }
      const t = now();
      const today = lagosDateOf(t);
      let outcome = null;
      try {
        runTransact((data) => {
          ensureB8(data);
          if (data.trials.some((x) => x.userId === userId)) {
            outcome = { ok: false, reason: 'trial_already_used' };
            return { commit: false };
          }
          // SEC-015: a deleted account that rejoins under the same
          // identity carries this flag from its tombstone, so delete
          // and rejoin cannot mint a second one-time trial. The
          // tombstone itself is never changed by B8 migration.
          const owner = (data.users || []).find((u) => u.id === userId);
          if (owner?.trialUsedBeforeDeletion) {
            outcome = { ok: false, reason: 'trial_already_used' };
            return { commit: false };
          }
          // Lane759: a future board records nothing at start, the
          // same guard publish applies, so signup on an early board
          // cannot wedge the registry. A stale board records late in
          // order, the named unavailable downside, but never binds
          // the trial to its past date.
          const futureBoard = Boolean(obs.boardDate && obs.boardDate > today);
          if (!futureBoard && obs.status !== 'malformed'
            && !publicationOutOfOrder(data, obs)) {
            recordObservation(data, obs);
          }
          // Started board date is Lagos today, the signup day. Only
          // a coded board dated today binds available to today; a
          // stale or future coded board starts carryover pending, so
          // the sole coded day is the next coded day from today.
          const startedBoardDate = today;
          // No code is captured or shown at trial start. Reveal is
          // one coded day only, claimed through claimFreeTrialCode.
          const row = { userId, startedAt: t, expiresAt: t + TRIAL_DAYS * DAY,
            boardDate: startedBoardDate,
            freeTrialCodeRevealedAt: null, freeTrialCodeBoardDate: null,
            freeTrialCode: blankState({ startedAt: t }, startedBoardDate) };
          if (obs.status === 'coded' && obs.boardDate === today) {
            row.freeTrialCode.state = 'available';
            row.freeTrialCode.eligibleCodedBoardDate = obs.boardDate;
            row.freeTrialCode.revealDeadlineDate = obs.boardDate;
          } else {
            row.freeTrialCode.carryoverPending = true;
            row.freeTrialCode.unavailableDays.push({
              boardDate: startedBoardDate, generationId: null,
              reason: futureBoard ? 'board_publication_future_date'
                : obs.status === 'coded' ? 'coded_day_expired'
                  : obs.reason });
          }
          data.trials.push(row);
          appendAudit(data, 'trial.started',
            { userId, boardDate: startedBoardDate });
          outcome = { ok: true, row };
          return { commit: true };
        });
      } catch (e) {
        if (isB8Corrupt(e)) return { ok: false, reason: 'b8_store_corrupt' };
        throw e;
      }
      return outcome.ok ? { ok: true, trial: trialView(outcome.row) } : outcome;
    },
    // The one coded Free Trial claim. Category validation runs
    // first; Enhanced and every other category refuse by name and
    // never substitute. Evaluation, registry record, and a claim
    // intent commit in one locked transaction; the claim journal
    // row, trial state, and audit row commit together in a second
    // locked transaction. The slip returns only after that commit.
    // A crashed or unknown final commit leaves the intent behind,
    // so a retry refuses and never reshows the code. Trial access
    // expiry never blocks the preserved sole coded day reveal.
    claimFreeTrialCode(userId, board, { requestedCategory = 'three_odds' } = {}) {
      if (requestedCategory === 'three_odds_enhanced') {
        return refusal('category_not_free_trial', 'enhanced_not_free_trial');
      }
      if (requestedCategory !== 'three_odds') {
        return refusal('category_not_free_trial', 'category_not_free_trial');
      }
      const slip = boardSlip(board);
      const obs = observeBoard(board);
      let phase;
      try {
        phase = runTransact((data) => {
          ensureB8(data);
          const row = data.trials.find((x) => x.userId === userId);
          if (!row) {
            return { commit: false,
              result: refusal('trial_not_started', 'trial_not_started') };
          }
          const state = ensureState(data, row);
          if (state.state === 'revealed'
            || data.freeTrialClaims.some((c) => c.userId === userId)) {
            return { commit: false,
              result: refusal('already-revealed', 'already_revealed') };
          }
          if (state.state === 'expired') {
            return { commit: false,
              result: refusal('trial_expired', 'coded_day_expired') };
          }
          if (data.freeTrialClaimIntents.some((c) => c.userId === userId)) {
            return { commit: false, result: refusal('already-revealed',
              'claim_conflict_already_revealed') };
          }
          // Lane759 date guard on the claim path. Malformed shape
          // fails closed by name. A future board reveals nothing
          // early and records nothing. A coded board dated before
          // Lagos today is the expired sole coded day: it refuses
          // trial_expired, journals nothing, and commit false
          // leaves trial state unchanged. Stale unavailable boards
          // still record late in order below, the named downside.
          if (obs.status === 'malformed') {
            return { commit: false,
              result: refusal('board_malformed', 'board_malformed') };
          }
          const today = lagosDateOf(now());
          if (obs.boardDate && obs.boardDate > today) {
            return { commit: false, result: refusal('future_board',
              'board_publication_future_date') };
          }
          if (obs.status === 'coded' && obs.boardDate < today) {
            return { commit: false,
              result: refusal('trial_expired', 'coded_day_expired') };
          }
          const startedBoardDate = validDate(state.startedBoardDate)
            ? state.startedBoardDate
            : lagosDateOf(row.startedAt || now());
          if (!obs.boardDate || obs.boardDate < startedBoardDate) {
            return { commit: false,
              result: refusal('empty-today', 'board_unavailable') };
          }
          // Identity known mismatch names mismatch before order,
          // even on an earlier date, and records nothing.
          if (obs.status === 'identity_mismatch') {
            return { commit: false,
              result: refusal('empty-today', 'board_identity_mismatch') };
          }
          if (publicationOutOfOrder(data, obs)) {
            return { commit: false,
              result: refusal('publication_out_of_order',
                'board_publication_out_of_order') };
          }
          if (recordObservation(data, obs)) {
            return { commit: false,
              result: refusal('empty-today', 'board_identity_mismatch') };
          }
          if (obs.status !== 'coded'
            && !state.unavailableDays.some((u) => u.boardDate === obs.boardDate)) {
            state.unavailableDays.push({ boardDate: obs.boardDate,
              generationId: null, reason: obs.reason });
          }
          if (!historyComplete(data, row, obs.boardDate)) {
            return { commit: true, result: refusal('empty-today',
              'coded_day_history_unavailable') };
          }
          const first = firstCodedDate(data, startedBoardDate);
          if (first && first < obs.boardDate) {
            state.state = 'expired';
            state.eligibleCodedBoardDate = first;
            state.revealDeadlineDate = first;
            state.carryoverPending = false;
            return { commit: true,
              result: refusal('trial_expired', 'coded_day_expired') };
          }
          if (obs.status !== 'coded') {
            state.state = 'awaiting_coded_day';
            state.carryoverPending = true;
            return { commit: true, result: refusal('empty-today', obs.reason) };
          }
          const carryoverUsed = state.unavailableDays
            .some((u) => validDate(u.boardDate)
              && u.boardDate < obs.boardDate);
          state.state = 'available';
          state.eligibleCodedBoardDate = obs.boardDate;
          state.revealDeadlineDate = obs.boardDate;
          state.carryoverPending = false;
          const intent = { claimId: `ftc-${randomBytes(8).toString('hex')}`,
            userId, ...obs.identity, carryoverUsed, createdAt: now() };
          data.freeTrialClaimIntents.push(intent);
          return { commit: true, intent };
        });
      } catch (e) { return claimFailed(e); }
      if (phase.result) return phase.result;
      const intent = phase.intent;
      try {
        const final = runTransact((data) => {
          ensureB8(data);
          const row = data.trials.find((x) => x.userId === userId);
          const held = data.freeTrialClaimIntents
            .find((c) => c.claimId === intent.claimId);
          if (data.freeTrialClaims.some((c) => c.userId === userId)) {
            data.freeTrialClaimIntents = data.freeTrialClaimIntents
              .filter((c) => c.claimId !== intent.claimId);
            return { commit: true, result: refusal('already-revealed',
              'claim_conflict_already_revealed') };
          }
          if (!row || !held) {
            return { commit: false, result: refusal('claim_failed',
              'claim_outcome_unknown') };
          }
          const claim = { claimId: held.claimId, userId,
            category: 'three_odds', boardDate: held.boardDate,
            generationId: held.generationId,
            legIdentityHash: held.legIdentityHash ?? null,
            legIdentityHashLimit: held.legIdentityHashLimit
              ?? (held.legIdentityHash
                ? null : 'leg_hash_unproven_stripped_slip'),
            codeHash: held.codeHash,
            legCount: held.legCount, combinedOdds: held.combinedOdds,
            revealedAt: now(), carryoverUsed: held.carryoverUsed };
          data.freeTrialClaims.push(claim);
          const state = ensureState(data, row);
          state.state = 'revealed';
          state.claim = claim;
          state.carryoverUsed = held.carryoverUsed;
          row.freeTrialCodeRevealedAt = claim.revealedAt;
          row.freeTrialCodeBoardDate = claim.boardDate;
          data.freeTrialClaimIntents = data.freeTrialClaimIntents
            .filter((c) => c.claimId !== intent.claimId);
          appendAudit(data, 'trial.free_trial_code_revealed',
            { userId, boardDate: claim.boardDate,
              generationId: claim.generationId, claimId: claim.claimId });
          return { commit: true, revealed: true };
        });
        if (final.result) return final.result;
      } catch (e) { return claimFailed(e); }
      return { slip, state: 'revealed', reason: null,
        boardDate: intent.boardDate };
    },
    // Compatibility wrapper: implicit board reads request only
    // three_odds, never Enhanced.
    revealFreeTrialCode(userId, board) {
      return this.claimFreeTrialCode(userId, board,
        { requestedCategory: 'three_odds' });
    },
    trialActive(userId) {
      const row = userId && trialRow(userId);
      return Boolean(row && now() < row.expiresAt);
    },
    referral(userId) {
      expirePendingReferrals();
      settleReferral(userId);
      settleOwnedPendingReferrals(userId);
      const row = referralRow(userId);
      return { ok: true, code: row.code, link: `/referral?ref=${row.code}`,
        trigger: 'first_paid_pass',
        giveDays: REFERRAL_DAYS, getDays: REFERRAL_DAYS, cap: REFERRAL_CAP,
        joined: row.claimedBy.length, pending: row.pendingBy.length,
        lifetimeJoined: (row.priorRewardedCount || 0) + row.claimedBy.length,
        daysEarned: Math.max(0, ((row.priorRewardedCount || 0) + row.claimedBy.length) * REFERRAL_DAYS
          - (row.claimLog || []).reduce((sum, entry) => sum + (entry.partialRevokedMs || 0), 0) / DAY),
        maxReferrerDays: REFERRAL_MAX_REFERRER_DAYS,
        maxTotalAccessDaysPerReferrer: REFERRAL_MAX_TOTAL_ACCESS_DAYS,
        cash: 0,
        dailyCap: REFERRAL_DAILY_CAP,
        rewardedToday: rewardedTodayCount(row),
        pendingDays: REFERRAL_PENDING_DAYS,
        claimed: row.claimStatus === 'pending' || row.claimStatus === 'rewarded',
        claimStatus: row.claimStatus || null,
        claimExpiresAt: row.claimExpiresAt || null,
        note: 'Give 3 days, get 3 days when an invited friend starts a first paid pass, up to 10 friends. A claim stays pending for 30 days and grants nothing by itself. Access time only, never cash.' };
    },
    claimReferral(userId, code) {
      expirePendingReferrals();
      settleReferral(userId);
      const mine = referralRow(userId);
      const cleanCode = String(code || '').trim().toUpperCase();
      const owner = db.data.referrals.find((x) => x.code === cleanCode);
      if (mine.claimStatus === 'pending') {
        if (owner && owner.userId === mine.claimedReferrerId) {
          const pending = pendingReferralFor(userId)?.pending;
          return { ok: true, status: 'pending_first_paid_pass', idempotentReplay: true,
            giveDays: 0, getDays: 0, potentialGiveDays: REFERRAL_DAYS,
            potentialGetDays: REFERRAL_DAYS, cash: 0,
            claimedAt: pending?.claimedAt || mine.claimedAt,
            expiresAt: pending?.expiresAt || mine.claimExpiresAt,
            note: 'This claim is already pending. Both sides receive 3 days only when your first paid pass starts.' };
        }
        return { ok: false, reason: 'referral_already_claimed' };
      }
      if (mine.claimStatus === 'rewarded' || mine.claimUsedBeforeDeletion) {
        return { ok: false, reason: 'referral_already_claimed' };
      }
      if (!owner) return { ok: false, reason: 'referral_code_unknown' };
      if (owner.userId === userId) return { ok: false, reason: 'referral_self_claim' };
      if (hasPaidPassHistory(userId)) {
        return { ok: false, reason: 'referral_first_pass_already_started',
          note: 'A referral code must be claimed before the invited friend starts a first paid pass. No days were granted.' };
      }
      owner.claimedBy = owner.claimedBy || [];
      owner.pendingBy = owner.pendingBy || [];
      if ((owner.priorRewardedCount || 0) + owner.claimedBy.length
        + owner.pendingBy.length >= REFERRAL_CAP) {
        return { ok: false, reason: 'referral_cap_reached',
          note: 'This account already has 10 rewarded or pending friends. No days were granted.' };
      }
      const claimedAt = now();
      const expiresAt = claimedAt + REFERRAL_PENDING_DAYS * DAY;
      const claimSeq = Math.max(0, ...db.data.referrals.flatMap((row) =>
        [...(row.pendingBy || []), ...(row.claimLog || [])]
          .map((entry) => entry.claimSeq || 0))) + 1;
      const pending = { userId, claimedAt, expiresAt, claimSeq,
        idempotencyKey: keyHash(referralKey(owner.userId, userId)) };
      owner.pendingBy.push(pending);
      mine.claimedCode = owner.code;
      mine.claimedReferrerId = owner.userId;
      mine.claimedAt = claimedAt;
      mine.claimExpiresAt = expiresAt;
      mine.claimStatus = 'pending';
      audit('referral.claimed_pending', { userId, refereeId: userId, referrerId: owner.userId,
        idempotencyKey: keyHash(pending.idempotencyKey || ''), expiresAt });
      db.save();
      return { ok: true, status: 'pending_first_paid_pass', idempotentReplay: false,
        giveDays: 0, getDays: 0, potentialGiveDays: REFERRAL_DAYS,
        potentialGetDays: REFERRAL_DAYS, cash: 0, claimedAt, expiresAt,
        note: 'Claim recorded. No days yet. You and your friend each receive 3 days when your first paid pass starts within 30 days.' };
    },
    settleReferralPaidPass(userId, evidence = {}) {
      return settleReferral(userId, { ...evidence, forcePaid: true });
    },
    revokeReferralForPaidReference, restoreReferralForPaidReference, flushReferralEmails,
    settleAllPendingReferrals,
    assignFoundingForPaidPass: assignFounding,
    foundingFor,
    cancelInfo() {
      return { ok: true, selfServeCancel: false, route: 'support-chat',
        reasons: CANCEL_REASONS, creditReasons: CREDIT_REASONS,
        // The named response window is a staffing decision. Until
        // the owner sets SUPPORT_RESPONSE_WINDOW_HOURS the desk
        // promises the reference and same-thread confirmation, and
        // says plainly that the window is not named yet.
        responseWindowHours: supportWindowHours,
        responseWindow: supportWindowHours
          ? `Support answers cancellation and credit threads within ${supportWindowHours} hours.`
          : 'Support confirms in the same thread under your reference. The named response window is set by the desk rota and is not published yet.',
        faq: 'How to cancel: open support chat, say you want to cancel, support confirms in the same thread with a reference. Your pass runs to the end of the days you paid for. No refunds, credit only where the terms allow.',
        page: '/cancel' };
    },
    requestCancel(userId, { reason = null } = {}) {
      if (reason !== null && !CANCEL_REASONS.includes(reason)) {
        return { ok: false, reason: 'cancel_reason_unknown', reasons: CANCEL_REASONS,
          entitlementChanged: false,
          note: 'Pick a cancellation reason from the list, or send none.' };
      }
      // Decision 48 hard wall, but the request is a real support
      // thread: reference, message and pending status, so the admin
      // queue can answer it and the user can quote it back. The pass
      // itself is never touched here. A repeat tap while one request
      // is open reuses it instead of flooding the queue. B33: the
      // open-thread cap never blocks this thread, because reuse
      // bounds it to one and the hard wall must stay reachable.
      db.reloadCollection?.('supportThreads');
      const open = db.data.supportThreads.find((t) => t.userId === userId
        && t.kind === 'cancellation' && t.reference
        && ['pending', 'answered'].includes(t.status));
      if (open) {
        return { ok: false, reason: 'cancellation_support_chat_only', hardWall: true,
          entitlementChanged: false, thread: open, ...this.cancelInfo() };
      }
      const at = new Date(now()).toISOString();
      const summary = 'Cancellation request. Please cancel my plan and confirm here.'
        + (reason ? ` Reason: ${reason}.` : '');
      const thread = { id: `cancel-${randomBytes(6).toString('hex')}`,
        reference: `SUP-${randomBytes(3).toString('hex').toUpperCase()}`,
        userId, kind: 'cancellation', tag: 'account', summary, reason,
        status: 'pending', createdAt: at, updatedAt: at,
        messages: [{ from: 'user', text: summary, at }] };
      db.data.supportThreads.push(thread);
      audit('billing.cancel_requested',
        { userId, threadId: thread.id, reference: thread.reference });
      db.save();
      return { ok: false, reason: 'cancellation_support_chat_only', hardWall: true,
        entitlementChanged: false, thread, ...this.cancelInfo() };
    },
    // C-20 credit desk: same thread shape as cancellation. The
    // claim names its receipt and reason; entitlement never moves
    // here. Credit is applied as pass days by staff behind the
    // confirm card after the receipt is checked, and the decision
    // lands in this thread. One open claim per receipt.
    creditClaim(userId, { receiptReference = null, reason = null, detail = null } = {}) {
      const receipt = typeof receiptReference === 'string'
        ? receiptReference.trim().slice(0, 120) : '';
      if (!receipt) return { ok: false, reason: 'receipt_reference_required',
        entitlementChanged: false,
        note: 'Name the payment receipt reference so support can check the exact payment.' };
      if (!CREDIT_REASONS.includes(reason)) {
        return { ok: false, reason: 'credit_reason_unknown', reasons: CREDIT_REASONS,
          entitlementChanged: false, note: 'Pick a credit reason from the list.' };
      }
      db.reloadCollection?.('supportThreads');
      const open = db.data.supportThreads.find((t) => t.userId === userId
        && t.kind === 'credit-claim' && t.receiptReference === receipt
        && ['pending', 'answered'].includes(t.status));
      if (open) return { ok: true, deduped: true, entitlementChanged: false,
        thread: open, ...this.cancelInfo() };
      const at = new Date(now()).toISOString();
      const cleanDetail = typeof detail === 'string' ? detail.trim().slice(0, 500) : '';
      const summary = `Credit claim for receipt ${receipt}. Reason: ${reason}.`
        + (cleanDetail ? ` ${cleanDetail}` : '');
      const thread = { id: `credit-${randomBytes(6).toString('hex')}`,
        reference: `SUP-${randomBytes(3).toString('hex').toUpperCase()}`,
        userId, kind: 'credit-claim', tag: 'payment', summary,
        reason, receiptReference: receipt,
        status: 'pending', createdAt: at, updatedAt: at,
        messages: [{ from: 'user', text: summary, at }] };
      db.data.supportThreads.push(thread);
      audit('billing.credit_claimed',
        { userId, threadId: thread.id, reference: thread.reference, reason });
      db.save();
      return { ok: true, deduped: false, entitlementChanged: false,
        thread, ...this.cancelInfo(),
        note: 'Claim received. Support checks the receipt and answers in this thread. Approved credit lands as pass days; no cash moves.' };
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
    bookmakerWall() {
      const wall = wallHealth(wallService, [], { now: now() });
      return { ok: true, ...wall,
        bookmakers: [...FANOUT_TARGETS],
        refused: ['Betway'], source: 'SportyBet',
        label: `Proven wording: ${PROVEN_WORDING}. Health is unknown until a canary runs against a live route.` };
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
    // directions visible while it runs, Betway stays refused.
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
        if (name === 'Betway') return { targetBookmaker: name, status: 'refused', code: null, flags: ['betway-refused'], legs: [] };
        if (name === 'SportyBet') return { targetBookmaker: name, status: 'source', code: null, flags: [], legs: [] };
        return job.directions.find((d) => d.targetBookmaker === name)
          || { targetBookmaker: name, status: 'pending', code: null, flags: [], legs: [] };
      });
      return { ok: true, job: { ...job, directions,
        label: `Local fan-out job. Stub adapters make no live bookmaker call and never mint a code. Proven wording: ${PROVEN_WORDING}.` } };
    },

    // CP-02 guest conversion. The visitor key arrives hashed from
    // the server and is hashed again with the Lagos day before it
    // is stored, so no address or browser string is ever kept and
    // yesterday rows cannot match today. Rows older than today are
    // pruned on the next write. Bad input and the Betway refused
    // target are refused before any cap moves. A replay of the same
    // key and slip returns the stored result and burns nothing.
    guestStatus(visitorKey) {
      const cap = guestCap(visitorKey);
      return { ok: true, guest: true, accountRequired: false, cap,
        sourceBookmaker: 'SportyBet',
        targetBookmakers: FANOUT_TARGETS.filter((n) => n !== 'SportyBet' && n !== 'Betway'),
        refused: ['Betway'],
        label: `1 free guest conversion a day, no sign up. ${cap.remaining} left today. Proven wording: ${PROVEN_WORDING}.` };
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
      if (target === 'Betway') return refuse('target_refused', { refused: ['Betway'] });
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
          return { targetBookmaker: name, status: 'refused', code: null,
            flags: ['betway-refused'], legs: [] };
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
        label: 'Local fan-out shape. Stub adapters make no live bookmaker call and never mint a code. Proven wording: SportyBet is the source. 6 conversion targets are built in local shape only: Bet9ja, 1xBet, BetKing, MSport, Betano and Premier Bet. Betway is listed, conversion to Betway is refused and no Betway link is offered. 0 live routes are proven.' };
    },
  };
}
