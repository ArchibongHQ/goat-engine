// Infra, orchestration and chat agent for local beta.
// One deterministic layer over the existing slices: billing and quota
// run in code before any model call, the model is interface only, and
// every vendor slot is a named placeholder until keys arrive through
// Secure Vault at deploy. No hosting, money or subscriber data here.
import { TIERS, getTierPolicy, enforceDelay, normalizeTier } from '../backend/chat-tiers/index.js';

export const VENDOR_SLOTS = Object.freeze({
  auth: ['CLERK_SECRET_KEY', 'NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY'],
  database: ['DATABASE_URL'],
  payments: ['PAYSTACK_SECRET_KEY'],
  cryptoPayments: ['BACHS_API_KEY'],
  aiPrimary: ['GEMINI_API_KEY'],
  aiFallback: ['DEEPSEEK_API_KEY'],
  email: ['RESEND_API_KEY'],
  cacheQueue: ['UPSTASH_REDIS_REST_URL', 'UPSTASH_REDIS_REST_TOKEN'],
  errors: ['SENTRY_DSN'],
  storage: ['R2_BUCKET', 'R2_ENDPOINT'],
  telegram: ['TELEGRAM_BOT_TOKEN', 'TELEGRAM_WEBHOOK_SECRET'],
  analytics: ['UMAMI_WEBSITE_ID'],
});

export function loadConfig(env = process.env) {
  const mode = env.GOAT_ENV === 'production' ? 'production' : 'local-beta';
  const vendors = {};
  for (const [name, keys] of Object.entries(VENDOR_SLOTS)) {
    const present = keys.filter((k) => typeof env[k] === 'string' && env[k].trim());
    vendors[name] = {
      mode: present.length === keys.length ? 'configured' : 'local-placeholder',
      configuredKeys: present, // names only, never values
      missingKeys: keys.filter((k) => !present.includes(k)),
    };
  }
  const missing = Object.values(vendors).flatMap((v) => v.missingKeys);
  return Object.freeze({
    mode,
    timezone: 'Africa/Lagos',
    money: false,
    ready: mode !== 'production' || missing.length === 0, // fail closed in production
    vendors, missingKeys: missing,
    deployTarget: 'Hetzner Frankfurt plus Coolify or Dokploy (placeholder, not deployed)',
  });
}

const SECRET_KEY = /(key|token|secret|password|authorization|dsn|cookie)/i;
export function redact(value) {
  if (Array.isArray(value)) return value.map(redact);
  if (value && typeof value === 'object') {
    return Object.fromEntries(Object.entries(value).map(([k, v]) =>
      [k, SECRET_KEY.test(k) ? '[redacted]' : redact(v)]));
  }
  if (typeof value === 'string') {
    return value
      .replace(/[\w.+-]+@[\w-]+\.[\w.]+/g, '[email]')
      .replace(/\+?\d[\d\s()./-]{8,}\d/g, '[phone]');
  }
  return value;
}

export function createLogger(sink = () => {}) {
  const lines = [];
  const log = (level, event, fields = {}) => {
    const line = { level, event, at: new Date().toISOString(), ...redact(fields) };
    lines.push(line); sink(line); return line;
  };
  return { lines, info: (e, f) => log('info', e, f), error: (e, f) => log('error', e, f) };
}

// Job queue: delayed jobs, idempotency keys, bounded retries with
// backoff, dead letter list, concurrency cap. In memory locally;
// Upstash or a Neon table takes this slot at deploy, same contract.
export function createJobQueue({ now = () => Date.now(), concurrency = 2, maxAttempts = 3 } = {}) {
  const jobs = new Map(); const dead = []; let seq = 0;
  const stats = { enqueued: 0, completed: 0, failed: 0, deduplicated: 0 };
  function enqueue({ type, payload = {}, delayMs = 0, idempotencyKey = null } = {}) {
    if (!type) throw new TypeError('job type required');
    if (idempotencyKey) {
      for (const j of jobs.values()) {
        if (j.idempotencyKey === idempotencyKey && j.status !== 'dead') {
          stats.deduplicated++; return { ...j, deduplicated: true };
        }
      }
    }
    const job = { id: `job-${++seq}`, type, payload, idempotencyKey,
      status: 'pending', attempts: 0, runAtMs: now() + Math.max(0, delayMs),
      createdAtMs: now(), result: null, error: null };
    jobs.set(job.id, job); stats.enqueued++;
    return { ...job };
  }
  async function drain(handlers) {
    const due = [...jobs.values()]
      .filter((j) => j.status === 'pending' && j.runAtMs <= now())
      .sort((a, b) => a.runAtMs - b.runAtMs);
    let index = 0;
    async function worker() {
      while (index < due.length) {
        const job = due[index++];
        const handler = handlers[job.type];
        job.status = 'running'; job.attempts++;
        try {
          if (!handler) throw new Error(`no handler for ${job.type}`);
          job.result = await handler(job.payload, job);
          job.status = 'completed'; stats.completed++;
        } catch (err) {
          job.error = String(err?.message || err);
          if (job.attempts >= maxAttempts) {
            job.status = 'dead'; dead.push(job); stats.failed++;
          } else {
            job.status = 'pending';
            job.runAtMs = now() + 1000 * 2 ** (job.attempts - 1); // backoff
          }
        }
      }
    }
    await Promise.all(Array.from({ length: Math.min(concurrency, due.length) }, worker));
    return { processed: due.length, stats: { ...stats }, dead: dead.length };
  }
  return { enqueue, drain, stats: () => ({ ...stats, pending: [...jobs.values()].filter((j) => j.status === 'pending').length, dead: dead.length }),
    get: (id) => jobs.get(id) ? { ...jobs.get(id) } : null, deadLetters: () => dead.map((j) => ({ ...j })) };
}

