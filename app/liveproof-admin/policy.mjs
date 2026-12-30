// Canonical admin policy for live proof. One list drives the guard, the
// screens map and the RBAC matrix tests, so copies cannot drift apart.
// No real keys, no subscriber data, no invented numbers: unknown stays null.

export const ROLES = ['viewer', 'support', 'operator', 'admin', 'owner'];
export const RANK = { viewer: 1, support: 2, operator: 3, admin: 4, owner: 5 };
export const STEP_UP_WINDOW_MS = 5 * 60 * 1000;

// Every checklist Section C screen, where it is served, and its read gate.
// Abuse rules had no screen upstream; the liveproof layer serves it.
export const SCREENS = [
  { id: 'shell-login', label: 'Admin UI shell and login', route: '/', minRole: 'viewer', source: 'admin-ui' },
  { id: 'overview', label: 'Overview', route: '/api/overview', minRole: 'viewer', source: 'admin-ui' },
  { id: 'users', label: 'Users and tiers', route: '/api/users', minRole: 'support', source: 'admin-ui' },
  { id: 'entitlements', label: 'Entitlements', route: '/api/entitlements', minRole: 'admin', source: 'admin-ui' },
  { id: 'payments', label: 'Payments and reconciliation', route: '/api/payments', minRole: 'admin', source: 'admin-ui' },
  { id: 'reconciliation-queue', label: 'Reconciliation mismatch queue', route: '/liveproof/reconciliation', minRole: 'admin', source: 'liveproof-admin' },
  { id: 'board', label: 'Board runs and withheld incidents', route: '/api/board-runs', minRole: 'viewer', source: 'admin-ui' },
  { id: 'challenge', label: 'Challenge moderation and prizes', route: '/api/challenge', minRole: 'operator', source: 'admin-ui' },
  { id: 'code-hub', label: 'Code Hub moderation queue', route: '/api/code-hub', minRole: 'operator', source: 'admin-ui' },
  { id: 'support', label: 'Support queue and draft approval', route: '/api/support', minRole: 'support', source: 'admin-ui' },
  { id: 'costs', label: 'Costs vs caps', route: '/api/costs', minRole: 'admin', source: 'admin-ui' },
  { id: 'kill-switches', label: 'Kill switches', route: '/api/kill-switches', minRole: 'operator', source: 'admin-ui' },
  { id: 'audit', label: 'Audit log viewer', route: '/api/audit', minRole: 'admin', source: 'admin-ui' },
  { id: 'audit-filter', label: 'Audit log filter by actor and reference', route: '/liveproof/audit', minRole: 'admin', source: 'liveproof-admin' },
  { id: 'vendors', label: 'Vendor status', route: '/liveproof/vendors', minRole: 'viewer', source: 'liveproof-admin' },
  { id: 'feature-flags', label: 'Feature flags', route: '/liveproof/flags', minRole: 'operator', source: 'liveproof-admin' },
  { id: 'abuse-rules', label: 'Abuse rules', route: '/liveproof/abuse-rules', minRole: 'operator', source: 'liveproof-admin' },
  { id: 'milestones', label: 'Milestone releases', route: '/api/milestones', minRole: 'viewer', source: 'admin-ui' },
  { id: 'step-up', label: 'Privileged action step-up MFA', route: '/api/auth/step-up', minRole: 'support', source: 'admin-ui' },
];

export const READS = SCREENS.filter((s) => s.route.startsWith('/api/') && s.id !== 'step-up')
  .map(({ route, minRole, id }) => ({ id, route, minRole }));

