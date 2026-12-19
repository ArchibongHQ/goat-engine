// Gemini user-chat model pin (Peter, 19 Dec 2026): Helium is the
// default for user chats at medium thinking. Flash-Lite is only a
// labelled fallback on 429, 503 or timeout. Live scores keep their
// own Flash-Lite default and their own env slot, so changing chat
// never silently changes scoring.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { geminiAdapter } from '../llm-adapters/src/index.js';
import { createProvidersFromEnv } from '../chat-agent/src/chat-agent.mjs';
import { createVendorClients } from '../public-app/vendors.mjs';
import { createLiveScoreProvider } from '../public-app/live-scores-provider.mjs';
import { createClients } from '../liveproof-publicapp/liveproof.mjs';

const HELIUM = 'gemini-helium';
const FALLBACK = 'gemini-3.5-flash-lite';
const reply = (usageMetadata) => ({
  candidates: [{ content: { parts: [{ text: 'ok' }] } }],
  ...(usageMetadata ? { usageMetadata } : {}),
});

test('llm-adapters defaults to Helium medium, explicit model wins', async () => {
  const calls = [];
  const transport = async (call) => { calls.push(call); return reply(); };
  const r = await geminiAdapter({ apiKey: 'k', transport })({ message: 'hi' });
  await geminiAdapter({ apiKey: 'k', transport, model: 'gemini-explicit' })({ message: 'hi' });
  assert.match(calls[0].url, new RegExp(`/models/${HELIUM}:generateContent$`));
  assert.equal(calls[0].body.generationConfig.thinkingConfig.thinkingLevel, 'MEDIUM');
  assert.equal(r.model, HELIUM);
  assert.equal(r.thinkingLevel, 'MEDIUM');
  assert.equal(r.fallback, false);
  assert.match(calls[1].url, /\/models\/gemini-explicit:generateContent$/);
});

test('adapter falls back to Flash-Lite only on 429 or 503, labelled', async () => {
  for (const status of [429, 503]) {
    const urls = [];
    const transport = async ({ url }) => {
      urls.push(url);
      if (urls.length === 1) throw new Error(`provider_http_${status}`);
      return reply({ promptTokenCount: 10, candidatesTokenCount: 5, thoughtsTokenCount: 2, totalTokenCount: 17 });
    };
    const r = await geminiAdapter({ apiKey: 'k', transport })({ message: 'hi' });
    assert.equal(r.ok, true);
    assert.equal(r.model, FALLBACK);
    assert.equal(r.fallback, true);
    assert.equal(r.fallbackFrom, HELIUM);
    assert.equal(r.fallbackReason, `provider_http_${status}`);
    assert.equal(r.receipt.model, FALLBACK);
    assert.equal(r.receipt.usage.inputTokens, 10);
    assert.equal(r.receipt.usage.outputTokens, 5);
    assert.equal(r.receipt.usage.thoughtsTokens, 2);
    assert.equal(r.receipt.estimatedCostUsd, 0.000013);
  }
  const urls = [];
  const badRequest = async ({ url }) => { urls.push(url); throw new Error('provider_http_400'); };
  const r = await geminiAdapter({ apiKey: 'k', transport: badRequest })({ message: 'hi' });
  assert.equal(r.ok, false);
  assert.equal(urls.length, 1, '400 must surface, never fall back');
});

test('chat-agent providers default to Helium, GEMINI_CHAT_MODEL wins, GEMINI_MODEL does not', async () => {
  const urls = [];
  const transport = async ({ url }) => { urls.push(url); return reply(); };
  await createProvidersFromEnv({ env: { GEMINI_API_KEY: 'k', GEMINI_MODEL: 'gemini-live-scores' }, transport }).gemini({ message: 'hi' });
  await createProvidersFromEnv({ env: { GEMINI_API_KEY: 'k', GEMINI_CHAT_MODEL: 'gemini-env' }, transport }).gemini({ message: 'hi' });
  assert.match(urls[0], new RegExp(`/models/${HELIUM}:generateContent$`));
  assert.match(urls[1], /\/models\/gemini-env:generateContent$/);
});

