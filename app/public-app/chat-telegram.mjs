// Shared chat and Telegram link service for the local beta. One store,
// one entitlement lookup, one quota counter and one history for web
// and Telegram, so parity is structural, not copied. Billing is
// checked before any AI call. Tier delay queues the job; the reply is
// produced only after the delay elapses. No live keys locally: the AI
// adapter returns an honest placeholder and this service labels it.
import { createHash, randomBytes, timingSafeEqual } from 'node:crypto';
import { getTierPolicy, enforceDelay } from '../backend/chat-tiers/index.js';
import { lagosDayKey } from './dashboard.mjs';
import { tombstoneFor } from './local-services.mjs';
import { queueView } from './refill2.mjs';
import { switchEngaged } from '../support/src/kill-switches.mjs';
import { parseConvertCommand, createLocalTelegramConverter,
  formatConvertReply, convertUsage } from '../conversion/src/telegram-convert.js';

const PLACEHOLDER_REPLY = 'Local placeholder reply: no live Gemini key is configured in this local build, so no model answer was generated. Your billing, delay and quota checks passed for real.';
const hashCode = (code) => createHash('sha256').update(String(code)).digest('hex');
const sameHash = (a, b) => a.length === b.length && timingSafeEqual(Buffer.from(a), Buffer.from(b));

