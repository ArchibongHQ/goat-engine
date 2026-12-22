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

// The owner is unfettered. An admin may act only where the owner has
// assigned the named permission. Every other role is refused, even if a
// permission string is present, because assignment is an admin grant.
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
  allowance = {},
  usage = [],
  sectionMembers = [],
  persistRoute = null,
} = {}) {
  if (!ROUTE_IDS.includes(initialRoute)) {
    throw new Error(`unknown subscriber chat route: ${initialRoute}`);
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
      note: 'Allowance figures come from the injected usage ledger behind mocked transport. Nothing is bought and no key is captured until the owner decides at wiring time.',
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
    for (const member of Array.isArray(sectionMembers) ? sectionMembers : []) {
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
      allowance: allowanceView(),
      alerts: collectAlerts(),
      permissions: {
        ownerUnfettered: true,
        adminAssignable: [ALLOWANCE_READ_PERMISSION, CHAT_ROUTE_PERMISSION],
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
      boardReserveProtected: true,
    };
  }

  return {
    view,
    setChatRoute,
    recordUsage,
    checkChatSpend,
    allowanceView,
    chatRoute: () => chatRoute,
  };
}
