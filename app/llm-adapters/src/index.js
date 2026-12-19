// LLM adapters: Gemini free tier geo-fenced out of EEA/UK/CH, DeepSeek
// prepaid fallback. No live keys in this slice: transport is injected
// (tests pass mocks); without key+transport an adapter is unavailable
// and never touches the network. Billing and quota are checked in code
// BEFORE any model call; quota is charged once even on fallback.
// Personal data never goes to the fallback. Model is interface only:
// it never computes probabilities, odds or money (engine does).
import {
  DEFAULT_GEMINI_CHAT_MODEL, GEMINI_CHAT_FALLBACK_MODEL,
  geminiChatGenerationConfig, geminiChatThinkingLevel,
  geminiFallbackEligible, geminiReceipt, normalizeGeminiUsage,
} from './gemini-models.js';

export * from './gemini-models.js';
const FENCED = new Set(('AT BE BG HR CY CZ DK EE FI FR DE GR HU IE IT LV LT LU MT NL PL PT RO SK SI ES SE IS LI NO GB CH').split(' '));
const KNOWN = new Set([...FENCED, ...('NG GH KE ZA EG MA US CA BR IN AE SA TR JP AU NZ SG MX AR CO ID PH VN TH MY PK BD LK NP ET TZ UG CI CM SN AO ZM ZW BW MU RW').split(' ')]);
// Same personal data bar as the geo guard and chat fallback strip:
// email (incl. fullwidth and obfuscated), phone or identity numbers,
// credential disclosure, and labelled name, account, BVN or NIN. A
// label alone blocks, so a short account number cannot slip through.
const hasPII = (raw) => {
  const t = String(raw).replace(/＠/g, '@').replace(/[．。]/g, '.');
  return /[\w.+-]+\s*(?:@|\(at\)|\[at\])\s*[\w-]+/i.test(t)
    || /\b(password|pwd|otp|pin|bvn|nin)\b\s*(is|:|=)?\s*\S+/i.test(t)
    || /\b(my name is|account( number| no\.?)?|acct)\b\s*(is|:|=)?\s*\S+/i.test(t)
    || [...t.matchAll(/\+?\d[\d\s()./-]{7,}\d/g)].some(m => m[0].replace(/\D/g,'').length >= 10);
};

export function geminiAdapter({ apiKey, transport,
  model = DEFAULT_GEMINI_CHAT_MODEL,
  fallbackModel = GEMINI_CHAT_FALLBACK_MODEL } = {}) {
  const attempt = async (attemptModel, message) => {
    const generationConfig = geminiChatGenerationConfig(attemptModel);
    const res = await transport({
      url: `https://generativelanguage.googleapis.com/v1beta/models/${attemptModel}:generateContent`,
      headers: { 'x-goog-api-key': apiKey, 'content-type': 'application/json' },
      body: { contents: [{ role: 'user', parts: [{ text: message }] }],
        ...(generationConfig ? { generationConfig } : {}) },
    });
    const text = res?.candidates?.[0]?.content?.parts?.map(p => p.text || '').join('');
    if (!text) return { ok: false, reason: 'invalid_model_reply', model: attemptModel };
    return { ok: true, text, model: attemptModel,
      thinkingLevel: geminiChatThinkingLevel(attemptModel),
      usage: normalizeGeminiUsage(res) };
  };
  return async ({ message }) => {
    if (!apiKey || typeof transport !== 'function') return { ok: false, reason: 'provider_unavailable' };
    try {
      const r = await attempt(model, message);
      if (!r.ok) return r;
      return { ...r, fallback: false,
        receipt: geminiReceipt({ model: r.model, usage: r.usage }) };
    } catch (e) {
      const status = Number(String(e?.message || '').match(/(?:provider|vendor)_http_(\d+)/)?.[1]) || null;
      const reason = status ? `provider_http_${status}` : 'provider_unavailable';
      // Flash-Lite only on 429, 503 or timeout, always labelled.
      // Any other failure surfaces as itself.
      if (!fallbackModel || fallbackModel === model || !geminiFallbackEligible(status))
        return { ok: false, reason, model, status };
      try {
        const r = await attempt(fallbackModel, message);
        if (!r.ok) return { ...r, fallback: true, fallbackFrom: model, fallbackReason: reason };
        return { ...r, fallback: true, fallbackFrom: model, fallbackReason: reason,
          receipt: geminiReceipt({ model: r.model, usage: r.usage,
            fallback: true, fallbackFrom: model, fallbackReason: reason }) };
      } catch {
        return { ok: false, reason: 'provider_unavailable', model: fallbackModel,
          fallback: true, fallbackFrom: model, fallbackReason: reason };
      }
    }
  };
}

export function deepseekAdapter({ apiKey, transport, model = 'deepseek-chat' } = {}) {
  return async ({ message }) => {
    if (!apiKey || typeof transport !== 'function') return { ok: false, reason: 'provider_unavailable' };
    const res = await transport({
      url: 'https://api.deepseek.com/chat/completions',
      headers: { authorization: `Bearer ${apiKey}`, 'content-type': 'application/json' },
      body: { model, messages: [{ role: 'user', content: message }] },
    });
    const text = res?.choices?.[0]?.message?.content;
    return typeof text === 'string' && text ? { ok: true, text } : { ok: false, reason: 'invalid_model_reply' };
  };
}

export function createLlmRouter({ billing, quota, gemini, deepseek } = {}) {
  if (!billing?.check || !quota?.consume) throw new Error('billing and quota required');
  return {
    async complete({ userId, tier, countryCode, message } = {}) {
      if (!userId || !tier || typeof message !== 'string' || !message.trim())
        return { ok: false, reason: 'invalid_input' };
      const cc = typeof countryCode === 'string' ? countryCode.trim().toUpperCase() : null;
      const fenced = !cc || !KNOWN.has(cc) || FENCED.has(cc); // unknown fails closed
      if (fenced && hasPII(message)) return { ok: false, reason: 'personal_data_to_fallback_blocked' };
      const bill = await billing.check({ userId, tier });      // billing before LLM
      if (!bill?.ok) return { ok: false, reason: bill?.reason || 'unpaid' };
      const q = quota.consume(userId, tier, 'messages');       // quota before LLM, once
      if (!q?.ok) return { ok: false, reason: 'quota_exceeded' };
      const call = async (fn) => { try { const r = await fn({ message }); return r?.text ? { ok:true, text:r.text, model:r.model ?? null, fallback:Boolean(r.fallback), receipt:r.receipt ?? null } : { ok:false, reason:r?.reason || 'invalid_model_reply' }; } catch { return { ok:false, reason:'model_error' }; } };
      if (fenced) {
        const r = await call(deepseek);
        return r.ok ? { ok:true, text:r.text, provider:'deepseek_fallback' } : r;
      }
      const r = await call(gemini);
      if (r.ok) return { ok:true, text:r.text, provider:'gemini_free', model:r.model, fallback:r.fallback, receipt:r.receipt };
      if (hasPII(message)) return { ok:false, reason:'model_error' }; // never leak PII to fallback
      const f = await call(deepseek);
      return f.ok ? { ok:true, text:f.text, provider:'deepseek_fallback', fellBack:true } : f;
    },
  };
}