export function createChatTelegram({ db, payments, vendors, now = () => Date.now(), codeGenerator, promptFor = null, telegramConverter = null, killSwitchPath = null } = {}) {
  // CP-05: one local converter per service unless a test or a later
  // live adapter injects its own. Quota stays on the shared counter.
  const convertOnTelegram = telegramConverter || createLocalTelegramConverter();
  db.data.usage = db.data.usage || [];
  // Append-only chat quota ledger (DU refund rule). Events carry no
  // prompt, answer or secret text, only the closed reason codes.
  db.data.quotaLedger = db.data.quotaLedger || [];
  db.data.chatJobs = db.data.chatJobs || [];
  db.data.telegramLinks = db.data.telegramLinks || [];
  db.data.telegramLinkCodes = db.data.telegramLinkCodes || [];
  db.data.telegramLinkAttempts = db.data.telegramLinkAttempts || [];
  db.data.telegramUpdates = db.data.telegramUpdates || [];

  const usageFor = (userId, day = lagosDayKey(now())) => {
    let row = db.data.usage.find((x) => x.userId === userId && x.day === day);
    if (!row) { row = { userId, day, queries: 0, conversions: 0 }; db.data.usage.push(row); }
    return row;
  };
  // A refund that lands after Lagos midnight credits the new day
  // (queryRefunds), so effective use can sit one below the raw count
  // per refunded charge, never more. Same-day refunds decrement the
  // charge day directly and need no credit field.
  const effectiveQueries = (row) => row.queries - (row.queryRefunds || 0);
  const quotaView = (userId, tier) => {
    const policy = getTierPolicy(tier);
    const usage = usageFor(userId);
    const used = effectiveQueries(usage);
    return {
      queries: { used: Math.max(0, used), limit: policy.quotas.queriesPerDay, remaining: Math.max(0, policy.quotas.queriesPerDay - used) },
      conversions: { used: usage.conversions, limit: policy.quotas.conversionsPerDay, remaining: Math.max(0, policy.quotas.conversionsPerDay - usage.conversions) },
    };
  };
  // Exactly once: the job state transition is the compare-and-swap
  // (single writer local store), the ledger key is the replay guard.
  // Only the caller that flips charged to refunded appends the event
  // and moves the counter, in the same save as the job outcome.
  const refundOnce = (job, reason) => {
    if (!job || job.action !== 'chat' || job.quotaState !== 'charged' || !job.chargeKey) return false;
    const key = `refund:${job.chargeKey}`;
    job.quotaState = 'refunded';
    job.quotaRefundReason = reason;
    job.quotaRefundedAt = now();
    if (db.data.quotaLedger.some((e) => e.idempotencyKey === key)) return true;
    const day = lagosDayKey(now());
    if (day === job.chargeDay) {
      const row = usageFor(job.userId, day);
      row.queries = Math.max(0, row.queries - 1);
    } else {
      const row = usageFor(job.userId, day);
      row.queryRefunds = (row.queryRefunds || 0) + 1;
    }
    db.data.quotaLedger.push({
      userId: job.userId, kind: 'chat_query_refund', delta: 1,
      idempotencyKey: key, chargeKey: job.chargeKey, jobId: job.id,
      reason, day, chargeDay: job.chargeDay,
      tier: job.tier, allowance: job.chargeAllowance ?? null,
      createdAt: new Date(now()).toISOString(),
    });
    db.audit('chat.quota_refunded', { userId: job.userId, jobId: job.id, reason }, now());
    return true;
  };
  const settle = (job) => {
    if (job && job.action === 'chat' && job.quotaState === 'charged') job.quotaState = 'settled';
  };
  // Reconciler: terminal jobs still charged, plus processing jobs
  // past their lease. A job inside its lease is left alone. Running
  // it twice refunds once, by the same transition and key.
  const WORKER_LEASE_MS = 15 * 60 * 1000;
  function reconcileQuotaRefunds() {
    let refunded = 0;
    for (const job of db.data.chatJobs) {
      if (job.action !== 'chat' || job.quotaState !== 'charged') continue;
      if (job.status === 'cancelled') { if (refundOnce(job, 'surface_stopped')) refunded += 1; }
      else if (job.status === 'answered' && job.aiMode === 'vendor-error') {
        if (refundOnce(job, 'vendor_error')) refunded += 1;
      } else if (job.status === 'processing'
        && now() - (job.processingStartedAt || job.enqueuedAt || 0) > WORKER_LEASE_MS) {
        job.status = 'failed';
        if (refundOnce(job, 'worker_lost')) refunded += 1;
      }
    }
    if (refunded) db.save();
    return refunded;
  }
  const publicJob = (job) => ({
    ok: true, jobId: job.id, status: job.status, tier: job.tier, action: job.action,
    channel: job.channel, waitMs: Math.max(0, job.releaseAt - now()),
    releaseAt: new Date(job.releaseAt).toISOString(),
    reply: job.reply, cancelReason: job.cancelReason ?? null,
    aiMode: job.aiMode, aiProvider: job.aiProvider,
    aiModel: job.aiModel ?? null, aiStatus: job.aiStatus ?? null, aiError: job.aiError ?? null,
    aiThinkingLevel: job.aiThinkingLevel ?? null,
    aiFallback: Boolean(job.aiFallback), aiReceipt: job.aiReceipt ?? null,
    quotaRefund: job.quotaState === 'refunded'
      ? { refunded: true, reason: job.quotaRefundReason || null }
      : { refunded: false, reason: null },
    quota: quotaView(job.userId, job.tier),
    queue: queueView(job, db.data.chatJobs, now()),
  });

  async function processDue() {
    for (const job of db.data.chatJobs) {
      if (job.status !== 'queued') continue;
      // Owner state is rechecked at release, not only at enqueue:
      // exclusion or deletion after queueing cancels the job before
      // any AI call; pause skips it until the account is active.
      const owner = db.data.users.find((u) => u.id === job.userId) || null;
      if (!owner || owner.excluded) {
        job.status = 'cancelled'; job.reply = null;
        job.aiMode = 'not-called'; job.aiProvider = null;
        job.aiModel = null; job.aiStatus = null; job.aiError = null;
        job.aiThinkingLevel = null; job.aiFallback = false; job.aiReceipt = null;
        job.cancelledAt = now();
        refundOnce(job, 'surface_stopped');
        db.audit('chat.cancelled', { userId: job.userId, jobId: job.id, channel: job.channel }, now());
        continue;
      }
      if (owner.paused || job.releaseAt > now()) continue;
      // Kill switch rechecked at release: engaged after queueing
      // still stops the AI call. Quota was charged at enqueue, so
      // the charged query is refunded once, the same refundOnce
      // path every other no-answer outcome uses.
      if (switchEngaged(killSwitchPath, 'feature:llm-chat')) {
        job.status = 'cancelled'; job.reply = null;
        job.cancelReason = 'surface_stopped';
        job.aiMode = 'not-called'; job.aiProvider = null;
        job.aiModel = null; job.aiStatus = null; job.aiError = null;
        job.aiThinkingLevel = null; job.aiFallback = false; job.aiReceipt = null;
        job.cancelledAt = now();
        refundOnce(job, 'surface_stopped');
        db.audit('chat.cancelled', { userId: job.userId, jobId: job.id, channel: job.channel, reason: 'surface_stopped' }, now());
        continue;
      }
      job.status = 'processing';
      job.processingStartedAt = now();
      try {
        // Grounded prompt from the caller (tier-fenced board bundle);
        // the raw message alone would lose main-side grounding.
        const prompt = promptFor ? promptFor(job.tier, job.message) : job.message;
        const ai = await vendors.ai.chat({ prompt });
        job.aiMode = ai.mode; job.aiProvider = ai.provider || null;
        job.aiModel = ai.model ?? null;
        job.aiStatus = ai.status ?? null;
        job.aiError = ai.error ?? null;
        job.aiThinkingLevel = ai.thinkingLevel ?? null;
        job.aiFallback = Boolean(ai.fallback);
        job.aiReceipt = ai.receipt ?? null;
        // A vendor error is never masked as the placeholder reply.
        // No usable answer means the chat charge is refunded once.
        // The local placeholder is a settled local answer, and a
        // fallback answer settles too: one charge covers all tries.
        const usable = typeof ai.reply === 'string' && ai.reply.trim().length > 0;
        if (usable) {
          job.reply = ai.reply;
          settle(job);
        } else if (ai.mode === 'local-placeholder') {
          job.reply = PLACEHOLDER_REPLY;
          settle(job);
        } else {
          const stopped = /stopped|kill|disabled/i.test(String(ai.error || ai.reason || ''));
          const reason = ai.mode === 'vendor-error'
            ? (stopped ? 'providers_stopped' : 'vendor_error')
            : 'empty_answer';
          const refunded = refundOnce(job, reason);
          job.reply = 'The AI provider could not be reached. No answer was generated. '
            + (refunded ? 'Your chat query was returned. ' : '')
            + 'Please try again.';
        }
      } catch (e) {
        await vendors.errors.capture(e, { route: 'chat', jobId: job.id });
        job.aiMode = 'vendor-error'; job.aiProvider = null; job.aiModel = null;
        job.aiThinkingLevel = null; job.aiFallback = false; job.aiReceipt = null;
        job.aiStatus = Number(String(e?.message || '').match(/vendor_http_(\d+)/)?.[1]) || null;
        job.aiError = e?.message || 'vendor_error';
        const timedOut = /timeout|timed out|abort/i.test(String(e?.message || e?.name || ''));
        const refunded = refundOnce(job, timedOut ? 'vendor_timeout' : 'vendor_error');
        job.reply = 'The AI provider could not be reached. No answer was generated. '
          + (refunded ? 'Your chat query was returned. ' : '')
          + 'Please try again.';
      }
      job.status = 'answered'; job.answeredAt = now();
      db.audit('chat.answered', { userId: job.userId, jobId: job.id, channel: job.channel,
        aiProvider: job.aiProvider, aiModel: job.aiModel,
        aiThinkingLevel: job.aiThinkingLevel, aiFallback: job.aiFallback,
        aiReceipt: job.aiReceipt }, now());
    }
    db.save();
  }

  // Billing first, then capability, then quota, then delay queue.
  // The AI adapter is unreachable from every rejection path.
  async function submitChat({ userId, message, action = 'chat', channel = 'web' } = {}) {
    const user = userId ? db.data.users.find((u) => u.id === userId) : null;
    const entitlement = user ? payments.entitlementFor(userId) : null;
    const tier = entitlement ? entitlement.tier : 'free-trial';
    const reject = (reason) => ({ ok: false, reason, tier, entitled: Boolean(entitlement), status: 'rejected', reply: null, aiMode: 'not-called', aiProvider: null, aiModel: null, aiStatus: null, aiError: null, aiThinkingLevel: null, aiFallback: false, aiReceipt: null, quota: user ? quotaView(userId, tier) : null });
    if (!userId) return reject('auth_required');
    // Responsible betting and deletion reach every channel: a paused,
    // self-excluded or deleted account never chats or spends quota,
    // on Telegram exactly as on web.
    if (!user) return reject('account_not_found');
    if (user.excluded) return reject('account_self_excluded');
    if (user.paused) return reject('account_paused');
    if (!['chat', 'convert'].includes(action)) return reject('unknown_action');
    if (typeof message !== 'string' || !message.trim()) return reject('message_required');
    const policy = getTierPolicy(tier);
    if (!policy.chat.enabled) return reject('tier_no_chat');
    if (!entitlement) return reject('billing_not_verified');
    if (action === 'convert' && !policy.capabilities.convert) return reject('capability_not_in_tier');
    // Kill switch before the quota increment, so web and Telegram
    // stop together and neither charges. Convert action is a chat
    // surface action here; conversion posts gate in the server.
    if (switchEngaged(killSwitchPath, 'feature:llm-chat')) return reject('surface_stopped');
    const usage = usageFor(userId);
    const kind = action === 'convert' ? 'conversions' : 'queries';
    const limit = action === 'convert' ? policy.quotas.conversionsPerDay : policy.quotas.queriesPerDay;
    const usedNow = action === 'convert' ? usage.conversions : effectiveQueries(usage);
    if (usedNow >= limit) return reject('quota_exceeded');
    const t = now();
    const gate = enforceDelay({ tier, action: 'chat', enqueuedAtMs: t, nowMs: t });
    const jobId = `job_${randomBytes(8).toString('hex')}`;
    usage[kind] += 1; // charged at enqueue; conversions charge on any attempt
    // Chat charge event, snapshot of tier and allowance at charge
    // time. The job carries the key so a refund links back exactly.
    const chargeKey = action === 'chat' ? `chat:${userId}:${jobId}` : null;
    if (chargeKey && !db.data.quotaLedger.some((e) => e.idempotencyKey === chargeKey)) {
      db.data.quotaLedger.push({
        userId, kind: 'chat_query', delta: -1, idempotencyKey: chargeKey,
        jobId, reason: null, day: usage.day, chargeDay: usage.day,
        tier, allowance: limit, createdAt: new Date(t).toISOString(),
      });
    }
    // Dashboard history reads historyEvents; record the same event
    // dashboard.recordUsage writes, without double-charging usage.
    db.data.historyEvents = db.data.historyEvents || [];
    db.data.historyEvents.push({ userId, kind: action === 'convert' ? 'conversion' : 'query',
      detail: { channel, action }, at: new Date(now()).toISOString() });
    const job = {
      id: jobId, userId, tier, action, channel,
      message: message.slice(0, 4000), enqueuedAt: t,
      chargeKey, chargeDay: usage.day, chargeAllowance: limit,
      quotaState: action === 'chat' ? 'charged' : null,
      quotaRefundReason: null,
      releaseAt: gate.releaseAtMs, status: 'queued', reply: null,
      aiMode: 'not-called', aiProvider: null, aiModel: null, aiStatus: null, aiError: null,
      aiThinkingLevel: null, aiFallback: false, aiReceipt: null,
    };
    db.data.chatJobs.push(job);
    db.audit('chat.queued', { userId, jobId: job.id, channel, action }, t);
    db.save();
    await processDue();
    return { ...publicJob(job), entitled: true, gate };
  }

  async function jobStatus(userId, jobId) {
    await processDue();
    const job = db.data.chatJobs.find((j) => j.id === jobId && j.userId === userId);
    return job ? publicJob(job) : { ok: false, reason: 'not_found' };
  }

  const history = (userId) => db.data.chatJobs
    .filter((j) => j.userId === userId)
    .slice(-50)
    .map((j) => ({ jobId: j.id, channel: j.channel, action: j.action, message: j.message, status: j.status, reply: j.reply, at: new Date(j.enqueuedAt).toISOString() }));

  // --- Telegram link (Q55 link flow, local) ---
  const validTelegramId = (id) => (/^[1-9]\d*$/.test(String(id ?? '')) ? String(id) : null);
  // Legacy reconcile: auth redeem used to write user.telegramId only,
  // this service writes link rows. Materialise whichever side is
  // missing so dashboard, bot and export read one truth. A link row
  // wins a conflict; unlink clears both sides so nothing resurrects.
  function syncLegacy() {
    for (const user of db.data.users) {
      const row = db.data.telegramLinks.find((l) => l.userId === user.id);
      if (row) { user.telegramId = String(row.telegramUserId); continue; }
      const legacyId = validTelegramId(user.telegramId);
      if (legacyId && !db.data.telegramLinks.some((l) => String(l.telegramUserId) === legacyId)) {
        db.data.telegramLinks.push({ userId: user.id, telegramUserId: legacyId, handle: null, linkedAt: null });
      }
    }
  }
  syncLegacy();
  const linkForUser = (userId) => { syncLegacy(); return db.data.telegramLinks.find((l) => l.userId === userId) || null; };
  const linkForTelegram = (telegramUserId) => { syncLegacy(); return db.data.telegramLinks.find((l) => String(l.telegramUserId) === String(telegramUserId)) || null; };
  const pruneCodes = () => {
    db.data.telegramLinkCodes = db.data.telegramLinkCodes.filter((c) => now() <= c.expiresAt);
  };
  // Guessing lockout is per Telegram user, never per code: five wrong
  // guesses in 10 minutes lock that Telegram account for 10 minutes.
  // Nobody else pending code is touched.
  const attemptRow = (telegramUserId) => {
    db.data.telegramLinkAttempts = db.data.telegramLinkAttempts.filter(
      (a) => now() - a.firstAt < 10 * 60e3 || a.lockedUntil > now());
    return db.data.telegramLinkAttempts.find((a) => a.telegramUserId === telegramUserId) || null;
  };
  function recordLinkFailure(telegramUserId) {
    let row = attemptRow(telegramUserId);
    if (!row) {
      row = { telegramUserId, failures: 0, firstAt: now(), lockedUntil: 0 };
      db.data.telegramLinkAttempts.push(row);
    }
    row.failures += 1;
    if (row.failures >= 5) row.lockedUntil = now() + 10 * 60e3;
  }

  function linkStart(userId) {
    const owner = db.data.users.find((u) => u.id === userId) || null;
    if (!owner) return { ok: false, reason: 'account_not_found' };
    if (owner.excluded) return { ok: false, reason: 'account_self_excluded' };
    if (owner.paused) return { ok: false, reason: 'account_paused' };
    const existing = linkForUser(userId);
    if (existing) return { ok: false, reason: 'already_linked', telegram: { linked: true, handle: existing.handle } };
    pruneCodes();
    db.data.telegramLinkCodes = db.data.telegramLinkCodes.filter((c) => c.userId !== userId);
    // A code hash must be unique among pending codes, or confirming
    // it could link the wrong account. Regenerate on collision.
    let code = null;
    for (let i = 0; i < 20 && !code; i++) {
      const candidate = codeGenerator
        ? String(codeGenerator())
        : String(100000 + (randomBytes(3).readUIntBE(0, 3) % 900000));
      if (!db.data.telegramLinkCodes.some((c) => sameHash(c.codeHash, hashCode(candidate)))) code = candidate;
    }
    if (!code) return { ok: false, reason: 'link_code_unavailable' };
    const expiresAt = now() + 10 * 60e3;
    db.data.telegramLinkCodes.push({ userId, codeHash: hashCode(code), expiresAt, attempts: 0 });
    db.audit('telegram.link_started', { userId }, now());
    db.save();
    return {
      ok: true, linkCode: code, expiresAt: new Date(expiresAt).toISOString(),
      steps: ['Open the GOAT AI bot in Telegram.', `Send /link ${code} within 10 minutes.`, 'The bot confirms your account, plan and quotas.'],
      note: 'Local beta: the bot is simulated locally until a bot token is set through Secure Vault at deploy.',
    };
  }

  function identityText(userId) {
    const user = db.data.users.find((u) => u.id === userId) || null;
    const entitlement = payments.entitlementFor(userId);
    const tier = entitlement ? entitlement.tier : 'free-trial';
    const q = quotaView(userId, tier);
    return { user, tier, displayName: getTierPolicy(tier).displayName, quota: q };
  }

  function linkConfirm({ code, telegramUserId, handle } = {}) {
    const tgId = validTelegramId(telegramUserId);
    if (!tgId) return { ok: false, reason: 'missing_telegram_id' };
    const locked = attemptRow(tgId);
    if (locked && locked.lockedUntil > now()) {
      return { ok: false, reason: 'link_code_locked', retryAfterMs: locked.lockedUntil - now() };
    }
    const given = hashCode(code || '');
    const expiredMatch = db.data.telegramLinkCodes.some(
      (c) => now() > c.expiresAt && sameHash(c.codeHash, given));
    pruneCodes();
    const pending = db.data.telegramLinkCodes.find((c) => sameHash(c.codeHash, given));
    if (!pending) {
      if (!expiredMatch) recordLinkFailure(tgId);
      db.save();
      return { ok: false, reason: 'link_code_not_recognised_or_expired' };
    }
    const owner = db.data.users.find((u) => u.id === pending.userId) || null;
    if (!owner || owner.excluded) {
      db.data.telegramLinkCodes = db.data.telegramLinkCodes.filter((c) => c !== pending);
      db.save();
      return { ok: false, reason: owner ? 'account_self_excluded' : 'link_code_not_recognised_or_expired' };
    }
    if (owner.paused) return { ok: false, reason: 'account_paused' };
    // SEC-015: a Telegram identity deleted while self-excluded
    // stays excluded under a fresh web account, and a deleted
    // trial identity cannot start a second trial after relinking.
    const tomb = tombstoneFor(db, 'telegram', tgId);
    if (tomb?.excluded) return { ok: false, reason: 'account_self_excluded' };
    if (tomb?.trialUsed) owner.trialUsedBeforeDeletion = true;
    const other = linkForTelegram(tgId);
    if (other && other.userId !== pending.userId) return { ok: false, reason: 'telegram_already_linked_to_different_account' };
    const mine = linkForUser(pending.userId);
    if (mine && String(mine.telegramUserId) !== tgId) return { ok: false, reason: 'account_already_linked_to_different_telegram' };
    db.data.telegramLinkCodes = db.data.telegramLinkCodes.filter((c) => c !== pending);
    db.data.telegramLinkAttempts = db.data.telegramLinkAttempts.filter((a) => a.telegramUserId !== tgId);
    const link = mine || { userId: pending.userId, telegramUserId: tgId, handle: handle ? `@${String(handle).replace(/^@/, '')}` : null, linkedAt: now() };
    if (!mine) db.data.telegramLinks.push(link);
    owner.telegramId = tgId;
    db.audit('telegram.linked', { userId: pending.userId }, now());
    db.save();
    const id = identityText(pending.userId);
    return { ok: true, userId: pending.userId, ...id, handle: link.handle };
  }

  function unlink(userId) {
    const before = db.data.telegramLinks.length;
    db.data.telegramLinks = db.data.telegramLinks.filter((l) => l.userId !== userId);
    const owner = db.data.users.find((u) => u.id === userId);
    if (owner) owner.telegramId = null;
    db.audit('telegram.unlinked', { userId }, now());
    db.save();
    return { ok: true, unlinked: db.data.telegramLinks.length < before };
  }

  function telegramStatus(userId) {
    const link = linkForUser(userId);
    return link
      ? { linked: true, handle: link.handle, linkedAt: link.linkedAt ? new Date(link.linkedAt).toISOString() : null }
      : { linked: false, handle: null };
  }

  // CP-05 Telegram converter. Bad input, an unknown or refused
  // target and a bare pasted code are refused before quota moves.
  // A real attempt charges the shared conversion counter first, so
  // failed and partial attempts count the same as on web.
  async function handleConvert(userId, body) {
    const parsed = parseConvertCommand(body);
    if (!parsed.ok) {
      const why = {
        usage: convertUsage(),
        unknown_bookmaker: 'That bookmaker is not on the supported list yet.\n' + convertUsage(),
        target_refused: 'Betway conversion is refused and no Betway link is offered, so there is no conversion to run for it.',
        target_is_source: 'SportyBet is the source slip. Pick a different target bookmaker.',
        code_resolution_owed: 'A pasted booking code cannot be read back into legs yet. '
          + 'Send the legs instead, one per line as fixture | market | selection.',
        leg_format: 'Each leg needs three parts: fixture | market | selection, one leg per line.',
        too_many_legs: 'That slip has more than 50 legs. Split it and send each part on its own.',
      }[parsed.reason] || convertUsage();
      return `${why}\nNo conversion quota was used.`;
    }
    const entitlement = payments.entitlementFor(userId);
    const tier = entitlement ? entitlement.tier : 'free-trial';
    const policy = getTierPolicy(tier);
    if (!policy.capabilities.convert) {
      return 'Your plan does not include conversion. Subscribe on the web to convert here. '
        + 'No conversion quota was used.';
    }
    const usage = usageFor(userId);
    const limit = policy.quotas.conversionsPerDay;
    if (usage.conversions >= limit) {
      return `You have used your conversion quota for today (${limit} of ${limit}). `
        + 'It resets at Lagos midnight. See /account.';
    }
    usage.conversions += 1; // charged on any attempt, before it runs
    db.data.historyEvents = db.data.historyEvents || [];
    db.data.historyEvents.push({ userId, kind: 'conversion',
      detail: { channel: 'telegram', target: parsed.target, legs: parsed.legs.length },
      at: new Date(now()).toISOString() });
    db.audit('conversion.telegram', { userId, target: parsed.target, legs: parsed.legs.length }, now());
    db.save();
    const quotaLine = `${Math.max(0, limit - usage.conversions)} of ${limit} conversions left today.`;
    try {
      const result = await convertOnTelegram({ target: parsed.target, legs: parsed.legs, userId });
      return formatConvertReply(result, { quotaLine });
    } catch {
      return 'That conversion could not be completed. No code was minted. '
        + `Your conversion quota was charged for the attempt. ${quotaLine}`;
    }
  }

  // --- Bot text dispatch (Q96 parity: same service, same words) ---
  async function handleTelegramText({ telegramUserId, handle, text } = {}) {
    const body = String(text || '').trim();
    if (body.startsWith('/link')) {
      const code = body.split(/\s+/)[1] || '';
      const r = linkConfirm({ code, telegramUserId, handle });
      if (!r.ok) {
        if (r.reason === 'telegram_already_linked_to_different_account') {
          return 'This Telegram account is already linked to a different account. Unlink it there first, then try again.';
        }
        if (r.reason === 'link_code_locked') {
          return 'That link code was not recognised. Too many wrong attempts from this Telegram account, so linking is locked for 10 minutes. Wait, then start again from your web profile.';
        }
        return 'That link code was not recognised or has expired. Start again from your web profile and send the new code within 10 minutes.';
      }
      return `Linked. Account ${r.user.email}, plan ${r.displayName}. Same account, plan, quota and history on web and Telegram. ${r.quota.queries.remaining} of ${r.quota.queries.limit} queries left today. 18+ only.`;
    }
    const link = linkForTelegram(telegramUserId);
    if (body === '/start' || body === '/help') {
      return 'Welcome to GOAT AI. Link your web account first: open your web profile, start Telegram linking, then send /link CODE here. Commands: /convert, /account, /history, /unlink, /help. 18+ only. Analysis is not a promise of winnings.';
    }
    if (!link || !db.data.users.some((u) => u.id === link.userId)) {
      if (link) unlink(link.userId);
      return 'This Telegram account is not linked yet. Open your web profile, start Telegram linking, then send /link CODE here.';
    }
    if (body === '/unlink') { unlink(link.userId); return 'Unlinked. This Telegram account no longer has access to your GOAT AI account. You can relink any time from your web profile.'; }
    // Paused or self-excluded owners get no account, history, status
    // or chat reads here. Only /help and /unlink stay open.
    const owner = db.data.users.find((u) => u.id === link.userId);
    if (owner.excluded) return 'Your account is self-excluded, so account, history, status and chat are off here. No quota was used. Send /unlink to unlink this Telegram account, or /help for commands.';
    if (owner.paused) return 'Your account is paused, so account, history, status and chat are off here. No quota was used. Send /unlink to unlink this Telegram account, or /help for commands.';
    if (/^\/convert(@\w+)?(\s|$)/i.test(body)) return handleConvert(link.userId, body);
    if (body === '/account') {
      const id = identityText(link.userId);
      return `Account ${id.user.email}, plan ${id.displayName}. ${id.quota.queries.remaining} of ${id.quota.queries.limit} queries left today, ${id.quota.conversions.remaining} of ${id.quota.conversions.limit} conversions left. Resets at Lagos midnight.`;
    }
    if (body === '/history') {
      const rows = history(link.userId).slice(-5);
      return rows.length ? rows.map((r) => `[${r.channel}] ${r.message}`).join('\n') : 'No chat history yet.';
    }
    if (body.startsWith('/status')) {
      const st = await jobStatus(link.userId, body.split(/\s+/)[1] || '');
      if (!st.ok) return 'That job was not found on your account.';
      return st.status === 'answered' ? st.reply : `Still queued. Your plan delay releases it in ${Math.ceil(st.waitMs / 1000)} seconds. Send /status ${st.jobId} again after that.`;
    }
    const r = await submitChat({ userId: link.userId, message: body, channel: 'telegram' });
    if (!r.ok) {
      if (r.reason === 'quota_exceeded') return 'You have reached your plan quota for today. It resets at Lagos midnight. See /account.';
      if (r.reason === 'tier_no_chat') return 'Free Trial has no chat. Subscribe on the web to chat here. See /account.';
      if (r.reason === 'account_paused') return 'Your account is paused, so chat is off here too. No quota was used.';
      if (r.reason === 'account_self_excluded') return 'Your account is self-excluded, so chat is off here too. No quota was used.';
      return 'Chat is not available on your account right now. See /account.';
    }
    if (r.status === 'answered') return r.reply;
    return `Queued. Your plan delay is ${Math.ceil(r.waitMs / 1000)} seconds. Send /status ${r.jobId} after that for your answer.`;
  }

  // --- Webhook (Q67, local): secret, dedupe, kill switch upstream ---
  async function handleWebhookUpdate(update) {
    const updateId = update?.update_id;
    if (!Number.isInteger(updateId)) return { status: 400, action: 'rejected-no-update-id' };
    if (db.data.telegramUpdates.includes(updateId)) return { status: 200, action: 'duplicate-ignored', updateId };
    db.data.telegramUpdates.push(updateId);
    if (db.data.telegramUpdates.length > 10000) db.data.telegramUpdates.splice(0, db.data.telegramUpdates.length - 10000);
    db.save();
    const msg = update.message || {};
    const reply = await handleTelegramText({
      telegramUserId: msg.from?.id, handle: msg.from?.username, text: msg.text || '',
    });
    // chatId rides back so the sender replies in the same chat,
    // group included (CP-05), never only in a private chat.
    return { status: 200, action: 'handled', updateId, chatId: msg.chat?.id ?? null, reply };
  }

  reconcileQuotaRefunds(); // startup sweep for charged terminal jobs
  return { submitChat, jobStatus, history, processDue, quotaView, reconcileQuotaRefunds, linkStart, linkConfirm, unlink, telegramStatus, handleTelegramText, handleWebhookUpdate };
}
