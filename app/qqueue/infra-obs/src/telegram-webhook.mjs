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
export function botGate({ killSwitchOn, webHealthy }) {
  return { botAcceptsUpdates: !killSwitchOn, webAffected: false, webHealthy: Boolean(webHealthy) };
}

// Fan-out plan with jitter so a broadcast spreads instead of bursting.
export function fanOutPlan(recipientCount, { perSecond = 25, jitterMs = 250, seed = 1 } = {}) {
  let s = seed;
  const rand = () => { s = (s * 1103515245 + 12345) % 2147483648; return s / 2147483648; };
  return Array.from({ length: recipientCount }, (_, i) => ({
    index: i,
    sendAtMs: Math.floor(i / perSecond) * 1000 + Math.floor(rand() * jitterMs),
  }));
}

export function makeWebhookHandler({ queue, expectedSecret, seen = new Set(), maxSeen = 10000 }) {
  if (!queue) throw new Error("queue required");
  if (!expectedSecret || expectedSecret === "PLACEHOLDER") {
    throw new Error("webhook secret is a placeholder; set it via Secure Vault before enabling");
  }
  return function handleWebhook({ headers = {}, body }) {
    const given = headers[WEBHOOK_PLACEHOLDER.secretHeader];
    if (!given || !timingSafeEqual(String(given), expectedSecret)) {
      return { status: 401, action: "rejected-bad-secret" };
    }
    const updateId = body?.update_id;
    if (!Number.isInteger(updateId)) return { status: 400, action: "rejected-no-update-id" };
    if (seen.has(updateId)) return { status: 200, action: "duplicate-ignored", updateId };
    seen.add(updateId);
    if (seen.size > maxSeen) seen.delete(seen.values().next().value); // bounded memory
    const { job, duplicate } = queue.enqueue("telegram-update", body, {
      idempotencyKey: `telegram-update-${updateId}`,
    });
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
