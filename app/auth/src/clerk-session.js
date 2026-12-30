// Clerk session JWT verification (RS256 against Clerk JWKS), behind
// config. Unconfigured fails closed with zero network. Live keys, MFA
// plan and passkeys stay gated on the Clerk account; this is the code
// path they plug into. Env names only, values never logged or returned.
import { createPublicKey, verify as cryptoVerify } from 'node:crypto';
import { principalFromClaims } from './index.js';

const SLOTS = ['CLERK_SECRET_KEY', 'NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY', 'CLERK_WEBHOOK_SECRET', 'CLERK_ISSUER_URL'];

// Owner ruling, 28 December 2026: admin second factor freshness is 5
// minutes, admin actions only, ordinary sign in unchanged. The window
// is named configuration so the ruling is not a magic literal; an
// unreadable value refuses admin actions by name instead of inventing
// a fallback, and never blocks ordinary sign in.
export const ADMIN_MFA_MAX_AGE_ENV = 'CLERK_ADMIN_MFA_MAX_AGE_MIN';
export const ADMIN_MFA_DEFAULT_MAX_AGE_MIN = 5;

function readMaxAgeMinutes(value) {
  if (typeof value === 'number')
    return Number.isFinite(value) && Number.isInteger(value) && value > 0 ? value : null;
  if (typeof value === 'string') {
    const text = value.trim();
    if (!/^\d+$/.test(text)) return null;
    const n = Number(text);
    return Number.isSafeInteger(n) && n > 0 ? n : null;
  }
  return null;
}

function adminMfaWindow(env, override) {
  if (override !== undefined) {
    // The explicit option is a caller number, never text or a boolean.
    const minutes = typeof override === 'number' ? readMaxAgeMinutes(override) : null;
    return minutes === null
      ? { ok: false, reason: 'admin_mfa_window_invalid', source: 'option' }
      : { ok: true, minutes, source: 'option' };
  }
  const raw = env[ADMIN_MFA_MAX_AGE_ENV];
  if (raw === undefined || (typeof raw === 'string' && raw.trim() === ''))
    return { ok: true, minutes: ADMIN_MFA_DEFAULT_MAX_AGE_MIN, source: 'default' };
  const minutes = typeof raw === 'string' ? readMaxAgeMinutes(raw) : null;
  return minutes === null
    ? { ok: false, reason: 'admin_mfa_window_invalid', source: 'env' }
    : { ok: true, minutes, source: 'env' };
}

export function authReadiness(env = process.env) {
  // CLERK_ISSUER_URL is optional when the publishable key is set,
  // because issuerFrom decodes the issuer host from that key.
  const missing = SLOTS.filter((n) => !env[n] // rule-map: D34 effect=filter
    && !(n === 'CLERK_ISSUER_URL' && env.NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY));
  const window = adminMfaWindow(env, undefined);
  return {
    mode: missing.length === 0 ? 'configured' : missing.length === SLOTS.length ? 'local-placeholder' : 'partial',
    slots: SLOTS, missing,
    authorizedPartiesConfigured: Boolean(env.CLERK_AUTHORIZED_PARTIES),
    mfa: {
      requiredForAdmin: true, methods: ['totp'], gated: 'Clerk plan and live keys, owner step',
      adminMaxAgeMin: window.ok ? window.minutes : null,
      adminMaxAgeEnv: ADMIN_MFA_MAX_AGE_ENV,
      adminMaxAgeState: window.ok ? window.source : 'invalid_config',
    },
    passkeys: { supported: true, gated: 'Clerk plan and live keys, owner step' },
  };
}

function issuerFrom(env) {
  if (env.CLERK_ISSUER_URL) return env.CLERK_ISSUER_URL.replace(/\/$/, '');
  // Clerk publishable keys encode the frontend API host as base64 with a
  // trailing dollar sign. Decoding it is config parsing, not a secret use.
  const pk = env.NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY || '';
  const encoded = pk.replace(/^pk_(test|live)_/, '');
  if (encoded && encoded !== pk) {
    try {
      const host = Buffer.from(encoded, 'base64').toString('utf8').replace(/\$$/, '');
      if (/^[a-z0-9.-]+$/i.test(host)) return `https://${host}`;
    } catch { /* fall through to unconfigured */ }
  }
  return null;
}

