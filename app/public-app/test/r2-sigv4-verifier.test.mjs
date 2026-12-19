// R2 SigV4 verifier harness, offline only. The fake store below
// recomputes the signature from the wire request (method, encoded
// path, host, payload hash, date, credential scope) with a test
// secret and accepts only an exact match, the way the real vendor
// would. A shape-only fake accepts anything, so it can never catch
// a canonical request bug. No live call, no real key, no money.
// Live proof still needs the scoped token through the Secure Vault
// route or deploy env, then a signed PUT and GET with matching
// bytes and the vendor side object record.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createHash, createHmac, timingSafeEqual } from 'node:crypto';
import { createVendorClients } from '../vendors.mjs';

const ENV = {
  R2_ACCESS_KEY_ID: 'testkey',
  R2_SECRET_ACCESS_KEY: 'testsecret',
  R2_BUCKET: 'bkt',
  R2_ENDPOINT: 'https://acct.r2.cloudflarestorage.com',
};
const sha256 = (v) => createHash('sha256').update(v).digest('hex');
const hmac = (k, v) => createHmac('sha256', k).update(v).digest();

// Independent verifier: trusts nothing the signer claims. It reads
// only the request as sent and the expected key, secret and bucket.
function verifySigV4(url, opts, { keyId, secret, bucket, now = new Date() }) {
  const u = new URL(url);
  const headers = opts.headers || {};
  const auth = /^AWS4-HMAC-SHA256 Credential=([^,]+), SignedHeaders=([^,]+), Signature=([0-9a-f]{64})$/
    .exec(headers.authorization || '');
  if (!auth) return { ok: false, reason: 'malformed_authorization' };
  const [, credential, signedHeaders, signature] = auth;
  if (signedHeaders !== 'host;x-amz-content-sha256;x-amz-date')
    return { ok: false, reason: 'signed_headers' };
  const amzDate = headers['x-amz-date'] || '';
  const m = /^(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})(\d{2})Z$/.exec(amzDate);
  if (!m) return { ok: false, reason: 'malformed_date' };
  const signedAt = Date.UTC(+m[1], +m[2] - 1, +m[3], +m[4], +m[5], +m[6]);
  if (Math.abs(now.getTime() - signedAt) > 15 * 60 * 1000)
    return { ok: false, reason: 'stale_date' };
  const scope = `${amzDate.slice(0, 8)}/auto/s3/aws4_request`;
  if (credential !== `${keyId}/${scope}`) return { ok: false, reason: 'credential_scope' };
  if (!u.pathname.startsWith(`/${bucket}/`)) return { ok: false, reason: 'wrong_bucket' };
  const payloadHash = sha256(opts.body ?? '');
  if (headers['x-amz-content-sha256'] !== payloadHash)
    return { ok: false, reason: 'payload_hash' };
  const canonical = [
    opts.method, u.pathname, '',
    `host:${u.host}\nx-amz-content-sha256:${payloadHash}\nx-amz-date:${amzDate}\n`,
    signedHeaders, payloadHash,
  ].join('\n');
  const toSign = ['AWS4-HMAC-SHA256', amzDate, scope, sha256(canonical)].join('\n');
  const signingKey = hmac(hmac(hmac(hmac(`AWS4${secret}`, amzDate.slice(0, 8)), 'auto'), 's3'), 'aws4_request');
  const expected = createHmac('sha256', signingKey).update(toSign).digest('hex');
  const match = timingSafeEqual(Buffer.from(expected), Buffer.from(signature));
  return match ? { ok: true } : { ok: false, reason: 'signature_mismatch' };
}

const res = (body, status = 200) => ({
  ok: status < 300, status,
  text: async () => body, json: async () => ({}),
});

// Fake store that verifies first, like the vendor. Rejected
// signatures get 403 and store nothing. `mutate` tampers with the
// request in flight, after signing, before verification.
function verifyingStore({ mutate, env = ENV } = {}) {
  const store = new Map();
  const verdicts = [];
  let calls = 0;
  const fetchImpl = async (url, opts = {}) => {
    calls += 1;
    let req = { url, opts };
    if (mutate) req = mutate(req);
    const verdict = verifySigV4(req.url, req.opts, {
      keyId: env.R2_ACCESS_KEY_ID, secret: env.R2_SECRET_ACCESS_KEY,
      bucket: env.R2_BUCKET,
    });
    verdicts.push(verdict);
    if (!verdict.ok) return res('SignatureDoesNotMatch', 403);
    const path = new URL(req.url).pathname;
    if (req.opts.method === 'PUT') { store.set(path, req.opts.body); return res(''); }
    if (!store.has(path)) return res('NoSuchKey', 404);
    return res(store.get(path));
  };
  const v = createVendorClients({ env, fetchImpl });
  return { v, store, verdicts, calls: () => calls };
}

test('verifier accepts a correct signed PUT and GET, bytes match', async () => {
  const { v, verdicts } = verifyingStore();
  const body = '{"ok":1,"note":"caf\u00e9 \u20a6"}';
  const put = await v.storage.putObject({
    key: 'backups/probe.json', body, contentType: 'application/json',
  });
  assert.deepEqual([put.ok, put.stored], [true, 'r2']);
  const got = await v.storage.getObject({ key: 'backups/probe.json' });
  assert.equal(got.ok, true);
  assert.equal(got.body, body);
  assert.equal(got.bytes, Buffer.byteLength(body));
  assert.deepEqual(verdicts, [{ ok: true }, { ok: true }]);
  assert.doesNotMatch(JSON.stringify([put, got]), /testsecret/);
});

