// Session-auth guard for the public app write routes that used to take
// identity from the request body (Challenge submit, Code Hub submit and
// report, Rewards earn and redeem). Coordinator wiring, per guarded route:
//
//   const auth = await guard.authorizeWrite({ method: req.method, path, headers: req.headers, body });
//   if (!auth.ok) return json(res, auth.status, { error: auth.error });
//   // pass auth.body downstream, never the raw body. auth.userId is the
//   // only identity the handler may use.
//
// Fail closed: no token, malformed token, verifier missing, verifier
// throws, session inactive or expired, or a session with no user id all
// reject. A body identity field (canonical or alias) that disagrees with
// the verified session rejects as spoofing instead of being overwritten,
// so a spoof attempt is visible rather than silently corrected. A body
// with no identity field gets the session id injected under the route's
// canonical field. The caller's body object is never mutated.
//
// verifySession(token) is injected by the coordinator: the Clerk client
// in liveproof.mjs (returns { status, user_id, expire_at }) or the local
// auth verify (returns the user, { id }). Both shapes are accepted; a
// bare boolean is not, because it carries no identity to derive from.

export const SESSION_GUARDED_WRITE_ROUTES = Object.freeze({
  'POST /api/challenge/submit': 'userId',
  'POST /api/code-hub': 'submitterId',
  'POST /api/code-hub/report': 'reporterId',
  'POST /api/rewards/earn': 'userId',
  'POST /api/rewards/redeem': 'userId',
});

// Identity claims are recognised by normalised key name, so spelling
// variants (UserId, USER_ID, user-id, user.id, zero-width tricks) all
// count. The scan is deep: a claim nested in an object or array item
// is checked and stripped exactly like a top-level one, and a plain
// id inside an identity container (user, account, data, metadata and
// friends) is a claim too. Any claim that disagrees with the verified
// session rejects as spoofing.
const IDENTITY_KEYS = new Set([
  'userid', 'uid', 'sub', 'submitterid', 'reporterid', 'ownerid',
  'authorid', 'accountid', 'memberid', 'customerid', 'clerkid',
  'createdby', 'creatorid', 'actorid', 'principalid', 'sessionuserid',
  'authenticateduserid', 'useruuid', 'accountuuid',
]);
const IDENTITY_CONTAINERS = new Set([
  'user', 'account', 'author', 'owner', 'member', 'customer',
  'submitter', 'reporter', 'creator', 'actor', 'principal', 'identity',
  'profile', 'session', 'auth', 'data', 'metadata', 'payload', 'params',
  'input', 'context', 'body',
]);
// Containers that may also appear as a bare string naming the user.
// Generic wrappers (data, metadata) are not in this set: a string
// data field is ordinary payload, not an identity claim.
const BARE_IDENTITY_CONTAINERS = new Set([
  'user', 'account', 'author', 'owner', 'member', 'customer',
  'submitter', 'reporter', 'creator', 'actor', 'principal', 'identity',
]);
const DANGEROUS_KEYS = new Set(['__proto__', 'constructor', 'prototype']);

const normKey = (key) => String(key).normalize('NFKD')
  .replace(/[\u0300-\u036f\u200b-\u200d\ufeff]/g, '')
  .toLowerCase().replace(/[^a-z0-9]/g, '');

// Deep-cleans a guarded body. Returns { ok: false } on a spoofed
// claim, a dangerous key, a cycle or excessive nesting; otherwise a
// fresh object with every identity claim removed. The caller's body
// is never mutated, at any depth.
function cleanBody(value, userId, depth, seen, inContainer) {
  if (depth > 20) return { ok: false };
  if (Array.isArray(value)) {
    if (seen.has(value)) return { ok: false };
    seen.add(value);
    const out = [];
    for (const item of value) {
      const r = cleanBody(item, userId, depth + 1, seen, false);
      if (!r.ok) return r;
      out.push(r.value);
    }
    seen.delete(value);
    return { ok: true, value: out };
  }
  if (!value || typeof value !== 'object') return { ok: true, value };
  if (seen.has(value)) return { ok: false };
  seen.add(value);
  const out = {};
  for (const [key, v] of Object.entries(value)) {
    if (DANGEROUS_KEYS.has(key)) return { ok: false };
    const nk = normKey(key);
    const isClaim = IDENTITY_KEYS.has(nk) || (inContainer && nk === 'id');
    if (isClaim) {
      if (v !== userId) return { ok: false };
      continue;
    }
    if (BARE_IDENTITY_CONTAINERS.has(nk) && typeof v === 'string') {
      // A bare identity container naming someone else is a claim.
      if (v !== userId) return { ok: false };
      continue;
    }
    const r = cleanBody(v, userId, depth + 1, seen, IDENTITY_CONTAINERS.has(nk));
    if (!r.ok) return r;
    out[key] = r.value;
  }
  seen.delete(value);
  return { ok: true, value: out };
}

