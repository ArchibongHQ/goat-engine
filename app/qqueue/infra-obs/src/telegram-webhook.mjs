// Q67 Telegram webhook mode placeholder. Local handler contract only:
// verify the secret header, dedupe by update_id, enqueue, ack fast.
// No bot token, no public URL, no live calls. Polling stays the fallback
// until the owner approves a public hostname and the webhook secret is set
// through the Secure Vault flow.

export const WEBHOOK_PLACEHOLDER = {
  mode: "webhook-placeholder",
  fallbackMode: "polling",
  publicUrl: "PLACEHOLDER", // needs Q66 tunnel hostname first
  secretHeader: "x-telegram-bot-api-secret-token",
  secretValue: "PLACEHOLDER", // secret: Secure Vault only
  ackBudgetMs: 2000, // ack first, work in the Q68 queue
  killSwitch: "independent-of-web (placeholder flag)",
  healthProbe: "bot-own-liveness, separate from web health",
  fanOut: { rateLimited: true, jitterMs: 250, note: "daily push must not hit Telegram limits at 07:00 WAT" },
};

// Q67 kill switch: stopping the bot must not stop the web, and the
// reverse. State is injected; wiring to a real flag store is a later step.
export function botGate({ killSwitchOn, webHealthy } = {}) {
  // Fail closed: an unknown gate state used to accept updates, because
  // a missing killSwitchOn is falsy. Unknown means refuse, not accept.
  if (typeof killSwitchOn !== "boolean") throw new Error("killSwitchOn must be true or false");
  if (typeof webHealthy !== "boolean") throw new Error("webHealthy must be true or false");
  return { botAcceptsUpdates: !killSwitchOn, webAffected: false, webHealthy };
}

// Fan-out plan with jitter so a broadcast spreads instead of bursting.
export function fanOutPlan(recipientCount, { perSecond = 25, jitterMs = 250, seed = 1 } = {}) {
  if (!Number.isInteger(recipientCount) || recipientCount < 0) {
    throw new Error("recipientCount must be an integer, 0 or more");
  }
  if (!Number.isFinite(perSecond) || perSecond <= 0) {
    throw new Error("perSecond must be a finite number above 0");
  }
  if (!Number.isFinite(jitterMs) || jitterMs < 0) {
    throw new Error("jitterMs must be a finite number, 0 or more");
  }
  // A negative or fractional seed made the jitter negative, so sends
  // landed before their slot and could burst past the rate limit.
  if (!Number.isInteger(seed) || seed < 0) throw new Error("seed must be an integer, 0 or more");
  let s = seed;
  const rand = () => { s = (s * 1103515245 + 12345) % 2147483648; return s / 2147483648; };
  return Array.from({ length: recipientCount }, (_, i) => ({
    index: i,
    sendAtMs: Math.floor(i / perSecond) * 1000 + Math.floor(rand() * jitterMs),
  }));
}

export function makeWebhookHandler({ queue, expectedSecret, seen = new Set(), maxSeen = 10000 }) {
  if (!queue || typeof queue.enqueue !== "function") throw new Error("queue with enqueue required");
  if (!(seen instanceof Set)) throw new Error("seen must be a Set of update ids");
  if (typeof expectedSecret !== "string" || !expectedSecret.trim() || expectedSecret === "PLACEHOLDER") {
    throw new Error("webhook secret is a placeholder; set it via Secure Vault before enabling");
  }
  if (!Number.isInteger(maxSeen) || maxSeen < 1) {
    throw new Error("maxSeen must be a positive integer");
  }
  return function handleWebhook(input) {
    const { headers = {}, body } = input && typeof input === "object" ? input : {};
    const safeHeaders = headers && typeof headers === "object" && !Array.isArray(headers) ? headers : {};
    // Header names are case-insensitive; not every framework lowercases them.
    const givenKey = Object.keys(safeHeaders).find(
      (k) => k.toLowerCase() === WEBHOOK_PLACEHOLDER.secretHeader,
    );
    const given = givenKey ? safeHeaders[givenKey] : undefined;
    // Only the exact secret string matches. Coercing a numeric header
    // value to text would let a non-string shape pass as the secret.
    if (typeof given !== "string" || !given || !timingSafeEqual(given, expectedSecret)) {
      return { status: 401, action: "rejected-bad-secret" };
    }
    const updateId = body?.update_id;
    if (!Number.isInteger(updateId) || updateId < 1) {
      return { status: 400, action: "rejected-no-update-id" };
    }
    if (seen.has(updateId)) return { status: 200, action: "duplicate-ignored", updateId };
    // Enqueue first, mark seen after. Marking first would burn the
    // update_id when the queue throws, and the Telegram retry of the
    // same update would then read as a duplicate and be lost. The
    // queue idempotency key still dedupes if seen was evicted.
    const { job, duplicate } = queue.enqueue("telegram-update", body, {
      idempotencyKey: `telegram-update-${updateId}`,
    });
    seen.add(updateId);
    while (seen.size > maxSeen) seen.delete(seen.values().next().value); // bounded memory
    return { status: 200, action: duplicate ? "duplicate-ignored" : "enqueued", updateId, jobId: job.id };
  };
}

// Constant-time compare without importing crypto config or secrets here.
function timingSafeEqual(a, b) {
  if (a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i += 1) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}
