// Canonical Gemini model choices (Peter, 19 Dec 2026).
// User chats default to Helium at medium thinking. Flash-Lite is
// only a labelled fallback when Helium fails with 429, 503 or a
// timeout, and it stays the live-scores default. The two surfaces
// have separate env slots so one change never moves the other:
// GEMINI_CHAT_MODEL for user chat, GEMINI_LIVE_SCORES_MODEL (or the
// legacy GEMINI_MODEL) for live scores. Engine analysis, the
// verifier and the Q45 eval pin are not user chat and do not read
// these constants.
export const DEFAULT_GEMINI_CHAT_MODEL = 'gemini-helium';
export const GEMINI_CHAT_FALLBACK_MODEL = 'gemini-3.5-flash-lite';
export const DEFAULT_GEMINI_LIVE_SCORES_MODEL = 'gemini-3.5-flash-lite';
export const GEMINI_CHAT_THINKING_LEVEL = 'MEDIUM';

// Published prices, USD per 1M tokens, checked 19 Dec 2026. Output
// price covers visible reply plus thinking tokens. Estimates only:
// the vendor bill is the source of truth.
export const GEMINI_PRICING_USD_PER_1M = Object.freeze({
  'gemini-helium': Object.freeze({ input: 1.5, output: 7.5 }),
  'gemini-3.5-flash-lite': Object.freeze({ input: 0.25, output: 1.5 }),
});

export const resolveGeminiChatModel = (env = {}) =>
  env.GEMINI_CHAT_MODEL || DEFAULT_GEMINI_CHAT_MODEL;

export const resolveGeminiLiveScoresModel = (env = {}) =>
  env.GEMINI_LIVE_SCORES_MODEL || env.GEMINI_MODEL
  || DEFAULT_GEMINI_LIVE_SCORES_MODEL;

// Medium thinking is locked for Helium user chat. Other models keep
// the provider default, so an env override never sends a parameter
// that model may not accept.
export const geminiChatThinkingLevel = (model) =>
  model === DEFAULT_GEMINI_CHAT_MODEL ? GEMINI_CHAT_THINKING_LEVEL : null;

export const geminiChatGenerationConfig = (model) => {
  const thinkingLevel = geminiChatThinkingLevel(model);
  return thinkingLevel ? { thinkingConfig: { thinkingLevel } } : undefined;
};

// Only these failures may fall back. A 400, 401 or 403 is a config
// fault the operator must see, never masked by a second model.
export const geminiFallbackEligible = (status) =>
  status === 429 || status === 503 || status === null;

const count = (v) => (Number.isFinite(Number(v)) && Number(v) >= 0
  ? Number(v) : null);

// Accepts a generateContent response, its usageMetadata, or a helper
// usage object. Returns null when the vendor sent no counts, so a
// receipt never invents tokens.
export function normalizeGeminiUsage(source) {
  const u = source?.usageMetadata || source?.usage || source;
  if (!u || typeof u !== 'object') return null;
  const inputTokens = count(u.promptTokenCount ?? u.inputTokens);
  const outputTokens = count(u.candidatesTokenCount ?? u.outputTokens);
  const thoughtsTokens = count(u.thoughtsTokenCount ?? u.thoughtsTokens) ?? 0;
  if (inputTokens === null && outputTokens === null) return null;
  const totalTokens = count(u.totalTokenCount ?? u.totalTokens)
    ?? (inputTokens ?? 0) + (outputTokens ?? 0) + thoughtsTokens;
  return {
    inputTokens: inputTokens ?? 0,
    outputTokens: outputTokens ?? 0,
    thoughtsTokens,
    totalTokens,
  };
}

export function estimateGeminiCostUsd(model, usage) {
  const price = GEMINI_PRICING_USD_PER_1M[model];
  if (!price || !usage) return null;
  const cost = (usage.inputTokens * price.input
    + (usage.outputTokens + usage.thoughtsTokens) * price.output) / 1e6;
  return Math.round(cost * 1e9) / 1e9;
}

// The receipt always names the model that actually answered.
export function geminiReceipt({ model, usage = null, fallback = false,
  fallbackFrom = null, fallbackReason = null } = {}) {
  return {
    model,
    thinkingLevel: geminiChatThinkingLevel(model),
    fallback,
    ...(fallback ? { fallbackFrom, fallbackReason } : {}),
    usage,
    estimatedCostUsd: estimateGeminiCostUsd(model, usage),
  };
}
