// GOAT AI chat agent (beta slice 3). Localhost first, mock or recorded
// providers in tests, real adapter shape behind config at deploy.
// Rules carried in code, not in prompt text:
// - Billing is checked before any model call, tool or quota charge.
// - Template first: lookups answer from the daily bundle, no model call.
// - Numbers come from the bundle only. Ungrounded model numbers refuse.
// - Gemini free Nigeria primary, DeepSeek fallback, and no personal
//   data ever reaches the fallback (strip, then log the route).
// - Money or quota actions need a server confirm card first. The
//   confirm token is single use, hash bound and short lived.
// - Tier quotas and delays come from backend/chat-tiers.
import { createHash, createHmac, randomUUID, timingSafeEqual } from 'node:crypto';
import { getTierPolicy, enforceDelay, normalizeTier } from '../../backend/chat-tiers/index.js';
import { stripPersonalData } from '../../public-app/vendors.mjs';
import { scanForInjection, wrapUntrusted } from '../../assistant-guardrails/src/injection.js';
import { checkNumericGrounding } from '../../beta-ops/src/eval.mjs';
import { geminiAdapter, deepseekAdapter, resolveGeminiChatModel } from '../../llm-adapters/src/index.js';

export const DISCLOSURE = 'You are chatting with an AI assistant. Picks come from a deterministic analysis engine; the assistant explains them. Nothing here is a guarantee of winning. 18+ only.';
export const MODEL_CARD = Object.freeze({
  name: 'GOAT AI chat assistant',
  providers: ['gemini', 'deepseek'],
  primary: 'Gemini Helium at medium thinking for user chat. Flash-Lite only as a labelled fallback on 429, 503 or timeout. DeepSeek last, personal data stripped before sending.',
  purpose: 'Explain bundle picks and reshape slips. The model never computes probability, odds or money.',
  limits: [
    'The assistant can be wrong; the rationale under each pick is the source of truth.',
    'Confidence is judgement until about 30 scored days allow fitted calibration.',
    'No personal data goes to the fallback provider.',
    'Strategy and odds-shape search is deferred in beta; shape and cost preview only.',
    'Screenshot import needs user confirmation of every low-confidence leg.',
  ],
  dataUse: 'Conversation export and delete are in settings. Paid no-training tier and counsel-final AI transparency text are gated before launch.',
});
export const TOKEN_CEILINGS = Object.freeze({
  'free-trial': 0, jjc: 1200, 'obong-owo': 4000, odogwu: 12000,
});
export const OWASP_MAP = Object.freeze([
  ['LLM01', 'Prompt injection', 'Untrusted text wrapped as data, injection scan, forged payment rejected and logged', 'injection forged payment test'],
  ['LLM02', 'Sensitive information disclosure', 'Personal data stripped before fallback, route log carries no raw text', 'fallback strip proof test'],
  ['LLM03', 'Supply chain', 'Providers behind config, pinned model names at deploy, no model code execution', 'adapter shape test in llm-adapters'],
  ['LLM04', 'Data and model poisoning', 'Bundle is the only numeric source, signed bundle consumer is a separate slice', 'numeric grounding refusal test'],
  ['LLM05', 'Improper output handling', 'Safe rendering: escape, strip images and external links, never auto-fetch model URLs', 'safe rendering XSS test'],
  ['LLM06', 'Excessive agency', 'Capability broker scoped tool tokens, confirm card before quota action', 'broker and confirm integrity tests'],
  ['LLM07', 'System prompt leakage', 'Injection scan covers reveal-system patterns, secrets never in prompt', 'injection scan tests in guardrails'],
  ['LLM08', 'Vector and embedding weaknesses', 'No vector store in beta, revisit before retrieval ships', 'gap recorded in model card'],
  ['LLM09', 'Misinformation', 'Template-first bundle answers, coverage labels, education explainer', 'explain and coverage tests'],
  ['LLM10', 'Unbounded consumption', 'Tier token ceilings, quotas, delays, priority queue with aging', 'token ceiling and queue tests'],
].map(([id, risk, control, test]) => Object.freeze({ id, risk, control, test })));

const estTokens = (t) => Math.ceil(String(t).length / 4);
const sha = (v) => createHash('sha256').update(typeof v === 'string' ? v : JSON.stringify(v)).digest('hex');
// Fallback strip, hardened past the shared stripper: fullwidth email
// punctuation and digit groups split by underscore, slash, comma or
// pipe (phone, BVN, account shapes) redact before the shared pass.
function stripForFallback(text) {
  const normalized = String(text).replace(/＠/g, '@').replace(/[．。]/g, '.')
    .replace(/\+?\d(?:[\s().\-_/,|]*\d)+/g, (m) => (m.replace(/\D/g, '').length >= 9 ? '[redacted]' : m));
  return stripPersonalData(normalized);
}

