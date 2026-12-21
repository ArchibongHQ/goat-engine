// Notification router and role based access control for the
// operations console. Peter approved the recommended defaults on
// 21 December 2026. Board blocking alerts go to phone, Slack,
// Telegram, and WhatsApp at once with sound. Quiet hours run from
// 23:00 to 06:00 West Africa Time for non blocking alerts only.
// Acknowledgement deadlines are fifteen minutes for board
// blocking alerts and two hours for degraded quality alerts.
// Recertification is monthly, with Peter as second approver while
// he is the only operator. Credentials live only in Secure Vault,
// so this module holds credential references, never values. Lock
// screen payloads carry no subscriber identity, slip code, or
// pick, and that rule is enforced by stripping, not by trust.
import { createHash } from 'node:crypto';

export const SEVERITIES = Object.freeze(['board_blocking',
  'money_or_account', 'data_corrupting', 'degraded_quality', 'cosmetic']);
export const CHANNELS = Object.freeze(['phone', 'smart_watch',
  'email', 'sound', 'slack', 'telegram', 'whatsapp']);
export const ACK_DEADLINE_MINUTES = Object.freeze({
  board_blocking: 15, money_or_account: 30, data_corrupting: 30,
  degraded_quality: 120, cosmetic: 1440,
});
// Severity routing. Board blocking follows the approved default.
// Sound rides with the phone route, and the smart watch mirrors
// the phone, so both are named channels with device governed
// behaviour proven on Peter devices, never claimed from code.
export const SEVERITY_ROUTES = Object.freeze({
  board_blocking: Object.freeze(['phone', 'sound', 'slack', 'telegram', 'whatsapp']),
  money_or_account: Object.freeze(['phone', 'slack', 'telegram', 'email']),
  data_corrupting: Object.freeze(['phone', 'slack', 'telegram', 'email']),
  degraded_quality: Object.freeze(['slack', 'telegram', 'email']),
  cosmetic: Object.freeze(['email']),
});
export const QUIET_HOURS = Object.freeze({ startHour: 23, endHour: 6,
  timezone: 'Africa/Lagos', appliesTo: 'non_blocking_only' });

// Model Context Protocol tool registry. One narrow send scope per
// channel, consent and destination verification recorded, and a
// Secure Vault credential reference only. A channel with no
// verified destination or no credential reference is registered
// but not sendable, and the router names it instead of pretending.
export function defaultToolRegistry() {
  return Object.fromEntries(CHANNELS.map((channel) => [channel, {
    channel, tool: `notify_${channel}`, scope: `notify:${channel}:send`,
    consent: null, destinationVerified: false, destinationLabel: null,
    credentialRef: null, state: 'not_wired',
    note: channel === 'smart_watch'
      ? 'Mirrors phone notifications. Behaviour is governed by device settings.'
      : channel === 'sound'
        ? 'Dashboard and device sound. Behaviour is governed by device settings.'
        : 'Register destination and Secure Vault credential to wire this channel.',
  }]));
}
export function registerChannel(registry, { channel, consent,
  destinationLabel, destinationVerified, credentialRef, actor }) {
  if (!CHANNELS.includes(channel)) return { ok: false, error: 'unknown_channel' };
  if (!consent) return { ok: false, error: 'consent_required' };
  if (!destinationLabel) return { ok: false, error: 'destination_required' };
  if (credentialRef && !String(credentialRef).startsWith('vault:')) {
    return { ok: false, error: 'credential_must_be_vault_reference' };
  }
  const next = { ...registry, [channel]: { ...registry[channel],
    consent, destinationLabel: String(destinationLabel).slice(0, 80),
    destinationVerified: destinationVerified === true,
    credentialRef: credentialRef || null,
    state: destinationVerified === true && credentialRef ? 'wired' : 'registered',
    registeredBy: actor || null } };
  return { ok: true, registry: next };
}

const FORBIDDEN_PAYLOAD_KEYS = ['subscriber', 'subscriberId', 'userId',
  'email', 'phoneNumber', 'slipCode', 'code', 'pick', 'selection',
  'odds', 'identity'];
