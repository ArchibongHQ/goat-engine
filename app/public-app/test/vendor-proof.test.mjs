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
    env: { R2_ACCESS_KEY_ID: 'testkey', R2_SECRET_ACCESS_KEY: 'testsecret',
      R2_BUCKET: 'bkt', R2_ENDPOINT: 'https://acct.r2.cloudflarestorage.com' },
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

// Lane 4478: Sentry event shape. The event must be triageable (id,
// time, level, environment, release marker, error type, file and line
// stack), bounded in size, redacted, and placeholder mode must never
// read as captured.
test('sentry event carries triage fields, caps, redaction, returned id', async () => {
  const calls = [];
  const v = createVendorClients({
    env: { SENTRY_DSN: 'https://publickey@o1.ingest.sentry.io/42' },
    fetchImpl: fake(calls, () => jsonRes({ id: 'returned-event-id' }, 200)),
  });
  const err = new TypeError(`boom ${'x'.repeat(2000)}`);
  err.stack = [
    'TypeError: boom token=tok_secret_value',
    '    at handler (/srv/app/server.mjs:120:5)',
    '    at mail a@b.ng (/srv/app/mail.mjs:7:1)',
  ].join('\n');
  const context = { route: 'chat', note: 'y'.repeat(2000),
    list: Array.from({ length: 50 }, (_, i) => i) };
  for (let i = 0; i < 50; i += 1) context[`k${i}`] = i;
  const cap = await v.errors.capture(err, context);
  assert.equal(cap.captured, true);
  assert.equal(cap.eventId, 'returned-event-id');
  const lines = calls[0].opts.body.split('\n');
  const header = JSON.parse(lines[0]);
  const event = JSON.parse(lines[2]);
  assert.match(header.event_id, /^[0-9a-f]{32}$/);
  assert.equal(event.event_id, header.event_id);
  assert.ok(!Number.isNaN(Date.parse(event.timestamp)));
  assert.equal(event.level, 'error');
  assert.equal(event.environment, 'development');
  assert.equal(event.release, 'release_absent');
  assert.ok(event.message.length <= 1012, event.message.length);
  assert.match(event.message, /\[truncated\]$/);
  const exc = event.exception.values[0];
  assert.equal(exc.type, 'TypeError');
  assert.ok(exc.value.length <= 1012);
  const frames = exc.stacktrace.frames;
  assert.deepEqual(frames.map((f) => [f.filename, f.lineno]),
    [['mail.mjs', 7], ['server.mjs', 120]]);
  assert.doesNotMatch(calls[0].opts.body, /tok_secret_value|a@b\.ng/);
  assert.ok(Object.keys(event.extra).length <= 21);
  assert.equal(event.extra.__truncated__, true);
  assert.ok(event.extra.note.length <= 512);
  assert.match(event.extra.note, /\[truncated\]$/);
  assert.ok(event.extra.list.length <= 21);
  assert.equal(event.extra.list.at(-1), '[truncated]');
});

test('sentry placeholder records locally and never reads as captured', async () => {
  const v = createVendorClients({ env: {}, fetchImpl: noNetwork });
  const cap = await v.errors.capture(new Error('local boom'), { route: 'chat' });
  assert.equal(cap.mode, 'local-placeholder');
  assert.equal(cap.captured, false);
  assert.equal(v.outbox.errors.length, 1);
  assert.equal(v.outbox.errors[0].message, 'local boom');
});

// Lane 4497: Sentry configuration. The DSN host must be a Sentry
// ingest host, with no password, port, query or fragment part, so
// error context can never post to a wrong or lookalike host and no
// secret rides in the DSN.
test('sentry DSN must be an ingest host with no secret or extra parts', () => {
  const refused = [
    'https://publickey@o0.ingest.example/1',
    'https://publickey@o1.ingest.sentry.io.example.com/42',
    'https://publickey@evil-o1.ingest.sentry.io/42',
    'https://publickey:secretpart@o1.ingest.sentry.io/42',
    'https://publickey@o1.ingest.sentry.io:8443/42',
    'https://publickey@o1.ingest.sentry.io/42?x=1',
    'https://publickey@o1.ingest.sentry.io/42#frag',
    'http://publickey@o1.ingest.sentry.io/42',
    'https://o1.ingest.sentry.io/42',
    'https://publickey@o1.ingest.sentry.io/notanumber',
  ];
  for (const dsn of refused) {
    const r = validateVendorEnv({ SENTRY_DSN: dsn });
    assert.equal(r.ok, false, dsn);
    assert.ok(r.issues.some((i) => i.vendor === 'errors'
      && i.code === 'malformed_configuration'), dsn);
    assert.doesNotMatch(JSON.stringify(r), /secretpart|publickey/, dsn);
  }
  for (const dsn of [
    'https://publickey@o1.ingest.sentry.io/42',
    'https://publickey@o123.ingest.us.sentry.io/42',
    'https://publickey@o123.ingest.de.sentry.io/42',
  ]) {
    const r = validateVendorEnv({ SENTRY_DSN: dsn });
    assert.equal(r.ok, true, `${dsn}: ${JSON.stringify(r.issues)}`);
  }
});

test('sentry capture with a wrong host DSN makes zero fetch calls', async () => {
  let calls = 0;
  const v = createVendorClients({
    env: { SENTRY_DSN: 'https://publickey@o0.ingest.example/1' },
    fetchImpl: async () => { calls += 1; return jsonRes({ id: 'x' }); },
  });
  const cap = await v.errors.capture(new Error('boom'), { route: 'chat' });
  assert.equal(cap.ok, false);
  assert.equal(cap.captured, false);
  assert.equal(cap.reason, 'malformed_configuration');
  assert.equal(calls, 0, 'wrong host means no network call');
});
