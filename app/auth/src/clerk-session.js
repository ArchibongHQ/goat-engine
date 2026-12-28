// Clerk session JWT verification (RS256 against Clerk JWKS), behind
// config. Unconfigured fails closed with zero network. Live keys, MFA
// plan and passkeys stay gated on the Clerk account; this is the code
// path they plug into. Env names only, values never logged or returned.
import { createPublicKey, verify as cryptoVerify } from 'node:crypto';
import { principalFromClaims } from './index.js';

const SLOTS = ['CLERK_SECRET_KEY', 'NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY', 'CLERK_WEBHOOK_SECRET', 'CLERK_ISSUER_URL'];

// Admin second factor freshness window, in minutes. Owner ruling
// 28 December 2026: 5 minutes for admin actions, ordinary sign in
// unchanged. Named configuration CLERK_ADMIN_MFA_MAX_AGE_MIN may set
// another whole number from 1 to 60; the cap is a guard rail so no
// config value restores the old 12 hour window by accident. A present
// but malformed value fails closed for admins and names itself in
// readiness. It never widens the window and never falls back silently.
const ADMIN_MFA_DEFAULT_MIN = 5;
const ADMIN_MFA_CAP_MIN = 60;
function adminMfaWindow(env, param) {
  if (param !== undefined) {
    const ok = Number.isInteger(param) && param >= 1 && param <= ADMIN_MFA_CAP_MIN;
    return { minutes: ok ? param : null, source: 'parameter' };
  }
  const raw = env.CLERK_ADMIN_MFA_MAX_AGE_MIN;
  if (raw === undefined) return { minutes: ADMIN_MFA_DEFAULT_MIN, source: 'default' };
  const ok = typeof raw === 'string' && /^[1-9][0-9]*$/.test(raw)
    && Number(raw) <= ADMIN_MFA_CAP_MIN;
  return { minutes: ok ? Number(raw) : null, source: 'environment' };
}

export function authReadiness(env = process.env) {
  const missing = SLOTS.filter((n) => !env[n]);
  const window = adminMfaWindow(env);
  return {
    // A malformed admin MFA window fails every admin exchange closed,
    // so the summary mode names it first. A consumer reading mode
    // alone must never read healthy in that state.
    mode: window.minutes === null ? 'misconfigured'
      : missing.length === 0 ? 'configured'
      : missing.length === SLOTS.length ? 'local-placeholder' : 'partial',
    slots: SLOTS, missing,
    authorizedPartiesConfigured: Boolean(env.CLERK_AUTHORIZED_PARTIES),
    mfa: { requiredForAdmin: true, methods: ['totp'], gated: 'Clerk plan and live keys, owner step',
      adminMaxAgeMin: window.minutes === null ? 'malformed' : window.minutes,
      adminMaxAgeSource: window.source },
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
  jwksForceCooldownMs = 60_000, jwksTimeoutMs = 5_000, adminMfaMaxAgeMin } = {}) {
  const issuer = issuerFrom(env);
  // Null minutes means malformed configuration: the admin gate below
  // fails closed, ordinary sign in is unchanged.
  const adminMfaWindowMin = adminMfaWindow(env, adminMfaMaxAgeMin).minutes;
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
      // Freshness: admin actions need a second factor inside the
      // named window, 5 minutes by owner ruling unless
      // CLERK_ADMIN_MFA_MAX_AGE_MIN sets another lawful value. The
      // gate fires only for role admin, so ordinary sign in never
      // needs a second factor. Age rides the return so the app
      // session record can carry it; null means never verified or
      // malformed. Malformed window config verifies nobody.
      const mfaAgeMin = Array.isArray(claims.fva)
        && Number.isFinite(claims.fva[1]) && claims.fva[1] >= 0
        ? claims.fva[1] : null;
      const mfaVerified = Array.isArray(claims.fva)
        && Number.isFinite(claims.fva[0]) && claims.fva[0] >= 0
        && mfaAgeMin !== null && adminMfaWindowMin !== null
        && mfaAgeMin <= adminMfaWindowMin;
      if (principal.roles.includes('admin') && !mfaVerified) return { ok: false, reason: 'mfa_required' };
      return { ok: true, principal, sessionId: claims.sid || null, mfaVerified, mfaAgeMin };
    },
  };
}