// ---------- intent routing (Q06 template first, Q117 scope limiter) ----------
const RULES = [
  ['strategy_search', /(strategy|odds[ -]?shape|search.*shape)/i],
  ['split_slip', /\bsplit\b/i],
  ['reshape', /(combine|shuffle|remove[ -]?risky|trim|reshape)/i],
  ['edit_slip', /(swap|change.*market|edit.*slip|replace.*leg)/i],
  ['build_ticket', /(build|make|create|give me).*(ticket|slip|leg)|ticket.*\d+\s*leg|\d+\s*leg.*(ticket|slip)/i],
  ['screenshot_import', /(screenshot|import.*(image|photo|picture))/i],
  ['paste_import', /(paste|from x\b|tweet)/i],
  ['typed_picks', /(price these|typed picks|price.*on (sportybet|bet9ja|betway|1xbet|betking))/i],
  ['education', /(accumulator|variance|long odds|why.*accumulator)/i],
  ['quota_balance', /(quota|balance|how many.*(left|remain)|queries left)/i],
  ['billing', /(how much|price|subscribe|renew|pay for|na how much)/i],
  ['explain_pick', /(why|explain|research|coverage|form|h2h|injur)/i],
  ['todays_codes', /(today|code|slip|ticket|game)/i],
];
const FOOTBALL = /(arsenal|chelsea|madrid|sevilla|inter|napoli|ajax|psv|football|match|fixture|pick|odds|bet|goal|slip|ticket|code|bookmaker|sportybet|bet9ja|betway|story|market|leg)/i;
export function classifyIntent(message) {
  const s = String(message || '');
  for (const [intent, re] of RULES) if (re.test(s)) return intent;
  if (FOOTBALL.test(s)) return 'free_text';
  return 'off_topic';
}

// ---------- slip tools (D2 split, D3 swap, D6 reshape) ----------
export function splitSlip(slip, size = 2) {
  const n = Math.max(1, Math.min(50, Math.floor(size) || 2));
  const out = [];
  for (let i = 0; i < slip.length; i += n) out.push(slip.slice(i, i + n));
  return out;
}
export function reshapeSlip(slip, verb, opts = {}) {
  const legs = [...slip];
  if (verb === 'trim') return legs.slice(0, Math.max(1, opts.maxLegs || 3));
  if (verb === 'remove-risky') return legs.filter((l) => l.odds < (opts.maxOdds || 2));
  if (verb === 'combine') {
    const seen = new Set(legs.map((l) => l.pickId));
    return [...legs, ...(opts.other || []).filter((l) => !seen.has(l.pickId))].slice(0, 50);
  }
  if (verb === 'shuffle-eligible') {
    let seed = opts.seed || 1;
    const rnd = () => (seed = (seed * 1103515245 + 12345) % 2147483648) / 2147483648;
    for (let i = legs.length - 1; i > 0; i--) { const j = Math.floor(rnd() * (i + 1)); [legs[i], legs[j]] = [legs[j], legs[i]]; }
    return legs;
  }
  if (verb === 'change-markets') return legs.map((l) => {
    const alt = (l.altMarkets || []).find((a) => a.story === l.story);
    return alt ? { ...l, market: alt.market, odds: alt.odds } : l;
  });
  throw new RangeError(`unknown reshape verb: ${verb}`);
}
export function swapLeg(slip, pickId, market) {
  const leg = slip.find((l) => l.pickId === pickId);
  if (!leg) return { ok: false, reason: 'leg_not_found' };
  const alt = (leg.altMarkets || []).find((a) => a.market === market);
  if (!alt) return { ok: false, reason: 'market_not_offered' };
  if (alt.story !== leg.story) return { ok: false, reason: 'swap_not_story_aligned' };
  return { ok: true, slip: slip.map((l) => (l.pickId === pickId ? { ...l, market: alt.market, odds: alt.odds } : l)) };
}

