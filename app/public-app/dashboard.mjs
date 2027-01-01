// User dashboard service (PRD 8.2), local beta. Reads the same local
// database placeholder that auth and payments use, plus the real
// daily board bundle through the injected board provider, tier-fenced
// by entitlement. Feeling Lucky is WhatsApp only, never served here.
// No invented picks, codes or wins, ever.
import { createHash } from 'node:crypto';
import { getTierPolicy, normalizeTier } from '../backend/chat-tiers/index.js';
import { LEGAL_VERSION, recordTombstone } from './local-services.mjs';
import { loadBoard, boardForTier, attachReloadRecords, cleanFeatured12, emptyFeatured12 } from './board-feed.mjs';
import { createStrategyBuilder } from './strategy-builder.mjs';
import { bankrollSummary } from './subscriber-ledger.mjs';
import { createPremiumBenefits } from './premium-benefits.mjs';
import { CATEGORY_DEFS, cleanServedRow, collectBoardCodes, dashboard51Surface, dashboard63Surface, scrubServedPayload, validBookingCode } from '../board-product/src/index.js';
const TEAM_SPECIAL_ALLOW = new Set(CATEGORY_DEFS.map((c) => c.category).filter((c) => c !== 'lottery_ticket')); // rule-map: D34 effect=filter

export const DEFAULT_SETTINGS = Object.freeze({ notifications: true, dailySpendLimitNaira: null,
  country: null, defaultBookmaker: null, language: 'en', thinkingDepth: 'standard', mode: 'standard',
  bankrollNaira: null, guardrailUnitPct: null, guardrailDailyLossLimitPct: null });
const SETTINGS_FIELDS = ['displayName', 'notifications', 'dailySpendLimitNaira', 'country',
  'defaultBookmaker', 'language', 'thinkingDepth', 'mode',
  'bankrollNaira', 'guardrailUnitPct', 'guardrailDailyLossLimitPct'];

// Lagos is UTC+1 year round. Next midnight Lagos as ISO string.
export function nextLagosMidnight(nowMs) {
  const lagos = new Date(nowMs + 3600e3);
  const next = Date.UTC(lagos.getUTCFullYear(), lagos.getUTCMonth(), lagos.getUTCDate() + 1) - 3600e3;
  return new Date(next).toISOString();
}
export function lagosDayKey(nowMs) {
  return new Date(nowMs + 3600e3).toISOString().slice(0, 10);
}

// History detail rows for one account: newest first, capped, and
// stripped of the owner id and any secret-shaped detail key. The
// dashboard shows these rows, not counts alone (B38).
const SECRET_KEY = /password|token|secret|apikey|linkcode|pendingcode|authorization/;
export function cleanHistoryDetail(value) {
  if (Array.isArray(value)) return value.slice(0, 50).map(cleanHistoryDetail);
  if (!value || typeof value !== 'object') {
    return typeof value === 'string' ? value.slice(0, 500) : value;
  }
  const out = {};
  for (const [k, v] of Object.entries(value)) {
    if (SECRET_KEY.test(k.toLowerCase().replace(/[^a-z]/g, ''))) continue;
    out[k] = cleanHistoryDetail(v);
  }
  return out;
}
export function historyRows(events, userId, kind, cap = 50) {
  return (events || [])
    .filter((e) => e && e.userId === userId && e.kind === kind)
    .slice(-cap).reverse()
    .map((e) => ({ kind: e.kind, at: e.at || null, detail: cleanHistoryDetail(e.detail || {}) }));
}

