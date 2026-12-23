// Trinity dashboard switch and Token Pass allowance monitoring.
//
// Trinity names are internal first. They appear in this dashboard module,
// which only the owner and assigned admins can open. Public subscriber
// copy explains the three operators in plain product language and does
// not use these names. Nothing here buys anything, captures a key, or
// calls a model. Usage arrives through an injected ledger, which is the
// mocked transport seam until the purchase decision returns to the owner
// at wiring time. Gemini stays the subscriber chat route for testing
// until launch, so Gemini is the default route in this module.

export const TRINITY_SECTION = 'trinity';
export const CHAT_ROUTE_PERMISSION = 'trinity.chat-route.write';
export const ALLOWANCE_READ_PERMISSION = 'trinity.allowance.read';
export const TOKEN_PASS_TIER_PERMISSION = 'trinity.token-pass-tier.write';
export const MODEL_PIN_PERMISSION = 'trinity.model-pin.write';

export const TRINITY_OPERATORS = Object.freeze([
  Object.freeze({
    id: 'oracle', internalName: 'Oracle the Father',
    plainName: 'the original analysis engine',
    role: 'Teacher and challenger. It works exactly as imported and is never edited by this dashboard.',
  }),
  Object.freeze({
    id: 'goat', internalName: 'GOAT the Son',
    plainName: 'the improved analysis engine',
    role: 'The improved engine. It must prove improvement on settled evidence.',
  }),
  Object.freeze({
    id: 'arbiter', internalName: 'Arbiter the Holy Ghost',
    plainName: 'the verifying judge',
    role: 'It fact-checks both engines and chooses one of their picks. It never invents a third pick.',
  }),
]);

export const CHAT_ROUTES = Object.freeze([
  Object.freeze({
    id: 'gemini', label: 'Gemini',
    plainDescription: 'Subscriber chat stays on Gemini. This is the testing route until launch and it spends no Token Pass allowance.',
    spendsTokenPass: false,
  }),
  Object.freeze({
    id: 'token-pass', label: 'Token Pass',
    plainDescription: 'Subscriber chat spends the shared Token Pass allowance inside its capped share. The board reserve is never borrowed.',
    spendsTokenPass: true,
  }),
  Object.freeze({
    id: 'hybrid', label: 'Hybrid',
    plainDescription: 'Ordinary subscriber questions stay on Gemini. Hard questions escalate to Token Pass inside its capped share. The board reserve is never borrowed.',
    spendsTokenPass: true,
  }),
]);

// Both purchase tiers stay selectable owner options until the purchase
// returns to the owner at wiring time. Selecting a tier buys nothing and
// captures no key. The five dollar tier caps each five hour window at
// twenty percent of the monthly allowance. The twenty dollar Plus tier
// has no five hour window cap. Both are one shared monthly allowance
// across featured models, unused allowance expires, there is no
// documented early renewal or top-up, and a scoped key stops with no
// overage when the allowance is used up.
const SHARED_TIER_RULES = 'One shared monthly allowance across featured models. '
  + 'Unused allowance expires. There is no documented early renewal or top-up. '
  + 'A scoped key stops with no overage when the allowance is used up, '
  + 'so calls fall back instead of spending paid credits.';
