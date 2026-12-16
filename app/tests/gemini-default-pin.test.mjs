// Gemini default model pin: every copy of the default must name the
// pinned model, because the old default 404s when GEMINI_MODEL is
// unset. Env override still wins wherever an env slot exists.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { geminiAdapter } from '../llm-adapters/src/index.js';
import { createProvidersFromEnv } from '../chat-agent/src/chat-agent.mjs';
import { createVendorClients } from '../public-app/vendors.mjs';
import { createClients } from '../liveproof-publicapp/liveproof.mjs';

const PINNED = 'gemini-3.5-flash-lite';
const reply = { candidates: [{ content: { parts: [{ text: 'ok' }] } }] };

test('llm-adapters geminiAdapter defaults to the pinned model, explicit model wins', async () => {
  const urls = [];
  const transport = async ({ url }) => { urls.push(url); return reply; };
  await geminiAdapter({ apiKey: 'k', transport })({ message: 'hi' });
  await geminiAdapter({ apiKey: 'k', transport, model: 'gemini-explicit' })({ message: 'hi' });
  assert.match(urls[0], new RegExp(`/models/${PINNED}:generateContent$`));
  assert.match(urls[1], /\/models\/gemini-explicit:generateContent$/);
});

test('chat-agent providers default to the pinned model, GEMINI_MODEL wins', async () => {
  const urls = [];
  const transport = async ({ url }) => { urls.push(url); return reply; };
  await createProvidersFromEnv({ env: { GEMINI_API_KEY: 'k' }, transport }).gemini({ message: 'hi' });
  await createProvidersFromEnv({ env: { GEMINI_API_KEY: 'k', GEMINI_MODEL: 'gemini-env' }, transport }).gemini({ message: 'hi' });
  assert.match(urls[0], new RegExp(`/models/${PINNED}:generateContent$`));
  assert.match(urls[1], /\/models\/gemini-env:generateContent$/);
});

test('public-app vendors default to the pinned model, GEMINI_MODEL wins', async () => {
  const urls = [];
  const fetchImpl = async (url) => {
    urls.push(url);
    return { ok: true, status: 200, json: async () => reply, text: async () => JSON.stringify(reply) };
  };
  await createVendorClients({ env: { GEMINI_API_KEY: 'k' }, fetchImpl }).ai.chat({ prompt: 'hi' });
  await createVendorClients({ env: { GEMINI_API_KEY: 'k', GEMINI_MODEL: 'gemini-env' }, fetchImpl }).ai.chat({ prompt: 'hi' });
  assert.match(urls[0], new RegExp(`/models/${PINNED}:generateContent$`));
  assert.match(urls[1], /\/models\/gemini-env:generateContent$/);
});

test('liveproof-publicapp defaults to the pinned model, GEMINI_MODEL wins', async () => {
  const urls = [];
  const fetchImpl = async (url) => {
    urls.push(url);
    return { ok: true, status: 200, json: async () => reply };
  };
  const base = { GEMINI_API_KEY: 'k', GEMINI_API_URL: 'http://127.0.0.1:9' };
  const entitlement = { tier: 'odogwu' };
  await createClients({ env: base, fetchImpl }).ai.chat({ prompt: 'hi', entitlement });
  await createClients({ env: { ...base, GEMINI_MODEL: 'gemini-env' }, fetchImpl }).ai.chat({ prompt: 'hi', entitlement });
  assert.match(urls[0], new RegExp(`/models/${PINNED}:generateContent$`));
  assert.match(urls[1], /\/models\/gemini-env:generateContent$/);
});

// Drift guard for the copies behaviour cannot reach cheaply (the
// public-app helper route) and against a copy reappearing anywhere in
// these files: no old default, and each env fallback names the pin.
test('no drift copy of the old Gemini default remains in the pinned files', () => {
  const files = {
    '../llm-adapters/src/index.js': 1,
    '../chat-agent/src/chat-agent.mjs': 1,
    '../liveproof-publicapp/liveproof.mjs': 1,
    '../public-app/vendors.mjs': 2,
  };
  for (const [rel, copies] of Object.entries(files)) {
    const src = readFileSync(new URL(rel, import.meta.url), 'utf8');
    assert.doesNotMatch(src, /gemini-2\.5-flash/, rel);
    assert.equal(src.split(`'${PINNED}'`).length - 1, copies, rel);
  }
});
