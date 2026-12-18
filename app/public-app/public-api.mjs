// CP-35 public API design, local slice. Versioned REST under
// /api/v1 for outside developers and agents (CP-30 builds on this).
// Keys are minted by a signed-in user, shown once, and stored only
// as a SHA-256 hash, so a store leak hands out no usable key. Keys
// travel in the x-api-key header from a backend only, never in a
// URL, where logs would keep them. Every error uses one envelope
// with a request id the caller can quote in support. Local memory
// until durable storage lands at deploy; live proof is still owed.
import { createHash, randomBytes, timingSafeEqual } from 'node:crypto';

const hashKey = (key) => createHash('sha256').update(String(key)).digest('hex');

export function errorEnvelope(code, message, requestId) {
  return { error: { code, message, requestId } };
}

export function createApiKeyStore({ now = () => Date.now(), maxPerUser = 5 } = {}) {
  const rows = []; // {id,userId,label,prefix,keyHash,createdAt,revokedAt}
  const view = (r) => ({ id: r.id, label: r.label, prefix: r.prefix,
    createdAt: r.createdAt, revokedAt: r.revokedAt });
  return {
    mint(userId, label) {
      const live = rows.filter((r) => r.userId === userId && !r.revokedAt);
      if (live.length >= maxPerUser) {
        return { ok: false, reason: 'api_key_limit_reached',
          note: `You already hold ${maxPerUser} live keys. Revoke one before minting another.` };
      }
      const key = `gk_live_${randomBytes(24).toString('base64url')}`;
      const row = { id: `key_${randomBytes(6).toString('hex')}`, userId,
        label: String(label || 'unnamed').slice(0, 60),
        prefix: key.slice(0, 12), keyHash: hashKey(key),
        createdAt: new Date(now()).toISOString(), revokedAt: null };
      rows.push(row);
      return { ok: true, key, record: view(row),
        note: 'This key is shown once. Store it on your backend only, never in a browser or a URL.' };
    },
    verify(key) {
      if (!key || typeof key !== 'string' || key.length > 200) return null;
      const digest = Buffer.from(hashKey(key));
      const row = rows.find((r) => !r.revokedAt
        && timingSafeEqual(Buffer.from(r.keyHash), digest));
      return row ? { userId: row.userId, keyId: row.id } : null;
    },
    list(userId) { return rows.filter((r) => r.userId === userId).map(view); },
    // Account delete (B46): keys die with the account, hash and all.
    eraseUser(userId) {
      let removed = 0;
      for (let i = rows.length - 1; i >= 0; i -= 1)
        if (rows[i].userId === userId) { rows.splice(i, 1); removed += 1; }
      return removed;
    },
    revoke(userId, id) {
      const row = rows.find((r) => r.id === id && r.userId === userId && !r.revokedAt);
      if (!row) return false;
      row.revokedAt = new Date(now()).toISOString();
      return true;
    },
    // Stored rows for tests and ops proof that no raw key is kept.
    records() { return rows.map((r) => ({ ...r })); },
  };
}

// Idempotent replay for POST /api/v1/convert. Same key and same
// body returns the stored result and charges nothing twice. Same
// key with a different body is refused, never guessed. Bounded:
// oldest entries fall out past the cap, all expire after a day.
export function createIdempotencyStore({ now = () => Date.now(),
  maxEntries = 1000, ttlMs = 24 * 3600e3 } = {}) {
  const rows = new Map(); // scope -> {fingerprint,status,body,at}
  const prune = () => {
    const t = now();
    for (const [k, r] of rows) if (t - r.at > ttlMs) rows.delete(k);
    while (rows.size > maxEntries) rows.delete(rows.keys().next().value);
  };
  return {
    lookup(scope, fingerprint) {
      prune();
      const row = rows.get(scope);
      if (!row) return { state: 'new' };
      if (row.fingerprint !== fingerprint) return { state: 'reused' };
      return { state: 'replay', status: row.status, body: row.body };
    },
    store(scope, fingerprint, status, body) {
      prune();
      rows.set(scope, { fingerprint, status, body, at: now() });
    },
  };
}

export const fingerprintBody = (body) =>
  createHash('sha256').update(JSON.stringify(body)).digest('hex');

