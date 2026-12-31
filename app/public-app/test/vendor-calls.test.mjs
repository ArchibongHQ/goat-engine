// FN vendorCalls writers, 19 Dec 2026 WAT. Fake vendor only: no
// network, no real key, no spend. The writer records success,
// failure, latency and cost per vendor into the shared local store
// so admin vendor health is derived, stale or honestly unknown.
// Allowlist only: a planted secret, prompt, answer or env value
// must never reach the store.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { createVendorCallRecorder } from '../vendor-calls.mjs';
import { createVendorClients } from '../vendors.mjs';

const tmpRoot = process.env.TMPDIR || join(process.cwd(), '.tmp-test');
mkdirSync(tmpRoot, { recursive: true });
const storePath = (data = {}) => {
  const path = join(mkdtempSync(join(tmpRoot, 'vendor-calls-')), 'local-db.json');
  writeFileSync(path, JSON.stringify(data, null, 2));
  return path;
};
const read = (path) => JSON.parse(readFileSync(path, 'utf8'));

test('writer: success and failure merge into one allowlisted row per vendor', () => {
  const path = storePath({ users: [{ id: 'usr_1' }] });
  let t = Date.parse('2026-12-19T12:00:00.000Z');
  const rec = createVendorCallRecorder({ storePath: path, now: () => t });
  assert.equal(rec.record({ vendor: 'Gemini', operation: 'chat', outcome: 'success',
    latencyMs: 123.6, httpStatus: 200,
    cost: { currency: 'USD', amountMicro: 42 },
    credential: 'CANARY_SECRET', prompt: 'CANARY_PROMPT', answer: 'CANARY_ANSWER',
    env: { GEMINI_API_KEY: 'CANARY_ENV_VALUE' } }), true);
  t += 60_000;
  assert.equal(rec.record({ vendor: 'Gemini', operation: 'chat', outcome: 'failure',
    latencyMs: 900, httpStatus: 503, error: 'CANARY_ERROR_TEXT' }), true);
  assert.equal(rec.flush(), true);
  const data = read(path);
  assert.deepEqual(data.users, [{ id: 'usr_1' }], 'other collections preserved');
  assert.equal(data.vendorCalls.length, 1);
  const row = data.vendorCalls[0];
  assert.equal(row.vendor, 'Gemini');
  assert.equal(row.lastOutcome, 'failure');
  assert.equal(row.lastOperation, 'chat');
  assert.equal(row.lastLatencyMs, 900);
  assert.equal(row.lastHttpStatus, 503);
  assert.equal(row.lastSuccessfulCall, '2026-12-19T12:00:00.000Z');
  assert.equal(row.lastFailureAt, '2026-12-19T12:01:00.000Z');
  assert.equal(row.lastFailureClass, 'http_5xx');
  assert.equal(row.successCount, 1);
  assert.equal(row.failureCount, 1);
  assert.deepEqual(row.costTotalsMicro, { USD: 42 });
  assert.equal(data.vendorCallsUpdatedAt, '2026-12-19T12:01:00.000Z');
  const raw = readFileSync(path, 'utf8');
  for (const canary of ['CANARY_SECRET', 'CANARY_PROMPT', 'CANARY_ANSWER',
    'CANARY_ENV_VALUE', 'CANARY_ERROR_TEXT']) assert.ok(!raw.includes(canary), canary);
});

test('writer: unknown vendor, bad operation and bad outcome record nothing', () => {
  const path = storePath({});
  const rec = createVendorCallRecorder({ storePath: path });
  assert.equal(rec.record({ vendor: 'NotAVendor', operation: 'chat', outcome: 'success' }), false);
  assert.equal(rec.record({ vendor: 'Gemini', operation: 'chat; rm -rf', outcome: 'success' }), false);
  assert.equal(rec.record({ vendor: 'Gemini', operation: 'chat', outcome: 'maybe' }), false);
  assert.equal(rec.flush(), true);
  assert.equal(read(path).vendorCalls, undefined);
});

test('writer: corrupt store never throws and never rewrites the file', () => {
  const path = storePath({});
  writeFileSync(path, '{not json');
  const rec = createVendorCallRecorder({ storePath: path });
  assert.equal(rec.record({ vendor: 'Resend', operation: 'send', outcome: 'success', latencyMs: 5 }), true);
  assert.equal(rec.flush(), false);
  assert.equal(readFileSync(path, 'utf8'), '{not json');
});

test('writer: no store path keeps rows in memory only', () => {
  const rec = createVendorCallRecorder({});
  assert.equal(rec.record({ vendor: 'Upstash', operation: 'rate_limit', outcome: 'failure',
    failureClass: 'timeout', latencyMs: 5000 }), true);
  const rows = rec.list();
  assert.equal(rows.length, 1);
  assert.equal(rows[0].lastFailureClass, 'timeout');
  assert.equal(rows[0].lastSuccessfulCall, null);
});

test('vendors: fake Gemini success and fake Resend failure land in the store', async () => {
  const path = storePath({});
  const fetchImpl = async (url) => {
    if (String(url).includes('generativelanguage')) {
      return { ok: true, status: 200, json: async () => ({
        candidates: [{ content: { parts: [{ text: 'CANARY_ANSWER' }] } }],
        usageMetadata: { promptTokenCount: 1000, candidatesTokenCount: 500 },
      }) };
    }
    return { ok: false, status: 500, json: async () => ({ message: 'CANARY_VENDOR_BODY' }) };
  };
  const v = createVendorClients({
    env: { GEMINI_API_KEY: 'CANARY_ENV_VALUE', RESEND_API_KEY: 'CANARY_RESEND_KEY',
      RESEND_FROM: 'support@usedefter.app' },
    fetchImpl, vendorCallStorePath: path,
  });
  const chat = await v.ai.chat({ prompt: 'CANARY_PROMPT' });
  assert.equal(chat.ok, true);
  const mail = await v.email.send({ to: 'ada@example.com', subject: 'hi', text: 'CANARY_MAIL' });
  assert.equal(mail.ok, false);
  v.vendorCalls();
  const rows = Object.fromEntries(read(path).vendorCalls.map((r) => [r.vendor, r]));
  assert.equal(rows.Gemini.lastOutcome, 'success');
  assert.ok(rows.Gemini.lastSuccessfulCall);
  assert.ok(Number.isFinite(rows.Gemini.lastLatencyMs) && rows.Gemini.lastLatencyMs >= 0);
  assert.ok(rows.Gemini.costTotalsMicro.USD >= 0, 'gemini cost recorded in micro USD');
  assert.equal(rows.Resend.lastOutcome, 'failure');
  assert.equal(rows.Resend.lastFailureClass, 'http_5xx');
  const raw = JSON.stringify(read(path).vendorCalls);
  for (const canary of ['CANARY_ANSWER', 'CANARY_PROMPT', 'CANARY_ENV_VALUE',
    'CANARY_RESEND_KEY', 'CANARY_VENDOR_BODY', 'CANARY_MAIL', 'ada@example.com'])
    assert.ok(!raw.includes(canary), canary);
});

test('vendors: placeholder mode makes no call and records nothing', async () => {
  const path = storePath({});
  const v = createVendorClients({ env: {}, fetchImpl: async () => { throw new Error('net'); },
    vendorCallStorePath: path });
  const mail = await v.email.send({ to: 'ada@example.com', subject: 'hi', text: 'x' });
  assert.equal(mail.mode, 'local-placeholder');
  v.vendorCalls();
  assert.equal(read(path).vendorCalls, undefined);
});
