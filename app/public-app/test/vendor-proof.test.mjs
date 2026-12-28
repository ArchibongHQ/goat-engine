// Vendor47 offline proof: every adapter fails closed on partial,
// malformed or production-missing config with zero network, and the
// configured shapes round trip against injected fakes. No live call,
// no key, no money. Live proof still needs each vendor account.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createVendorClients, validateVendorEnv } from '../vendors.mjs';
import { vendorStatus } from '../local-services.mjs';

const noNetwork = () => { throw new Error('network must not be called'); };
const fake = (calls, handler) => async (url, opts = {}) => {
  calls.push({ url, opts });
  return handler(url, opts);
};
const jsonRes = (body, status = 200) => ({
  ok: status < 300, status,
  json: async () => body, text: async () => JSON.stringify(body),
});

test('env validation names partial and malformed config, never values', () => {
  const r = validateVendorEnv({
    UPSTASH_REDIS_REST_URL: 'http://up.example', SENTRY_DSN: 'not-a-dsn',
    RESEND_API_KEY: 're_secret_value', PAYSTACK_SECRET_KEY: 'sk_live_secret',
    DATABASE_URL: 'mysql://u:p@host/db',
  });
  assert.equal(r.ok, false);
  const codes = r.issues.map((i) => `${i.vendor}:${i.code}`).sort();
  assert.ok(codes.includes('cache:partial_configuration'));
  assert.ok(codes.includes('cache:malformed_configuration'));
  assert.ok(codes.includes('errors:malformed_configuration'));
  assert.ok(codes.includes('email:partial_configuration'));
  assert.ok(codes.includes('payments:live_money_gated'));
  assert.ok(codes.includes('database:malformed_configuration'));
  assert.doesNotMatch(JSON.stringify(r), /secret|mysql|up\.example/);
  assert.equal(vendorStatus({ UPSTASH_REDIS_REST_URL: 'https://up.example' }).cache.mode,
    'vendor-misconfigured');
  assert.deepEqual(vendorStatus({}).analytics.missing, ['UMAMI_URL', 'UMAMI_WEBSITE_ID']);
});

test('production with no vendors fails closed everywhere, zero network', async () => {
  const v = createVendorClients({ env: { NODE_ENV: 'production' }, fetchImpl: noNetwork });
  assert.equal(v.validation().ok, false);
  for (const r of [
    await v.email.send({ to: 'a@b.ng', subject: 'Hi', text: 'x' }),
    await v.cache.rateLimit({ key: 'k' }),
    await v.errors.capture(new Error('boom')),
    await v.storage.putObject({ key: 'a.json', body: '{}' }),
    await v.storage.getObject({ key: 'a.json' }),
    await v.analytics.track({ name: 'pageview', consent: true }),
    await v.payments.paystackInitialize({ email: 'a@b.ng', amountMinor: 100, reference: 'r1' }),
    await v.payments.paystackVerify('r1'),
    await v.payments.bachsCheckout({ email: 'a@b.ng', amountMinor: 100, reference: 'r1' }),
    await v.auth.clerkVerifySession('sess_1'),
    await v.database.neonQuery('select 1'),
    await v.ai.chat({ prompt: 'hello' }),
  ]) {
    assert.equal(r.ok, false, JSON.stringify(r));
    assert.equal(r.mode, 'vendor-error', JSON.stringify(r));
  }
  const rl = await v.cache.rateLimit({ key: 'k' });
  assert.equal(rl.allowed, false);
});

test('partial config fails closed instead of placeholder success', async () => {
  const v = createVendorClients({
    env: { RESEND_API_KEY: 're_x', UPSTASH_REDIS_REST_URL: 'https://up.example',
      UMAMI_URL: 'https://gateway.umami.is', R2_BUCKET: 'bkt' },
    fetchImpl: noNetwork,
  });
  assert.equal((await v.email.send({ to: 'a@b.ng', subject: 'Hi', text: 'x' })).reason,
    'partial_configuration');
  assert.equal((await v.cache.rateLimit({ key: 'k' })).allowed, false);
  assert.equal((await v.analytics.track({ name: 'pageview', consent: true })).tracked, false);
  assert.equal((await v.storage.putObject({ key: 'a.json', body: '{}' })).stored, null);
});