// Every admin POST route, exactly once. Guarded mutations: reason
// required, step-up required, audit entry required. The guard enforces
// reason and step-up before forwarding, for operator mutations too.
// Upstream alone only step-up gates admin mutations. The one exception
// is auth.step-up itself: it is the gate, the guard exempts it, and
// upstream audits it with a fixed reason, so its reason and step-up
// flags read false instead of claiming a circular requirement.
export const MUTATIONS = [
  { id: 'kill-switch.toggle', method: 'POST', path: '/api/kill-switches/:name', minRole: 'admin', auditAction: 'kill_switch.toggle', status: 'ready' },
  { id: 'feature-flag.toggle', method: 'POST', path: '/api/feature-flags/:name', minRole: 'admin', auditAction: 'feature_flag.toggle', status: 'ready' },
  { id: 'user.tier', method: 'POST', path: '/api/users/:id/tier', minRole: 'admin', auditAction: 'user.tier_change', status: 'ready' },
  { id: 'user.suspend', method: 'POST', path: '/api/users/:id/suspend', minRole: 'admin', auditAction: 'user.suspend_toggle', status: 'ready' },
  { id: 'entitlement.revoke', method: 'POST', path: '/api/entitlements/:id/revoke', minRole: 'admin', auditAction: 'entitlement.revoke', status: 'ready' },
  { id: 'payment.reconcile', method: 'POST', path: '/api/payments/:id/reconcile', minRole: 'admin', auditAction: 'payment.reconcile', status: 'ready' },
  { id: 'challenge.prize-fulfil', method: 'POST', path: '/api/challenge/prizes/:id/fulfil', minRole: 'admin', auditAction: 'challenge.prize_fulfil', status: 'ready' },
  { id: 'incident.acknowledge', method: 'POST', path: '/api/board-runs/incidents/:id/acknowledge', minRole: 'operator', auditAction: 'incident.acknowledge', status: 'ready' },
  { id: 'challenge.moderation', method: 'POST', path: '/api/challenge/moderation/:id', minRole: 'operator', auditAction: 'challenge.moderation', status: 'ready' },
  { id: 'code-hub.moderation', method: 'POST', path: '/api/code-hub/moderation/:id', minRole: 'operator', auditAction: 'code_hub.moderation', status: 'ready' },
  // Support drafts: support or operators prepare. Only the owner,
  // or an assigned approver who did not prepare, approves or sends.
  { id: 'support.draft-approve', method: 'POST', path: '/api/support/:id/draft-approve', minRole: 'support', auditAction: 'support.draft_decision', status: 'ready' },
  { id: 'support.draft-reject', method: 'POST', path: '/api/support/:id/draft-reject', minRole: 'support', auditAction: 'support.draft_decision', status: 'ready' },
  { id: 'local-placeholder.create', method: 'POST', path: '/api/local-placeholder/queue-item', minRole: 'operator', auditAction: 'local_placeholder.create', status: 'ready', localOnly: true },
  // These routes landed upstream in the beta admin slice as local-only
  // records: grant and extend write local entitlements, refund records
  // locally with no money moved, role change writes the local user row.
  { id: 'entitlement.grant', method: 'POST', path: '/api/entitlements/grant', minRole: 'admin', auditAction: 'entitlement.grant', status: 'ready' },
  { id: 'entitlement.extend', method: 'POST', path: '/api/entitlements/:id/extend', minRole: 'admin', auditAction: 'entitlement.extend', status: 'ready' },
  { id: 'payment.refund', method: 'POST', path: '/api/payments/:id/refund', minRole: 'admin', auditAction: 'payment.credit_recorded', status: 'ready' },
  { id: 'user.role-change', method: 'POST', path: '/api/users/:id/role', minRole: 'admin', auditAction: 'user.role_change', status: 'ready' },
  // Newer beta admin routes. Audit actions match the upstream handlers.
  { id: 'auth.step-up', method: 'POST', path: '/api/auth/step-up', minRole: 'support', auditAction: 'auth.step_up', status: 'auth-exempt', reasonRequired: false, stepUpRequired: false },
  // Sign out everywhere confirms the password again upstream under
  // the step-up lockout, so the guard exempts it like step-up itself
  // instead of demanding a circular reason and step-up first.
  { id: 'auth.logout-all', method: 'POST', path: '/api/auth/logout-all', minRole: 'viewer', auditAction: 'auth.logout_all', status: 'auth-exempt', reasonRequired: false, stepUpRequired: false },
  { id: 'user.beta-cohort', method: 'POST', path: '/api/users/:id/beta-cohort', minRole: 'admin', auditAction: 'user.beta_cohort', status: 'ready' },
  { id: 'user.founding-badge', method: 'POST', path: '/api/users/:id/founding-badge', minRole: 'admin', auditAction: 'user.founding_badge', status: 'ready' },
  { id: 'user.beta-consent', method: 'POST', path: '/api/users/:id/beta-consent', minRole: 'operator', auditAction: 'user.beta_consent', status: 'ready' },
  { id: 'support.report-problem', method: 'POST', path: '/api/support/report-problem', minRole: 'support', auditAction: 'support.report_problem', status: 'ready' },
  { id: 'support.draft-prepare', method: 'POST', path: '/api/support/:id/draft-prepare', minRole: 'support', auditAction: 'support.draft_prepared', status: 'ready' },
  // Send queues, never sends: no real inbox until deploy, audit says so.
  { id: 'support.send', method: 'POST', path: '/api/support/:id/send', minRole: 'support', auditAction: 'support.queued_not_sent', status: 'ready' },
  // minRole matches ROUTES. Upstream escalates a suspend-action rule to
  // admin plus step-up at apply time; the guard still demands step-up
  // and a reason from every caller.
  { id: 'abuse-rule.apply', method: 'POST', path: '/api/abuse-rules/:name/apply', minRole: 'operator', auditAction: 'abuse.action', status: 'ready' },
  { id: 'abuse-rule.update', method: 'POST', path: '/api/abuse-rules/:name', minRole: 'admin', auditAction: 'abuse.rule_update', status: 'ready' },
  { id: 'harm.controls', method: 'POST', path: '/api/harm/controls', minRole: 'admin', auditAction: 'harm.controls_update', status: 'ready' },
  { id: 'harm.self-exclusion-start', method: 'POST', path: '/api/harm/self-exclusions', minRole: 'operator', auditAction: 'harm.self_exclusion_start', status: 'ready' },
  // Reverse only succeeds after the exclusion ends. Early attempts are
  // refused upstream and audited as harm.reverse_denied.
  { id: 'harm.self-exclusion-reverse', method: 'POST', path: '/api/harm/self-exclusions/:id/reverse', minRole: 'admin', auditAction: 'harm.self_exclusion_reverse', status: 'ready' },
  { id: 'announcement.publish', method: 'POST', path: '/api/announcements', minRole: 'admin', auditAction: 'announcement.publish', status: 'ready' },
  { id: 'announcement.expire', method: 'POST', path: '/api/announcements/:id/expire', minRole: 'admin', auditAction: 'announcement.expire', status: 'ready' },
  { id: 'milestone.create', method: 'POST', path: '/api/milestones', minRole: 'operator', auditAction: 'milestone.create', status: 'ready' },
  { id: 'milestone.update', method: 'POST', path: '/api/milestones/:id', minRole: 'operator', auditAction: 'milestone.update', status: 'ready' },
  { id: 'costs.feed', method: 'POST', path: '/api/costs/feed', minRole: 'admin', auditAction: 'costs.feed_ingest', status: 'ready' },
  { id: 'operations.restriction', method: 'POST', path: '/api/operations/restrictions/:name', minRole: 'admin', auditAction: 'operations.restriction_changed', status: 'ready' },
  { id: 'operations.personal-record', method: 'POST', path: '/api/operations/personal-record', minRole: 'support', auditAction: 'operations.personal_record_opened', status: 'ready' },
  { id: 'operations.export', method: 'POST', path: '/api/operations/export', minRole: 'admin', auditAction: 'operations.export_approved', status: 'ready' },
  { id: 'operations.auto-repair', method: 'POST', path: '/api/operations/auto-repair', minRole: 'operator', auditAction: 'auto_repair.assigned', status: 'ready' },
  { id: 'operations.incident-sweep', method: 'POST', path: '/api/operations/incident-sweep', minRole: 'operator', auditAction: 'operations.incident_sweep', status: 'ready' },
  { id: 'operations.autonomous-sweep', method: 'POST', path: '/api/operations/autonomous-sweep', minRole: 'operator', auditAction: 'operations.autonomous_sweep', status: 'ready' },
  { id: 'evaluations.regression-gate', method: 'POST', path: '/api/evaluations/regression-gate', minRole: 'operator', auditAction: 'evaluations.gate_recorded', status: 'ready' },
  { id: 'notifications.route', method: 'POST', path: '/api/notifications/route', minRole: 'operator', auditAction: 'notifications.routed', status: 'ready' },
  { id: 'notifications.acknowledge', method: 'POST', path: '/api/notifications/:id/acknowledge', minRole: 'operator', auditAction: 'notifications.acknowledged', status: 'ready' },
  { id: 'notifications.channel', method: 'POST', path: '/api/notifications/channels/:channel', minRole: 'admin', auditAction: 'notifications.channel_registered', status: 'ready' },
  { id: 'access.elevation', method: 'POST', path: '/api/access/elevations', minRole: 'admin', auditAction: 'access.elevation_granted', status: 'ready' },
  { id: 'access.assignment', method: 'POST', path: '/api/access/assignments', minRole: 'owner', auditAction: 'access.assignment_granted', status: 'ready' },
  { id: 'access.assignment-revoke', method: 'POST', path: '/api/access/assignments/revoke', minRole: 'owner', auditAction: 'access.assignment_revoked', status: 'ready' },
  { id: 'analytics.clarity-project', method: 'POST', path: '/api/analytics/clarity-project', minRole: 'admin', auditAction: 'analytics.clarity_project_saved', status: 'ready' },
  { id: 'trinity.chat-route', method: 'POST', path: '/api/trinity/chat-route', minRole: 'admin', auditAction: 'trinity.chat_route_change', status: 'ready' },
  { id: 'trinity.token-pass-tier', method: 'POST', path: '/api/trinity/token-pass-tier', minRole: 'admin', auditAction: 'trinity.token_pass_tier_change', status: 'ready' },
  { id: 'trinity.model-pin', method: 'POST', path: '/api/trinity/model-pin', minRole: 'admin', auditAction: 'trinity.model_pin_set', status: 'ready' },
  { id: 'trinity.usage', method: 'POST', path: '/api/trinity/usage', minRole: 'admin', auditAction: 'trinity.usage_recorded', status: 'ready' },
  // Dual mode: Herdr dispatch and prompt remain the standalone repair
  // surfaces. They refuse honestly by name until Herdr is installed.
  // Paperclip task creation stays held at the seam until provisioning,
  // read-only sync proof, and single-class task proof pass in order.
  { id: 'agents.dispatch-paperclip', method: 'POST', path: '/api/agents/dispatch-paperclip', minRole: 'operator', auditAction: 'agents.paperclip_dispatched', status: 'blocked-paperclip-not-configured' },
  { id: 'agents.dispatch-repair', method: 'POST', path: '/api/agents/dispatch-repair', minRole: 'operator', auditAction: 'agents.repair_dispatched', status: 'blocked-herdr-missing' },
  { id: 'agents.prompt', method: 'POST', path: '/api/agents/prompt', minRole: 'operator', auditAction: 'agents.prompted', status: 'blocked-herdr-missing' },
  { id: 'agents.auto-repair-detect', method: 'POST', path: '/api/agents/auto-repair/detect', minRole: 'operator', auditAction: 'auto_repair.detected', status: 'ready' },
  { id: 'agents.auto-repair-execute', method: 'POST', path: '/api/agents/auto-repair/execute', minRole: 'operator', auditAction: 'agents.auto_repair_executed', status: 'ready' },
  { id: 'agents.auto-repair-escalate', method: 'POST', path: '/api/agents/auto-repair/escalate', minRole: 'operator', auditAction: 'auto_repair.escalated', status: 'ready' },
  // Prepared-heads closeout proof: owner only, freshly stepped up,
  // spend never allowed from the route. Inventory row keeps the
  // guard matrix covering every admin POST route exactly once.
  { id: 'operations.prepared-heads-closeout', method: 'POST', path: '/api/operations/prepared-heads/closeout', minRole: 'owner', auditAction: 'operations.prepared_heads_closeout', status: 'ready' },
].map((m) => ({
  reasonRequired: true, stepUpRequired: true, ...m, auditRequired: true,
}));

