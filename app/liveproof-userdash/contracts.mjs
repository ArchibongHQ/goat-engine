// Data-contract layer for the Section B user dashboard screens.
// Pure functions: board bundle plus account snapshot in, screen models out.
// No network, no vendor call, no invented user, win, or code. A screen is
// live-proof-ready when the live services supply these two inputs in this
// shape; until then every model carries its gate plainly.
//
// Reuses the decided tier ladder and meters from user-dashboard and the
// bundle allowlist schema from bundle-bridge. Nothing is restated here.
import { TIERS, REPORT_CATALOGUE, BOOKMAKERS, reportsForTier, tierMeters, formatWAT, lagosDayKey } from '../user-dashboard/dashboard-core.mjs';
import { validateBundle } from '../bundle-bridge/src/schema.js';

export const TIER_IDS = Object.freeze(Object.keys(TIERS));
const SECRET_KEY = /password|token|secret|apikey|linkcode|pendingcode/;
const fail = (reason, extra = {}) => ({ ok: false, reason, ...extra });
const isObj = (v) => Boolean(v) && typeof v === 'object' && !Array.isArray(v);
const isNum = (v) => typeof v === 'number' && Number.isFinite(v);

// Secret-shaped keys are refused at any depth, any casing. The snapshot
// is a trust boundary: a nested token must never ride into a screen.
function findSecretKey(value, seen = new Set()) {
  if (!value || typeof value !== 'object' || seen.has(value)) return null;
  seen.add(value);
  for (const [k, v] of Object.entries(value)) {
    if (SECRET_KEY.test(k.toLowerCase().replace(/[^a-z]/g, ''))) return k;
    const hit = findSecretKey(v, seen);
    if (hit) return hit;
  }
  return null;
}

const validDay = (v) => {
  if (typeof v !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(v)) return false;
  const d = new Date(`${v}T00:00:00.000Z`);
  return !Number.isNaN(d.getTime()) && d.toISOString().slice(0, 10) === v;
};
// A date field is null or a real calendar date/time string. Anything
// else (number, object, array, garbage, impossible day) fails closed.
const validDateOrNull = (v) => v === null
  || (typeof v === 'string' && validDay(v.slice(0, 10))
    && (v.length === 10 || v[10] === 'T') && !Number.isNaN(Date.parse(v)));
const validLimit = (v) => v === null || (isNum(v) && v >= 0 && v <= 100000000);
const LIMIT_KEYS = ['dailyNaira', 'weeklyNaira', 'monthlyNaira'];
const validLimits = (limits, { partial = false } = {}) => isObj(limits)
  && LIMIT_KEYS.every((k) => (partial && !(k in limits)) || validLimit(limits[k]));

