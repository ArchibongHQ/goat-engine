import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  assertPublicHttpsUrl, isPublicIp, createGuardedWebhookTransport,
} from '../src/webhook-transport.js';
import { createWebhookDispatcher } from '../src/webhooks.js';

const SECRET = 'whsec_' + Buffer.from('cp40-test-signing-key-0123456789').toString('base64');
const publicLookup = async () => [{ address: '93.184.216.34', family: 4 }];
const req = (url = 'https://hooks.example.com/defter') => ({
  url,
  method: 'POST',
  headers: { 'content-type': 'application/json', 'webhook-id': 'evt_1' },
  body: '{"id":"evt_1"}',
});

// SSRF: literal destinations that must never be dialled.
test('url guard refuses private, loopback, metadata and reserved literals', () => {
  const bad = [
    'https://127.0.0.1/hook',
    'https://0x7f000001/hook', // hex form, URL parser normalises
    'https://2130706433/hook', // decimal form
    'https://0177.0.0.1/hook', // octal form
    'https://10.0.0.5/hook',
    'https://172.16.0.1/hook',
    'https://172.31.255.255/hook',
    'https://192.168.1.1/hook',
    'https://169.254.169.254/latest/meta-data/',
    'https://100.64.0.1/hook',
    'https://0.0.0.0/hook',
    'https://224.0.0.1/hook',
    'https://255.255.255.255/hook',
    'https://192.0.2.10/hook',
    'https://[::1]/hook',
    'https://[::]/hook',
    'https://[fe80::1]/hook',
    'https://[fd00::1]/hook',
    'https://[ff02::1]/hook',
    'https://[::ffff:127.0.0.1]/hook', // v4-mapped loopback
    'https://[::ffff:7f00:1]/hook',
    'https://[64:ff9b::a9fe:a9fe]/hook', // NAT64 embedding metadata IP
    'https://[2001:db8::1]/hook',
    'https://[2002:7f00:1::]/hook', // 6to4 embedding loopback
  ];
  for (const url of bad) {
    assert.throws(() => assertPublicHttpsUrl(url), /public destination/, url);
  }
});

test('url guard refuses internal names, odd ports, credentials, fragments', () => {
  const bad = [
    'https://localhost/hook',
    'https://localhost./hook',
    'https://api.localhost/hook',
    'https://db.internal/hook',
    'https://printer.local/hook',
    'https://router.home.arpa/hook',
    'https://metadata/hook', // single label intranet name
    'https://under_score.example.com/hook',
    'http://hooks.example.com/hook',
    'https://user:pass@hooks.example.com/hook',
    'https://hooks.example.com:8443/hook',
    'https://hooks.example.com:22/hook',
    'https://hooks.example.com/hook#frag',
    'not a url',
  ];
  for (const url of bad) assert.throws(() => assertPublicHttpsUrl(url), /webhook url/, url);
});

test('url guard accepts public names and public literals on 443', () => {
  assert.equal(
    assertPublicHttpsUrl('https://hooks.example.com:443/hook?x=1'),
    'https://hooks.example.com/hook?x=1');
  assert.equal(assertPublicHttpsUrl('https://93.184.216.34/hook'),
    'https://93.184.216.34/hook');
  assert.equal(assertPublicHttpsUrl('https://[2606:4700:4700::1111]/hook'),
    'https://[2606:4700:4700::1111]/hook');
  assert.equal(isPublicIp('8.8.8.8'), true);
  assert.equal(isPublicIp('172.32.0.1'), true); // just outside 172.16/12
  assert.equal(isPublicIp('not-an-ip'), false);
});

// DNS rebinding shape: the name is fine, the answer is not.
test('transport refuses when any resolved address is not public', async () => {
  let fetches = 0;
  const fetchImpl = async () => { fetches += 1; return { status: 200 }; };
  for (const answers of [
    [{ address: '127.0.0.1', family: 4 }],
    [{ address: '93.184.216.34', family: 4 }, { address: '10.0.0.1', family: 4 }],
    [{ address: '::1', family: 6 }],
    [{ address: '::ffff:169.254.169.254', family: 6 }],
    [],
  ]) {
    const send = createGuardedWebhookTransport({
      fetchImpl, lookup: async () => answers,
    });
    await assert.rejects(send(req()), /could not be verified/);
  }
  const dnsDown = createGuardedWebhookTransport({
    fetchImpl,
    lookup: async () => { throw new Error('ENOTFOUND hooks.example.com'); },
  });
  await assert.rejects(dnsDown(req()), /could not be verified/);
  assert.equal(fetches, 0);
});

