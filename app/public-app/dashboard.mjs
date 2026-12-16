// User dashboard service (PRD 8.2), local beta. Reads the same local
// database placeholder that auth and payments use. Board feed is not
// wired yet, so reports, slip codes and Feeling Lucky return an honest
// empty placeholder. No invented picks, codes or wins, ever.
import { getTierPolicy } from '../backend/chat-tiers/index.js';

// Lagos is UTC+1 year round. Next midnight Lagos as ISO string.
export function nextLagosMidnight(nowMs) {
  const lagos = new Date(nowMs + 3600e3);
  const next = Date.UTC(lagos.getUTCFullYear(), lagos.getUTCMonth(), lagos.getUTCDate() + 1) - 3600e3;
  return new Date(next).toISOString();
}
export function lagosDayKey(nowMs) {
  return new Date(nowMs + 3600e3).toISOString().slice(0, 10);
}

export function createDashboard({ db, payments, now = () => Date.now() } = {}) {
  const findUser = (id) => db.data.users.find((u) => u.id === id) || null;
  const usageFor = (userId) => {
    db.data.usage = db.data.usage || [];
    const day = lagosDayKey(now());
    let row = db.data.usage.find((x) => x.userId === userId && x.day === day);
    if (!row) { row = { userId, day, queries: 0, conversions: 0 }; db.data.usage.push(row); }
    return row;
  };
  return {
    recordUsage(userId, kind) {
      if (!userId) return null;
      const row = usageFor(userId);
      if (kind === 'query') row.queries += 1;
      if (kind === 'conversion') row.conversions += 1;
      db.save();
      return row;
    },
    get(userId) {
      const user = findUser(userId);
      if (!user) return null;
      const entitlement = payments.entitlementFor(userId);
      const tier = entitlement ? entitlement.tier : 'free-trial';
      const policy = getTierPolicy(tier);
      const usage = usageFor(userId);
      const meter = (used, limit) => ({ used, limit, remaining: Math.max(0, limit - used), resetsAt: nextLagosMidnight(now()) });
      return {
        profile: {
          id: user.id, email: user.email, createdAt: user.createdAt,
          displayName: user.displayName || '', ageDeclared18: true,
        },
        subscription: {
          tier, displayName: policy.displayName, entitlement,
          chat: policy.chat, support: policy.support,
          meters: {
            queries: meter(usage.queries, policy.quotas.queriesPerDay),
            conversions: meter(usage.conversions, policy.quotas.conversionsPerDay),
          },
        },
        // Board feed plugs in at deploy. Until then: honest empty state.
        reports: { status: 'board_feed_local', endpoint: '/api/board', note: 'Daily report and slip codes load from the local board feed by tier. Empty slips stay empty.' },
        slips: [],
        feelingLucky: { status: 'placeholder', available: false, note: 'Feeling Lucky follows the morning board once daily. It appears here when the board feed is wired.' },
        history: {
          checkouts: db.data.checkouts.filter((c) => c.userId === userId),
          audit: db.data.audit.filter((a) => a.detail && a.detail.userId === userId),
        },
        telegram: (() => { const l = (db.data.telegramLinks || []).find((x) => x.userId === userId); return l ? { linked: true, handle: l.handle, linkedAt: new Date(l.linkedAt).toISOString() } : { linked: false, handle: null }; })(),
        chatHistory: (db.data.chatJobs || []).filter((j) => j.userId === userId).slice(-20).map((j) => ({ jobId: j.id, channel: j.channel, message: j.message, status: j.status, reply: j.reply, at: new Date(j.enqueuedAt).toISOString() })),
        settings: user.settings || { notifications: true, dailySpendLimitNaira: null },
        responsibleBetting: { paused: Boolean(user.paused), selfExcluded: Boolean(user.excluded) },
        help: {
          supportWindow: policy.support,
          routes: ['In-app chat by tier', 'Email support (Resend at deploy)', 'Telegram linked account, same plan and quota'],
          note: 'Support drafts are prepared for human send. 18+. T & C apply.',
        },
      };
    },
    updateSettings(userId, { displayName, notifications, dailySpendLimitNaira } = {}) {
      const user = findUser(userId);
      if (!user) return { ok: false, reason: 'user_not_found' };
      if (displayName !== undefined) {
        if (typeof displayName !== 'string' || displayName.length > 80) return { ok: false, reason: 'invalid_display_name' };
        user.displayName = displayName.trim();
      }
      user.settings = user.settings || { notifications: true, dailySpendLimitNaira: null };
      if (notifications !== undefined) user.settings.notifications = Boolean(notifications);
      if (dailySpendLimitNaira !== undefined) {
        if (dailySpendLimitNaira !== null && (!Number.isFinite(dailySpendLimitNaira) || dailySpendLimitNaira < 0)) {
          return { ok: false, reason: 'invalid_limit' };
        }
        user.settings.dailySpendLimitNaira = dailySpendLimitNaira;
      }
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
      const { password, ...safeUser } = user;
      return {
        exportedAt: new Date(now()).toISOString(),
        user: safeUser,
        entitlement: payments.entitlementFor(userId),
        checkouts: db.data.checkouts.filter((c) => c.userId === userId),
        usage: (db.data.usage || []).filter((x) => x.userId === userId),
        audit: db.data.audit.filter((a) => a.detail && a.detail.userId === userId),
      };
    },
    deleteAccount(userId) {
      const user = findUser(userId);
      if (!user) return { ok: false, reason: 'user_not_found' };
      db.data.users = db.data.users.filter((u) => u.id !== userId);
      db.data.sessions = db.data.sessions.filter((s) => s.userId !== userId);
      db.data.entitlements = db.data.entitlements.filter((e) => e.userId !== userId);
      db.audit('dashboard.account_deleted', { userId }, now());
      db.save();
      return { ok: true, deleted: true };
    },
  };
}
