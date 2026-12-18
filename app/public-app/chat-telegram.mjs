// Shared chat, Telegram and WhatsApp link service for the local beta.
// One store, one entitlement lookup, one quota counter and one
// history for web and both bot channels, so parity is structural,
// not copied. Billing is
// checked before any AI call. Tier delay queues the job; the reply is
// produced only after the delay elapses. No live keys locally: the AI
// adapter returns an honest placeholder and this service labels it.
import { createHash, randomBytes, timingSafeEqual } from 'node:crypto';
import { getTierPolicy, enforceDelay } from '../backend/chat-tiers/index.js';
import { lagosDayKey } from './dashboard.mjs';
import { queueView } from './refill2.mjs';
import { parseConvertCommand, createLocalTelegramConverter,
  formatConvertReply, convertUsage } from '../conversion/src/telegram-convert.js';

const PLACEHOLDER_REPLY = 'Local placeholder reply: no live Gemini key is configured in this local build, so no model answer was generated. Your billing, delay and quota checks passed for real.';
const hashCode = (code) => createHash('sha256').update(String(code)).digest('hex');
const sameHash = (a, b) => a.length === b.length && timingSafeEqual(Buffer.from(a), Buffer.from(b));

export function createChatTelegram({ db, payments, vendors, now = () => Date.now(), codeGenerator, promptFor = null, telegramConverter = null, boardFor = null, tracking = null } = {}) {
  // CP-05: one local converter per service unless a test or a later
  // live adapter injects its own. Quota stays on the shared counter.
  const convertOnTelegram = telegramConverter || createLocalTelegramConverter();
  db.data.usage = db.data.usage || [];
  db.data.chatJobs = db.data.chatJobs || [];
  db.data.telegramLinks = db.data.telegramLinks || [];
  db.data.telegramLinkCodes = db.data.telegramLinkCodes || [];
  db.data.telegramLinkAttempts = db.data.telegramLinkAttempts || [];
  db.data.telegramUpdates = db.data.telegramUpdates || [];
  db.data.whatsappLinks = db.data.whatsappLinks || [];
  db.data.whatsappLinkCodes = db.data.whatsappLinkCodes || [];
  db.data.whatsappLinkAttempts = db.data.whatsappLinkAttempts || [];
  db.data.whatsappUpdates = db.data.whatsappUpdates || [];

  const usageFor = (userId) => {
    const day = lagosDayKey(now());
    let row = db.data.usage.find((x) => x.userId === userId && x.day === day);
    if (!row) { row = { userId, day, queries: 0, conversions: 0 }; db.data.usage.push(row); }
    return row;
  };
  const quotaView = (userId, tier) => {
    const policy = getTierPolicy(tier);
    const usage = usageFor(userId);
    return {
      queries: { used: usage.queries, limit: policy.quotas.queriesPerDay, remaining: Math.max(0, policy.quotas.queriesPerDay - usage.queries) },
      conversions: { used: usage.conversions, limit: policy.quotas.conversionsPerDay, remaining: Math.max(0, policy.quotas.conversionsPerDay - usage.conversions) },
    };
  };
  const publicJob = (job) => ({
    ok: true, jobId: job.id, status: job.status, tier: job.tier, action: job.action,
    channel: job.channel, waitMs: Math.max(0, job.releaseAt - now()),
    releaseAt: new Date(job.releaseAt).toISOString(),
    reply: job.reply, aiMode: job.aiMode, aiProvider: job.aiProvider,
    aiModel: job.aiModel ?? null, aiStatus: job.aiStatus ?? null, aiError: job.aiError ?? null,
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
        job.cancelledAt = now();
        db.audit('chat.cancelled', { userId: job.userId, jobId: job.id, channel: job.channel }, now());
        continue;
      }
      if (owner.paused || job.releaseAt > now()) continue;
      job.status = 'processing';
      try {
        // Grounded prompt from the caller (tier-fenced board bundle);
        // the raw message alone would lose main-side grounding.
        const prompt = promptFor ? promptFor(job.tier, job.message) : job.message;
        const ai = await vendors.ai.chat({ prompt });
        job.aiMode = ai.mode; job.aiProvider = ai.provider || null;
        job.aiModel = ai.model ?? null;
        job.aiStatus = ai.status ?? null;
        job.aiError = ai.error ?? null;
        // A vendor error is never masked as the placeholder reply.
        job.reply = ai.reply || (ai.mode === 'vendor-error'
          ? 'The AI provider could not be reached. No answer was generated. Please try again.'
          : PLACEHOLDER_REPLY);
      } catch (e) {
        await vendors.errors.capture(e, { route: 'chat', jobId: job.id });
        job.aiMode = 'vendor-error'; job.aiProvider = null; job.aiModel = null;
        job.aiStatus = Number(String(e?.message || '').match(/vendor_http_(\d+)/)?.[1]) || null;
        job.aiError = e?.message || 'vendor_error';
        job.reply = 'The AI provider could not be reached. No answer was generated. Please try again.';
      }
      job.status = 'answered'; job.answeredAt = now();
      db.audit('chat.answered', { userId: job.userId, jobId: job.id, channel: job.channel }, now());
    }
    db.save();
  }

  // Billing first, then capability, then quota, then delay queue.
  // The AI adapter is unreachable from every rejection path.
  async function submitChat({ userId, message, action = 'chat', channel = 'web' } = {}) {
    const user = userId ? db.data.users.find((u) => u.id === userId) : null;
    const entitlement = user ? payments.entitlementFor(userId) : null;
    const tier = entitlement ? entitlement.tier : 'free-trial';
    const reject = (reason) => ({ ok: false, reason, tier, entitled: Boolean(entitlement), status: 'rejected', reply: null, aiMode: 'not-called', aiProvider: null, aiModel: null, aiStatus: null, aiError: null, quota: user ? quotaView(userId, tier) : null });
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
    const usage = usageFor(userId);
    const kind = action === 'convert' ? 'conversions' : 'queries';
    const limit = action === 'convert' ? policy.quotas.conversionsPerDay : policy.quotas.queriesPerDay;
    if (usage[kind] >= limit) return reject('quota_exceeded');
    const t = now();
    const gate = enforceDelay({ tier, action: 'chat', enqueuedAtMs: t, nowMs: t });
    usage[kind] += 1; // charged at enqueue; conversions charge on any attempt
    // Dashboard history reads historyEvents; record the same event
    // dashboard.recordUsage writes, without double-charging usage.
    db.data.historyEvents = db.data.historyEvents || [];
    db.data.historyEvents.push({ userId, kind: action === 'convert' ? 'conversion' : 'query',
      detail: { channel, action }, at: new Date(now()).toISOString() });
    const job = {
      id: `job_${randomBytes(8).toString('hex')}`, userId, tier, action, channel,
      message: message.slice(0, 4000), enqueuedAt: t,
      releaseAt: gate.releaseAtMs, status: 'queued', reply: null,
      aiMode: 'not-called', aiProvider: null, aiModel: null, aiStatus: null, aiError: null,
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

  // CP-05 Telegram converter. Bad input, an unknown or link-only
  // target and a bare pasted code are refused before quota moves.
  // A real attempt charges the shared conversion counter first, so
  // failed and partial attempts count the same as on web.
  async function handleConvert(userId, body, channel = 'telegram') {
    const channelLabel = channel === 'whatsapp' ? 'WhatsApp' : 'Telegram';
    const parsed = parseConvertCommand(body);
    if (!parsed.ok) {
      const why = {
        usage: convertUsage(channelLabel),
        unknown_bookmaker: 'That bookmaker is not on the supported list yet.\n' + convertUsage(channelLabel),
        target_link_only: 'Betway is by link, so there is no conversion to run for it.',
        target_is_source: 'SportyBet is the source slip. Pick a different target bookmaker.',
        code_resolution_owed: 'A pasted booking code cannot be read back into legs yet. '
          + 'Send the legs instead, one per line as fixture | market | selection.',
        leg_format: 'Each leg needs three parts: fixture | market | selection, one leg per line.',
        too_many_legs: 'That slip has more than 50 legs. Split it and send each part on its own.',
      }[parsed.reason] || convertUsage(channelLabel);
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
      detail: { channel, target: parsed.target, legs: parsed.legs.length },
      at: new Date(now()).toISOString() });
    db.audit(`conversion.${channel}`, { userId, target: parsed.target, legs: parsed.legs.length }, now());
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

  // --- WhatsApp link (CP-29): same code discipline as Telegram ---
  // The full number is stored only in the link row, where a sender
  // needs it. Status, audit and dashboard views carry last four only.
  const validWhatsAppId = (id) => {
    const raw = String(id ?? '').trim();
    if (!raw || /[A-Za-z]/.test(raw)) return null;
    const digits = raw.replace(/\D/g, '');
    return /^[1-9]\d{6,14}$/.test(digits) ? digits : null;
  };
  const whatsappLinkForUser = (userId) =>
    db.data.whatsappLinks.find((l) => l.userId === userId) || null;
  const whatsappLinkForId = (whatsappId) => {
    const id = validWhatsAppId(whatsappId);
    return id ? db.data.whatsappLinks.find((l) => l.whatsappId === id) || null : null;
  };
  const pruneWhatsAppCodes = () => {
    db.data.whatsappLinkCodes = db.data.whatsappLinkCodes.filter((c) => now() <= c.expiresAt);
  };
  const whatsappAttemptRow = (whatsappId) => {
    db.data.whatsappLinkAttempts = db.data.whatsappLinkAttempts.filter(
      (a) => now() - a.firstAt < 10 * 60e3 || a.lockedUntil > now());
    return db.data.whatsappLinkAttempts.find((a) => a.whatsappId === whatsappId) || null;
  };
  function recordWhatsAppLinkFailure(whatsappId) {
    let row = whatsappAttemptRow(whatsappId);
    if (!row) {
      row = { whatsappId, failures: 0, firstAt: now(), lockedUntil: 0 };
      db.data.whatsappLinkAttempts.push(row);
    }
    row.failures += 1;
    if (row.failures >= 5) row.lockedUntil = now() + 10 * 60e3;
  }
  function whatsappStatus(userId) {
    const link = whatsappLinkForUser(userId);
    return link
      ? { linked: true, phoneLast4: link.whatsappId.slice(-4),
        linkedAt: link.linkedAt ? new Date(link.linkedAt).toISOString() : null }
      : { linked: false, phoneLast4: null };
  }
  function whatsappLinkStart(userId) {
    const owner = db.data.users.find((u) => u.id === userId) || null;
    if (!owner) return { ok: false, reason: 'account_not_found' };
    if (owner.excluded) return { ok: false, reason: 'account_self_excluded' };
    if (owner.paused) return { ok: false, reason: 'account_paused' };
    if (whatsappLinkForUser(userId)) {
      return { ok: false, reason: 'already_linked', whatsapp: whatsappStatus(userId) };
    }
    pruneWhatsAppCodes();
    db.data.whatsappLinkCodes = db.data.whatsappLinkCodes.filter((c) => c.userId !== userId);
    let code = null;
    for (let i = 0; i < 20 && !code; i++) {
      const candidate = codeGenerator
        ? String(codeGenerator())
        : String(100000 + (randomBytes(3).readUIntBE(0, 3) % 900000));
      if (!db.data.whatsappLinkCodes.some((c) => sameHash(c.codeHash, hashCode(candidate)))) {
        code = candidate;
      }
    }
    if (!code) return { ok: false, reason: 'link_code_unavailable' };
    const expiresAt = now() + 10 * 60e3;
    db.data.whatsappLinkCodes.push({ userId, codeHash: hashCode(code), expiresAt, attempts: 0 });
    db.audit('whatsapp.link_started', { userId }, now());
    db.save();
    return {
      ok: true, linkCode: code, expiresAt: new Date(expiresAt).toISOString(),
      steps: ['Open WhatsApp.', `Send /link ${code} within 10 minutes.`,
        'The bot confirms your account, plan and quotas.'],
      note: 'Local beta: no WhatsApp sender is wired until the business account and webhook are set through Secure Vault at deploy.',
    };
  }
  function whatsappLinkConfirm({ code, whatsappId } = {}) {
    const waId = validWhatsAppId(whatsappId);
    if (!waId) return { ok: false, reason: 'missing_whatsapp_id' };
    const locked = whatsappAttemptRow(waId);
    if (locked && locked.lockedUntil > now()) {
      return { ok: false, reason: 'link_code_locked', retryAfterMs: locked.lockedUntil - now() };
    }
    const given = hashCode(code || '');
    const expiredMatch = db.data.whatsappLinkCodes.some(
      (c) => now() > c.expiresAt && sameHash(c.codeHash, given));
    pruneWhatsAppCodes();
    const pending = db.data.whatsappLinkCodes.find((c) => sameHash(c.codeHash, given));
    if (!pending) {
      if (!expiredMatch) recordWhatsAppLinkFailure(waId);
      db.save();
      return { ok: false, reason: 'link_code_not_recognised_or_expired' };
    }
    const owner = db.data.users.find((u) => u.id === pending.userId) || null;
    if (!owner || owner.excluded) {
      db.data.whatsappLinkCodes = db.data.whatsappLinkCodes.filter((c) => c !== pending);
      db.save();
      return { ok: false, reason: owner ? 'account_self_excluded' : 'link_code_not_recognised_or_expired' };
    }
    if (owner.paused) return { ok: false, reason: 'account_paused' };
    const other = whatsappLinkForId(waId);
    if (other && other.userId !== pending.userId) {
      return { ok: false, reason: 'whatsapp_already_linked_to_different_account' };
    }
    const mine = whatsappLinkForUser(pending.userId);
    if (mine && mine.whatsappId !== waId) {
      return { ok: false, reason: 'account_already_linked_to_different_whatsapp' };
    }
    db.data.whatsappLinkCodes = db.data.whatsappLinkCodes.filter((c) => c !== pending);
    db.data.whatsappLinkAttempts = db.data.whatsappLinkAttempts.filter((a) => a.whatsappId !== waId);
    if (!mine) {
      db.data.whatsappLinks.push({ userId: pending.userId, whatsappId: waId, linkedAt: now() });
    }
    db.audit('whatsapp.linked', { userId: pending.userId }, now());
    db.save();
    return { ok: true, userId: pending.userId, ...identityText(pending.userId) };
  }
  function whatsappUnlink(userId) {
    const before = db.data.whatsappLinks.length;
    db.data.whatsappLinks = db.data.whatsappLinks.filter((l) => l.userId !== userId);
    db.audit('whatsapp.unlinked', { userId }, now());
    db.save();
    return { ok: true, unlinked: db.data.whatsappLinks.length < before };
  }

  // --- Board and tracking commands (CP-29): one text for both bots ---
  async function handleBoard(userId) {
    if (typeof boardFor !== 'function') {
      return 'The daily board is not wired into this bot yet. No picks or codes were invented.';
    }
    const entitlement = payments.entitlementFor(userId);
    const tier = entitlement ? entitlement.tier : 'free-trial';
    let board;
    try { board = await boardFor(userId, tier); } catch { board = null; }
    if (!board || board.status !== 'published') {
      return 'No board is published yet. Empty is honest, never padded. 18+ only.';
    }
    const counts = board.counts || {};
    const lines = [
      `Daily board ${board.date || 'today'} (${board.access || tier} access). `
        + `${counts.fixtures || 0} fixtures, ${counts.selections || 0} selections, `
        + `${counts.noBets || 0} no bets, ${counts.bookedSlips || 0} booked slips.`,
    ];
    for (const slip of board.slips || []) {
      lines.push(slip.code
        ? `${slip.name || slip.category}: ${slip.bookmaker || 'SportyBet'} ${slip.code}`
          + `${slip.legs ? `, ${slip.legs} legs` : ''}`
          + `${slip.combinedOdds ? `, ${slip.combinedOdds} odds` : ''}`
          + `${slip.loadUrl ? `\n${slip.loadUrl}` : ''}`
        : `${slip.name || slip.category}: no code. Empty today, never padded.`);
    }
    if (board.freeTrialPick) {
      const pick = board.freeTrialPick;
      lines.push(`Free Trial pick: ${pick.home} v ${pick.away}, ${pick.pick || 'No bet'}`
        + `${pick.odds ? ` at ${pick.odds}` : ''}. Codes need a paid plan.`);
    }
    if (board.note) lines.push(board.note);
    lines.push('18+ only. Analysis is not a promise of winnings.');
    return lines.join('\n').slice(0, 4000);
  }

  const trackUsage = () => 'Track supplied legs for alerts on Telegram and WhatsApp. '
    + 'Send one leg per line as Home v Away | market | selection:\n'
    + '/track\nArsenal v Chelsea | 1x2 | Home\n'
    + 'Other commands: /track list, /track poll, /track stop WATCH_ID. '
    + 'A pasted code alone cannot be read back into legs yet. No alert is '
    + 'claimed sent until a sender is wired. 18+ only.';

  async function handleTrack(userId, body) {
    if (!tracking) return 'Tracking alerts are not wired into this bot yet. Nothing was watched.';
    const rest = body.replace(/^\/track(?:@\w+)?\s*/i, '').trim();
    if (!rest) return trackUsage();
    if (/^list$/i.test(rest)) {
      const r = tracking.list(userId);
      const watches = r.watches || [];
      if (!watches.length) return 'No tracking watches yet.\n' + trackUsage();
      return watches.map((w) => `${w.id}: ${w.status}, ${(w.legs || []).length} legs, `
        + `channels ${(w.channels || []).join(' and ')}, ${(w.alerts || []).length} alerts stored.`)
        .join('\n');
    }
    if (/^poll$/i.test(rest)) {
      const r = await tracking.poll(userId);
      if (!r.alerts?.length) {
        return r.status === 'unavailable'
          ? 'Live scores are unavailable right now, so no alert was raised and no score was guessed.'
          : 'No new tracking alerts. Re-polling the same sourced score raises nothing new.';
      }
      return r.alerts.map((a) => {
        const tg = a.delivery?.telegram;
        const wa = a.delivery?.whatsapp;
        const state = (d) => d?.sent ? 'sent' : `not sent (${d?.reason || 'no_sender_wired'})`;
        return `${a.text}\nTelegram delivery: ${state(tg)}. WhatsApp delivery: ${state(wa)}.`;
      }).join('\n').slice(0, 4000);
    }
    const stop = rest.match(/^stop\s+(\S+)$/i);
    if (stop) {
      const r = tracking.unwatch(userId, stop[1]);
      return r.ok ? `Tracking watch ${stop[1]} stopped.` : 'That tracking watch was not found on your account.';
    }
    const lines = rest.split(/[\n;]+/).map((l) => l.trim()).filter(Boolean);
    if (lines.length > 50) return 'That watch has more than 50 legs. Split it and send each part on its own.';
    const legs = [];
    for (const line of lines) {
      const parts = line.split('|').map((part) => part.trim());
      const teams = parts[0]?.split(/\s+v(?:s\.?)?\s+/i).map((part) => part.trim());
      if (parts.length !== 3 || teams?.length !== 2
        || [...teams, parts[1], parts[2]].some((part) => !part || part.length > 120)) {
        return 'Each tracked leg needs Home v Away | market | selection, one leg per line.\n' + trackUsage();
      }
      legs.push({ home: teams[0], away: teams[1], market: parts[1], selection: parts[2] });
    }
    const r = tracking.watch(userId, { legs, channels: ['telegram', 'whatsapp'] });
    if (!r.ok) return `That watch was refused: ${r.reason || 'unknown'}. Nothing was watched.`;
    return `Tracking watch ${r.watch.id} is ${r.watch.status} for ${legs.length} leg(s). `
      + 'Alerts are stored for Telegram and WhatsApp. No alert is claimed sent until a sender is wired.';
  }

  // --- Bot text dispatch (CP-29 parity: same service, same words) ---
  async function handleBotText({ channel, externalId, handle, text } = {}) {
    const label = channel === 'whatsapp' ? 'WhatsApp' : 'Telegram';
    const rawBody = String(text || '').trim();
    const body = rawBody.replace(/^\/(link|start|help|unlink|board|account|history|status)@\w+/i, '/$1');
    const linkMatch = body.match(/^\/link(?:\s+(\S+))?$/i);
    if (linkMatch) {
      const code = linkMatch[1] || '';
      const r = channel === 'whatsapp'
        ? whatsappLinkConfirm({ code, whatsappId: externalId })
        : linkConfirm({ code, telegramUserId: externalId, handle });
      if (!r.ok) {
        if (String(r.reason).includes('already_linked_to_different_account')) {
          return `This ${label} account is already linked to a different account. Unlink it there first, then try again.`;
        }
        if (r.reason === 'link_code_locked') {
          return `That link code was not recognised. Too many wrong attempts from this ${label} account, so linking is locked for 10 minutes. Wait, then start again from your web profile.`;
        }
        return 'That link code was not recognised or has expired. Start again from your web profile and send the new code within 10 minutes.';
      }
      return `Linked. Account ${r.user.email}, plan ${r.displayName}. Same account, plan, quota and history on web, Telegram and WhatsApp. ${r.quota.queries.remaining} of ${r.quota.queries.limit} queries left today. 18+ only.`;
    }
    const link = channel === 'whatsapp'
      ? whatsappLinkForId(externalId) : linkForTelegram(externalId);
    if (body === '/start' || body === '/help') {
      return `Welcome to GOAT AI. Link your web account first: open your web profile, start ${label} linking, then send /link CODE here. Commands: /board, /convert, /track, /account, /history, /status, /unlink, /help. 18+ only. Analysis is not a promise of winnings.`;
    }
    if (!link || !db.data.users.some((u) => u.id === link.userId)) {
      if (link) {
        if (channel === 'whatsapp') whatsappUnlink(link.userId);
        else unlink(link.userId);
      }
      return `This ${label} account is not linked yet. Open your web profile, start ${label} linking, then send /link CODE here.`;
    }
    if (body === '/unlink') {
      if (channel === 'whatsapp') whatsappUnlink(link.userId);
      else unlink(link.userId);
      return `Unlinked. This ${label} account no longer has access to your GOAT AI account. You can relink any time from your web profile.`;
    }
    // Paused or self-excluded owners get no board, account, history,
    // status, conversion, tracking or chat reads here. Only /help
    // and /unlink stay open, on both channels.
    const owner = db.data.users.find((u) => u.id === link.userId);
    if (owner.excluded) return `Your account is self-excluded, so board, account, history, status, conversion, tracking and chat are off here. No quota was used. Send /unlink to unlink this ${label} account, or /help for commands.`;
    if (owner.paused) return `Your account is paused, so board, account, history, status, conversion, tracking and chat are off here. No quota was used. Send /unlink to unlink this ${label} account, or /help for commands.`;
    if (/^\/board$/i.test(body)) return handleBoard(link.userId);
    if (/^\/convert(@\w+)?(\s|$)/i.test(body)) return handleConvert(link.userId, body, channel);
    if (/^\/track(@\w+)?(\s|$)/i.test(body)) return handleTrack(link.userId, body);
    if (body === '/account') {
      const id = identityText(link.userId);
      return `Account ${id.user.email}, plan ${id.displayName}. ${id.quota.queries.remaining} of ${id.quota.queries.limit} queries left today, ${id.quota.conversions.remaining} of ${id.quota.conversions.limit} conversions left. Resets at Lagos midnight.`;
    }
    if (body === '/history') {
      const rows = history(link.userId).slice(-5);
      return rows.length ? rows.map((r) => `[${r.channel}] ${r.message}`).join('\n') : 'No chat history yet.';
    }
    if (/^\/status(\s|$)/i.test(body)) {
      const st = await jobStatus(link.userId, body.split(/\s+/)[1] || '');
      if (!st.ok) return 'That job was not found on your account.';
      return st.status === 'answered' ? st.reply : `Still queued. Your plan delay releases it in ${Math.ceil(st.waitMs / 1000)} seconds. Send /status ${st.jobId} again after that.`;
    }
    const r = await submitChat({ userId: link.userId, message: body, channel });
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

  const handleTelegramText = ({ telegramUserId, handle, text } = {}) =>
    handleBotText({ channel: 'telegram', externalId: telegramUserId, handle, text });
  const handleWhatsAppText = ({ whatsappId, text } = {}) =>
    handleBotText({ channel: 'whatsapp', externalId: whatsappId, text });

  // --- Webhooks (local): secret and kill switch upstream, dedupe here ---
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

  async function handleWhatsAppWebhook(payload) {
    const nested = payload?.entry?.[0]?.changes?.[0]?.value?.messages?.[0];
    const msg = nested || (payload?.messageId || payload?.from || payload?.text
      ? { id: payload.messageId || payload.id, from: payload.from,
        text: { body: typeof payload.text === 'string' ? payload.text : payload.text?.body } }
      : null);
    if (!msg) {
      return Array.isArray(payload?.entry)
        ? { status: 200, action: 'ignored-no-message', reply: null,
          delivery: { sent: false, reason: 'no_sender_wired' } }
        : { status: 400, action: 'rejected-no-message', reply: null,
          delivery: { sent: false, reason: 'no_sender_wired' } };
    }
    const messageId = msg.id ? String(msg.id).slice(0, 200) : null;
    const to = validWhatsAppId(msg.from);
    if (!messageId || !to) {
      return { status: 400, action: 'rejected-bad-message', messageId, to,
        reply: null, delivery: { sent: false, reason: 'no_sender_wired' } };
    }
    if (db.data.whatsappUpdates.includes(messageId)) {
      return { status: 200, action: 'duplicate-ignored', messageId, to,
        reply: null, delivery: { sent: false, reason: 'no_sender_wired' } };
    }
    db.data.whatsappUpdates.push(messageId);
    if (db.data.whatsappUpdates.length > 10000) {
      db.data.whatsappUpdates.splice(0, db.data.whatsappUpdates.length - 10000);
    }
    db.save();
    const reply = await handleWhatsAppText({
      whatsappId: to, text: msg.text?.body || '',
    });
    // No sender is wired locally. The reply rides back for the
    // deploy sender and is never reported as delivered here.
    return { status: 200, action: 'handled', messageId, to, reply,
      delivery: { sent: false, reason: 'no_sender_wired' } };
  }

  return { submitChat, jobStatus, history, processDue, quotaView,
    linkStart, linkConfirm, unlink, telegramStatus,
    whatsappLinkStart, whatsappLinkConfirm, whatsappUnlink, whatsappStatus,
    handleTelegramText, handleWhatsAppText,
    handleWebhookUpdate, handleWhatsAppWebhook };
}
