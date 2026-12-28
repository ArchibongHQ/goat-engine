// Resend proof send record owner, lane 4595, lane 4584 slice C.
// One owner for reading the record left by the one proof send, so no caller
// reads sent, queued or a provider id as delivered. Delivery is proven only
// by inbox placement or a matching delivered event, with SPF, DKIM and DMARC
// header results passing from the sender domain and a dated check. Pure
// record reading only: no send path, no credential, no network.

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
const HEADER_FIELDS = ['spf', 'dkim', 'dmarc'];

function summary(state, reason, extra = {}) {
  return {
    state,
    delivered: state === 'delivered_proven',
    reason,
    sender: null,
    providerId: null,
    missing: [],
    ...extra,
  };
}

function text(value) {
  return typeof value === 'string' ? value.trim() : '';
}

function dateMs(value) {
  if (typeof value !== 'string' || !value) return null;
  const ms = new Date(value).getTime();
  return Number.isNaN(ms) ? null : ms;
}

/**
 * Read one Resend proof send record.
 * Inputs: record naming sender, recipient, template, providerId and sentAt,
 * plus placement, header results with domain, checkedAt, and an optional
 * provider event; now for the future date check.
 * Output: state invalid, sent_not_delivered, delivered_proven or failed,
 * delivered true only when proven as above, a named reason otherwise, and
 * missing fields by name. Never throws on malformed input.
 */
export function proofSendRecord(record, now = new Date()) {
  const rec = record && typeof record === 'object' ? record : {};
  const sender = text(rec.sender).toLowerCase();
  const recipient = text(rec.recipient).toLowerCase();
  const template = text(rec.template);
  const providerId = text(rec.providerId);
  const sentMs = dateMs(rec.sentAt);
  const nowMs = now instanceof Date && !Number.isNaN(now.getTime()) ? now.getTime() : Date.now();

  const missing = [];
  if (!EMAIL_RE.test(sender)) missing.push('sender');
  if (!EMAIL_RE.test(recipient)) missing.push('recipient');
  if (!template) missing.push('template');
  if (!providerId) missing.push('providerId');
  if (sentMs === null) missing.push('sentAt');
  if (missing.length) return summary('invalid', 'proof_record_incomplete', { missing });

  const base = { sender, providerId };
  if (sender === 'onboarding@resend.dev' || sender.split('@')[0] === 'placeholder') {
    return summary('invalid', 'placeholder_never_proves_domain', base);
  }
  if (sentMs > nowMs) return summary('invalid', 'sent_at_future', base);

  // A bounce or complaint for this message ends the proof as failed, even
  // beside a passing header read, because the mailbox refused the mail.
  const event = rec.event && typeof rec.event === 'object' ? rec.event : null;
  const eventType = event ? text(event.type).toLowerCase() : '';
  const eventMatches = event && text(event.providerId) === providerId;
  if (eventMatches && (eventType === 'bounced' || eventType === 'complained')) {
    return summary('failed', `event_${eventType}`, base);
  }

  const headers = rec.headers && typeof rec.headers === 'object' ? rec.headers : {};
  const gaps = [];
  for (const field of HEADER_FIELDS) {
    if (text(headers[field]).toLowerCase() !== 'pass') gaps.push(`headers.${field}`);
  }
  const senderDomain = sender.split('@')[1];
  const headerDomain = text(headers.domain).toLowerCase();
  if (headerDomain && headerDomain !== senderDomain) {
    return summary('sent_not_delivered', 'header_domain_mismatch', { ...base, missing: gaps });
  }
  if (!headerDomain) gaps.push('headers.domain');

  const checkedMs = dateMs(rec.checkedAt);
  if (checkedMs === null || checkedMs < sentMs || checkedMs > nowMs) gaps.push('checkedAt');

  const placement = text(rec.placement).toLowerCase();
  const eventMs = event ? dateMs(event.at) : null;
  const eventProves = Boolean(
    eventMatches && eventType === 'delivered' && eventMs !== null && eventMs >= sentMs && eventMs <= nowMs,
  );
  if (placement !== 'inbox' && !eventProves) gaps.push('placement');

  if (gaps.length) {
    return summary('sent_not_delivered', 'delivery_not_proven', { ...base, missing: gaps });
  }
  return summary('delivered_proven', null, base);
}
