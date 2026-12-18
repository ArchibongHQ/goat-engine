// Q53: secrets rotation plan. Names and cadence only; values live in the
// Secure Vault or provider console and never enter this repo.
export const ROTATION_REGISTRY = Object.freeze([
  { name: "board-signing-key", kind: "signing", cadenceDays: 90, owner: "Peter", overlapHours: 24 },
  { name: "webhook-hmac-secret", kind: "webhook", cadenceDays: 90, owner: "Peter", overlapHours: 24 },
  { name: "confirmation-hmac-key", kind: "hmac", cadenceDays: 90, owner: "Peter", overlapHours: 1 },
  { name: "ai-provider-api-key", kind: "provider", cadenceDays: 90, owner: "Peter", overlapHours: 24 },
  { name: "database-url", kind: "database", cadenceDays: 180, owner: "Peter", overlapHours: 24 },
  { name: "telegram-bot-token", kind: "provider", cadenceDays: 180, owner: "Peter", overlapHours: 1 },
]);
export function rotationStatus(registry, lastRotated, now = Date.now()) {
  return registry.map((entry) => {
    const last = lastRotated[entry.name];
    if (!last) return { name: entry.name, state: "never-rotated", dueInDays: 0 };
    const dueAt = last + entry.cadenceDays * 86_400_000;
    const dueInDays = Math.floor((dueAt - now) / 86_400_000);
    return { name: entry.name, state: dueInDays < 0 ? "overdue" : dueInDays <= 14 ? "due-soon" : "ok", dueInDays };
  });
}
export function rotationChecklist(entry) {
  return [
    `Create the new ${entry.name} in the provider console or vault (owner: ${entry.owner})`,
    `Deploy new value alongside old for the ${entry.overlapHours}h overlap window`,
    "Verify health checks and one signed or authenticated round trip",
    "Revoke the old value; confirm rejection",
    "Record date and actor in the rotation log; never record the value",
    "If leak is suspected, revoke first and rotate immediately, cadence does not apply",
  ];
}
