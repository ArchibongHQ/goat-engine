// Config: token comes from Secure Vault -> env at deploy time only.
// No token (or malformed) = stub mode. The token value is never logged,
// never included in summaries, never committed.
//
// A well formed token alone is configured, not verified: a revoked token
// has the same shape as a working one. Mode live needs a dated getMe
// readback record for this bot joined by the caller (lane 4515 slice B).
// The record proves itself against the numeric bot id prefix of the
// configured token, so a record for another bot can never verify this one.
const TOKEN_RE = /^\d{5,}:[A-Za-z0-9_-]{30,}$/;
const USERNAME_RE = /^[A-Za-z0-9_]{5,32}$/;

// Returns { verified: true, botUsername, lastVerifiedAt } or
// { verified: false, reason } with a named reason for every weaker shape.
function checkVerifiedRecord(record, tokenBotId) {
  if (!record || typeof record !== 'object')
    return { verified: false, reason: 'verified_record_missing' };
  if (record.ok !== true)
    return { verified: false, reason: 'verified_record_failed' };
  if (String(record.botId) !== tokenBotId)
    return { verified: false, reason: 'verified_record_bot_mismatch' };
  if (typeof record.username !== 'string' || !USERNAME_RE.test(record.username))
    return { verified: false, reason: 'verified_record_username_invalid' };
  const at = typeof record.verifiedAt === 'string' ? Date.parse(record.verifiedAt) : NaN;
  if (!Number.isFinite(at))
    return { verified: false, reason: 'verified_record_date_invalid' };
  if (at > Date.now())
    return { verified: false, reason: 'verified_record_date_future' };
  return { verified: true, botUsername: record.username, lastVerifiedAt: record.verifiedAt };
}

export function loadConfig(env = {}, verifiedRecord = null) {
  const raw = env.TELEGRAM_BOT_TOKEN;
  const token = typeof raw === 'string' && TOKEN_RE.test(raw.trim()) ? raw.trim() : null;
  const hasToken = token !== null;
  const check = hasToken
    ? checkVerifiedRecord(verifiedRecord, token.split(':')[0])
    : { verified: false, reason: 'no_token' };
  const mode = !hasToken ? 'stub' : check.verified ? 'live' : 'configured_not_verified';
  return {
    mode,
    hasToken,
    verified: check.verified,
    // Internal only; summary() is the only loggable view.
    token,
    summary() {
      const base = { mode: this.mode, hasToken: this.hasToken, verified: check.verified };
      // Username and date print only on a verified record, so the summary
      // never claims an identity the readback did not prove. No expiry
      // window is invented; the date prints so an old proof reads as old.
      return check.verified
        ? { ...base, botUsername: check.botUsername, lastVerifiedAt: check.lastVerifiedAt }
        : { ...base, reason: check.reason };
    },
  };
}