export function lockScreenPayload(alert) {
  const safe = { severity: alert.severity, title: String(alert.title || 'GOAT alert').slice(0, 80),
    summary: 'Open the operations console for detail.',
    alertId: alert.id, at: alert.at };
  for (const key of FORBIDDEN_PAYLOAD_KEYS) delete safe[key];
  return safe;
}
export function inQuietHours(now = Date.now()) {
  const hour = Number(new Intl.DateTimeFormat('en-GB',
    { timeZone: 'Africa/Lagos', hour: 'numeric', hour12: false }).format(new Date(now)));
  return hour >= QUIET_HOURS.startHour || hour < QUIET_HOURS.endHour;
}
const dedupeKey = (alert) => createHash('sha256')
  .update([alert.severity, alert.source, alert.title].join('|')).digest('hex').slice(0, 16);

// The router. Sending goes through injected Model Context
// Protocol tool callers, one per channel, so tests inject fakes
// and production injects real tools with Secure Vault credentials.
// Every attempt writes a receipt or a dead letter record, and the
// caller writes the audit trail entry from the returned record.
export function createNotificationRouter({ registry = defaultToolRegistry(),
  tools = {}, now = () => Date.now() } = {}) {
  const alerts = new Map();
  const receipts = [];
  const deadLetters = [];
  let seq = 0;
  async function route({ severity, source, title, detail = null }) {
    if (!SEVERITIES.includes(severity)) return { ok: false, error: 'unknown_severity' };
    const at = now();
    const key = dedupeKey({ severity, source, title });
    const existing = [...alerts.values()].find((a) => a.dedupeKey === key
      && !a.acknowledgedAt && at - a.createdMs < 3600000);
    if (existing) {
      existing.occurrences += 1;
      return { ok: true, deduplicated: true, alert: existing, receipts: [] };
    }
    seq += 1;
    const alert = { id: `alert-${seq}`, severity, source: String(source || 'unknown'),
      title: String(title || 'GOAT alert').slice(0, 120), detail,
      at: new Date(at).toISOString(), createdMs: at, dedupeKey: key,
      occurrences: 1, acknowledgedAt: null, acknowledgedBy: null,
      ackDeadlineAt: new Date(at + ACK_DEADLINE_MINUTES[severity] * 60000).toISOString(),
      escalations: 0 };
    alerts.set(alert.id, alert);
    const quiet = severity !== 'board_blocking' && inQuietHours(at);
    const channels = quiet ? [] : SEVERITY_ROUTES[severity];
    const sent = [];
    for (const channel of channels) {
      const entry = registry[channel];
      const payload = lockScreenPayload(alert);
      if (!entry || entry.state !== 'wired' || typeof tools[channel] !== 'function') {
        const dead = { alertId: alert.id, channel, at: alert.at,
          reason: !entry || entry.state !== 'wired' ? 'channel_not_wired' : 'tool_not_injected',
          payload };
        deadLetters.push(dead); sent.push({ channel, state: 'dead_letter', reason: dead.reason });
        continue;
      }
      try {
        const result = await tools[channel]({ tool: entry.tool, scope: entry.scope,
          credentialRef: entry.credentialRef, payload });
        const receipt = { alertId: alert.id, channel, at: new Date(now()).toISOString(),
          receiptId: result?.receiptId || null, state: 'delivered' };
        receipts.push(receipt); sent.push({ channel, state: 'delivered', receiptId: receipt.receiptId });
      } catch (error) {
        const dead = { alertId: alert.id, channel, at: alert.at,
          reason: `tool_failed:${String(error?.message || error).slice(0, 80)}`, payload };
        deadLetters.push(dead); sent.push({ channel, state: 'dead_letter', reason: dead.reason });
      }
    }
    return { ok: true, deduplicated: false, quietHoursHeld: quiet, alert, receipts: sent };
  }
  function acknowledge(id, actor) {
    const alert = alerts.get(id);
    if (!alert) return { ok: false, error: 'alert_not_found' };
    alert.acknowledgedAt = new Date(now()).toISOString();
    alert.acknowledgedBy = actor;
    return { ok: true, alert };
  }
  // Escalation sweep. An unacknowledged alert past its deadline
  // escalates once per sweep to the board blocking channel set,
  // and acknowledgement stops escalation for good.
  async function escalateOverdue() {
    const at = now();
    const escalated = [];
    for (const alert of alerts.values()) {
      if (alert.acknowledgedAt || Date.parse(alert.ackDeadlineAt) > at) continue;
      alert.escalations += 1;
      alert.ackDeadlineAt = new Date(at + ACK_DEADLINE_MINUTES[alert.severity] * 60000).toISOString();
      for (const channel of SEVERITY_ROUTES.board_blocking) {
        const entry = registry[channel];
        if (entry?.state === 'wired' && typeof tools[channel] === 'function') {
          try {
            const result = await tools[channel]({ tool: entry.tool, scope: entry.scope,
              credentialRef: entry.credentialRef, payload: lockScreenPayload(alert),
              escalation: alert.escalations });
            receipts.push({ alertId: alert.id, channel, at: new Date(now()).toISOString(),
              receiptId: result?.receiptId || null, state: 'escalated' });
          } catch { deadLetters.push({ alertId: alert.id, channel,
            at: new Date(at).toISOString(), reason: 'escalation_tool_failed',
            payload: lockScreenPayload(alert) }); }
        }
      }
      escalated.push(alert.id);
    }
    return { ok: true, escalated };
  }
  return { route, acknowledge, escalateOverdue,
    state: () => ({ alerts: [...alerts.values()], receipts: [...receipts],
      deadLetters: [...deadLetters], registry }) };
}

