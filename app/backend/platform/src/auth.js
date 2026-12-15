// Auth session stub. In-memory only, deterministic tokens, no real
// credentials: credential-shaped fields are rejected, never stored.
export const TIERS = ['free_trial', 'jjc', 'obong_owo', 'odogwu'];
export const hasTier = (principal, min) =>
  !!principal?.tier && TIERS.includes(min) &&
  TIERS.indexOf(principal.tier) >= TIERS.indexOf(min);

const CREDENTIAL_FIELDS = ['password', 'credential', 'credentials', 'secret', 'apiKey', 'api_key', 'token'];
export const credentialFieldIn = (obj) =>
  obj && typeof obj === 'object' ? CREDENTIAL_FIELDS.find(f => f in obj) ?? null : null;

export function createAuthStub({ ttlMs = 60 * 60_000 } = {}) {
  const sessions = new Map(); const paused = new Set(); const excluded = new Set();
  let seq = 0;
  return {
    issueSession(input = {}) {
      const bad = credentialFieldIn(input);
      if (bad) return { ok: false, reason: `credential_field_rejected:${bad}` };
      const { userId, tier, now, ageDeclared18 } = input;
      if (ageDeclared18 !== true) return { ok:false, reason:'age_declaration_required' };
      if (paused.has(userId)||excluded.has(userId)) return { ok:false, reason:'account_paused_or_excluded' };
      if (!userId || typeof userId !== 'string') return { ok: false, reason: 'missing_user_id' };
      if (!TIERS.includes(tier)) return { ok: false, reason: 'unknown_tier' };
      if (!Number.isFinite(now)) return { ok: false, reason: 'missing_now' };
      const token = `stub-session-${++seq}`;
      const session = Object.freeze({ token, userId, tier, issuedAt: now, expiresAt: now + ttlMs });
      sessions.set(token, session);
      return { ok: true, session };
    },
    verifySession(token, now) {
      const s = sessions.get(token);
      if (!s || paused.has(s.userId) || excluded.has(s.userId) || !Number.isFinite(now) || now >= s.expiresAt) return null; // fail closed, expiry exclusive
      return Object.freeze({ id: s.userId, tier: s.tier });
    },
    revokeSession(token) { return sessions.delete(token); },
    pauseAccount(userId){ paused.add(userId); for(const [t,s] of sessions) if(s.userId===userId) sessions.delete(t); return {ok:true}; },
    selfExclude(userId){ excluded.add(userId); for(const [t,s] of sessions) if(s.userId===userId) sessions.delete(t); return {ok:true}; },
  };
}