// Account snapshot gate: shape checked, secrets refused by construction.
// Every section the screens read must be present and well formed; a
// missing or malformed section fails closed instead of throwing later.
export function validateAccountSnapshot(a) {
  if (!isObj(a)) return fail('account_snapshot_required');
  const secretKey = findSecretKey(a);
  if (secretKey) return fail('secret_field_refused', { key: secretKey });
  if (typeof a.tierId !== 'string' || !Object.hasOwn(TIERS, a.tierId)) {
    return fail('unknown_tier', { tierId: typeof a.tierId === 'string' ? a.tierId : null });
  }
  if (typeof a.accountId !== 'string' || !a.accountId) return fail('account_id_required');
  if (typeof a.displayName !== 'string' || !a.displayName) return fail('display_name_required');
  if (typeof a.email !== 'string' || !a.email) return fail('email_required');
  if (typeof a.emailConfirmed !== 'boolean') return fail('email_confirmed_must_be_boolean');
  if (!validDateOrNull(a.planExpiresAt ?? null) || a.planExpiresAt === undefined) return fail('plan_expiry_invalid');
  if (!isObj(a.telegram) || typeof a.telegram.linked !== 'boolean'
    || !(a.telegram.handle === null || typeof a.telegram.handle === 'string')) {
    return fail('telegram_section_invalid');
  }
  if (!isObj(a.usageToday) || !isNum(a.usageToday.queries) || a.usageToday.queries < 0
    || !isNum(a.usageToday.conversions) || a.usageToday.conversions < 0) {
    return fail('usage_section_invalid');
  }
  if (!isObj(a.researchBalance) || !isNum(a.researchBalance.units) || a.researchBalance.units < 0
    || !validDateOrNull(a.researchBalance.resetAt) || a.researchBalance.resetAt === null) {
    return fail('research_balance_section_invalid');
  }
  if (!isObj(a.settings) || !BOOKMAKERS.includes(a.settings.defaultBookmaker)) {
    return fail('default_bookmaker_invalid', { bookmakers: [...BOOKMAKERS] });
  }
  if (typeof a.settings.country !== 'string' || !a.settings.country) return fail('country_invalid');
  if (!['en', 'pcm'].includes(a.settings.language)) return fail('language_invalid');
  if (!isObj(a.settings.notifications)
    || !Object.values(a.settings.notifications).every((v) => typeof v === 'boolean')) {
    return fail('notifications_invalid');
  }
  if (a.settings.thinkingDepth !== undefined && !['standard', 'deep'].includes(a.settings.thinkingDepth)) {
    return fail('thinking_depth_invalid');
  }
  if (a.settings.mode !== undefined && typeof a.settings.mode !== 'string') return fail('mode_invalid');
  if (!isObj(a.responsible)) return fail('responsible_section_required');
  if (!validDateOrNull(a.responsible.pausedUntil)) return fail('paused_until_invalid');
  if (!validDateOrNull(a.responsible.selfExcludedUntil)) return fail('self_excluded_until_invalid');
  if (!validLimits(a.responsible.limits)) return fail('limits_invalid');
  const pending = a.responsible.pendingLimitRaise;
  if (!(pending === null || (isObj(pending) && validLimits(pending.limits, { partial: true })
    && validDateOrNull(pending.appliesAt) && pending.appliesAt !== null))) {
    return fail('pending_limit_raise_invalid');
  }
  if (!Array.isArray(a.history)) return fail('history_must_be_array');
  for (const h of a.history) {
    if (!isObj(h) || !['query', 'conversion', 'import'].includes(h.kind)) {
      return fail('history_kind_invalid', { kind: isObj(h) && typeof h.kind === 'string' ? h.kind : null });
    }
    if (!validDateOrNull(h.at) || h.at === null) return fail('history_at_invalid');
    if (h.id !== undefined && typeof h.id !== 'string') return fail('history_id_invalid');
    if (h.summary !== undefined && typeof h.summary !== 'string') return fail('history_summary_invalid');
  }
  if (!(a.checkout === null || (isObj(a.checkout) && typeof a.checkout.reference === 'string'
    && validDateOrNull(a.checkout.startedAt) && a.checkout.startedAt !== null
    && typeof a.checkout.entitlementActive === 'boolean'))) {
    return fail('checkout_invalid');
  }
  // Canonical Lagos day key only. Any other shape could replay the
  // once-daily Feeling Lucky claim, so it fails closed here.
  if (!(a.feelingLuckyClaimedOn === null || validDay(a.feelingLuckyClaimedOn))) {
    return fail('feeling_lucky_claimed_on_invalid');
  }
  return { ok: true };
}

// Bundle gate shared by build and reveal: schema allowlist plus
// duplicate slip names / report titles, which are ambiguous by name.
function validateBundleForDashboard(bundle) {
  try { validateBundle(bundle); } catch (e) { return fail('bundle_invalid', { detail: e.paths ?? 'invalid' }); }
  const slipNames = new Set();
  for (const slip of bundle.slips) {
    if (slipNames.has(slip.name)) return fail('bundle_duplicate_slip', { name: slip.name });
    slipNames.add(slip.name);
  }
  const reportTitles = new Set();
  for (const report of bundle.reports) {
    if (reportTitles.has(report.title)) return fail('bundle_duplicate_report', { title: report.title });
    reportTitles.add(report.title);
  }
  return { ok: true };
}

