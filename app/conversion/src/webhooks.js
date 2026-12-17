// Signed outbound webhooks (CP-40): track and settlement events,
// delivered with a signature, retried with backoff, replay protected.
//
// Signing matches the inbound scheme app/auth already verifies:
// HMAC-SHA256 over `${id}.${timestamp}.${payload}`, secret in the
// whsec_<base64> form, header `webhook-signature: v1,<base64>`.
// The event id and body stay stable across retries so a receiver can
// dedupe; the timestamp and signature are fresh per attempt so a late
// retry still lands inside the receiver freshness window.
//
// No network call lives here. The caller injects the send transport,
// which keeps this offline and puts the live egress guard (SSRF,
// timeouts, TLS) with the deploy wiring that owns the socket. The
// secret is held in memory only and never appears in a result.
import { createHmac, randomUUID, timingSafeEqual } from 'node:crypto';

export const WEBHOOK_EVENT_TYPES = Object.freeze([
  'track.updated',
  'settlement.completed',
]);

const MAX_PAYLOAD_BYTES = 64 * 1024;
const DEFAULT_TOLERANCE_MS = 5 * 60_000;

function keyFromSecret(secret) {
  if (typeof secret !== 'string' || !secret.startsWith('whsec_')) {
    throw new Error('webhook secret must use the whsec_ form');
  }
  const key = Buffer.from(secret.slice('whsec_'.length), 'base64');
  if (key.length < 16) throw new Error('webhook secret key is too short');
  return key;
}

export function signWebhook({ secret, id, timestamp, payload }) {
  const sig = createHmac('sha256', keyFromSecret(secret))
    .update(`${id}.${timestamp}.${payload}`)
    .digest('base64');
  return `v1,${sig}`;
}

// Bounded seen-id store for the receiving side. checkAndRecord returns
// true the first time an id is seen inside its TTL, false on a replay.
export function createReplayGuard({ now = Date.now, ttlMs = 24 * 3600e3, maxEntries = 10_000 } = {}) {
  const seen = new Map(); // id -> recordedAtMs, insertion ordered
  return {
    checkAndRecord(id) {
      const t = now();
      const at = seen.get(id);
      if (at !== undefined && t - at <= ttlMs) return false;
      seen.delete(id);
      seen.set(id, t);
      while (seen.size > maxEntries) seen.delete(seen.keys().next().value);
      return true;
    },
    size() { return seen.size; },
  };
}

// Receiver check, fail closed with a named reason. Order matters:
// shape, freshness, signature, then replay, so a forged or stale
// delivery never burns the id a real delivery needs.
export function verifyWebhookEvent({
  secret, payload, headers, now = Date.now(),
  toleranceMs = DEFAULT_TOLERANCE_MS, replayGuard = null,
} = {}) {
  const id = headers?.['webhook-id'];
  const ts = headers?.['webhook-timestamp'];
  const sig = headers?.['webhook-signature'];
  if (!id || !ts || !sig || typeof payload !== 'string'
    || !Number.isFinite(Number(ts))) {
    return { ok: false, reason: 'malformed' };
  }
  if (Math.abs(now - Number(ts) * 1000) > toleranceMs) {
    return { ok: false, reason: 'stale_timestamp' };
  }
  let want;
  try {
    want = createHmac('sha256', keyFromSecret(secret))
      .update(`${id}.${ts}.${payload}`).digest();
  } catch {
    return { ok: false, reason: 'bad_signature' };
  }
  const matches = String(sig).split(' ').some((part) => {
    const given = Buffer.from(part.replace(/^v1,/, ''), 'base64');
    return given.length === want.length && timingSafeEqual(given, want);
  });
  if (!matches) return { ok: false, reason: 'bad_signature' };
  if (replayGuard && !replayGuard.checkAndRecord(id)) {
    return { ok: false, reason: 'replay' };
  }
  return { ok: true, id };
}

