// Gemini readiness definition, lane 4490 from lane 4482 step 2.
// Peter decision 28 December 2026: DeepSeek is a user chat fallback
// only, after Flash-Lite, with personal data stripped. It is never
// a Gemini substitute for board, judge, or gap-fill inference, and
// production ai configured still means Gemini present.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { vendorStatus, validateVendorEnv } from '../local-services.mjs';

test('ai facts are separate named booleans, values never leave', () => {
  const ai = vendorStatus({ GEMINI_API_KEY: 'g', DEEPSEEK_API_KEY: 'd' }).ai;
  assert.equal(ai.geminiConfigured, true);
  assert.equal(ai.deepseekConfigured, true);
  assert.equal(ai.helperConfigured, false);
  assert.equal(JSON.stringify(ai).includes('"g"'), false);
});

test('DeepSeek only locally: configured, Gemini fact false', () => {
  const ai = vendorStatus({ DEEPSEEK_API_KEY: 'd' }).ai;
  assert.equal(ai.configured, true);
  assert.equal(ai.geminiConfigured, false);
  assert.equal(ai.deepseekConfigured, true);
});

test('helper only locally: configured through helper fact', () => {
  const ai = vendorStatus({ GEMINI_HELPER_PATH: '/helper.py' }).ai;
  assert.equal(ai.configured, true);
  assert.equal(ai.helperConfigured, true);
  assert.equal(ai.geminiConfigured, false);
});

test('Gemini key only: configured in both environments', () => {
  assert.equal(vendorStatus({ GEMINI_API_KEY: 'g' }).ai.configured, true);
  const prod = vendorStatus({ NODE_ENV: 'production', GEMINI_API_KEY: 'g' }).ai;
  assert.equal(prod.configured, true);
  assert.equal(prod.partial, false);
  assert.deepEqual(prod.missing, []);
});

test('empty: placeholder with all facts false', () => {
  const ai = vendorStatus({}).ai;
  assert.equal(ai.configured, false);
  assert.equal(ai.mode, 'local-placeholder');
  assert.equal(ai.geminiConfigured, false);
  assert.equal(ai.deepseekConfigured, false);
  assert.equal(ai.helperConfigured, false);
});

test('production DeepSeek only: partial, Gemini missing named', () => {
  const env = { NODE_ENV: 'production', DEEPSEEK_API_KEY: 'd' };
  const ai = vendorStatus(env).ai;
  assert.equal(ai.configured, false);
  assert.equal(ai.partial, true);
  assert.equal(ai.mode, 'vendor-misconfigured');
  assert.deepEqual(ai.missing, ['GEMINI_API_KEY']);
  const issue = validateVendorEnv(env).issues
    .find((i) => i.vendor === 'ai' && i.code === 'partial_configuration');
  assert.deepEqual(issue.missing, ['GEMINI_API_KEY']);
});

test('production helper only: partial, Gemini missing named', () => {
  const ai = vendorStatus({ GOAT_ENV: 'production', GEMINI_HELPER_PATH: '/h.py' }).ai;
  assert.equal(ai.configured, false);
  assert.equal(ai.partial, true);
  assert.deepEqual(ai.missing, ['GEMINI_API_KEY']);
});

test('production Gemini plus DeepSeek fallback: configured', () => {
  const ai = vendorStatus({
    NODE_ENV: 'production', GEMINI_API_KEY: 'g', DEEPSEEK_API_KEY: 'd',
  }).ai;
  assert.equal(ai.configured, true);
  assert.equal(ai.deepseekConfigured, true);
});