export const emptyState = (label, rows) => ({
  empty: rows.length === 0,
  note: rows.length === 0
    ? `${label}: no records yet. Empty is honest. Nothing is invented.`
    : `${label}: ${rows.length} record(s).`,
});

// --- Reconciliation mismatch queue -------------------------------------
// Only explicit evidence makes a mismatch. A row missing the fields needed
// to judge it is counted as insufficient data, never guessed into the queue.
// Queue drains oldest first, target zero (checklist Q12), owner named.
const PAID = new Set(['success', 'paid', 'successful']);
const NEXT_ACTION = {
  duplicate_reference: 'Check the vendor ledger for the duplicate reference, refund or void the extra charge.',
  paid_no_entitlement: 'Grant the paid entitlement or refund, then record the decision.',
  entitled_no_payment: 'Verify payment with the vendor, revoke the entitlement if unpaid.',
  amount_mismatch: 'Compare charged amount with the tier price, correct or refund the difference.',
  stale_pending: 'Poll the vendor for final status, expire the pending record if abandoned.',
  unreconciled: 'Match against the vendor settlement record and mark reconciled.',
};

export function reconciliationQueue(payments, { now = new Date(), stalePendingHours = 24 } = {}) {
  const refs = new Map();
  for (const p of payments) if (p.reference) refs.set(p.reference, (refs.get(p.reference) || 0) + 1);
  const queue = [];
  let insufficientData = 0;
  for (const p of payments) {
    const kinds = [];
    if (p.reference && refs.get(p.reference) > 1) kinds.push('duplicate_reference');
    if (PAID.has(p.status) && p.entitled === false) kinds.push('paid_no_entitlement');
    if (p.entitled === true && p.status && !PAID.has(p.status)) kinds.push('entitled_no_payment');
    if (p.expectedAmountKobo != null && p.amountKobo != null && p.amountKobo !== p.expectedAmountKobo) kinds.push('amount_mismatch');
    const created = p.createdAt ? new Date(p.createdAt).getTime() : null;
    const ageHours = created == null ? null : Math.max(0, (now.getTime() - created) / 3600000);
    if (p.status === 'pending' && ageHours != null && ageHours > stalePendingHours) kinds.push('stale_pending');
    if (kinds.length === 0 && p.reconciled === false) kinds.push('unreconciled');
    if (kinds.length === 0) {
      if (p.status == null && p.entitled == null && p.reconciled == null) insufficientData += 1;
      continue;
    }
    for (const kind of kinds) {
      queue.push({
        paymentId: p.id ?? null, reference: p.reference ?? null, kind,
        ageHours: ageHours == null ? null : Math.round(ageHours * 10) / 10,
        owner: p.owner ?? 'unassigned', nextAction: NEXT_ACTION[kind],
        createdAt: p.createdAt ?? null,
      });
    }
  }
  queue.sort((a, b) => String(a.createdAt || '9999').localeCompare(String(b.createdAt || '9999')));
  const byKind = {};
  for (const q of queue) byKind[q.kind] = (byKind[q.kind] || 0) + 1;
  return {
    total: payments.length, mismatchCount: queue.length, target: 0, byKind,
    insufficientData, queue, drainOrder: 'oldest first',
    queueOwner: queue.length ? 'operator on duty, admin reconciles' : 'none needed, queue empty',
    oldestAgeHours: queue.length ? queue[0].ageHours : null,
    ...emptyState('Reconciliation mismatch queue', queue),
  };
}