test('verifier accepts nested prefixes and encoded spaces in keys', async () => {
  const { v, verdicts } = verifyingStore();
  const key = 'backups/2026/12/my proof #1.json';
  const put = await v.storage.putObject({ key, body: 'x' });
  assert.equal(put.stored, 'r2', JSON.stringify(put));
  const got = await v.storage.getObject({ key });
  assert.equal(got.body, 'x');
  assert.deepEqual(verdicts, [{ ok: true }, { ok: true }]);
});

const tampers = [
  ['body changed after signing', ({ url, opts }) =>
    ({ url, opts: { ...opts, body: `${opts.body}tampered` } }), 'payload_hash'],
  ['host changed after signing', ({ url, opts }) =>
    ({ url: url.replace('acct.r2', 'evil.r2'), opts }), 'signature_mismatch'],
  ['date made stale after signing', ({ url, opts }) => {
    const stale = new Date(Date.now() - 60 * 60 * 1000)
      .toISOString().replace(/[-:]|\.\d{3}/g, '');
    return { url, opts: { ...opts, headers: { ...opts.headers, 'x-amz-date': stale } } };
  }, 'stale_date'],
  ['wrong bucket in path', ({ url, opts }) =>
    ({ url: url.replace('/bkt/', '/other-bucket/'), opts }), 'wrong_bucket'],
  ['space re-encoded as plus in path', ({ url, opts }) =>
    ({ url: url.replace('%20', '+'), opts }), 'signature_mismatch'],
  ['signature flipped', ({ url, opts }) => ({
    url,
    opts: { ...opts, headers: { ...opts.headers,
      authorization: opts.headers.authorization.replace(/Signature=(.)/,
        (s, c) => `Signature=${c === 'a' ? 'b' : 'a'}`) } },
  }), 'signature_mismatch'],
];

for (const [name, mutate, reason] of tampers) {
  test(`tamper fails verification: ${name}`, async () => {
    const { v, store, verdicts } = verifyingStore({ mutate });
    const put = await v.storage.putObject({
      key: 'backups/my proof.json', body: '{"ok":1}',
    });
    assert.deepEqual(verdicts, [{ ok: false, reason }]);
    assert.equal(put.ok, false);
    assert.equal(put.mode, 'vendor-error');
    assert.equal(put.status, 403);
    assert.equal(put.stored, null, 'never stored r2 without a vendor ok');
    assert.equal(store.size, 0);
  });
}

test('scope refusals make zero fetch calls', async () => {
  const env = { ...ENV, R2_KEY_PREFIX: 'backups/' };
  const { v, calls } = verifyingStore({ env });
  for (const key of ['uploads/x.json', 'backups/../escape.json',
    '/backups/x.json', 'backups\\x.json', '']) {
    const put = await v.storage.putObject({ key, body: 'x' });
    assert.equal(put.ok, false, key);
    assert.equal(put.stored, null, key);
    const got = await v.storage.getObject({ key });
    assert.equal(got.ok, false, key);
    assert.equal(got.body, null, key);
  }
  assert.equal(calls(), 0);
  const inside = await v.storage.putObject({ key: 'backups/ok.json', body: 'x' });
  assert.equal(inside.stored, 'r2');
  assert.equal(calls(), 1);
});

test('partial config fails closed with zero fetch calls', async () => {
  const names = Object.keys(ENV);
  for (const missing of names) {
    const env = { ...ENV };
    delete env[missing];
    let calls = 0;
    const v = createVendorClients({
      env, fetchImpl: async () => { calls += 1; return res(''); },
    });
    const put = await v.storage.putObject({ key: 'backups/x.json', body: 'x' });
    assert.equal(put.ok, false, `missing ${missing}`);
    assert.equal(put.stored, null, `missing ${missing}`);
    const got = await v.storage.getObject({ key: 'backups/x.json' });
    assert.equal(got.ok, false, `missing ${missing}`);
    assert.equal(got.body, null, `missing ${missing}`);
    assert.equal(calls, 0, `missing ${missing}`);
  }
  // No config at all is a labelled placeholder, never stored r2.
  let calls = 0;
  const bare = createVendorClients({
    env: {}, fetchImpl: async () => { calls += 1; return res(''); },
  });
  const put = await bare.storage.putObject({ key: 'backups/x.json', body: 'x' });
  assert.notEqual(put.stored, 'r2');
  assert.equal((await bare.storage.getObject({ key: 'backups/x.json' })).reason,
    'vendor_not_configured');
  assert.equal(calls, 0);
});

test('failure honesty: vendor errors never report stored r2', async () => {
  const down = createVendorClients({
    env: ENV, fetchImpl: async () => res('boom', 500),
  });
  const put = await down.storage.putObject({ key: 'backups/x.json', body: 'x' });
  assert.deepEqual([put.ok, put.mode, put.status, put.stored],
    [false, 'vendor-error', 500, null]);
  const got500 = await down.storage.getObject({ key: 'backups/x.json' });
  assert.deepEqual([got500.ok, got500.mode, got500.status, got500.body],
    [false, 'vendor-error', 500, null]);

  const missing = createVendorClients({
    env: ENV, fetchImpl: async () => res('NoSuchKey', 404),
  });
  const got404 = await missing.storage.getObject({ key: 'backups/x.json' });
  assert.deepEqual([got404.ok, got404.reason, got404.body],
    [false, 'not_found', null]);

  const thrown = createVendorClients({
    env: ENV,
    fetchImpl: async () => { throw new Error('socket reset'); },
  });
  const putThrow = await thrown.storage.putObject({ key: 'backups/x.json', body: 'x' });
  assert.deepEqual([putThrow.ok, putThrow.mode, putThrow.stored],
    [false, 'vendor-error', null]);
  const gotThrow = await thrown.storage.getObject({ key: 'backups/x.json' });
  assert.deepEqual([gotThrow.ok, gotThrow.mode, gotThrow.body],
    [false, 'vendor-error', null]);
});