function validateUrl(url) {
  let parsed;
  try { parsed = new URL(url); } catch {
    throw new Error('webhook url must be a valid https url');
  }
  if (parsed.protocol !== 'https:') {
    throw new Error('webhook url must be https');
  }
  if (parsed.username || parsed.password) {
    throw new Error('webhook url must not carry credentials');
  }
  return parsed.toString();
}

const retryable = (status) =>
  status === 408 || status === 429 || (status >= 500 && status <= 599);

export function createWebhookDispatcher({
  secret,
  send,
  now = Date.now,
  sleep = (ms) => new Promise((r) => setTimeout(r, ms)),
  random = Math.random,
  maxAttempts = 5,
  baseDelayMs = 1000,
  maxDelayMs = 60_000,
  onFailure = null,
} = {}) {
  keyFromSecret(secret); // fail at wiring time, not first delivery
  if (typeof send !== 'function') {
    throw new Error('webhook dispatcher needs a send transport');
  }
  if (!Number.isInteger(maxAttempts) || maxAttempts < 1) {
    throw new Error('maxAttempts must be a positive integer');
  }

  return {
    async deliver({ url, type, data, id = `evt_${randomUUID()}` } = {}) {
      const target = validateUrl(url);
      if (!WEBHOOK_EVENT_TYPES.includes(type)) {
        throw new Error(`unknown webhook event type: ${type}`);
      }
      if (!data || typeof data !== 'object' || Array.isArray(data)) {
        throw new Error('webhook data must be a plain object');
      }
      if (typeof id !== 'string' || !/^[A-Za-z0-9_-]{1,128}$/.test(id)) {
        throw new Error('webhook event id must be 1-128 word characters');
      }
      let body;
      try {
        body = JSON.stringify({
          id, type, createdAt: new Date(now()).toISOString(), data,
        });
      } catch {
        throw new Error('webhook data must be a serialisable plain object');
      }
      if (Buffer.byteLength(body) > MAX_PAYLOAD_BYTES) {
        throw new Error('webhook payload too large');
      }

      const delaysMs = [];
      let lastStatus = null;
      let failureClass = null;
      for (let attempt = 1; attempt <= maxAttempts; attempt++) {
        const timestamp = Math.floor(now() / 1000);
        let response = null;
        try {
          response = await send({
            url: target,
            method: 'POST',
            headers: {
              'content-type': 'application/json',
              'webhook-id': id,
              'webhook-timestamp': String(timestamp),
              'webhook-signature': signWebhook(
                { secret, id, timestamp, payload: body }),
            },
            body,
          });
        } catch {
          failureClass = 'transport'; // detail stays out of results
        }
        if (response && Number.isFinite(response.status)) {
          lastStatus = response.status;
          if (lastStatus >= 200 && lastStatus < 300) {
            return { id, type, status: 'delivered', attempts: attempt,
              lastStatus, delaysMs };
          }
          if (!retryable(lastStatus)) {
            return { id, type, status: 'rejected', attempts: attempt,
              lastStatus, failureClass: 'http', delaysMs };
          }
          failureClass = 'http';
        } else if (response) {
          failureClass = 'transport'; // reply with no status proves nothing
        }
        if (attempt === maxAttempts) break;
        // Exponential backoff with jitter. A Retry-After from the
        // receiver wins, capped so a hostile or broken receiver
        // cannot park the queue for an hour.
        const backoff = Math.min(maxDelayMs, baseDelayMs * 2 ** (attempt - 1));
        const retryAfterSec = Number(response?.headers?.['retry-after']);
        const delay = Number.isFinite(retryAfterSec) && retryAfterSec > 0
          ? Math.min(maxDelayMs, retryAfterSec * 1000)
          : Math.min(maxDelayMs, Math.round(backoff + random() * backoff * 0.25));
        delaysMs.push(delay);
        await sleep(delay);
      }
      const failed = { id, type, status: 'failed', attempts: maxAttempts,
        lastStatus, failureClass, delaysMs };
      // Dead-letter sink is the caller's; a throwing sink must not
      // mask the delivery result it was told about.
      try { onFailure?.({ ...failed }); } catch { /* sink fault, result stands */ }
      return failed;
    },
  };
}