export function createClerkSessionVerifier({ env = process.env, fetchImpl = globalThis.fetch,
  now = () => Date.now(), jwksTtlMs = 10 * 60_000, clockSkewSec = 30,
  jwksForceCooldownMs = 60_000, jwksTimeoutMs = 5_000, adminMfaMaxAgeMin = undefined } = {}) {
  const issuer = issuerFrom(env);
  const mfaWindow = adminMfaWindow(env, adminMfaMaxAgeMin);
  const parties = (env.CLERK_AUTHORIZED_PARTIES || '').split(',').map((s) => s.trim()).filter(Boolean);
  let cache = null; // { keys: Map kid->KeyObject, fetchedAt }
  async function jwks(force = false) {
    if (cache && now() - cache.fetchedAt < (force ? jwksForceCooldownMs : jwksTtlMs)) return cache.keys;
    // A hung JWKS endpoint must fail closed, not hang verification.
    let timer;
    const timeout = new Promise((_, reject) => {
      timer = setTimeout(() => reject(new Error('jwks_timeout')), jwksTimeoutMs);
    });
    let res;
    try {
      res = await Promise.race([
        fetchImpl(`${issuer}/.well-known/jwks.json`, { signal: AbortSignal.timeout(jwksTimeoutMs) }),
        timeout,
      ]);
    } finally { clearTimeout(timer); }
    if (!res.ok) throw new Error('jwks_fetch_failed');
    const data = await res.json();
    const keys = new Map();
    for (const jwk of Array.isArray(data.keys) ? data.keys : []) {
      // Signing keys only. One malformed key must not poison the rest.
      if (jwk.kty !== 'RSA' || typeof jwk.kid !== 'string' || !jwk.kid) continue;
      if (jwk.use && jwk.use !== 'sig') continue;
      if (jwk.alg && jwk.alg !== 'RS256') continue;
      if (keys.has(jwk.kid)) continue;
      try { keys.set(jwk.kid, createPublicKey({ key: jwk, format: 'jwk' })); } catch { /* skip bad key */ }
    }
    cache = { keys, fetchedAt: now() };
    return keys;
  }
  return {
    configured: Boolean(issuer),
    async verify(token) {
      if (!issuer) return { ok: false, reason: 'clerk_not_configured' };
      const parts = String(token || '').split('.');
      if (parts.length !== 3) return { ok: false, reason: 'malformed_token' };
      let header, claims;
      try {
        header = JSON.parse(Buffer.from(parts[0], 'base64url').toString('utf8'));
        claims = JSON.parse(Buffer.from(parts[1], 'base64url').toString('utf8'));
      } catch { return { ok: false, reason: 'malformed_token' }; }
      if (header.alg !== 'RS256') return { ok: false, reason: 'bad_alg' };
      if (header.typ && String(header.typ).toUpperCase() !== 'JWT') return { ok: false, reason: 'malformed_token' };
      if (typeof header.kid !== 'string' || !header.kid) return { ok: false, reason: 'unknown_kid' };
      let key;
      try {
        key = (await jwks()).get(header.kid) || (await jwks(true)).get(header.kid);
      } catch { return { ok: false, reason: 'jwks_unavailable' }; }
      if (!key) return { ok: false, reason: 'unknown_kid' };
      const signed = Buffer.from(`${parts[0]}.${parts[1]}`);
      const sig = Buffer.from(parts[2], 'base64url');
      if (!cryptoVerify('sha256', signed, key, sig)) return { ok: false, reason: 'bad_signature' };
      const nowSec = Math.floor(now() / 1000);
      if (claims.iss !== issuer) return { ok: false, reason: 'bad_issuer' };
      if (!Number.isFinite(claims.exp) || claims.exp <= nowSec - clockSkewSec) return { ok: false, reason: 'token_expired' };
      if (Number.isFinite(claims.nbf) && claims.nbf > nowSec + clockSkewSec) return { ok: false, reason: 'token_not_yet_valid' };
      if (Number.isFinite(claims.iat) && claims.iat > nowSec + clockSkewSec) return { ok: false, reason: 'token_not_yet_valid' };
      // azp names the frontend the token was minted for. With no
      // authorized parties configured it cannot be checked, so a token
      // carrying azp fails closed instead of trusting any party.
      if (claims.azp !== undefined && !parties.includes(claims.azp)) return { ok: false, reason: 'bad_authorized_party' };
      if (parties.length && !claims.azp) return { ok: false, reason: 'bad_authorized_party' };
      // aud, when present, must name this issuer or an authorized
      // party. A token minted for another audience is not ours.
      if (claims.aud !== undefined) {
        const auds = Array.isArray(claims.aud) ? claims.aud : [claims.aud];
        const allowed = new Set([issuer, ...parties]);
        if (!auds.length || auds.some((a) => typeof a !== 'string' || !allowed.has(a)))
          return { ok: false, reason: 'bad_audience' };
      }
      const principal = principalFromClaims(claims);
      if (!principal) return { ok: false, reason: 'missing_subject' };
      // Clerk fva: [minutes since first factor, minutes since second
      // factor]; -1 means that factor was never verified this session.
      // Strict types: null, empty string and arrays coerce to >= 0 in
      // JavaScript and must never count as a verified second factor.
      // Freshness: admin actions need a second factor at most
      // adminMfaMaxAgeMin old, 5 minutes by owner ruling unless the
      // named configuration says otherwise. The gate fires only for
      // role admin, so ordinary sign in never needs a second factor
      // and is never blocked by an unreadable window value. Age rides
      // the return so the app session record can carry it; null means
      // never verified or malformed.
      const isAdmin = principal.roles.includes('admin');
      if (isAdmin && !mfaWindow.ok) return { ok: false, reason: mfaWindow.reason };
      const maxAgeMin = mfaWindow.ok ? mfaWindow.minutes : 0;
      const mfaAgeMin = Array.isArray(claims.fva)
        && Number.isFinite(claims.fva[1]) && claims.fva[1] >= 0
        ? claims.fva[1] : null;
      const mfaVerified = Array.isArray(claims.fva)
        && Number.isFinite(claims.fva[0]) && claims.fva[0] >= 0
        && mfaAgeMin !== null && mfaAgeMin <= maxAgeMin;
      if (isAdmin && !mfaVerified) return { ok: false, reason: 'mfa_required' };
      return { ok: true, principal, sessionId: claims.sid || null, mfaVerified, mfaAgeMin };
    },
  };
}