export const TOKEN_PASS_TIERS = Object.freeze([
  Object.freeze({
    id: 'five-dollar', label: 'Token Pass, five dollars a month',
    monthlyPriceUsd: 5, listPriceUsageCapUsd: 100,
    windowHours: 5, windowCapPercent: 20,
    sharedMonthlyAllowance: true, unusedAllowanceExpires: true,
    earlyRenewalOrTopUpDocumented: false, scopedKeyStopsWithNoOverage: true,
    plainDescription: 'Five dollars a month for up to one hundred dollars of list price usage. '
      + 'Each five hour window may use at most twenty percent of the monthly allowance. '
      + SHARED_TIER_RULES,
  }),
  Object.freeze({
    id: 'twenty-dollar-plus', label: 'Token Pass Plus, twenty dollars a month',
    monthlyPriceUsd: 20, listPriceUsageCapUsd: 200,
    windowHours: null, windowCapPercent: null,
    sharedMonthlyAllowance: true, unusedAllowanceExpires: true,
    earlyRenewalOrTopUpDocumented: false, scopedKeyStopsWithNoOverage: true,
    plainDescription: 'Twenty dollars a month for up to two hundred dollars of list price usage. '
      + 'There is no five hour window cap on this tier. ' + SHARED_TIER_RULES,
  }),
]);
const TIER_IDS = TOKEN_PASS_TIERS.map((tier) => tier.id);
export const DEFAULT_TOKEN_PASS_TIER = 'twenty-dollar-plus';
// Budget shares match the router configuration. The board share is the
// reserve, subscriber chat owns its own share, and coding is last.
export const BUDGET_SHARES = Object.freeze({
  board: 0.5, failure: 0.2, subscriber_chat: 0.2, report: 0.05, coding: 0.05,
});

const ROUTE_IDS = CHAT_ROUTES.map((route) => route.id);

// Slack is the only push channel. Sound follows the section a user is
// permitted for, so only users permitted for this section receive sound
// for these alerts, and the owner always receives sound.
export const ALERT_THRESHOLDS_PERCENT = Object.freeze([50, 75, 90, 100]);

const round2 = (value) => Math.round(value * 100) / 100;
const round1 = (value) => Math.round(value * 10) / 10;

function cleanText(value, fallback) {
  const text = typeof value === 'string' ? value.trim().slice(0, 120) : '';
  return text || fallback;
}

function validUsageEvent(event) {
  return event && typeof event === 'object' && !Array.isArray(event)
    && Number.isFinite(event.units) && event.units >= 0
    && !Number.isNaN(new Date(event.at).getTime());
}

function normaliseUsageEvent(event) {
  return {
    at: new Date(event.at).toISOString(),
    job: cleanText(event.job, 'unlabelled job'),
    model: cleanText(event.model, 'unlabelled model'),
    operator: cleanText(event.operator, 'unlabelled operator'),
    section: cleanText(event.section, 'unlabelled section'),
    units: event.units,
    fallback: event.fallback === true,
    verifiedJudgements: Number.isFinite(event.verifiedJudgements)
      && event.verifiedJudgements > 0 ? event.verifiedJudgements : 0,
    judgementUnits: Number.isFinite(event.judgementUnits)
      && event.judgementUnits >= 0 ? event.judgementUnits : 0,
  };
}

function burnBy(events, key) {
  const totals = new Map();
  for (const event of events) {
    totals.set(event[key], (totals.get(event[key]) ?? 0) + event.units);
  }
  return [...totals.entries()]
    .map(([name, units]) => ({ name, units: round2(units) }))
    .sort((a, b) => b.units - a.units || a.name.localeCompare(b.name));
}

// The owner is unfettered. An admin may act only where the owner
// assigned the named permission in the assignment store. Admin
// alone never stands in for the owner, and every other role is
// refused even if a permission string is present.
export function canUseTrinity(actor, permission) {
  if (!actor || typeof actor !== 'object') return false;
  if (actor.role === 'owner') return true;
  if (actor.role !== 'admin') return false;
  return Array.isArray(actor.permissions) && actor.permissions.includes(permission);
}