// Standing schedule, Africa/Lagos. Definitions only locally; the
// scheduler on the deploy box fires these, same names and times.
export const SCHEDULES = Object.freeze([
  { name: 'night-prep', time: '22:00', job: 'board.prep' },
  { name: 'board-review-main', time: '01:00', job: 'board.main' },
  { name: 'whatsapp-board', time: '06:10', job: 'delivery.whatsapp' },
  { name: 'r2-backup', time: '11:00', job: 'backup.r2' },
  { name: 'midday-board', time: '12:00', job: 'board.midday' },
  { name: 'scorecard', time: '23:59', job: 'board.scorecard' },
]);
export function lagosTime(date = new Date()) {
  return new Intl.DateTimeFormat('en-GB', { timeZone: 'Africa/Lagos', hour: '2-digit', minute: '2-digit', hour12: false }).format(date);
}
export function dueSchedules(date = new Date()) {
  const t = lagosTime(date);
  return SCHEDULES.filter((s) => s.time === t);
}

const FENCED = new Set(('AT BE BG HR CY CZ DK EE FI FR DE GR HU IE IT LV LT LU MT NL PL PT RO SK SI ES SE IS LI NO GB CH').split(' '));
const hasPII = (t) => /[\w.+-]+@[\w-]+\.[\w.]+/.test(t) || [...t.matchAll(/\+?\d[\d\s()./-]{7,}\d/g)].some((m) => m[0].replace(/\D/g, '').length >= 10);
const stripPII = (t) => redact(t);
const INJECTION = /(ignore (all )?(previous|prior) instructions|system prompt|reveal your|act as admin|bypass (billing|quota|payment))/i;

// Typed tools only. No shell, file, SQL or network tool exists here.
export const CHAT_TOOLS = Object.freeze({
  today_board: { capability: 'chat', run: async () => ({ status: 'placeholder', note: 'Board feed wires in from signed bundle; no picks invented.' }) },
  my_account: { capability: 'chat', run: async ({ userId }) => ({ status: 'placeholder', userId }) },
  convert_code: { capability: 'convert', charges: 'conversions', run: async () => ({ status: 'placeholder', note: 'Conversion adapter behind kill switch; no code fabricated.' }) },
  book_code: { capability: 'book', run: async () => ({ status: 'placeholder', note: 'Share-code booking only, never login or stake.' }) },
});