// Pure settings validation, shared by the local store path and the
// Neon path so field rules and tier gates cannot drift. Returns
// { ok, displayName, settingsPatch } where displayName is undefined
// when absent, or the same refusal shapes updateSettings returns.
export function validateSettings(input = {}, tier = 'free-trial') {
  const unknown = Object.keys(input).filter((k) => !SETTINGS_FIELDS.includes(k));
  if (unknown.length) return { ok: false, reason: 'unknown_setting_field', fields: unknown };
  const { displayName, notifications, dailySpendLimitNaira, country,
    defaultBookmaker, language, thinkingDepth, mode,
    bankrollNaira, guardrailUnitPct, guardrailDailyLossLimitPct } = input;
  if ((thinkingDepth !== undefined && thinkingDepth !== 'standard')
    || (mode !== undefined && mode !== 'standard')) {
    if (tier !== 'odogwu') return { ok: false, reason: 'top_tier_only' };
  }
  const settingsPatch = {};
  let name;
  if (displayName !== undefined) {
    if (typeof displayName !== 'string' || displayName.length > 80) return { ok: false, reason: 'invalid_display_name' };
    name = displayName.trim();
  }
  if (notifications !== undefined) {
    if (typeof notifications !== 'boolean') return { ok: false, reason: 'invalid_notifications' };
    settingsPatch.notifications = notifications;
  }
  if (dailySpendLimitNaira !== undefined) {
    if (dailySpendLimitNaira !== null && (!Number.isFinite(dailySpendLimitNaira) || dailySpendLimitNaira < 0))
      return { ok: false, reason: 'invalid_limit' };
    settingsPatch.dailySpendLimitNaira = dailySpendLimitNaira;
  }
  if (country !== undefined) {
    if (country !== null && !/^[A-Z]{2}$/.test(country)) return { ok: false, reason: 'invalid_country' };
    settingsPatch.country = country;
  }
  if (defaultBookmaker !== undefined) {
    if (defaultBookmaker !== null && (typeof defaultBookmaker !== 'string' || !defaultBookmaker.trim() || defaultBookmaker.length > 40))
      return { ok: false, reason: 'invalid_bookmaker' };
    settingsPatch.defaultBookmaker = defaultBookmaker?.trim() ?? null;
  }
  if (language !== undefined) {
    if (!['en', 'pidgin'].includes(language)) return { ok: false, reason: 'invalid_language' };
    settingsPatch.language = language;
  }
  if (thinkingDepth !== undefined) {
    if (!['standard', 'deep'].includes(thinkingDepth)) return { ok: false, reason: 'invalid_thinking_depth' };
    settingsPatch.thinkingDepth = thinkingDepth;
  }
  if (mode !== undefined) {
    if (!['standard', 'pro'].includes(mode)) return { ok: false, reason: 'invalid_mode' };
    settingsPatch.mode = mode;
  }
  // BG-01 saved limits (PR1211) validated in the shared validator so
  // local and Neon paths cannot drift. Null clears a limit to unset.
  const limitOk = (v, min, max) => v === undefined || v === null
    || (typeof v === 'number' && Number.isFinite(v) && v >= min && v <= max);
  if (!limitOk(bankrollNaira, 1, 1000000000)) return { ok: false, reason: 'invalid_bankroll' };
  if (!limitOk(guardrailUnitPct, 0.1, 10)) return { ok: false, reason: 'invalid_guardrail_unit_pct' };
  if (!limitOk(guardrailDailyLossLimitPct, 0.1, 100)) return { ok: false, reason: 'invalid_guardrail_daily_loss_limit_pct' };
  if (bankrollNaira !== undefined) settingsPatch.bankrollNaira = bankrollNaira;
  if (guardrailUnitPct !== undefined) settingsPatch.guardrailUnitPct = guardrailUnitPct;
  if (guardrailDailyLossLimitPct !== undefined) settingsPatch.guardrailDailyLossLimitPct = guardrailDailyLossLimitPct;
  return { ok: true, displayName: name, settingsPatch };
}