test('public-app vendors default to Helium medium with priced receipt, chat env wins', async () => {
  const calls = [];
  const fetchImpl = async (url, opts) => {
    calls.push({ url, body: JSON.parse(opts.body) });
    return { ok: true, status: 200, json: async () => reply({ promptTokenCount: 1000, candidatesTokenCount: 100, thoughtsTokenCount: 50, totalTokenCount: 1150 }) };
  };
  const r = await createVendorClients({ env: { GEMINI_API_KEY: 'k', GEMINI_MODEL: 'gemini-live-scores' }, fetchImpl }).ai.chat({ prompt: 'hi' });
  assert.match(calls[0].url, new RegExp(`/models/${HELIUM}:generateContent$`));
  assert.equal(calls[0].body.generationConfig.thinkingConfig.thinkingLevel, 'MEDIUM');
  assert.equal(r.model, HELIUM);
  assert.equal(r.thinkingLevel, 'MEDIUM');
  assert.equal(r.fallback, false);
  assert.equal(r.receipt.model, HELIUM);
  assert.deepEqual(r.receipt.usage, { inputTokens: 1000, outputTokens: 100, thoughtsTokens: 50, totalTokens: 1150 });
  assert.equal(r.receipt.estimatedCostUsd, 0.002625);
  await createVendorClients({ env: { GEMINI_API_KEY: 'k', GEMINI_CHAT_MODEL: 'gemini-env' }, fetchImpl }).ai.chat({ prompt: 'hi' });
  assert.match(calls[1].url, /\/models\/gemini-env:generateContent$/);
});

test('public-app vendor 503 falls back to Flash-Lite and receipt names it', async () => {
  const urls = [];
  const fetchImpl = async (url) => {
    urls.push(url);
    if (urls.length === 1) return { ok: false, status: 503, json: async () => ({}) };
    return { ok: true, status: 200, json: async () => reply({ promptTokenCount: 20, candidatesTokenCount: 4, totalTokenCount: 24 }) };
  };
  const r = await createVendorClients({ env: { GEMINI_API_KEY: 'k' }, fetchImpl }).ai.chat({ prompt: 'hi' });
  assert.match(urls[0], new RegExp(`/models/${HELIUM}:generateContent$`));
  assert.match(urls[1], new RegExp(`/models/${FALLBACK}:generateContent$`));
  assert.equal(r.model, FALLBACK);
  assert.equal(r.fallback, true);
  assert.equal(r.fallbackFrom, HELIUM);
  assert.equal(r.receipt.model, FALLBACK);
});

test('live scores stay on Flash-Lite and ignore the chat env slot', async () => {
  const seen = [];
  const provider = createLiveScoreProvider({
    env: { GEMINI_HELPER_PATH: '/helper.py', GEMINI_CHAT_MODEL: HELIUM },
    runHelperImpl: async (path, args) => {
      seen.push(args);
      return { status: 200, text: '[]', sources: [{ url: 'https://example.com/score' }] };
    },
  });
  await provider([{ home: 'Arsenal', away: 'Chelsea' }]);
  assert.equal(seen[0][1], FALLBACK);
});

test('liveproof-publicapp defaults to Helium, GEMINI_CHAT_MODEL wins', async () => {
  const calls = [];
  const fetchImpl = async (url, opts) => {
    calls.push({ url, body: JSON.parse(opts.body) });
    return { ok: true, status: 200, json: async () => reply() };
  };
  const base = { GEMINI_API_KEY: 'k', GEMINI_API_URL: 'http://127.0.0.1:9' };
  const entitlement = { tier: 'odogwu' };
  const r = await createClients({ env: base, fetchImpl }).ai.chat({ prompt: 'hi', entitlement });
  await createClients({ env: { ...base, GEMINI_CHAT_MODEL: 'gemini-env' }, fetchImpl }).ai.chat({ prompt: 'hi', entitlement });
  assert.match(calls[0].url, new RegExp(`/models/${HELIUM}:generateContent$`));
  assert.equal(calls[0].body.generationConfig.thinkingConfig.thinkingLevel, 'MEDIUM');
  assert.equal(r.model, HELIUM);
  assert.match(calls[1].url, /\/models\/gemini-env:generateContent$/);
});

test('no drift copy of a Gemini model id remains in the chat files', () => {
  const files = [
    '../llm-adapters/src/index.js',
    '../chat-agent/src/chat-agent.mjs',
    '../liveproof-publicapp/liveproof.mjs',
    '../public-app/vendors.mjs',
    '../public-app/live-scores-provider.mjs',
  ];
  for (const rel of files) {
    const src = readFileSync(new URL(rel, import.meta.url), 'utf8');
    assert.doesNotMatch(src, /gemini-helium|gemini-3\.5-flash-lite/, rel);
  }
});