test('Resend, Upstash, Sentry, Umami configured shapes and failures', async () => {
  const calls = [];
  const env = {
    RESEND_API_KEY: 're_test', RESEND_FROM: 'GOAT AI <hello@usegoatai.com>',
    UPSTASH_REDIS_REST_URL: 'https://up.example', UPSTASH_REDIS_REST_TOKEN: 'tok',
    SENTRY_DSN: 'https://publickey@o1.ingest.sentry.io/42',
    UMAMI_URL: 'https://gateway.umami.is', UMAMI_WEBSITE_ID: 'site1',
  };
  const v = createVendorClients({ env, fetchImpl: fake(calls, (url) => {
    if (url.includes('up.example')) return jsonRes([{ result: 3 }, { result: 1 }]);
    if (url.includes('sentry')) return jsonRes({}, 200);
    return jsonRes({ id: 'em1' });
  }) });
  assert.equal((await v.email.send({ to: 'a@b.ng', subject: 'Hi', text: 'x' })).id, 'em1');
  assert.match(calls[0].opts.body, /hello@usegoatai\.com/);
  const rl = await v.cache.rateLimit({ key: 'chat:u1', limit: 2, windowSec: 60 });
  assert.deepEqual([rl.allowed, rl.remaining], [false, 0]);
  const cap = await v.errors.capture(new Error('mail a@b.ng failed'),
    { route: 'chat', email: 'a@b.ng', token: 'tok_secret' });
  assert.equal(cap.captured, true);
  const sentryBody = calls.find((c) => c.url.includes('sentry')).opts.body;
  assert.doesNotMatch(sentryBody, /a@b\.ng|tok_secret/);
  assert.equal((await v.analytics.track({ name: 'pageview', consent: true })).tracked, true);
  assert.equal((await v.analytics.track({ name: 'pageview' })).tracked, false);

  const down = createVendorClients({ env, fetchImpl: async () => jsonRes({}, 500) });
  assert.equal((await down.cache.rateLimit({ key: 'k' })).allowed, false);
  assert.equal((await down.errors.capture(new Error('x'))).captured, false);
  assert.equal((await down.analytics.track({ name: 'pageview', consent: true })).tracked, false);
});