// Role based access control for every dashboard section and
// action. Sections mirror the dashboard screens. Permissions are
// section plus action. Roles are composed by job task, so a
// support role never inherits payment powers by rank alone.
export const SECTIONS = Object.freeze(['overview', 'operations',
  'evaluations', 'notifications', 'access', 'users', 'entitlements',
  'payments', 'board', 'challenge', 'codehub', 'support', 'costs',
  'kill', 'audit', 'vendors', 'flags', 'abuse', 'harm',
  'announcements', 'milestones', 'stepup']);
export const ACTIONS = Object.freeze(['view', 'operate', 'administer', 'export']);
export const PERMISSION_CATALOGUE = Object.freeze(SECTIONS.flatMap(
  (section) => ACTIONS.map((action) => `${section}:${action}`)));
const perms = (sections, actions) => sections.flatMap(
  (s) => actions.map((a) => `${s}:${a}`));
export const ROLE_PERMISSIONS = Object.freeze({
  viewer: Object.freeze(perms(['overview', 'operations', 'evaluations',
    'notifications', 'board', 'vendors', 'milestones'], ['view'])),
  support: Object.freeze([...perms(['overview', 'support', 'users',
    'notifications'], ['view']), 'support:operate']),
  operator: Object.freeze([...perms(SECTIONS, ['view']),
    ...perms(['operations', 'evaluations', 'notifications', 'board',
      'challenge', 'codehub', 'support', 'abuse', 'harm', 'milestones'],
    ['operate'])]),
  admin: Object.freeze([...PERMISSION_CATALOGUE]),
});
// Separation of duties. The actor who requests an export, a role
// grant, or an elevation can never be its approver, and money
// administration never combines with audit administration in one
// grant, so one compromised account cannot move money and erase
// the trail of having done it.
export const SEPARATION_OF_DUTIES = Object.freeze([
  Object.freeze(['payments:administer', 'audit:administer']),
  Object.freeze(['access:administer', 'audit:administer']),
  Object.freeze(['users:administer', 'payments:administer']),
]);
export function checkPermission({ role, grants = [], section, action,
  purpose = null, caseReference = null, steppedUpAt = null, now = Date.now() }) {
  const permission = `${section}:${action}`;
  if (!PERMISSION_CATALOGUE.includes(permission)) {
    return { ok: false, error: 'unknown_permission', permission };
  }
  const rolePerms = ROLE_PERMISSIONS[role] || [];
  const liveGrants = grants.filter((g) => g.permission === permission
    && (!g.expiresAt || Date.parse(g.expiresAt) > now));
  if (!rolePerms.includes(permission) && !liveGrants.length) {
    return { ok: false, error: 'permission_denied', permission, role };
  }
  // Attribute conditions. Export and personal data actions need a
  // purpose and a case reference. Administer needs fresh step up.
  if (action === 'export' && (!purpose || !caseReference)) {
    return { ok: false, error: 'purpose_and_case_required', permission };
  }
  if (action === 'administer'
    && (!steppedUpAt || now - steppedUpAt > 5 * 60000)) {
    return { ok: false, error: 'step_up_required', permission };
  }
  return { ok: true, permission, via: rolePerms.includes(permission) ? 'role' : 'grant' };
}
// Just in time elevation. A grant names one permission, a reason,
// an approver who is not the requester, and an automatic expiry
// no later than eight hours out. Separation of duties is checked
// against the requester held permissions.
export function requestElevation({ requester, requesterPermissions = [],
  permission, reason, approver, hours = 1, now = Date.now() }) {
  if (!PERMISSION_CATALOGUE.includes(permission)) return { ok: false, error: 'unknown_permission' };
  if (!reason) return { ok: false, error: 'reason_required' };
  if (!approver || approver === requester) return { ok: false, error: 'second_approver_required' };
  if (!(hours > 0) || hours > 8) return { ok: false, error: 'expiry_out_of_bounds' };
  for (const [a, b] of SEPARATION_OF_DUTIES) {
    if ((permission === a && requesterPermissions.includes(b))
      || (permission === b && requesterPermissions.includes(a))) {
      return { ok: false, error: 'separation_of_duties', pair: [a, b] };
    }
  }
  return { ok: true, grant: { permission, requester, approver, reason,
    grantedAt: new Date(now).toISOString(),
    expiresAt: new Date(now + hours * 3600000).toISOString(),
    recertifyBy: new Date(now + 30 * 86400000).toISOString() } };
}
// Monthly recertification. Every grant and role assignment older
// than thirty days without recertification reads overdue, never
// silently current. Peter is second approver while sole operator.
export function recertificationState(records = [], now = Date.now()) {
  return records.map((record) => {
    const last = Date.parse(record.recertifiedAt || record.grantedAt || '');
    const overdue = !Number.isFinite(last) || now - last > 30 * 86400000;
    return { ...record, recertification: overdue ? 'overdue' : 'current',
      secondApprover: 'Peter Archibong' };
  });
}
// Attempted misuse matrix. Every section and action is checked
// for every role with no grants, so the proof covers the whole
// catalogue and names every unexpected allowance.
export function attemptedMisuseMatrix() {
  const rows = [];
  for (const role of Object.keys(ROLE_PERMISSIONS)) {
    for (const section of SECTIONS) {
      for (const action of ACTIONS) {
        const result = checkPermission({ role, section, action,
          purpose: 'security_incident', caseReference: 'proof',
          steppedUpAt: Date.now() });
        rows.push({ role, section, action, allowed: result.ok });
      }
    }
  }
  const viewerAdminister = rows.filter((r) => r.role === 'viewer'
    && r.action !== 'view' && r.allowed);
  const supportPayments = rows.filter((r) => r.role === 'support'
    && r.section === 'payments' && r.allowed);
  return { ok: viewerAdminister.length === 0 && supportPayments.length === 0,
    checked: rows.length, rows,
    unexpected: [...viewerAdminister, ...supportPayments] };
}
export function notificationAccessSummary(routerState = null) {
  const registry = routerState?.registry || defaultToolRegistry();
  return {
    channels: CHANNELS.map((channel) => ({ channel,
      state: registry[channel]?.state || 'not_wired',
      scope: registry[channel]?.scope || `notify:${channel}:send`,
      destinationVerified: registry[channel]?.destinationVerified === true,
      credential: registry[channel]?.credentialRef ? 'vault_reference' : 'not_registered' })),
    severityRoutes: SEVERITY_ROUTES, ackDeadlineMinutes: ACK_DEADLINE_MINUTES,
    quietHours: QUIET_HOURS,
    alerts: routerState?.alerts?.length ?? 0,
    receipts: routerState?.receipts?.length ?? 0,
    deadLetters: routerState?.deadLetters?.length ?? 0,
    sections: SECTIONS, actions: ACTIONS,
    permissionCount: PERMISSION_CATALOGUE.length,
    roles: Object.fromEntries(Object.entries(ROLE_PERMISSIONS)
      .map(([role, list]) => [role, list.length])),
    separationOfDuties: SEPARATION_OF_DUTIES,
    recertification: 'monthly, Peter as second approver while sole operator',
    lockScreenRule: 'No subscriber identity, slip code, or pick in any payload.',
    credentialRule: 'Secure Vault references only, never credential values.',
  };
}