const slipByReport = (bundle) => new Map(bundle.slips.map((s) => [s.name, s]));
const reportBody = (bundle, id) => bundle.reports.find((r) => r.title === id)?.body ?? null;

// Tier fencing is the core contract: a report outside the tier carries
// no body, no legs, no code. Corners is a top-tier report like any
// other and ships only when the delivered board qualifies it.
export function reportsScreen(bundle, tierId) {
  const reports = reportsForTier(tierId);
  if (!reports || !isObj(bundle) || !Array.isArray(bundle.slips) || !Array.isArray(bundle.reports)) return [];
  const slips = slipByReport(bundle);
  // A slip code embedded in report prose is still a code. Bodies carry
  // no code at all; entitled codes ride only in slipCode, and the
  // Feeling Lucky code rides nowhere in a screen model.
  const codes = bundle.slips.map((slip) => slip.code).filter((c) => typeof c === 'string' && c)
    .sort((x, y) => y.length - x.length);
  const scrubBody = (body) => (typeof body !== 'string' ? null
    : codes.reduce((text, code) => text.split(code).join('[code redacted]'), body));
  return reports.map((r) => {
    const entitled = r.included;
    const slip = entitled ? slips.get(r.id) : undefined;
    return {
      id: r.id, name: r.name, included: r.included, status: entitled ? 'included' : r.status,
      body: entitled ? scrubBody(reportBody(bundle, r.id)) : null,
      legCount: slip ? slip.legs.length : 0,
      totalOdds: slip ? slip.totalOdds : null,
      // Feeling Lucky code never rides in a screen model. Copy goes
      // through revealFeelingLuckyCode below, at tap time only.
      slipCode: entitled && r.id !== 'feeling-lucky' && slip ? slip.code : null,
      copyable: Boolean(entitled && slip && r.id !== 'feeling-lucky'),
      upgradeNote: r.included ? null : 'Not in your plan. Upgrade to unlock.',
    };
  });
}

export function slipCodesScreen(bundle, tierId) {
  return reportsScreen(bundle, tierId)
    .filter((r) => REPORT_CATALOGUE.some((c) => c.id === r.id))
    .map(({ id, name, included, status, slipCode, copyable, totalOdds, legCount }) =>
      ({ id, name, included, status, slipCode, copyable, totalOdds, legCount }));
}

// Feeling Lucky in app: once daily, entitled tiers only, code revealed
// only by the explicit copy action, never embedded in the model.
export function feelingLuckyScreen(bundle, account, nowMs) {
  const check = validateAccountSnapshot(account);
  const tier = check.ok ? TIERS[account.tierId] : null;
  const included = Boolean(tier && tier.reports.includes('feeling-lucky'));
  const claimedToday = check.ok && account.feelingLuckyClaimedOn === lagosDayKey(nowMs);
  const issued = isObj(bundle) && Array.isArray(bundle.slips)
    && bundle.slips.some((slip) => slip.name === 'feeling-lucky');
  const block = check.ok ? responsibleBlock(account, nowMs) : 'invalid-account';
  return {
    included, onceDaily: true, claimedToday, issued,
    state: block || (!included ? 'not-in-tier' : !issued ? 'not-issued-yet' : claimedToday ? 'claimed-today' : 'ready'),
    codeInModel: false,
    note: included
      ? 'One Feeling Lucky slip a day, in app. Tap copy to reveal the code at that moment.'
      : 'Feeling Lucky is not in your plan.',
  };
}

