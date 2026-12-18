// Slice 5 deploy/vendor readiness: a configured vendor that is
// unreachable, hung or erroring must settle as a vendor-error shape,
// never throw into the caller and never look like success. Keys
// absent stay placeholder or refused per vendor, with zero network.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createVendorClients } from '../vendors.mjs';
import { flutterwaveSecondRail } from '../../blocked-slice/index.mjs';

const boom = async () => { throw new Error('net down'); };

test('ai chat settles vendor-error on DeepSeek network failure', async () => {
  const v = createVendorClients({ env: { DEEPSEEK_API_KEY: 'd' }, fetchImpl: boom });
  const r = await v.ai.chat({ prompt: 'hi' });
  assert.equal(r.ok, false);
  assert.equal(r.mode, 'vendor-error');
  assert.equal(r.provider, 'deepseek');
  assert.equal(r.reply, null);
});

test('ai chat settles vendor-error on Gemini direct failure, no fallback key', async () => {
  const v = createVendorClients({ env: { GEMINI_API_KEY: 'g' }, fetchImpl: boom });
  const r = await v.ai.chat({ prompt: 'hi' });
  assert.equal(r.ok, false);
  assert.equal(r.mode, 'vendor-error');
  assert.equal(r.provider, 'gemini');
  assert.equal(r.reply, null);
});

test('ai chat surfaces Gemini 400 as vendor-error with status, never masked', async () => {
  const v = createVendorClients({
    env: { GEMINI_API_KEY: 'g', DEEPSEEK_API_KEY: 'd' },
    fetchImpl: async () => ({ ok: false, status: 400, json: async () => ({}) }),
  });
  const r = await v.ai.chat({ prompt: 'hi' });
  assert.equal(r.ok, false);
  assert.equal(r.mode, 'vendor-error');
  assert.equal(r.provider, 'gemini');
  assert.equal(r.status, 400);
  assert.equal(r.reply, null);
});

test('flutterwave initialize and verify settle failed on network error', async () => {
  const rail = flutterwaveSecondRail({
    env: { FLUTTERWAVE_SECRET_KEY: 'FLWSECK_TEST-x' }, fetchImpl: boom,
  });
  const init = await rail.initialize({ reference: 'r1', amountMinor: 100 }, 'a@b.ng');
  assert.equal(init.ok, false);
  const verify = await rail.verify('r1');
  assert.equal(verify.ok, false);
  assert.equal(verify.status, 'unknown');
});

test('flutterwave calls carry a timeout signal', async () => {
  const seen = [];
  const rail = flutterwaveSecondRail({
    env: { FLUTTERWAVE_SECRET_KEY: 'FLWSECK_TEST-x' },
    fetchImpl: async (url, opts) => {
      seen.push(opts);
      return { ok: true, status: 200, json: async () => ({ status: 'success', data: { link: 'https://x' } }) };
    },
  });
  await rail.initialize({ reference: 'r1', amountMinor: 100 }, 'a@b.ng');
  assert.ok(seen[0].signal instanceof AbortSignal);
});