// --- Feature flags: owner, expiry, cohort -------------------------------
// Upstream flags carry only name and enabled. Owner and expiry metadata is
// not recorded yet, so it reads unassigned and null with an alert, until a
// flag registry is wired. Expired is null when expiry is unknown.
export function enrichFlag(flag, meta = {}, now = new Date()) {
  const expiry = meta.expiry ?? null;
  const expired = expiry == null ? null : new Date(expiry).getTime() < now.getTime();
  const alerts = [];
  if (!meta.owner) alerts.push('owner_unassigned');
  if (expiry == null) alerts.push('expiry_missing');
  if (expired) alerts.push('expired_flag');
  if (expiry != null && !expired && new Date(expiry).getTime() - now.getTime() < 14 * 86400000) alerts.push('expiring_within_14_days');
  return {
    name: flag.name, enabled: flag.enabled, owner: meta.owner ?? 'unassigned',
    expiry, expired, cohort: meta.cohort ?? 'none', alerts,
  };
}

// --- Vendor status -------------------------------------------------------
// Health, last successful call and cap headroom are unknown until a vendor
// is configured and called. Unknown is null, never zero or a guess.
export function enrichVendor(vendor) {
  const configured = vendor.status !== 'placeholder_not_configured';
  return {
    ...vendor,
    health: configured ? (vendor.health ?? 'unknown') : 'not_configured',
    lastSuccessfulCall: vendor.lastSuccessfulCall ?? null,
    capHeadroom: vendor.cap != null && vendor.used != null ? vendor.cap - vendor.used : null,
  };
}