export function revealFeelingLuckyCode(bundle, account, nowMs) {
  if (!isNum(nowMs)) return fail('now_invalid');
  const check = validateAccountSnapshot(account);
  if (!check.ok) return check;
  const bundleCheck = validateBundleForDashboard(bundle);
  if (!bundleCheck.ok) return bundleCheck;
  // Pause and self-exclusion block the reveal itself, not only the
  // screen model that leads to it.
  const block = responsibleBlock(account, nowMs);
  if (block) return fail('feeling_lucky_not_ready', { state: block });
  const screen = feelingLuckyScreen(bundle, account, nowMs);
  if (screen.state !== 'ready') return fail('feeling_lucky_not_ready', { state: screen.state });
  const slip = slipByReport(bundle).get('feeling-lucky');
  if (!slip || typeof slip.code !== 'string' || !slip.code) return fail('feeling_lucky_not_ready', { state: 'not-issued-yet' });
  // Returned to the copy handler only. Callers must not log or report it.
  return { ok: true, code: slip.code, claimedOn: lagosDayKey(nowMs) };
}

export function metersScreen(account, nowMs) {
  const meters = tierMeters({ tierId: account.tierId, usage: account.usageToday, nowMs });
  return {
    ...meters,
    researchBalance: {
      units: account.researchBalance.units,
      resetAtWAT: formatWAT(Date.parse(account.researchBalance.resetAt)),
      note: account.researchBalance.units > 0 ? null : 'No research balance. Nothing is invented to fill this meter.',
    },
  };
}

export function profileScreen(account, nowMs) {
  const tier = TIERS[account.tierId];
  return {
    displayName: account.displayName, email: account.email,
    emailConfirmedBadge: account.emailConfirmed,
    plan: tier.displayName, planExpiresAtWAT: account.planExpiresAt ? formatWAT(Date.parse(account.planExpiresAt)) : null,
    telegram: { linked: account.telegram.linked, handle: account.telegram.handle,
      status: account.telegram.linked ? 'connected' : 'not-connected' },
    meters: metersScreen(account, nowMs),
  };
}

export function subscriptionScreen(account, nowMs) {
  return {
    currentPlan: TIERS[account.tierId].displayName,
    meters: metersScreen(account, nowMs),
    tierCards: TIER_IDS.map((id) => ({
      id, displayName: TIERS[id].displayName, current: id === account.tierId,
      durations: TIERS[id].prices.map((p) => ({ days: p.days, priceNaira: p.naira })),
      deliveryNote: TIERS[id].deliveryNote,
    })),
    countrySelector: { selected: account.settings.country, options: ['NG'] },
    payWithSelector: { options: ['Paystack', 'Bachs'], selected: null, gated: 'Hosted checkout only. No money moves until a provider is wired and confirms by signed webhook.' },
    payButton: { label: 'Pay', enabled: false, reason: 'Payment provider not wired live yet.' },
  };
}

export function settingsScreen(account) {
  const s = account.settings;
  return {
    country: s.country, defaultBookmaker: s.defaultBookmaker, bookmakers: [...BOOKMAKERS],
    notifications: Object.fromEntries(['boardAlerts', 'feelingLuckyAlerts', 'emailDigest']
      .filter((k) => typeof s.notifications?.[k] === 'boolean').map((k) => [k, s.notifications[k]])),
    language: s.language, languages: ['en', 'pcm'],
  };
}

// Thinking depth and Mode: top tier only, labelled honestly. Lower tiers
// see the lock and the reason, never a working control.
export function thinkingDepthScreen(account) {
  const topTier = account.tierId === 'odogwu';
  return {
    entitled: topTier,
    thinkingDepth: topTier ? account.settings.thinkingDepth : null,
    mode: topTier ? account.settings.mode : null,
    options: topTier ? ['standard', 'deep'] : [],
    label: topTier
      ? 'Deep thinking runs a longer analysis. It does not change the board or promise a win.'
      : 'Thinking depth and Mode are top tier only.',
  };
}

const pickLimits = (limits) => Object.fromEntries(
  LIMIT_KEYS.filter((k) => isObj(limits) && k in limits).map((k) => [k, limits[k]]));