test('R2 signed put then get round trip against a fake store', async () => {
  const store = new Map(); const calls = [];
  const v = createVendorClients({
    // Test change reason, lane 4514: configured storage now requires
    // R2_KEY_PREFIX, so this fixture names its backups/ scope.
    // Assertions below are unchanged.
    env: { R2_ACCESS_KEY_ID: 'testkey', R2_SECRET_ACCESS_KEY: 'testsecret',
      R2_BUCKET: 'bkt', R2_ENDPOINT: 'https://acct.r2.cloudflarestorage.com',
      R2_KEY_PREFIX: 'backups/' },
    fetchImpl: fake(calls, (url, opts) => {
      const key = new URL(url).pathname;
      if (opts.method === 'PUT') { store.set(key, opts.body); return jsonRes({}); }
      if (!store.has(key)) return jsonRes({}, 404);
      return { ok: true, status: 200, text: async () => store.get(key),
        json: async () => ({}) };
    }),
  });
  const put = await v.storage.putObject({ key: 'backups/probe.json', body: '{"ok":1}',
    contentType: 'application/json' });
  assert.equal(put.stored, 'r2');
  const got = await v.storage.getObject({ key: 'backups/probe.json' });
  assert.equal(got.body, '{"ok":1}');
  assert.match(calls[0].opts.headers.authorization, /^AWS4-HMAC-SHA256 Credential=testkey\//);
  assert.match(calls[1].opts.headers.authorization, /SignedHeaders=host;x-amz-content-sha256;x-amz-date/);
  assert.doesNotMatch(JSON.stringify([put, got]), /testsecret/);
  assert.equal((await v.storage.getObject({ key: 'backups/missing.json' })).reason, 'not_found');
  assert.equal((await v.storage.putObject({ key: '../escape', body: 'x' })).reason, 'invalid_input');
});

test('R2 configured storage requires a key prefix, backup keys refused', async () => {
  const base = { R2_ACCESS_KEY_ID: 'testkey', R2_SECRET_ACCESS_KEY: 'testsecret',
    R2_BUCKET: 'bkt', R2_ENDPOINT: 'https://acct.r2.cloudflarestorage.com' };
  const noPrefix = createVendorClients({ env: base, fetchImpl: noNetwork });
  const put = await noPrefix.storage.putObject({ key: 'bundles/x.bin', body: 'x' });
  assert.equal(put.ok, false);
  assert.equal(put.reason, 'storage_prefix_not_configured');
  assert.equal(put.stored, null);
  const got = await noPrefix.storage.getObject({ key: 'bundles/x.bin' });
  assert.equal(got.ok, false);
  assert.equal(got.reason, 'storage_prefix_not_configured');
  assert.equal(got.body, null);
  for (const prefix of ['bundles', '/bundles/', '../bundles/', 'bundles\\x/']) {
    const v = createVendorClients({ env: { ...base, R2_KEY_PREFIX: prefix },
      fetchImpl: noNetwork });
    const r = await v.storage.putObject({ key: 'bundles/x.bin', body: 'x' });
    assert.equal(r.ok, false, prefix);
    assert.equal(r.reason, 'storage_prefix_malformed', prefix);
  }
  const scoped = createVendorClients({ env: { ...base, R2_KEY_PREFIX: 'bundles/' },
    fetchImpl: noNetwork });
  const outside = await scoped.storage.putObject({ key: 'goat-backup/x.bin', body: 'x' });
  assert.equal(outside.ok, false);
  assert.equal(outside.reason, 'key_outside_scope');
  const backupScoped = createVendorClients(
    { env: { ...base, R2_KEY_PREFIX: 'goat-backup/' }, fetchImpl: noNetwork });
  const reserved = await backupScoped.storage.putObject(
    { key: 'goat-backup/x.bin', body: 'x' });
  assert.equal(reserved.ok, false);
  assert.equal(reserved.reason, 'key_outside_scope');
});

test('R2 binary bytes round trip exact, hash over exact bytes', async () => {
  const store = new Map(); const calls = [];
  const payload = Buffer.from([0x00, 0xff, 0xfe, 0x80, 0x61, 0xc3, 0x28, 0x00]);
  const v = createVendorClients({
    env: { R2_ACCESS_KEY_ID: 'testkey', R2_SECRET_ACCESS_KEY: 'testsecret',
      R2_BUCKET: 'bkt', R2_ENDPOINT: 'https://acct.r2.cloudflarestorage.com',
      R2_KEY_PREFIX: 'bundles/' },
    fetchImpl: fake(calls, (url, opts) => {
      const key = new URL(url).pathname;
      if (opts.method === 'PUT') { store.set(key, opts.body); return jsonRes({}); }
      if (!store.has(key)) return jsonRes({}, 404);
      const data = store.get(key);
      return { ok: true, status: 200,
        arrayBuffer: async () => data.buffer.slice(
          data.byteOffset, data.byteOffset + data.byteLength),
        text: async () => data.toString('utf8'), json: async () => ({}) };
    }),
  });
  const put = await v.storage.putObject({ key: 'bundles/blob.bin', body: payload,
    contentType: 'application/octet-stream' });
  assert.equal(put.ok, true);
  assert.equal(put.bytes, payload.length);
  assert.ok(Buffer.isBuffer(calls[0].opts.body));
  assert.deepEqual(calls[0].opts.body, payload);
  const { createHash } = await import('node:crypto');
  assert.equal(calls[0].opts.headers['x-amz-content-sha256'],
    createHash('sha256').update(payload).digest('hex'));
  const got = await v.storage.getObject({ key: 'bundles/blob.bin' });
  assert.equal(got.ok, true);
  assert.deepEqual(got.data, payload);
  assert.equal(got.bytes, payload.length);
  const lying = await v.storage.putObject(
    { key: 'bundles/blob.bin', body: payload, bytes: 999 });
  assert.equal(lying.ok, false);
  assert.equal(lying.reason, 'invalid_input');
});

test('R2 unconfigured put refuses outside explicit local mode', async () => {
  const plain = createVendorClients({ env: {}, fetchImpl: noNetwork });
  const refused = await plain.storage.putObject({ key: 'bundles/x.bin', body: 'x' });
  assert.equal(refused.ok, false);
  assert.equal(refused.reason, 'vendor_not_configured');
  assert.equal(refused.stored, null);
  assert.equal(plain.outbox.objects.length, 0);
  const local = createVendorClients({ env: { GOAT_ENV: 'local' },
    fetchImpl: noNetwork });
  const placeholder = await local.storage.putObject(
    { key: 'bundles/x.bin', body: 'x' });
  assert.equal(placeholder.ok, true);
  assert.equal(placeholder.mode, 'local-placeholder');
  assert.equal(placeholder.stored, 'metadata-only');
  assert.equal(local.outbox.objects.length, 1);
  const production = createVendorClients(
    { env: { NODE_ENV: 'production', GOAT_ENV: 'local' }, fetchImpl: noNetwork });
  const gated = await production.storage.putObject(
    { key: 'bundles/x.bin', body: 'x' });
  assert.equal(gated.ok, false);
  assert.equal(production.outbox.objects.length, 0);
});

test('Paystack test unpaid never grants, live key gated on verify too', async () => {
  const calls = [];
  const v = createVendorClients({ env: { PAYSTACK_SECRET_KEY: 'sk_test_x' },
    fetchImpl: fake(calls, () => jsonRes({ data: { status: 'abandoned',
      amount: 20000, currency: 'NGN', reference: 'r1' } })) });
  const unpaid = await v.payments.paystackVerify('r1');
  assert.equal(unpaid.ok, false);
  assert.equal(unpaid.status, 'abandoned');
  const live = createVendorClients({ env: { PAYSTACK_SECRET_KEY: 'sk_live_x' },
    fetchImpl: noNetwork });
  assert.equal((await live.payments.paystackVerify('r1')).reason, 'live_money_gated');
  assert.equal((await v.payments.paystackInitialize(
    { email: 'bad', amountMinor: -1, reference: 'r1' })).reason, 'invalid_input');
});

test('DeepSeek fallback strips system and prompt, route log holds no text', async () => {
  const calls = [];
  const v = createVendorClients({ env: { DEEPSEEK_API_KEY: 'd' },
    fetchImpl: fake(calls, () => jsonRes({ choices: [{ message: { content: 'answer' } }] })) });
  const r = await v.ai.chat({ prompt: 'hi a@b.ng', system: 'owner a@b.ng rules' });
  assert.equal(r.provider, 'deepseek');
  assert.doesNotMatch(calls[0].opts.body, /a@b\.ng/);
  assert.deepEqual(v.outbox.ai, [{ provider: 'deepseek', model: 'deepseek-chat', stripped: true }]);
  const empty = createVendorClients({ env: { DEEPSEEK_API_KEY: 'd' },
    fetchImpl: async () => jsonRes({ choices: [{ message: { content: '' } }] }) });
  assert.equal((await empty.ai.chat({ prompt: 'hi' })).ok, false);
});

// Umami payload fix, 18 Dec 2026: hostname, url and a browser
// User-Agent on the send, a bot-filtered reply counts as not
// tracked, and the script host is refused in validation.
test('umami send carries hostname, url and browser User-Agent', async () => {
  const calls = [];
  const v = createVendorClients({
    env: { UMAMI_URL: 'https://gateway.umami.is', UMAMI_WEBSITE_ID: 'site1',
      UMAMI_HOSTNAME: 'usedefter.app' },
    fetchImpl: async (url, opts = {}) => { calls.push({ url, opts }); return jsonRes({ cache: 'x' }); },
  });
  const r = await v.analytics.track({ name: 'pageview', consent: true, url: '/board' });
  assert.equal(r.tracked, true);
  assert.equal(calls.length, 1);
  assert.equal(calls[0].url, 'https://gateway.umami.is/api/send');
  assert.match(calls[0].opts.headers['user-agent'], /Mozilla\/5\.0/);
  const body = JSON.parse(calls[0].opts.body);
  assert.equal(body.type, 'event');
  assert.equal(body.payload.website, 'site1');
  assert.equal(body.payload.hostname, 'usedefter.app');
  assert.equal(body.payload.url, '/board');
  assert.equal(body.payload.name, 'pageview');
});

test('umami bot-filtered reply is not tracked, consent gate unchanged', async () => {
  let calls = 0;
  const v = createVendorClients({
    env: { UMAMI_URL: 'https://gateway.umami.is', UMAMI_WEBSITE_ID: 'site1' },
    fetchImpl: async () => { calls += 1; return jsonRes({ beep: 'boop' }); },
  });
  const r = await v.analytics.track({ name: 'pageview', consent: true });
  assert.equal(r.tracked, false);
  assert.equal(r.reason, 'not_registered');
  const noConsent = await v.analytics.track({ name: 'pageview' });
  assert.equal(noConsent.tracked, false);
  assert.equal(noConsent.reason, 'consent_required');
  assert.equal(calls, 1, 'no consent means no network call');
});

test('umami script host is refused in validation, gateway passes', () => {
  const bad = validateVendorEnv({
    UMAMI_URL: 'https://cloud.umami.is', UMAMI_WEBSITE_ID: 'site1' });
  assert.equal(bad.ok, false);
  assert.ok(bad.issues.some((i) => i.vendor === 'analytics'
    && i.code === 'malformed_configuration'));
  const good = validateVendorEnv({
    UMAMI_URL: 'https://gateway.umami.is', UMAMI_WEBSITE_ID: 'site1' });
  assert.equal(good.ok, true, JSON.stringify(good.issues));
});

// Exact origin guard: only https://gateway.umami.is is a valid
// UMAMI_URL. Any other https host, a lookalike, a path, a query
// string or userinfo would post events, with the website ID, to
// the wrong place and can still answer HTTP 200.
test('umami URL must be the exact gateway origin', () => {
  const refused = [
    'https://cloud.umami.is',
    'https://umami.example',
    'https://gateway.umami.is.example.com',
    'http://gateway.umami.is',
    'https://gateway.umami.is/api/send',
    'https://gateway.umami.is/?x=1',
    'https://user:pass@gateway.umami.is',
    'https://gateway.umami.is:8443',
    'https://gateway.umami.is/#frag',
  ];
  for (const url of refused) {
    const r = validateVendorEnv({ UMAMI_URL: url, UMAMI_WEBSITE_ID: 'site1' });
    assert.equal(r.ok, false, url);
    assert.ok(r.issues.some((i) => i.vendor === 'analytics'
      && i.code === 'malformed_configuration'), url);
  }
  for (const url of ['https://gateway.umami.is', 'https://gateway.umami.is/']) {
    const r = validateVendorEnv({ UMAMI_URL: url, UMAMI_WEBSITE_ID: 'site1' });
    assert.equal(r.ok, true, `${url}: ${JSON.stringify(r.issues)}`);
  }
});

test('umami track with a wrong host makes zero fetch calls', async () => {
  for (const url of ['https://cloud.umami.is', 'https://umami.example']) {
    let calls = 0;
    const v = createVendorClients({
      env: { UMAMI_URL: url, UMAMI_WEBSITE_ID: 'site1' },
      fetchImpl: async () => { calls += 1; return jsonRes({ cache: 'x' }); },
    });
    const r = await v.analytics.track({ name: 'pageview', consent: true });
    assert.equal(r.tracked, false, url);
    assert.equal(r.reason, 'malformed_configuration', url);
    assert.equal(calls, 0, url);
  }
});
