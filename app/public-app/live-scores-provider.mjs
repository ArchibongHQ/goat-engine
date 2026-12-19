// Live scores provider (Promise 7, Decision 58): day one is AI
// search, not a licensed feed. Gemini with Google Search grounding
// is the only score source. Two routes, same shape as chat:
// GEMINI_HELPER_PATH (Secure Vault helper, this process never holds
// a raw key) first, GEMINI_API_KEY direct second. With neither set
// the factory returns null and the route stays honestly
// unavailable. A score ships only when the reply proves search ran
// (grounding chunks or helper sources) and the row passes
// normalizeAiSearchScores. Ungrounded model text is dropped, never
// shown, because an ungrounded score is an invented score.
//
// Helper contract, documented in README.md: the helper runs as
// `python3 <helper> grounded <model> <prompt>` and prints one JSON
// line, {status, model, text, sources: [{url, title}]}, exiting
// non-zero on a non-200 status. text is the model reply; sources
// are the grounding sources the helper saw.
//
// DeepSeek is gated out of scoring on purpose. It has no search
// grounding here, so a fallback score would come from memory. On a
// Gemini vendor-side failure the answer is unavailable, not a
// DeepSeek guess, and no personal data is ever sent: the prompt
// carries team names only, stripped, with no user, market or
// selection fields.
import { execFile } from 'node:child_process';
import { normalizeAiSearchScores } from './product.mjs';
import { stripPersonalData } from './vendors.mjs';
import { resolveGeminiLiveScoresModel }
  from '../llm-adapters/src/gemini-models.js';

const MAX_FIXTURES = 50;

function runHelper(helperPath, args, timeoutMs) {
  return new Promise((resolve) => {
    execFile('python3', [helperPath, ...args],
      { timeout: timeoutMs, maxBuffer: 1024 * 1024 },
      (err, stdout) => {
        let data = null;
        try { data = JSON.parse(String(stdout).trim().split('\n').at(-1)); } catch { /* handled below */ }
        if (data && typeof data.status === 'number') return resolve(data);
        resolve({ status: null, text: '', sources: [],
          error: err?.code === 'ENOENT' ? 'helper_not_found' : 'helper_unavailable' });
      });
  });
}

const fixturesOf = (legs) => {
  const seen = new Set();
  const out = [];
  for (const leg of Array.isArray(legs) ? legs : []) {
    const home = stripPersonalData(String(leg?.home ?? '')).trim().slice(0, 80);
    const away = stripPersonalData(String(leg?.away ?? '')).trim().slice(0, 80);
    if (!home || !away || home === '[redacted]' || away === '[redacted]') continue;
    const key = `${home.toLowerCase()}|${away.toLowerCase()}`;
    if (seen.has(key)) continue;
    seen.add(key);
    out.push({ home, away });
    if (out.length >= MAX_FIXTURES) break;
  }
  return out;
};

const promptFor = (fixtures) => [
  'Search the web for the current live or final football score of each fixture below.',
  'Reply with a JSON array only, no prose. One object per fixture you found a sourced score for:',
  '{"home":"...","away":"...","homeGoals":0,"awayGoals":0,"minute":null,"finished":false,"sourceUrl":"https://..."}',
  'sourceUrl must be the https page the score came from. Omit any fixture you cannot source.',
  'Never guess a score. An empty array is a correct answer when nothing is sourced.',
  'Fixtures:',
  ...fixtures.map((f) => `- ${f.home} vs ${f.away}`),
].join('\n');

const parseRows = (text) => {
  const clean = String(text ?? '').trim().replace(/^```(?:json)?\s*/i, '').replace(/\s*```$/, '');
  let data = null;
  try { data = JSON.parse(clean); } catch { return []; }
  if (Array.isArray(data)) return data;
  return Array.isArray(data?.scores) ? data.scores : [];
};

export function createLiveScoreProvider({ env = process.env,
  fetchImpl = globalThis.fetch, now = () => Date.now(),
  runHelperImpl = runHelper } = {}) {
  if (!env.GEMINI_HELPER_PATH && !env.GEMINI_API_KEY) return null;
  // Live scores keep Flash-Lite. GEMINI_CHAT_MODEL never moves this.
  const model = resolveGeminiLiveScoresModel(env);

  const finish = (text, sources) => {
    // No grounding proof, no scores. This is the anti-invention gate.
    const grounded = (Array.isArray(sources) ? sources : [])
      .some((s) => /^https:\/\//.test(String(s?.url ?? s ?? '')));
    if (!grounded) return [];
    const seenAt = new Date(now()).toISOString();
    const rows = parseRows(text).map((r) => ({ ...r, observedAt: seenAt }));
    return normalizeAiSearchScores(rows, now()).scores;
  };

  return async function liveScoreProvider(legs) {
    const fixtures = fixturesOf(legs);
    if (!fixtures.length) return [];
    const prompt = promptFor(fixtures);
    if (env.GEMINI_HELPER_PATH) {
      const data = await runHelperImpl(env.GEMINI_HELPER_PATH,
        ['grounded', model, prompt],
        Number(env.GEMINI_HELPER_TIMEOUT_MS) || 70000);
      if (data.status !== 200 || !data.text) return [];
      return finish(data.text, data.sources);
    }
    try {
      const res = await fetchImpl(
        `https://generativelanguage.googleapis.com/v1beta/models/${model}:generateContent`,
        { method: 'POST',
          headers: { 'content-type': 'application/json', 'x-goog-api-key': env.GEMINI_API_KEY },
          body: JSON.stringify({
            contents: [{ parts: [{ text: prompt }] }],
            tools: [{ google_search: {} }],
          }),
          signal: AbortSignal.timeout(60000) });
      if (!res.ok) return [];
      const data = await res.json().catch(() => ({}));
      const candidate = data.candidates?.[0];
      const text = candidate?.content?.parts?.map((p) => p.text).join('') || '';
      const sources = (candidate?.groundingMetadata?.groundingChunks || [])
        .map((c) => ({ url: c?.web?.uri, title: c?.web?.title }));
      return finish(text, sources);
    } catch {
      return [];
    }
  };
}