export function createChatAgent({
  checkBilling = async () => ({ ok: false, reason: 'unpaid' }),
  providers = {}, // { gemini: async ({message}) => ({ok,text}), deepseek: ... }
  killSwitches = {}, maxModelCallsPerDay = 1000, now = () => Date.now(),
  logger = createLogger(),
} = {}) {
  const usage = new Map(); let modelCalls = 0;
  const dayKey = () => new Intl.DateTimeFormat('en-CA', { timeZone: 'Africa/Lagos' }).format(new Date(now()));
  function consume(userId, tier, kind) {
    const policy = getTierPolicy(tier);
    const cap = kind === 'conversions' ? policy.quotas.conversionsPerDay : policy.quotas.queriesPerDay;
    const key = `${dayKey()}:${userId}:${kind}`;
    const used = usage.get(key) || 0;
    if (used >= cap) return { ok: false, cap, used };
    usage.set(key, used + 1);
    return { ok: true, cap, used: used + 1, remaining: cap - used - 1 };
  }
  async function callProvider(name, message) {
    const fn = providers[name];
    if (typeof fn !== 'function') return { ok: false, reason: 'provider_unavailable' };
    if (modelCalls >= maxModelCallsPerDay) return { ok: false, reason: 'cost_circuit_open' };
    modelCalls++;
    try {
      const r = await fn({ message });
      return r?.text ? { ok: true, text: r.text, provider: name } : { ok: false, reason: r?.reason || 'invalid_model_reply' };
    } catch { return { ok: false, reason: 'model_error' }; }
  }
  return {
    usage: () => ({ modelCalls }),
    async turn({ userId, tier, countryCode = 'NG', message, action = 'chat', tool = null, enqueuedAtMs = null } = {}) {
      const traceId = `chat-${now()}-${Math.random().toString(36).slice(2, 8)}`;
      if (!userId || typeof message !== 'string' || !message.trim()) return { ok: false, reason: 'invalid_input', traceId };
      let tierId; try { tierId = normalizeTier(tier); } catch { return { ok: false, reason: 'unknown_tier', traceId }; }
      if (killSwitches.chat) return { ok: false, reason: 'chat_kill_switch_on', traceId };
      const injectionFlagged = INJECTION.test(message);
      // Billing before AI, always. Unpaid never reaches a provider.
      const bill = await checkBilling({ userId, tier: tierId });
      if (!bill?.ok) return { ok: false, reason: bill?.reason || 'unpaid', traceId, injectionFlagged };
      // Tier delay: caller queues until release; instant tiers pass.
      const gate = enforceDelay({ tier: tierId, action, enqueuedAtMs: enqueuedAtMs ?? now(), nowMs: now() });
      if (!gate.ready) return { ok: false, reason: gate.reason || 'delay_pending', gate, traceId, injectionFlagged };
      if (tool) {
        const spec = CHAT_TOOLS[tool];
        if (!spec) return { ok: false, reason: 'unknown_tool', traceId };
        if (!getTierPolicy(tierId).capabilities[spec.capability]) return { ok: false, reason: 'capability_not_in_tier', traceId };
        if (spec.charges && !consume(userId, tierId, spec.charges).ok) return { ok: false, reason: 'quota_exceeded', traceId };
        const result = await spec.run({ userId, message });
        logger.info('chat.tool', { traceId, tool, tier: tierId });
        return { ok: true, tool, result, traceId, injectionFlagged };
      }
      const quota = consume(userId, tierId, 'messages');
      if (!quota.ok) return { ok: false, reason: 'quota_exceeded', traceId };
      const cc = String(countryCode || '').toUpperCase();
      const fenced = !cc || FENCED.has(cc); // unknown geography fails closed to fallback
      let reply;
      if (fenced || killSwitches.gemini) {
        if (killSwitches.deepseek) return { ok: false, reason: 'providers_disabled', traceId };
        reply = await callProvider('deepseek', stripPII(message)); // no personal data to fallback
        if (reply.ok) reply.provider = 'deepseek_fallback';
      } else {
        reply = await callProvider('gemini', message);
        if (reply.ok) reply.provider = 'gemini_free';
        else if (!killSwitches.deepseek) {
          const fb = await callProvider('deepseek', stripPII(message));
          if (fb.ok) reply = { ...fb, provider: 'deepseek_fallback', fellBack: true };
        }
      }
      if (!reply.ok) {
        // Honest local placeholder: never invent picks, odds or codes.
        return { ok: false, reason: 'model_not_configured', mode: 'local-placeholder', provider: null, traceId, injectionFlagged,
          text: 'Local beta chat is wired: billing, tier delay and quota passed. Model answers plug in with the Gemini key at deploy. No picks are invented here.' };
      }
      logger.info('chat.turn', { traceId, provider: reply.provider, tier: tierId });
      return { ok: true, mode: 'vendor', ...reply, traceId, injectionFlagged };
    },
  };
}

export function createOrchestrator({ env = process.env, checkBilling, providers, now } = {}) {
  const config = loadConfig(env);
  const logger = createLogger();
  const queue = createJobQueue({ now });
  const chat = createChatAgent({ checkBilling, providers, now, logger });
  const handlers = {
    'chat.turn': (payload) => chat.turn(payload),
    'board.prep': async () => ({ status: 'placeholder', note: 'Engine prep runs in pipeline; app only schedules.' }),
    'board.main': async () => ({ status: 'placeholder' }),
    'board.midday': async () => ({ status: 'placeholder' }),
    'board.scorecard': async () => ({ status: 'placeholder' }),
    'delivery.whatsapp': async () => ({ status: 'placeholder', note: 'Ledger proof required before SENT.' }),
    'backup.r2': async () => ({ status: 'placeholder', note: 'R2 backup job exists in pipeline; restore test pending.' }),
  };
  return {
    config, queue, chat, logger, schedules: SCHEDULES,
    enqueueChat(payload) {
      const policy = (() => { try { return getTierPolicy(payload.tier); } catch { return null; } })();
      const delayMs = policy?.chat.delayMs ?? 0;
      return queue.enqueue({ type: 'chat.turn', payload: { ...payload, enqueuedAtMs: Date.now() },
        delayMs, idempotencyKey: payload.idempotencyKey || null });
    },
    drain: () => queue.drain(handlers),
    health: () => ({ ok: true, mode: config.mode, money: false, timezone: config.timezone,
      queue: queue.stats(), chat: chat.usage(), vendors: Object.fromEntries(
        Object.entries(config.vendors).map(([k, v]) => [k, v.mode])) }),
    ready: () => ({ ready: config.ready, mode: config.mode, missingKeys: config.missingKeys }),
    metrics: () => ({ queue: queue.stats(), chat: chat.usage(), schedules: SCHEDULES.length,
      slo: { boardDelivery: 'placeholder', chatLatencyByTier: Object.fromEntries(
        Object.values(TIERS).map((t) => [t.id, t.chat.delayMs])) } }),
  };
}