export function responsibleScreen(account, nowMs) {
  const r = isObj(account?.responsible) ? account.responsible : {};
  // A non-null malformed date is treated as active, never as expired.
  const active = (until) => until !== null && until !== undefined
    && (!validDateOrNull(until) || nowMs < Date.parse(until));
  const wat = (until) => (validDateOrNull(until) && until ? formatWAT(Date.parse(until)) : null);
  return {
    paused: active(r.pausedUntil), pausedUntilWAT: wat(r.pausedUntil),
    selfExcluded: active(r.selfExcludedUntil),
    selfExcludedUntilWAT: wat(r.selfExcludedUntil),
    limits: pickLimits(r.limits),
    // Fresh sanitised copy: later account mutation cannot rewrite a
    // screen model already handed out.
    pendingLimitRaise: isObj(r.pendingLimitRaise)
      ? { limits: pickLimits(r.pendingLimitRaise.limits), appliesAt: r.pendingLimitRaise.appliesAt }
      : null,
    rules: [
      'A pause cannot be shortened or undone early.',
      'Self-exclusion cannot be reversed early, here or by support.',
      'Lowering a limit applies at once. Raising or removing one waits 24 hours.',
      'Export and delete stay available during pause and self-exclusion.',
    ],
  };
}

function responsibleBlock(account, nowMs) {
  const r = responsibleScreen(account, nowMs);
  return r.selfExcluded ? 'self_excluded' : r.paused ? 'paused' : null;
}

// Support has no reverse path while an exclusion or pause is active.
// This is the contract the support screen must call; it always refuses.
export function supportReverseResponsible(account, nowMs, by = 'support') {
  if (!isNum(nowMs)) return fail('now_invalid', { by });
  const check = validateAccountSnapshot(account);
  if (!check.ok) return { ...check, by };
  const s = responsibleScreen(account, nowMs);
  if (s.selfExcluded) return fail('self_exclusion_cannot_be_reversed_early', { by, untilWAT: s.selfExcludedUntilWAT });
  if (s.paused) return fail('pause_cannot_be_reversed_early', { by, untilWAT: s.pausedUntilWAT });
  return { ok: true, reversed: false, note: 'Nothing active to reverse.' };
}

export const EXPORT_SECTIONS = Object.freeze([
  'profile', 'settings', 'responsible', 'usageByDay', 'slips', 'scored', 'telegram', 'audit',
]);
export const DELETE_VENDOR_QUEUE = Object.freeze(['neon', 'clerk', 'backups']);

export function exportDeleteScreen(account) {
  return {
    export: { format: 'goat-ai-user-export-v1', sections: [...EXPORT_SECTIONS], secretsIncluded: false,
      note: 'Passwords and session tokens are never included.' },
    delete: { confirmPhrase: 'DELETE', vendorQueue: [...DELETE_VENDOR_QUEUE],
      note: 'Local erasure is immediate. Vendor erasure is queued and tracked, never claimed done before each vendor confirms.' },
  };
}

export function accountMenuScreen(account, nowMs) {
  const meters = metersScreen(account, nowMs);
  return {
    plan: TIERS[account.tierId].displayName,
    meters: [
      { label: 'Queries', ...meters.queries },
      { label: 'Conversions', ...meters.conversions },
    ],
    items: ['profile', 'upgrade', 'settings', 'help', 'clear-chat', 'sign-out'],
  };
}

export function helpScreen(account) {
  const tier = TIERS[account.tierId];
  return {
    plan: tier.displayName,
    supportWindow: tier.supportWindowMs === null ? 'No chat on Free Trial.'
      : tier.supportWindowMs === 0 ? 'Instant.' : `Within ${tier.supportWindowMs / 3600e3} hours.`,
    routes: [
      { id: 'payment-help', label: 'Payment help' },
      { id: 'responsible-betting', label: 'Responsible betting controls and support links' },
      { id: 'how-billing-works', label: 'How billing works' },
    ],
  };
}