// Path spelling variants of a guarded route must stay guarded, so the
// path is normalised the way a downstream router might read it:
// backslashes, repeated percent-encoding, duplicate slashes, dot
// segments, matrix parameters, trailing slashes and case all collapse
// before the route table is consulted. Returns null for a path that
// cannot be decoded at all.
const normalizePath = (path) => {
  let p = String(path || '').normalize('NFKC').replace(/\\/g, '/');
  for (let i = 0; i < 4; i += 1) {
    let decoded;
    try { decoded = decodeURIComponent(p); } catch { return null; }
    if (decoded === p) break;
    p = decoded.replace(/\\/g, '/');
  }
  p = p.split('?')[0].split('#')[0];
  const segments = [];
  for (const raw of p.split('/')) {
    const seg = raw.split(';')[0];
    if (seg === '' || seg === '.') continue;
    if (seg === '..') { segments.pop(); continue; }
    segments.push(seg.toLowerCase());
  }
  return `/${segments.join('/')}`;
};

export function identityFieldFor(method, path) {
  const p = normalizePath(path);
  if (!p) return null;
  const m = String(method || '').trim().toUpperCase();
  for (const [route, field] of Object.entries(SESSION_GUARDED_WRITE_ROUTES)) {
    const [routeMethod, routePath] = route.split(' ');
    if (m === routeMethod && p === routePath) return field;
  }
  return null;
}

// Strict Bearer only, matching the shared server. Anything else (missing,
// empty, embedded spaces, repeated header) is no token at all.
function bearerToken(headers = {}) {
  const raw = headers.authorization ?? headers.Authorization;
  if (typeof raw !== 'string') return null;
  const m = /^Bearer ([^\s]+)$/i.exec(raw.trim());
  return m ? m[1] : null;
}

const expiryMs = (v) => {
  const n = typeof v === 'string' ? Date.parse(v) : Number(v);
  if (!Number.isFinite(n)) return null;
  return n < 1e12 ? n * 1000 : n; // epoch seconds vs milliseconds
};

// Returns the session user id, or null for anything unverified. A status
// other than active (revoked, expired, ended) or a past expiry rejects
// even when a user id is present.
function sessionUserId(session, nowMs) {
  if (!session || typeof session !== 'object') return null;
  if (session.ok === false) return null;
  if (session.status !== undefined && session.status !== 'active') return null;
  const exp = expiryMs(session.expire_at ?? session.expiresAt ?? session.expires_at);
  if ((session.expire_at ?? session.expiresAt ?? session.expires_at) !== undefined && (exp === null || nowMs >= exp)) return null;
  const id = session.user_id ?? session.userId ?? session.id ?? session.user?.id ?? session.user?.userId;
  return typeof id === 'string' && id.length > 0 ? id : null;
}

export function createSessionAuthGuard({ verifySession, now = () => Date.now() } = {}) {
  async function authorizeWrite({ method, path, headers = {}, body } = {}) {
    if (normalizePath(path) === null) {
      return { ok: false, guarded: true, status: 400, error: 'invalid_path' };
    }
    const field = identityFieldFor(method, path);
    if (!field) return { ok: true, guarded: false, body };
    if (!body || typeof body !== 'object' || Array.isArray(body)) {
      return { ok: false, guarded: true, status: 400, error: 'invalid_body' };
    }
    const token = bearerToken(headers);
    if (!token || typeof verifySession !== 'function') {
      return { ok: false, guarded: true, status: 401, error: 'auth_required' };
    }
    let session;
    try { session = await verifySession(token); } catch {
      return { ok: false, guarded: true, status: 503, error: 'auth_unavailable' };
    }
    const userId = sessionUserId(session, now());
    if (!userId) return { ok: false, guarded: true, status: 401, error: 'auth_required' };
    const cleaned = cleanBody(body, userId, 0, new Set(), false);
    if (!cleaned.ok) {
      return { ok: false, guarded: true, status: 403, error: 'identity_mismatch' };
    }
    const clean = cleaned.value;
    clean[field] = userId;
    return { ok: true, guarded: true, userId, body: clean };
  }
  return { authorizeWrite };
}