test('transport sends once, manual redirect, and strips the reply to status', async () => {
  const calls = [];
  const send = createGuardedWebhookTransport({
    lookup: publicLookup,
    fetchImpl: async (url, init) => {
      calls.push({ url, init });
      return {
        status: 302,
        headers: { location: 'https://169.254.169.254/', 'retry-after': '5' },
        body: 'internal detail',
      };
    },
  });
  const out = await send(req());
  assert.equal(calls.length, 1); // redirect to metadata address not followed
  assert.equal(calls[0].init.redirect, 'manual');
  assert.equal(calls[0].init.method, 'POST');
  assert.ok(calls[0].init.signal instanceof AbortSignal);
  assert.deepEqual(out, { status: 302, headers: { 'retry-after': '5' } });
});

test('transport timeout aborts a hung receiver and a hung lookup', async () => {
  let sawAbort = false;
  const hung = createGuardedWebhookTransport({
    lookup: publicLookup,
    timeoutMs: 25,
    fetchImpl: (url, init) => new Promise((resolve, reject) => {
      init.signal.addEventListener('abort', () => {
        sawAbort = true;
        reject(new Error('aborted'));
      });
    }),
  });
  await assert.rejects(hung(req()), /timed out/);
  assert.equal(sawAbort, true);

  const hungDns = createGuardedWebhookTransport({
    lookup: () => new Promise(() => {}),
    timeoutMs: 25,
    fetchImpl: async () => ({ status: 200 }),
  });
  await assert.rejects(hungDns(req()), /timed out/);
});

test('transport refuses smuggled headers, non-POST and oversize bodies', async () => {
  let fetches = 0;
  const send = createGuardedWebhookTransport({
    lookup: publicLookup,
    fetchImpl: async () => { fetches += 1; return { status: 200 }; },
  });
  await assert.rejects(
    send({ ...req(), headers: { authorization: 'Bearer x' } }), /header/);
  await assert.rejects(
    send({ ...req(), headers: { 'webhook-id': 'a\r\nx-evil: 1' } }), /header/);
  await assert.rejects(send({ ...req(), method: 'GET' }), /POST/);
  await assert.rejects(send({ ...req(), body: 'x'.repeat(70_000) }), /too large/);
  assert.equal(fetches, 0);
});

test('transport errors carry no url, host or upstream detail', async () => {
  const send = createGuardedWebhookTransport({
    lookup: publicLookup,
    fetchImpl: async () => { throw new Error('connect hooks.example.com secret-ish'); },
  });
  const err = await send(req()).catch((e) => e);
  assert.match(err.message, /transport failed/);
  assert.ok(!err.message.includes('hooks.example.com'));
  assert.ok(!err.message.includes('secret-ish'));
  const noStatus = createGuardedWebhookTransport({
    lookup: publicLookup, fetchImpl: async () => ({}),
  });
  await assert.rejects(noStatus(req()), /no usable status/);
});

test('transport wiring refuses a silly timeout or missing fetch', () => {
  assert.throws(
    () => createGuardedWebhookTransport({ fetchImpl: async () => ({}), timeoutMs: 0 }),
    /timeoutMs/);
  assert.throws(
    () => createGuardedWebhookTransport({ fetchImpl: async () => ({}), timeoutMs: 60_000 }),
    /timeoutMs/);
  assert.throws(() => createGuardedWebhookTransport({ fetchImpl: null }), /fetch/);
});

// Seam: dispatcher plus guarded transport, end to end offline.
test('dispatcher over guarded transport delivers; private target never sends', async () => {
  const calls = [];
  const send = createGuardedWebhookTransport({
    lookup: publicLookup,
    fetchImpl: async (url, init) => { calls.push({ url, init }); return { status: 200 }; },
  });
  const d = createWebhookDispatcher({
    secret: SECRET, send, sleep: async () => {}, random: () => 0,
  });
  const ok = await d.deliver({
    url: 'https://hooks.example.com/defter',
    type: 'track.updated', data: { slipId: 's1' },
  });
  assert.equal(ok.status, 'delivered');
  assert.equal(calls.length, 1);
  assert.ok(calls[0].init.headers['webhook-signature'].startsWith('v1,'));
  await assert.rejects(
    d.deliver({
      url: 'https://169.254.169.254/latest/meta-data/',
      type: 'track.updated', data: {},
    }),
    /public destination/);
  assert.equal(calls.length, 1);
});
