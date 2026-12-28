// WhatsApp provider readiness owner, lane 4569, lane 4565 slice 1.
// One owner for subscriber WhatsApp readiness so no caller invents its own
// reading. Config presence alone never reads ready. Only a dated readback
// record for the same route verifies. Names only: this module never accepts
// or returns a credential value, a phone number, or a token. Dark module,
// no caller wiring and no send path in this slice.

const ROUTE_RE = /^[a-z][a-z0-9-]{1,63}$/;
const READBACK_FIELDS = ['businessAccount', 'displayName', 'messagingLimit', 'qualityRating'];

// A readback field counts only as a short plain word, so a record cannot
// smuggle a credential shaped value into a summary through a named field.
function plainField(value) {
  return typeof value === 'string' && /^[A-Za-z0-9][A-Za-z0-9 _.-]{0,63}$/.test(value.trim());
}

function summary(state, reason, extra = {}) {
  return { state, ready: state === 'verified', reason, route: null, missing: [], lastVerifiedAt: null, ...extra };
}

/**
 * Read subscriber WhatsApp provider readiness.
 * Inputs: config names only (route, hasPhoneNumberId, hasTemplateName),
 * a dated readback record or null, and now for the future date check.
 * Output: state not_configured, configured_not_verified or verified, ready
 * true only when verified, a named reason otherwise, missing names, and
 * lastVerifiedAt only when verified. Never throws on malformed input.
 */
export function whatsappReadiness(config = {}, verifiedRecord = null, now = new Date()) {
  const cfg = config && typeof config === 'object' ? config : {};
  const route = typeof cfg.route === 'string' ? cfg.route.trim() : '';
  const missing = [];
  if (!ROUTE_RE.test(route)) missing.push('route');
  if (cfg.hasPhoneNumberId !== true) missing.push('phoneNumberId');
  if (cfg.hasTemplateName !== true) missing.push('templateName');
  if (missing.length) return summary('not_configured', 'provider_not_configured', { missing });
  if (route === 'placeholder') return summary('configured_not_verified', 'placeholder_never_ready', { route });

  const rec = verifiedRecord && typeof verifiedRecord === 'object' ? verifiedRecord : null;
  if (!rec) return summary('configured_not_verified', 'verified_record_missing', { route });
  if (rec.route === 'placeholder') return summary('configured_not_verified', 'placeholder_never_ready', { route });
  if (rec.ok !== true) return summary('configured_not_verified', 'verified_record_failed', { route });
  if (rec.route !== route) return summary('configured_not_verified', 'verified_record_route_mismatch', { route });

  const verifiedAt = typeof rec.verifiedAt === 'string' ? rec.verifiedAt : '';
  const when = new Date(verifiedAt);
  if (!verifiedAt || Number.isNaN(when.getTime())) {
    return summary('configured_not_verified', 'verified_record_date_invalid', { route });
  }
  const nowMs = now instanceof Date && !Number.isNaN(now.getTime()) ? now.getTime() : Date.now();
  if (when.getTime() > nowMs) return summary('configured_not_verified', 'verified_record_date_future', { route });

  const missingFields = READBACK_FIELDS.filter((field) => !plainField(rec[field]));
  if (missingFields.length) {
    return summary('configured_not_verified', 'verified_record_fields_missing', { route, missing: missingFields });
  }
  return summary('verified', null, { route, lastVerifiedAt: verifiedAt });
}
