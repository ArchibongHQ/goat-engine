// Daily report entitlement for the paid dashboard.
//
// Product decisions applied:
// - Daily report is tiered in the dashboard. Free preview, paid full
//   reasoning (Decision queue, 17 Dec 2026).
// - Early night-before board is top tier only, labelled early
//   (Decision 27).
// - Tier delay mirrors the chat delay ladder: JJC 60s, Obong Owo 10s,
//   Odogwu instant, applied from publish time.
// - The public Cloudflare Pages link is Peter private preview only.
//   No unauthenticated route serves paid reports in the product path.
//
// Pure decision function. The server resolves the signed-in user and
// subscription first, then asks here. Default is deny.
import { TIERS, normalizeTier } from '../chat-tiers/index.js';

export const REPORT_KINDS = Object.freeze(['report', 'all-fixtures']);

export function decideReportAccess({
  userId = null,
  tier = null,
  subscriptionActive = false,
  kind = 'report',
  early = false,
  publishedAtMs = null,
  nowMs = Date.now(),
} = {}) {
  if (!REPORT_KINDS.includes(kind)) {
    return { allowed: false, status: 404, reason: 'unknown_report' };
  }
  if (!userId) {
    return { allowed: false, status: 401, reason: 'sign_in_required' };
  }
  const tierId = normalizeTier(tier);
  if (!tierId || !TIERS[tierId]) {
    return { allowed: false, status: 403, reason: 'unknown_tier' };
  }
  if (tierId === 'free-trial') {
    return {
      allowed: false, status: 403, reason: 'free_preview_only',
      preview: true,
    };
  }
  if (!subscriptionActive) {
    return { allowed: false, status: 403, reason: 'subscription_inactive' };
  }
  if (early && tierId !== 'odogwu') {
    return { allowed: false, status: 403, reason: 'early_top_tier_only' };
  }
  const delayMs = TIERS[tierId].chat.delayMs ?? 0;
  if (publishedAtMs !== null && nowMs < publishedAtMs + delayMs) {
    return {
      allowed: false, status: 403, reason: 'tier_delay_pending',
      releaseAtMs: publishedAtMs + delayMs,
    };
  }
  return { allowed: true, status: 200, reason: 'entitled', tier: tierId };
}
