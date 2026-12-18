// Blocked-slice proof helpers, 17 Dec 2026. Localhost and test mode only.
// No spend, no live keys, no invented scores, prices or proof. Each helper
// fails closed until its real gate (vendor key, consent, spend, accountant)
// is cleared by the owner.
import { timingSafeEqual } from 'node:crypto';

const LIVE_SCORE_LABEL = 'AI search result, not a licensed live feed. Open the source and check the time before you act.';

// Promise 7, day-one route decided 17 Dec 2026: live scores by AI search.
// Only sourced results pass. Snippets stay verbatim; no score is parsed,
// guessed or filled in. No source means unavailable, never a fake match.
export async function liveScoresFromSearch({ query, search } = {}) {
  if (!query || typeof search !== 'function') {
    return { ok: true, status: 'unavailable', label: LIVE_SCORE_LABEL, matches: [], note: 'Search provider not connected yet. No scores are invented.' };
  }
  const results = await search(query).catch(() => []);
  const matches = (Array.isArray(results) ? results : [])
    .filter((r) => r && typeof r.url === 'string' && r.url.startsWith('https://') && typeof r.snippet === 'string' && r.snippet)
    .map((r) => ({ title: String(r.title || ''), snippet: r.snippet, sourceUrl: r.url, fetchedAt: r.fetchedAt || null }));
  return { ok: true, status: matches.length ? 'ai-search' : 'unavailable', label: LIVE_SCORE_LABEL, matches };
}

// Q25 second naira rail: Flutterwave hosted checkout, same shape the
// payments module expects from secondRail. Test keys only. A live key
// fails closed here; live money stays gated on name, CAC and counsel.
// Prospa is a bank account rail, not a checkout API in this slice: it
// stays a settlement account until its API terms are confirmed in writing.
export function flutterwaveSecondRail({ env = {}, fetchImpl = globalThis.fetch } = {}) {
  const secret = env.FLUTTERWAVE_SECRET_KEY || '';
  const webhookHash = env.FLUTTERWAVE_WEBHOOK_HASH || '';
  const configured = secret.startsWith('FLWSECK_TEST-') && typeof fetchImpl === 'function';
  // Time bounded like the other payment rails (15s): a hung rail
  // settles as a failed shape, never a throw into checkout.
  const call = async (path, opts = {}) => {
    try {
      const res = await fetchImpl(`https://api.flutterwave.com${path}`, {
        ...opts,
        headers: { authorization: `Bearer ${secret}`, 'content-type': 'application/json' },
        signal: AbortSignal.timeout(15000),
      });
      const body = await res.json().catch(() => ({}));
      return { res, body };
    } catch {
      return { res: null, body: {} };
    }
  };
  return {
    provider: 'flutterwave',
    configured,
    state: configured ? 'test-mode configured' : 'test key not configured, live keys refused here',
    async initialize(checkout, email) {
      if (!configured) return { ok: false, reason: 'second_rail_not_configured' };
      const { body } = await call('/v3/payments', {
        method: 'POST',
        body: JSON.stringify({
          tx_ref: checkout.reference,
          amount: checkout.amountMinor / 100,
          currency: checkout.currency || 'NGN',
          customer: { email },
          payment_options: 'card,banktransfer,ussd',
        }),
      });
      const link = body?.data?.link;
      // Payments module shape: hostedCheckoutUrl plus mode, the same
      // fields Paystack and Bachs return. checkoutUrl stays as an alias.
      return link ? { ok: true, mode: 'test', hostedCheckoutUrl: link, checkoutUrl: link, reference: checkout.reference }
        : { ok: false, reason: 'flutterwave_initialize_failed' };
    },
    // The payments poller verifies by our checkout reference, so look
    // the transaction up by tx_ref, not by Flutterwave transaction id.
    // Return the payments shape: status, amountMinor, currency.
    async verify(reference) {
      if (!configured) return { ok: false, status: 'unknown', reason: 'second_rail_not_configured' };
      const { res, body } = await call(`/v3/transactions/verify_by_reference?tx_ref=${encodeURIComponent(reference)}`);
      if (!res) return { ok: false, status: 'unknown', reason: 'second_rail_unavailable' };
      const d = body?.data || {};
      const ok = body?.status === 'success' && d.status === 'successful' && d.tx_ref === reference;
      return { ok, status: ok ? 'success' : 'failed', reference: d.tx_ref || null,
        amountMinor: ok ? Math.round(Number(d.amount) * 100) : null, currency: d.currency || null };
    },
    verifyWebhookHash(headerValue) {
      if (!webhookHash || !headerValue) return false;
      const a = Buffer.from(String(headerValue));
      const b = Buffer.from(webhookHash);
      return a.length === b.length && timingSafeEqual(a, b);
    },
  };
}