export function createTrinityDashboard({
  now = () => new Date(),
  audit = null,
  initialRoute = 'gemini',
  initialTier = DEFAULT_TOKEN_PASS_TIER,
  allowance = {},
  usage = [],
  sectionMembers = [],
  persistRoute = null,
  persistTier = null,
  modelVersions = [],
} = {}) {
  if (!ROUTE_IDS.includes(initialRoute)) {
    throw new Error(`unknown subscriber chat route: ${initialRoute}`);
  }
  if (!TIER_IDS.includes(initialTier)) {
    throw new Error(`unknown Token Pass tier: ${initialTier}`);
  }
  const totalUnits = Number.isFinite(allowance.totalUnits) && allowance.totalUnits > 0
    ? allowance.totalUnits : null;
  const boardReserveUnits = Number.isFinite(allowance.boardReserveUnits)
    && allowance.boardReserveUnits >= 0 ? allowance.boardReserveUnits : 0;
  if (totalUnits !== null && boardReserveUnits > totalUnits) {
    throw new Error('board reserve cannot exceed the whole allowance');
  }
  const periodStart = allowance.periodStart
    && !Number.isNaN(new Date(allowance.periodStart).getTime())
    ? new Date(allowance.periodStart) : null;
  const periodEnd = allowance.periodEnd
    && !Number.isNaN(new Date(allowance.periodEnd).getTime())
    ? new Date(allowance.periodEnd) : null;

  let chatRoute = initialRoute;
  let tokenPassTier = initialTier;
  const budgetShares = { ...BUDGET_SHARES, ...(allowance.budgetShares ?? {}) };
  const perSubscriberQuotaUnits = Number.isFinite(allowance.perSubscriberQuotaUnits)
    && allowance.perSubscriberQuotaUnits >= 0
    ? allowance.perSubscriberQuotaUnits : null;
  // Latest model rule. Each row names the exact resolved model and
  // version for one route, as recorded on the last call for that
  // route. The owner may pin one route briefly for incident control.
  const modelVersionRows = (Array.isArray(modelVersions) ? modelVersions : [])
    .filter((row) => row && typeof row.route === 'string')
    .map((row) => ({
      route: cleanText(row.route, 'unlabelled route'),
      resolvedModel: cleanText(row.resolvedModel ?? row.resolved_model, 'not called yet'),
      resolvedVersion: cleanText(row.resolvedVersion ?? row.resolved_version, 'unknown'),
      source: cleanText(row.source, 'latest'),
    }));
  const modelPins = new Map();
  function modelVersionsView() {
    const at = now();
    return modelVersionRows.map((row) => {
      const pin = modelPins.get(row.route) ?? null;
      const active = pin !== null && at < pin.expiresAt;
      return {
        ...row,
        effectiveSource: active ? 'pin' : 'latest',
        pin: pin === null ? null : {
          model: pin.model,
          expiresAt: pin.expiresAt.toISOString(),
          active,
          note: active
            ? 'Pinned by the owner for incident control.'
            : 'The pin expired, so the latest default returned by itself.',
        },
      };
    });
  }
  function pinModel(actor, { route, model, expiresAt, reason } = {}) {
    const writtenReason = typeof reason === 'string' ? reason.trim() : '';
    if (!writtenReason) return { ok: false, error: 'reason_required' };
    if (!modelVersionRows.some((row) => row.route === route)) {
      return { ok: false, error: 'unknown_model_route' };
    }
    const expiry = new Date(expiresAt);
    if (Number.isNaN(expiry.getTime()) || expiry <= now()) {
      return { ok: false, error: 'pin_expiry_must_be_future' };
    }
    if (!actor || actor.role !== 'owner') {
      const entry = audit ? audit({
        actor, action: 'trinity.model_pin_refused', target: route,
        reason: writtenReason,
        detail: { model, why: 'owner_only' },
      }) : null;
      return { ok: false, error: 'owner_only', auditId: entry?.id ?? null };
    }
    const entry = audit ? audit({
      actor, action: 'trinity.model_pin_set', target: route,
      reason: writtenReason,
      detail: { model, expiresAt: expiry.toISOString() },
    }) : null;
    modelPins.set(route, { model: cleanText(model, 'unknown'), expiresAt: expiry });
    return {
      ok: true, route, model, expiresAt: expiry.toISOString(),
      auditId: entry?.id ?? null,
    };
  }
  const events = [];
  const invalidUsageEvents = [];
  for (const event of Array.isArray(usage) ? usage : []) {
    if (validUsageEvent(event)) events.push(normaliseUsageEvent(event));
    else invalidUsageEvents.push({ why: 'units of zero or more and a readable time are required' });
  }
  const firedThresholds = new Set();

  const usedUnits = () => events.reduce((sum, event) => sum + event.units, 0);
  const chatUsedUnits = () => events
    .filter((event) => event.job === 'subscriber-chat')
    .reduce((sum, event) => sum + event.units, 0);

  // The board reserve is the part of the allowance held back for board
  // work. Subscriber chat may spend only outside that reserve, under
  // every route, so chat headroom stops at the reserve line even while
  // allowance units remain inside the reserve.
  const chatHeadroomUnits = () => (totalUnits === null
    ? null
    : Math.max(0, round2(totalUnits - boardReserveUnits - usedUnits())));

  const selectedTier = () => TOKEN_PASS_TIERS.find((tier) => tier.id === tokenPassTier);

  // The window view applies the selected tier rule to the usage ledger.
  // On the five dollar tier the window holds twenty percent of the
  // monthly allowance, the board reserve inside the window is the board
  // share of that window, and chat owns only its own window share. On
  // the Plus tier there is no window cap, so the window fields are null
  // rather than invented numbers.
  function windowView() {
    const tier = selectedTier();
    if (tier.windowHours === null || totalUnits === null) {
      return {
        hours: tier.windowHours, capPercent: tier.windowCapPercent,
        capUnits: null, usedUnits: null, remainingUnits: null,
        boardReserveUnits: null, chatShareCapUnits: null,
        chatUsedUnits: null, chatHeadroomUnits: null,
        budgetShareCapUnits: null,
      };
    }
    const capUnits = round2((tier.windowCapPercent / 100) * totalUnits);
    const start = now().getTime() - tier.windowHours * 3600000;
    const inWindow = events.filter((event) => {
      const at = new Date(event.at).getTime();
      return at > start && at <= now().getTime();
    });
    const used = round2(inWindow.reduce((sum, event) => sum + event.units, 0));
    const chatUsed = round2(inWindow
      .filter((event) => event.job === 'subscriber-chat')
      .reduce((sum, event) => sum + event.units, 0));
    const chatShareCapUnits = round2(budgetShares.subscriber_chat * capUnits);
    return {
      hours: tier.windowHours, capPercent: tier.windowCapPercent,
      capUnits, usedUnits: used,
      remainingUnits: round2(Math.max(0, capUnits - used)),
      boardReserveUnits: round2(budgetShares.board * capUnits),
      chatShareCapUnits, chatUsedUnits: chatUsed,
      chatHeadroomUnits: round2(Math.max(0,
        Math.min(chatShareCapUnits - chatUsed, capUnits - used))),
      budgetShareCapUnits: Object.fromEntries(Object.entries(budgetShares)
        .map(([name, share]) => [name, round2(share * capUnits)])),
    };
  }

  function allowanceView() {
    const used = round2(usedUnits());
    const percentUsed = totalUnits === null ? null : round1((used / totalUnits) * 100);
    const remaining = totalUnits === null ? null : round2(totalUnits - used);
    const fallbackCount = events.filter((event) => event.fallback).length;
    const verifiedJudgements = events
      .reduce((sum, event) => sum + event.verifiedJudgements, 0);
    const judgementUnits = events.reduce((sum, event) => sum + event.judgementUnits, 0);
    const costPerVerifiedJudgement = verifiedJudgements > 0
      ? round2(judgementUnits / verifiedJudgements) : null;

    // Projected exhaustion spreads the burn so far across the elapsed
    // part of the period, then walks the remaining allowance forward at
    // that daily rate. No burn yet means no honest projection, so the
    // date stays unknown instead of being invented.
    let projectedExhaustionAt = null;
    let burnUnitsPerDay = null;
    if (totalUnits !== null && periodStart && used > 0) {
      const elapsedDays = Math.max(
        (now().getTime() - periodStart.getTime()) / 86400000, 0);
      if (elapsedDays > 0) {
        burnUnitsPerDay = round2(used / elapsedDays);
        if (remaining <= 0) {
          projectedExhaustionAt = now().toISOString();
        } else if (burnUnitsPerDay > 0) {
          const daysLeft = remaining / (used / elapsedDays);
          projectedExhaustionAt = new Date(
            now().getTime() + daysLeft * 86400000).toISOString();
        }
      }
    }

    return {
      transport: 'mocked',
      note: 'Allowance figures come from the injected usage ledger behind mocked transport. Nothing is bought and no key is captured until the owner decides at wiring time. Selecting a tier is an owner option only and buys nothing.',
      tier: selectedTier(),
      tiers: TOKEN_PASS_TIERS,
      window: windowView(),
      budgetShares,
      perSubscriberQuotaUnits,
      perSubscriberWindowQuotaUnits: perSubscriberQuotaUnits === null
        || selectedTier().windowCapPercent === null ? null
        : round2(perSubscriberQuotaUnits * selectedTier().windowCapPercent / 100),
      totalUnits,
      usedUnits: used,
      remainingUnits: remaining,
      percentUsed,
      boardReserveUnits,
      boardReserveProtected: true,
      chatUsedUnits: round2(chatUsedUnits()),
      chatHeadroomUnits: chatHeadroomUnits(),
      periodStart: periodStart ? periodStart.toISOString() : null,
      periodEnd: periodEnd ? periodEnd.toISOString() : null,
      burnUnitsPerDay,
      projectedExhaustionAt,
      burnByJob: burnBy(events, 'job'),
      burnByModel: burnBy(events, 'model'),
      burnByOperator: burnBy(events, 'operator'),
      burnBySection: burnBy(events, 'section'),
      fallbackCount,
      verifiedJudgements,
      costPerVerifiedJudgementUnits: costPerVerifiedJudgement,
      usageEventCount: events.length,
      invalidUsageEventCount: invalidUsageEvents.length,
      alertThresholdsPercent: [...ALERT_THRESHOLDS_PERCENT],
      alertChannel: 'slack',
    };
  }

  function soundRecipients() {
    const recipients = new Set();
    const members = typeof sectionMembers === 'function'
      ? sectionMembers() : sectionMembers;
    for (const member of Array.isArray(members) ? members : []) {
      if (!member || typeof member.id !== 'string' || !member.id) continue;
      if (member.role === 'owner') recipients.add(member.id);
      else if (Array.isArray(member.sections) && member.sections.includes(TRINITY_SECTION)) {
        recipients.add(member.id);
      }
    }
    return [...recipients].sort();
  }

  // Crossing a named threshold raises one Slack alert. Slack is the only
  // push channel, so no other channel is ever named on the alert. Sound
  // goes only to the users permitted for this section.
  function collectAlerts() {
    const view = allowanceView();
    if (view.percentUsed === null) return [];
    const alerts = [];
    for (const threshold of ALERT_THRESHOLDS_PERCENT) {
      if (view.percentUsed >= threshold && !firedThresholds.has(threshold)) {
        firedThresholds.add(threshold);
        alerts.push({
          kind: 'token_pass_allowance_threshold',
          section: TRINITY_SECTION,
          channel: 'slack',
          thresholdPercent: threshold,
          percentUsed: view.percentUsed,
          projectedExhaustionAt: view.projectedExhaustionAt,
          soundRecipients: soundRecipients(),
          message: `Token Pass allowance has reached ${view.percentUsed} percent used, crossing the ${threshold} percent alert line. The board reserve stays protected and subscriber chat cannot borrow from it.`,
        });
      }
    }
    return alerts;
  }

  function view(actor) {
    if (!canUseTrinity(actor, ALLOWANCE_READ_PERMISSION)) {
      return { ok: false, error: 'forbidden', need: ALLOWANCE_READ_PERMISSION };
    }
    return {
      ok: true,
      section: TRINITY_SECTION,
      operators: TRINITY_OPERATORS,
      chatRoute,
      chatRoutes: CHAT_ROUTES,
      tokenPassTier,
      tokenPassTiers: TOKEN_PASS_TIERS,
      allowance: allowanceView(),
      modelVersions: modelVersionsView(),
      alerts: collectAlerts(),
      permissions: {
        ownerUnfettered: true,
        adminAssignable: [ALLOWANCE_READ_PERMISSION, CHAT_ROUTE_PERMISSION, TOKEN_PASS_TIER_PERMISSION],
        ownerOnly: [MODEL_PIN_PERMISSION],
      },
    };
  }

  // Every change writes an audit entry before the new route is reported.
  // If the audit write fails, the old route stays in place, so no change
  // ever runs unaudited. A refused attempt is audited too, where an
  // audit writer is present, so the trail shows who tried.
  function setChatRoute(actor, route, reason) {
    if (!ROUTE_IDS.includes(route)) {
      return { ok: false, error: 'unknown_chat_route', routes: [...ROUTE_IDS] };
    }
    const writtenReason = typeof reason === 'string' ? reason.trim() : '';
    if (!writtenReason) return { ok: false, error: 'reason_required' };
    if (!canUseTrinity(actor, CHAT_ROUTE_PERMISSION)) {
      const entry = audit ? audit({
        actor, action: 'trinity.chat_route_change_refused',
        target: 'subscriber-chat-route', reason: writtenReason,
        detail: { from: chatRoute, to: route, why: 'permission_absent' },
      }) : null;
      return {
        ok: false, error: 'forbidden', need: CHAT_ROUTE_PERMISSION,
        auditId: entry?.id ?? null,
      };
    }
    const before = chatRoute;
    // Durable storage is written before the audit entry and before the
    // route changes in memory, matching the existing controls pattern.
    // A failed write changes nothing and reports the failure plainly.
    if (persistRoute) {
      try { persistRoute(route); } catch {
        return { ok: false, error: 'route_store_unavailable' };
      }
    }
    let entry = null;
    try {
      entry = audit ? audit({
        actor, action: 'trinity.chat_route_change',
        target: 'subscriber-chat-route', reason: writtenReason,
        detail: { from: before, to: route, boardReserveProtected: true },
      }) : null;
    } catch (error) {
      if (persistRoute) { try { persistRoute(before); } catch { /* original error wins */ } }
      throw error;
    }
    chatRoute = route;
    return {
      ok: true, before, chatRoute, auditId: entry?.id ?? null,
      boardReserveProtected: true,
    };
  }

  // Selecting a tier records the owner option for wiring time. It buys
  // nothing, captures no key, and the live transport still refuses
  // plainly until the owner approves purchase and key capture then.
  // The audit and persistence pattern matches the chat route switch.
  function setTokenPassTier(actor, tier, reason) {
    if (!TIER_IDS.includes(tier)) {
      return { ok: false, error: 'unknown_token_pass_tier', tiers: [...TIER_IDS] };
    }
    const writtenReason = typeof reason === 'string' ? reason.trim() : '';
    if (!writtenReason) return { ok: false, error: 'reason_required' };
    if (!canUseTrinity(actor, TOKEN_PASS_TIER_PERMISSION)) {
      const entry = audit ? audit({
        actor, action: 'trinity.token_pass_tier_change_refused',
        target: 'token-pass-tier', reason: writtenReason,
        detail: { from: tokenPassTier, to: tier, why: 'permission_absent' },
      }) : null;
      return {
        ok: false, error: 'forbidden', need: TOKEN_PASS_TIER_PERMISSION,
        auditId: entry?.id ?? null,
      };
    }
    const before = tokenPassTier;
    if (persistTier) {
      try { persistTier(tier); } catch {
        return { ok: false, error: 'tier_store_unavailable' };
      }
    }
    let entry = null;
    try {
      entry = audit ? audit({
        actor, action: 'trinity.token_pass_tier_change',
        target: 'token-pass-tier', reason: writtenReason,
        detail: { from: before, to: tier, buysNothing: true },
      }) : null;
    } catch (error) {
      if (persistTier) { try { persistTier(before); } catch { /* original error wins */ } }
      throw error;
    }
    tokenPassTier = tier;
    return {
      ok: true, before, tokenPassTier, auditId: entry?.id ?? null,
      buysNothing: true,
    };
  }

  function recordUsage(event) {
    if (!validUsageEvent(event)) {
      invalidUsageEvents.push({ why: 'units of zero or more and a readable time are required' });
      return { ok: false, error: 'invalid_usage_event' };
    }
    const normalised = normaliseUsageEvent(event);
    events.push(normalised);
    return { ok: true, event: normalised, alerts: collectAlerts() };
  }

  // The chat spend check is the reserve guard the router calls before a
  // subscriber chat answer spends Token Pass allowance. The Gemini route
  // spends no Token Pass allowance. The hybrid route spends only on hard
  // questions. The Token Pass route spends on every question. Under
  // every route the answer is refused once spending would enter the
  // board reserve, even while units remain inside that reserve.
  function checkChatSpend({ units = 0, hardQuestion = false } = {}) {
    const route = CHAT_ROUTES.find((candidate) => candidate.id === chatRoute);
    const spends = route.id === 'token-pass'
      || (route.id === 'hybrid' && hardQuestion === true);
    if (!spends) {
      return {
        ok: true, route: chatRoute, spendsTokenPass: false,
        boardReserveProtected: true, chatHeadroomUnits: chatHeadroomUnits(),
      };
    }
    const wanted = Number.isFinite(units) && units >= 0 ? units : null;
    if (wanted === null) return { ok: false, error: 'units_must_be_zero_or_more' };
    const window = windowView();
    if (window.capUnits !== null && wanted > window.chatHeadroomUnits) {
      return {
        ok: false, route: chatRoute, spendsTokenPass: true,
        error: 'window_cap',
        hint: 'The selected five dollar tier caps each five hour window at twenty percent of the monthly allowance, and subscriber chat owns only its window share. The chat answer must fall back or wait for the next window.',
        windowChatHeadroomUnits: window.chatHeadroomUnits,
        windowCapUnits: window.capUnits,
        tokenPassTier,
        boardReserveProtected: true,
      };
    }
    const headroom = chatHeadroomUnits();
    if (headroom === null) {
      return {
        ok: false, route: chatRoute, spendsTokenPass: true,
        error: 'allowance_unknown',
        hint: 'The Token Pass allowance total is not configured, so chat spending fails closed instead of guessing.',
        boardReserveProtected: true,
      };
    }
    if (wanted > headroom) {
      return {
        ok: false, route: chatRoute, spendsTokenPass: true,
        error: 'board_reserve_protected',
        hint: 'Subscriber chat cannot borrow from the board allowance reserve. The chat answer must fall back or wait.',
        chatHeadroomUnits: headroom, boardReserveUnits,
        boardReserveProtected: true,
      };
    }
    return {
      ok: true, route: chatRoute, spendsTokenPass: true,
      chatHeadroomUnits: round2(headroom - wanted),
      windowChatHeadroomUnits: window.capUnits === null ? null
        : round2(window.chatHeadroomUnits - wanted),
      tokenPassTier,
      boardReserveProtected: true,
    };
  }

  return {
    view,
    pinModel,
    modelVersionsView,
    setChatRoute,
    setTokenPassTier,
    tokenPassTier: () => tokenPassTier,
    recordUsage,
    checkChatSpend,
    allowanceView,
    chatRoute: () => chatRoute,
  };
}
