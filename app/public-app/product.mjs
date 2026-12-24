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
  const trialView = (row) => row && {
    startedAt: row.startedAt, expiresAt: row.expiresAt,
    active: now() < row.expiresAt, days: TRIAL_DAYS, cardRequired: false,
    chat: false, fullBoard: false,
    freeTrialCode: {
      category: 'three_odds', name: '3 odds',
      revealed: Boolean(row.freeTrialCodeRevealedAt),
      revealedAt: row.freeTrialCodeRevealedAt || null,
      boardDate: row.freeTrialCodeBoardDate || null,
    },
    note: 'One day, no card, no chat. The only Free Trial value is the 3 odds slip code, shown one time only.',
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

  return {
    trialStatus(userId) {
      const row = trialRow(userId);
      return row ? { ok: true, trial: trialView(row) }
        : { ok: true, trial: null, note: 'Trial not started. One day, no card, no chat. The only Free Trial value is the 3 odds slip code, shown one time only.' };
    },
    startTrial(userId) {
      if (trialRow(userId)) return { ok: false, reason: 'trial_already_used' };
      // SEC-015: a deleted account that rejoins under the same
      // identity carries this flag from its tombstone, so delete
      // and rejoin cannot mint a second one-time trial.
      const owner = (db.data.users || []).find((u) => u.id === userId);
      if (owner?.trialUsedBeforeDeletion) return { ok: false, reason: 'trial_already_used' };
      const board = getBoard();
      const t = now();
      // No code is captured or shown at trial start. The 3 odds code
      // is revealed one time only through revealFreeTrialCode, which
      // records the reveal against this account before returning it.
      const row = { userId, startedAt: t, expiresAt: t + TRIAL_DAYS * DAY,
        boardDate: board.date || null,
        freeTrialCodeRevealedAt: null, freeTrialCodeBoardDate: null };
      db.data.trials.push(row);
      audit('trial.started', { userId, boardDate: row.boardDate });
      db.save();
      return { ok: true, trial: trialView(row) };
    },
    // The one time Free Trial reveal, recorded against the account.
    // A day with no 3 odds code, because the rollover guard refused
    // to pad the slip, returns an honest empty state and does not
    // consume the reveal. A second call never returns the code.
    revealFreeTrialCode(userId, board) {
      const row = userId && trialRow(userId);
      if (!row || now() >= row.expiresAt) {
        return { slip: null, state: 'trial_not_active' };
      }
      if (row.freeTrialCodeRevealedAt) {
        return { slip: null, state: 'already-revealed' };
      }
      const slip = board?.freeTrialSlip || (board?.slips || []).find((x) => x.category === 'three_odds');
      if (!slip || slip.category !== 'three_odds' || !slip.code) {
        return { slip: null, state: 'empty-today' };
      }
      row.freeTrialCodeRevealedAt = now();
      row.freeTrialCodeBoardDate = board.date || null;
      audit('trial.free_trial_code_revealed', { userId, boardDate: row.freeTrialCodeBoardDate });
      db.save();
      return { slip, state: 'revealed' };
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