// Q28 receipts: sequential number and a VAT breakdown at 7.5 percent,
// the standard Nigeria rate. Prices are treated as VAT inclusive here.
// That treatment, the TIN line and e-invoicing stay gated on the
// accountant and counsel. Test receipts say so on their face.
export function buildReceipt({ sequence, reference, amountMinor, tier, days, testMode = true, tin = null } = {}) {
  if (!Number.isInteger(sequence) || sequence < 1 || !Number.isInteger(amountMinor) || amountMinor < 0) {
    return { ok: false, reason: 'invalid_receipt_input' };
  }
  const netMinor = Math.round(amountMinor / 1.075);
  return {
    ok: true,
    number: `DFT-${String(sequence).padStart(6, '0')}`,
    reference: reference || null,
    tier: tier || null,
    days: days || null,
    grossMinor: amountMinor,
    netMinor,
    vatMinor: amountMinor - netMinor,
    vatRatePercent: 7.5,
    currency: 'NGN',
    tin,
    label: testMode ? 'Test mode receipt. No money moved.' : 'Receipt',
    gate: 'VAT treatment, TIN and e-invoicing need accountant and counsel sign-off before live use.',
  };
}

// Q114 referral: give 3 days, get 3 days, never cash. The grant only
// fires after the referee has a paid pass, so trial farming earns nothing.
export function referralGrant({ referrerId, refereeId, refereePaid } = {}) {
  if (!referrerId || !refereeId || referrerId === refereeId) return { ok: false, reason: 'invalid_referral_pair' };
  if (!refereePaid) return { ok: false, reason: 'referee_not_paid_yet', referrerDays: 0, refereeDays: 0, cash: 0 };
  return { ok: true, idempotencyKey: `referral:${referrerId}:${refereeId}`, referrerDays: 3, refereeDays: 3, cash: 0 };
}

// Promise 21 founding badge and price lock: first cohort only, price
// locked at the grant price while the member stays subscribed.
export function foundingPriceLock({ userId, tier, days, naira, cohortSize = 50, cohortIndex } = {}) {
  if (!userId || !tier || !(naira >= 0) || !Number.isInteger(cohortIndex) || cohortIndex < 1 || cohortIndex > cohortSize) {
    return { ok: false, reason: 'outside_founding_cohort' };
  }
  return {
    ok: true, userId, tier, days, foundingBadge: true, lockedNaira: naira, cohortIndex, cohortSize,
    rule: 'Founding price locked while subscribed. A lapse ends the lock.',
  };
}

// Intercom support prep. Cost checked 17 Dec 2026 from public pricing
// summaries of Intercom pages: no free plan, 14-day trial with no card,
// Essential 19 USD per seat per month billed annually for new customers
// (list 29, monthly 39), Fin 0.99 USD per outcome. Nothing loads and no
// trial starts until spend is approved and the user has consented.
export function intercomPrep({ appId = null, consent = false, spendApproved = false } = {}) {
  const enabled = Boolean(appId && consent && spendApproved);
  return {
    enabled,
    scriptUrl: enabled ? `https://widget.intercom.io/widget/${encodeURIComponent(appId)}` : null,
    reason: enabled ? 'ready' : 'held: needs app id, user consent and spend approval, in that order',
    cost: {
      freePlan: false,
      trialDays: 14,
      trialNeedsCard: false,
      essentialNewCustomerUsdPerSeatMonthAnnual: 19,
      essentialListUsdPerSeatMonthAnnual: 29,
      essentialUsdPerSeatMonthMonthly: 39,
      finUsdPerOutcome: 0.99,
      checked: '2026-12-17',
    },
  };
}

// Referral credit ledger: the grant above is pure, this makes it
// once-only per pair so a replayed paid event cannot credit twice.
// Days only, never cash. Persistence swaps the Set for a unique
// database key on the same idempotency key at deploy.
export function createReferralLedger() {
  const credited = new Set();
  return {
    apply(input = {}) {
      const grant = referralGrant(input);
      if (!grant.ok) return grant;
      if (credited.has(grant.idempotencyKey)) {
        return { ok: false, reason: 'referral_already_credited', referrerDays: 0, refereeDays: 0, cash: 0 };
      }
      credited.add(grant.idempotencyKey);
      return grant;
    },
  };
}