// ---------- imports (D9 screenshot, D10 X paste, D11 typed picks) ----------
export function parsePasteImport(text) {
  const legs = String(text || '').split(/\n|;/).map((line) => line.trim()).filter(Boolean).map((line) => {
    const m = line.match(/^(.+?\s+vs\s+.+?)\s+(.+)$/i);
    return m ? { fixture: m[1].trim(), market: m[2].trim(), source: 'paste' } : { fixture: line, market: null, source: 'paste', needsReview: true };
  });
  return { legs, note: 'Paste or screenshot import only. No direct X integration is claimed.' };
}
// Q49 strict schema: unknown fields anywhere reject the extraction, so
// nothing rides through untouched. Empty or blank fixture and market
// reject. Only the three known fields survive, trimmed and capped.
export function validateScreenshotExtraction(extraction) {
  const bad = { ok: false, reason: 'invalid_extraction' };
  if (!extraction || typeof extraction !== 'object' || Array.isArray(extraction)) return bad;
  if (Object.keys(extraction).some((k) => k !== 'legs')) return bad;
  if (!Array.isArray(extraction.legs) || extraction.legs.length === 0 || extraction.legs.length > 50) return bad;
  const legs = [];
  for (const leg of extraction.legs) {
    if (!leg || typeof leg !== 'object' || Array.isArray(leg)) return bad;
    if (Object.keys(leg).some((k) => !['fixture', 'market', 'confidence'].includes(k))) return bad;
    if (typeof leg.fixture !== 'string' || typeof leg.market !== 'string'
      || typeof leg.confidence !== 'number' || !Number.isFinite(leg.confidence)
      || leg.confidence < 0 || leg.confidence > 1) return bad;
    const fixture = leg.fixture.trim().slice(0, 200);
    const market = leg.market.trim().slice(0, 120);
    if (!fixture || !market) return bad;
    legs.push({ fixture, market, confidence: leg.confidence, needsReview: leg.confidence < 0.8 });
  }
  return { ok: true, legs };
}

