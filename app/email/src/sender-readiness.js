// Resend sender readiness owner, lane 4587, lane 4584 slice A.
// One owner for sender readiness so no caller reads config presence as a
// verified sender. Configured alone never reads ready. Only a dated
// verified record for the same sender and domain, with SPF, DKIM and DMARC
// each verified, reads ready. Names only: the key is a presence boolean,
// its value is never accepted or returned. Dark module, no caller wiring
// and no send path in this slice.

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
const DNS_FIELDS = ['spf', 'dkim', 'dmarc'];

function summary(state, reason, extra = {}) {
  return {
    state,
    ready: state === 'verified',
    reason,
    sender: null,
    missing: [],
    lastVerifiedAt: null,
    ...extra,
  };
}

/**
 * Read Resend sender readiness.
 * Inputs: config names only (hasApiKey boolean, from sender address), a
 * dated verified record or null, and now for the future date check.
 * Output: state not_configured, configured_not_verified or verified, ready
 * true only when verified, a named reason otherwise, missing names, and
 * lastVerifiedAt only when verified. Never throws on malformed input.
 */
export function resendSenderReadiness(config = {}, verifiedRecord = null, now = new Date()) {
  const cfg = config && typeof config === 'object' ? config : {};
  const from = typeof cfg.from === 'string' ? cfg.from.trim().toLowerCase() : '';
  const missing = [];
  if (cfg.hasApiKey !== true) missing.push('apiKey');
  if (!EMAIL_RE.test(from)) missing.push('from');
  if (missing.length) return summary('not_configured', 'sender_not_configured', { missing });

  const local = from.split('@')[0];
  if (from === 'onboarding@resend.dev' || local === 'placeholder') {
    return summary('configured_not_verified', 'placeholder_never_ready', { sender: from });
  }

  const rec = verifiedRecord && typeof verifiedRecord === 'object' ? verifiedRecord : null;
  if (!rec) return summary('configured_not_verified', 'verified_record_missing', { sender: from });
  if (rec.ok !== true) return summary('configured_not_verified', 'verified_record_failed', { sender: from });

  const recSender = typeof rec.sender === 'string' ? rec.sender.trim().toLowerCase() : '';
  if (recSender !== from) {
    return summary('configured_not_verified', 'verified_record_sender_mismatch', { sender: from });
  }
  const domain = from.split('@')[1];
  const recDomain = typeof rec.domain === 'string' ? rec.domain.trim().toLowerCase() : '';
  if (recDomain !== domain) {
    return summary('configured_not_verified', 'verified_record_domain_mismatch', { sender: from });
  }

  const unverified = DNS_FIELDS.filter((field) => rec[field] !== 'verified');
  if (unverified.length) {
    return summary('configured_not_verified', 'verified_record_dns_unverified', {
      sender: from,
      missing: unverified,
    });
  }

  const verifiedAt = typeof rec.verifiedAt === 'string' ? rec.verifiedAt : '';
  const when = new Date(verifiedAt);
  if (!verifiedAt || Number.isNaN(when.getTime())) {
    return summary('configured_not_verified', 'verified_record_date_invalid', { sender: from });
  }
  const nowMs = now instanceof Date && !Number.isNaN(now.getTime()) ? now.getTime() : Date.now();
  if (when.getTime() > nowMs) {
    return summary('configured_not_verified', 'verified_record_date_future', { sender: from });
  }

  return summary('verified', null, { sender: from, lastVerifiedAt: verifiedAt });
}