export function capabilitiesPayload(rateLimit) {
  return {
    version: 'v1',
    auth: { header: 'x-api-key', scheme: 'api key minted by a signed-in user',
      note: 'Backend only. A key in a URL is refused. Keys are stored hashed and shown once.' },
    idempotency: { header: 'idempotency-key',
      note: 'Required on POST /api/v1/convert. Same key and same body replays the stored result and charges nothing twice. Same key with a different body is refused.' },
    rateLimit: { limit: rateLimit.limit, windowSeconds: rateLimit.windowMs / 1000,
      headers: ['ratelimit-limit', 'ratelimit-remaining', 'ratelimit-reset', 'retry-after'],
      note: 'Counted per address, account and key. A 429 carries retry-after.' },
    errors: { shape: { error: { code: 'string', message: 'string', requestId: 'string' } },
      note: 'Every v1 error uses this envelope. Quote the request id in support.' },
    capabilities: [
      { name: 'convert', method: 'POST', path: '/api/v1/convert', auth: 'api-key',
        note: 'Convert supplied legs across listed bookmakers. Local shape only today: no live bookmaker call, no code minted, Betway refused, no link offered.' },
      { name: 'bookmakers', method: 'GET', path: '/api/v1/bookmakers', auth: 'public',
        note: 'Listed bookmakers with per route flags and market carry over.' },
      { name: 'capabilities', method: 'GET', path: '/api/v1/capabilities', auth: 'public',
        note: 'This catalog.' },
      { name: 'openapi', method: 'GET', path: '/api/v1/openapi.json', auth: 'public',
        note: 'OpenAPI 3.1 document for the v1 surface.' },
      { name: 'keys', method: 'POST', path: '/api/v1/keys', auth: 'session',
        note: 'Mint, list and revoke own keys while signed in.' },
    ],
    label: 'Proven wording: SportyBet is the source. 6 conversion targets are built in local shape only: Bet9ja, 1xBet, BetKing, MSport, Betano and Premier Bet. Betway is listed, conversion to Betway is refused and no Betway link is offered. 0 live routes are proven. Built locally, live proof owed. 18+ only.',
  };
}

export function buildPublicApiOpenApi() {
  const err = { description: 'Error envelope',
    content: { 'application/json': { schema: { $ref: '#/components/schemas/ErrorEnvelope' } } } };
  const ok = { description: 'OK' };
  return {
    openapi: '3.1.0',
    info: { title: 'GOAT AI public API', version: 'v1',
      description: 'Versioned conversion API. Key auth on the backend only, idempotency key on convert, one error envelope with a request id. 18+ only.' },
    paths: {
      '/api/v1/capabilities': { get: { summary: 'Capabilities catalog', responses: { 200: ok, 429: err } } },
      '/api/v1/bookmakers': { get: { summary: 'Bookmakers catalog with route flags', responses: { 200: ok, 429: err } } },
      '/api/v1/openapi.json': { get: { summary: 'This document', responses: { 200: ok, 429: err } } },
      '/api/v1/keys': {
        get: { summary: 'List own keys, prefixes only', responses: { 200: ok, 401: err } },
        post: { summary: 'Mint a key, secret shown once', responses: { 201: ok, 401: err, 422: err } },
        delete: { summary: 'Revoke an own key', responses: { 200: ok, 401: err, 404: err } },
      },
      '/api/v1/convert': { post: {
        summary: 'Convert supplied legs across listed bookmakers',
        security: [{ apiKey: [] }],
        parameters: [{ name: 'idempotency-key', in: 'header', required: true,
          schema: { type: 'string', maxLength: 128 } }],
        responses: { 200: ok, 401: err, 403: err, 409: err, 422: err, 429: err } } },
    },
    components: {
      securitySchemes: { apiKey: { type: 'apiKey', in: 'header', name: 'x-api-key' } },
      schemas: { ErrorEnvelope: { type: 'object', required: ['error'],
        properties: { error: { type: 'object', required: ['code', 'message', 'requestId'],
          properties: { code: { type: 'string' }, message: { type: 'string' },
            requestId: { type: 'string' } } } } } },
    },
  };
}