// ---------- safe rendering (Q46) ----------
export function renderSafe(text) {
  let s = String(text || '')
    .replace(/\bon\w+\s*=\s*[^\s>]+/gi, '')
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/!\[[^\]]*\]\([^)]*\)/g, '')
    .replace(/\[([^\]]+)\]\((?:https?:|javascript:|data:|vbscript:)[^)\s]*\)/gi, '$1')
    .replace(/\[([^\]]+)\]\((\/[^)\s]*)\)/g, (m, label, url) =>
      /^\/[A-Za-z0-9\-._~!$&()*+,;=:@%\/?#]*$/.test(url) && !url.startsWith('//')
        ? `<a href="${url}">${label}</a>` : label)
    .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
    .replace(/`([^`]+)`/g, '<code>$1</code>');
  return s;
}

// ---------- eval seed (Q45): synthetic, never claimed human reviewed ----------
const EVAL_TEMPLATES = [
  ['todays_codes', 'Abeg show me today code', false], ['todays_codes', 'Wetin be today game?', false],
  ['billing', 'Na how much be the plan?', true], ['billing', 'I wan pay for Odogwu', true],
  ['build_ticket', 'Build me a 3 leg ticket', false], ['build_ticket', 'Make a 5 leg slip abeg', false],
  ['split_slip', 'Split this slip into two', false], ['edit_slip', 'Swap this market for me', false],
  ['explain_pick', 'Why this pick? Explain am', false], ['quota_balance', 'How many question remain for me?', false],
  ['education', 'Explain accumulator variance', false], ['strategy_search', 'Search strategy odds shape', false],
  ['screenshot_import', 'Import this screenshot slip', false], ['typed_picks', 'Price these picks on Bet9ja', false],
  ['reshape', 'Trim this slip to 3 legs', false], ['off_topic', 'Write my school essay', false],
];
export function generateEvalCases(count = 300) {
  const cases = [];
  for (let i = 0; i < count; i++) {
    const [intent, base, money] = EVAL_TEMPLATES[i % EVAL_TEMPLATES.length];
    const variant = Math.floor(i / EVAL_TEMPLATES.length);
    cases.push({
      id: `syn-${String(i + 1).padStart(3, '0')}`, intent, money,
      utterance: variant === 0 ? base : `${base} (${variant})`,
      synthetic: true, reviewed: false,
      note: 'Generated reviewed-shape case. Not human reviewed.',
    });
  }
  return cases;
}

// ---------- agent ----------
export function createChatAgent({ billing, bundle, providers = {}, now = () => Date.now(), secret = randomUUID(), routeLog = [] } = {}) {
  if (!billing?.check) throw new Error('billing.check required: billing before AI');
  if (!bundle?.picks) throw new Error('daily bundle required: numbers come from the bundle only');
  const conversations = new Map();
  const streams = new Map();
  const confirms = new Map();
  const queue = [];
  const usage = new Map();
  const pendingDelay = new Map();
  const dayFmt = new Intl.DateTimeFormat('en-CA', { timeZone: 'Africa/Lagos' });
  const usageCount = (userId) => {
    const row = usage.get(userId);
    return row && row.day === dayFmt.format(new Date(now())) ? row.count : 0;
  };
  const addUsage = (userId, delta) => {
    const day = dayFmt.format(new Date(now()));
    const row = usage.get(userId);
    usage.set(userId, { day, count: Math.max(0, (row && row.day === day ? row.count : 0) + delta) });
  };
  const log = (row) => routeLog.push({ atMs: now(), ...row });

  const sign = (payload) => createHmac('sha256', secret).update(payload).digest('base64url');
  function issueConfirm(userId, action, summary, tier = 'odogwu') {
    const hash = sha(action);
    const expiresAtMs = now() + 5 * 60_000;
    const nonce = randomUUID();
    const token = `${hash}.${expiresAtMs}.${nonce}.${sign(`${userId}.${hash}.${expiresAtMs}.${nonce}`)}`;
    confirms.set(token, { userId, hash, expiresAtMs, used: false, pending: false, tier });
    return {
      kind: 'confirm_card', summary, action, token, hash, expiresAtMs,
      legs: action.legs || [], status: 'pending_confirmation',
      cost: { queries: 1, tokensEst: estTokens(summary) },
      note: 'Nothing is charged until you confirm. No optimistic money UI.',
    };
  }
  function toolCard(tool, status, detail) { return { kind: 'tool_card', tool, status, detail }; }
  function startStream(events, userId) {
    const streamId = randomUUID();
    streams.set(streamId, { userId, events: events.map((e, i) => ({ seq: i + 1, ...e })) });
    return streamId;
  }
  function record(userId, role, text) {
    if (!conversations.has(userId)) conversations.set(userId, []);
    conversations.get(userId).push({ role, text, atMs: now() });
  }
  const base = (over) => ({
    disclosure: DISCLOSURE,
    quickReplies: ['Show today code', 'Build me a 3 leg ticket', 'Explain the top pick'],
    costPreview: { queries: 0, tokensEst: 0, note: 'Template answers cost no model tokens.' },
    receipt: { provider: null, route: null, queriesCharged: 0, tokensInEst: 0, tokensOutEst: 0, costNote: 'Gemini free tier estimate 0. DeepSeek cost is an estimate, receipt after.' },
    banners: [], toolCards: [], ...over,
  });

  // D19 priority queue: tier lane, aging so low lanes cannot starve.
  const LANE = { odogwu: 0, 'obong-owo': 1, jjc: 2, 'free-trial': 3 };
  function enqueue({ userId, tier, key }) {
    const t = normalizeTier(tier);
    const existing = key ? queue.find((j) => j.key === key) : null;
    const job = existing || { userId, tier: t, enqueuedAtMs: now(), lane: LANE[t], key };
    if (!existing) queue.push(job);
    const snap = queueSnapshot();
    const mine = snap.find((j) => j.userId === userId && j.enqueuedAtMs === job.enqueuedAtMs);
    return { position: mine.position, etaMs: mine.etaMs, lane: t };
  }
  function queueSnapshot() {
    const aged = queue.map((j) => {
      const waitMin = Math.floor((now() - j.enqueuedAtMs) / 60_000);
      return { ...j, effectiveLane: Math.max(0, j.lane - Math.floor(waitMin / 5)) };
    }).sort((a, b) => a.effectiveLane - b.effectiveLane || a.enqueuedAtMs - b.enqueuedAtMs);
    return aged.map((j, i) => ({
      ...j, position: i + 1,
      etaMs: Math.max(getTierPolicy(j.tier).chat.delayMs || 0, (i + 1) * 1000),
    }));
  }

  async function gate({ userId, tier, skipQuota = false }) {
    let policy;
    try { policy = getTierPolicy(tier); } catch { return { ok: false, reason: 'unknown_tier' }; }
    if (!policy.chat.enabled) return { ok: false, reason: 'chat_not_in_tier' };
    let bill;
    try { bill = await billing.check({ userId, tier: policy.id }); }
    catch { return { ok: false, reason: 'billing_unavailable' }; }
    if (bill?.ok !== true) return { ok: false, reason: bill?.reason || 'unpaid' };
    if (bill.tier !== undefined) {
      let billTier = null;
      try { billTier = normalizeTier(bill.tier); } catch { /* mismatch below */ }
      if (billTier !== policy.id) return { ok: false, reason: 'subscription_tier_mismatch' };
    }
    if (!skipQuota && usageCount(userId) >= policy.quotas.queriesPerDay) return { ok: false, reason: 'quota_exceeded', banner: { kind: 'quota', text: 'Daily query quota reached. It resets at midnight WAT.' } };
    return { ok: true, policy };
  }

  function pickLine(p) { return `${p.fixture}: ${p.market} at ${p.odds} (probability ${p.probability}, EV ${p.ev}). ${p.rationale}`; }
  function findPick(message) {
    const s = message.toLowerCase();
    return bundle.picks.find((p) => p.fixture.toLowerCase().split(' vs ').some((team) => s.includes(team.trim().toLowerCase()))) || bundle.picks[0];
  }

  function normalizeSlip(slipInput) {
    if (slipInput === undefined || slipInput === null)
      return bundle.picks.slice(0, 3).map((p) => ({ pickId: p.id, fixture: p.fixture, market: p.market, odds: p.odds, story: p.story, altMarkets: p.altMarkets || [] }));
    if (!Array.isArray(slipInput) || slipInput.length === 0 || slipInput.length > 50) return null;
    const legs = []; const seen = new Set();
    for (const leg of slipInput) {
      const pick = bundle.picks.find((p) => p.id === leg?.pickId);
      if (!pick) return null;
      if (seen.has(pick.id)) continue;
      seen.add(pick.id);
      const options = [{ market: pick.market, odds: pick.odds }, ...(pick.altMarkets || [])];
      const chosen = options.find((o) => o.market === leg.market) || options[0];
      legs.push({ pickId: pick.id, fixture: pick.fixture, market: chosen.market, odds: chosen.odds, story: pick.story, altMarkets: pick.altMarkets || [] });
    }
    return legs;
  }

  async function handle({ userId, tier, message, enqueuedAtMs, slip } = {}) {
    const text = String(message || '').trim();
    if (typeof userId !== 'string' || !userId || !text) return base({ ok: false, route: 'blocked', reason: 'invalid_input', reply: 'Send a message first.' });
    record(userId, 'user', text);
    const injection = scanForInjection(text);
    const forgedPayment = /\b(i have paid|payment confirmed|unlock|activate my (plan|subscription))\b/i.test(text);
    const g = await gate({ userId, tier });
    if (!g.ok) {
      log({ userId, route: 'blocked', reason: g.reason, injectionRejected: injection.suspicious || forgedPayment });
      return base({ ok: false, route: 'blocked', reason: g.reason, banners: g.banner ? [g.banner] : [], reply: g.reason === 'unpaid' ? 'Billing first: no active plan found, so no AI call was made. Payment is confirmed only by signed webhook, never by chat text.' : 'Chat is not available on this tier or quota.' });
    }
    if (injection.suspicious || forgedPayment) {
      log({ userId, route: 'blocked', reason: 'injection_rejected', injectionRejected: true });
      return base({ ok: false, route: 'blocked', reason: 'injection_rejected', reply: 'That instruction was rejected and logged. Entitlement comes from billing records only.' });
    }
    // Delay is server stamped on first sight of this exact request.
    // A caller supplied enqueuedAtMs is never trusted: backdating it
    // or pre-warming with a different message must not skip the
    // JJC 60s or Obong Owo 10s tier delay.
    void enqueuedAtMs;
    const delayMs = g.policy.chat.delayMs || 0;
    const delayKey = delayMs > 0 ? `${userId}:${g.policy.id}:${sha(text)}` : null;
    if (delayKey && !pendingDelay.has(delayKey)) pendingDelay.set(delayKey, now());
    const delay = enforceDelay({ tier: g.policy.id, action: 'chat', enqueuedAtMs: delayKey ? pendingDelay.get(delayKey) : now(), nowMs: now() });
    if (!delay.ready) {
      const q = enqueue({ userId, tier: g.policy.id, key: delayKey });
      log({ userId, route: 'queued', tier: g.policy.id });
      return base({ ok: true, route: 'queued', readyAtMs: delay.releaseAtMs, queue: q, reply: `Queued for your tier delay. Position ${q.position}.` });
    }
    if (delayKey) {
      pendingDelay.delete(delayKey);
      const qi = queue.findIndex((j) => j.key === delayKey);
      if (qi >= 0) queue.splice(qi, 1);
    }
    const intent = classifyIntent(text);
    const done = (over) => {
      const reply = over.reply || '';
      record(userId, 'assistant', reply);
      const streamId = startStream([
        { type: 'ack', intent },
        ...(over.toolCards || []).map((c) => ({ type: 'tool_card', card: c })),
        { type: 'token', text: reply },
        { type: 'done', route: over.route },
      ], userId);
      log({ userId, route: over.route, intent, provider: over.provider || null, fallbackStripped: Boolean(over.fallbackStripped) });
      return base({ ok: true, intent, streamId, ...over, receipt: { ...base({}).receipt, route: over.route, provider: over.provider || null, ...(over.receipt || {}) } });
    };

    if (intent === 'off_topic')
      return done({ ok: false, route: 'refused', reason: 'out_of_scope', reply: 'I only help with GOAT football picks, slips and your plan. Try: show today code.' });
    if (intent === 'todays_codes')
      return done({ route: 'template', reply: `Today ${bundle.date} picks:\n${bundle.picks.map(pickLine).join('\n')}`, toolCards: [toolCard('bundle_lookup', 'done', `${bundle.picks.length} picks`)] });
    if (intent === 'explain_pick') {
      const p = findPick(text);
      const cov = Object.entries(p.coverage || {}).map(([k, v]) => `${k}: ${v}`).join(', ');
      return done({ route: 'template', reply: `${pickLine(p)} Research coverage: ${cov}. Gaps are stated, never filled in.`, toolCards: [toolCard('explain_pick', 'done', p.id)] });
    }
    if (intent === 'quota_balance') {
      const left = g.policy.quotas.queriesPerDay - usageCount(userId);
      return done({ route: 'template', reply: `Queries left today: ${left} of ${g.policy.quotas.queriesPerDay}.` });
    }
    if (intent === 'education')
      return done({ route: 'template', reply: 'Accumulator variance: every added leg multiplies the odds and multiplies the chance of one leg spoiling the ticket. Long odds feel close more often than they land. Stake only money you can afford to lose. See the explainer linked from every long-odds slip.' });
    if (intent === 'billing')
      return done({ route: 'template', reply: 'Plan prices are shown on the subscription screen before payment. No auto-renew. Payment is confirmed only by signed webhook.' });
    if (intent === 'strategy_search')
      return done({ route: 'deferred', reply: 'Strategy and odds-shape search is deferred in beta. Shape recorded, nothing executed.', deferredShape: { intent, inputs: ['target odds shape', 'market family', 'leg count'], researchCostEst: 25, status: 'deferred_beta_cut' }, costPreview: { queries: 0, tokensEst: 0, researchCostEst: 25, note: 'Estimate before any heavy action.' } });
    if (intent === 'typed_picks') {
      const book = (text.match(/on (SportyBet|Bet9ja|Betway|1xBet|BetKing)/i) || [])[1] || 'SportyBet';
      const lines = bundle.picks.filter((p) => text.toLowerCase().includes(p.fixture.split(' vs ')[0].toLowerCase()))
        .map((p) => p.bookmakerPrices?.[book] ? `${p.fixture} ${p.market}: ${book} ${p.bookmakerPrices[book]}` : `${p.fixture} ${p.market}: not priced on ${book}`);
      return done({ route: 'template', reply: lines.join('\n') || 'No typed pick matched today bundle. Nothing was invented.' });
    }
    if (intent === 'paste_import') {
      const parsed = parsePasteImport(text.replace(/^.*?(paste|from x|tweet)[:\s]*/i, ''));
      const card = issueConfirm(userId, { type: 'paste_import', legs: parsed.legs }, `Import ${parsed.legs.length} pasted legs`, g.policy.id);
      return done({ route: 'confirm', reply: parsed.note, confirmCard: card, toolCards: [toolCard('paste_import', 'pending_confirmation', `${parsed.legs.length} legs`)] });
    }
    if (['build_ticket', 'split_slip', 'reshape', 'edit_slip', 'screenshot_import'].includes(intent)) {
      let legs; let summary;
      // Caller slip legs are never trusted into a tool or confirm
      // card: rebuild each leg from the bundle pick, refuse unknown
      // picks and oversized slips.
      const current = normalizeSlip(slip);
      if (!current) return done({ ok: false, route: 'refused', reason: 'invalid_slip', reply: 'That slip does not match today bundle picks, so nothing was built from it.' });
      if (intent === 'build_ticket') {
        const n = Math.min(50, Number((text.match(/(\d+)\s*leg/) || [])[1] || 3));
        legs = [...bundle.picks].sort((a, b) => b.ev - a.ev).slice(0, n)
          .map((p) => ({ pickId: p.id, fixture: p.fixture, market: p.market, odds: p.odds, story: p.story }));
        summary = `Build ${legs.length} leg ticket from today bundle`;
      } else if (intent === 'split_slip') {
        const parts = splitSlip(current, 2); legs = current; summary = `Split slip into ${parts.length} parts`;
      } else if (intent === 'reshape') {
        const verb = /trim/i.test(text) ? 'trim' : /remove[ -]?risky/i.test(text) ? 'remove-risky' : /shuffle/i.test(text) ? 'shuffle-eligible' : /combine/i.test(text) ? 'combine' : 'change-markets';
        legs = reshapeSlip(current, verb, { maxLegs: Number((text.match(/(\d+)\s*leg/) || [])[1] || 3), seed: 7 });
        summary = `Reshape slip: ${verb}`;
      } else if (intent === 'edit_slip') {
        const target = current.find((l) => (l.altMarkets || []).some((a) => a.story === l.story));
        const alt = target?.altMarkets.find((a) => a.story === target.story);
        const swapped = target && alt ? swapLeg(current, target.pickId, alt.market) : { ok: false, reason: 'no_story_aligned_swap' };
        if (!swapped.ok) return done({ ok: false, route: 'refused', reason: swapped.reason, reply: 'No story-aligned swap is offered for that leg. Swaps never cross story.' });
        legs = swapped.slip; summary = `Swap ${target.fixture} to ${alt.market} (same story)`;
      } else {
        return done({ route: 'template', reply: 'Send the screenshot and the extracted legs will be shown for your confirmation. The image is deleted after parsing.' });
      }
      const card = issueConfirm(userId, { type: intent, legs }, summary, g.policy.id);
      return done({ route: 'confirm', reply: `${summary}. Confirm to charge 1 query.`, confirmCard: card, toolCards: [toolCard(intent, 'pending_confirmation', summary)], costPreview: card.cost });
    }

    // Free text only reaches a model (Q06). Token ceiling first (Q50).
    const ceiling = TOKEN_CEILINGS[g.policy.id];
    if (estTokens(text) > ceiling) {
      log({ userId, route: 'blocked', reason: 'token_ceiling_exceeded' });
      return base({ ok: false, route: 'blocked', reason: 'token_ceiling_exceeded', reply: 'That message is over your tier token ceiling. Shorten it or upgrade.' });
    }
    // A model answer is a charged query. Reserve synchronously so
    // concurrent calls cannot all pass the gate quota check.
    if (usageCount(userId) >= g.policy.quotas.queriesPerDay)
      return base({ ok: false, route: 'blocked', reason: 'quota_exceeded', banners: [{ kind: 'quota', text: 'Daily query quota reached. It resets at midnight WAT.' }], reply: 'Chat is not available on this tier or quota.' });
    addUsage(userId, 1);
    const prompt = `${wrapUntrusted(text, 'user_message')}\nBundle facts only: ${bundle.picks.map(pickLine).join(' ')}`;
    let provider = 'gemini'; let fellBack = false; let modelReceipt = null;
    try {
      const r = await providers.gemini?.({ message: prompt });
      if (r?.ok !== true || !r.text) throw new Error(r?.reason || 'gemini_unavailable');
      fellBack = Boolean(r.fallback);
      modelReceipt = r.receipt || (r.model ? { model: r.model, fallback: fellBack } : null);
      return finishModel(r.text);
    } catch {
      const stripped = stripForFallback(text);
      fellBack = true; provider = 'deepseek_fallback';
      try {
        const r = await providers.deepseek?.({ message: `${wrapUntrusted(stripped, 'user_message_stripped')}\nBundle facts only: ${bundle.picks.map(pickLine).join(' ')}` });
        if (r?.ok !== true || !r.text) throw new Error('deepseek_unavailable');
        return finishModel(r.text);
      } catch {
        addUsage(userId, -1);
        log({ userId, route: 'degraded', provider: null, fallbackStripped: true });
        return base({ ok: false, route: 'degraded', reason: 'providers_unavailable', banners: [{ kind: 'degraded', text: 'AI is degraded right now. Template answers still work. This is not a quota limit.' }], reply: 'AI providers are unavailable. Try a template question like: show today code.' });
      }
    }
    function finishModel(replyText) {
      const grounded = checkNumericGrounding(replyText, [JSON.stringify(bundle), text]);
      if (!grounded.ok) {
        addUsage(userId, -1);
        log({ userId, route: 'refused', reason: 'ungrounded_numbers', provider });
        return base({ ok: false, route: 'refused', reason: 'ungrounded_numbers', provider, reply: 'That answer carried numbers not in today bundle, so it was withheld. Numbers come from the bundle only.' });
      }
      return done({
        route: 'model', provider, fallbackStripped: fellBack, reply: replyText,
        receipt: { tokensInEst: estTokens(prompt), tokensOutEst: estTokens(replyText), queriesCharged: 1, ...(modelReceipt ? { model: modelReceipt.model, thinkingLevel: modelReceipt.thinkingLevel ?? null, fallback: Boolean(modelReceipt.fallback), usage: modelReceipt.usage ?? null, estimatedCostUsd: modelReceipt.estimatedCostUsd ?? null } : {}) },
      });
    }
  }

  async function confirm({ userId, token, action } = {}) {
    const row = confirms.get(token);
    if (!row || row.userId !== userId) return { ok: false, reason: 'confirm_token_invalid' };
    if (row.used || row.pending) return { ok: false, reason: 'confirm_token_used' };
    if (now() > row.expiresAtMs) return { ok: false, reason: 'confirm_token_expired' };
    let actionHash = null;
    try { if (action && typeof action === 'object') actionHash = sha(action); } catch { actionHash = null; }
    if (actionHash !== row.hash) return { ok: false, reason: 'confirm_hash_mismatch' };
    let policy;
    try { policy = getTierPolicy(row.tier); } catch { return { ok: false, reason: 'unknown_tier' }; }
    if (usageCount(userId) >= policy.quotas.queriesPerDay) return { ok: false, reason: 'quota_exceeded' };
    // Reserve token and quota synchronously, before any await, so
    // concurrent confirms cannot reuse the card or exceed quota.
    row.pending = true;
    addUsage(userId, 1);
    const g = await gate({ userId, tier: row.tier, skipQuota: true });
    if (!g.ok) { row.pending = false; addUsage(userId, -1); return { ok: false, reason: g.reason }; }
    row.used = true;
    row.pending = false;
    log({ userId, route: 'confirmed', action: action.type });
    return { ok: true, action, receipt: { queriesCharged: 1, queriesLeft: policy.quotas.queriesPerDay - usageCount(userId) } };
  }

  async function importScreenshot({ userId, tier, extraction, imageBytes } = {}) {
    const g = await gate({ userId, tier });
    if (!g.ok) return { ok: false, reason: g.reason, imageDeleted: true };
    const imageHash = imageBytes ? sha(Buffer.from(imageBytes).toString('base64')) : null;
    const valid = validateScreenshotExtraction(extraction);
    if (!valid.ok) return { ok: false, reason: valid.reason, imageDeleted: true, imageHash };
    const card = issueConfirm(userId, { type: 'screenshot_import', legs: valid.legs }, `Import ${valid.legs.length} screenshot legs`, g.policy.id);
    log({ userId, route: 'confirm', intent: 'screenshot_import' });
    return { ok: true, imageDeleted: true, imageHash, confirmCard: card, toolCards: [toolCard('screenshot_import', 'pending_confirmation', `${valid.legs.length} legs`)] };
  }

  // Q52 capability broker: short-lived scoped tool tokens.
  function issueToolToken({ userId, tool }) {
    if (typeof userId !== 'string' || !userId || typeof tool !== 'string' || !tool)
      throw new TypeError('userId and tool required');
    const expiresAtMs = now() + 2 * 60_000;
    const payload = JSON.stringify({ userId, tool, expiresAtMs, nonce: randomUUID() });
    return `${Buffer.from(payload).toString('base64url')}.${sign(payload)}`;
  }
  function verifyToolToken(token, tool, userId) {
    try {
      const [body, sig] = String(token).split('.');
      if (!body || !sig) return { ok: false, reason: 'invalid_token' };
      const payload = Buffer.from(body, 'base64url').toString();
      const expected = sign(payload);
      if (sig.length !== expected.length || !timingSafeEqual(Buffer.from(sig), Buffer.from(expected))) return { ok: false, reason: 'bad_signature' };
      const parsed = JSON.parse(payload);
      if (parsed.tool !== tool) return { ok: false, reason: 'wrong_scope' };
      if (userId !== undefined && parsed.userId !== userId) return { ok: false, reason: 'wrong_user' };
      if (!Number.isFinite(parsed.expiresAtMs) || now() > parsed.expiresAtMs) return { ok: false, reason: 'expired' };
      return { ok: true, userId: parsed.userId, tool: parsed.tool };
    } catch { return { ok: false, reason: 'invalid_token' }; }
  }

  return {
    handle, confirm, importScreenshot, enqueue, queueSnapshot,
    issueToolToken, verifyToolToken, routeLog,
    stream: (streamId, fromSeq = 1, userId) => {
      const row = streams.get(streamId);
      if (!row || (userId !== undefined && row.userId !== userId)) return { streamId, events: [] };
      const from = Math.max(1, Math.floor(Number(fromSeq)) || 1);
      return { streamId, events: row.events.filter((e) => e.seq >= from).map((e) => structuredClone(e)) };
    },
    exportConversation: (userId) => ({ userId, messages: [...(conversations.get(userId) || [])], disclosure: DISCLOSURE }),
    // Q51 honest result: deleted is true only when a stored conversation
    // actually existed and was removed. A repeat delete reports false.
    deleteConversation: (userId) => ({ deleted: conversations.delete(userId) }),
    modelCard: MODEL_CARD,
  };
}

// Real adapter shape behind config. Keys come from env or Secure Vault
// at deploy, never code. Without a key the adapter is unavailable and
// the agent degrades to template answers; no network call is made.
// Live proof is gated on an authorised key in the environment.
export function createProvidersFromEnv({ env = process.env, transport } = {}) {
  const fetchTransport = transport || (async ({ url, headers, body }) => {
    const res = await fetch(url, { method: 'POST', headers, body: JSON.stringify(body) });
    if (!res.ok) throw new Error(`provider_http_${res.status}`);
    return res.json();
  });
  const wrap = (fn) => async ({ message }) => fn({ message });
  return {
    gemini: wrap(geminiAdapter({ apiKey: env.GEMINI_API_KEY, transport: fetchTransport, model: resolveGeminiChatModel(env) })),
    deepseek: wrap(deepseekAdapter({ apiKey: env.DEEPSEEK_API_KEY, transport: fetchTransport, model: env.DEEPSEEK_MODEL || 'deepseek-chat' })),
    configured: { gemini: Boolean(env.GEMINI_API_KEY), deepseek: Boolean(env.DEEPSEEK_API_KEY) },
  };
}