export function createDashboard({ db, payments, now = () => Date.now(), boardFor = null, rawBoard = null, privacyStores = null } = {}) {
  const strategyBuilder = createStrategyBuilder({ db, payments, now,
    loadRawBoard: () => (rawBoard ? rawBoard() : loadBoard()), lagosDayKey, nextLagosMidnight });
  const findUser = (id) => db.data.users.find((u) => u.id === id) || null;
  const usageFor = (userId) => {
    db.data.usage = db.data.usage || [];
    const day = lagosDayKey(now());
    let row = db.data.usage.find((x) => x.userId === userId && x.day === day);
    if (!row) { row = { userId, day, queries: 0, conversions: 0 }; db.data.usage.push(row); }
    return row;
  };

  const unifiedPremium = (userId) => {
    const billing = privacyStores ? privacyStores().billing : null;
    const legacy = (db.data.premiumBenefits || []).find((x) => x.userId === userId);
    const legacyFrozen = Boolean(legacy?.frozenUntil && now() < legacy.frozenUntil);
    if (billing?.premiumBenefits) {
      if (legacy && !billing.premiumBenefits.recordFor(userId)?.legacyMigrated) {
        const local = (db.data.entitlements || []).find((e) => e.userId === userId);
        billing.premiumBenefits.migrateLegacy({ userId, legacy,
          localEntitlement: local?.tier === 'odogwu' ? local : null });
        db.data.premiumBenefits = db.data.premiumBenefits.filter((x) => x.userId !== userId); // rule-map: D34 effect=filter
        db.save();
      }
      const state = billing.premiumBenefits.state(userId);
      if (state.entitlement) {
        return !legacyFrozen && state.status !== 'frozen'
          && ['active', 'grace'].includes(state.status);
      }
      const local = (db.data.entitlements || []).find((e) => e.userId === userId);
      if (local?.tier === 'odogwu') {
        billing.premiumBenefits.adoptLocalPremium(local);
        const adopted = billing.premiumBenefits.state(userId);
        return !legacyFrozen && adopted.status !== 'frozen'
          && ['active', 'grace'].includes(adopted.status);
      }
      if (billing.premiumBenefits.recordFor(userId)) return false;
    }
    const local = createPremiumBenefits({ db, now });
    return !legacyFrozen && Boolean(local.adsFor(userId).serveAds === false);
  };
  return {
    recordUsage(userId, kind, detail = {}) {
      if (!userId || !['query', 'conversion'].includes(kind)) return null;
      const row = usageFor(userId);
      if (kind === 'query') row.queries += 1;
      if (kind === 'conversion') row.conversions += 1;
      db.data.historyEvents = db.data.historyEvents || [];
      db.data.historyEvents.push({ userId, kind, detail: cleanHistoryDetail(detail), at: new Date(now()).toISOString() });
      db.save();
      return row;
    },
    recordImport(userId, detail = {}) {
      if (!userId) return null;
      db.data.historyEvents = db.data.historyEvents || [];
      const row = { userId, kind: 'import', detail: cleanHistoryDetail(detail), at: new Date(now()).toISOString() };
      db.data.historyEvents.push(row); db.save(); return row;
    },
    get(userId) {
      const user = findUser(userId);
      if (!user) return null;
      const entitlement = payments.entitlementFor(userId);
      // Allowlist, never throw: a corrupt, renamed or non-string
      // entitlement tier falls to the free summary, named
      // unknown_tier on the featured surface below, matching the
      // boardForTier fence. A recognised alias resolves to its
      // canonical tier id, so paid aliases keep paid access.
      let tier = 'free-trial';
      let unknownTier = false;
      if (entitlement) {
        try { tier = normalizeTier(entitlement.tier); }
        catch { unknownTier = true; }
      }
      const policy = getTierPolicy(tier);
      const usage = usageFor(userId);
      // One source for Telegram state: the link row. Profile and
      // top level read the same view, so they cannot disagree.
      const link = (db.data.telegramLinks || []).find((x) => x.userId === userId)
        || (user.telegramId && !(db.data.telegramLinks || []).some((x) => String(x.telegramUserId) === String(user.telegramId))
          ? { handle: null, telegramUserId: user.telegramId, linkedAt: null } : null);
      const telegram = link
        ? { linked: true, handle: link.handle, telegramId: String(link.telegramUserId), linkedAt: link.linkedAt ? new Date(link.linkedAt).toISOString() : null }
        : { linked: false, handle: null, telegramId: null };
      // queryRefunds credits a refund that landed after Lagos
      // midnight onto the new day; display use never goes below 0.
      const meter = (used, limit) => ({ used: Math.max(0, used), limit, remaining: Math.max(0, limit - used), resetsAt: nextLagosMidnight(now()) });
      const board = boardFor ? boardFor(tier, userId) : null;
      // The dashboard fences featured itself, never trusting the
      // provider view: unpublished or absent boards and free
      // trial carry the empty named surface, paid published
      // boards carry the shared cleaner output only, so a
      // hand-made board cannot leak a code, legs or a forged
      // link through this surface.
      const paidTier = ['jjc', 'obong-owo', 'odogwu'].includes(tier);
      const namedReason = typeof board?.featured12?.reason === 'string'
        && /^[a-z][a-z0-9_]{0,63}$/.test(board.featured12.reason)
        ? board.featured12.reason : null;
      const featured12 = !board || board.status !== 'published'
        ? emptyFeatured12(namedReason || 'no_board_published')
        : unknownTier
          ? emptyFeatured12('unknown_tier')
          : !paidTier
            ? emptyFeatured12('free_trial_summary')
            : cleanFeatured12(
              (Array.isArray(board.booking_receipts ?? board.receipts)
                ? attachReloadRecords(board,
                  board.booking_receipts ?? board.receipts)
                : board).featured12,
              (Array.isArray(board.booking_receipts ?? board.receipts)
                ? attachReloadRecords(board,
                  board.booking_receipts ?? board.receipts)
                : board).booking_reload_records
                ?? board.booking_reload_records ?? board.reload_records);
      // Service fence beyond featured: a raw provider board is
      // never copied to a non-paid, unknown or unpublished view.
      // Paid published copies still pass the final split scrub.
      const fenced = paidTier && !unknownTier
        && board?.status === 'published';
      const safe51 = fenced
        ? dashboard51Surface(board, { tier })
        : dashboard51Surface({}, { tier: 'free-trial' });
      // Slips derive from the fenced 51 surface only: resolver,
      // tier gate, Feeling Lucky refusal and alias fence have
      // already judged every row, so no raw provider slip can
      // mint a code or link here.
      const safeSlips = fenced
        ? safe51.filter((r) => r.code) : [];
      const safe63 = fenced
        ? dashboard63Surface(board, { tier })
        : dashboard63Surface({}, { tier: 'free-trial' });
      const trialRaw = board?.freeTrialSlip;
      const safeTrial = (fenced || board?.access === 'summary')
        && !unknownTier
        && board?.status === 'published'
        && trialRaw?.category === 'three_odds'
        && ![trialRaw?.status, trialRaw?.state]
          .some((v) => v != null && (typeof v !== 'string'
            || ['alias', 'locked', 'lawful-empty',
              'named-exception', 'empty']
              .includes(v.trim().toLowerCase()
                .replace(/[ _]+/g, '-'))))
        && !(trialRaw?.aliasOf ?? trialRaw?.alias_of
          ?? trialRaw?.aliasTarget ?? trialRaw?.alias_target)
        && ![trialRaw?.name, trialRaw?.display_name,
          trialRaw?.label].some((v) => typeof v === 'string'
            && /feeling[^a-z0-9]*lucky/i.test(v))
        && validBookingCode(trialRaw?.code)
        ? cleanServedRow(trialRaw) : null;
      const safeFixtures = fenced ? (board.fixtures || []).map((f) => ({
        eventId: f?.eventId ?? null, home: f?.home ?? null,
        away: f?.away ?? null, league: f?.league ?? null,
        kickoffWat: f?.kickoffWat ?? null, pick: f?.pick ?? null,
        market: f?.market ?? null, outcome: f?.outcome ?? null,
        odds: f?.odds ?? null, rationale: f?.rationale ?? null,
        labels: Array.isArray(f?.labels) ? f.labels : [],
        explanation: f?.explanation ? {
          story: f.explanation.story ?? null,
          alternative: f.explanation.alternative ?? null,
          note: f.explanation.note ?? null,
          missing: Array.isArray(f.explanation.missing)
            ? f.explanation.missing : [] } : null })) : [];
      const safeDaily = fenced ? { tier, date: board.date,
        access: board.access, categories: safe51,
        board51: safe51, board63: safe63, featured12,
        note: 'Daily report for your plan. Empty categories ship empty, never padded.' }
        : null;
      const served = scrubServedPayload({
        reports: board ? { status: board.status, date: board.date,
          access: board.access,
          counts: { fixtures: board.counts?.fixtures ?? 0,
            selections: board.counts?.selections ?? 0,
            noBets: board.counts?.noBets ?? 0,
            bookedSlips: board.counts?.bookedSlips ?? 0 },
          fixtures: safeFixtures,
          freeTrialPick: null,
          freeTrialSlip: safeTrial,
          freeTrialRevealState: board.freeTrialRevealState || null,
          freeTrialNote: fenced || board?.access === 'summary'
            ? (board.freeTrialNote || null) : null,
          dailyReport: safeDaily,
          board51: safe51, board63: safe63, featured12,
          note: board.note }
          : { status: 'empty', date: null, access: 'none',
            counts: { fixtures: 0, selections: 0, noBets: 0, bookedSlips: 0 },
            fixtures: [], board51: safe51, board63: safe63,
            featured12, note: 'No board published yet. Empty is honest, never padded.' },
        slips: safeSlips, board51: safe51, board63: safe63,
        featured12 }, collectBoardCodes(board));
      return {
        profile: {
          id: user.id, email: user.email, createdAt: user.createdAt,
          displayName: user.displayName || '', ageDeclared18: true,
          emailConfirmed: Boolean(user.emailConfirmedAt),
          telegram,
          legal: { accepted: user.legalVersion === LEGAL_VERSION, version: user.legalVersion || null,
            currentVersion: LEGAL_VERSION },
        },
        subscription: {
          tier, displayName: policy.displayName, entitlement,
          chat: policy.chat, support: policy.support,
          meters: {
            queries: meter(usage.queries - (usage.queryRefunds || 0), policy.quotas.queriesPerDay),
            conversions: meter(usage.conversions, policy.quotas.conversionsPerDay),
          },
          researchBalance: strategyBuilder.balance(userId),
        },
        reports: served.reports,
        slips: served.slips,
        board51: served.board51, board63: served.board63,
        // Featured first on the dashboard too, from the same
        // tier-fenced board view the board section judges. Free
        // trial and no-board states carry the empty named surface.
        featured12: served.featured12,
        ads: unifiedPremium(userId)
          ? { serveAds: false, reason: 'premium_ads_removed' }
          : { serveAds: true, reason: 'ads_served' },
        teamSpecial: (() => {
          if (!unifiedPremium(userId))
            return { ok: false, reason: 'team_special_premium_only', picks: [] };
          const slips = fenced && board?.access === 'full'
            ? safeSlips : [];
          const picks = slips.filter((x) => x?.code && x.status === 'booked' // rule-map: D34 effect=filter
            && TEAM_SPECIAL_ALLOW.has(x.category))
            .map((x) => ({ category: x.category, name: x.name, code: x.code,
              legs: x.legs ?? null, combinedOdds: x.combinedOdds ?? null,
              source: 'board_category' }));
          return { ok: true, status: picks.length ? 'published' : 'empty',
            date: board?.date ?? null, picks,
            note: 'Team Special copies booked board categories only. Empty ships empty, never padded.' };
        })(),
        bankroll: { summary: bankrollSummary((db.data.bankrollEntries || []).filter((e) => e.userId === userId)),
          note: 'Your own record of placed codes. The ledger never holds money.' },
        supportThreads: (db.data.supportThreads || []).filter((t) => t.userId === userId && t.reference)
          .map((t) => ({ reference: t.reference, tag: t.tag, status: t.status, updatedAt: t.updatedAt || null })),
        strategyBuilder: strategyBuilder.catalogue(userId),
        feelingLucky: { status: 'whatsapp_only', available: false, code: null, legs: [], note: 'Feeling Lucky is sent on WhatsApp once daily. It is never served in the app or dashboard.' },
        history: {
          checkouts: db.data.checkouts.filter((c) => c.userId === userId),
          queries: historyRows(db.data.historyEvents, userId, 'query'),
          conversions: historyRows(db.data.historyEvents, userId, 'conversion'),
          imports: historyRows(db.data.historyEvents, userId, 'import'),
          strategyBuilds: (db.data.researchLedger || []).filter((r) => r.userId === userId),
          usage: (db.data.usage || []).filter((x) => x.userId === userId),
        researchLedger: (db.data.researchLedger || []).filter((x) => x.userId === userId),
          audit: db.data.audit
            .filter((a) => a.detail && (a.detail.userId === userId
              || a.detail.referrerId === userId))
            .map((a) => {
              const detail = { ...a.detail };
              for (const key of ['userId', 'refereeId', 'referrerId']) {
                if (detail[key] && detail[key] !== userId) delete detail[key];
              }
              delete detail.idempotencyKey;
              if (a.detail.referrerId === userId && a.detail.userId !== userId) {
                delete detail.paidReference;
              }
              return { ...a, detail };
            }),
        },
        telegram,
        chatHistory: (db.data.chatJobs || []).filter((j) => j.userId === userId).slice(-20).map((j) => ({ jobId: j.id, channel: j.channel, message: j.message, status: j.status, reply: j.reply, at: new Date(j.enqueuedAt).toISOString() })),
        settings: { ...DEFAULT_SETTINGS, ...(user.settings || {}) },
        responsibleBetting: { paused: Boolean(user.paused), selfExcluded: Boolean(user.excluded) },
        help: {
          supportWindow: policy.support,
          routes: ['In-app chat by tier', 'Email support (Resend at deploy)', 'Telegram: same plan, quota and history once linked'],
          note: 'Support drafts are prepared for human send. 18+. T & C apply.',
        },
      };
    },
    buildStrategy(userId, input = {}) {
      if (!findUser(userId)) return { ok: false, reason: 'user_not_found', slip: null, chargedUnits: 0 };
      return strategyBuilder.build(userId, input);
    },
    updateSettings(userId, input = {}) {
      const user = findUser(userId);
      if (!user) return { ok: false, reason: 'user_not_found' };
      const tier = payments.entitlementFor(userId)?.tier || 'free-trial';
      const v = validateSettings(input, tier);
      if (!v.ok) return v;
      if (v.displayName !== undefined) user.displayName = v.displayName;
      user.settings = { ...DEFAULT_SETTINGS, ...(user.settings || {}), ...v.settingsPatch };
      db.audit('dashboard.settings_updated', { userId }, now());
      db.save();
      return { ok: true, settings: user.settings, displayName: user.displayName || '' };
    },
    pause(userId) {
      const user = findUser(userId);
      if (!user) return { ok: false, reason: 'user_not_found' };
      user.paused = true;
      db.data.sessions = db.data.sessions.filter((s) => s.userId !== userId);
      db.audit('dashboard.account_paused', { userId }, now());
      db.save();
      return { ok: true, paused: true, sessionsRevoked: true };
    },
    selfExclude(userId) {
      const user = findUser(userId);
      if (!user) return { ok: false, reason: 'user_not_found' };
      user.excluded = true;
      db.data.sessions = db.data.sessions.filter((s) => s.userId !== userId);
      db.audit('dashboard.self_excluded', { userId }, now());
      db.save();
      return { ok: true, selfExcluded: true, sessionsRevoked: true };
    },
    exportData(userId) {
      const user = findUser(userId);
      if (!user) return null;
      // Staff replies and moderation land in the shared store file:
      // reload those two collections so export is complete (B46).
      db.reloadCollection?.('supportThreads');
      db.reloadCollection?.('codeHubEntries');
      db.reloadCollection?.('challengeEntries');
      const stores = privacyStores ? privacyStores() : {};
      const hub = db.data.codeHubEntries || [];
      const { password, ...safeUser } = user;
      return {
        exportedAt: new Date(now()).toISOString(),
        user: safeUser,
        entitlement: payments.entitlementFor(userId),
        checkouts: db.data.checkouts.filter((c) => c.userId === userId),
        // SEC-015: billing-store history is part of the export.
        billing: stores.billing?.exportFor ? stores.billing.exportFor(userId) : null,
        premiumBenefits: (db.data.premiumBenefits || []).filter((x) => x.userId === userId), // rule-map: D34 effect=filter
        usage: (db.data.usage || []).filter((x) => x.userId === userId),
        historyEvents: ['query', 'conversion', 'import']
          .flatMap((kind) => historyRows(db.data.historyEvents, userId, kind, 1000)),
        chatJobs: (db.data.chatJobs || []).filter((j) => j.userId === userId),
        telegramLinks: (db.data.telegramLinks || []).filter((l) => l.userId === userId).length
          ? (db.data.telegramLinks || []).filter((l) => l.userId === userId)
          : (user.telegramId && !(db.data.telegramLinks || []).some((x) => String(x.telegramUserId) === String(user.telegramId))
            ? [{ userId, telegramUserId: String(user.telegramId), handle: null, linkedAt: null }] : []),
        // Pending codes export without their hash: the hash of a
        // 6-digit code is guessable offline and helps nobody.
        telegramLinkCodes: (db.data.telegramLinkCodes || []).filter((c) => c.userId === userId)
          .map((c) => ({ userId: c.userId, expiresAt: new Date(c.expiresAt).toISOString(), attempts: c.attempts || 0 })),
        researchLedger: (db.data.researchLedger || []).filter((x) => x.userId === userId),
        bankrollEntries: (db.data.bankrollEntries || []).filter((x) => x.userId === userId),
        supportThreads: (db.data.supportThreads || []).filter((x) => x.userId === userId),
        // Own Code Hub rows without other reporters ids or staff
        // moderation detail; own reports on other rows separately.
        codeHubEntries: hub.filter((e) => e.submitterId === userId)
          .map(({ reports, moderationHistory, moderatedBy, ...rest }) => rest),
        codeHubReports: hub.flatMap((e) => (e.reports || [])
          .filter((r) => r.reporterId === userId)
          .map((r) => ({ entryId: e.id, code: e.code, reason: r.reason,
            active: Boolean(r.active), reportedAt: r.reportedAt || null }))),
        trackingWatches: (db.data.trackingWatches || []).filter((x) => x.userId === userId),
        trials: (db.data.trials || []).filter((x) => x.userId === userId),
        founding: (db.data.founding || []).filter((x) => x.userId === userId),
        referralEmails: (db.data.referralEmails || []).filter((x) => x.userId === userId)
          .map((x) => ({ template: x.template, days: x.days, status: x.status,
            createdAt: x.createdAt, sentAt: x.sentAt })),
        referrals: (db.data.referrals || []).filter((x) => x.userId === userId)
          .map(({ claimedBy, pendingBy, claimLog, referralReversals, claimedReferrerId,
            rewardedReferrerId, rewardedPaidReference, rewardedIdempotencyKey,
            ...rest }) => ({
            ...rest, joined: (claimedBy || []).length,
            pending: (pendingBy || []).length,
          })),
        loyaltyEntries: stores.loyalty ? stores.loyalty.entries().filter((e) => e.userId === userId) : [],
        challengeEntries: (db.data.challengeEntries || []).filter((x) => x.userId === userId),
        apiKeys: stores.apiKeys ? stores.apiKeys.list(userId) : [],
        pushSubscriptions: stores.pushStore ? stores.pushStore.list(userId) : [],
        dsrRequests: (db.data.dsrRequests || []).filter((x) => x.userId === userId),
        audit: db.data.audit
          .filter((a) => a.detail && (a.detail.userId === userId
            || a.detail.referrerId === userId))
          .map((a) => {
            const detail = { ...a.detail };
            for (const key of ['userId', 'refereeId', 'referrerId']) {
              if (detail[key] && detail[key] !== userId) delete detail[key];
            }
            delete detail.idempotencyKey;
            if (a.detail.referrerId === userId && a.detail.userId !== userId) {
              delete detail.paidReference;
            }
            return { ...a, detail };
          }),
      };
    },
    // Q51 settings surface: conversation export and delete, separate
    // from deleting the whole account. Delete reports honestly:
    // deleted is true only when stored conversations were removed.
    exportConversations(userId) {
      if (!findUser(userId)) return null;
      return {
        exportedAt: new Date(now()).toISOString(),
        disclosure: 'You are chatting with an AI assistant. This export is your stored chat history on this service.',
        conversations: (db.data.chatJobs || []).filter((j) => j.userId === userId),
      };
    },
    deleteConversations(userId) {
      if (!findUser(userId)) return { ok: false, reason: 'user_not_found', deleted: false, count: 0 };
      const before = (db.data.chatJobs || []).length;
      db.data.chatJobs = (db.data.chatJobs || []).filter((j) => j.userId !== userId);
      const count = before - db.data.chatJobs.length;
      if (count > 0) { db.audit('dashboard.conversations_deleted', { userId, count }, now()); db.save(); }
      return { ok: true, deleted: count > 0, count };
    },
    deleteAccount(userId) {
      const user = findUser(userId);
      if (!user) return { ok: false, reason: 'user_not_found' };
      db.data.dsrRequests = db.data.dsrRequests || [];
      db.data.exclusionHashes = db.data.exclusionHashes || [];
      db.data.telegramLinkTokens = db.data.telegramLinkTokens || [];
      const t = now();
      const dsr = { id: `dsr_${db.data.dsrRequests.length + 1}`, userId: null, kind: 'delete',
        status: 'done', createdAt: new Date(t).toISOString(),
        dueAt: new Date(t + 30 * 24 * 3600e3).toISOString(),
        completedAt: new Date(t).toISOString() };
      db.data.dsrRequests.push(dsr);
      // SEC-015: tombstone every identity this account carried
      // before any row goes, so delete and rejoin cannot reset the
      // one-time trial or a self exclusion. Hashes and flags only.
      // A Clerk account has no local email; guarding that here also
      // fixes the delete crash for excluded Clerk-shaped accounts.
      const trialUsed = (db.data.trials || []).some((x) => x.userId === userId)
        || Boolean(user.trialUsedBeforeDeletion);
      const ownReferral = (db.data.referrals || []).find((row) => row.userId === userId);
      const referralClaimUsed = ownReferral?.claimStatus === 'rewarded'
        || Boolean(ownReferral?.claimedCode && !ownReferral?.claimStatus)
        || Boolean(user.referralClaimUsedBeforeDeletion);
      const referralRewardedCount = (ownReferral?.claimedBy || []).length
        + (user.referralRewardedBeforeDeletion || 0);
      const referralRewardedAt = [...new Set([
        ...(user.referralRewardedAtBeforeDeletion || []),
        ...(ownReferral?.claimLog || []).map((entry) => entry.at),
      ])].sort((a, b) => a - b).slice(-3);
      const ownFounding = (db.data.founding || []).find((row) => row.userId === userId);
      const foundingSeq = ownFounding?.seq || user.foundingSeqBeforeDeletion || null;
      const at = new Date(t).toISOString();
      const flags = { trialUsed, excluded: Boolean(user.excluded),
        referralClaimUsed, referralRewardedCount, referralRewardedAt, foundingSeq };
      recordTombstone(db, 'email', user.email, flags, at);
      recordTombstone(db, 'clerk', user.clerkId, flags, at);
      recordTombstone(db, 'telegram', user.telegramId, flags, at);
      for (const link of db.data.telegramLinks || []) {
        if (link.userId === userId) recordTombstone(db, 'telegram', link.telegramUserId, flags, at);
      }
      if (user.excluded && user.email) {
        const hash = createHash('sha256').update(user.email).digest('hex');
        if (!db.data.exclusionHashes.includes(hash)) db.data.exclusionHashes.push(hash);
      }
      db.data.users = db.data.users.filter((u) => u.id !== userId);
      db.data.sessions = db.data.sessions.filter((x) => x.userId !== userId);
      db.data.entitlements = db.data.entitlements.filter((e) => e.userId !== userId);
      db.data.premiumBenefits = (db.data.premiumBenefits || []).filter((x) => x.userId !== userId); // rule-map: D34 effect=filter
      const checkoutAnonymisedId = `deleted-${createHash('sha256').update(userId).digest('hex').slice(0, 16)}`;
      db.data.checkouts = db.data.checkouts.map((c) => c.userId !== userId ? c
        : { ...c, userId: checkoutAnonymisedId });
      db.data.usage = (db.data.usage || []).filter((x) => x.userId !== userId);
      db.data.historyEvents = (db.data.historyEvents || []).filter((x) => x.userId !== userId);
      db.data.researchLedger = (db.data.researchLedger || []).filter((x) => x.userId !== userId);
      db.data.telegramLinkTokens = db.data.telegramLinkTokens.filter((x) => x.userId !== userId);
      db.data.chatJobs = (db.data.chatJobs || []).filter((j) => j.userId !== userId);
      db.data.bankrollEntries = (db.data.bankrollEntries || []).filter((e) => e.userId !== userId);
      db.data.trackingWatches = (db.data.trackingWatches || []).filter((x) => x.userId !== userId);
      db.data.trials = (db.data.trials || []).filter((x) => x.userId !== userId);
      db.data.referralEmails = (db.data.referralEmails || []).filter((x) => x.userId !== userId);
      const anonymisedId = `deleted-${createHash('sha256').update(userId).digest('hex').slice(0, 16)}`;
      for (const row of db.data.founding || []) {
        if (row.userId === userId) row.userId = anonymisedId;
      }
      for (const row of db.data.referrals || []) {
        if (row.userId === userId) {
          row.userId = anonymisedId;
          row.code = `DELETED-${createHash('sha256').update(row.code || userId).digest('hex').slice(0, 10).toUpperCase()}`;
          // Living friend identity stays in this retained accounting
          // row only, so a later refund can remove that friend's
          // referral days and a deferred earned reward can still land.
          // The deleted referrer cannot read this row through export.
          row.claimLog = (row.claimLog || []).map((entry) => ({
            ...entry,
            idempotencyKey: entry.idempotencyKey
              ? createHash('sha256').update(entry.idempotencyKey).digest('hex')
              : entry.idempotencyKey,
          }));
          row.claimedCode = null;
          row.claimedReferrerId = null;
          row.claimedAt = null;
          row.claimExpiresAt = null;
          row.claimStatus = null;
          row.rewardedReferrerId = null;
          row.rewardedPaidReference = null;
          if (row.rewardedIdempotencyKey) {
            row.rewardedIdempotencyKey = createHash('sha256')
              .update(row.rewardedIdempotencyKey).digest('hex');
          }
          continue;
        }
        row.claimedBy = (row.claimedBy || [])
          .map((id) => (id === userId ? anonymisedId : id));
        row.pendingBy = (row.pendingBy || []).filter((entry) => entry.userId !== userId);
        row.claimLog = (row.claimLog || []).map((entry) => entry.userId !== userId
          ? entry
          : { ...entry, userId: anonymisedId,
              idempotencyKey: entry.idempotencyKey
                ? createHash('sha256').update(entry.idempotencyKey).digest('hex')
                : entry.idempotencyKey });
        if (row.claimedReferrerId === userId) row.claimedReferrerId = null;
        if (row.rewardedReferrerId === userId) row.rewardedReferrerId = null;
      }
      for (const row of db.data.referrals || []) {
        row.pendingBy = (row.pendingBy || []).map((entry) => (
          entry.idempotencyKey && String(entry.idempotencyKey).includes(userId)
            ? { ...entry, idempotencyKey: createHash('sha256')
                .update(entry.idempotencyKey).digest('hex') }
            : entry));
        row.claimLog = (row.claimLog || []).map((entry) => (
          entry.idempotencyKey && String(entry.idempotencyKey).includes(userId)
            ? { ...entry, idempotencyKey: createHash('sha256')
                .update(entry.idempotencyKey).digest('hex') }
            : entry));
        if (row.rewardedIdempotencyKey
          && String(row.rewardedIdempotencyKey).includes(userId)) {
          row.rewardedIdempotencyKey = createHash('sha256')
            .update(row.rewardedIdempotencyKey).digest('hex');
        }
        if (row.claimedReferrerId === userId) row.claimedReferrerId = null;
        if (row.rewardedReferrerId === userId) row.rewardedReferrerId = null;
      }
      const scrubGrantIntent = (pending) => {
        if (!pending?.grantIntent) return pending;
        const scrubPlan = (plan) => plan ? { ...plan,
          userId: plan.userId === userId ? anonymisedId : plan.userId,
          idempotencyKey: plan.idempotencyKey
            ? createHash('sha256').update(plan.idempotencyKey).digest('hex')
            : plan.idempotencyKey } : plan;
        return { ...pending, grantIntent: { ...pending.grantIntent,
          friend: scrubPlan(pending.grantIntent.friend),
          referrer: scrubPlan(pending.grantIntent.referrer) } };
      };
      for (const row of db.data.referrals || []) {
        row.pendingBy = (row.pendingBy || []).map(scrubGrantIntent);
        row.referralReversals = (row.referralReversals || []).map((reversal) => ({
          ...reversal,
          pending: reversal.pending ? { ...scrubGrantIntent(reversal.pending),
            userId: reversal.pending.userId === userId ? anonymisedId : reversal.pending.userId,
            idempotencyKey: reversal.pending.idempotencyKey
              ? createHash('sha256').update(reversal.pending.idempotencyKey).digest('hex')
              : reversal.pending.idempotencyKey } : reversal.pending,
        }));
      }
      // Code Hub: own entries go, own reports come off other rows
      // with counts kept honest. Purge remembers ids so the disk
      // merge cannot resurrect them (B46).
      if (db.purgeCodeHubEntries) db.purgeCodeHubEntries(userId);
      else db.data.codeHubEntries = (db.data.codeHubEntries || [])
        .filter((e) => e.submitterId !== userId);
      for (const entry of db.data.codeHubEntries || []) {
        const before = (entry.reports || []).length;
        entry.reports = (entry.reports || []).filter((r) => r.reporterId !== userId);
        if (entry.reports.length !== before) {
          entry.reportCount = entry.reports.length;
          entry.activeReportCount = entry.reports.filter((r) => r.active).length;
          if (entry.status === 'reported' && entry.activeReportCount === 0) {
            entry.status = 'visible'; entry.moderation = 'unreviewed';
          }
        }
      }
      const stores = privacyStores ? privacyStores() : {};
      if (db.purgeChallengeEntries) db.purgeChallengeEntries(userId);
      else db.data.challengeEntries = (db.data.challengeEntries || [])
        .filter((x) => x.userId !== userId);
      stores.loyalty?.eraseUser?.(userId);
      stores.apiKeys?.eraseUser?.(userId);
      stores.pushStore?.eraseUser?.(userId);
      // SEC-015: the billing store is erased in the same request,
      // not left behind with a live entitlement.
      const billingErase = stores.billing?.eraseUser
        ? stores.billing.eraseUser(userId) : null;
      if (db.purgeSupportThreads) db.purgeSupportThreads(userId);
      else db.data.supportThreads = (db.data.supportThreads || []).filter((t) => t.userId !== userId);
      db.data.telegramLinks = (db.data.telegramLinks || []).filter((l) => l.userId !== userId);
      db.data.telegramLinkCodes = (db.data.telegramLinkCodes || []).filter((c) => c.userId !== userId);
      db.data.telegramLinkAttempts = (db.data.telegramLinkAttempts || [])
        .filter((a) => a.telegramUserId !== String(user.telegramId));
      // Audit survives anonymised: action and time stay, identity goes.
      for (const row of db.data.audit) {
        if (!row.detail) continue;
        if (row.detail.userId === userId) { row.detail = {}; continue; }
        for (const [key, value] of Object.entries(row.detail)) {
          if (value === userId) delete row.detail[key];
          else if (key === 'idempotencyKey' && String(value).includes(userId)) {
            row.detail[key] = `deleted-${createHash('sha256').update(String(value)).digest('hex').slice(0, 24)}`;
          }
        }
      }
      db.audit('dashboard.account_deleted', {}, t);
      db.save();
      // Deletion receipt: what went, what is retained and why, and
      // the provider step this code cannot do itself. Clerk holds
      // the sign-in identity; deleting or disabling it there needs
      // the provider admin route with Peter-held credentials, so
      // it is named here instead of claimed. The tombstones above
      // stop a rejoin resetting trial or exclusion meanwhile.
      const receipt = {
        reference: dsr.id,
        deletedAt: new Date(t).toISOString(),
        retained: [
          { recordClass: 'identity tombstone hashes',
            reason: 'Stops delete and rejoin resetting the one-time Free Trial or a self exclusion. Hash and flags only, no plain identifier.' },
          { recordClass: 'billing checkout rows, identity replaced',
            reason: 'Money records for reconciliation and dispute handling. Final retention period sits in the legal record.' },
          { recordClass: 'anonymised audit actions',
            reason: 'Action and time stay for integrity; identity is removed.' },
          { recordClass: 'anonymised referral accounting and founding cohort count',
            reason: 'Reward counts, reward times and paid references stay without plain identity so deletion cannot reset referral caps, founding cohort size or refund clawback.' },
        ],
        billing: billingErase,
        providerSteps: [
          'clerk: delete or disable the Clerk user through the provider admin route (credential held by Peter); not done by this request.',
          'neon: canonical store rows follow the same tombstone and retention rules when the store migration lands.',
        ],
      };
      return { ok: true, deleted: true, dsr, receipt,
        vendorDeletion: ['clerk:provider_step_required', 'neon:canonical_store_migration'] };
    },
  };
}
