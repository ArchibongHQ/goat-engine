// Clerk auth local stub: no live account, keys, or network calls.
// Live wiring (Slice D) swaps verifyToken for Clerk JWKS verification and
// sets CLERK_WEBHOOK_SECRET via Secure Vault; claims shape stays the same.
import { createHmac, timingSafeEqual } from 'node:crypto';

export const TIERS = ['free_trial', 'jjc', 'obong_owo', 'odogwu'];
export const ROLES = ['viewer', 'operator', 'admin'];

// Clerk session claims -> principal. Fail closed: unknown tier/role dropped,
// missing subject -> null. Tier/role come from publicMetadata (server-set
// only in Clerk), never from client-writable unsafeMetadata.
export function principalFromClaims(claims) {
  if (typeof claims?.sub !== 'string' || !claims.sub) return null;
  const meta = claims.publicMetadata ?? {}; // generic metadata is never trusted
  const tier = TIERS.includes(meta.tier) ? meta.tier : null;
  const orgRole = typeof claims.org_role === 'string' ? claims.org_role.replace(/^org:/, '') : claims.org_role;
  const roles = [meta.role, orgRole].filter(r => ROLES.includes(r));
  return { id: claims.sub, tier, roles: [...new Set(roles)] };
}

export const hasTier = (p, min) =>
  !!p?.tier && TIERS.indexOf(p.tier) >= TIERS.indexOf(min);
export const hasRole = (p, min) =>
  (p?.roles ?? []).some(r => ROLES.indexOf(r) >= ROLES.indexOf(min));

// Local stub verifier: token -> claims map, same interface admin injects.
export function createStubVerifier(tokens = {}) {
  return async token => principalFromClaims(tokens[token]);
}

// Clerk webhooks are Svix-signed: HMAC-SHA256 over `${id}.${timestamp}.${payload}`,
// secret is `whsec_<base64>`, header `svix-signature: v1,<base64> [...]`.
export function verifyWebhook({ secret, payload, headers, now = Date.now(), toleranceMs = 5 * 60_000 }) {
  const id = headers['svix-id'], ts = headers['svix-timestamp'], sig = headers['svix-signature'];
  if (!secret?.startsWith('whsec_') || !id || !ts || !sig) return false;
  if (Math.abs(now - Number(ts) * 1000) > toleranceMs) return false; // replay window
  const key = Buffer.from(secret.slice(6), 'base64');
  const want = createHmac('sha256', key).update(`${id}.${ts}.${payload}`).digest();
  return sig.split(' ').some(part => {
    const given = Buffer.from(part.replace(/^v1,/, ''), 'base64');
    return given.length === want.length && timingSafeEqual(given, want);
  });
}

// Mock handler: verify, dedupe by svix-id, dispatch user lifecycle to store.
export function createWebhookHandler({ secret, store, now }) {
  const seen = new Set();
  return async ({ payload, headers }) => {
    if (!verifyWebhook({ secret, payload, headers, now: now?.() }))
      return { status: 401, error: 'bad_signature' };
    if (seen.has(headers['svix-id'])) return { status: 200, deduped: true };
    let event; try { event = JSON.parse(payload); } catch { return { status: 400, error: 'bad_json' }; }
    seen.add(headers['svix-id']);
    const u = event.data ?? {};
    if (event.type === 'user.created' || event.type === 'user.updated') {
      // Password sign-in is off, no KYC: a password-only Clerk user
      // never becomes a local account. Social, phone and username
      // users carry no password and pass. Explicit shape only; a
      // payload with no auth fields is the dashboard config gate.
      const social = Array.isArray(u.external_accounts) && u.external_accounts.length > 0;
      if (u.password_enabled === true && !social) return { status: 200, ignored: 'social_login_required' };
      store.upsert({ id: u.id, tier: TIERS.includes(u.public_metadata?.tier) ? u.public_metadata.tier : null });
    }
    else if (event.type === 'user.deleted') store.remove(u.id);
    else return { status: 200, ignored: event.type };
    return { status: 200, applied: event.type };
  };
}

export { createClerkSessionVerifier, authReadiness } from './clerk-session.js';
export { createTelegramLinkTokens } from './telegram-link.js';
