// Q55: auth hardening policy plus MFA placeholder. The identity provider
// is gated; this module is the policy the provider config must satisfy and
// the local enrollment state machine the UI builds against.
export const AUTH_POLICY = Object.freeze({
  sessionIdleMinutes: 30,
  sessionAbsoluteHours: 12,
  cookie: { httpOnly: true, secure: true, sameSite: "Lax" },
  passwordReset: { expiryMinutes: 30, singleUse: true },
  loginRateLimit: { maxAttempts: 5, windowMinutes: 15, lockoutMinutes: 30 },
  mfa: { requiredFor: ["admin"], optionalFor: ["subscriber"], methods: ["totp"], gated: "identity provider account and keys" },
});
export function checkSession({ issuedAt, lastActiveAt, now = Date.now() }) {
  if (now - issuedAt > AUTH_POLICY.sessionAbsoluteHours * 3_600_000) return { ok: false, reason: "absolute-expiry" };
  if (now - lastActiveAt > AUTH_POLICY.sessionIdleMinutes * 60_000) return { ok: false, reason: "idle-expiry" };
  return { ok: true };
}
export function loginAttemptDecision(attemptsInWindow) {
  return attemptsInWindow >= AUTH_POLICY.loginRateLimit.maxAttempts
    ? { ok: false, reason: "locked", retryAfterMinutes: AUTH_POLICY.loginRateLimit.lockoutMinutes }
    : { ok: true, remaining: AUTH_POLICY.loginRateLimit.maxAttempts - attemptsInWindow };
}
// MFA placeholder: enrollment states only. Code generation and verification
// belong to the identity provider; nothing secret is created here.
const MFA_TRANSITIONS = { none: ["pending"], pending: ["active", "none"], active: ["none"] };
export function mfaTransition(state, next) {
  if (!MFA_TRANSITIONS[state]?.includes(next)) throw new Error(`invalid MFA transition ${state} to ${next}`);
  return next;
}
export function mfaRequired(role) { return AUTH_POLICY.mfa.requiredFor.includes(role); }
