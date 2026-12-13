// Billing-before-LLM gate (decided rule): entitlement and quota are
// verified BEFORE any LLM call. No entitlement / expired / quota spent
// means the LLM function is never invoked — cost and abuse containment.
// Stub: entitlement records come from the payments phase later; this
// module only checks the shape it is handed.
export const TIERS = {
  'free-trial': { label: 'Free Trial' },
  jjc: { label: 'JJC' },
  'obong-owo': { label: 'Ọbọñg Owo (Pro)' },
  odogwu: { label: 'Òdógwú (Premium)' },
};

export function checkEntitlement(ent, now = Date.now()) {
  if (!ent || typeof ent !== 'object') return { ok: false, reason: 'none' };
  if (!TIERS[ent.tier]) return { ok: false, reason: 'unknown-tier' };
  if (typeof ent.expiresAt !== 'number' || ent.expiresAt <= now)
    return { ok: false, reason: 'expired' };
  if (typeof ent.quotaLeft !== 'number' || ent.quotaLeft <= 0)
    return { ok: false, reason: 'quota' };
  return { ok: true, tier: ent.tier };
}

const REPLIES = {
  none: 'You need an active plan to use analysis chat. See /account for plans.',
  'unknown-tier': 'Your plan could not be verified. See /account or /support.',
  expired: 'Your plan has expired. Renew via /account to continue.',
  quota: 'You have reached your plan quota limit for now. See /account.',
};

export async function gateLLM(ctx, llmFn, now = Date.now()) {
  const check = checkEntitlement(ctx?.entitlement, now);
  if (!check.ok) return { ok: false, reason: check.reason, reply: REPLIES[check.reason] };
  const reply = await llmFn(ctx);
  return { ok: true, tier: check.tier, reply };
}
