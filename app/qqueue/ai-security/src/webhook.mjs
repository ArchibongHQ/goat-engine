// Q58: webhook replay guard. Signature over timestamp plus raw body,
// five minute window, event id dedupe. Secret injected, never stored here.
import { createHmac, timingSafeEqual } from "node:crypto";

export class WebhookGuard {
  constructor({ secret, windowMs = 5 * 60_000, maxSeen = 10_000 } = {}) {
    if (!secret) throw new Error("webhook secret must be injected");
    this.secret = secret; this.windowMs = windowMs; this.maxSeen = maxSeen; this.seen = new Map();
  }
  sign(timestamp, rawBody) {
    return createHmac("sha256", this.secret).update(`${timestamp}.${rawBody}`).digest("hex");
  }
  verify({ timestamp, rawBody, signature, eventId, now = Date.now() }) {
    if (!eventId) return { ok: false, reason: "missing-event-id" };
    eventId = String(eventId);
    if (!Number.isFinite(timestamp) || typeof rawBody !== "string") return { ok: false, reason: "bad-signature" };
    if (Math.abs(now - timestamp) > this.windowMs) return { ok: false, reason: "stale-timestamp" };
    const expected = this.sign(timestamp, rawBody);
    const a = Buffer.from(String(signature ?? "")), b = Buffer.from(expected);
    if (a.length !== b.length || !timingSafeEqual(a, b)) return { ok: false, reason: "bad-signature" };
    if (this.seen.has(eventId)) return { ok: false, reason: "replay" };
    this.seen.set(eventId, now);
    if (this.seen.size > this.maxSeen) this.seen.delete(this.seen.keys().next().value);
    return { ok: true };
  }
}