// --- Abuse rules ----------------------------------------------------------
// Rule shapes ready for Q61. Thresholds and owners are not approved yet, so
// they stay null and unassigned with blockers listed, not invented values.
export const ABUSE_RULES = [
  { id: 'failed-login-burst', signal: 'failed logins per account and IP', threshold: null, window: null, action: 'lock and alert', owner: null },
  { id: 'payment-velocity', signal: 'payment attempts per account', threshold: null, window: null, action: 'hold entitlement and review', owner: null },
  { id: 'code-hub-spam', signal: 'reported Code Hub posts per account', threshold: null, window: null, action: 'queue for moderation, suspend on repeat', owner: null },
  { id: 'challenge-abuse', signal: 'Challenge entries flagged per account', threshold: null, window: null, action: 'hold prize, manual verification', owner: null },
  { id: 'support-abuse', signal: 'support messages per account', threshold: null, window: null, action: 'rate limit and operator review', owner: null },
  { id: 'scraping', signal: 'board reads per account and IP', threshold: null, window: null, action: 'rate limit, then suspend', owner: null },
];

export function validateAbuseRule(rule) {
  const blockers = [];
  if (!rule.signal) blockers.push('signal_missing');
  if (rule.threshold == null) blockers.push('threshold_not_approved');
  if (!rule.window) blockers.push('window_not_approved');
  if (!rule.action) blockers.push('action_missing');
  if (!rule.owner) blockers.push('owner_unassigned');
  return { ...rule, owner: rule.owner ?? 'unassigned', ready: blockers.length === 0, blockers };
}

// --- Audit filter ----------------------------------------------------------
// Filter by actor, by reference (audit id or target), or by action.
export function filterAudit(entries, { actor, ref, action } = {}) {
  return entries.filter((e) =>
    (!actor || e.actor === actor) &&
    (!ref || e.id === ref || e.target === ref) &&
    (!action || e.action === action));
}
