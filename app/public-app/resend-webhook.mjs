// Resend delivery webhook: verifies the Svix signature over the exact raw
// payload, dedupes by svix-id, and turns hard bounces and complaints into
// suppression records. Dark module: no route wires it yet, and the signing
// secret arrives by caller injection only. Subject and body are never kept.
import { createHmac, timingSafeEqual } from 'node:crypto';

const MAX_PAYLOAD_BYTES = 262_144;
const MAX_RECIPIENTS = 50;
const MAX_SEEN = 10_000;
const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

// In-memory suppression seam. The wiring slot swaps this for the durable
// store; the shape is add(email, record) and has(email), normalised lower.
export function createSuppressionStore(seed = []) {
  const rows = new Map();
  const norm = (email) => String(email ?? '').trim().toLowerCase();
  for (const email of seed) if (EMAIL.test(norm(email))) rows.set(norm(email), { reason: 'seed' });
  return {
    add(email, record = {}) {
      const key = norm(email);
      if (!EMAIL.test(key)) return false;
      if (!rows.has(key)) rows.set(key, record);
      return true;
    },
    has(email) { return rows.has(norm(email)); },
    get size() { return rows.size; },
  };
}

function verify({ secret, payload, headers, now }) {
  const id = headers?.['svix-id'];
  const ts = headers?.['svix-timestamp'];
  const sig = headers?.['svix-signature'];
  if (typeof secret !== 'string' || !secret.startsWith('whsec_')) return false;
  if (typeof payload !== 'string' || !id || !ts || !sig) return false;
  if (Buffer.byteLength(payload) > MAX_PAYLOAD_BYTES) return false;
  const tsMs = Number(ts) * 1000;
  if (!Number.isFinite(tsMs) || Math.abs(now - tsMs) > 5 * 60_000) return false;
  let key;
  try { key = Buffer.from(secret.slice(6), 'base64'); } catch { return false; }
  if (key.length < 16) return false;
  const want = createHmac('sha256', key).update(`${id}.${ts}.${payload}`).digest();
  return String(sig).split(' ').some((part) => {
    if (!part.startsWith('v1,')) return false;
    const given = Buffer.from(part.slice(3), 'base64');
    return given.length === want.length && timingSafeEqual(given, want);
  });
}

// Suppression decision per event. Permanent bounce and complaint suppress.
// Transient or undetermined bounce, delivered, delayed, opened and every
// other event record only: a soft bounce must never block a real address.
function suppressionReason(event) {
  if (event.type === 'email.complained') return 'complaint';
  if (event.type === 'email.bounced' && event.data?.bounce?.type === 'Permanent') return 'hard_bounce';
  return null;
}

export function createResendWebhookHandler({ secret, store = createSuppressionStore(), now = () => Date.now() } = {}) {
  const seen = new Set();
  return async ({ payload, headers } = {}) => {
    if (!verify({ secret, payload, headers, now: now() })) {
      return { status: 401, error: 'bad_signature', suppressed: [] };
    }
    const id = headers['svix-id'];
    if (seen.has(id)) return { status: 200, deduped: true, suppressed: [] };
    let event;
    try { event = JSON.parse(payload); } catch { return { status: 400, error: 'bad_json', suppressed: [] }; }
    if (!event || typeof event.type !== 'string' || !event.data || typeof event.data !== 'object') {
      return { status: 400, error: 'bad_event', suppressed: [] };
    }
    const reason = suppressionReason(event);
    if ((event.type === 'email.bounced' || event.type === 'email.complained')
        && (!Array.isArray(event.data.to) || event.data.to.length === 0)) {
      return { status: 400, error: 'bad_recipients', suppressed: [] };
    }
    if (!reason) {
      seen.add(id);
      return { status: 200, ignored: event.type, suppressed: [] };
    }
    const to = event.data.to;
    if (!Array.isArray(to) || to.length === 0 || to.length > MAX_RECIPIENTS) {
      return { status: 400, error: 'bad_recipients', suppressed: [] };
    }
    const suppressed = [];
    for (const raw of to) {
      const email = String(raw ?? '').trim().toLowerCase();
      if (!EMAIL.test(email)) return { status: 400, error: 'bad_recipients', suppressed: [] };
      const record = { email, reason, eventType: event.type, emailId: event.data.email_id ?? null };
      if (store.add(email, record)) suppressed.push(record);
    }
    seen.add(id);
    if (seen.size > MAX_SEEN) seen.delete(seen.values().next().value);
    return { status: 200, applied: event.type, suppressed };
  };
}