// Pending payment: confirming is never an error state. Entitlement only
// on provider confirmation; late confirmation still activates.
export function pendingPaymentScreen(account, nowMs) {
  const c = account.checkout;
  if (!c) return { state: 'none', message: 'No payment in progress.' };
  if (c.entitlementActive) return { state: 'active', message: 'Payment confirmed. Your plan is active.' };
  const waitedMs = nowMs - Date.parse(c.startedAt);
  return {
    state: 'confirming',
    message: 'Confirming with provider. This is not an error. Late confirmation still activates your plan.',
    reference: waitedMs >= 2 * 60e3 ? c.reference : null,
    referenceNote: waitedMs >= 2 * 60e3 ? 'Quote this reference to support if it stays confirming.' : 'Reference appears here after 2 minutes.',
  };
}

export function howBillingWorksScreen() {
  return {
    autoRenew: false, hostedCheckout: true, cardStoredByUs: false,
    entitlementRule: 'Entitlement starts only on provider confirmation by signed webhook. A success screen alone grants nothing.',
    text: 'One payment buys one pass. No auto-renew. We never store your card.',
    prices: TIER_IDS.map((id) => ({ plan: TIERS[id].displayName,
      durations: TIERS[id].prices.map((p) => ({ days: p.days, priceNaira: p.naira })) })),
  };
}

export function historyScreen(account) {
  const byKind = { query: 0, conversion: 0, import: 0 };
  const rows = [...account.history]
    .sort((a, b) => Date.parse(b.at) - Date.parse(a.at))
    .map((h) => {
      byKind[h.kind] += 1;
      return { id: h.id ?? null, kind: h.kind, at: h.at, summary: h.summary ?? null, atWAT: formatWAT(Date.parse(h.at)) };
    });
  return { rows, counts: byKind, empty: rows.length === 0,
    note: rows.length ? null : 'No history yet. Nothing is invented to fill this page.' };
}

// One entry point the screens consume. Invalid bundle or snapshot fails
// closed with a reason; no partial screen model is produced.
export function buildUserDashboard({ bundle, account, nowMs = Date.now() } = {}) {
  if (!isNum(nowMs)) return fail('now_invalid');
  const check = validateAccountSnapshot(account);
  if (!check.ok) return check;
  const bundleCheck = validateBundleForDashboard(bundle);
  if (!bundleCheck.ok) return bundleCheck;
  const r = responsibleScreen(account, nowMs);
  const blocked = r.selfExcluded ? 'self_excluded' : r.paused ? 'paused' : null;
  try {
  return {
    ok: true, tierId: account.tierId, validForDate: bundle.validForDate,
    generatedAtWAT: formatWAT(Date.parse(bundle.generatedAt)),
    scorecard: { settled: bundle.scorecard.settled, hits: bundle.scorecard.hits,
      hitRate: bundle.scorecard.settled ? Math.round((bundle.scorecard.hits / bundle.scorecard.settled) * 10000) / 100 : null,
      note: bundle.scorecard.settled ? null : 'No settled picks yet. No hit rate is shown until real results exist.' },
    accessBlock: blocked,
    screens: {
      reports: blocked ? [] : reportsScreen(bundle, account.tierId),
      slipCodes: blocked ? [] : slipCodesScreen(bundle, account.tierId),
      feelingLucky: blocked ? { ...feelingLuckyScreen(bundle, account, nowMs), state: blocked } : feelingLuckyScreen(bundle, account, nowMs),
      history: historyScreen(account),
      profile: profileScreen(account, nowMs),
      meters: metersScreen(account, nowMs),
      subscription: subscriptionScreen(account, nowMs),
      settings: settingsScreen(account),
      thinkingDepth: thinkingDepthScreen(account),
      responsible: r,
      exportDelete: exportDeleteScreen(account),
      accountMenu: accountMenuScreen(account, nowMs),
      help: helpScreen(account),
      pendingPayment: pendingPaymentScreen(account, nowMs),
      howBillingWorks: howBillingWorksScreen(),
    },
  };
  } catch {
    return fail('dashboard_build_failed');
  }
}
