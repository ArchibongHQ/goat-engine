// GOAT AI admin UI, local beta only. Standalone, no dependencies.
// Placeholder login, in-memory rehearsal state seeded empty, no vendor
// keys, and no money movement. Real board history and real account
// records join read only from the local stores when their paths are set.
// Privileged actions need a reason, a step-up check and an audit entry
// (Q54 shape). Real auth, database and vendors plug in at deploy time.
// Run: node server.mjs (PORT, default 8789).
// Set ADMIN_AUDIT_LOG_PATH for a durable file-backed audit chain.
// Set ADMIN_CONTROLS_PATH so kill switches, feature flags, the cost
// feed, abuse rules, and harm controls survive restart.
// Set ADMIN_RECORDS_PATH so self-exclusions, announcements,
// milestones, beta consent records, the local queue items with
// their decisions, and the sign-in and step-up lockouts survive
// restart. A restart must never hand back the ten password guesses
// the lock had already taken away. An active self-exclusion must
// never vanish because the admin restarted, a consent record must
// not vanish either, and a moderation decision must not silently
// revert to pending. A user who self-excluded in the public app
// joins the harm screen read only from the public app store, so the
// admin never reads a smaller exclusion count than the truth.
import { createServer } from 'node:http';
import {
  closeSync, existsSync, fsyncSync, linkSync, lstatSync, mkdirSync, openSync,
  readFileSync, readlinkSync, realpathSync, renameSync, statSync, unlinkSync,
  writeFileSync, writeSync,
} from 'node:fs';
import { homedir, hostname, loadavg } from 'node:os';
import { basename, dirname, join, resolve } from 'node:path';
import { createHmac, pbkdf2Sync, randomBytes, scryptSync, timingSafeEqual } from 'node:crypto';
import { fileURLToPath } from 'node:url';
import { resolveBuildIdentity } from '../build-identity.mjs';
import {
  createMemoryAuditStore, createFileAuditStore, createSnapshotAuditStore,
  AuditStoreCorruptError,
} from './audit-store.mjs';
import { buildCatalogue } from '../beta-ops/src/catalogue.mjs';
import {
  KILL_SWITCH_DEFAULTS, killSwitchPath, readKillSwitches, writeKillSwitch,
} from '../support/src/kill-switches.mjs';
import {
  FLAG_DEFAULTS as FLAG_SEEDS, FLAG_NAMES, featureFlagPath,
  readFeatureFlags, writeFeatureFlag,
} from '../support/src/feature-flags.mjs';
import {
  announcementsPath, readAnnouncements, createAnnouncement,
  expireAnnouncement, validateAudience, announcementState,
} from '../support/src/announcements.mjs';
import { defaultDailyRunsDir, loadBoardRunHistory } from './board-runs.mjs';
import { adminPreparedHeads } from './prepared-heads-caller.mjs';
import {
  CLOSEOUT_STEP_UP_WINDOW_MS, parseCloseoutRequest, runOwnerCloseout,
} from './prepared-heads-closeout-route.mjs';
import { closeoutArtefactLoaders } from './closeout-artefact-loaders.mjs';
import {
  produceCloseoutArtefactsFromRunFolder,
} from './closeout-artefact-production-caller.mjs';
import { findBoardDir, loadBoard } from '../public-app/board-feed.mjs';
import { loadAccountRecords, loadAccountRecordsFromState } from './account-records.mjs';
import { loadControlsFile, saveControlsFile } from './controls-store.mjs';
import { CHAT_ROUTES, TOKEN_PASS_TIERS, createTrinityDashboard } from './trinity-dashboard.mjs';
import {
  analyticsForActor, canUseAnalytics, validClarityProjectId,
  CLARITY_CONFIGURE_PERMISSION,
} from './analytics.mjs';
import { loadRecordsFile, saveRecordsFile } from './records-store.mjs';
import {
  buildOperations, demoOperations, defaultRestrictions,
  effectiveRestrictions, applyRestrictionToggle, openPersonalRecord,
  requestExport, injectedFailureProof, summarizeBusiness, PURPOSES, OWNER_ROLE,
  isOwner, AUDIENCE_VIEWS, canViewAudience,
} from './god-mode.mjs';
import {
  assignRepair, detectRepairTriggers, escalateRepair, executeRepair,
  injectedBreakProof, repairDailyScore,
} from './auto-repair-router.mjs';
import {
  createIncidentDispatcher, createIncidentQueueStore,
} from './incident-auto-caller.mjs';
import { createAgentRepairStore } from './agent-repair-state.mjs';
import { createRepairController } from './repair-controller.mjs';
import { buildHomeRecord } from './home-record.mjs';
import { buildEvaluations, loadEvaluationRecords, regressionGate, injectedRegressionProof } from './evaluations.mjs';
import {
  createNotificationRouter, defaultToolRegistry, registerChannel,
  notificationAccessSummary, checkPermission, requestElevation,
  assignPermission, revokePermission, ROLE_PERMISSIONS,
  recertificationState, attemptedMisuseMatrix, fixedAlertTitle,
  CHANNELS, SEVERITIES,
} from './notification-rbac.mjs';
import {
  buildAgentsConsole, createHerdrClient, dispatchRepairViaHerdr,
  injectedAgentsProof, PROMPT_TEMPLATES,
} from './herdr-agents.mjs';
import {
  buildPaperclipStatus, createPaperclipMappingStore,
  dispatchRepairViaPaperclip,
} from './paperclip-dispatch.mjs';
import { createGoatMcpServer } from './goat-mcp-server.mjs';
import {
  autonomousSlotDue, createAutonomousTaskStore, runAutonomousSweep,
} from './autonomous-operations.mjs';

// Hash chain helpers live with the store adapters; re-exported so existing
// imports keep working.
export { auditHash, verifyAuditChain } from './audit-store.mjs';

const page = readFileSync(new URL('./index.html', import.meta.url), 'utf8');

// Paid carries three spellings in the records this server reads, the
// same three the reconciliation queue counts as paid. Reconciliation
// and credit recording read this one list, so the two routes can
// never disagree about whether a payment has settled.
const SETTLED_PAYMENT_STATUSES = ['paid', 'success', 'successful'];

// First-run setup panel. Served only while no password hash exists
// anywhere. Self-contained: inline style and script, no external
// assets, so the strict CSP below holds. The password goes to the
// setup endpoint on this machine only and is hashed server-side;
// only the hash is stored.
const SETUP_CSP = "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'";
const setupPage = `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>GOAT AI admin first-run setup</title>
<style>
  :root { color-scheme: dark; }
  body { margin:0; font:15px/1.5 system-ui, sans-serif; background:#0b0f14; color:#e8eef4; }
  #setup { max-width:430px; margin:8vh auto; background:#121922; border:1px solid #223041; border-radius:16px; padding:28px; }
  form { display:grid; gap:12px; }
  .sub { color:#93a5b5; }
  input { background:#121922; color:#e8eef4; border:1px solid #223041; border-radius:8px; padding:9px 11px; font:inherit; min-height:44px; width:100%; box-sizing:border-box; }
  button { background:#f2b705; color:#111; border:0; border-radius:8px; padding:9px 13px; font:inherit; font-weight:600; cursor:pointer; min-height:44px; }
  #setupMsg { color:#e8a13a; min-height:24px; margin:0; }
</style>
</head>
<body>
<div id="setup">
  <h2>Set the admin password</h2>
  <p class="sub">First run on this machine only. Choose a long passphrase
  (at least 12 characters) and keep it in your password manager. Only a
  scrypt hash is stored, in the local state folder. This panel locks
  forever once the password is set.</p>
  <form id="setupForm">
    <label>New admin password <input id="password" type="password" autocomplete="new-password" required minlength="12"></label>
    <label>Type it again <input id="confirm" type="password" autocomplete="new-password" required minlength="12"></label>
    <button type="submit">Set password</button>
    <p id="setupMsg" role="status"></p>
  </form>
</div>
<script>
document.querySelector('#setupForm').addEventListener('submit', async (e) => {
  e.preventDefault();
  const msg = document.querySelector('#setupMsg');
  const password = document.querySelector('#password').value;
  const confirm = document.querySelector('#confirm').value;
  if (password !== confirm) { msg.textContent = 'The two entries did not match. Nothing was changed.'; return; }
  const res = await fetch('/api/auth/setup', {
    method: 'POST', headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ password, confirm }),
  });
  const body = await res.json().catch(() => ({}));
  if (res.ok) { msg.textContent = 'Password set. Reloading to sign in.'; location.reload(); }
  else msg.textContent = body.hint || body.error || 'Setup failed. Nothing was changed.';
});
</script>
</body>
</html>
`;
// The Owner, also called Master Admin, sits above admin with
// unfettered access to everything, every view, and every
// audience view. The owner assigns what an admin sees and does.
// Authentication still applies to the owner, and every owner
// view and action still writes an audit trail entry.
export const ROLES = ['viewer', 'support', 'operator', 'admin', OWNER_ROLE];
const RANK = { viewer: 1, support: 2, operator: 3, admin: 4, owner: 5 };
const STEP_UP_WINDOW_MS = 5 * 60 * 1000;
const SESSION_TTL_MS = 8 * 60 * 60 * 1000;
// One account holds at most five live sessions. A further sign-in
// ends that account oldest session, so tokens cannot accumulate
// without limit and an old token does not stay valid for the full
// eight hours after the account has signed in many times since.
const MAX_SESSIONS_PER_ACCOUNT = 5;
// A session also ends after thirty idle minutes, well inside its
// eight hour absolute lifetime, so a token left on an unattended
// screen does not stay usable for the whole eight hours. Real use
// refreshes the idle clock. The automatic heartbeat does not,
// because it ticks every second whether anyone is present or not.
const SESSION_IDLE_MS = 30 * 60 * 1000;
const LOCKOUT_FAILURE_LIMIT = 10;
const LOCKOUT_MS = 15 * 60 * 1000;

// Local placeholder accounts. One per role so every gate can be exercised.
// The password comes from the environment only: no fallback value exists in
// code, page, docs or logs, and boot fails closed without it. Preferred form
// is ADMIN_UI_LOCAL_PASSWORD_HASH (scrypt), so the running process never
// holds the plaintext. ADMIN_UI_LOCAL_PASSWORD stays for local tests only.
// Deploy replaces this with the real auth provider plus role claims and a
// private network.
const ACCOUNTS = Object.fromEntries(ROLES.map((role) => [role, { id: `local-${role}`, username: role, role }]));

// scrypt hash format: scrypt$N$r$p$saltBase64$hashBase64
export function hashLocalPassword(password) {
  const salt = randomBytes(16);
  const hash = scryptSync(String(password), salt, 32, { N: 16384, r: 8, p: 1 });
  return ['scrypt', 16384, 8, 1, salt.toString('base64'), hash.toString('base64')].join('$');
}
function parsePasswordHash(value) {
  const parts = String(value || '').split('$');
  // PBKDF2 form, for the browser hash-import route: the operator hashes
  // the password on their own device with WebCrypto (600k iterations,
  // SHA-256) and only the hash ever travels. Format:
  // pbkdf2$iterations$saltBase64$hashBase64
  if (parts.length === 4 && parts[0] === 'pbkdf2') {
    const iterations = Number(parts[1]);
    const salt = Buffer.from(parts[2], 'base64');
    const hash = Buffer.from(parts[3], 'base64');
    const paramsOk = Number.isInteger(iterations)
      && iterations >= 100000 && iterations <= 5000000;
    if (!paramsOk || salt.length < 16 || salt.length > 64
      || hash.length < 16 || hash.length > 64) return null;
    return { kind: 'pbkdf2', iterations, salt, hash };
  }
  if (parts.length !== 6 || parts[0] !== 'scrypt') return null;
  const [N, r, p] = parts.slice(1, 4).map(Number);
  const salt = Buffer.from(parts[4], 'base64');
  const hash = Buffer.from(parts[5], 'base64');
  // Bounds keep a tampered hash from turning first login into a memory or
  // CPU denial of service. hashLocalPassword writes N=16384, r=8, p=1.
  const paramsOk = Number.isInteger(N) && N >= 1024 && N <= 1048576 && (N & (N - 1)) === 0
    && Number.isInteger(r) && r >= 1 && r <= 32
    && Number.isInteger(p) && p >= 1 && p <= 16;
  if (!paramsOk || salt.length < 8 || salt.length > 64 || hash.length < 16 || hash.length > 64) return null;
  return { kind: 'scrypt', N, r, p, salt, hash };
}

// Tier catalogue as decided for the beta. Counts start at zero because the
// local store is empty. No users are invented.
export const TIERS = Object.freeze([
  { code: 'free-trial', label: 'Free Trial', days: 1, naira: 0, chatDelaySeconds: null, note: 'Free Trial is simple: sign up, and the next day 3 odds code is sent to your dashboard one time only if you have never received it. It stays visible for 24 hours, then disappears. No chat.' },
  { code: 'jjc', label: 'JJC', days: 1, naira: 200, chatDelaySeconds: 60, note: 'Local rails once per 7 days.' },
  { code: 'obong-owo', label: 'Tier 2', days: 7, naira: 1899, chatDelaySeconds: 10, note: '30 days: 5999.' },
  { code: 'odogwu', label: 'Tier 3', days: 1, naira: 599, chatDelaySeconds: 0, note: '7 days: 3499. 30 days: 9999. Instant.' },
]);

// Names and defaults live in the shared store the public app reads.
// Built surfaces default open, so this screen matches the running
// app. Engaged still means stopped, and a corrupt store file reads
// every switch engaged.
const KILL_DEFAULTS = KILL_SWITCH_DEFAULTS;

const FLAG_DEFAULTS = FLAG_NAMES;
// Q94: every flag carries an owner, an expiry and a rollout cohort.
// Seeded defaults live in the shared store the public app reads:
// built surfaces on for everyone, unbuilt surfaces dark, owner
// unassigned on purpose so the alerts show until a real owner and
// date are set. Named in the PR, not slipped in.
const flagDefault = (name) => ({ name, ...FLAG_SEEDS[name] });
const FLAG_COHORTS = ['founding-first', 'beta', 'all', 'dark'];

// Q61 abuse rules: threshold, action and owner per rule, visible in admin.
export const ABUSE_RULES = Object.freeze([
  { id: 'trial-farming', label: 'Trial farming', threshold: 3, unit: 'trials per device in 7 days', action: 'throttle', owner: 'Peter Archibong (ArchibongHQ)' },
  { id: 'jjc-repeat', label: 'JJC repeat inside 7 days', threshold: 2, unit: 'JJC passes in 7 days', action: 'warn', owner: 'Peter Archibong (ArchibongHQ)' },
  { id: 'card-testing', label: 'Card testing', threshold: 5, unit: 'failed payments in 1 hour', action: 'suspend', owner: 'Peter Archibong (ArchibongHQ)' },
  { id: 'scrapers', label: 'Scrapers', threshold: 100, unit: 'board reads in 1 hour', action: 'throttle', owner: 'Peter Archibong (ArchibongHQ)' },
  { id: 'hammering', label: 'Hammering', threshold: 300, unit: 'requests in 10 minutes', action: 'throttle', owner: 'Peter Archibong (ArchibongHQ)' },
].map((r) => Object.freeze(r)));
const ABUSE_ACTIONS = ['warn', 'throttle', 'suspend'];

// Q31 articles and tags live in app/support/src/articles.mjs (one
// source, published on the public app). Re-exported for admin callers.
export { SUPPORT_ARTICLES, SUPPORT_TAGS } from '../support/src/articles.mjs';
import { SUPPORT_ARTICLES, SUPPORT_TAGS, SUPPORT_MACROS } from '../support/src/articles.mjs';
export { SUPPORT_MACROS } from '../support/src/articles.mjs';
export const SUPPORT_ROUTES = Object.freeze([
  { tier: 'odogwu', window: 'instantly', route: 'priority queue' },
  { tier: 'obong-owo', window: 'within 4 hours', route: 'standard queue' },
  { tier: 'jjc', window: 'no support', route: 'help articles only' },
  { tier: 'free-trial', window: 'no support', route: 'help articles only' },
].map((r) => Object.freeze(r)));
// Support windows rota shape. Staff are unassigned until beta staffing is
// real. An unassigned slot is shown as unassigned, never filled with a name.
export const SUPPORT_ROTA = Object.freeze(SUPPORT_ROUTES.map((r) => Object.freeze({
  tier: r.tier, window: r.window, staffedBy: null, inWindowPercent: null,
  note: 'Rota slot shape only. Staffing and in-window measurement start at beta.',
})));

// Route manifest: the RBAC contract. Tests iterate this list and prove
// anonymous and under-role callers are refused on every route.
export const ROUTES = Object.freeze([
  { method: 'GET', path: '/api/auth/me', minRole: 'viewer', permission: 'overview:view' },
  { method: 'POST', path: '/api/auth/step-up', minRole: 'support', permission: 'support:operate' },
  { method: 'POST', path: '/api/auth/logout-all', minRole: 'viewer', permission: 'overview:view' },
  { method: 'GET', path: '/api/overview', minRole: 'viewer', permission: 'overview:view' },
  { method: 'GET', path: '/api/users', minRole: 'viewer', permission: 'users:view' },
  { method: 'GET', path: '/api/entitlements', minRole: 'viewer', permission: 'entitlements:view' },
  { method: 'GET', path: '/api/payments', minRole: 'viewer', permission: 'payments:view' },
  { method: 'GET', path: '/api/board-runs', minRole: 'viewer', permission: 'board:view' },
  { method: 'GET', path: '/api/home', minRole: 'viewer', permission: 'operations:view' },
  { method: 'GET', path: '/api/operations', minRole: 'viewer', permission: 'operations:view' },
  { method: 'GET', path: '/api/operations/prepared-heads', minRole: 'viewer', permission: 'operations:view' },
  { method: 'POST', path: '/api/operations/prepared-heads/closeout', minRole: 'owner', stepUp: true, permission: 'operations:administer' },
  { method: 'GET', path: '/api/operations/demo', minRole: 'viewer', permission: 'operations:view' },
  { method: 'GET', path: '/api/operations/restrictions', minRole: 'viewer', permission: 'operations:view' },
  { method: 'POST', path: '/api/operations/restrictions/:name', minRole: 'admin', stepUp: true, permission: 'operations:administer' },
  { method: 'POST', path: '/api/operations/personal-record', minRole: 'support', permission: 'support:operate' },
  { method: 'POST', path: '/api/operations/export', minRole: 'admin', stepUp: true, permission: 'operations:export' },
  { method: 'GET', path: '/api/operations/injected-failure-proof', minRole: 'operator', permission: 'operations:operate' },
  { method: 'GET', path: '/api/operations/auto-repair-proof', minRole: 'operator', permission: 'operations:operate' },
  { method: 'POST', path: '/api/operations/auto-repair', minRole: 'operator', stepUp: true, permission: 'operations:operate' },
  { method: 'GET', path: '/api/operations/incident-queue', minRole: 'viewer', permission: 'operations:view' },
  { method: 'POST', path: '/api/operations/incident-sweep', minRole: 'operator', stepUp: true, permission: 'operations:operate' },
  { method: 'GET', path: '/api/operations/autonomous', minRole: 'viewer', permission: 'operations:view' },
  { method: 'POST', path: '/api/operations/autonomous-sweep', minRole: 'operator', stepUp: true, permission: 'operations:operate' },
  { method: 'GET', path: '/api/agents', minRole: 'operator', permission: 'agents:view' },
  { method: 'GET', path: '/api/agents/injected-proof', minRole: 'operator', permission: 'agents:view' },
  { method: 'POST', path: '/api/agents/dispatch-repair', minRole: 'operator', stepUp: true, permission: 'agents:operate' },
  { method: 'POST', path: '/api/agents/dispatch-paperclip', minRole: 'operator', stepUp: true, permission: 'agents:operate' },
  { method: 'POST', path: '/api/agents/prompt', minRole: 'operator', stepUp: true, permission: 'agents:operate' },
  { method: 'POST', path: '/api/agents/auto-repair/detect', minRole: 'operator', stepUp: true, permission: 'agents:operate' },
  { method: 'POST', path: '/api/agents/auto-repair/execute', minRole: 'operator', stepUp: true, permission: 'agents:operate' },
  { method: 'POST', path: '/api/agents/auto-repair/escalate', minRole: 'operator', stepUp: true, permission: 'agents:operate' },
  { method: 'GET', path: '/api/evaluations', minRole: 'viewer', permission: 'evaluations:view' },
  { method: 'GET', path: '/api/evaluations/injected-regression-proof', minRole: 'operator', permission: 'evaluations:operate' },
  { method: 'POST', path: '/api/evaluations/regression-gate', minRole: 'operator', stepUp: true, permission: 'evaluations:operate' },
  { method: 'GET', path: '/api/notifications', minRole: 'viewer', permission: 'notifications:view' },
  { method: 'POST', path: '/api/notifications/route', minRole: 'operator', permission: 'notifications:operate' },
  { method: 'POST', path: '/api/notifications/:id/acknowledge', minRole: 'operator', permission: 'notifications:operate' },
  { method: 'POST', path: '/api/notifications/channels/:channel', minRole: 'admin', stepUp: true, permission: 'notifications:administer' },
  { method: 'GET', path: '/api/access', minRole: 'viewer', permission: 'access:view' },
  { method: 'POST', path: '/api/access/elevations', minRole: 'admin', stepUp: true, permission: 'access:administer' },
  { method: 'POST', path: '/api/access/assignments', minRole: 'owner', permission: 'access:administer' },
  { method: 'POST', path: '/api/access/assignments/revoke', minRole: 'owner', permission: 'access:administer' },
  { method: 'GET', path: '/api/access/misuse-matrix', minRole: 'viewer', permission: 'access:view' },
  { method: 'GET', path: '/api/challenge', minRole: 'viewer', permission: 'challenge:view' },
  { method: 'GET', path: '/api/code-hub', minRole: 'viewer', permission: 'codehub:view' },
  { method: 'GET', path: '/api/support', minRole: 'viewer', permission: 'support:view' },
  { method: 'GET', path: '/api/openapi', minRole: 'admin', permission: 'access:view' },
  { method: 'GET', path: '/api/costs', minRole: 'admin', permission: 'costs:view' },
  { method: 'GET', path: '/api/trinity', minRole: 'viewer', permission: 'operations:view' },
  { method: 'GET', path: '/api/analytics', minRole: 'viewer', permission: 'operations:view' },
  { method: 'GET', path: '/api/kill-switches', minRole: 'operator', permission: 'kill:view' },
  { method: 'GET', path: '/api/audit', minRole: 'admin', permission: 'audit:view' },
  { method: 'GET', path: '/api/audit/verify', minRole: 'admin', permission: 'audit:view' },
  { method: 'GET', path: '/api/vendors', minRole: 'viewer', permission: 'vendors:view' },
  { method: 'GET', path: '/api/feature-flags', minRole: 'viewer', permission: 'flags:view' },
  { method: 'GET', path: '/api/abuse-rules', minRole: 'viewer', permission: 'abuse:view' },
  { method: 'GET', path: '/api/harm', minRole: 'viewer', permission: 'harm:view' },
  { method: 'GET', path: '/api/announcements', minRole: 'viewer', permission: 'announcements:view' },
  { method: 'GET', path: '/api/milestones', minRole: 'viewer', permission: 'milestones:view' },
  { method: 'POST', path: '/api/milestones', minRole: 'operator', permission: 'milestones:operate' },
  { method: 'POST', path: '/api/milestones/:id', minRole: 'operator', permission: 'milestones:operate' },
  { method: 'POST', path: '/api/local-placeholder/queue-item', minRole: 'operator', permission: 'operations:operate' },
  { method: 'POST', path: '/api/kill-switches/:name', minRole: 'admin', stepUp: true, permission: 'kill:administer' },
  { method: 'POST', path: '/api/feature-flags/:name', minRole: 'admin', stepUp: true, permission: 'flags:administer' },
  { method: 'POST', path: '/api/users/:id/tier', minRole: 'admin', stepUp: true, permission: 'users:administer' },
  { method: 'POST', path: '/api/users/:id/suspend', minRole: 'admin', stepUp: true, permission: 'users:administer' },
  { method: 'POST', path: '/api/users/:id/role', minRole: 'admin', stepUp: true, permission: 'users:administer' },
  { method: 'POST', path: '/api/users/:id/beta-cohort', minRole: 'admin', stepUp: true, permission: 'users:administer' },
  { method: 'POST', path: '/api/users/:id/founding-badge', minRole: 'admin', stepUp: true, permission: 'users:administer' },
  { method: 'POST', path: '/api/users/:id/beta-consent', minRole: 'operator', permission: 'users:operate' },
  { method: 'POST', path: '/api/entitlements/grant', minRole: 'admin', stepUp: true, permission: 'entitlements:administer' },
  { method: 'POST', path: '/api/entitlements/:id/extend', minRole: 'admin', stepUp: true, permission: 'entitlements:administer' },
  { method: 'POST', path: '/api/entitlements/:id/revoke', minRole: 'admin', stepUp: true, permission: 'entitlements:administer' },
  { method: 'POST', path: '/api/payments/:id/reconcile', minRole: 'admin', stepUp: true, permission: 'payments:administer' },
  { method: 'POST', path: '/api/payments/:id/refund', minRole: 'admin', stepUp: true, permission: 'payments:administer' },
  { method: 'POST', path: '/api/board-runs/incidents/:id/acknowledge', minRole: 'operator', permission: 'board:operate' },
  { method: 'POST', path: '/api/challenge/moderation/:id', minRole: 'operator', permission: 'challenge:operate' },
  { method: 'POST', path: '/api/challenge/prizes/:id/fulfil', minRole: 'admin', stepUp: true, permission: 'challenge:administer' },
  { method: 'POST', path: '/api/code-hub/moderation/:id', minRole: 'operator', permission: 'codehub:operate' },
  { method: 'POST', path: '/api/support/report-problem', minRole: 'support', permission: 'support:operate' },
  { method: 'POST', path: '/api/support/:id/draft-prepare', minRole: 'support', permission: 'support:operate' },
  { method: 'POST', path: '/api/support/:id/send', minRole: 'support', stepUp: true, permission: 'support:administer' },
  { method: 'POST', path: '/api/support/:id/draft-approve', minRole: 'support', stepUp: true, permission: 'support:administer' },
  { method: 'POST', path: '/api/support/:id/draft-reject', minRole: 'support', stepUp: true, permission: 'support:administer' },
  { method: 'POST', path: '/api/abuse-rules/:name/apply', minRole: 'operator', permission: 'abuse:operate' },
  { method: 'POST', path: '/api/abuse-rules/:name', minRole: 'admin', stepUp: true, permission: 'abuse:administer' },
  { method: 'POST', path: '/api/harm/controls', minRole: 'admin', stepUp: true, permission: 'harm:administer' },
  { method: 'POST', path: '/api/harm/self-exclusions', minRole: 'operator', permission: 'harm:operate' },
  { method: 'POST', path: '/api/harm/self-exclusions/:id/reverse', minRole: 'admin', stepUp: true, permission: 'harm:administer' },
  { method: 'POST', path: '/api/announcements', minRole: 'admin', stepUp: true, permission: 'announcements:administer' },
  { method: 'POST', path: '/api/announcements/:id/expire', minRole: 'admin', stepUp: true, permission: 'announcements:administer' },
  { method: 'POST', path: '/api/costs/feed', minRole: 'admin', stepUp: true, permission: 'costs:administer' },
  { method: 'POST', path: '/api/trinity/chat-route', minRole: 'admin', stepUp: true, permission: 'operations:administer' },
  { method: 'POST', path: '/api/trinity/token-pass-tier', minRole: 'admin', stepUp: true, permission: 'operations:administer' },
  { method: 'POST', path: '/api/trinity/usage', minRole: 'admin', stepUp: true, permission: 'operations:administer' },
  { method: 'POST', path: '/api/trinity/model-pin', minRole: 'admin', stepUp: true, permission: 'operations:administer' },
  { method: 'POST', path: '/api/analytics/clarity-project', minRole: 'admin', stepUp: true, permission: 'operations:administer' },
].map((r) => Object.freeze(r)));


// Decision 51 edit, 17 Dec 2026: milestone releases give a 360 view of
// every planned release so deferred work is never forgotten. Editable in
// admin. Seeded from the beta cut list and roadmap phases.
export const MILESTONE_PHASES = Object.freeze(['beta-phase-1', 'beta-phase-2', 'launch', 'later']);
export const MILESTONE_STATUSES = Object.freeze(['planned', 'in-progress', 'blocked', 'done', 'deferred']);
const milestoneSeed = () => [
  ['core-beta', 'Core beta: board, chat, conversion, payments', 'beta-phase-1', 'in-progress', 'Ship core first. Beta phase 1 runs one month.'],
  ['audio', 'Audio features', 'beta-phase-2', 'deferred', 'Deferred by beta cut list, Decision 51.'],
  ['community', 'Community', 'beta-phase-2', 'deferred', 'Deferred by beta cut list, Decision 51.'],
  ['live-scores', 'Live scores and ticket tracking', 'beta-phase-1', 'in-progress', 'Day one by AI search, decided 17 Dec 2026. Honest label on every result: AI search, not a licensed live feed.'],
  ['direct-x', 'Direct X posting', 'beta-phase-2', 'deferred', 'Deferred by beta cut list, Decision 51.'],
  ['strategy-search', 'Heavy strategy search', 'beta-phase-2', 'deferred', 'Deferred by beta cut list. Charged from research balance when live.'],
  ['hetzner-launch', 'Hetzner launch via Coolify', 'launch', 'planned', 'Muse operator manages VPS. Domain and server purchase pending.'],
  ['intercom', 'Intercom support with human in loop', 'launch', 'planned', 'Operator drafts, owner sends. Top tier instant.'],
  ['conversion-expansion', 'Conversion expansion toward 19 then 61 bookmakers', 'later', 'planned', 'Proven wording: SportyBet is the source. 6 conversion targets are built in local shape only: Bet9ja, 1xBet, BetKing, MSport, Betano and Premier Bet. Betway is listed, conversion to Betway is refused and no Betway link is offered. 0 live routes are proven until routes tested.'],
  ['crypto', 'Crypto payments Phase 2b', 'later', 'planned', 'After NGN rail proves. Written vendor terms first.'],
  ['basketball', 'Basketball', 'later', 'planned', 'Only after football closing-line value positive 30 scored days.'],
  // Betting-gap features approved 18 Dec 2026. All six are on the roadmap.
  // Phasing: first three at launch, personal records in beta phase 2,
  // bonus calculator and tilt warning after beta.
  ['bankroll-guardrail', 'Subscriber bankroll guardrail', 'launch', 'planned', 'BG-01. Unit size, daily loss limit and cool off after a losing run. Approved 18 Dec 2026.'],
  ['slip-trimmer-warning', 'Slip trimmer warning', 'launch', 'planned', 'BG-02. Full slip win chance plus a shorter cleaner version before booking. Approved 18 Dec 2026.'],
  ['best-price-before-booking', 'Best price before booking', 'launch', 'planned', 'BG-03. Same pick at a better price across bookies, with the break even win rate change shown. Approved 18 Dec 2026.'],
  ['personal-records', 'Personal records view', 'beta-phase-2', 'planned', 'BG-04. Profit, return on stakes, best and worst markets, closing line value. Beta phase 2 because it needs subscriber bet history from beta phase 1 first. Approved 18 Dec 2026.'],
  ['bonus-real-value', 'Bonus real value calculator', 'later', 'planned', 'BG-05. Real value after wagering rules, minimum odds and stake limits. After beta, tuned on real bonus terms. Approved 18 Dec 2026.'],
  ['tilt-warning', 'Tilt warning', 'later', 'planned', 'BG-06. Stake jump warning after a loss. After beta, tuned on real user behaviour. Approved 18 Dec 2026.'],
  // Post-launch milestone approved 18 Dec 2026, 20:43 to 20:44 WAT.
  // Not a beta line. Gemini is primary now, ChatGPT switch later.
  ['astra-engine-verifier', 'GPT-6.3 Astra engine verifier (post-launch)', 'later', 'planned', 'Post-launch. Gemini is primary now, switch to ChatGPT later. Embed GPT-6.3 Astra in the engine verifier to find analysis and market selection errors and correct wrong picks before the board or users see them, for example a selected market at 15.00 odds the story does not support. Every correction writes an audit row and proposes a prevention fix. Deterministic gates and tests decide. The verifier never verifies itself. Approved 18 Dec 2026 WAT.'],
].map(([id, title, phase, status, notes]) => ({ id, title, phase, status, notes, owner: 'unassigned-local', seededLocal: true }));

const VENDORS = [
  ['Clerk', 'Admin and user auth, roles', 'CLERK_SECRET_KEY'],
  ['Neon', 'Database', 'DATABASE_URL'],
  ['Paystack', 'Payments, primary rail', 'PAYSTACK_SECRET_KEY'],
  ['Bachs', 'Payments, secondary rail', 'BACHS_SECRET_KEY'],
  ['Resend', 'Email', 'RESEND_API_KEY'],
  ['Upstash', 'Rate limits and queues', 'UPSTASH_REDIS_REST_URL'],
  ['Sentry', 'Error tracking', 'SENTRY_DSN'],
  ['Umami', 'Analytics', 'UMAMI_WEBSITE_ID'],
  ['Clarity', 'Session insight', 'CLARITY_PROJECT_ID'],
  ['Metabase', 'Reporting', 'METABASE_URL'],
  ['Gemini', 'Subscriber AI, primary', 'GEMINI_API_KEY'],
  ['DeepSeek', 'Subscriber AI, fallback, no personal data', 'DEEPSEEK_API_KEY'],
  ['Cloudflare R2', 'Backup and bundle store', 'R2_BUCKET'],
  ['Hetzner', 'Hosting at deploy', 'HETZNER_API_TOKEN'],
].map(([name, purpose, envVar]) => ({
  name, purpose, envVar, status: 'placeholder_not_configured',
  note: 'Key plugs in through the secure vault at deploy. No key is read or shown here.',
}));

export function createState(seed = {}) {
  // Seeded records are labelled seededLocal so rehearsal data can never be
  // read as real users, wins or money.
  const list = (key) => (Array.isArray(seed[key])
    ? structuredClone(seed[key]).map((x) => (x && typeof x === 'object' ? { seededLocal: true, ...x } : x))
    : []);
  const flags = new Map(FLAG_DEFAULTS.map((name) => [name, flagDefault(name)]));
  if (Array.isArray(seed.featureFlags)) {
    for (const f of seed.featureFlags) {
      if (f?.name && flags.has(f.name)) flags.set(f.name, { ...flagDefault(f.name), ...structuredClone(f) });
    }
  }
  const abuseRules = structuredClone(ABUSE_RULES);
  if (Array.isArray(seed.abuseRules)) {
    for (const r of seed.abuseRules) {
      const i = abuseRules.findIndex((x) => x.id === r?.id);
      if (i >= 0) abuseRules[i] = { ...abuseRules[i], ...structuredClone(r) };
    }
  }
  return {
    users: list('users'),
    entitlements: list('entitlements'),
    payments: list('payments'),
    boardRuns: list('boardRuns'),
    incidents: list('incidents'),
    challengeQueue: list('challengeQueue'),
    prizes: list('prizes'),
    codeHubQueue: list('codeHubQueue'),
    supportQueue: list('supportQueue'),
    announcements: list('announcements'),
    milestones: Array.isArray(seed.milestones) ? structuredClone(seed.milestones) : milestoneSeed(),
    consentRecords: list('consentRecords'),
    selfExclusions: list('selfExclusions'),
    costFeed: Array.isArray(seed.costFeed) ? structuredClone(seed.costFeed) : [],
    harmControls: {
      lowerVarianceFirst: true, lotteryTapGate: true, coolingOffHours: 24,
      ...(seed.harmControls && typeof seed.harmControls === 'object' ? structuredClone(seed.harmControls) : {}),
    },
    abuseRules,
    killSwitches: new Map(Object.entries(KILL_DEFAULTS)),
    featureFlags: flags,
    seq: 0,
  };
}

// The local queue lists the admin creates and decides on. Real
// Challenge, Code Hub, and support records live in the shared public
// app store and already persist there. These lists hold the labelled
// local items beside them, and their decisions must survive restart
// in the same records file as the other admin records.
const QUEUE_LISTS = ['challengeQueue', 'prizes', 'codeHubQueue', 'supportQueue', 'incidents'];
// The local account lists the admin acts on. Real users, entitlements,
// and payments live in the public app store and the billing store and
// are joined read only. These lists hold the labelled local items
// beside them, and an admin action on one of them, such as a grant, a
// suspension, or a recorded credit, must survive restart in the same
// records file, because the durable audit log already says it
// happened and a silent revert would contradict that record.
const LOCAL_ACCOUNT_LISTS = ['users', 'entitlements', 'payments'];

// Notification sweep timer (lane 4546 slice 4). Quiet release and
// escalation run once at server start and on this named interval,
// so they no longer depend on a console request. The interval is
// named configuration: an unreadable value refuses by name in health
// and starts no timer instead of falling back silently.
export const NOTIFICATION_SWEEP_ENV = 'ADMIN_NOTIFICATION_SWEEP_MS';
export const NOTIFICATION_SWEEP_DEFAULT_MS = 60_000;
export const NOTIFICATION_SWEEP_MIN_MS = 10;
export const NOTIFICATION_SWEEP_MAX_MS = 3_600_000;
function parseSweepInterval(raw) {
  if (raw === undefined || raw === null
    || (typeof raw === 'string' && raw.trim() === '')) {
    return { ok: true, ms: NOTIFICATION_SWEEP_DEFAULT_MS };
  }
  if (typeof raw !== 'string' || !/^\d+$/.test(raw.trim())) {
    return { ok: false, error: 'invalid_sweep_interval' };
  }
  const value = Number(raw.trim());
  if (!Number.isSafeInteger(value) || value < NOTIFICATION_SWEEP_MIN_MS
    || value > NOTIFICATION_SWEEP_MAX_MS) {
    return { ok: false, error: 'invalid_sweep_interval' };
  }
  return { ok: true, ms: value };
}

export function createApp({ now = () => new Date(), seed = {}, env = process.env, auditStore, boardRunsLoader = null, buildIdentityRoot = undefined, adminStorage = null } = {}) {
  const state = createState(seed);
  // Kill switches persist in the shared file the public app reads.
  // Seed the screen from it at boot. No path configured means the
  // old in-memory behaviour, named here rather than hidden.
  const killPath = killSwitchPath(env);
  if (killPath) {
    const stored = readKillSwitches(killPath);
    for (const name of Object.keys(KILL_DEFAULTS)) {
      state.killSwitches.set(name, stored.switches[name].engaged);
    }
  }
  // Announcements persist in the shared store the public app reads
  // fresh, so a publish or expire reaches subscribers on the next
  // request and survives a restart. No path configured means the
  // old in-memory rehearsal, named here rather than hidden. Seed
  // records stay labelled seededLocal; real publishes never are.
  const annPath = announcementsPath(env);
  const annView = (r) => ({
    ...r,
    text: r.text ?? r.body,
    body: r.body ?? r.text,
    publishedBy: r.publishedBy ?? r.createdBy ?? null,
    readOnly: true, repliesEnabled: false,
    state: announcementState(r, now().getTime()),
  });
  const annRecords = () => (annPath
    ? readAnnouncements(annPath)
    : { announcements: state.announcements });
  // Deployed mode (W0-05): staging or production in any mode slot.
  // Placeholder accounts, the shared local password and the first
  // run setup panel are local rehearsal only and stay unreachable
  // deployed. Every deployed sign in needs its own credential and
  // an enrolled second factor, owner included.
  const deployed = ['NODE_ENV', 'GOAT_ENV', 'APP_ENV', 'ENVIRONMENT']
    .some((slot) => ['production', 'prod', 'staging', 'stage', 'preview']
      .includes(String(env[slot] ?? '').trim().toLowerCase()));
  // Neon storage holds real subscriber data, so Neon mode alone
  // triggers the protected credential, setup, second factor and
  // split path rules even if an operator misses every deployed flag.
  const protectedMode = deployed || adminStorage?.mode === 'neon';
  // Administrator storage seam. Staging and production require the
  // Neon snapshot loaded by the composition root. Local development
  // storage is allowed only outside deployed mode and keeps its local
  // label in health. Named local paths beside injected storage would
  // split audit, controls, records or joins away from the snapshot,
  // so they refuse instead of silently winning.
  if (['NODE_ENV','GOAT_ENV','APP_ENV','ENVIRONMENT'].some((slot)=>['production','prod'].includes(String(env[slot]??'').trim().toLowerCase())) && adminStorage?.mode !== 'neon') {
    throw new Error('admin_storage_neon_required_in_deployed_mode: staging and production administrator audit and joins must load through Neon subscriber storage');
  }
  // Incident controls must reach the public process. In deployed
  // or Neon mode there is no local database path to derive the
  // shared files from, so both paths are explicit and must match
  // the public app configuration. Refusing boot beats a toggle
  // or announcement that silently reaches nobody.
  if ((['NODE_ENV','GOAT_ENV','APP_ENV','ENVIRONMENT'].some((slot)=>['production','prod'].includes(String(env[slot]??'').trim().toLowerCase())) || adminStorage?.mode === 'neon')
    && (!env.GOAT_KILL_SWITCH_PATH || !env.GOAT_ANNOUNCEMENTS_PATH)) {
    throw new Error('shared_control_paths_required_in_deployed_mode: set GOAT_KILL_SWITCH_PATH and GOAT_ANNOUNCEMENTS_PATH to the same shared files in public and admin');
  }
  if (adminStorage) {
    if (!['neon', 'local-development-file', 'local-development-memory'].includes(adminStorage.mode)
      || typeof adminStorage.commit !== 'function'
      || !Number.isInteger(adminStorage.version) || adminStorage.version < 0
      || !adminStorage.state || typeof adminStorage.state !== 'object') {
      throw new Error('admin_storage_invalid: injected administrator storage needs mode, version, state and commit');
    }
    const splitPath = ['GOAT_LOCAL_DB', 'GOAT_PAYMENTS_STORE_PATH',
      'ADMIN_AUDIT_LOG_PATH', 'ADMIN_CONTROLS_PATH', 'ADMIN_RECORDS_PATH',
      'GOAT_ADMIN_STATE_DIR', 'ADMIN_ACCESS_PATH',
      'ADMIN_AGENT_REPAIR_PATH', 'ADMIN_INCIDENT_QUEUE_PATH',
      'ADMIN_AUTONOMOUS_OPS_PATH', 'ADMIN_PAPERCLIP_MAPPINGS_PATH',
      ...(adminStorage.mode === 'neon'
        ? ['ADMIN_UI_LOCAL_PASSWORD_HASH_FILE'] : [])]
      .find((name) => env[name]);
    if (splitPath) {
      throw new Error(`admin_storage_local_path_forbidden_with_snapshot: remove ${splitPath} when administrator snapshot storage is selected`);
    }
    if (auditStore) {
      throw new Error('admin_storage_audit_store_conflict: audit must come from the injected snapshot');
    }
  }
  let storageVersion = adminStorage?.version ?? null;
  let storageDirty = false;
  let storageError = null;
  let storageCommitPromise = null;
  const joinedLocalDb = adminStorage
    ? structuredClone(adminStorage.state.localDb || {}) : null;
  let joinedPaymentsState = adminStorage
    ? structuredClone(adminStorage.state.paymentsState || null) : null;
  const initialAdminState = adminStorage
    ? structuredClone(adminStorage.state.adminState || {
      adminAudit: [], adminRecords: null, adminControls: null,
      adminAccess: null, adminAgentRepair: null,
      adminIncidentQueue: null, adminAutonomousOps: null,
      adminPaperclipMappings: null,
    }) : null;
  // Timer driven mutations, such as the incident sweep and the
  // autonomous sweep, have no response to carry their commit. A
  // short debounce flushes them without waiting for later traffic,
  // so a crash after a sweep cannot lose queue, task or digest
  // writes. A failed flush keeps its error for health.
  let flushAdminStorageRef = null;
  let storageFlushTimer = null;
  const scheduleStorageFlush = () => {
    if (!flushAdminStorageRef || storageFlushTimer) return;
    storageFlushTimer = setTimeout(() => {
      storageFlushTimer = null;
      flushAdminStorageRef?.().catch(() => {});
    }, 250);
    storageFlushTimer.unref?.();
  };
  const markStorageDirty = () => {
    if (!adminStorage) return;
    storageDirty = true;
    // Boot recovery can dirty the snapshot before the flush
    // function exists. The dirty flag stays set and assigning the
    // flush reference below schedules the commit, so boot state
    // never waits for later traffic that may never arrive.
    scheduleStorageFlush();
  };
  const initialCutoverCounts = adminStorage ? Object.freeze({
    adminAudit: Array.isArray(initialAdminState.adminAudit)
      ? initialAdminState.adminAudit.length : null,
    supportThreads: Array.isArray(joinedLocalDb.supportThreads)
      ? joinedLocalDb.supportThreads.length : 0,
    challengeEntries: Array.isArray(joinedLocalDb.challengeEntries)
      ? joinedLocalDb.challengeEntries.length : 0,
    codeHubEntries: Array.isArray(joinedLocalDb.codeHubEntries)
      ? joinedLocalDb.codeHubEntries.length : 0,
    users: Array.isArray(joinedLocalDb.users) ? joinedLocalDb.users.length : 0,
    paymentsCheckouts: Array.isArray(joinedPaymentsState?.checkouts)
      ? joinedPaymentsState.checkouts.length : 0,
    paymentsEntitlements: Array.isArray(joinedPaymentsState?.entitlements)
      ? joinedPaymentsState.entitlements.length : 0,
    accessGrants: Array.isArray(initialAdminState.adminAccess?.grants)
      ? initialAdminState.adminAccess.grants.length : 0,
    agentRepairQueue: Array.isArray(
      initialAdminState.adminAgentRepair?.queue)
      ? initialAdminState.adminAgentRepair.queue.length : 0,
    incidentQueue: Array.isArray(
      initialAdminState.adminIncidentQueue?.queue)
      ? initialAdminState.adminIncidentQueue.queue.length : 0,
    autonomousTasks: Array.isArray(
      initialAdminState.adminAutonomousOps?.tasks)
      ? initialAdminState.adminAutonomousOps.tasks.length : 0,
    paperclipMappings: Array.isArray(
      initialAdminState.adminPaperclipMappings?.mappings)
      ? initialAdminState.adminPaperclipMappings.mappings.length : 0,
  }) : null;
  const storageCutoverCounts = () => initialCutoverCounts
    ? { ...initialCutoverCounts } : null;
  // Durable admin controls. When ADMIN_CONTROLS_PATH is set, the saved
  // kill switches, feature flags, cost feed, abuse rules, and harm
  // controls load at boot and every change is written back atomically
  // before its audit entry. A corrupt or wrong-shaped file blocks
  // control changes and is named in health, because silently resetting
  // an engaged kill switch to its default would hide a safety decision.
  const controlsPath = adminStorage ? null : env.ADMIN_CONTROLS_PATH || null;
  const loadedControls = adminStorage
    ? {
      status: initialAdminState.adminControls ? adminStorage.mode : 'empty',
      data: initialAdminState.adminControls
        ? structuredClone(initialAdminState.adminControls) : null,
    }
    : loadControlsFile(controlsPath);
  let controlsStatus = loadedControls.status;
  // The subscriber chat route rides in the same durable controls file.
  // Older controls files have no route field, so an absent field means
  // the Gemini testing route, not a corrupt file. A present field must
  // name one of the three approved routes.
  let savedTrinityChatRoute = null;
  // The selected Token Pass tier rides in the same durable controls
  // file. An absent field means the twenty dollar Plus default. A
  // present field must name one of the two selectable owner options.
  // Selecting a tier buys nothing and captures no key.
  let savedTrinityTokenPassTier = null;
  // The Clarity project identifier rides in the same durable controls
  // file when the owner saves it from the Analytics tab. Older controls
  // files have no such field, so an absent field means not connected,
  // not a corrupt file. A present field must be a valid identifier.
  let savedClarityProjectId = null;
  if (loadedControls.data) {
    const data = loadedControls.data;
    const valid = data.version === 1
      && data.killSwitches && typeof data.killSwitches === 'object' && !Array.isArray(data.killSwitches)
      && Object.entries(data.killSwitches).every(([name, engaged]) => state.killSwitches.has(name) && typeof engaged === 'boolean')
      && Array.isArray(data.featureFlags)
      && data.featureFlags.every((flag) => flag && state.featureFlags.has(flag.name)
        && typeof flag.enabled === 'boolean' && typeof flag.owner === 'string' && flag.owner.trim()
        && FLAG_COHORTS.includes(flag.cohort)
        && Number.isFinite(flag.rolloutPercent) && flag.rolloutPercent >= 0 && flag.rolloutPercent <= 100
        && !Number.isNaN(new Date(flag.expiresAt).getTime()))
      && Array.isArray(data.costFeed)
      && data.costFeed.every((line) => line && typeof line === 'object' && !Array.isArray(line))
      && Array.isArray(data.abuseRules)
      && data.abuseRules.every((rule) => rule && state.abuseRules.some((known) => known.id === rule.id)
        && Number.isFinite(rule.threshold) && rule.threshold > 0
        && ABUSE_ACTIONS.includes(rule.action)
        && typeof rule.owner === 'string' && rule.owner.trim())
      && data.harmControls && typeof data.harmControls === 'object' && !Array.isArray(data.harmControls)
      && typeof data.harmControls.lowerVarianceFirst === 'boolean'
      && typeof data.harmControls.lotteryTapGate === 'boolean'
      && Number.isFinite(data.harmControls.coolingOffHours) && data.harmControls.coolingOffHours >= 0
      && (data.trinityChatRoute === undefined
        || CHAT_ROUTES.some((route) => route.id === data.trinityChatRoute))
      && (data.trinityTokenPassTier === undefined
        || TOKEN_PASS_TIERS.some((tier) => tier.id === data.trinityTokenPassTier))
      && (data.clarityProjectId === undefined || data.clarityProjectId === null
        || validClarityProjectId(data.clarityProjectId));
    if (!valid) {
      controlsStatus = 'corrupt';
    } else {
      for (const [name, engaged] of Object.entries(data.killSwitches)) state.killSwitches.set(name, engaged);
      for (const flag of data.featureFlags) {
        state.featureFlags.set(flag.name, {
          name: flag.name, enabled: flag.enabled, owner: flag.owner.trim(),
          expiresAt: new Date(flag.expiresAt).toISOString(), cohort: flag.cohort,
          rolloutPercent: flag.rolloutPercent,
        });
      }
      state.costFeed = structuredClone(data.costFeed);
      for (const saved of data.abuseRules) {
        const rule = state.abuseRules.find((known) => known.id === saved.id);
        rule.threshold = saved.threshold;
        rule.action = saved.action;
        rule.owner = saved.owner.trim();
      }
      state.harmControls = {
        lowerVarianceFirst: data.harmControls.lowerVarianceFirst,
        lotteryTapGate: data.harmControls.lotteryTapGate,
        coolingOffHours: data.harmControls.coolingOffHours,
      };
      savedTrinityChatRoute = data.trinityChatRoute ?? null;
      savedTrinityTokenPassTier = data.trinityTokenPassTier ?? null;
      savedClarityProjectId = data.clarityProjectId ?? null;
    }
  }
  // Kill-switch file is authoritative over controls file copy:
  // re-apply after controls load so dual stores cannot diverge.
  if (killPath) {
    const stored = readKillSwitches(killPath);
    for (const name of Object.keys(KILL_DEFAULTS)) state.killSwitches.set(name, stored.switches[name].engaged);
  }
  // Feature flags persist in their own shared file, separate from
  // the kill switches so the two toggles never overwrite each
  // other. Read the file after the controls load so the shared flag
  // file stays authoritative when both are configured. A missing
  // file keeps the seeded screen state; a corrupt file reads every
  // flag off, matching the public app.
  const flagPath = featureFlagPath(env);
  if (flagPath) {
    const stored = readFeatureFlags(flagPath);
    if (stored.source !== 'missing') {
      for (const name of FLAG_NAMES) state.featureFlags.set(name, stored.flags[name]);
    }
  }
  const controlsSnapshot = () => ({
      version: 1,
      updatedAt: now().toISOString(),
      killSwitches: killPath ? {} : Object.fromEntries(state.killSwitches),
      featureFlags: [...state.featureFlags.values()],
      costFeed: state.costFeed,
      abuseRules: state.abuseRules.map(({ id, threshold, action, owner }) => ({ id, threshold, action, owner })),
      harmControls: state.harmControls,
      trinityChatRoute: savedTrinityChatRoute ?? 'gemini',
      trinityTokenPassTier: savedTrinityTokenPassTier ?? 'twenty-dollar-plus',
      clarityProjectId: savedClarityProjectId,
  });
  const persistControls = () => {
    if (controlsStatus === 'corrupt') throw new Error('controls store is corrupt');
    if (adminStorage) { markStorageDirty(); return; }
    if (!controlsPath) return;
    saveControlsFile(controlsPath, controlsSnapshot());
  };
  // Returns false after answering with the unavailable response and
  // rolling the in-memory change back, so a failed write never leaves
  // the screen showing a setting that restart would lose.
  const commitControls = (res, rollback) => {
    try {
      persistControls();
      return true;
    } catch {
      rollback();
      fail(res, 503, 'controls_store_unavailable', {
        hint: 'The saved admin controls could not be written. Nothing was changed. Repair the controls file, then retry.',
      });
      return false;
    }
  };
  // Durable admin records. When ADMIN_RECORDS_PATH is set, the saved
  // self-exclusions, announcements, and milestones load at boot and
  // every change is written back atomically before its audit entry.
  // A corrupt or wrong-shaped file blocks record changes and is named
  // in health, because silently dropping an active self-exclusion
  // would undo a safety decision the user asked for.
  const loginFailures = new Map(); // ip -> { count, windowStartedAt, lockedUntil }
  const stepUpFailures = new Map(); // account id -> { count, windowStartedAt, lockedUntil }
  const recordsPath = adminStorage ? null : env.ADMIN_RECORDS_PATH || null;
  const loadedRecords = adminStorage
    ? {
      status: initialAdminState.adminRecords ? adminStorage.mode : 'empty',
      data: initialAdminState.adminRecords
        ? structuredClone(initialAdminState.adminRecords) : null,
    }
    : loadRecordsFile(recordsPath);
  let recordsStatus = loadedRecords.status;
  if (loadedRecords.data) {
    const data = loadedRecords.data;
    const valid = data.version === 1
      && Number.isInteger(data.seq) && data.seq >= 0
      && Array.isArray(data.selfExclusions)
      && data.selfExclusions.every((x) => x && typeof x.id === 'string' && x.id
        && typeof x.userId === 'string' && x.userId
        && ['active', 'reversed'].includes(x.status)
        && !Number.isNaN(new Date(x.startedAt).getTime())
        && !Number.isNaN(new Date(x.endsAt).getTime()))
      && Array.isArray(data.announcements)
      && data.announcements.every((x) => x && typeof x.id === 'string' && x.id
        && typeof x.title === 'string' && typeof x.text === 'string'
        && !Number.isNaN(new Date(x.publishedAt).getTime()))
      && Array.isArray(data.milestones)
      && data.milestones.every((x) => x && typeof x.id === 'string' && x.id
        && typeof x.title === 'string'
        && MILESTONE_PHASES.includes(x.phase)
        && MILESTONE_STATUSES.includes(x.status))
      // Beta consent records were added after the first records
      // files were written, so an absent consent field is an old
      // file, not a corrupt one. A present field must hold records
      // with a text identifier, a text user identifier, and a text
      // consent version.
      && (data.consentRecords === undefined
        || (Array.isArray(data.consentRecords)
          && data.consentRecords.every((x) => x && typeof x === 'object' && !Array.isArray(x)
            && typeof x.id === 'string' && x.id
            && typeof x.userId === 'string' && x.userId
            && typeof x.version === 'string' && x.version)))
      // Queue items were added after the first records files were
      // written, so an absent queues field is an old file, not a
      // corrupt one. A present field must hold the five queue lists,
      // each item carrying a text identifier and a text status.
      && (data.queues === undefined
        || (data.queues && typeof data.queues === 'object' && !Array.isArray(data.queues)
          && QUEUE_LISTS.every((name) => Array.isArray(data.queues[name])
            && data.queues[name].every((x) => x && typeof x === 'object' && !Array.isArray(x)
              && typeof x.id === 'string' && x.id
              && typeof x.status === 'string' && x.status))))
      // Local account lists were added after the first records files
      // were written, so an absent local accounts field is an old
      // file, not a corrupt one. A present field must hold the three
      // lists, each item carrying a text identifier.
      // Lockouts were added after the first records files were
      // written, so an absent lockouts field is an old file, not a
      // corrupt one. A present field must hold the two failure
      // lists, each entry a text key beside a count, a window start,
      // and a lock end or no lock end.
      && (data.lockouts === undefined
        || (data.lockouts && typeof data.lockouts === 'object' && !Array.isArray(data.lockouts)
          && ['login', 'stepUp'].every((name) => Array.isArray(data.lockouts[name])
            && data.lockouts[name].every((pair) => Array.isArray(pair) && pair.length === 2
              && typeof pair[0] === 'string' && pair[0]
              && pair[1] && typeof pair[1] === 'object' && !Array.isArray(pair[1])
              && Number.isInteger(pair[1].count) && pair[1].count > 0
              && Number.isFinite(pair[1].windowStartedAt)
              && (pair[1].lockedUntil === null || Number.isFinite(pair[1].lockedUntil))))))
      && (data.localAccounts === undefined
        || (data.localAccounts && typeof data.localAccounts === 'object' && !Array.isArray(data.localAccounts)
          && LOCAL_ACCOUNT_LISTS.every((name) => Array.isArray(data.localAccounts[name])
            && data.localAccounts[name].every((x) => x && typeof x === 'object' && !Array.isArray(x)
              && typeof x.id === 'string' && x.id))));
    if (!valid) {
      recordsStatus = 'corrupt';
    } else {
      state.selfExclusions = structuredClone(data.selfExclusions);
      state.announcements = structuredClone(data.announcements);
      state.milestones = structuredClone(data.milestones);
      if (data.consentRecords) state.consentRecords = structuredClone(data.consentRecords);
      if (data.queues) {
        for (const name of QUEUE_LISTS) state[name] = structuredClone(data.queues[name]);
      }
      if (data.localAccounts) {
        for (const name of LOCAL_ACCOUNT_LISTS) state[name] = structuredClone(data.localAccounts[name]);
      }
      if (data.lockouts) {
        const at = now().getTime();
        for (const [name, failures] of [['login', loginFailures], ['stepUp', stepUpFailures]]) {
          for (const [key, entry] of data.lockouts[name]) {
            const expired = entry.lockedUntil
              ? entry.lockedUntil <= at
              : at - entry.windowStartedAt >= LOCKOUT_MS;
            if (!expired) failures.set(key, { ...entry });
          }
        }
      }
      state.seq = Math.max(state.seq, data.seq);
    }
  }
  const recordsSnapshot = () => ({
      version: 1,
      updatedAt: now().toISOString(),
      seq: state.seq,
      selfExclusions: state.selfExclusions,
      announcements: state.announcements,
      milestones: state.milestones,
      consentRecords: state.consentRecords,
      queues: Object.fromEntries(QUEUE_LISTS.map((name) => [name, state[name]])),
      localAccounts: Object.fromEntries(LOCAL_ACCOUNT_LISTS.map((name) => [name, state[name]])),
      lockouts: {
        login: [...loginFailures.entries()],
        stepUp: [...stepUpFailures.entries()],
      },
  });
  const persistRecords = () => {
    if (recordsStatus === 'corrupt') throw new Error('records store is corrupt');
    if (adminStorage) { markStorageDirty(); return; }
    if (!recordsPath) return;
    saveRecordsFile(recordsPath, recordsSnapshot());
  };
  // Returns false after answering with the unavailable response and
  // rolling the in-memory change back, so a failed write never leaves
  // the screen showing a record that restart would lose.
  const commitRecords = (res, rollback) => {
    try {
      persistRecords();
      return true;
    } catch {
      rollback();
      fail(res, 503, 'records_store_unavailable', {
        hint: 'The saved admin records could not be written. Nothing was changed. Repair the records file, then retry.',
      });
      return false;
    }
  };
  // Lockout changes save with the records file when a path is set.
  // A failed write never fails sign-in open: the in-memory lock
  // still holds for this process, and the records store state in
  // health names a corrupt file so the operator can repair it.
  const persistLockouts = () => {
    try { persistRecords(); } catch { /* The lock still holds in memory. */ }
  };
  const snapshotQueues = () => ({
    seq: state.seq,
    lists: Object.fromEntries(QUEUE_LISTS.map((name) => [name, structuredClone(state[name])])),
  });
  const commitQueues = (res, snapshot) => commitRecords(res, () => {
    state.seq = snapshot.seq;
    for (const name of QUEUE_LISTS) state[name] = snapshot.lists[name];
  });
  const snapshotLocalAccounts = () => ({
    seq: state.seq,
    lists: Object.fromEntries(LOCAL_ACCOUNT_LISTS.map((name) => [name, structuredClone(state[name])])),
  });
  const commitLocalAccounts = (res, snapshot) => commitRecords(res, () => {
    state.seq = snapshot.seq;
    for (const name of LOCAL_ACCOUNT_LISTS) state[name] = snapshot.lists[name];
  });
  // Default is the old in-memory log, unchanged. Set ADMIN_AUDIT_LOG_PATH
  // (or inject a store) for a durable file-backed chain that survives
  // restart. A corrupt file refuses to open: the app fails closed at boot.
  const auditPath = adminStorage ? null : env.ADMIN_AUDIT_LOG_PATH
    || (env.GOAT_ADMIN_STATE_DIR ? join(env.GOAT_ADMIN_STATE_DIR, 'audit.jsonl') : null);
  const auditLog = auditStore
    ?? (adminStorage
      ? createSnapshotAuditStore(initialAdminState.adminAudit || [], {
        kind: adminStorage.mode,
        onAppend: markStorageDirty,
      })
      : auditPath ? createFileAuditStore(auditPath) : createMemoryAuditStore());
  // Audit retention is append only. Entries are retained at least
  // this long, deletion is disabled in this surface, and any later
  // archive step must export and verify the chain before a file is
  // rotated. A memory store is named honestly, never as durable.
  const auditRetention = Object.freeze({
    retainDays: Number(env.ADMIN_AUDIT_RETENTION_DAYS) > 0
      ? Number(env.ADMIN_AUDIT_RETENTION_DAYS) : 365,
    deletion: 'disabled',
    store: auditLog.kind,
    durable: auditLog.kind === 'file' || auditLog.kind === 'neon' || auditLog.kind === 'local-development-file',
    archiveRule: 'export_and_verify_chain_before_rotation',
  });
  // Read-only view for existing consumers of state.audit. The store stays
  // the single source of truth; there is no second copy to drift.
  Object.defineProperty(state, 'audit', { get: () => auditLog.entries() });

  // Durable access state. Grants, denied attempts, restriction
  // toggles, export records, the notification registry, alerts,
  // receipts, dead letters and the quiet queue survive restart in
  // one access file beside the audit log. A corrupt file fails
  // closed: grants read empty, mutations are refused by the gate,
  // and health names the store. Nothing silently resets.
  const accessPath = adminStorage ? null : env.ADMIN_ACCESS_PATH
    || (env.GOAT_ADMIN_STATE_DIR ? join(env.GOAT_ADMIN_STATE_DIR, 'access.json') : null);
  let accessStatus = adminStorage ? adminStorage.mode
    : accessPath ? 'durable' : 'memory';
  let accessGrants = [];
  let deniedAttempts = [];
  let exportRecords = [];
  let godModeRestrictions = defaultRestrictions();
  let notificationRegistry = defaultToolRegistry();
  let notificationInitialState = null;
  let notificationRouter = null;
  const validAccessDocument = (saved) => saved
    && typeof saved === 'object' && !Array.isArray(saved)
    && saved.version === 1
    && Array.isArray(saved.grants)
    && saved.grants.every((grant) => grant
      && typeof grant === 'object' && !Array.isArray(grant)
      && typeof (grant.subject || grant.requester) === 'string'
      && (grant.subject || grant.requester)
      && typeof grant.permission === 'string' && grant.permission
      && (grant.id === undefined
        || (typeof grant.id === 'string' && grant.id))
      // Every legitimate grant creator sets an expiry and a
      // recertification date. A loaded grant missing either, or
      // carrying an unparseable date, would live indefinitely
      // under a healthy report, so it reads corrupt.
      && ['expiresAt', 'recertifyBy']
        .every((key) => typeof grant[key] === 'string'
          && !Number.isNaN(Date.parse(grant[key])))
      && ['grantedAt', 'recertifiedAt', 'revokedAt', 'suspendedAt']
        .every((key) => grant[key] === undefined
          || grant[key] === null
          || (typeof grant[key] === 'string'
            && !Number.isNaN(Date.parse(grant[key])))))
    && new Set(saved.grants.map((grant) => grant.id)
      .filter((id) => typeof id === 'string' && id)).size
      === saved.grants.filter((grant) => typeof grant.id === 'string'
        && grant.id).length
    && Array.isArray(saved.deniedAttempts)
    && saved.deniedAttempts.every((row) => row
      && typeof row === 'object' && !Array.isArray(row))
    && Array.isArray(saved.exportRecords)
    && saved.exportRecords.every((row) => row
      && typeof row === 'object' && !Array.isArray(row))
    && saved.restrictions && typeof saved.restrictions === 'object'
    && !Array.isArray(saved.restrictions)
    && Object.entries(saved.restrictions).every(([name, item]) => {
      // Strict restriction shape. A truthy non boolean enabled
      // value or an unparseable expiry would hold a widening
      // toggle open indefinitely under a healthy report, so any
      // malformed entry makes the whole access document corrupt.
      const known = Object.hasOwn(defaultRestrictions(), name);
      return known && item && typeof item === 'object'
        && !Array.isArray(item)
        && typeof item.enabled === 'boolean'
        && (item.name === undefined || item.name === name)
        && (item.expiresAt === undefined || item.expiresAt === null
          || (typeof item.expiresAt === 'string'
            && !Number.isNaN(Date.parse(item.expiresAt))))
        && (item.roles === undefined
          || (Array.isArray(item.roles)
            && item.roles.every((role) => typeof role === 'string'
              && role)))
        && ['changedBy', 'reason', 'secondApprover', 'changedAt']
          .every((key) => item[key] === undefined || item[key] === null
            || typeof item[key] === 'string');
    })
    && saved.notification && typeof saved.notification === 'object'
    && !Array.isArray(saved.notification)
    // Strict notification shape for every field the router
    // consumes. Duplicate alert identifiers would collapse in the
    // router map and vanish on the next commit. A wired registry
    // entry without consent, verified destination and a vault
    // credential reference would send on poisoned state. An
    // unparseable quiet release time would hold an alert forever.
    // Any of those makes the whole access document corrupt.
    && (saved.notification.registry === undefined
      || saved.notification.registry === null
      || (typeof saved.notification.registry === 'object'
        && !Array.isArray(saved.notification.registry)
        && Object.entries(saved.notification.registry)
          .every(([channel, entry]) => CHANNELS.includes(channel)
            && entry && typeof entry === 'object'
            && !Array.isArray(entry)
            && (entry.channel === undefined
              || entry.channel === channel)
            && (entry.state === undefined
              || ['not_wired', 'per_user_section_scoped', 'inactive',
                'registered', 'wired'].includes(entry.state))
            && (entry.active === undefined
              || typeof entry.active === 'boolean')
            && (entry.destinationVerified === undefined
              || typeof entry.destinationVerified === 'boolean')
            // The router passes the stored tool and scope to the
            // injected caller, so only the one narrow send tool
            // and scope for this channel may read healthy.
            && (entry.tool === undefined
              || entry.tool === `notify_${channel}`)
            && (entry.scope === undefined
              || entry.scope === `notify:${channel}:send`)
            && (entry.consent === undefined || entry.consent === null
              || typeof entry.consent === 'boolean'
              || (typeof entry.consent === 'string'
                && entry.consent && entry.consent.length <= 80))
            && (entry.destinationLabel === undefined
              || entry.destinationLabel === null
              || (typeof entry.destinationLabel === 'string'
                && entry.destinationLabel.length <= 80))
            && (entry.credentialRef === undefined
              || entry.credentialRef === null
              || (typeof entry.credentialRef === 'string'
                && entry.credentialRef.startsWith('vault:')))
            && (entry.registeredBy === undefined
              || entry.registeredBy === null
              || typeof entry.registeredBy === 'string')
            && (entry.state !== 'wired'
              || (channel === 'slack' && Boolean(entry.consent)
                && entry.destinationVerified === true
                && typeof entry.destinationLabel === 'string'
                && entry.destinationLabel
                && typeof entry.credentialRef === 'string'
                && entry.credentialRef.startsWith('vault:'))))))
    && ['alerts', 'receipts', 'deadLetters', 'quietQueue']
      .every((name) => saved.notification[name] === undefined
        || (Array.isArray(saved.notification[name])
          && saved.notification[name].every((row) => row
            && typeof row === 'object' && !Array.isArray(row))))
    && (saved.notification.alerts === undefined
      || (new Set(saved.notification.alerts.map((row) => row.id)).size
          === saved.notification.alerts.length
        && saved.notification.alerts.every((row) =>
          typeof row.id === 'string'
          // The router derives its next sequence from the alert
          // suffix. A non canonical or unsafe suffix, such as an
          // exponent form, would mint duplicate identifiers and
          // overwrite a live alert, so it reads corrupt.
          && /^alert-(0|[1-9][0-9]*)$/.test(row.id)
          && Number.isSafeInteger(Number(row.id.slice(6)))
          && Number(row.id.slice(6)) < Number.MAX_SAFE_INTEGER
          && SEVERITIES.includes(row.severity)
          && (row.createdMs === undefined
            || Number.isFinite(row.createdMs))
          && (row.at === undefined
            || !Number.isNaN(Date.parse(row.at)))
          && (row.occurrences === undefined
            || (Number.isSafeInteger(row.occurrences)
              && row.occurrences >= 1
              && row.occurrences < Number.MAX_SAFE_INTEGER))
          && (row.escalations === undefined
            || (Number.isSafeInteger(row.escalations)
              && row.escalations >= 0
              && row.escalations < Number.MAX_SAFE_INTEGER))
          && ['quietReleaseAt', 'acknowledgedAt', 'ackDeadlineAt']
            .every((key) => row[key] === undefined
              || row[key] === null
              || !Number.isNaN(Date.parse(row[key]))))))
    && ['receipts', 'deadLetters'].every((name) =>
      saved.notification[name] === undefined
      || saved.notification[name].every((row) =>
        (row.channel === undefined || CHANNELS.includes(row.channel))
        && (row.at === undefined
          || !Number.isNaN(Date.parse(row.at)))))
    && (saved.notification.quietQueue === undefined
      || (new Set(saved.notification.quietQueue
          .map((row) => row.alertId)).size
          === saved.notification.quietQueue.length
        && saved.notification.quietQueue.every((row) =>
          typeof row.alertId === 'string' && row.alertId
          && !Number.isNaN(Date.parse(row.releaseAt)))));
  const loadAccessDocument = (saved) => {
    if (!validAccessDocument(saved)) { accessStatus = 'corrupt'; return; }
    accessGrants = structuredClone(saved.grants);
    deniedAttempts = structuredClone(saved.deniedAttempts);
    exportRecords = structuredClone(saved.exportRecords);
    godModeRestrictions = { ...defaultRestrictions(),
      ...structuredClone(saved.restrictions) };
    notificationRegistry = saved.notification.registry
      ? structuredClone(saved.notification.registry)
      : defaultToolRegistry();
    notificationInitialState = structuredClone(saved.notification);
  };
  if (adminStorage) {
    // Access, restrictions and notification state load from the same
    // snapshot as audit, controls and records. A poisoned document
    // is corrupt, seeds do not join it, and mutations stay refused.
    if (initialAdminState.adminAccess != null) {
      loadAccessDocument(initialAdminState.adminAccess);
    }
  } else if (accessPath && existsSync(accessPath)) {
    try {
      loadAccessDocument(JSON.parse(readFileSync(accessPath, 'utf8')));
    } catch { accessStatus = 'corrupt'; }
  }
  // Seed assignments join the same store. Trinity and Analytics
  // seed permission maps are owner assignments for rehearsal, with
  // expiry and recertification, never a role stand-in.
  const seedGrant = (subject, permission) => {
    if (accessGrants.some((g) => (g.subject || g.requester) === subject
      && g.permission === permission && !g.revokedAt)) return;
    accessGrants.push({ id: `seed-${subject}-${permission}`, subject,
      permission, grantedBy: 'local-owner', approver: 'local-owner',
      reason: 'Seed owner assignment for local rehearsal.',
      grantedAt: now().toISOString(),
      expiresAt: new Date(now().getTime() + 30 * 86400000).toISOString(),
      recertifyBy: new Date(now().getTime() + 30 * 86400000).toISOString(),
      revokedAt: null, seededLocal: true });
  };
  for (const grant of accessStatus === 'corrupt' ? []
    : Array.isArray(seed.accessGrants) ? seed.accessGrants : []) {
    if (grant?.subject && grant?.permission) {
      accessGrants.push({ grantedAt: now().toISOString(),
        expiresAt: new Date(now().getTime() + 30 * 86400000).toISOString(),
        recertifyBy: new Date(now().getTime() + 30 * 86400000).toISOString(),
        revokedAt: null, ...structuredClone(grant) });
    }
  }
  for (const [subject, permissions] of Object.entries(
    accessStatus === 'corrupt' ? {} : seed.trinityPermissions || {})) {
    for (const permission of permissions || []) seedGrant(subject, permission);
  }
  for (const [subject, permissions] of Object.entries(
    accessStatus === 'corrupt' ? {} : seed.analyticsPermissions || {})) {
    for (const permission of permissions || []) seedGrant(subject, permission);
  }
  if (accessStatus !== 'corrupt' && seed.restrictions
    && typeof seed.restrictions === 'object') {
    for (const [name, value] of Object.entries(seed.restrictions)) {
      if (godModeRestrictions[name]) {
        godModeRestrictions[name] = { ...godModeRestrictions[name],
          ...(typeof value === 'boolean' ? { enabled: value } : value) };
      }
    }
  }
  const accessSnapshot = () => {
    if (accessStatus === 'corrupt') {
      // Preserve the poisoned document exactly. An unrelated commit
      // must never reset a corrupt store to empty.
      return initialAdminState?.adminAccess != null
        ? structuredClone(initialAdminState.adminAccess) : null;
    }
    const routerState = notificationRouter ? notificationRouter.state()
      : notificationInitialState;
    return { version: 1,
      updatedAt: now().toISOString(),
      grants: structuredClone(accessGrants),
      deniedAttempts: structuredClone(deniedAttempts.slice(-500)),
      exportRecords: structuredClone(exportRecords),
      restrictions: structuredClone(godModeRestrictions),
      notification: { registry: structuredClone(notificationRegistry),
        alerts: structuredClone(routerState?.alerts || []),
        receipts: structuredClone(routerState?.receipts || []),
        deadLetters: structuredClone(routerState?.deadLetters || []),
        quietQueue: structuredClone(routerState?.quietQueue || []),
        suppressedEvents: structuredClone((routerState?.suppressedEvents || []).slice(-500)) } };
  };
  const persistAccess = () => {
    if (accessStatus === 'corrupt') throw new Error('access store is corrupt');
    if (adminStorage) { markStorageDirty(); return; }
    if (!accessPath) return;
    mkdirSync(dirname(accessPath), { recursive: true, mode: 0o700 });
    const payload = JSON.stringify(accessSnapshot(), null, 2);
    const tmp = `${accessPath}.${process.pid}.tmp`;
    writeFileSync(tmp, `${payload}\n`, { mode: 0o600 });
    renameSync(tmp, accessPath);
  };
  const liveGrantPermissions = (subject) => accessGrants
    .filter((g) => (g.subject || g.requester) === subject && !g.revokedAt
      && g.expiresAt && Date.parse(g.expiresAt) > now().getTime()
      && !g.suspendedAt
      // Missing or unparseable expiry and recertification dates
      // fail closed. The grant lives only with a parseable future
      // expiry and a parseable future recertification date, or a
      // parseable recent recertification. NaN comparisons must
      // never fail open.
      && g.recertifyBy
      && (Date.parse(g.recertifyBy) > now().getTime()
        || (g.recertifiedAt
          && Date.parse(g.recertifiedAt) > now().getTime() - 30 * 86400000)))
    .map((g) => g.permission);
  const accountPermissions = (account) => [...new Set([
    ...(ROLE_PERMISSIONS[account.role] || []),
    ...liveGrantPermissions(account.id)])];
  // Trinity dashboard switch and Token Pass allowance monitoring. The
  // owner is unfettered here. Every other account needs an owner
  // assignment in the access store. Admin alone never stands in. Usage arrives through the seed ledger or the
  // usage route behind mocked transport. Nothing is bought and no key
  // is captured in this module.
  if (!savedTrinityChatRoute
    && CHAT_ROUTES.some((route) => route.id === seed.trinityChatRoute)) {
    savedTrinityChatRoute = seed.trinityChatRoute;
  }
  if (!savedTrinityTokenPassTier
    && TOKEN_PASS_TIERS.some((tier) => tier.id === seed.trinityTokenPassTier)) {
    savedTrinityTokenPassTier = seed.trinityTokenPassTier;
  }
  const trinityDashboard = createTrinityDashboard({
    now,
    audit: ({ actor, action, target, reason, detail }) => auditLog.append({
      at: now().toISOString(), actor: actor.id, role: actor.role,
      action, target, reason, detail,
    }),
    initialRoute: savedTrinityChatRoute ?? 'gemini',
    initialTier: savedTrinityTokenPassTier ?? 'twenty-dollar-plus',
    allowance: seed.trinityAllowance ?? {},
    usage: seed.trinityUsage ?? [],
    modelVersions: seed.trinityModelVersions ?? [],
    sectionMembers: () => seed.trinitySectionMembers
      ?? Object.values(ACCOUNTS).filter((account) =>
        isOwner(account.role)
        || liveGrantPermissions(account.id)
          .some((permission) => permission.startsWith('trinity.')))
        .map((account) => ({ id: account.id, role: account.role,
          sections: ['trinity'] })),
    persistRoute: (route) => {
      if (controlsStatus === 'corrupt') throw new Error('controls store is corrupt');
      const before = savedTrinityChatRoute;
      savedTrinityChatRoute = route;
      try { persistControls(); } catch (error) {
        savedTrinityChatRoute = before;
        throw error;
      }
    },
    persistTier: (tier) => {
      if (controlsStatus === 'corrupt') throw new Error('controls store is corrupt');
      const before = savedTrinityTokenPassTier;
      savedTrinityTokenPassTier = tier;
      try { persistControls(); } catch (error) {
        savedTrinityTokenPassTier = before;
        throw error;
      }
    },
  });
  savedTrinityChatRoute = trinityDashboard.chatRoute();
  savedTrinityTokenPassTier = trinityDashboard.tokenPassTier();
  // No admin owner stand-in. The actor keeps the session role and
  // carries only owner assigned grants from the access store.
  const trinityActor = (session) => ({
    id: session.account.id, role: session.account.role,
    permissions: liveGrantPermissions(session.account.id),
  });
  // One Analytics tab with two sub-tabs. The owner is unfettered
  // on both. Every other account needs separate owner assignments
  // for counting and recording access.
  const analyticsActor = (session) => ({
    id: session.account.id, role: session.account.role,
    permissions: liveGrantPermissions(session.account.id),
  });
  const sessions = new Map();
  let boardHistoryCache = null;
  const boardHistory = () => {
    const at = now().getTime();
    if (boardHistoryCache && at - boardHistoryCache.at < 60000) return boardHistoryCache.value;
    let value;
    try {
      value = boardRunsLoader
        ? boardRunsLoader()
        : loadBoardRunHistory({ dir: defaultDailyRunsDir(env) });
    } catch {
      value = {
        status: 'unreadable', runs: [], incidents: [],
        note: 'The local daily run records could not be read, so the admin screens show an honest empty board history.',
      };
    }
    if (!value || !Array.isArray(value.runs) || !Array.isArray(value.incidents)) {
      value = {
        status: 'unreadable', runs: [], incidents: [],
        note: 'The local daily run records returned an unreadable shape, so the admin screens show an honest empty board history.',
      };
    }
    boardHistoryCache = { at, value };
    return value;
  };
  const allBoardRuns = () => {
    const realRuns = boardHistory().runs;
    const realIds = new Set(realRuns.map((run) => run.id));
    return [...realRuns, ...state.boardRuns.filter((run) => !realIds.has(run.id))];
  };
  const allBoardIncidents = () => {
    const realIncidents = boardHistory().incidents;
    const realIds = new Set(realIncidents.map((incident) => incident.id));
    // A real withheld incident is acknowledged by a saved local
    // record carrying the same identifier. The daily run record
    // stays the source of the incident itself, and the saved
    // acknowledgement overlays its status, so the screen and the
    // open count agree and a restart cannot reopen an incident an
    // operator already acknowledged. A fixed incident stays fixed:
    // an old acknowledgement never hides the fix.
    const acknowledgements = new Map(state.incidents
      .filter((incident) => incident.status === 'acknowledged')
      .map((incident) => [incident.id, incident]));
    return [
      ...realIncidents.map((incident) => {
        const acknowledgement = acknowledgements.get(incident.id);
        if (!acknowledgement || incident.status !== 'open') return incident;
        return {
          ...incident,
          status: 'acknowledged',
          acknowledgedBy: acknowledgement.acknowledgedBy ?? null,
          acknowledgedAt: acknowledgement.acknowledgedAt ?? null,
        };
      }),
      ...state.incidents
        .filter((incident) => !realIds.has(incident.id))
        .map((incident) => ({ fixAgentStatus: 'unknown', ...incident })),
    ];
  };
  // Failed sign-in and step-up attempts lock for fifteen minutes
  // after ten failures inside one fifteen minute window, then the
  // lock expires on its own. Failures older than that window stop
  // counting, so nine old mistakes and one new mistake do not lock
  // the path. Each entry holds the failure count, the time its
  // window started, and the time the lock ends. An expired lock or
  // an expired failure window is dropped before the next attempt
  // is judged.
  const lockoutRetryMinutes = (failures, key) => {
    const entry = failures.get(key);
    if (!entry) return 0;
    const at = now().getTime();
    if (entry.lockedUntil) {
      const remaining = entry.lockedUntil - at;
      if (remaining <= 0) {
        failures.delete(key);
        return 0;
      }
      return Math.ceil(remaining / 60000);
    }
    if (at - entry.windowStartedAt >= LOCKOUT_MS) failures.delete(key);
    return 0;
  };
  const recordLockoutFailure = (failures, key) => {
    const at = now().getTime();
    let entry = failures.get(key);
    if (!entry || (!entry.lockedUntil && at - entry.windowStartedAt >= LOCKOUT_MS)) {
      entry = { count: 0, windowStartedAt: at, lockedUntil: null };
    }
    entry.count += 1;
    if (entry.count >= LOCKOUT_FAILURE_LIMIT) {
      entry.lockedUntil = at + LOCKOUT_MS;
    }
    failures.set(key, entry);
    persistLockouts();
  };
  const clearLockoutFailures = (failures, key) => {
    if (failures.delete(key)) persistLockouts();
  };
  const password = env.ADMIN_UI_LOCAL_PASSWORD;
  let passwordHash = env.ADMIN_UI_LOCAL_PASSWORD_HASH
    ? parsePasswordHash(env.ADMIN_UI_LOCAL_PASSWORD_HASH) : null;
  if (env.ADMIN_UI_LOCAL_PASSWORD_HASH && !passwordHash) {
    throw new Error('ADMIN_UI_LOCAL_PASSWORD_HASH is malformed: boot refused, fix the hash and restart');
  }
  if (password && passwordHash) {
    throw new Error('Set only one of ADMIN_UI_LOCAL_PASSWORD_HASH or ADMIN_UI_LOCAL_PASSWORD, not both');
  }
  // First-run setup: with no env hash and no plaintext, the hash file
  // in the state dir is the credential. A malformed file fails closed
  // at boot and never reopens setup. No file at all means setup-only
  // mode: the set-password panel, and every API route still refuses
  // anonymous callers. The server binds 127.0.0.1 only.
  const stateDir = env.GOAT_ADMIN_STATE_DIR
    || join(homedir(), '.local', 'state', 'goat-admin');
  const hashFile = env.ADMIN_UI_LOCAL_PASSWORD_HASH_FILE
    || join(stateDir, 'admin-password-hash');
  if (!password && !passwordHash && !protectedMode && existsSync(hashFile)) {
    passwordHash = parsePasswordHash(readFileSync(hashFile, 'utf8').trim());
    if (!passwordHash) {
      throw new Error('admin password hash file is malformed: boot refused, fix or remove the hash file and restart');
    }
  }
  // Per account credentials. Hashes and TOTP secrets arrive only
  // through secure configuration, keyed by username. A configured
  // per account hash replaces the shared secret for that account,
  // so one shared password can no longer select every role. The
  // shared plaintext form stays a named local test blocker. The
  // shared hash form is the owner credential only. MFA enrolment
  // itself is a secure capture step for the account holder; an
  // unenrolled account reads as a blocker, never as enrolled.
  const parseSecretMap = (value, label) => {
    if (!value) return {};
    try {
      const parsed = JSON.parse(value);
      if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) throw new Error('shape');
      return parsed;
    } catch { throw new Error(`${label} is malformed: boot refused`); }
  };
  const accountPasswordHashes = Object.fromEntries(Object.entries(
    parseSecretMap(env.ADMIN_UI_ACCOUNT_PASSWORD_HASHES,
      'ADMIN_UI_ACCOUNT_PASSWORD_HASHES')).map(([username, hash]) => {
      const parsed = parsePasswordHash(hash);
      if (!parsed) throw new Error('ADMIN_UI_ACCOUNT_PASSWORD_HASHES holds a malformed hash: boot refused');
      return [username.trim().toLowerCase(), parsed];
    }));
  const accountTotpSecrets = Object.fromEntries(Object.entries(
    parseSecretMap(env.ADMIN_UI_ACCOUNT_TOTP_SECRETS,
      'ADMIN_UI_ACCOUNT_TOTP_SECRETS'))
    .map(([username, secret]) => [username.trim().toLowerCase(), String(secret)]));
  let setupRequired = !password && !passwordHash
    && !Object.keys(accountPasswordHashes).length;
  if (protectedMode && password) {
    throw new Error('deployed admin refuses the shared placeholder password: '
      + 'use per account credential hashes and second factor enrolment');
  }
  if (protectedMode && setupRequired) {
    throw new Error('deployed admin has no credential configured: '
      + 'the placeholder first run setup panel is unreachable deployed');
  }
  // Identity comes from the running artefact, never the caller.
  // buildIdentityRoot is a test seam only. A seam root reports a
  // seam-named source and can never bind, even if a caller sets it.
  const buildIdentity = resolveBuildIdentity({ env, ...(buildIdentityRoot ? { rootDir: buildIdentityRoot, seam: true } : {}) });
  const buildId = buildIdentity.buildId;

  const json = (res, code, body) => {
    res.writeHead(code, {
      'content-type': 'application/json', 'cache-control': 'no-store',
      'x-content-type-options': 'nosniff', 'x-frame-options': 'DENY',
      'referrer-policy': 'no-referrer',
    });
    res.end(JSON.stringify(body));
  };
  const readBody = (req) => new Promise((resolve) => {
    let data = '';
    req.on('data', (c) => { data += c; if (data.length > 65536) req.destroy(); });
    req.on('end', () => { try { resolve(JSON.parse(data || '{}')); } catch { resolve(null); } });
    req.on('error', () => resolve(null));
  });
  const bearer = (req) => (req.headers.authorization || '').replace(/^Bearer\s+/i, '') || null;
  // A session is dead when its eight hours are up or when it has
  // sat idle for thirty minutes, whichever comes first.
  const sessionDead = (s, at) => s.expiresAt < at
    || at - s.lastSeenAt >= SESSION_IDLE_MS;
  const sessionFor = (req, { touch = true } = {}) => {
    const token = bearer(req);
    const s = sessions.get(token);
    if (!s) return null;
    const at = now().getTime();
    if (sessionDead(s, at)) {
      // A dead session is removed, not merely refused, so dead
      // tokens never accumulate in memory, and the ending is
      // audited so the log shows why the session stopped.
      sessions.delete(token);
      auditSessionExpired(s, at);
      return null;
    }
    // Real use refreshes the idle clock. The heartbeat passes
    // touch false, because its automatic tick is not a person
    // using the admin and must never keep a session alive alone.
    if (touch) s.lastSeenAt = at;
    return s;
  };
  const verifyHash = (parsed, given) => {
    const derived = parsed.kind === 'pbkdf2'
      ? pbkdf2Sync(String(given || ''), parsed.salt,
        parsed.iterations, parsed.hash.length, 'sha256')
      : scryptSync(String(given || ''), parsed.salt,
        parsed.hash.length, { N: parsed.N, r: parsed.r, p: parsed.p });
    return timingSafeEqual(derived, parsed.hash);
  };
  const verifyTotp = (secret, code, at = now().getTime()) => {
    const given = String(code || '').trim();
    if (!/^\d{6}$/.test(given)) return false;
    const alphabet = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567';
    let bits = '';
    for (const ch of String(secret).replace(/=+$/, '').toUpperCase()) {
      const value = alphabet.indexOf(ch);
      if (value < 0) return false;
      bits += value.toString(2).padStart(5, '0');
    }
    const key = Buffer.from((bits.match(/.{8}/g) || [])
      .map((byte) => parseInt(byte, 2)));
    if (!key.length) return false;
    for (const drift of [-1, 0, 1]) {
      const counter = Buffer.alloc(8);
      counter.writeBigUInt64BE(BigInt(Math.floor(at / 30000) + drift));
      const digest = createHmac('sha1', key).update(counter).digest();
      const offset = digest[digest.length - 1] & 15;
      const expected = String((digest.readUInt32BE(offset) & 0x7fffffff)
        % 1000000).padStart(6, '0');
      if (timingSafeEqual(Buffer.from(given), Buffer.from(expected))) return true;
    }
    return false;
  };
  const credentialStatus = (account) => ({
    mode: accountPasswordHashes[account.username]
      ? 'per_account_password'
      : passwordHash
        ? (isOwner(account.role) ? 'owner_password_hash' : 'not_enrolled_blocker')
        : 'shared_local_password_blocker',
    mfa: accountTotpSecrets[account.username]
      ? 'totp_enrolled' : 'not_enrolled_blocker',
    blocker: accountPasswordHashes[account.username]
      && accountTotpSecrets[account.username] ? null
      : 'per_account_credential_and_mfa_enrolment_required',
  });
  const verifyAccountSecret = (account, given, totp) => {
    if (setupRequired || !account) return false;
    const ownHash = accountPasswordHashes[account.username];
    let passwordOk = false;
    if (ownHash) passwordOk = verifyHash(ownHash, given);
    else if (passwordHash) {
      passwordOk = isOwner(account.role) && verifyHash(passwordHash, given);
    } else if (password) {
      const a = Buffer.from(String(given || ''));
      const b = Buffer.from(password);
      passwordOk = a.length === b.length && timingSafeEqual(a, b);
    }
    if (!passwordOk) return false;
    const secret = accountTotpSecrets[account.username];
    // Deployed, an unenrolled account cannot sign in at all. The
    // owner password hash alone never opens a deployed admin.
    if (protectedMode && !secret) return false;
    return !secret || verifyTotp(secret, totp);
  };
  // Append-only and hash chained. There is no update or delete path, and
  // entries are frozen before they are stored or returned.
  const audit = (session, action, target, reason, detail = {}) => auditLog.append({
    at: now().toISOString(), actor: session.account.id, role: session.account.role,
    action, target,
    reason: reason || (isOwner(session.account.role)
      ? 'Owner unfettered action recorded for audit.' : reason),
    detail,
  });
  // Sign-in, failed sign-in, and sign-out are audited like step-up,
  // so the audit log shows who entered and who tried. The attempted
  // username is recorded, never the password.
  const auditAuth = (action, account, username, reason, detail = {}) => auditLog.append({
    at: now().toISOString(),
    actor: account?.id ?? 'unauthenticated',
    role: account?.role ?? 'none',
    action,
    target: String(username || '').trim().toLowerCase().slice(0, 64) || 'unknown',
    reason,
    detail,
  });
  // A dead session is audited the same way wherever it is found
  // dead, whether a later request, a sign-out, the heartbeat, or
  // the next sign-in discovers it, so the log never shows a
  // session simply vanishing with no reason recorded.
  const auditSessionExpired = (session, at) => auditAuth(
    'auth.session_expired', session.account, session.account.username,
    session.expiresAt < at
      ? 'Session ended at its eight hour limit'
      : 'Session ended after thirty idle minutes',
  );
  // Notification router. Channel tools are injected at deploy
  // through Model Context Protocol with Secure Vault credentials.
  // Until Slack is wired, routing records dead letters by name
  // and never pretends delivery. Restored alerts, receipts, dead
  // letters and quiet queue rows join the same router.
  const notificationTools = env.notificationTools || {};
  notificationRouter = createNotificationRouter({
    registry: notificationRegistry, tools: notificationTools,
    initialState: notificationInitialState,
    now: () => now().getTime() });
  // Sound allowlist is derived on the server from known accounts,
  // role permissions, live grants and sound preference. A caller
  // supplied recipient list is never trusted.
  const soundAllowlist = (section) => Object.values(ACCOUNTS)
    .filter((account) => {
      const preference = seed.soundPreferences?.[account.id] || {};
      if (preference.enabled === false) return false;
      const sections = preference.sections || accountPermissions(account)
        .filter((permission) => permission.endsWith(':view'))
        .map((permission) => permission.split(':')[0]);
      return isOwner(account.role) || sections.includes(section)
        || accountPermissions(account).includes(`${section}:view`);
    })
    .map((account) => ({ id: account.id, role: account.role,
      grants: accessGrants.filter((g) =>
        (g.subject || g.requester) === account.id),
      soundSections: seed.soundPreferences?.[account.id]?.sections
        || [section] }));
  // Sweep status is named in health. A failure is kept as the last
  // failure with its source and time, never swallowed as a silent
  // zero, and never presented as a clean sweep.
  const notificationSweep = {
    intervalMs: null, timerState: 'not_started', runs: 0,
    lastSource: null, lastRunAt: null,
    lastResult: { released: [], escalated: [], deadLettered: [], skipped: null },
    lastFailure: null, failureCount: 0, configError: null,
  };
  const recordSweepFailure = (error, source) => {
    // Health is unauthenticated, so the failure name is a bounded
    // code token only, never an error message carrying a path.
    const code = String(error?.code || error?.name || 'sweep_failed');
    notificationSweep.lastFailure = {
      name: /^[A-Za-z][A-Za-z0-9_]{2,63}$/.test(code)
        ? code : 'sweep_failed',
      at: now().toISOString(), source,
    };
    notificationSweep.failureCount += 1;
  };
  let sweepInFlight = false;
  const sweepNotifications = async (source = 'request') => {
    if (!effectiveRestrictions(godModeRestrictions, now().getTime())
      .alert_routing.enabled) {
      return { released: [], escalated: [], deadLettered: [],
        skipped: 'alert_routing_disabled' };
    }
    // One sweep at a time: a slow tool call must not let the timer
    // and a request escalate or release the same alert twice.
    if (sweepInFlight) {
      return { released: [], escalated: [], deadLettered: [],
        skipped: 'sweep_in_progress' };
    }
    sweepInFlight = true;
    try {
      // Delivery is at least once by design: external delivery
      // happens before the snapshot commit, so a crash in that
      // window replays the same release or escalation after
      // restart. Alerts repeat rather than vanish.
      const released = await notificationRouter.releaseQuietQueue();
      const escalated = await notificationRouter.escalateOverdue();
      const deadLettered = escalated.deadLettered || [];
      // Any release, delivered escalation or dead-lettered escalation
      // changed durable router state and must be persisted. A failure
      // here is named in health and never silent.
      if (released.released.length || escalated.escalated.length
        || deadLettered.length) {
        persistAccess();
      }
      return { released: released.released, escalated: escalated.escalated,
        deadLettered, skipped: null };
    } catch (error) {
      // Named in health, never silent, and never a 500 on a plain
      // console view that only asked to read notifications.
      recordSweepFailure(error, source);
      return { released: [], escalated: [], deadLettered: [],
        skipped: null, failure: notificationSweep.lastFailure.name };
    } finally {
      sweepInFlight = false;
    }
  };
  const runNotificationSweep = async (source) => {
    notificationSweep.runs += 1;
    notificationSweep.lastSource = source;
    notificationSweep.lastRunAt = now().toISOString();
    try {
      const result = await sweepNotifications(source);
      if (result.skipped === 'sweep_in_progress') return result;
      notificationSweep.lastResult = {
        released: [...result.released], escalated: [...result.escalated],
        deadLettered: [...result.deadLettered], skipped: result.skipped,
      };
      return result.failure ? { ...result } : result;
    } catch (error) {
      notificationSweep.lastResult = { released: [], escalated: [],
        deadLettered: [], skipped: null };
      return { released: [], escalated: [], deadLettered: [], skipped: null,
        failure: notificationSweep.lastFailure?.name || String(error) };
    }
  };
  const alertDeniedAttempt = (session, permission) => {
    const section = String(permission || 'access').split(':')[0];
    if (!effectiveRestrictions(godModeRestrictions, now().getTime())
      .alert_routing.enabled) return;
    notificationRouter.route({ severity: 'degraded_quality',
      source: 'access-denied', section,
      soundUsers: soundAllowlist(section) })
      .then(() => { try { persistAccess(); } catch { /* named in health */ } })
      .catch(() => {});
  };
  // Herdr manages every worker and reviewer session from the
  // dedicated agents section. The client talks to the local
  // Herdr command line program with argument arrays and no
  // shell. Tests inject a fake client. Production injects the
  // real client only where Herdr is installed and running, and
  // a missing Herdr reads as missing, never as running agents.
  const herdrClient = env.herdrClient || createHerdrClient({
    binary: env.HERDR_BIN || 'herdr',
    session: env.HERDR_SESSION || null, timeoutMs: 8000 });
  // The serial auto-repair queue is durable beside the other admin
  // records. The dispatcher never stops detecting, queueing, and forming
  // tasks. Standalone, Herdr and repair execute themselves. Connected,
  // each task passes to the Paperclip Chief Executive Officer under one
  // execution lease. A corrupt file is named in health and blocks repair
  // mutation. It never resets to an empty queue and hides a detected break.
  const agentRepairPath = adminStorage ? null : env.ADMIN_AGENT_REPAIR_PATH
    || (recordsPath ? join(dirname(recordsPath), 'agent-repair.json') : null);
  const agentRepairStore = createAgentRepairStore({
    path: agentRepairPath, now: () => now().getTime(),
    ...(adminStorage ? {
      initialState: initialAdminState.adminAgentRepair ?? null,
      onChange: markStorageDirty,
      snapshotStatus: adminStorage.mode,
    } : {}),
  });
  // Restart recovery for agent repair. An item left dispatching or
  // running may already have a worker executing it, so it reads
  // unknown after restart and is never freely executable again.
  if (agentRepairStore.status !== 'corrupt') {
    for (const item of agentRepairStore.queue()) {
      if (['dispatching_herdr', 'running'].includes(item.state)) {
        agentRepairStore.updateQueue(item.id, {
          state: 'unknown', outcome: 'unknown_after_restart',
          leaseState: 'unknown_after_restart',
        });
      }
    }
  }
  const repairController = env.repairController || createRepairController({
    now: () => now().getTime(), auditStore: auditLog,
    notifySlack: typeof env.repairSlackNotify === 'function'
      ? env.repairSlackNotify : null,
    connected: env.PAPERCLIP_CONNECTED === '1' || Boolean(env.paperclipHandover),
  });
  let repairExecutionActive = false;
  const agentRepairDay = () => {
    const parts = new Intl.DateTimeFormat('en-CA', {
      timeZone: 'Africa/Lagos', year: 'numeric', month: '2-digit',
      day: '2-digit',
    }).formatToParts(now());
    const value = Object.fromEntries(parts.map((part) => [part.type, part.value]));
    return `${value.year}-${value.month}-${value.day}`;
  };
  const agentDailyScore = () => {
    try {
      return repairDailyScore(auditLog.entries(), { day: agentRepairDay() });
    } catch {
      return { day: agentRepairDay(), timeZone: 'Africa/Lagos',
        detected: null, assigned: null, repaired: null, testsPassed: null,
        refused: null, failed: null, rolledBack: null, escalated: null,
        note: 'Daily repair score is unknown because the audit record could not be read.' };
    }
  };
  const agentRepairUnavailable = (res) => fail(res, 503,
    'agent_repair_store_corrupt', {
      hint: 'The saved agent repair state could not be read. Nothing was changed. Repair the state file, then retry.',
    });
  // Paperclip client and driver config are injected server side only
  // after provisioning and proof. No address or credential is read
  // here, task creation defaults off, and standalone Herdr repair
  // remains as built and remains the default executor.
  const paperclipClient = env.paperclipClient || null;
  const paperclipDriverConfig = env.paperclipDriverConfig || {};
  // An injected mapping store beside snapshot storage would bypass
  // the stored mappings and overwrite them on the first commit, so
  // it refuses at boot exactly as an injected audit store refuses.
  if (adminStorage && env.paperclipMappingStore) {
    throw new Error('admin_storage_paperclip_store_conflict: Paperclip mappings must come from the injected snapshot');
  }
  const paperclipMappingStore = env.paperclipMappingStore
    || createPaperclipMappingStore({
      path: adminStorage ? null
        : env.ADMIN_PAPERCLIP_MAPPINGS_PATH || null,
      ...(adminStorage ? {
        initialState: initialAdminState.adminPaperclipMappings ?? null,
        onChange: markStorageDirty,
        snapshotStatus: adminStorage.mode,
      } : {}),
    });
  const fail = (res, code, error, extra = {}) => json(res, code, { ok: false, error, ...extra });
  const agentDispatchBoard = [];
  // Incident auto-caller. Detectors sweep the joined operations
  // records and raise breaks into one durable serial queue with
  // no operator call. The dispatcher never stops: standalone it
  // passes tasks to the Herdr worker and reviewer build as built,
  // connected it passes formed tasks to the Paperclip Chief
  // Executive Officer through the handover seam. Peter approved
  // building the Model Context Protocol server against a fake
  // Paperclip on 23 December 2026. The fake is proof only, so no
  // handover function and no MCP principal resolver are injected by
  // default, standalone stays the default executor, and connected
  // mode without a seam queues honestly by name. Slack is the only
  // alert channel and sound stays section scoped through the router.
  const incidentNotify = async (note) => {
    if (!effectiveRestrictions(godModeRestrictions, now().getTime())
      .alert_routing.enabled) {
      return { ok: false, delivered: false, error: 'alert_routing_disabled' };
    }
    const routed = await notificationRouter.route({ severity: note.severity,
      source: 'incident-auto-caller', section: 'agents',
      soundUsers: soundAllowlist('agents') });
    try { persistAccess(); } catch { /* named in health */ }
    return routed;
  };
  const incidentQueuePath = adminStorage ? null
    : env.ADMIN_INCIDENT_QUEUE_PATH
    || (recordsPath ? join(dirname(recordsPath), 'incident-queue.json') : null);
  const incidentQueueStore = createIncidentQueueStore({
    path: incidentQueuePath, now: () => now().getTime(),
    ...(adminStorage ? {
      initialState: initialAdminState.adminIncidentQueue ?? null,
      onChange: markStorageDirty,
      snapshotStatus: adminStorage.mode,
    } : {}),
  });
  const incidentDispatcher = createIncidentDispatcher({
    store: incidentQueueStore,
    auditStore: auditLog,
    herdrClient,
    paperclipHandover: env.paperclipHandover || null,
    mode: repairController.effectiveMode() === 'connected'
      ? 'paperclip_connected' : 'standalone',
    cwd: env.HERDR_WORKSPACE_CWD || null,
    claimBarrier: adminStorage
      ? () => flushAdminStorageRef() : null,
    now: () => now().getTime(),
    notify: incidentNotify,
  });
  // Real Model Context Protocol server surface over the same durable
  // queue. Principal resolution is server side only and injected at
  // provisioning after secure capture. By default no resolver exists,
  // so POST /api/mcp refuses every caller and audits the refusal.
  const goatMcpServer = createGoatMcpServer({
    dispatcher: incidentDispatcher,
    repairController,
    auditStore: auditLog,
    herdrClient,
    evaluations: () => buildEvaluations({ now: now().getTime(),
      records: loadEvaluationRecords(defaultDailyRunsDir(env)).records }),
    runNamedTests: typeof env.paperclipRunNamedTests === 'function'
      ? env.paperclipRunNamedTests : null,
    shipDeploy: typeof env.paperclipShipDeploy === 'function'
      ? env.paperclipShipDeploy : null,
    shipDeployPolicy: env.paperclipShipDeployPolicy || 'off',
    notify: incidentNotify,
    cwd: env.HERDR_WORKSPACE_CWD || null,
    now: () => now().getTime(),
  });
  const incidentSnapshot = async () => {
    if (env.incidentSnapshot) return env.incidentSnapshot;
    const operations = buildOperations({
      dailyRunsDir: defaultDailyRunsDir(env), now: now().getTime(),
      deliveryLedgerPath: env.GOAT_DELIVERY_LEDGER_PATH || null,
      backupManifestPath: env.GOAT_BACKUP_MANIFEST_PATH || null,
      injected: { modelReceipts: env.modelReceipts || [] } });
    const run = operations.runs[0] || null;
    const latestDateRuns = run
      ? operations.runs.filter((row) => row.date === run.date) : [];
    const withheldRun = latestDateRuns
      .filter((row) => row.withheld?.open)
      .sort((a, b) => (b.withheld.mtimeMs || 0)
        - (a.withheld.mtimeMs || 0))[0] || null;
    const stageOf = (name) => run?.stages.find((x) => x.name === name) || null;
    const release = stageOf('release_gate');
    const booking = stageOf('booking');
    const deliveryStage = stageOf('delivery');
    const identity = stageOf('identity_matching');
    const acquisition = stageOf('acquisition');
    const accuracy = stageOf('scoring')?.detail?.accuracy || null;
    const deadSources = identity?.detail?.deadSources || [];
    const snapshot = {};
    if (withheldRun) {
      snapshot.withheld = { open: true, date: withheldRun.date,
        causes: withheldRun.withheld.causes,
        ref: `${withheldRun.runId}/${withheldRun.withheld.source}` };
    } else if (release?.state === 'failed') {
      snapshot.gate = { passed: false,
        failedChecks: release.detail?.failingChecks?.length
          ? release.detail.failingChecks : ['release_gate'],
        ref: 'checklist.json' };
    }
    if ((booking?.detail?.failures || 0) > 0) {
      snapshot.bookingJournal = { mismatch: true, ref: 'booking-journal' };
    }
    if ((deliveryStage?.detail?.failures || 0) > 0) {
      snapshot.delivery = {
        expected: (deliveryStage.detail.receipts || 0)
          + deliveryStage.detail.failures,
        receipts: deliveryStage.detail.receipts || 0,
        missingRefs: ['delivery-ledger'] };
    }
    if (deadSources.length) {
      snapshot.vendor = { errors: deadSources.length, threshold: 0,
        name: 'data-sources', ref: 'producer_health.json' };
    }
    const oddsShare = acquisition?.detail?.oddsPresentShare;
    if (typeof oddsShare === 'number' && oddsShare < 0.25) {
      snapshot.coverage = { share: oddsShare, floor: 0.25,
        ref: 'coverage.json' };
    }
    const capped = (env.modelReceipts || []).some((r) =>
      /cap|timeout/i.test(String(r?.fallbackReason || r?.error || '')));
    if (capped) snapshot.model = { capped: true, ref: 'model-receipts' };
    if (accuracy && (accuracy.decidedLegs || 0) >= 20
      && typeof accuracy.hitRate === 'number'
      && typeof accuracy.claimedConfidence === 'number') {
      const norm = (v) => (v > 1 ? v / 100 : v);
      if (norm(accuracy.hitRate) < norm(accuracy.claimedConfidence) - 0.25) {
        snapshot.scoring = { anomaly: true,
          detail: 'hit rate far below claimed confidence on settled legs',
          ref: 'scoring-artifact' };
      }
    }
    if (env.GOAT_PREFLIGHT_PATH && existsSync(env.GOAT_PREFLIGHT_PATH)) {
      try {
        const preflight = JSON.parse(
          readFileSync(env.GOAT_PREFLIGHT_PATH, 'utf8'));
        if (preflight && preflight.ok === false) {
          snapshot.preflight = { ok: false, ref: 'preflight-record' };
        }
      } catch { snapshot.preflight = { ok: false, ref: 'preflight-record' }; }
    }
    if (env.GOAT_SEQUENCER_HEARTBEAT_PATH) {
      let alive = false;
      try {
        alive = now().getTime()
          - statSync(env.GOAT_SEQUENCER_HEARTBEAT_PATH).mtimeMs < 15 * 60000;
      } catch { alive = false; }
      if (!alive) {
        snapshot.sequencer = { alive: false, ref: 'sequencer-heartbeat' };
      }
    }
    if (env.GOAT_PUBLIC_HEALTH_URL) {
      let ok = false;
      try {
        const probe = await fetch(env.GOAT_PUBLIC_HEALTH_URL,
          { signal: AbortSignal.timeout(3000) });
        ok = probe.ok;
      } catch { ok = false; }
      snapshot.healthPorts = [{ port: env.GOAT_PUBLIC_HEALTH_PORT || 8788,
        ok, ref: 'public-health' }];
    }
    return snapshot;
  };
  const sweepIncidents = async () => {
    const snapshot = await incidentSnapshot();
    const result = await incidentDispatcher.sweep(snapshot);
    await incidentDispatcher.tick();
    return result;
  };
  const incidentSweepMs = Number(env.ADMIN_INCIDENT_SWEEP_MS) || 0;
  if (incidentSweepMs > 0) {
    const timer = setInterval(() => {
      sweepIncidents().catch(() => {});
    }, incidentSweepMs);
    timer.unref?.();
  }
  // Autonomous operations phase one, operations core only. The
  // morning sweep reads joined God Mode records and forms
  // deduplicated tasks, the analytics quality note, documentation
  // tasks and the daily digest record. It executes nothing itself:
  // repair execution stays the Herdr and Repair dual mode above,
  // and the Chief Executive Officer seam is the merged Paperclip
  // seam, prepared only until provisioning proof passes. Board
  // windows and high load pause the sweep by name inside the
  // module, so agent work never competes with board production.
  const autonomousOpsPath = adminStorage ? null
    : env.ADMIN_AUTONOMOUS_OPS_PATH
    || (recordsPath ? join(dirname(recordsPath),
      'autonomous-operations.json') : null);
  const autonomousStore = createAutonomousTaskStore({
    path: autonomousOpsPath, now: () => now().getTime(),
    ...(adminStorage ? {
      initialState: initialAdminState.adminAutonomousOps ?? null,
      onChange: markStorageDirty,
      snapshotStatus: adminStorage.mode,
    } : {}),
  });
  const adminUiDir = dirname(fileURLToPath(import.meta.url));
  const readLocalText = (path) => {
    try { return readFileSync(path, 'utf8'); } catch { return null; }
  };
  const autonomousInput = () => {
    if (env.autonomousSweepInput) return env.autonomousSweepInput;
    const operations = buildOperations({
      dailyRunsDir: defaultDailyRunsDir(env), now: now().getTime(),
      deliveryLedgerPath: env.GOAT_DELIVERY_LEDGER_PATH || null,
      backupManifestPath: env.GOAT_BACKUP_MANIFEST_PATH || null,
      injected: { modelReceipts: env.modelReceipts || [],
        tokenPass: env.tokenPass || null } });
    let realSupport = [];
    try { realSupport = realSupportItems(); } catch { realSupport = []; }
    const readme = readLocalText(join(adminUiDir, 'README.md'));
    let advisories = env.securityAdvisories ?? null;
    if (advisories === null && env.GOAT_SECURITY_ADVISORIES_PATH) {
      try {
        const parsed = JSON.parse(readFileSync(
          env.GOAT_SECURITY_ADVISORIES_PATH, 'utf8'));
        advisories = Array.isArray(parsed) ? parsed : null;
      } catch { advisories = null; }
    }
    return {
      now: now().getTime(),
      load1m: typeof env.autonomousLoad1m === 'number'
        ? env.autonomousLoad1m : loadavg()[0],
      operations,
      // Reference, tag, status and age only. Subscriber identity
      // and free text never enter the sweep.
      supportCases: [...state.supportQueue, ...realSupport].map(
        (item) => ({ reference: item.reference || item.id,
          tag: item.tag || item.kind || 'general',
          status: item.status, createdAt: item.createdAt })),
      incidentQueue: incidentDispatcher.queue(),
      manifests: [
        { ref: 'app/admin-ui/package.json', kind: 'npm',
          text: readLocalText(join(adminUiDir, 'package.json')) },
        { ref: 'app/package.json', kind: 'npm',
          text: readLocalText(join(adminUiDir, '..', 'package.json')) },
        { ref: 'requirements.txt', kind: 'python',
          text: readLocalText(join(adminUiDir, '..', '..',
            'requirements.txt')) },
      ],
      advisories,
      docChecks: ROUTES
        .filter((route) => route.path.startsWith('/api/operations')
          || route.path === '/api/home')
        .map((route) => ({ behaviour: `${route.method} ${route.path}`,
          marker: route.path, docRef: 'app/admin-ui/README.md',
          docText: readme })),
      spend: { tokenPass: operations.internal.tokenPass,
        vendorFeed: state.costFeed.length ? state.costFeed : null },
      blockedOnPeter: env.blockedOnPeter || [],
      proposedActions: env.proposedActions || [],
      paperclip: { configured: env.PAPERCLIP_CONNECTED === '1' },
    };
  };
  // Peter timing, 23 December 2026: routine morning sweep at
  // 06:30 Nigerian time after board delivery, daily digest at
  // 20:00 Nigerian time after scoring. Board-blocking incidents
  // raise immediately at any hour through the incident
  // auto-caller above and never wait for this routine timer. The
  // timer checks once a minute and each slot runs once per
  // Nigerian calendar day. Digest numbers are final after
  // scoring and an unscored board is named unscored.
  if (env.ADMIN_AUTONOMOUS_SCHEDULE === '1') {
    const autonomousTimer = setInterval(() => {
      try {
        const slot = autonomousSlotDue(now().getTime(),
          autonomousStore.lastSweep());
        if (!slot) return;
        runAutonomousSweep({ store: autonomousStore,
          auditStore: auditLog, ...autonomousInput(), slot });
      } catch { /* corrupt store is named in health */ }
    }, 60000);
    autonomousTimer.unref?.();
  }
  // A written reason is text a person typed: no coercion of objects,
  // arrays, numbers or booleans, and zero-width format characters alone
  // are blank. Same rule the liveproof guard enforces, so the direct
  // admin surface cannot be used to bypass it.
  const writtenReason = (value) => (typeof value === 'string'
    ? value.replace(/\p{Cf}/gu, '').trim() : '');

  // Gate helper. Returns the session, or sends the error and returns null.
  // Order matters: auth, then role, then step-up, then reason. Every
  // non-owner mutation needs a non-empty reason and writes an audit
  // entry. The owner bypasses role, permission, step-up, and reason
  // gates, and the audit entry still records the owner action.
  const routeFor = (req) => {
    const pathname = new URL(req.url, 'http://localhost').pathname;
    return ROUTES.find((route) => route.method === req.method
      && route.path.split('/').length === pathname.split('/').length
      && route.path.split('/').every((part, i) =>
        part.startsWith(':') || part === pathname.split('/')[i])) || null;
  };
  function gate(req, res, { minRole = 'viewer', stepUp = false, reason = null, mutation = false, touch = true, permission = null, purpose = null, caseReference = null } = {}) {
    const session = sessionFor(req, { touch });
    if (!session) { fail(res, 401, 'auth_required', { hint: 'Sign in with a local placeholder account.' }); return null; }
    const owner = isOwner(session.account.role);
    const route = routeFor(req);
    // Every route in the manifest declares a permission, and the
    // gate derives it from the manifest when a handler does not
    // name one. A handler cannot forget its way past the check.
    const neededPermission = permission || route?.permission || null;
    const recordDenied = (need, error) => {
      deniedAttempts.push({ at: now().toISOString(),
        actor: session.account.id, role: session.account.role,
        need, permission: neededPermission, error });
      try { persistAccess(); } catch { /* health names corrupt store */ }
      try {
        audit(session, 'access.denied', neededPermission || need,
          'Denied attempt recorded and alerted', { need, error });
      } catch { /* corrupt audit store is named by mutation gate */ }
      alertDeniedAttempt(session, neededPermission || 'access:view');
    };
    if (!owner && RANK[session.account.role] < RANK[minRole]) {
      recordDenied(minRole, 'role_too_low');
      fail(res, 403, 'forbidden', { need: minRole, have: session.account.role });
      return null;
    }
    if (!owner && neededPermission) {
      const [section, action] = neededPermission.split(':');
      const check = checkPermission({ role: session.account.role,
        grants: accessGrants.filter((g) => (g.subject || g.requester) === session.account.id),
        section, action, purpose, caseReference,
        steppedUpAt: session.steppedUpAt, now: now().getTime() });
      if (!check.ok) {
        recordDenied(neededPermission, check.error);
        fail(res, 403, check.error === 'step_up_required'
          ? 'step_up_required' : 'forbidden',
        { need: neededPermission, have: session.account.role,
          permissionError: check.error });
        return null;
      }
    }
    if (!owner && stepUp && (!session.steppedUpAt || now().getTime() - session.steppedUpAt > STEP_UP_WINDOW_MS)) {
      fail(res, 403, 'step_up_required', { hint: 'Confirm your own account password and enrolled MFA code again, then retry within 5 minutes.' });
      return null;
    }
    if (!owner && mutation && !writtenReason(reason)) {
      fail(res, 422, 'reason_required', { hint: 'Every privileged action needs a written reason. It is stored in the audit log.' });
      return null;
    }
    if (mutation && accessStatus === 'corrupt') {
      fail(res, 503, 'access_store_corrupt', { hint: 'Access store failed verification. Mutations are blocked until it is repaired.' });
      return null;
    }
    // Fail closed before any state changes: a corrupt or tampered audit
    // log blocks mutations, so no privileged action runs unaudited.
    let auditOk = true;
    try { auditOk = auditLog.verify().ok; } catch { auditOk = false; }
    if (mutation && !auditOk) {
      fail(res, 503, 'audit_store_corrupt', { hint: 'Audit log failed verification. Mutations are blocked until it is repaired.' });
      return null;
    }
    // Every human data view is audited before fields are shown.
    // The heartbeat has no manifest route and never audits a tick.
    if (req.method === 'GET' && route && !req._godModeViewAudited) {
      req._godModeViewAudited = true;
      try {
        audit(session, 'route.view', route.path,
          'Viewed admin section with identity hidden unless owner',
          { permission: neededPermission,
            identityHidden: !owner });
      } catch {
        fail(res, 503, 'audit_store_corrupt', { hint: 'Audit log failed verification. Views are blocked until it is repaired.' });
        return null;
      }
    }
    return session;
  }
  // Identity masking on the server. Non-owner payloads mask direct
  // identifiers and email or phone patterns inside text, whatever
  // the client does. The owner sees the record, audited. An
  // identity visibility toggle never unmasks a list view, because
  // list views carry no purpose and case reference.
  const IDENTITY_KEYS = new Set(['email', 'displayName', 'legalName',
    'fullName', 'name', 'phone', 'phoneNumber', 'whatsapp', 'address',
    'dateOfBirth', 'dob', 'nationalId', 'bvn', 'nin']);
  const maskText = (value) => String(value)
    .replace(/[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}/gi, 'hidden@example.invalid')
    .replace(/\+?\d[\d\s-]{8,}\d/g, 'hidden');
  const maskIdentity = (value, session) => {
    if (isOwner(session?.account?.role)) return value;
    if (Array.isArray(value)) return value.map((item) => maskIdentity(item, session));
    if (!value || typeof value !== 'object') return value;
    const TEXT_KEYS = new Set(['title', 'text', 'draft', 'summary',
      'message', 'body', 'note']);
    return Object.fromEntries(Object.entries(value).map(([key, item]) => [
      key, IDENTITY_KEYS.has(key) && item !== null && item !== undefined
        ? 'hidden'
        : TEXT_KEYS.has(key) && typeof item === 'string'
          ? maskText(item) : maskIdentity(item, session)]));
  };
  const publicAlert = (alert) => {
    if (!alert || typeof alert !== 'object') return alert;
    const { soundUsers, detail, ...rest } = alert;
    return { ...rest, title: fixedAlertTitle(alert.severity), detail: null };
  };

  const find = (listName, id) => state[listName].find((x) => x.id === id);

  // CP-18 join: the public app stores user support threads in the
  // local db file, and the supervisor exports GOAT_LOCAL_DB to both
  // processes. When it is set, this queue reads those real threads
  // and an owner-approved send appends the staff reply into the
  // user thread. Unset, the queue holds placeholders only and says
  // it is not joined. A corrupt store fails closed with 503, never
  // an empty queue claim. Each write re-reads the file first and
  // writes it back whole, so other collections are not clobbered;
  // the database adapter replaces this file seam at deploy.
  const supportStorePath = adminStorage ? null : env.GOAT_LOCAL_DB ? (() => {
    const canonical = (candidate) => {
      try { return realpathSync(candidate); } catch { /* may not exist yet */ }
      try {
        if (lstatSync(candidate).isSymbolicLink()) {
          return canonical(resolve(dirname(resolve(candidate)),
            readlinkSync(candidate)));
        }
      } catch { /* not a link */ }
      try {
        return join(realpathSync(dirname(resolve(candidate))), basename(candidate));
      } catch { return resolve(candidate); }
    };
    return canonical(env.GOAT_LOCAL_DB);
  })() : null;
  class SupportStoreCorrupt extends Error {}
  // A same-field race between the admin read and the admin write is
  // an explicit conflict refusal, never a silent overwrite. The
  // handler maps this to a plain 409 the operator can retry after
  // reloading, and the file keeps the newer writer copy untouched.
  class SupportStoreConflict extends Error {
    constructor(recordId, fields) {
      super(`support store conflict on ${recordId}: ${fields.join(', ')}`);
      this.code = 'support_store_conflict';
      this.recordId = recordId;
      this.fields = fields;
    }
  }
  const canonicalJson = (value) => {
    if (Array.isArray(value)) return `[${value.map(canonicalJson).join(',')}]`;
    if (value && typeof value === 'object') {
      return `{${Object.keys(value).sort()
        .map((key) => `${JSON.stringify(key)}:${canonicalJson(value[key])}`).join(',')}}`;
    }
    return JSON.stringify(value);
  };
  const sameJson = (a, b) => canonicalJson(a) === canonicalJson(b);
  // Three-way field merge for one changed record. Base is the copy
  // admin read, admin is the mutated copy, fresh is what is on disk
  // under the save lock. A field only admin changed takes the admin
  // value. A field only the public app changed keeps the fresh
  // value. A field both changed to different values refuses the
  // whole write, except the updated time freshness marker, where
  // the later plausible time is the truthful merge. Decision times
  // such as the moderation time are facts and refuse on a race. A
  // record the public app deleted while admin worked refuses too,
  // so a delete is never resurrected, and a record recreated under
  // the same identifier for a different identity refuses as well.
  const mergeChangedRecord = (base, admin, fresh) => {
    if (!fresh) {
      if (base) throw new SupportStoreConflict(admin.id, ['record_deleted']);
      return admin;
    }
    if (base) {
      const identityFields = ['userId', 'reference', 'createdAt', 'submitterId']
        .filter((key) => key in base && !sameJson(fresh[key], base[key]));
      if (identityFields.length) {
        throw new SupportStoreConflict(admin.id, identityFields);
      }
    }
    if (base && sameJson(fresh, base)) return admin;
    if (!base) {
      if (sameJson(fresh, admin)) return fresh;
      const fields = [...new Set([...Object.keys(fresh), ...Object.keys(admin)])]
        .filter((key) => !sameJson(fresh[key], admin[key]));
      throw new SupportStoreConflict(admin.id, fields);
    }
    const merged = { ...fresh };
    const conflicts = [];
    for (const key of new Set([...Object.keys(base), ...Object.keys(admin)])) {
      if (sameJson(admin[key], base[key])) continue;
      if (sameJson(fresh[key], base[key]) || sameJson(fresh[key], admin[key])) {
        if (key in admin) merged[key] = admin[key];
        else delete merged[key];
        continue;
      }
      const adminTime = Date.parse(admin[key]);
      const freshTime = Date.parse(fresh[key]);
      const plausible = (time) => Number.isFinite(time)
        && time <= Date.now() + 5 * 60 * 1000;
      if (key === 'updatedAt' && plausible(adminTime) && plausible(freshTime)) {
        merged[key] = adminTime >= freshTime ? admin[key] : fresh[key];
        continue;
      }
      conflicts.push(key);
    }
    if (conflicts.length) throw new SupportStoreConflict(admin.id, conflicts);
    return merged;
  };
  const readSupportStore = () => {
    if (adminStorage) {
      const data = joinedLocalDb;
      if (!data || typeof data !== 'object' || Array.isArray(data)
        || (data.supportThreads !== undefined && !Array.isArray(data.supportThreads)))
        throw new SupportStoreCorrupt('support store shape is wrong');
      data.supportThreads = data.supportThreads || [];
      return { data, threads: data.supportThreads };
    }
    if (!existsSync(supportStorePath)) return { data: {}, threads: [] };
    let data;
    try { data = JSON.parse(readFileSync(supportStorePath, 'utf8')); }
    catch { throw new SupportStoreCorrupt('support store is not readable JSON'); }
    if (!data || typeof data !== 'object' || Array.isArray(data)
      || (data.supportThreads !== undefined && !Array.isArray(data.supportThreads)))
      throw new SupportStoreCorrupt('support store shape is wrong');
    data.supportThreads = data.supportThreads || [];
    return { data, threads: data.supportThreads };
  };
  const writeSupportStore = (data, changedIds = null, baseData = null, collection = null) => {
    if (adminStorage) {
      if (data !== joinedLocalDb) {
        for (const key of Object.keys(joinedLocalDb)) delete joinedLocalDb[key];
        Object.assign(joinedLocalDb, structuredClone(data));
      }
      markStorageDirty();
      return;
    }
    // No changed record list, no base copy to merge against, or no
    // named target collection means the write cannot prove it is
    // not overwriting a newer public app update. Refuse explicitly
    // instead of guessing. The merge touches the target collection
    // only, so the same identifier in another collection can
    // neither block nor enter this write.
    if (!Array.isArray(changedIds) || !changedIds.length || !baseData
      || !['supportThreads', 'codeHubEntries', 'challengeEntries', 'costFeed'].includes(collection)) {
      throw new SupportStoreConflict('unknown', ['missing_merge_base']);
    }
    mkdirSync(dirname(supportStorePath), { recursive: true });
    // Same short save lock the public app takes on every local
    // database save. Under the lock, re-read the fresh file and
    // replace only the collections admin mutates, so a referral
    // settlement or account write that landed after the admin read
    // is never overwritten by an older whole file copy.
    const lockPath = `${supportStorePath}.save.lock`;
    const token = randomBytes(16).toString('hex');
    const deadline = Date.now() + 2000;
    for (;;) {
      try {
        const fd = openSync(lockPath, 'wx', 0o600);
        try {
          writeSync(fd, JSON.stringify({ pid: process.pid, hostname: hostname(),
            token, createdAt: new Date().toISOString() }));
          fsyncSync(fd);
        } finally { closeSync(fd); }
        break;
      } catch (e) {
        if (e.code !== 'EEXIST') throw e;
        let ageMs = 0;
        let owner = null;
        try {
          owner = JSON.parse(readFileSync(lockPath, 'utf8'));
          ageMs = Date.now() - statSync(lockPath).mtimeMs;
        } catch { /* gone or malformed */ }
        const ownerPid = Number(owner?.pid);
        let ownerAlive = false;
        if (owner?.hostname === hostname() && Number.isInteger(ownerPid)
          && ownerPid > 0 && ownerPid !== process.pid) {
          try { process.kill(ownerPid, 0); ownerAlive = true; }
          catch (err) { ownerAlive = err.code === 'EPERM'; }
        }
        if (ageMs > 10000 && !ownerAlive
          && !(ownerPid === process.pid && ageMs <= 30000)) {
          const stalePath = `${lockPath}.stale-${token}`;
          try {
            renameSync(lockPath, stalePath);
            const moved = JSON.parse(readFileSync(stalePath, 'utf8'));
            let movedAgeMs = Infinity;
      try { movedAgeMs = Date.now() - statSync(stalePath).mtimeMs; } catch { /* gone */ }
      if ((owner?.token && moved?.token !== owner.token)
        || (!moved?.token && movedAgeMs <= 10000)) {
              try { linkSync(stalePath, lockPath); } catch { /* another owner won */ }
            }
            try { unlinkSync(stalePath); } catch { /* gone */ }
            continue;
          } catch { /* another contender won */ }
        }
        if (Date.now() >= deadline) {
          const err = new Error('local_db_locked: another writer owns the local database save lock');
          err.code = 'local_db_locked';
          throw err;
        }
        Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 10);
      }
    }
    try {
      let fresh = {};
      if (existsSync(supportStorePath)) {
        try { fresh = JSON.parse(readFileSync(supportStorePath, 'utf8')); }
        catch { throw new SupportStoreCorrupt('support store is not readable JSON'); }
        if (!fresh || typeof fresh !== 'object' || Array.isArray(fresh)) {
          throw new SupportStoreCorrupt('support store shape is wrong');
        }
      }
      // A present collection with a corrupt shape fails the whole
      // write closed. It is never reset to an empty list, and the
      // neighbouring collections are preserved exactly as found.
      for (const key of ['supportThreads', 'codeHubEntries', 'challengeEntries']) {
        if (fresh[key] !== undefined && !Array.isArray(fresh[key])) {
          throw new SupportStoreCorrupt(`support store ${key} shape is wrong`);
        }
      }
      if (!Array.isArray(data[collection])) {
        throw new SupportStoreCorrupt(`support store ${collection} shape is wrong`);
      }
      if (collection === 'costFeed') {
        fresh.costFeed = structuredClone(data.costFeed);
        fresh.costFeedUpdatedAt = data.costFeedUpdatedAt;
      }
      const merged = Array.isArray(fresh[collection]) ? [...fresh[collection]] : [];
      const countById = (rows, id) => (Array.isArray(rows)
        ? rows.filter((row) => row?.id === id).length : 0);
      for (const record of data[collection]) {
        if (!changedIds.includes(record?.id)) continue;
        // A duplicate identifier in any copy makes the merge target
        // ambiguous. Refuse instead of hybridising two records.
        if (countById(data[collection], record.id) > 1
          || countById(baseData[collection], record.id) > 1
          || countById(merged, record.id) > 1) {
          throw new SupportStoreConflict(record.id, ['duplicate_record_id']);
        }
        const base = Array.isArray(baseData[collection])
          ? baseData[collection].find((row) => row?.id === record.id) : undefined;
        const index = merged.findIndex((row) => row?.id === record.id);
        const mergedRecord = mergeChangedRecord(
          base, record, index >= 0 ? merged[index] : undefined);
        if (index >= 0) merged[index] = mergedRecord;
        else merged.push(mergedRecord);
      }
      if (collection !== 'costFeed') fresh[collection] = merged;
      const tmp = `${supportStorePath}.admin-${process.pid}.tmp`;
      writeFileSync(tmp, JSON.stringify(fresh, null, 2));
      let lockOwner = null;
      try { lockOwner = JSON.parse(readFileSync(lockPath, 'utf8')); } catch { /* lost */ }
      let hardlinked = false;
      try { hardlinked = statSync(supportStorePath).nlink > 1; } catch { /* new file */ }
      if (hardlinked) {
        try { unlinkSync(tmp); } catch { /* gone */ }
        const err = new Error('store_hardlinked: the local database file has an extra link');
        err.code = 'store_hardlinked';
        throw err;
      }
      if (lockOwner?.token !== token) {
        try { unlinkSync(tmp); } catch { /* gone */ }
        const err = new Error('local_db_locked: another writer owns the local database save lock');
        err.code = 'local_db_locked';
        throw err;
      }
      renameSync(tmp, supportStorePath);
    } finally {
      try {
        const owner = JSON.parse(readFileSync(lockPath, 'utf8'));
        if (owner.token === token) unlinkSync(lockPath);
      } catch { /* missing or replaced lock is not ours */ }
    }
  };
  // Referenced user threads join the queue, and so do cancellation
  // records. New cancellations open as referenced threads in the
  // public app. Bare ones written before that carry no reference or
  // message: they show as pending cancellation requests here and
  // gain a thread shape on the first staff action (persist below),
  // so a reply can land where the user can read it. Unreferenced
  // records of any other kind stay out.
  const isQueueThread = (t) => Boolean(t?.id && (t.reference || t.kind === 'cancellation'));
  const threadItem = (t) => ({
    id: t.id, reference: t.reference || null,
    title: t.summary || (t.kind === 'cancellation' ? 'Cancellation request' : null),
    tag: t.tag || (t.kind === 'cancellation' ? 'account' : null),
    kind: t.kind || null,
    status: t.queueStatus || (t.status === 'pending_support' ? 'pending' : t.status),
    draft: t.staffDraft || null,
    approvedByRole: t.approvedByRole || null, source: 'user_thread',
    userId: t.userId, messages: t.messages || [],
    createdAt: t.createdAt, updatedAt: t.updatedAt,
  });
  const realSupportItems = () => (adminStorage || supportStorePath
    ? readSupportStore().threads.filter(isQueueThread).map(threadItem).reverse()
    : []);
  // B24 join: real Code Hub entries from the same shared store, with
  // report and decision history as detail. Reporter ids stay out of
  // the queue view; reasons and times are what moderation needs.
  const codeHubItem = (e) => ({
    id: e.id, title: `${e.code} at ${e.bookmaker}`, bookmaker: e.bookmaker,
    status: e.moderation === 'approved' ? 'approved'
      : e.moderation === 'rejected' ? 'rejected' : 'pending',
    source: 'code_hub_entry', createdAt: e.createdAt,
    detail: {
      code: e.code, bookmaker: e.bookmaker, category: e.category,
      legs: e.legs ?? null, totalOdds: e.totalOdds ?? null,
      submitterId: e.submitterId, entryStatus: e.status,
      reportCount: e.reportCount || 0,
      reports: (e.reports || []).map((r) => ({
        reason: r.reason, reportedAt: r.reportedAt, active: Boolean(r.active) })),
      moderationHistory: (e.moderationHistory || []).map((h) => ({ ...h })),
    },
  });
  const readCodeHubEntries = () => {
    if (!adminStorage && !supportStorePath) return { data: null, entries: [] };
    const { data } = readSupportStore();
    if (data.codeHubEntries !== undefined && !Array.isArray(data.codeHubEntries))
      throw new SupportStoreCorrupt('code hub store shape is wrong');
    data.codeHubEntries = data.codeHubEntries || [];
    return { data, entries: data.codeHubEntries };
  };
  const realCodeHubItems = () => readCodeHubEntries().entries
    .filter((e) => e?.id && e?.code).map(codeHubItem).reverse();
  // B39 join: real Challenge entries from the same shared store,
  // with legs and decision history as detail. The queue status is
  // the moderation state; settlement status stays in detail.
  const challengeItem = (e) => ({
    id: e.id, title: `${e.category} entry at ${e.totalOdds} odds`,
    status: e.moderation === 'approved' ? 'approved'
      : e.moderation === 'rejected' ? 'rejected' : 'pending',
    source: 'challenge_entry', createdAt: e.submittedAt,
    detail: {
      userId: e.userId, tier: e.tier, practice: Boolean(e.practice),
      category: e.category, totalOdds: e.totalOdds,
      legs: (e.legs || []).map((l) => ({ ...l })),
      submittedAt: e.submittedAt, periods: e.periods || null,
      entryStatus: e.status, settledAt: e.settledAt ?? null,
      points: e.points ?? 0, effectiveOdds: e.effectiveOdds ?? null,
      legResults: e.legResults ?? null, settlement: e.settlement ?? null,
      moderationHistory: (e.moderationHistory || []).map((h) => ({ ...h })),
    },
  });
  const readChallengeEntries = () => {
    if (!adminStorage && !supportStorePath) return { data: null, entries: [] };
    const { data } = readSupportStore();
    if (data.challengeEntries !== undefined && !Array.isArray(data.challengeEntries))
      throw new SupportStoreCorrupt('challenge store shape is wrong');
    data.challengeEntries = data.challengeEntries || [];
    return { data, entries: data.challengeEntries };
  };
  const realChallengeItems = () => readChallengeEntries().entries
    .filter((e) => e?.id && e?.category).map(challengeItem).reverse();
  // Resolve a queue id to a mutable item plus a persist step.
  // Placeholder items live in memory; real threads persist to the
  // shared store. Returns null after sending 404 or 503.
  const resolveSupportItem = (res, id) => {
    const placeholder = find('supportQueue', id);
    if (placeholder) return { item: placeholder, thread: null, persist: () => {} };
    if (!adminStorage && !supportStorePath) { fail(res, 404, 'item_not_found'); return null; }
    let store;
    try { store = readSupportStore(); }
    catch { fail(res, 503, 'support_store_corrupt'); return null; }
    const thread = store.threads.find((t) => t.id === id && isQueueThread(t));
    if (!thread) { fail(res, 404, 'item_not_found'); return null; }
    // Base copy for the three-way field merge at persist time. It
    // must be taken before the route mutates the thread.
    const baseData = structuredClone(store.data);
    const item = threadItem(thread);
    const persist = () => {
      // Backfill a bare cancellation record into a thread the user
      // can read and quote, once, on the first staff action.
      if (!thread.reference) {
        const at = Number.isFinite(thread.createdAt)
          ? new Date(thread.createdAt).toISOString() : now().toISOString();
        thread.reference = `SUP-${randomBytes(3).toString('hex').toUpperCase()}`;
        thread.tag = thread.tag || 'account';
        thread.summary = thread.summary
          || 'Cancellation request. Please cancel my plan and confirm here.';
        thread.messages = thread.messages?.length ? thread.messages
          : [{ from: 'user', text: thread.summary, at }];
        if (thread.status === 'pending_support') thread.status = 'pending';
        item.reference = thread.reference;
        item.title = thread.summary;
        item.tag = thread.tag;
        item.messages = thread.messages;
      }
      thread.queueStatus = ['draft_prepared', 'draft_approved', 'draft_rejected']
        .includes(item.status) ? item.status : null;
      thread.staffDraft = item.draft || null;
      thread.approvedBy = item.approvedBy || null;
      thread.approvedByRole = item.approvedByRole || null;
      thread.preparedBy = item.preparedBy || null;
      thread.updatedAt = now().toISOString();
      writeSupportStore(store.data, [thread.id], baseData, 'supportThreads');
    };
    return { item, thread, persist };
  };
  // PR 834 join extensions: one extra reader over the same shared
  // local store with per-collection shape checks, plus allowlist
  // projections for the five account screens. Main's account-records
  // reader stays the source of truth for the joined account rows;
  // these helpers only add fields the PR screens read. One reader,
  // re-read per request, never writes on a read screen.
  const readLocalData = (collections = []) => {
    if (!supportStorePath) return null;
    if (!existsSync(supportStorePath)) return {};
    let data;
    try { data = JSON.parse(readFileSync(supportStorePath, 'utf8')); }
    catch { throw new SupportStoreCorrupt('local store is not readable JSON'); }
    if (!data || typeof data !== 'object' || Array.isArray(data))
      throw new SupportStoreCorrupt('local store shape is wrong');
    for (const name of collections) {
      if (data[name] !== undefined && !Array.isArray(data[name]))
        throw new SupportStoreCorrupt(`local store collection ${name} is not an array`);
    }
    return data;
  };
  const storeColl = (data, name) => (data && Array.isArray(data[name]) ? data[name] : []);
  const wat = (value) => {
    const ms = typeof value === 'number' ? value : new Date(value ?? '').getTime();
    if (!Number.isFinite(ms)) return null;
    return `${new Intl.DateTimeFormat('en-GB', {
      timeZone: 'Africa/Lagos', day: '2-digit', month: 'short', year: 'numeric',
      hour: '2-digit', minute: '2-digit', hour12: false,
    }).format(new Date(ms))} WAT`;
  };
  const isoTime = (value) => {
    const ms = typeof value === 'number' ? value : new Date(value ?? '').getTime();
    return Number.isFinite(ms) ? new Date(ms).toISOString() : null;
  };
  const lagosDay = (ms) => new Date(ms + 3600e3).toISOString().slice(0, 10);
  // Email is whole for the owner only. Every other role, admin and
  // operator included, sees a masked address, keeping main's rule
  // that identity stays masked on the server for every non-owner.
  const maskEmail = (email, role) => {
    if (!email || typeof email !== 'string') return null;
    if (role === 'owner') return email;
    const [local, domain] = email.split('@');
    return domain ? `${(local || '?').slice(0, 1)}***@${domain}` : '***';
  };
  // References are whole for operator and above, masked below, so a
  // granted viewer never sees a whole payment reference.
  const maskReference = (reference, role) => {
    if (!reference || typeof reference !== 'string') return null;
    if ((RANK[role] || 0) >= RANK.operator) return reference;
    return `...${reference.slice(-6)}`;
  };
  // Entitlement state from the record alone: active inside the
  // paid window, Premium grace for 2 days past expiry (D34), then expired.
  const entitlementStateFor = (ent) => {
    if (!ent) return { status: 'none', grace: false, expiresAt: null };
    const expiresMs = typeof ent.expiresAt === 'number'
      ? ent.expiresAt : new Date(ent.expiresAt ?? '').getTime();
    if (ent.status === 'revoked' || ent.revoked === true)
      return { status: 'revoked', grace: false, expiresAt: isoTime(ent.expiresAt) };
    if (!Number.isFinite(expiresMs))
      return { status: 'unknown', grace: false, expiresAt: null };
    const t = now().getTime();
    if (t < expiresMs) return { status: 'active', grace: false, expiresAt: isoTime(expiresMs) };
    if (ent.tier === 'odogwu' && !ent.noGrace && t < expiresMs + 2 * 24 * 3600e3)
      return { status: 'grace', grace: true, expiresAt: isoTime(expiresMs) };
    return { status: 'expired', grace: false, expiresAt: isoTime(expiresMs) };
  };
  const paidUserCount = (data) => {
    if (!data) return null;
    const ids = new Set();
    for (const ent of storeColl(data, 'entitlements')) {
      if (!ent?.userId || !ent.tier || ent.tier === 'free-trial') continue;
      if (entitlementStateFor(ent).status === 'active') ids.add(ent.userId);
    }
    return ids.size;
  };
  const paymentMismatchCount = (records, payments) => {
    const attached = new Set(
      payments.filter((p) => p.mismatchReasons?.length).map((p) => p.id),
    );
    const unattached = records.mismatchQueue
      .filter((m) => !m.reference || !attached.has(m.reference)).length;
    return payments.filter((p) => p.reconciled === false).length + unattached;
  };
  // Account record join: real users, entitlements, and checkouts are
  // read from the public app store and the billing store. The join is
  // read only. The public app does not yet merge account collections
  // on save, so an admin write here could be clobbered by a later
  // public app save. Placeholder records stay labelled and mutable
  // for rehearsal. A corrupt account store fails the account routes
  // closed and makes health counts unknown, never zero.
  const accountRecords = () => adminStorage
    ? loadAccountRecordsFromState({
      localDb: joinedLocalDb,
      paymentsState: joinedPaymentsState,
      nowMs: now().getTime(),
      localSource: adminStorage.mode === 'neon'
        ? 'neon_subscriber_storage' : 'local_development_snapshot',
      paymentsSource: adminStorage.mode === 'neon'
        ? 'neon_subscriber_storage' : 'local_development_snapshot',
      joined: true,
      billingJoined: joinedPaymentsState !== null,
      noteOverride: adminStorage.mode === 'neon'
        ? 'Real account records joined from Neon subscriber storage. Administrator moderation and support writes commit through the same snapshot seam.'
        : 'Local development snapshot only. These account records are not Neon production records.',
    })
    : loadAccountRecords({
      localDbPath: supportStorePath,
      paymentsStorePath: env.GOAT_PAYMENTS_STORE_PATH || null,
      nowMs: now().getTime(),
    });
  const safeAccountRecords = () => {
    try { return accountRecords(); } catch { return null; }
  };
  const seedUserView = (user) => ({
    ...userView(user),
    email: user.email ?? null,
    displayName: user.displayName || '',
    source: 'local_placeholder',
    placeholder: true,
    seededLocal: true,
    readOnly: false,
  });
  // Seeded rehearsal user row for the joined screen: allowlist only
  // and identity masked for every non-owner role.
  const seedUserFor = (user, role) => {
    const view = seedUserView(user);
    return {
      ...view,
      email: maskEmail(view.email, role),
      displayName: role === 'owner' ? view.displayName : (view.displayName ? 'hidden' : view.displayName),
      createdAtWAT: wat(view.createdAt),
    };
  };
  // A local entitlement whose end date has passed is expired,
  // whatever status was stored when it was granted. Real public
  // app and billing entitlements already derive expired from the
  // end date in the account record join, so the local rows beside
  // them must read the same way or the screen shows two rules.
  // A revoked entitlement stays revoked, because revocation is a
  // decision already taken, not a date that passed.
  const entitlementStatus = (entitlement) => (
    entitlement.status === 'active' && entitlement.expiresAt
      && new Date(entitlement.expiresAt).getTime() <= now().getTime()
      ? 'expired' : entitlement.status
  );
  const seedEntitlementView = (entitlement) => ({
    ...entitlement,
    status: entitlementStatus(entitlement),
    source: entitlement.source || 'local_placeholder',
    placeholder: true,
    seededLocal: true,
    readOnly: false,
  });
  const seedPaymentView = (payment) => ({
    ...payment,
    reference: payment.reference ?? payment.id ?? null,
    amountMinor: payment.amountMinor ?? (Number.isFinite(payment.amount) ? Math.round(payment.amount * 100) : null),
    amountNaira: Number.isFinite(payment.amountMinor) ? payment.amountMinor / 100
      : (Number.isFinite(payment.amount) ? payment.amount : null),
    currency: payment.currency || 'NGN',
    createdAtWAT: wat(payment.createdAt),
    source: payment.source || 'local_placeholder',
    placeholder: true,
    seededLocal: true,
    readOnly: false,
  });
  const mergedUsers = (records) => {
    const realIds = new Set(records.users.map((user) => user.id));
    return [...records.users, ...state.users.filter((user) => !realIds.has(user.id)).map(seedUserView)];
  };
  const mergedEntitlements = (records) => {
    const realIds = new Set(records.entitlements.map((entitlement) => entitlement.id));
    return [...records.entitlements,
      ...state.entitlements.filter((entitlement) => !realIds.has(entitlement.id)).map(seedEntitlementView)];
  };
  const mergedPayments = (records) => {
    const realIds = new Set(records.payments.map((payment) => payment.id));
    return [...records.payments,
      ...state.payments.filter((payment) => !realIds.has(payment.id)).map(seedPaymentView)];
  };
  const mergedConsentRecords = (records) => {
    const realIds = new Set(records.consentRecords.map((record) => record.id));
    return [...records.consentRecords,
      ...state.consentRecords.filter((record) => !realIds.has(record.id))
        .map((record) => ({ ...record, source: 'local_placeholder', placeholder: true, readOnly: false }))];
  };
  // A user who self-excluded in the public app is an active
  // self-exclusion whether or not an operator also recorded one
  // here. The public app stores the exclusion as a flag with no end
  // date, so the joined row names that honestly instead of
  // inventing an end date. The joined row is read only, because
  // nobody reverses a self-exclusion early and the public app store
  // is the record that enforces it.
  // An admin exclusion whose end date has passed is expired, whatever
  // status was stored when it started. The harm screen, the shared
  // counts, and the grant block all read this same derived status, so
  // an ended exclusion never keeps counting as active on one screen
  // while the grant path already treats it as over. A public app
  // exclusion carries no end date, so it stays active until the
  // public app itself clears the flag.
  const exclusionView = (x) => ({
    ...x,
    status: x.status === 'active' && x.endsAt
      && new Date(x.endsAt).getTime() <= now().getTime()
      ? 'expired' : x.status,
  });
  const mergedSelfExclusions = (records) => {
    const realExcluded = records.users
      .filter((user) => user.status === 'excluded')
      .map((user) => ({
        id: `public-app-exclusion-${user.id}`,
        userId: user.id,
        status: 'active',
        startedAt: null,
        endsAt: null,
        endDateKnown: false,
        source: 'public_app_store',
        readOnly: true,
      }));
    const realUserIds = new Set(realExcluded.map((x) => x.userId));
    return [...realExcluded,
      ...state.selfExclusions
        .filter((x) => !(x.status === 'active' && realUserIds.has(x.userId)))
        .map((x) => ({ ...exclusionView(x), endDateKnown: true, source: 'admin_records', readOnly: false }))];
  };
  const denyRealAccountWrite = (res, session, action, id, reason) => {
    audit(session, 'account_record.write_denied', id, reason, { action, why: 'real_record_read_only' });
    return fail(res, 409, 'real_record_read_only', {
      hint: 'This is a real account record. Admin can read it, but write-through is held until the public app merge protection is proven, so nothing was changed.',
    });
  };
  const counts = () => {
    const records = safeAccountRecords();
    return {
    users: records ? mergedUsers(records).length : null,
    entitlements: records ? mergedEntitlements(records).length : null,
    payments: records ? mergedPayments(records).length : null,
    boardRuns: allBoardRuns().length,
    openIncidents: allBoardIncidents().filter((x) => x.status === 'open').length,
    challengePending: (() => { try {
      return [...state.challengeQueue, ...realChallengeItems()]
        .filter((x) => x.status === 'pending').length;
    } catch { return null; } })(),
    prizesPending: state.prizes.filter((x) => x.status === 'pending').length,
    codeHubPending: (() => { try {
      return [...state.codeHubQueue, ...realCodeHubItems()]
        .filter((x) => x.status === 'pending').length;
    } catch { return null; } })(),
    supportPending: (() => { try {
      return [...state.supportQueue, ...realSupportItems()]
        .filter((x) => ['pending', 'draft_prepared'].includes(x.status)).length;
    } catch { return null; } })(),
    killSwitchesEngaged: [...state.killSwitches.values()].filter(Boolean).length,
    auditEntries: auditLog.entries().length,
    announcements: (() => { const s = annRecords();
      return s.corrupt ? null : s.announcements.length; })(),
    milestones: state.milestones.length,
    consentRecords: records ? mergedConsentRecords(records).length : null,
    selfExclusionsActive: records
      ? mergedSelfExclusions(records).filter((x) => x.status === 'active').length
      : null,
    abuseRules: state.abuseRules.length,
    };
  };
  const userView = (u) => ({
    ...u,
    betaCohort: u.betaCohort ?? null,
    foundingBadge: u.betaCohort === 'founding' || u.foundingBadge === true,
  });
  const activeExclusion = (userId) => {
    const records = safeAccountRecords();
    const rows = records ? mergedSelfExclusions(records) : state.selfExclusions.map(exclusionView);
    return rows.find(
      (x) => x.userId === userId && x.status === 'active'
        && (x.endsAt === null || new Date(x.endsAt).getTime() > now().getTime()),
    );
  };
  // Q83 FinOps feed shape: one line per vendor with spent, cap, currency,
  // period, source and asOf. Invalid lines are reported with capped
  // fields only, never guessed and never echoed whole. Warn at 80
  // percent of cap, breach at 100 percent.
  const costReportWith = (feedLines, paidUsers, joined) => {
    const valid = []; const invalidFeedLines = [];
    for (const line of feedLines || []) {
      const ok = line && typeof line.vendor === 'string' && line.vendor
        && Number.isFinite(line.spent) && line.spent >= 0
        && Number.isFinite(line.cap) && line.cap > 0
        && /^[A-Z]{3}$/.test(line.currency ?? '');
      if (ok) valid.push(line);
      else invalidFeedLines.push({
        line: {
          vendor: typeof line?.vendor === 'string' ? line.vendor.slice(0, 80) : null,
          spent: Number.isFinite(line?.spent) ? line.spent : null,
          cap: Number.isFinite(line?.cap) ? line.cap : null,
          currency: typeof line?.currency === 'string' ? line.currency.slice(0, 8) : null,
        },
        why: 'vendor, spent >= 0, cap > 0 and a 3-letter currency are required',
      });
    }
    const byVendor = new Map(valid.map((l) => [l.vendor, l]));
    const rows = VENDORS.map((v) => {
      const line = byVendor.get(v.name);
      if (!line) {
        return { vendor: v.name, spent: null, cap: null, currency: null, status: joined ? 'unknown' : 'not_configured', warnAtPercent: 80, breachAtPercent: 100, source: null, asOf: null, period: null };
      }
      const pctOfCap = Math.round((line.spent / line.cap) * 1000) / 10;
      return {
        vendor: v.name, spent: line.spent, cap: line.cap, currency: line.currency,
        period: line.period ?? null, source: line.source ?? 'unlabelled', asOf: line.asOf ?? null,
        pctOfCap, headroom: Math.round((line.cap - line.spent) * 100) / 100,
        status: pctOfCap >= 100 ? 'breach' : pctOfCap >= 80 ? 'warn' : 'ok',
        warnAtPercent: 80, breachAtPercent: 100,
      };
    });
    const alerts = rows.filter((r) => ['warn', 'breach'].includes(r.status))
      .map((r) => ({ vendor: r.vendor, kind: r.status, pctOfCap: r.pctOfCap, currency: r.currency }));
    const totalsByCurrency = {};
    const totalsMap = new Map();
    for (const line of valid) {
      totalsByCurrency[line.currency] = (totalsByCurrency[line.currency] ?? 0) + line.spent;
      const key = `${line.currency}|${line.period ?? ''}|${line.source ?? 'unlabelled'}`;
      const row = totalsMap.get(key) || {
        currency: line.currency, period: line.period ?? null,
        source: line.source ?? 'unlabelled', total: 0,
      };
      row.total += line.spent;
      totalsMap.set(key, row);
    }
    const costPerPaidUser = {};
    for (const [currency, total] of Object.entries(totalsByCurrency)) {
      costPerPaidUser[currency] = paidUsers > 0 ? Math.round((total / paidUsers) * 100) / 100 : null;
    }
    return {
      rows, alerts, invalidFeedLines, paidUsers, totalsByCurrency,
      totals: [...totalsMap.values()], costPerPaidUser,
      feedShape: 'vendor, spent, cap, currency, period, source, asOf',
    };
  };
  // Unjoined: the existing local seed feed and seeded paid-user count
  // stay as main ships them; with no seeded paid rows the count is
  // unknown (null), never an invented zero.
  const costReport = () => {
    const seededPaid = state.users.filter((u) => u.tier && u.tier !== 'free-trial').length;
    return costReportWith(state.costFeed, seededPaid > 0 ? seededPaid : null, false);
  };
  // Joined: the stored feed is the only feed, and paid users count
  // real active non-trial entitlements, never rehearsal rows.
  const joinedCosts = (data) => costReportWith(
    storeColl(data, 'costFeed'), paidUserCount(data), true,
  );
  // Real user projection: main's joined row plus the PR fields the
  // screens read. Email is masked for every non-owner role, telegram
  // is a boolean, clerk shows last 4 characters at most, and no
  // password, salt, session hash or exclusion hash leaves here.
  const realUserViews = (records, data, role) => {
    const rawUsers = new Map(storeColl(data, 'users')
      .filter((u) => u?.id).map((u) => [u.id, u]));
    const today = lagosDay(now().getTime());
    const usage = new Map(storeColl(data, 'usage')
      .filter((x) => x?.userId && x.day === today).map((x) => [x.userId, x]));
    const entsByUser = new Map();
    const tierRank = { 'free-trial': 0, jjc: 1, 'obong-owo': 2, odogwu: 3 };
    for (const ent of records.entitlements) {
      if (!ent?.userId || !['active', 'grace'].includes(ent.status)) continue;
      const current = entsByUser.get(ent.userId);
      const rank = tierRank[ent.tier] ?? 0;
      const currentRank = current ? (tierRank[current.tier] ?? 0) : -1;
      if (!current || rank > currentRank
        || (rank === currentRank && String(ent.expiresAt || '') > String(current.expiresAt || ''))) {
        entsByUser.set(ent.userId, ent);
      }
    }
    return records.users.map((user) => {
      const raw = rawUsers.get(user.id);
      const ent = entsByUser.get(user.id) || null;
      const row = usage.get(user.id) || null;
      const founded = user.betaCohort === 'founding' || user.foundingBadge === true;
      return {
        ...user,
        accountState: user.status,
        entitlementStatus: ent?.status ?? 'none',
        entitlementExpiresAt: ent?.expiresAt ?? null,
        entitlementGrace: ent?.status === 'grace',
        telegramLinked: Boolean(raw?.telegramId),
        clerkIdLast4: typeof raw?.clerkId === 'string' && raw.clerkId
          ? raw.clerkId.slice(-4) : null,
        queriesToday: row ? (row.queries ?? null) : null,
        conversionsToday: row ? (row.conversions ?? null) : null,
        betaCohort: founded ? 'founding' : 'not recorded',
        foundingBadge: founded ? true : 'not recorded',
        email: maskEmail(user.email, role),
        displayName: role === 'owner' ? user.displayName
          : (user.displayName ? 'hidden' : user.displayName),
        createdAtWAT: wat(user.createdAt),
      };
    });
  };
  // PR reconciliation extras derived from the raw local store only.
  // Every reference is masked for roles below operator before it
  // leaves the server.
  const rawCheckoutViews = (records, data, role) => {
    if (!data) return {
      paidWithoutEntitlement: null,
      entitlementsWithoutPaidCheckout: null,
      stalePending: null,
      stalePendingWindowMinutes: 10,
      amountMismatch: 'not recorded locally',
      underpaid: 'not recorded locally',
      webhookEventCount: null,
    };
    const checkouts = storeColl(data, 'checkouts').filter((c) => c?.reference);
    const ents = storeColl(data, 'entitlements').filter((e) => e?.userId);
    const entRefs = new Set(ents.map((e) => e.reference).filter(Boolean));
    const paidRefs = new Set(checkouts
      .filter((c) => c.status === 'paid').map((c) => c.reference));
    const staleBefore = now().getTime() - 10 * 60e3;
    return {
      paidWithoutEntitlement: checkouts
        .filter((c) => c.status === 'paid' && !entRefs.has(c.reference))
        .map((c) => maskReference(c.reference, role)),
      entitlementsWithoutPaidCheckout: ents
        .filter((e) => !e.reference || !paidRefs.has(e.reference))
        .map((e) => ({
          userId: e.userId, tier: e.tier ?? null,
          reference: maskReference(e.reference, role),
        })),
      stalePending: checkouts
        .filter((c) => c.status === 'pending'
          && Number.isFinite(c.createdAt) && c.createdAt < staleBefore)
        .map((c) => maskReference(c.reference, role)),
      stalePendingWindowMinutes: 10,
      amountMismatch: 'not recorded locally',
      underpaid: 'not recorded locally',
      webhookEventCount: storeColl(data, 'webhookEvents').length,
    };
  };
  // Payment rows: main's merged row plus the PR fields, with real
  // references masked for roles below operator so a granted viewer
  // never sees a whole reference. Seeded rows stay labelled.
  const paymentRowsFor = (records, role) => {
    const entRefs = new Set(records.entitlements
      .map((e) => e.reference).filter(Boolean));
    const raw = mergedPayments(records);
    const mismatches = paymentMismatchCount(records, raw);
    const payments = raw.map((p) => {
      const realRow = p.placeholder !== true;
      const reference = p.reference ?? p.id;
      const row = {
        ...p,
        reference,
        amountNaira: Number.isFinite(p.amountMinor) ? p.amountMinor / 100
          : (Number.isFinite(p.amount) ? p.amount : null),
        entitlementLinked: realRow ? entRefs.has(p.id) : null,
        createdAtWAT: wat(p.createdAt),
      };
      if (!realRow) row.seededLocal = true;
      if ((RANK[role] || 0) < RANK.operator) {
        row.id = maskReference(p.id, role);
        row.reference = maskReference(reference, role);
      }
      return row;
    });
    return { payments, mismatches };
  };
  const vendorReport = () => {
    const costs = Object.fromEntries(costReport().rows.map((r) => [r.vendor, r]));
    return VENDORS.map((v) => {
      // Presence only. The setting value is never copied into the response,
      // so this screen cannot leak a key, a token, or a connection string.
      const configured = typeof env[v.envVar] === 'string' && env[v.envVar].trim().length > 0;
      const cost = costs[v.name] ?? null;
      const feedAt = cost?.asOf ? new Date(cost.asOf).getTime() : NaN;
      const feedValid = Number.isFinite(feedAt);
      const ageHours = feedValid ? Math.round(((now().getTime() - feedAt) / 3600e3) * 10) / 10 : null;
      const health = feedValid
        ? (ageHours <= 48 ? 'reporting' : 'stale')
        : (configured ? 'unverified' : 'unknown');
      return {
        name: v.name, purpose: v.purpose, envVar: v.envVar, configured,
        status: feedValid ? 'feed_reporting' : (configured ? 'configured_unverified' : 'placeholder_not_configured'),
        health,
        // A labelled feed report proves reporting, not a live vendor
        // call, so the last successful call stays unknown until a
        // real vendor call is recorded.
        lastSuccessfulCall: null,
        lastFeedReport: feedValid ? cost.asOf : null,
        feedAgeHours: ageHours,
        feedSource: feedValid ? (cost.source ?? 'unlabelled') : null,
        capHeadroom: cost?.headroom ?? null,
        costStatus: cost?.status ?? 'not_configured',
        note: feedValid
          ? 'The labelled cost feed reported for this vendor. That proves reporting, not a live vendor call.'
          : (configured
            ? 'The named setting is present, but no labelled feed report proves this vendor yet.'
            : 'The named setting is absent. It plugs in through the secure vault at deploy.'),
      };
    });
  };
  // Joined vendor view: env presence in the admin process only, call
  // records from the store vendorCalls collection when present, and
  // cap headroom from the joined cost feed only. Absent here means
  // not visible to admin, not proof the vendor is unconfigured, and
  // unknown health never renders green. No ping is invented.
  const joinedVendorReport = (data) => {
    const costRows = joinedCosts(data).rows;
    const costs = Object.fromEntries(costRows.map((r) => [r.vendor, r]));
    const calls = new Map(storeColl(data, 'vendorCalls')
      .filter((c) => c?.vendor || c?.name)
      .map((c) => [c.vendor || c.name, c]));
    const vendors = VENDORS.map((v) => {
      const configuredVisible = typeof env[v.envVar] === 'string' && env[v.envVar].trim().length > 0;
      const cost = costs[v.name] ?? null;
      const call = calls.get(v.name);
      const lastSuccessfulCall = call
        ? isoTime(call.lastSuccessfulCall ?? call.lastSuccessAt) : null;
      const lastFailureAt = call ? isoTime(call.lastFailureAt) : null;
      const FAILURE_CLASSES = ['http_4xx', 'http_5xx', 'timeout', 'network',
        'invalid_reply', 'unavailable', 'unknown'];
      const rawClass = call
        ? (call.lastFailureClass ?? call.errorClass ?? call.failureClass ?? null)
        : null;
      const lastFailureClass = FAILURE_CLASSES.includes(rawClass) ? rawClass : null;
      const lastCallAt = call ? isoTime(call.lastCallAt ?? call.updatedAt)
        || [lastSuccessfulCall, lastFailureAt].filter(Boolean).sort().at(-1) || null
        : null;
      const stale = Boolean(lastCallAt)
        && now().getTime() - Date.parse(lastCallAt) > 24 * 60 * 60 * 1000;
      const health = !call || !lastCallAt ? 'unknown'
        : stale ? 'stale'
        : lastFailureAt && (!lastSuccessfulCall || lastFailureAt > lastSuccessfulCall)
          ? 'failure_recorded'
          : lastSuccessfulCall ? 'success_recorded' : 'unknown';
      const intOrNull = (x) => (Number.isSafeInteger(x) && x >= 0 ? x : null);
      const costTotalsMicro = {};
      for (const [currency, micro] of Object.entries(call?.costTotalsMicro || {})) {
        if (/^[A-Z]{3}$/.test(currency) && intOrNull(micro) !== null)
          costTotalsMicro[currency] = micro;
      }
      const feedAt = cost?.asOf ? new Date(cost.asOf).getTime() : NaN;
      const feedValid = Number.isFinite(feedAt);
      const ageHours = feedValid ? Math.round(((now().getTime() - feedAt) / 3600e3) * 10) / 10 : null;
      return {
        name: v.name, purpose: v.purpose, envVar: v.envVar,
        configured: configuredVisible, configuredVisible,
        status: configuredVisible ? 'visible_to_admin' : 'not_visible_to_admin',
        health, lastSuccessfulCall, lastFailureAt, lastFailureClass,
        lastFeedReport: feedValid ? cost.asOf : null,
        feedAgeHours: ageHours,
        feedSource: feedValid ? (cost.source ?? 'unlabelled') : null,
        capHeadroom: cost?.headroom ?? null,
        costStatus: cost?.status ?? 'unknown',
        note: configuredVisible
          ? 'Env var present in the admin process. The value is never shown or logged here.'
          : 'Not visible to admin: the env var is absent in the admin process. That is not proof the vendor is unconfigured, because keys may live in the secure vault.',
        lastCallAt,
        lastOutcome: ['success', 'failure'].includes(call?.lastOutcome)
          ? call.lastOutcome : null,
        lastOperation: /^[a-z][a-z0-9_]{0,63}$/.test(call?.lastOperation || '')
          ? call.lastOperation : null,
        lastLatencyMs: Number.isFinite(call?.lastLatencyMs) && call.lastLatencyMs >= 0
          ? Math.round(call.lastLatencyMs) : null,
        successCount: intOrNull(call?.successCount),
        failureCount: intOrNull(call?.failureCount),
        costTotalsMicro,
        callNote: !call
          ? 'Never called or not recorded. No vendorCalls record exists for this vendor yet.'
          : stale
            ? 'Last recorded call is over 24 hours old, so health is stale, not current.'
            : 'Call state from the local store vendorCalls record.',
      };
    });
    return {
      vendors,
      summary: {
        total: vendors.length,
        configured: vendors.filter((v) => v.configured).length,
        reporting: vendors.filter((v) => v.health === 'reporting').length,
        stale: vendors.filter((v) => v.health === 'stale').length,
        unknown: vendors.filter((v) => v.health === 'unknown').length,
      },
      counts: {
        vendors: vendors.length,
        notVisibleToAdmin: vendors.filter((v) => !v.configuredVisible).length,
        withRecordedFailure: vendors.filter((v) => v.health === 'failure_recorded').length,
        stale: vendors.filter((v) => v.health === 'stale').length,
        unknownHealth: vendors.filter((v) => v.health === 'unknown').length,
      },
    };
  };
  // A feature flag whose expiry has passed is expired, whatever the
  // stored switch says, so the screen never shows an ended flag as
  // live beside its own expired alert. The stored switch stays on the
  // record for audit, and the effective switch is what a reader may
  // act on. Extending the expiry is the way back to enabled.
  const flagView = (f) => {
    const expires = f.expiresAt ? new Date(f.expiresAt).getTime() : NaN;
    const expired = Number.isFinite(expires) && expires <= now().getTime();
    return {
      ...f,
      status: expired ? 'expired' : (f.enabled ? 'enabled' : 'disabled'),
      effectiveEnabled: Boolean(f.enabled) && !expired,
    };
  };
  const flagReport = () => {
    // Read the file fresh so alerts match the running app. A
    // missing file keeps the seeded screen state. A corrupt file
    // reads every flag off in the app, and says so here.
    let flags = [...state.featureFlags.values()].map((f) => flagView(f));
    const alerts = [];
    if (flagPath) {
      const stored = readFeatureFlags(flagPath);
      if (stored.source !== 'missing') flags = FLAG_NAMES.map((name) => flagView(stored.flags[name]));
      if (stored.corrupt) alerts.push({ flag: null, kind: 'store_corrupt' });
    }
    for (const f of flags) {
      const expires = f.expiresAt ? new Date(f.expiresAt).getTime() : NaN;
      if (Number.isFinite(expires) && expires <= now().getTime()) alerts.push({ flag: f.name, kind: 'expired', expiresAt: f.expiresAt, owner: f.owner });
      else if (Number.isFinite(expires) && expires - now().getTime() <= 7 * 24 * 3600e3) alerts.push({ flag: f.name, kind: 'expiring_soon', expiresAt: f.expiresAt, owner: f.owner });
      if (!f.owner || f.owner === 'unassigned-local') alerts.push({ flag: f.name, kind: 'owner_unassigned', owner: f.owner ?? null });
    }
    return { flags, alerts };
  };
  const emptyNote = 'Local placeholder state. Empty until real records exist. Nothing here is invented.';

  // One commit carries every administrator store. A corrupt store
  // keeps its exact poisoned document in the commit, so an unrelated
  // audit or access write can never reset it to empty while health
  // and its own mutations stay failed closed.
  const remainingStoreSnapshot = (status, initial, snapshot) => (
    status === 'corrupt'
      ? (initial != null ? structuredClone(initial) : null)
      : structuredClone(snapshot()));
  const paperclipSnapshot = () => remainingStoreSnapshot(
      paperclipMappingStore.corrupt ? 'corrupt' : 'ok',
    initialAdminState.adminPaperclipMappings,
    () => paperclipMappingStore.snapshot());
  const flushAdminStorage = async () => {
    // Assigned below through the reference the dirty marker uses.
    if (!adminStorage) return;
    if (storageError) throw storageError;
    if (storageCommitPromise) {
      await storageCommitPromise;
      return flushAdminStorage();
    }
    if (!storageDirty) return;
    storageCommitPromise = (async () => {
      while (storageDirty) {
        storageDirty = false;
        const result = await adminStorage.commit({
          localDb: structuredClone(joinedLocalDb),
          paymentsState: joinedPaymentsState
            ? structuredClone(joinedPaymentsState) : null,
          adminState: {
            adminAudit: structuredClone(auditLog.entries()),
            adminRecords: remainingStoreSnapshot(
              recordsStatus, initialAdminState.adminRecords,
              () => recordsSnapshot()),
            adminControls: remainingStoreSnapshot(
              controlsStatus, initialAdminState.adminControls,
              () => controlsSnapshot()),
            adminAccess: accessSnapshot(),
            adminAgentRepair: remainingStoreSnapshot(
              agentRepairStore.status,
              initialAdminState.adminAgentRepair,
              () => agentRepairStore.snapshot()),
            adminIncidentQueue: remainingStoreSnapshot(
              incidentQueueStore.status,
              initialAdminState.adminIncidentQueue,
              () => incidentQueueStore.snapshot()),
            adminAutonomousOps: remainingStoreSnapshot(
              autonomousStore.status,
              initialAdminState.adminAutonomousOps,
              () => autonomousStore.snapshot()),
            adminPaperclipMappings: paperclipSnapshot(),
          },
          expectedVersion: storageVersion,
        });
        if (!Number.isInteger(result?.version)) {
          throw new Error('admin_storage_bad_commit_result');
        }
        storageVersion = result.version;
      }
    })().catch((error) => {
      storageError = error;
      throw error;
    }).finally(() => { storageCommitPromise = null; });
    return storageCommitPromise;
  };
  flushAdminStorageRef = flushAdminStorage;
  if (storageDirty) scheduleStorageFlush();
  // Boot incident recovery runs only now that the flush function
  // exists, because dispatching a queued incident must commit its
  // claim through that flush before any external call. Running
  // recovery earlier reached a null flush reference and requeued
  // healthy work as a false claim failure. State correction runs
  // whether or not the repeating sweep timer is configured, so
  // acknowledged or dispatched work never stays the active head
  // after restart. Queued work dispatches at boot only when the
  // sweep is configured, matching the automatic dispatch the
  // operator turned on.
  incidentDispatcher.recover({ dispatchWork: incidentSweepMs > 0 })
    .catch(() => {});
  const adminStorageStatus = () => {
    if (!adminStorage) {
      return {
        mode: 'local-development-legacy',
        label: 'Local development memory or file only',
        healthy: !deployed,
        singleWriter: true,
        limit: 'Local development only. Staging and production require Neon administrator storage.',
        cutoverCounts: null,
      };
    }
    let auditOk = true;
    try { auditOk = auditLog.verify().ok; } catch { auditOk = false; }
    const snapshotStores = [
      { name: 'access', status: accessStatus },
      { name: 'agentRepair', status: agentRepairStore.status },
      { name: 'incidentQueue', status: incidentQueueStore.status },
      { name: 'autonomousOperations', status: autonomousStore.status },
      {
        name: 'paperclipMappings',
        status: paperclipMappingStore.corrupt ? 'corrupt'
          : paperclipMappingStore.status || adminStorage.mode,
      },
    ];
    // Durable records in memory are the defect this lane removes.
    // The count is zero only when the snapshot itself is durable,
    // meaning Neon or the labelled local development file. In local
    // development memory mode all five stores reset on restart and
    // health counts all five, never zero. Administrator sessions
    // stay memory by design, with expiry and revocation, because
    // restart ending a session is a safe failure.
    const durableMemoryStores = adminStorage.mode
      === 'local-development-memory'
      ? snapshotStores.map((store) => ({ name: store.name,
        status: 'memory' })) : [];
    const remainingLocalOrMemoryStores = [
      ...durableMemoryStores,
      {
        name: 'administratorSessions',
        status: 'memory',
        exception: 'Restart ends administrator sessions. That is a safe failure, so sessions are the one named memory exception.',
      },
    ];
    const healthy = !storageError && !storageDirty && !storageCommitPromise && auditOk
      && controlsStatus !== 'corrupt' && recordsStatus !== 'corrupt'
      && snapshotStores.every((store) => store.status !== 'corrupt');
    return {
      mode: adminStorage.mode,
      label: adminStorage.label || (adminStorage.mode === 'neon'
        ? 'Neon subscriber storage' : 'Local development only'),
      version: storageVersion,
      dirty: storageDirty,
      healthy,
      error: storageError ? String(storageError.code || storageError.message || storageError) : null,
      singleWriter: true,
      limit: 'One active writer only across the public and administrator processes until per-record updates land. A second writer fails closed on version conflict and must restart to reload stored state.',
      cutoverCounts: storageCutoverCounts(),
      currentCounts: {
        adminAudit: auditLog.entries().length,
        supportThreads: Array.isArray(joinedLocalDb.supportThreads)
          ? joinedLocalDb.supportThreads.length : 0,
        challengeEntries: Array.isArray(joinedLocalDb.challengeEntries)
          ? joinedLocalDb.challengeEntries.length : 0,
        codeHubEntries: Array.isArray(joinedLocalDb.codeHubEntries)
          ? joinedLocalDb.codeHubEntries.length : 0,
        users: Array.isArray(joinedLocalDb.users) ? joinedLocalDb.users.length : 0,
        paymentsCheckouts: Array.isArray(joinedPaymentsState?.checkouts)
          ? joinedPaymentsState.checkouts.length : 0,
        paymentsEntitlements: Array.isArray(joinedPaymentsState?.entitlements)
          ? joinedPaymentsState.entitlements.length : 0,
        accessGrants: accessGrants.length,
        agentRepairQueue: agentRepairStore.queue().length,
        incidentQueue: incidentQueueStore.queue().length,
        autonomousTasks: autonomousStore.tasks().length,
        paperclipMappings: paperclipMappingStore.list().length,
      },
      joined: ['supportThreads', 'challengeEntries', 'codeHubEntries', 'accountRecords'],
      snapshotStores,
      durableMemoryStores,
      durableMemoryStoreCount: durableMemoryStores.length,
      remainingLocalOrMemoryStores,
    };
  };

  const server = createServer(async (req, res) => {
    const url = new URL(req.url, 'http://localhost');
    const path = url.pathname;
    if (adminStorage) {
      const originalEnd = res.end.bind(res);
      const originalWrite = res.write.bind(res);
      const originalWriteHead = res.writeHead.bind(res);
      let ending = false;
      let pendingHead = null;
      const pendingWrites = [];
      const releaseHead = () => {
        if (pendingHead && !res.headersSent) originalWriteHead(...pendingHead);
        pendingHead = null;
      };
      res.writeHead = (statusCode, statusMessage, headers) => {
        pendingHead = [statusCode, statusMessage, headers];
        res.statusCode = statusCode;
        return res;
      };
      res.write = (...args) => {
        if (!storageDirty && !storageError && !storageCommitPromise) {
          releaseHead();
          return originalWrite(...args);
        }
        pendingWrites.push(args);
        flushAdminStorage()
          .then(() => {
            releaseHead();
            for (const writeArgs of pendingWrites.splice(0)) originalWrite(...writeArgs);
          })
          .catch(() => {
            pendingWrites.length = 0;
            if (!ending) {
              ending = true;
              if (res.headersSent) {
                originalEnd();
              } else {
                originalWriteHead(503, { 'content-type': 'application/json', 'x-content-type-options': 'nosniff', 'x-frame-options': 'DENY', 'referrer-policy': 'no-referrer' });
                originalEnd(JSON.stringify({
                  ok: false, error: 'admin_storage_unavailable',
                }));
              }
            }
          });
        return true;
      };
      res.end = (chunk, encoding, callback) => {
        if (ending) return originalEnd(chunk, encoding, callback);
        ending = true;
        flushAdminStorage()
          .then(() => {
            releaseHead();
            for (const writeArgs of pendingWrites.splice(0)) originalWrite(...writeArgs);
            originalEnd(chunk, encoding, callback);
          })
          .catch(() => {
            if (path === '/health' && pendingHead && pendingHead[0] >= 400) {
              releaseHead();
              originalEnd(chunk, encoding, callback);
              return;
            }
            if (res.headersSent) {
              originalEnd(callback);
            } else {
              originalWriteHead(503, { 'content-type': 'application/json', 'x-content-type-options': 'nosniff', 'x-frame-options': 'DENY', 'referrer-policy': 'no-referrer' });
              originalEnd(JSON.stringify({
                ok: false,
                error: 'admin_storage_unavailable',
                note: 'The administrator write was not confirmed by subscriber storage. Restart to reload stored state before retrying.',
              }), callback);
            }
          });
        return res;
      };
    }
    try {
      if (path === '/' && req.method === 'GET') {
        res.writeHead(200, {
          'content-type': 'text/html; charset=utf-8', 'cache-control': 'no-store',
          'x-frame-options': 'DENY', 'content-security-policy': SETUP_CSP,
          'x-content-type-options': 'nosniff', 'referrer-policy': 'no-referrer',
        });
        return res.end(setupRequired ? setupPage : page);
      }
      if (path === '/health') {
        while (adminStorage && !storageError
          && (storageDirty || storageCommitPromise)) {
          await flushAdminStorage().catch(() => {});
        }
        // Setup mode reports nothing beyond "waiting for first run".
        if (setupRequired) return json(res, 200, { ok: true, app: 'admin-ui', setupRequired: true, buildId, buildSource: buildIdentity.source });
        const records = safeAccountRecords();
        const storage = adminStorageStatus();
        const accountCorrupt = Boolean(adminStorage && !records);
        const healthy = storage.healthy && !accountCorrupt;
        return json(res, healthy ? 200 : 503, {
          ok: healthy, app: 'admin-ui',
          mode: adminStorage?.mode === 'neon' ? 'neon-admin' : 'local-beta-admin',
          money: false,
          storage: accountCorrupt
            ? { ...storage, healthy: false, error: 'account_records_corrupt' }
            : storage,
          subscriberData: Boolean(records && (records.joined || records.billingJoined)),
          accountStore: records ? 'joined' : 'corrupt', controlsStore: controlsStatus,
          recordsStore: recordsStatus, accessStore: accessStatus,
          auditStore: auditRetention,
          buildId, buildSource: buildIdentity.source, counts: counts(),
          incidentQueue: { store: incidentDispatcher.storeStatus(),
            mode: incidentDispatcher.mode(),
            open: incidentDispatcher.queue()
              .filter((i) => !['done', 'failed', 'refused']
                .includes(i.state)).length },          agentRepairStore: agentRepairStore.status,
          autonomousOperations: { store: autonomousStore.status,
            openTasks: autonomousStore.tasks()
              .filter((task) => task.state === 'open').length,
            lastSweepState: autonomousStore.lastSweep()?.state || null },
          notificationSweep: { ...notificationSweep,
            lastResult: { ...notificationSweep.lastResult,
              released: [...notificationSweep.lastResult.released],
              escalated: [...notificationSweep.lastResult.escalated],
              deadLettered: [...notificationSweep.lastResult.deadLettered] },
            ...(notificationSweep.lastFailure
              ? { lastFailure: { ...notificationSweep.lastFailure } } : {}) },
          repairControl: repairController.snapshot(),
          mcp: {
            state: typeof env.paperclipMcpAuthenticate === 'function'
              ? 'principal_resolver_configured'
              : 'standalone_default_no_paperclip_principal',
            mode: incidentDispatcher.mode(),
            fakePaperclip: false,
            route: 'POST /api/mcp',
            note: 'Fake Paperclip proof is test only. Real connection '
              + 'proof is owed at provisioning.',
          },
        });
      }

      if (path === '/api/mcp') {
        if (req.method !== 'POST') {
          return fail(res, 405, 'method_not_allowed', {
            hint: 'Model Context Protocol calls are POST JSON-RPC messages.' });
        }
        const body = await readBody(req);
        if (!body) return fail(res, 400, 'invalid_json');
        // Server authentication builds the principal. A caller supplied
        // role is never trusted, and no resolver is configured until
        // provisioning, so anonymous and wrong identity calls refuse.
        let principal = null;
        if (typeof env.paperclipMcpAuthenticate === 'function') {
          try { principal = await env.paperclipMcpAuthenticate(req); }
          catch { principal = null; }
        }
        const response = await goatMcpServer.handle(body, principal);
        if (response === null) {
          res.writeHead(202, { 'cache-control': 'no-store' });
          return res.end();
        }
        return json(res, response.error?.code === -32001 ? 401 : 200,
          response);
      }

      if (path === '/api/auth/setup' && req.method === 'POST') {
        // Locks forever once any hash exists, from env or file.
        if (!setupRequired) return fail(res, 409, 'setup_locked', { hint: 'The admin password is already set. Setup never reopens.' });
        const body = await readBody(req); if (!body) return fail(res, 400, 'invalid_json');
        const given = typeof body.password === 'string' ? body.password : '';
        if (given !== body.confirm) return fail(res, 422, 'password_mismatch', { hint: 'The two entries did not match. Nothing was changed.' });
        if (given.length < 12) return fail(res, 422, 'password_too_short', { hint: 'Use at least 12 characters. Nothing was changed.' });
        const stored = hashLocalPassword(given);
        mkdirSync(dirname(hashFile), { recursive: true, mode: 0o700 });
        // Write beside the target, then link into place: link refuses
        // to replace an existing hash file, so setup cannot overwrite
        // a credential even if two requests race. Hash only, 0600.
        const tmp = `${hashFile}.${process.pid}.tmp`;
        writeFileSync(tmp, `${stored}\n`, { mode: 0o600, flag: 'wx' });
        try { linkSync(tmp, hashFile); }
        catch (e) {
          unlinkSync(tmp);
          if (e.code === 'EEXIST') return fail(res, 409, 'setup_locked', { hint: 'The admin password is already set. Setup never reopens.' });
          throw e;
        }
        unlinkSync(tmp);
        passwordHash = parsePasswordHash(stored);
        setupRequired = false;
        auditLog.append({
          at: now().toISOString(), actor: 'local-first-run-setup', role: 'admin',
          action: 'auth.first_run_setup', target: 'admin-password-hash',
          reason: 'First-run setup: admin password hash stored, setup locked',
          detail: {},
        });
        return json(res, 201, { ok: true, setupComplete: true, note: 'Sign in as owner with the password you just set. Other accounts need their own per account credential and MFA enrolment through secure capture.' });
      }

      if (path === '/api/auth/login' && req.method === 'POST') {
        if (setupRequired) return fail(res, 503, 'setup_required', { hint: 'Set the admin password in the first-run panel first.' });
        const ip = req.socket?.remoteAddress ?? 'unknown';
        const loginRetryMinutes = lockoutRetryMinutes(loginFailures, ip);
        if (loginRetryMinutes > 0) {
          return fail(res, 429, 'login_locked', {
            retryAfterMinutes: loginRetryMinutes,
            hint: `Too many failed sign-ins from this address. Wait ${loginRetryMinutes} minute${loginRetryMinutes === 1 ? '' : 's'} and retry.`,
          });
        }
        const body = await readBody(req); if (!body) return fail(res, 400, 'invalid_json');
        // Judge the lock again after the body arrives. A request
        // that started before the lock must not test its password
        // after other failures have locked the path.
        const loginRetryMinutesAfterBody = lockoutRetryMinutes(loginFailures, ip);
        if (loginRetryMinutesAfterBody > 0) {
          return fail(res, 429, 'login_locked', {
            retryAfterMinutes: loginRetryMinutesAfterBody,
            hint: `Too many failed sign-ins from this address. Wait ${loginRetryMinutesAfterBody} minute${loginRetryMinutesAfterBody === 1 ? '' : 's'} and retry.`,
          });
        }
        const account = ACCOUNTS[String(body.username || '').trim().toLowerCase()];
        if (!account || !verifyAccountSecret(account, body.password, body.totp)) {
          recordLockoutFailure(loginFailures, ip);
          auditAuth('auth.login_failed', account, body.username, 'Failed sign-in attempt');
          return fail(res, 401, 'invalid_credentials');
        }
        clearLockoutFailures(loginFailures, ip);
        // Dead sessions are dropped first, whether their eight
        // hours are up or they sat idle for thirty minutes, so
        // they never count against the cap. Map order is
        // insertion order, so the first live sessions for this
        // account are its oldest.
        const at = now().getTime();
        for (const [oldToken, oldSession] of sessions) {
          if (sessionDead(oldSession, at)) {
            sessions.delete(oldToken);
            auditSessionExpired(oldSession, at);
          }
        }
        let sessionsEnded = 0;
        const liveForAccount = [...sessions.entries()]
          .filter(([, oldSession]) => oldSession.account.id === account.id);
        const excess = liveForAccount.length - MAX_SESSIONS_PER_ACCOUNT + 1;
        for (const [oldToken] of excess > 0 ? liveForAccount.slice(0, excess) : []) {
          sessions.delete(oldToken);
          sessionsEnded += 1;
        }
        auditAuth('auth.login', account, body.username, 'Signed in', { sessionsEnded });
        const token = randomBytes(24).toString('hex');
        sessions.set(token, {
          account, expiresAt: at + SESSION_TTL_MS, steppedUpAt: null, lastSeenAt: at,
        });
        return json(res, 200, { ok: true, token, account, credential: credentialStatus(account), mode: 'local per account login', note: credentialStatus(account).blocker ? 'Per account credential or MFA enrolment is still a secure capture blocker for this account.' : 'Per account password and TOTP verified.' });
      }
      if (path === '/api/auth/logout' && req.method === 'POST') {
        const token = bearer(req);
        const session = sessions.get(token);
        sessions.delete(token);
        // A session that had already died, at its eight hour
        // limit or after thirty idle minutes, is not recorded as
        // a sign-out, because nobody signed out of it. It is
        // recorded as expired, so the ending still has a reason
        // in the log.
        if (session && sessionDead(session, now().getTime())) {
          auditSessionExpired(session, now().getTime());
        } else if (session) {
          auditAuth('auth.logout', session.account, session.account.username, 'Signed out');
        }
        return json(res, 200, { ok: true });
      }
      if (path === '/api/auth/logout-all' && req.method === 'POST') {
        // Signing out ends only the current session, so a token
        // left on another screen stayed usable with no way to
        // revoke it. Signing out everywhere ends every live
        // session for this account, including the current one,
        // and nobody else is signed out. The password must be
        // confirmed again, judged under the same lockout as
        // step-up, so a borrowed session alone cannot lock the
        // account holder out of every screen.
        const session = gate(req, res); if (!session) return;
        const retryMinutes = lockoutRetryMinutes(stepUpFailures, session.account.id);
        if (retryMinutes > 0) {
          return fail(res, 429, 'step_up_locked', {
            retryAfterMinutes: retryMinutes,
            hint: `Too many failed confirmations for this account. Wait ${retryMinutes} minute${retryMinutes === 1 ? '' : 's'} and retry.`,
          });
        }
        const body = await readBody(req); if (!body) return fail(res, 400, 'invalid_json');
        const retryMinutesAfterBody = lockoutRetryMinutes(stepUpFailures, session.account.id);
        if (retryMinutesAfterBody > 0) {
          return fail(res, 429, 'step_up_locked', {
            retryAfterMinutes: retryMinutesAfterBody,
            hint: `Too many failed confirmations for this account. Wait ${retryMinutesAfterBody} minute${retryMinutesAfterBody === 1 ? '' : 's'} and retry.`,
          });
        }
        if (!verifyAccountSecret(session.account, body.password, body.totp)) {
          recordLockoutFailure(stepUpFailures, session.account.id);
          // A failed confirmation is audited like a failed sign-in,
          // so guessing at the password is visible in the log. The
          // guessed password itself is never recorded.
          auditAuth('auth.logout_all_failed', session.account,
            session.account.username, 'Failed sign out everywhere confirmation');
          return fail(res, 401, 'step_up_failed');
        }
        clearLockoutFailures(stepUpFailures, session.account.id);
        const at = now().getTime();
        let sessionsEnded = 0;
        for (const [oldToken, oldSession] of sessions) {
          if (oldSession.account.id !== session.account.id) continue;
          sessions.delete(oldToken);
          if (sessionDead(oldSession, at)) auditSessionExpired(oldSession, at);
          else sessionsEnded += 1;
        }
        // The liveproof guard demands a written reason for this
        // mutation and promises it is stored in the audit log, so a
        // supplied reason is the recorded reason. The direct surface
        // keeps the plain default when no reason is supplied.
        auditAuth('auth.logout_all', session.account, session.account.username,
          writtenReason(body.reason) || 'Signed out everywhere', { sessionsEnded });
        return json(res, 200, { ok: true, sessionsEnded });
      }
      if (path === '/api/auth/me' && req.method === 'GET') {
        const session = gate(req, res); if (!session) return;
        return json(res, 200, { ok: true, account: session.account, credential: credentialStatus(session.account), steppedUp: Boolean(session.steppedUpAt && now().getTime() - session.steppedUpAt <= STEP_UP_WINDOW_MS) });
      }
      if (path === '/api/auth/step-up' && req.method === 'POST') {
        const session = gate(req, res, { minRole: 'support', permission: 'support:operate' }); if (!session) return;
        const stepUpRetryMinutes = lockoutRetryMinutes(stepUpFailures, session.account.id);
        if (stepUpRetryMinutes > 0) {
          return fail(res, 429, 'step_up_locked', {
            retryAfterMinutes: stepUpRetryMinutes,
            hint: `Too many failed step-up confirmations for this account. Wait ${stepUpRetryMinutes} minute${stepUpRetryMinutes === 1 ? '' : 's'} and retry.`,
          });
        }
        const body = await readBody(req); if (!body) return fail(res, 400, 'invalid_json');
        // Judge the lock again after the body arrives, for the
        // same reason as sign-in above.
        const stepUpRetryMinutesAfterBody = lockoutRetryMinutes(stepUpFailures, session.account.id);
        if (stepUpRetryMinutesAfterBody > 0) {
          return fail(res, 429, 'step_up_locked', {
            retryAfterMinutes: stepUpRetryMinutesAfterBody,
            hint: `Too many failed step-up confirmations for this account. Wait ${stepUpRetryMinutesAfterBody} minute${stepUpRetryMinutesAfterBody === 1 ? '' : 's'} and retry.`,
          });
        }
        if (!verifyAccountSecret(session.account, body.password, body.totp)) {
          recordLockoutFailure(stepUpFailures, session.account.id);
          // A failed confirmation is audited like a failed sign-in,
          // so guessing at the password is visible in the log. The
          // guessed password itself is never recorded.
          auditAuth('auth.step_up_failed', session.account,
            session.account.username, 'Failed step-up confirmation');
          return fail(res, 401, 'step_up_failed');
        }
        clearLockoutFailures(stepUpFailures, session.account.id);
        session.steppedUpAt = now().getTime();
        audit(session, 'auth.step_up', session.account.id, 'Step-up confirmation for privileged actions');
        return json(res, 200, { ok: true, steppedUp: true, windowMinutes: 5, note: credentialStatus(session.account).mfa === 'totp_enrolled' ? 'Password and TOTP step-up verified.' : 'Password step-up verified. MFA enrolment is still a secure capture blocker.', credential: credentialStatus(session.account) });
      }

      if (path === '/api/heartbeat' && req.method === 'GET') {
        // The heartbeat never refreshes the idle clock, because
        // its automatic tick is not a person using the admin.
        const session = gate(req, res, { touch: false }); if (!session) return;
        // A stream writes before it ends, so the response end gate is
        // too late for this route. Commit any dirty snapshot before
        // the first heartbeat byte can claim the administrator is up.
        try { await flushAdminStorage(); }
        catch { return fail(res, 503, 'admin_storage_unavailable'); }
        res.writeHead(200, { 'content-type': 'text/event-stream', 'cache-control': 'no-store', connection: 'keep-alive', 'x-content-type-options': 'nosniff' });
        const token = bearer(req);
        const tick = () => {
          // The stream ends when the session signs out, reaches
          // its eight hour limit, or sits idle for thirty
          // minutes, so counts never keep flowing to a dead
          // session and the tick itself never keeps it alive.
          const current = sessions.get(token);
          if (!current || sessionDead(current, now().getTime())) {
            if (current) auditSessionExpired(current, now().getTime());
            sessions.delete(token);
            clearInterval(timer);
            res.end();
            return;
          }
          res.write(`event: heartbeat\ndata: ${JSON.stringify({ ok: true, at: now().toISOString(), buildId, buildSource: buildIdentity.source, counts: counts(), checks: { server: 'up', board: allBoardRuns().length ? 'seen' : 'none-yet', payments: 'test-mode-only', intercom: 'not-connected' } })}\n\n`);
        };
        const timer = setInterval(tick, 1000);
        tick();
        req.on('close', () => clearInterval(timer));
        return;
      }
      if (path === '/api/overview' && req.method === 'GET') {
        const session = gate(req, res); if (!session) return;
        let records;
        try { records = accountRecords(); }
        catch { return fail(res, 503, 'account_store_corrupt'); }
        const history = boardHistory();
        const users = mergedUsers(records);
        const role = session.account.role;
        const joined = records.joined;
        let data = null; let costs = null; let vendors = null;
        if (joined) {
          try {
            data = readLocalData(['users', 'entitlements', 'usage', 'checkouts',
              'webhookEvents', 'costFeed', 'vendorCalls', 'supportThreads',
              'challengeEntries', 'codeHubEntries']);
          } catch { return fail(res, 503, 'account_store_corrupt'); }
          costs = joinedCosts(data);
          vendors = joinedVendorReport(data);
        }
        const today = lagosDay(now().getTime());
        const asOf = now().toISOString();
        const asOfWAT = wat(now().getTime());
        const tile = (id, label, count, source, screen) => ({
          id, label, count: joined ? count : null, source, screen,
          asOf, asOfWAT,
          note: joined ? null : 'Not joined: GOAT_LOCAL_DB is not set for admin.',
        });
        const pendingQueues = (real, seeded, statuses) => (joined
          ? [...seeded, ...real].filter((x) => statuses.includes(x.status)).length
          : null);
        const tiles = [
          tile('users', 'Users', joined ? records.users.length : null,
            'local store users', 'users'),
          tile('payments-today', 'Payments today', joined
            ? storeColl(data, 'checkouts').filter((c) => Number.isFinite(c?.createdAt)
              && lagosDay(c.createdAt) === today).length : null,
            'local store checkouts', 'payments'),
          tile('payment-mismatches', 'Payment mismatches', joined
            ? paymentMismatchCount(records, mergedPayments(records)) : null,
            'local store checkouts and entitlements', 'payments'),
          tile('cost-alerts', 'Cost warn or breach', joined ? costs.alerts.length : null,
            'local store costFeed', 'costs'),
          tile('vendors-not-visible', 'Vendors not visible to admin', joined
            ? vendors.counts.notVisibleToAdmin : null,
            'admin process env visibility', 'vendors'),
          tile('vendors-failed', 'Vendors with a recorded failure', joined
            ? vendors.counts.withRecordedFailure : null,
            'local store vendorCalls', 'vendors'),
          tile('support-pending', 'Open support', joined
            ? pendingQueues(
              storeColl(data, 'supportThreads').filter(isQueueThread).map(threadItem),
              state.supportQueue, ['pending', 'draft_prepared']) : null,
            'local store supportThreads', 'support'),
          tile('challenge-pending', 'Challenge pending', joined
            ? pendingQueues(
              storeColl(data, 'challengeEntries')
                .filter((e) => e?.id && e?.category).map(challengeItem),
              state.challengeQueue, ['pending']) : null,
            'local store challengeEntries', 'challenge'),
          tile('code-hub-pending', 'Code Hub pending', joined
            ? pendingQueues(
              storeColl(data, 'codeHubEntries')
                .filter((e) => e?.id && e?.code).map(codeHubItem),
              state.codeHubQueue, ['pending']) : null,
            'local store codeHubEntries', 'codehub'),
        ];
        return json(res, 200, {
          ok: true, mode: 'local admin with real board and account records',
          joined: records.joined,
          billingJoined: records.billingJoined,
          source: joined ? 'local store' : null,
          asOf, asOfWAT,
          note: `${records.note} Board history below comes from the local daily run records. Vendor status joins setting presence and the labelled cost feed, and it never shows a setting value.`,
          counts: counts(),
          tiles,
          boardHistory: {
            status: history.status,
            note: history.note,
            latestRun: allBoardRuns()[0] || null,
            // The same joined incident list the board screen and
            // the shared counts read, so an acknowledged real
            // incident stops counting as open here too and the
            // overview never disagrees with the board screen.
            openIncidents: allBoardIncidents().filter((incident) => incident.status === 'open').length,
          },
          tiers: TIERS.map((t) => ({ ...t, users: users.filter((u) => u.tier === t.code).length })),
          killSwitches: [...state.killSwitches].map(([name, engaged]) => ({ name, engaged })),
          ...(joined ? {} : { vendorsNotConfigured: vendorReport().filter((v) => !v.configured).length }),
        });
      }
      if (path === '/api/users' && req.method === 'GET') {
        const session = gate(req, res); if (!session) return;
        let records;
        try { records = accountRecords(); }
        catch { return fail(res, 503, 'account_store_corrupt'); }
        const role = session.account.role;
        const joined = records.joined;
        let data = null;
        if (joined) {
          try { data = readLocalData(['users', 'usage']); }
          catch { return fail(res, 503, 'account_store_corrupt'); }
        }
        const realViewIds = new Set(records.users.map((u) => u.id));
        const realViews = joined ? realUserViews(records, data, role) : [];
        const seedViews = state.users
          .filter((u) => !joined || !realViewIds.has(u.id))
          .map((u) => seedUserFor(u, role));
        const users = joined ? realViews : seedViews;
        const note = joined && records.users.length === 0
          ? `${records.note} The store holds no user records yet.`
          : records.note;
        return json(res, 200, {
          ok: true, joined: records.joined, billingJoined: records.billingJoined,
          source: joined ? 'local store' : null,
          asOf: now().toISOString(), asOfWAT: wat(now().getTime()),
          note, tiers: TIERS,
          users, seededUsers: seedViews,
          counts: {
            users: joined ? realViews.length : null,
            seededUsers: seedViews.length,
          },
          identityHidden: !isOwner(role),
          consentRecords: maskIdentity(mergedConsentRecords(records), session),
          betaCohort: {
            target: records.betaCohort.target,
            founding: joined ? records.betaCohort.founding : null,
            seededFounding: state.users.filter((u) => u.betaCohort === 'founding').length,
          },
        });
      }
      if (path === '/api/entitlements' && req.method === 'GET') {
        const session = gate(req, res); if (!session) return;
        let records;
        try { records = accountRecords(); }
        catch { return fail(res, 503, 'account_store_corrupt'); }
        const seededEntitlements = state.entitlements.map(seedEntitlementView);
        return json(res, 200, {
          ok: true, joined: records.joined, billingJoined: records.billingJoined,
          source: records.joined ? 'local store' : null,
          asOf: now().toISOString(), asOfWAT: wat(now().getTime()),
          note: records.note,
          entitlements: maskIdentity(mergedEntitlements(records), session),
          seededEntitlements,
          counts: {
            entitlements: records.joined ? records.entitlements.length : null,
            seededEntitlements: seededEntitlements.length,
          },
          identityHidden: !isOwner(session.account.role),
        });
      }
      if (path === '/api/payments' && req.method === 'GET') {
        const session = gate(req, res); if (!session) return;
        let records;
        try { records = accountRecords(); }
        catch { return fail(res, 503, 'account_store_corrupt'); }
        const role = session.account.role;
        let data = null;
        if (records.joined) {
          try { data = readLocalData(['checkouts', 'entitlements', 'webhookEvents']); }
          catch { return fail(res, 503, 'account_store_corrupt'); }
        }
        const { payments, mismatches } = paymentRowsFor(records, role);
        const byStatus = {};
        for (const p of payments) byStatus[p.status || 'unknown'] = (byStatus[p.status || 'unknown'] || 0) + 1;
        const extras = rawCheckoutViews(records, data, role);
        return json(res, 200, {
          ok: true, joined: records.joined, billingJoined: records.billingJoined,
          source: records.joined ? 'local store' : null,
          asOf: now().toISOString(), asOfWAT: wat(now().getTime()),
          note: data
            ? `${records.note} Local placeholder checkout rows: no money moves on the local rail.`
            : records.note,
          payments, identityHidden: !isOwner(role),
          reconciliation: {
            total: payments.length, byStatus, mismatches,
            seededTotal: state.payments.length,
            ...extras,
            mismatchQueue: maskIdentity(records.mismatchQueue, session),
            rule: 'Entitlement only by signed webhook. A paid checkout with no mismatch reason is reconciled. A pending or underpaid checkout is awaiting the provider. The reconciliation poller plugs in with the payment vendors at deploy.',
          },
        });
      }
      if (path === '/api/board-runs' && req.method === 'GET') {
        const session = gate(req, res); if (!session) return;
        const history = boardHistory();
        return json(res, 200, {
          ok: true, status: history.status, note: history.note,
          runs: allBoardRuns(), incidents: allBoardIncidents(),
        });
      }

      if (path === '/api/operations/prepared-heads' && req.method === 'GET') {
        const session = gate(req, res, { permission: 'operations:view' }); if (!session) return; // rule-map: D36 effect=gate
        // Real caller: admin evidence derives from the audit chain,
        // board run history, incident queue and step-up window this
        // server already owns. Other surfaces stay missing by name.
        let auditChainVerified = false;
        try { auditChainVerified = auditLog.verify().ok === true; }
        catch { auditChainVerified = false; }
        return json(res, 200, adminPreparedHeads({
          auditEntries: state.audit,
          auditChainVerified,
          boardRuns: allBoardRuns(),
          incidents: allBoardIncidents(),
          incidentAckMechanism: ROUTES.find((route) => route.method === 'POST'
            && route.path === '/api/board-runs/incidents/:id/acknowledge'),
          stepUpWindowMs: STEP_UP_WINDOW_MS,
        }));
      }
      if (path === '/api/operations/prepared-heads/closeout' && req.method === 'POST') {
        const session = gate(req, res, { minRole: 'owner', stepUp: true, mutation: true, permission: 'operations:administer' }); if (!session) return; // rule-map: D36 effect=gate
        const body = await readBody(req); if (!body) return fail(res, 400, 'invalid_json');
        // Owner-only closeout. The gate exempts the owner, so
        // runOwnerCloseout re-checks owner role and the 5 minute
        // step-up itself. Admin artefacts come from this server and
        // the loaded board comes from the real daily run folder;
        // frontend and backend run their real observers inside the
        // combined caller. The chats bundle, mobile proof and
        // booking receipts load only from named artefact files in
        // that same run folder; an absent or unreadable artefact
        // stays missing by name and spend stays false. Before the
        // combined judgement, the production caller writes those
        // artefacts into the real run folder from the loaded
        // board and the observed-record input files in that
        // folder, but only for an owner inside the step-up window
        // with a bindings-only body, so no other caller can make
        // this server write artefact files. A missing input
        // refuses by name and clears any stale artefact.
        const closeoutNowMs = now().getTime();
        const boardDir = findBoardDir(env, defaultDailyRunsDir(env));
        const loadedBoard = loadBoard({ dir: boardDir, env, now: now() });
        const parsedCloseout = parseCloseoutRequest(body);
        const ownerSteppedUp = session.account?.role === 'owner'
          && session.steppedUpAt
          && closeoutNowMs - session.steppedUpAt
            <= CLOSEOUT_STEP_UP_WINDOW_MS;
        const artefactProduction = ownerSteppedUp && parsedCloseout.ok
          ? produceCloseoutArtefactsFromRunFolder({
            dir: boardDir,
            board: loadedBoard,
            expectedMobileHead: parsedCloseout.expectedMobile.head,
            nowMs: closeoutNowMs,
          })
          : null;
        let auditChainVerified = false;
        try { auditChainVerified = auditLog.verify().ok === true; }
        catch { auditChainVerified = false; }
        const result = await runOwnerCloseout({
          session, nowMs: closeoutNowMs, body,
          admin: {
            auditEntries: state.audit,
            auditChainVerified,
            boardRuns: allBoardRuns(),
            incidents: allBoardIncidents(),
            incidentAckMechanism: ROUTES.find((route) => route.method === 'POST'
              && route.path === '/api/board-runs/incidents/:id/acknowledge'),
            stepUpWindowMs: STEP_UP_WINDOW_MS,
          },
          loadBoard: () => loadedBoard,
          ...closeoutArtefactLoaders(() => boardDir),
        });
        if (artefactProduction) {
          result.body.artefact_production = {
            ok: artefactProduction.ok,
            written: Object.keys(artefactProduction.written),
            refused: artefactProduction.refused,
            missing: artefactProduction.missing,
          };
        }
        audit(session, 'operations.prepared_heads_closeout', 'prepared-heads',
          parsedCloseout.reason || 'Ran owner prepared-heads closeout',
          { status: result.status, ready: result.body.ready === true,
            spendAllowed: result.body.spend_allowed === true,
            missing: result.body.missing || null,
            artefactMissing: artefactProduction?.missing || null });
        return json(res, result.status, result.body);
      }
      if (path === '/api/home' && req.method === 'GET') {
        const session = gate(req, res, { permission: 'operations:view' }); if (!session) return;
        const audience = url.searchParams.get('audience')
          || session.account.role;
        const view = canViewAudience({ role: session.account.role, audience });
        audit(session, view.ok ? 'home.view' : 'home.view_refused',
          'god-mode-home', 'Viewed God Mode home record',
          { identityHiddenByDefault: !isOwner(session.account.role),
            audience, result: view.ok ? view.via : view.error });
        if (!view.ok) return fail(res, 403, view.error, { audience,
          audienceViews: AUDIENCE_VIEWS });
        const dailyRunsDir = defaultDailyRunsDir(env);
        const operations = buildOperations({ dailyRunsDir,
          now: now().getTime(),
          deliveryLedgerPath: env.GOAT_DELIVERY_LEDGER_PATH || null,
          backupManifestPath: env.GOAT_BACKUP_MANIFEST_PATH || null,
          injected: {
            tokenPass: env.tokenPass || null,
            paymentsOps: (() => { const records = safeAccountRecords();
              const payments = records?.payments || state.payments;
              return { state: records ? 'joined' : 'local_records_only',
                total: payments.length,
                paid: payments.filter((x) => SETTLED_PAYMENT_STATUSES.includes(x.status)).length,
                pending: payments.filter((x) => x.status === 'pending').length,
                mismatches: payments.filter((x) => x.reconciled === false).length,
                webhookReceived: null, webhookRejected: null,
                badSignatures: null, refunds: null, disputes: null }; })(),
          } });
        // Live grants only: expired, suspended and overdue
        // recertification grants must not widen the home record.
        const permissions = accountPermissions(session.account);
        return json(res, 200, { audienceView: audience,
          ...buildHomeRecord({ dailyRunsDir, operations,
            now: now().getTime(), role: session.account.role, permissions }) });
      }
      if (path === '/api/operations' && req.method === 'GET') {
        const session = gate(req, res, { permission: 'operations:view' }); if (!session) return;
        const audience = url.searchParams.get('audience')
          || session.account.role;
        const view = canViewAudience({ role: session.account.role, audience });
        audit(session, view.ok ? 'operations.view' : 'operations.view_refused',
          'operations-console', 'Viewed operations console',
          { identityHiddenByDefault: !isOwner(session.account.role),
            audience, result: view.ok ? view.via : view.error });
        if (!view.ok) return fail(res, 403, view.error, { audience,
          audienceViews: AUDIENCE_VIEWS });
        return json(res, 200, { ok: true, audienceView: audience,
          audienceViews: AUDIENCE_VIEWS,
          ...buildOperations({ dailyRunsDir: defaultDailyRunsDir(env),
            now: now().getTime(),
            deliveryLedgerPath: env.GOAT_DELIVERY_LEDGER_PATH || null,
            backupManifestPath: env.GOAT_BACKUP_MANIFEST_PATH || null,
            injected: {
              modelReceipts: env.modelReceipts || [],
              tokenPass: env.tokenPass || null,
              queues: [
                ['challenge', state.challengeQueue], ['code_hub', state.codeHubQueue],
                ['support', state.supportQueue], ['incidents', state.incidents],
                ['notifications_dead_letter', notificationRouter.state().deadLetters],
              ].map(([name, rows]) => ({ name, depth: rows.length,
                ageMinutes: null, state: rows.length ? 'open' : 'clear' })),
              securityEvents: deniedAttempts.slice(-50).map((event) => ({
                at: event.at, kind: 'access_denied', section: event.permission || null })),
              paymentsOps: (() => { const records = safeAccountRecords();
                const payments = records?.payments || state.payments;
                return { state: records ? 'joined' : 'local_records_only',
                  total: payments.length,
                  paid: payments.filter((x) => SETTLED_PAYMENT_STATUSES.includes(x.status)).length,
                  pending: payments.filter((x) => x.status === 'pending').length,
                  mismatches: payments.filter((x) => x.reconciled === false).length,
                  webhookReceived: null, webhookRejected: null,
                  badSignatures: null, refunds: null, disputes: null }; })(),
              business: (() => { const records = safeAccountRecords();
                return { state: records ? 'joined' : 'unknown',
                  subscribers: records?.users?.length ?? null,
                  entitlements: records?.entitlements?.length ?? null,
                  supportOpen: state.supportQueue.length,
                  moderationOpen: state.challengeQueue.length + state.codeHubQueue.length,
                  announcements: (() => { const s = annRecords();
                    return s.corrupt ? null : s.announcements.length; })() }; })(),
              accountsAggregate: (() => { const records = safeAccountRecords();
                const groups = {};
                for (const user of records?.users || []) {
                  const tier = String(user.tier || 'unknown');
                  groups[tier] = (groups[tier] || 0) + 1;
                }
                return { groups }; })(),
              businessMetrics: (() => { const records = safeAccountRecords();
                if (!records) return summarizeBusiness({});
                return summarizeBusiness({
                  users: mergedUsers(records), payments: mergedPayments(records),
                  entitlements: mergedEntitlements(records),
                  costPerPaidUser: costReport().costPerPaidUser }); })(),
              analytics: (() => { const view = analyticsForActor(
                  analyticsActor(session),
                  { env, clarityProjectId: savedClarityProjectId });
                const joined = (part) => part.state === 'connected'
                  ? { state: 'connected' }
                  : { state: part.state === 'not_permitted'
                      ? 'not_permitted' : 'unknown' };
                return { umami: joined(view.umami),
                  clarity: joined(view.clarity),
                  note: 'Umami and Clarity read unknown unless joined. '
                    + 'Counts stay in the Analytics tab under its own permissions.' }; })(),
              vendorHealth: vendorReport().map((vendor) => ({
                name: vendor.name, configured: vendor.configured,
                state: vendor.health, note: 'Setting presence and feed reporting only. No live call is claimed.' })),
              deliveryChannels: notificationRouter.state().receipts.map((r) => ({
                channel: r.channel, state: r.state, at: r.at })),
              scheduledJobs: env.scheduledJobs || [],
              failureLoop: { state: allBoardIncidents().some((x) => x.status === 'open')
                ? 'open_incidents' : 'no_open_withheld_incident',
                open: allBoardIncidents().filter((x) => x.status === 'open').length,
                rootCauses: allBoardIncidents().filter((x) => x.status === 'open')
                  .flatMap((x) => x.cause || []).slice(0, 20),
                recurrence: null, permanentTests: null,
                note: 'Withheld incidents join here. Recurrence and permanent test proof need the failure record.' },
            } }),
          restrictions: effectiveRestrictions(godModeRestrictions, now().getTime()),
          purposes: PURPOSES });
      }
      if (path === '/api/operations/demo' && req.method === 'GET') {
        const session = gate(req, res, { permission: 'operations:view' }); if (!session) return;
        audit(session, 'operations.demo_view', 'operations-console',
          'Viewed demonstration operations console', {});
        return json(res, 200, { ok: true, ...demoOperations() });
      }
      if (path === '/api/operations/restrictions' && req.method === 'GET') {
        const session = gate(req, res, { permission: 'operations:view' }); if (!session) return;
        audit(session, 'operations.restrictions_view', 'restrictions',
          'Viewed granular restriction toggles', {});
        return json(res, 200, { ok: true,
          restrictions: effectiveRestrictions(godModeRestrictions, now().getTime()) });
      }
      if (path === '/api/operations/injected-failure-proof' && req.method === 'GET') {
        const session = gate(req, res, { minRole: 'operator', permission: 'operations:operate' }); if (!session) return;
        const proof = injectedFailureProof();
        audit(session, 'operations.injected_failure_proof', 'operations-console',
          'Ran injected failure proof', { named: proof.named });
        return json(res, 200, { ok: proof.ok, ...proof });
      }
      if (path === '/api/operations/auto-repair-proof' && req.method === 'GET') {
        const session = gate(req, res, { minRole: 'operator', permission: 'operations:operate' }); if (!session) return;
        const proof = await injectedBreakProof();
        audit(session, 'operations.auto_repair_proof', 'operations-console',
          'Ran instant auto-repair injected break proof',
          { ok: proof.ok, cases: proof.cases.length,
            score: repairDailyScore(proof.auditEntries) });
        return json(res, 200, { ok: proof.ok, cases: proof.cases,
          score: repairDailyScore(proof.auditEntries) });
      }
      if (path === '/api/operations/auto-repair' && req.method === 'POST') {
        const body = await readBody(req); if (!body) return fail(res, 400, 'invalid_json');
        const session = gate(req, res, { minRole: 'operator', stepUp: true,
          permission: 'operations:operate', reason: body.reason, mutation: true }); if (!session) return;
        const assignment = assignRepair(body, { mode: repairController.effectiveMode() });
        audit(session, assignment.ok ? 'auto_repair.assigned' : 'auto_repair.refused',
          String(body.target || body.trigger || 'auto-repair'), body.reason,
          { trigger: body.trigger || null, severity: assignment.severity || null,
            breakClass: assignment.breakClass || null,
            model: assignment.model || null, checker: assignment.checker || null,
            needsPeterApproval: Boolean(assignment.needsPeterApproval),
            refusedTouch: assignment.refusedTouch || null });
        const raised = await incidentDispatcher.raise({
          trigger: body.trigger, target: body.target || body.trigger,
          task: body.task || `Manual repair request: ${body.trigger}`,
          touches: Array.isArray(body.touches) ? body.touches : [],
          action: body.action || null,
          breakClass: body.breakClass || null,
          evidenceRefs: Array.isArray(body.evidenceRefs)
            ? body.evidenceRefs : ['manual-endpoint'],
          idempotencyKey: body.idempotencyKey || undefined,
        }, { source: 'manual-endpoint' });
        if (!assignment.ok) {
          return json(res, 403, { ok: false, assignment,
            queueItem: raised.item });
        }
        const dispatch = await incidentDispatcher.dispatchQueued();
        const queueItem = incidentDispatcher.queue()
          .find((row) => row.id === raised.item.id) || raised.item;
        return json(res, 200, { ok: true, assignment, queueItem,
          duplicate: raised.duplicate, dispatch: dispatch.reason || null });
      }
      if (path === '/api/operations/incident-queue' && req.method === 'GET') {
        const session = gate(req, res, { permission: 'operations:view' }); if (!session) return;
        audit(session, 'operations.incident_queue_view', 'incident-queue',
          'Viewed incident auto-caller queue', {});
        return json(res, 200, { ok: true,
          mode: incidentDispatcher.mode(),
          store: incidentDispatcher.storeStatus(),
          queue: incidentDispatcher.queue() });
      }
      if (path === '/api/operations/incident-sweep' && req.method === 'POST') {
        const body = await readBody(req); if (!body) return fail(res, 400, 'invalid_json');
        const session = gate(req, res, { minRole: 'operator', stepUp: true,
          permission: 'operations:operate', reason: body.reason, mutation: true }); if (!session) return;
        const result = await sweepIncidents();
        audit(session, 'operations.incident_sweep', 'incident-queue',
          body.reason, { raised: result.raised.length,
            duplicates: result.raised.filter((r) => r.duplicate).length,
            mode: result.mode });
        return json(res, 200, { ok: true, mode: result.mode,
          raised: result.raised.map((r) => ({ id: r.item.id,
            trigger: r.item.trigger, state: r.item.state,
            duplicate: r.duplicate })),
          queue: result.queue });
      }
      if (path === '/api/operations/autonomous' && req.method === 'GET') {
        const session = gate(req, res, { permission: 'operations:view' }); if (!session) return;
        audit(session, 'operations.autonomous_view', 'autonomous-operations',
          'Viewed autonomous operations tasks and digest record', {});
        return json(res, 200, { ok: true,
          store: autonomousStore.status,
          lastSweep: autonomousStore.lastSweep(),
          tasks: autonomousStore.tasks(),
          digests: autonomousStore.digests() });
      }
      if (path === '/api/operations/autonomous-sweep' && req.method === 'POST') {
        const body = await readBody(req); if (!body) return fail(res, 400, 'invalid_json');
        const session = gate(req, res, { minRole: 'operator', stepUp: true,
          permission: 'operations:operate', reason: body.reason, mutation: true }); if (!session) return;
        let result;
        try {
          result = runAutonomousSweep({ store: autonomousStore,
            auditStore: auditLog, ...autonomousInput() });
        } catch (error) {
          return fail(res, 503, 'autonomous_store_corrupt',
            { detail: String(error?.message || error) });
        }
        audit(session, 'operations.autonomous_sweep',
          'autonomous-operations', body.reason,
          { state: result.state, created: result.created,
            duplicates: result.duplicates,
            boardPause: result.boardPause.window });
        return json(res, 200, { ok: true, state: result.state,
          boardPause: result.boardPause, created: result.created,
          duplicates: result.duplicates,
          proposedTaskCount: result.proposedTaskCount,
          existingIncidentTasks: result.existingIncidentTasks,
          unknownStages: result.unknownStages,
          sources: result.sources, qualityNote: result.qualityNote,
          digest: result.digest, ceoSeam: result.ceoSeam,
          tasks: result.storedTasks });
      }
      if (path === '/api/operations/personal-record' && req.method === 'POST') {
        const body = await readBody(req); if (!body) return fail(res, 400, 'invalid_json');
        const session = gate(req, res, { minRole: 'support', permission: 'support:operate',
          purpose: body.purpose, caseReference: body.caseReference }); if (!session) return;
        const result = openPersonalRecord({ purpose: body.purpose,
          caseReference: body.caseReference, restrictions: godModeRestrictions,
          actorRole: session.account.role, audience: body.audience || null,
          now: now().getTime() });
        try {
          audit(session, result.ok ? 'operations.personal_record_opened'
            : 'operations.personal_record_refused', String(body.recordReference || 'masked'),
            body.reason || 'Personal record opening request',
            { purpose: body.purpose || null, caseReference: body.caseReference || null,
              result: result.ok ? (result.masked ? 'allowed_masked' : 'allowed_owner_unfettered') : result.error });
        } catch {
          return fail(res, 503, 'audit_store_corrupt',
            { hint: 'Audit write failed. No personal fields are shown unaudited.' });
        }
        if (!result.ok) return fail(res, 422, result.error);
        return json(res, 200, { ok: true, ...result,
          record: { reference: String(body.recordReference || 'masked'),
            identity: result.identityVisible
              ? (result.masked ? 'visible_by_toggle' : 'visible_to_owner') : 'hidden',
            fields: result.masked ? 'masked_summary_only' : 'full_record' } });
      }
      if (path === '/api/operations/export' && req.method === 'POST') {
        const body = await readBody(req); if (!body) return fail(res, 400, 'invalid_json');
        const session = gate(req, res, { minRole: 'admin', stepUp: true,
          permission: 'operations:export', reason: body.reason, mutation: true,
          purpose: body.purpose, caseReference: body.caseReference }); if (!session) return;
        const approverKnown = Object.values(ACCOUNTS)
          .some((account) => account.id === body.secondApprover);
        if (!isOwner(session.account.role) && !approverKnown) {
          audit(session, 'operations.export_refused', 'export', body.reason,
            { result: 'second_approver_unknown' });
          return fail(res, 422, 'second_approver_unknown');
        }
        const result = requestExport({ purpose: body.purpose,
          caseReference: body.caseReference, secondApprover: body.secondApprover,
          actor: session.account.id, actorRole: session.account.role,
          recipient: body.recipient, expiresAt: body.expiresAt,
          retention: body.retention, restrictions: godModeRestrictions,
          now: now().getTime() });
        audit(session, result.ok ? 'operations.export_approved'
          : 'operations.export_refused', 'export', body.reason,
          { purpose: body.purpose || null, result: result.ok ? 'approved' : result.error });
        if (!result.ok) return fail(res, 422, result.error);
        const exportRecord = { id: `export-${Date.now()}-${exportRecords.length + 1}`,
          actor: session.account.id, secondApprover: body.secondApprover || null,
          purpose: body.purpose || null, caseReference: body.caseReference || null,
          recipient: body.recipient || null, expiresAt: body.expiresAt || null,
          retention: body.retention || null,
          state: 'approved_not_sent', createdAt: now().toISOString(),
          deletionState: 'retained_until_expiry_then_delete' };
        exportRecords.push(exportRecord);
        try { persistAccess(); } catch {
          exportRecords.pop();
          return fail(res, 503, 'access_store_unavailable');
        }
        let exportAlert = { source: 'operations-export', state: 'recorded' };
        try {
          if (effectiveRestrictions(godModeRestrictions, now().getTime())
            .alert_routing.enabled) {
            const routed = await notificationRouter.route({
              severity: 'money_or_account', source: 'operations-export',
              section: 'operations', soundUsers: soundAllowlist('operations') });
            exportAlert = { source: 'operations-export',
              state: routed.ok ? 'routed_or_dead_lettered' : 'refused',
              deduplicated: routed.deduplicated === true,
              receipts: (routed.receipts || []).map((r) => r.channel + ':' + r.state),
              note: 'Slack delivery waits on Peter capture. Until then this alert is recorded locally with its dead letter, never claimed delivered.' };
            try { persistAccess(); } catch { /* health names corrupt store */ }
          } else {
            exportAlert = { source: 'operations-export',
              state: 'alert_routing_disabled_by_restriction' };
          }
        } catch {
          exportAlert = { source: 'operations-export', state: 'alert_failed' };
        }
        audit(session, 'operations.export_alert', exportRecord.id, body.reason,
          { alertState: exportAlert.state });
        return json(res, 200, { ok: true, ...result, exportRecord, exportAlert });
      }
      const restrictionMatch = path.match(/^\/api\/operations\/restrictions\/([a-z_-]+)$/);
      if (restrictionMatch && req.method === 'POST') {
        const body = await readBody(req); if (!body) return fail(res, 400, 'invalid_json');
        const session = gate(req, res, { minRole: 'admin', stepUp: true,
          permission: 'operations:administer', reason: body.reason, mutation: true }); if (!session) return;
        const result = applyRestrictionToggle(godModeRestrictions, {
          name: restrictionMatch[1], enabled: body.enabled,
          actor: session.account.id, actorRole: session.account.role,
          reason: body.reason, secondApprover: body.secondApprover ?? null,
          assignedRoles: body.assignedRoles ?? null,
          expiresAt: body.expiresAt, now: now().getTime() });
        audit(session, result.ok ? 'operations.restriction_changed'
          : 'operations.restriction_refused', restrictionMatch[1], body.reason,
          { enabled: Boolean(body.enabled), result: result.ok ? 'changed' : result.error });
        if (!result.ok) return fail(res, 400, result.error);
        const beforeRestrictions = godModeRestrictions;
        godModeRestrictions = result.state;
        try { persistAccess(); } catch {
          godModeRestrictions = beforeRestrictions;
          return fail(res, 503, 'access_store_unavailable');
        }
        return json(res, 200, { ok: true,
          restrictions: effectiveRestrictions(godModeRestrictions, now().getTime()) });
      }
      if (path === '/api/agents' && req.method === 'GET') {
        const session = gate(req, res, { minRole: 'operator',
          permission: 'agents:view' }); if (!session) return;
        const [status, listed] = await Promise.all([
          herdrClient.status(), herdrClient.listAgents()]);
        const liveAgents = Array.isArray(listed.result)
          ? listed.result
          : (listed.result?.agents || listed.result?.result?.agents || []);
        const view = buildAgentsConsole({
          herdr: status.ok || listed.ok ? {
            state: 'running', session: env.HERDR_SESSION || 'default',
            version: status.result?.version || null,
          } : null,
          agents: listed.ok ? liveAgents : [],
          receipts: env.modelReceipts || [],
          tokenPass: env.tokenPass || null,
          repairQueue: agentRepairStore.queue(),
          dailyRepairScore: agentDailyScore(),
          repairState: { status: agentRepairStore.status,
            durable: ['durable', 'neon', 'local-development-file']
              .includes(agentRepairStore.status) },
          repairControl: repairController.tick(now().getTime()),
          now: now().getTime(),
        });
        const paperclip = buildPaperclipStatus({
          configured: Boolean(paperclipClient),
          companyId: env.paperclipCompanyId || 'goat-company',
          mappingCount: paperclipMappingStore.list().length,
          now: now().getTime(),
        });
        audit(session, 'agents.view', 'herdr-agents-console',
          'Viewed Herdr managed agents console',
          { herdrState: view.herdr.state, agents: view.counts.total,
            blocked: view.counts.blocked,
            tokenPassState: view.tokenPass.state,
            paperclipState: paperclip.state });
        return json(res, 200, { ok: true, ...view, paperclip });
      }
      if (path === '/api/agents/injected-proof' && req.method === 'GET') {
        const session = gate(req, res, { minRole: 'operator',
          permission: 'agents:view' }); if (!session) return;
        const proof = await injectedAgentsProof();
        audit(session, 'agents.injected_proof', 'herdr-agents-console',
          'Ran Herdr agents injected failure proof', { ok: proof.ok });
        return json(res, 200, { ok: proof.ok, ...proof });
      }
      if (path === '/api/agents/dispatch-repair' && req.method === 'POST') {
        const body = await readBody(req); if (!body) return fail(res, 400, 'invalid_json');
        const session = gate(req, res, { minRole: 'operator', stepUp: true,
          permission: 'agents:operate', reason: body.reason,
          mutation: true }); if (!session) return;
        const result = await dispatchRepairViaHerdr(body, {
          client: herdrClient, cwd: env.HERDR_WORKSPACE_CWD || null,
          now: now().getTime(),
          notify: async (note) => {
            const routed = await notificationRouter.route({
              severity: note.severity, source: 'herdr-agents',
              section: 'agents', soundUsers: soundAllowlist('agents') });
            try { persistAccess(); } catch { /* named in health */ }
            return routed;
          },
        });
        audit(session, result.ok ? 'agents.repair_dispatched'
          : 'agents.repair_dispatch_refused',
        String(body.target || body.trigger || 'agents'), body.reason,
        { stage: result.stage, error: result.error || null,
          workerName: result.workerName || null,
          reviewerName: result.reviewerName || null,
          needsPeterApproval: Boolean(result.needsPeterApproval) });
        return json(res, result.ok ? 200 : 403, result);
      }
      if (path === '/api/agents/dispatch-paperclip' && req.method === 'POST') {
        const body = await readBody(req); if (!body) return fail(res, 400, 'invalid_json');
        const session = gate(req, res, { minRole: 'operator', stepUp: true,
          permission: 'agents:operate', reason: body.reason,
          mutation: true }); if (!session) return;
        const result = await dispatchRepairViaPaperclip(body, {
          client: paperclipClient,
          mappingStore: paperclipMappingStore,
          driverConfig: paperclipDriverConfig,
          ceoAgentId: env.paperclipCeoAgentId || null,
          claimBarrier: adminStorage
            ? () => flushAdminStorage() : null,
          auditStore: auditLog,
          now: now().getTime(),
          notify: async (note) => notificationRouter.route({
            severity: note.severity, source: 'paperclip-dispatch',
            title: 'Repair dispatched', section: 'agents',
            soundUsers: [{ id: session.account.id,
              role: session.account.role, soundSections: ['agents'] }],
          }),
        });
        audit(session, result.ok ? 'agents.paperclip_dispatched'
          : 'agents.paperclip_dispatch_held',
        String(body.incidentId || body.trigger || 'paperclip'), body.reason,
        { stage: result.stage, error: result.error || null,
          issueId: result.issueId || result.mapping?.issueId || null,
          needsPeterApproval: Boolean(result.needsPeterApproval) });
        return json(res, result.ok ? 200 : 409, result);
      }
      if (path === '/api/agents/prompt' && req.method === 'POST') {
        const body = await readBody(req); if (!body) return fail(res, 400, 'invalid_json');
        const session = gate(req, res, { minRole: 'operator', stepUp: true,
          permission: 'agents:operate', reason: body.reason,
          mutation: true }); if (!session) return;
        const target = String(body.target || '').trim();
        const text = body.simplicityOnly
          ? PROMPT_TEMPLATES.simplicity
          : String(body.text || '').trim().slice(0, 4000);
        if (!target || !text) return fail(res, 422, 'target_and_text_required');
        const result = await herdrClient.promptAgent({ target, text });
        audit(session, result.ok ? 'agents.prompted' : 'agents.prompt_refused',
          target, body.reason,
          { simplicityOnly: Boolean(body.simplicityOnly),
            error: result.error || null });
        return json(res, result.ok ? 200 : 502,
          { ok: result.ok, error: result.error || null, target });
      }
      if (path === '/api/agents/auto-repair/detect' && req.method === 'POST') {
        const body = await readBody(req); if (!body) return fail(res, 400, 'invalid_json');
        const session = gate(req, res, { minRole: 'operator', stepUp: true,
          permission: 'agents:operate', reason: body.reason,
          mutation: true }); if (!session) return;
        if (agentRepairStore.status === 'corrupt') return agentRepairUnavailable(res);
        const actionByTrigger = {
          withheld_board: 'retry', health_failure: 'restart',
          booking_mismatch: 'rebuild_derived_records',
          delivery_failure: 'retry', vendor_spike: 'retry',
          scoring_anomaly: 'rebuild_derived_records',
        };
        const events = detectRepairTriggers(body.signals || {});
        const queued = [];
        try {
          for (const event of events) {
            const assignment = assignRepair({
              ...event, action: actionByTrigger[event.trigger] },
            { mode: repairController.effectiveMode() });
            const item = agentRepairStore.enqueue({
              ...event, action: actionByTrigger[event.trigger],
              owner: assignment.owner || null,
              mode: assignment.mode || repairController.effectiveMode(),
              executor: assignment.executor || assignment.owner || null,
              leaseState: assignment.mode === 'connected'
                ? 'awaiting_ceo_acknowledgement' : 'leased',
              executionScope: assignment.executionScope || null,
              directiveTarget: assignment.directiveTarget || null,
              model: assignment.model || null,
              checker: assignment.checker || null,
              state: assignment.ok ? 'queued' : 'refused',
              needsPeterApproval: Boolean(assignment.needsPeterApproval),
            });
            if (assignment.ok) {
              repairController.enqueue({ id: item.id, severity: event.severity,
                trigger: event.trigger, action: item.action,
                target: event.target });
            }
            queued.push(item);
            audit(session, 'auto_repair.detected', event.target, body.reason,
              { trigger: event.trigger, severity: event.severity,
                breakClass: event.breakClass, queueId: item.id,
                queuePosition: item.queuePosition, outcome: 'detected' });
          }
        } catch { return agentRepairUnavailable(res); }
        return json(res, 201, { ok: true, events, queued,
          queue: agentRepairStore.queue(), dailyRepairScore: agentDailyScore(),
          repairControl: repairController.snapshot() });
      }
      if (path === '/api/agents/auto-repair/execute' && req.method === 'POST') {
        const body = await readBody(req); if (!body) return fail(res, 400, 'invalid_json');
        const session = gate(req, res, { minRole: 'operator', stepUp: true,
          permission: 'agents:operate', reason: body.reason,
          mutation: true }); if (!session) return;
        if (agentRepairStore.status === 'corrupt') return agentRepairUnavailable(res);
        if (!body.queueId) return fail(res, 422, 'repair_queue_id_required', {
          hint: 'Repair executes or hands over a detected queue item only. The dispatcher keeps queueing in both modes.' });
        // Serial discipline covers every execution branch. The
        // Herdr claim moves the head out of queued before dispatch
        // is awaited, so the waiting list alone would let the next
        // item start beside a starting worker. Any dispatching or
        // running item, or the deterministic execution flag, holds
        // the line until that execution finishes.
        if (repairExecutionActive
          || agentRepairStore.queue().some((item) =>
            ['dispatching_herdr', 'running'].includes(item.state))) {
          return json(res, 409, { ok: false, error: 'repair_already_running',
            queue: agentRepairStore.queue(),
            note: 'Repairs run one at a time in named order.' });
        }
        const queueItem = agentRepairStore.queue()
          .find((item) => item.id === body.queueId) || null;
        if (!queueItem) return fail(res, 404, 'repair_queue_item_not_found');
        const waiting = agentRepairStore.queue()
          .filter((item) => item.state === 'queued');
        if (!waiting.some((item) => item.id === queueItem.id)) {
          return json(res, 409, { ok: false,
            error: 'repair_queue_item_not_waiting',
            queue: agentRepairStore.queue() });
        }
        if (queueItem.id !== waiting[0].id) {
          return json(res, 409, { ok: false, error: 'serial_queue_wait',
            queuePosition: queueItem.queuePosition,
            headQueueId: waiting[0].id,
            queue: agentRepairStore.queue(),
            note: 'Repairs run one at a time in named order. Execute the waiting head first.' });
        }
        const action = body.action || queueItem.action;
        const event = {
          trigger: queueItem.trigger,
          breakClass: queueItem.breakClass,
          severity: queueItem.severity,
          action, target: queueItem.target,
          touches: Array.isArray(body.touches) ? body.touches : [],
        };
        const repairMode = repairController.effectiveMode();
        if (repairMode === 'connected') {
          const assignment = assignRepair(event, { mode: repairMode });
          if (!assignment.ok) {
            agentRepairStore.updateQueue(queueItem.id, {
              state: 'refused', outcome: 'refused_for_peter',
              error: assignment.error, needsPeterApproval: true,
              mode: repairMode, executor: 'peter',
              leaseState: 'refused_forbidden_touch',
            });
            audit(session, 'agents.auto_repair_execution_refused',
              String(event.target || event.trigger || 'auto-repair'),
              body.reason, { queueId: queueItem.id, mode: repairMode,
                error: assignment.error,
                refusedTouch: assignment.refusedTouch || null });
            return json(res, 403, { ok: false, assignment, audited: true,
              queue: agentRepairStore.queue(),
              queueItem: agentRepairStore.queue()
                .find((item) => item.id === queueItem.id) || null,
              repairControl: repairController.snapshot() });
          }
          const handed = repairController.enqueue({
            id: queueItem.id, severity: queueItem.severity,
            trigger: queueItem.trigger, action, target: queueItem.target });
          agentRepairStore.updateQueue(queueItem.id, {
            state: 'waiting_paperclip_ceo',
            outcome: 'awaiting_ceo_acknowledgement', error: null,
            owner: 'paperclip_ceo', mode: repairMode,
            executor: 'paperclip_ceo',
            leaseState: handed.task?.leaseState
              || 'awaiting_ceo_acknowledgement',
            executionScope: assignment.executionScope,
            directiveTarget: 'paperclip_ceo', model: null, checker: null,
            needsPeterApproval: false,
          });
          audit(session, 'agents.auto_repair_handed_to_paperclip_ceo',
            String(event.target || event.trigger || 'auto-repair'),
            body.reason, { queueId: queueItem.id, mode: repairMode,
              executor: 'paperclip_ceo', action });
          return json(res, 202, { ok: true, handedOver: true,
            status: 'awaiting_ceo_acknowledgement', assignment,
            audited: true, scope: 'paperclip_ceo_execution',
            queue: agentRepairStore.queue(),
            queueItem: agentRepairStore.queue()
              .find((item) => item.id === queueItem.id) || null,
            repairControl: repairController.snapshot(),
            dailyRepairScore: agentDailyScore() });
        }
        if (['fix_joining_plumbing', 'add_regression_tests'].includes(action)) {
          const assignment = assignRepair(event, { mode: 'standalone' });
          if (!assignment.ok) {
            agentRepairStore.updateQueue(queueItem.id, {
              state: 'refused', outcome: 'refused_for_peter',
              error: assignment.error, needsPeterApproval: true,
              mode: 'standalone', executor: 'peter',
              leaseState: 'refused_forbidden_touch',
            });
            return json(res, 403, { ok: false, assignment, audited: true,
              queue: agentRepairStore.queue(),
              queueItem: agentRepairStore.queue()
                .find((item) => item.id === queueItem.id) || null });
          }
          repairController.enqueue({ id: queueItem.id,
            severity: queueItem.severity, trigger: queueItem.trigger,
            action, target: queueItem.target });
          // Durable claim before Herdr starts. The dispatching
          // state commits first, so a crash after worker start
          // resurrects the item as unknown, never as queued work
          // that executes twice. A failed commit refuses dispatch.
          agentRepairStore.updateQueue(queueItem.id, {
            state: 'dispatching_herdr', outcome: 'dispatch_claimed',
            error: null, owner: 'herdr_repair_agent',
            mode: 'standalone', executor: 'herdr_repair_agent',
            leaseState: 'leased',
            attempts: (queueItem.attempts || 0) + 1,
          });
          if (adminStorage) {
            try {
              await flushAdminStorage();
            } catch {
              agentRepairStore.updateQueue(queueItem.id, {
                state: 'queued', outcome: 'claim_commit_failed',
                error: 'repair_claim_commit_failed',
                leaseState: 'claim_commit_failed',
              });
              return fail(res, 503, 'repair_claim_commit_failed', {
                hint: 'The repair claim could not commit, so no worker was started. Repair storage, then retry.',
              });
            }
          }
          const dispatched = await dispatchRepairViaHerdr({
            ...event,
            task: body.task || `Repair ${event.trigger} on ${event.target || 'the named target'}.`,
          }, {
            client: herdrClient, cwd: env.HERDR_WORKSPACE_CWD || null,
            now: now().getTime(), auditStore: auditLog,
          });
          agentRepairStore.updateQueue(queueItem.id, {
            state: dispatched.ok ? 'dispatched_herdr' : 'failed',
            outcome: dispatched.ok ? 'standalone_herdr_dispatched'
              : (dispatched.error || dispatched.stage || 'dispatch_failed'),
            error: dispatched.ok ? null
              : (dispatched.error || dispatched.stage || 'dispatch_failed'),
            owner: 'herdr_repair_agent', mode: 'standalone',
            executor: 'herdr_repair_agent',
            leaseState: dispatched.ok ? 'leased' : 'dispatch_failed',
            executionScope: assignment.executionScope,
            directiveTarget: 'herdr_repair_agent',
            model: assignment.model, checker: assignment.checker,
            attempts: (queueItem.attempts || 0) + 1,
            needsPeterApproval: Boolean(dispatched.needsPeterApproval),
          });
          audit(session, dispatched.ok
            ? 'agents.auto_repair_dispatched_standalone'
            : 'agents.auto_repair_dispatch_refused',
          String(event.target || event.trigger || 'auto-repair'),
          body.reason, { queueId: queueItem.id, mode: 'standalone',
            executor: 'herdr_repair_agent', action,
            stage: dispatched.stage || null,
            error: dispatched.error || null });
          return json(res, dispatched.ok ? 202 : 403, {
            ok: dispatched.ok, dispatched: dispatched.ok,
            status: dispatched.ok ? 'dispatched_herdr' : 'dispatch_failed',
            assignment, dispatch: dispatched, audited: true,
            scope: 'standalone_herdr_repair',
            queue: agentRepairStore.queue(),
            queueItem: agentRepairStore.queue()
              .find((item) => item.id === queueItem.id) || null,
            repairControl: repairController.snapshot(),
            dailyRepairScore: agentDailyScore() });
        }
        const snapshot = agentRepairStore.snapshot();
        let executionScope = 'repair_queue';
        const internalHandler = async (assignment) => {
          const external = env.deterministicRepairHandlers?.[assignment.action]
            || (assignment.action === 'rebuild'
              ? env.deterministicRepairHandlers?.rebuild_derived_records : null);
          if (typeof external === 'function') {
            executionScope = 'injected_deterministic_handler';
            const result = await external(assignment, event, {
              queueItem, store: agentRepairStore });
            return { scope: executionScope, ...result,
              rollback: result?.rollback || (async () => {
                agentRepairStore.restore(snapshot);
              }) };
          }
          const outcomeByAction = {
            restart: 'restart_requested', retry: 'retry_requested',
            requeue: 'requeued', rebuild: 'derived_records_rebuilt',
            rebuild_derived_records: 'derived_records_rebuilt',
          };
          if (!outcomeByAction[assignment.action]) {
            return { ok: false, error: 'unknown_repair_action',
              scope: 'repair_queue',
              note: 'Deterministic repair covers restart, retry, requeue, and rebuild. Agent repair actions dispatch through Herdr standalone or pass to the Paperclip Chief Executive Officer when connected.' };
          }
          agentRepairStore.updateQueue(queueItem.id, {
            state: 'running', attempts: (queueItem.attempts || 0) + 1,
            outcome: outcomeByAction[assignment.action],
            rollbackState: 'available' });
          return { ok: true, scope: 'repair_queue',
            rollback: async () => { agentRepairStore.restore(snapshot); } };
        };
        // Durable claim before any deterministic handler runs,
        // injected or built in. The running state commits first,
        // so a crash during the handler resurrects the item as
        // unknown after restart, never as queued work that runs
        // the handler twice. A failed commit refuses execution.
        repairExecutionActive = true;
        agentRepairStore.updateQueue(queueItem.id, {
          state: 'running', outcome: 'dispatch_claimed',
          error: null, attempts: (queueItem.attempts || 0) + 1,
          owner: 'god_mode_deterministic', mode: 'standalone',
          executor: 'god_mode_deterministic', leaseState: 'leased',
        });
        if (adminStorage) {
          try {
            await flushAdminStorage();
          } catch {
            repairExecutionActive = false;
            agentRepairStore.updateQueue(queueItem.id, {
              state: 'queued', outcome: 'claim_commit_failed',
              error: 'repair_claim_commit_failed',
              leaseState: 'claim_commit_failed',
            });
            return fail(res, 503, 'repair_claim_commit_failed', {
              hint: 'The repair claim could not commit, so no handler was run. Repair storage, then retry.',
            });
          }
        }
        let result;
        try {
          result = await executeRepair(event, {
            auditStore: auditLog,
            handlers: {
              restart: internalHandler, retry: internalHandler,
              requeue: internalHandler, rebuild: internalHandler,
              rebuild_derived_records: internalHandler,
            },
            runTests: typeof env.repairTestRunner === 'function'
              ? env.repairTestRunner
              : async () => ({ ok: agentRepairStore.status !== 'corrupt'
                  && auditLog.verify().ok,
                passed: 1,
                check: 'repair queue persisted and audit chain verifies' }),
            now: now().getTime(), mode: 'standalone',
          });
        } finally {
          repairExecutionActive = false;
        }
        try {
          agentRepairStore.updateQueue(queueItem.id, {
            state: result.ok ? 'done'
              : result.needsPeterApproval ? 'refused'
              : result.needsPaperclipCeo ? 'waiting_paperclip_ceo' : 'failed',
            outcome: result.ok ? 'repaired'
              : result.needsPeterApproval ? 'refused_for_peter'
              : result.needsPaperclipCeo ? 'needs_paperclip_ceo'
              : (result.error || 'failed'),
            error: result.ok ? null : (result.error || 'failed'),
            needsPeterApproval: Boolean(result.needsPeterApproval),
            gateState: result.mergeReady ? 'exact_head_gate_pending'
              : 'not_merge_ready',
            rollbackState: result.rolledBack ? 'rolled_back' : 'available',
            mode: 'standalone', executor: 'god_mode_deterministic',
            leaseState: result.ok ? 'released' : 'leased',
          });
          if (result.ok) {
            repairController.enqueue({ id: queueItem.id,
              severity: queueItem.severity, trigger: queueItem.trigger,
              action, target: queueItem.target });
            repairController.complete(queueItem.id, {
              executor: 'herdr_repair_agent', outcome: 'repaired' });
          }
        } catch { return agentRepairUnavailable(res); }
        audit(session, result.ok ? 'agents.auto_repair_executed'
          : 'agents.auto_repair_execution_refused',
          String(event.target || event.trigger || 'auto-repair'), body.reason,
          { trigger: event.trigger || null, severity: event.severity || null,
            breakClass: event.breakClass || null, action,
            queueId: queueItem.id, scope: executionScope,
            needsPeterApproval: Boolean(result.needsPeterApproval),
            mergeReady: Boolean(result.mergeReady),
            rolledBack: Boolean(result.rolledBack), error: result.error || null });
        return json(res, result.ok ? 200 : 403, { ...result,
          audited: true, scope: executionScope,
          rollbackState: result.rolledBack ? 'rolled_back' : 'available',
          gateState: result.mergeReady ? 'exact_head_gate_pending'
            : 'not_merge_ready',
          queue: agentRepairStore.queue(),
          queueItem: agentRepairStore.queue()
            .find((item) => item.id === queueItem.id) || null,
          dailyRepairScore: agentDailyScore() });
      }
      if (path === '/api/agents/auto-repair/escalate' && req.method === 'POST') {
        const body = await readBody(req); if (!body) return fail(res, 400, 'invalid_json');
        const session = gate(req, res, { minRole: 'operator', stepUp: true,
          permission: 'agents:operate', reason: body.reason,
          mutation: true }); if (!session) return;
        if (agentRepairStore.status === 'corrupt') return agentRepairUnavailable(res);
        const queueItem = body.queueId
          ? agentRepairStore.queue().find((item) => item.id === body.queueId) : null;
        if (!queueItem) return fail(res, 404, 'repair_queue_item_not_found');
        const repairMode = repairController.effectiveMode();
        const base = assignRepair({ trigger: queueItem.trigger,
          breakClass: queueItem.breakClass, action: queueItem.action,
          target: queueItem.target }, { mode: repairMode });
        if (!base.ok) return json(res, 403, { ok: false, assignment: base });
        const current = { ...base,
          owner: queueItem.escalation?.owner || queueItem.owner || base.owner,
          model: queueItem.escalation?.model ?? queueItem.model ?? base.model,
          checker: queueItem.escalation?.checker
            ?? queueItem.checker ?? base.checker,
          rungsTried: queueItem.escalation?.rungsTried
            || base.rungsTried || [queueItem.owner || base.owner] };
        const escalation = escalateRepair(current,
          body.escalationReason || body.reason, { mode: repairMode });
        let updatedQueue;
        try {
          updatedQueue = agentRepairStore.updateQueue(queueItem.id, {
            owner: escalation.owner, mode: escalation.mode,
            executor: escalation.executor || escalation.owner,
            leaseState: escalation.owner === 'paperclip_ceo'
              ? 'awaiting_ceo_acknowledgement'
              : escalation.owner === 'peter' ? 'waiting_peter' : 'leased',
            executionScope: escalation.executionScope,
            directiveTarget: escalation.directiveTarget,
            model: escalation.model, checker: escalation.checker,
            needsPeterApproval: escalation.needsPeterApproval,
            gateState: queueItem.gateState || 'pending_exact_head_gate',
            rollbackState: queueItem.rollbackState || 'available',
            escalation,
          });
        } catch { return agentRepairUnavailable(res); }
        audit(session, 'auto_repair.escalated',
          String(queueItem.target || queueItem.trigger || 'auto-repair'), body.reason,
          { trigger: queueItem.trigger, severity: queueItem.severity,
            breakClass: queueItem.breakClass, fromOwner: current.owner,
            toOwner: escalation.owner, checker: escalation.checker,
            needsPeterApproval: escalation.needsPeterApproval,
            queueId: queueItem.id, outcome: 'escalated' });
        return json(res, 200, { ok: true, escalation,
          queueItem: updatedQueue, queue: agentRepairStore.queue(),
          gateState: queueItem.gateState || 'pending_exact_head_gate',
          rollbackState: queueItem.rollbackState || 'available',
          dailyRepairScore: agentDailyScore() });
      }
      if (path === '/api/evaluations' && req.method === 'GET') {
        const session = gate(req, res, { permission: 'evaluations:view' }); if (!session) return;
        audit(session, 'evaluations.view', 'evaluations-console',
          'Viewed holistic evaluations console', { identityHiddenByDefault: true });
        return json(res, 200, { ok: true,
          ...buildEvaluations({ now: now().getTime(),
            records: loadEvaluationRecords(defaultDailyRunsDir(env)).records }) });
      }
      if (path === '/api/evaluations/injected-regression-proof' && req.method === 'GET') {
        const session = gate(req, res, { minRole: 'operator', permission: 'evaluations:operate' }); if (!session) return;
        const proof = injectedRegressionProof();
        audit(session, 'evaluations.injected_regression_proof', 'evaluations-console',
          'Ran injected regression proof', { ok: proof.ok,
            named: proof.named.map((item) => item.workflow + ':' + item.verdict) });
        return json(res, 200, { ok: proof.ok, ...proof });
      }
      if (path === '/api/evaluations/regression-gate' && req.method === 'POST') {
        const body = await readBody(req); if (!body) return fail(res, 400, 'invalid_json');
        const session = gate(req, res, { minRole: 'operator', stepUp: true,
          permission: 'evaluations:operate', reason: body.reason, mutation: true }); if (!session) return;
        const result = regressionGate(body);
        audit(session, result.blocks ? 'evaluations.gate_blocked'
          : result.alerts ? 'evaluations.gate_alert' : 'evaluations.gate_recorded',
          String(body.workflow || 'evaluations'), body.reason,
          { changeType: result.changeType, verdict: result.verdict,
            mode: result.mode, hardFailures: result.hardFailures,
            changedFailures: result.changedFailuresFirst });
        return json(res, result.blocks ? 403 : 200, { ok: !result.blocks, result });
      }
      if (path === '/api/notifications' && req.method === 'GET') {
        const session = gate(req, res, { permission: 'notifications:view' }); if (!session) return;
        await sweepNotifications();
        audit(session, 'notifications.view', 'notification-router',
          'Viewed notification router', {});
        return json(res, 200, { ok: true,
          ...notificationAccessSummary(notificationRouter.state()),
          alertsList: notificationRouter.state().alerts.map(publicAlert),
          quietQueue: notificationRouter.state().quietQueue,
          deadLetterList: notificationRouter.state().deadLetters });
      }
      if (path === '/api/notifications/route' && req.method === 'POST') {
        const body = await readBody(req); if (!body) return fail(res, 400, 'invalid_json');
        const session = gate(req, res, { minRole: 'operator',
          permission: 'notifications:operate', reason: body.reason,
          mutation: true }); if (!session) return;
        if (!effectiveRestrictions(godModeRestrictions, now().getTime())
          .alert_routing.enabled) {
          audit(session, 'notifications.refused', 'alert-routing', body.reason,
            { result: 'alert_routing_disabled' });
          return fail(res, 422, 'alert_routing_disabled');
        }
        await sweepNotifications();
        const section = typeof body.section === 'string' ? body.section : null;
        const result = await notificationRouter.route({
          severity: body.severity, source: body.source, section,
          soundUsers: section ? soundAllowlist(section) : [] });
        try { persistAccess(); } catch {
          return fail(res, 503, 'access_store_unavailable');
        }
        audit(session, result.ok ? 'notifications.routed' : 'notifications.refused',
          String(body.source || 'notifications'), body.reason,
          { severity: body.severity, title: fixedAlertTitle(body.severity),
            deduplicated: result.deduplicated === true,
            receipts: (result.receipts || []).map((r) => r.channel + ':' + r.state) });
        return json(res, result.ok ? 200 : 422,
          { ...result, alert: publicAlert(result.alert) });
      }
      const ackMatch = path.match(/^\/api\/notifications\/([a-z0-9-]+)\/acknowledge$/);
      if (ackMatch && req.method === 'POST') {
        const body = await readBody(req); if (!body) return fail(res, 400, 'invalid_json');
        const session = gate(req, res, { minRole: 'operator',
          permission: 'notifications:operate', reason: body.reason,
          mutation: true }); if (!session) return;
        const result = notificationRouter.acknowledge(ackMatch[1], session.account.id);
        if (result.ok) { try { persistAccess(); } catch {
          return fail(res, 503, 'access_store_unavailable'); } }
        audit(session, result.ok ? 'notifications.acknowledged' : 'notifications.ack_refused',
          ackMatch[1], body.reason, {});
        return json(res, result.ok ? 200 : 422,
          { ...result, alert: publicAlert(result.alert) });
      }
      const channelMatch = path.match(/^\/api\/notifications\/channels\/([a-z_]+)$/);
      if (channelMatch && req.method === 'POST') {
        const body = await readBody(req); if (!body) return fail(res, 400, 'invalid_json');
        const session = gate(req, res, { minRole: 'admin', stepUp: true,
          permission: 'notifications:administer', reason: body.reason,
          mutation: true }); if (!session) return;
        const result = registerChannel(notificationRegistry,
          { ...body, channel: channelMatch[1], actor: session.account.id });
        if (result.ok) {
          notificationRegistry = result.registry;
          const prior = notificationRouter.state();
          notificationRouter = createNotificationRouter({
            registry: notificationRegistry, tools: notificationTools,
            initialState: prior, now: () => now().getTime() });
          try { persistAccess(); } catch {
            return fail(res, 503, 'access_store_unavailable'); }
          audit(session, 'notifications.channel_registered', channelMatch[1],
            body.reason, { state: notificationRegistry[channelMatch[1]].state,
              priorAlerts: prior.alerts.length });
        } else {
          audit(session, 'notifications.channel_refused', channelMatch[1],
            body.reason, { error: result.error });
        }
        return json(res, result.ok ? 200 : 422,
          { ok: result.ok, error: result.error || null,
            channel: notificationRegistry[channelMatch[1]] });
      }
      if (path === '/api/access' && req.method === 'GET') {
        const session = gate(req, res, { permission: 'access:view' }); if (!session) return;
        await sweepNotifications();
        audit(session, 'access.view', 'access-console',
          'Viewed role based access control console', {});
        return json(res, 200, { ok: true,
          ...notificationAccessSummary(notificationRouter.state()),
          grants: recertificationState(accessGrants, now().getTime()),
          deniedAttempts: deniedAttempts.slice(-50),
          exportRecords, alerts: notificationRouter.state().alerts.length,
          quietQueue: notificationRouter.state().quietQueue,
          accessStore: accessStatus, auditRetention,
          accounts: Object.values(ACCOUNTS).map((account) => ({
            id: account.id, username: account.username, role: account.role,
            permissions: accountPermissions(account),
            credential: credentialStatus(account) })) });
      }
      if (path === '/api/access/elevations' && req.method === 'POST') {
        const body = await readBody(req); if (!body) return fail(res, 400, 'invalid_json');
        const session = gate(req, res, { minRole: 'admin', stepUp: true,
          permission: 'access:administer', reason: body.reason,
          mutation: true }); if (!session) return;
        // Requester, approver and existing permissions derive from
        // the session and the access store. Caller supplied
        // requester, approver and permission lists are ignored. A
        // non-owner approver needs access administer and cannot
        // approve their own elevation. The owner approves others.
        const subjectId = String(body.subject || body.requester || '');
        const subject = Object.values(ACCOUNTS)
          .find((account) => account.id === subjectId);
        let result;
        if (!subject) result = { ok: false, error: 'subject_unknown' };
        else if (subject.id === session.account.id) {
          result = { ok: false, error: 'elevation_approval_required' };
        } else if (isOwner(subject.role)) {
          result = { ok: false, error: 'owner_elevation_not_needed' };
        } else {
          result = requestElevation({ requester: subject.id,
            requesterPermissions: accountPermissions(subject),
            permission: body.permission, reason: body.reason,
            approver: session.account.id, hours: body.hours ?? 8,
            now: now().getTime() });
        }
        if (result.ok) {
          accessGrants.push(result.grant);
          try { persistAccess(); } catch {
            accessGrants.pop();
            return fail(res, 503, 'access_store_unavailable');
          }
        }
        audit(session, result.ok ? 'access.elevation_granted' : 'access.elevation_refused',
          String(body.permission || 'access'), body.reason,
          { subject: subjectId || null, approver: session.account.id,
            error: result.error || null });
        return json(res, result.ok ? 200 : 422, result);
      }
      if (path === '/api/access/assignments' && req.method === 'POST') {
        const body = await readBody(req); if (!body) return fail(res, 400, 'invalid_json');
        const session = gate(req, res, { minRole: 'owner',
          reason: body.reason, mutation: true }); if (!session) return;
        const subject = Object.values(ACCOUNTS)
          .find((account) => account.id === body.subject);
        const result = !subject
          ? { ok: false, error: 'subject_unknown' }
          : isOwner(subject.role)
            ? { ok: false, error: 'owner_assignment_not_needed' }
            : assignPermission({ actor: session.account.id,
              actorRole: session.account.role, subject: body.subject,
              permission: body.permission, reason: body.reason,
              days: body.days ?? 30, now: now().getTime(),
              existingPermissions: accountPermissions(subject) });
        if (result.ok) {
          accessGrants.push(result.grant);
          try { persistAccess(); } catch {
            accessGrants.pop();
            return fail(res, 503, 'access_store_unavailable');
          }
        }
        audit(session, result.ok ? 'access.assignment_granted'
          : 'access.assignment_refused', String(body.subject || 'access'),
          body.reason, { permission: body.permission || null,
            error: result.error || null,
            expiresAt: result.grant?.expiresAt || null });
        return json(res, result.ok ? 200 : 422, result);
      }
      if (path === '/api/access/assignments/revoke' && req.method === 'POST') {
        const body = await readBody(req); if (!body) return fail(res, 400, 'invalid_json');
        const session = gate(req, res, { minRole: 'owner',
          reason: body.reason, mutation: true }); if (!session) return;
        const index = accessGrants.findIndex((g) => !g.revokedAt
          && (g.subject || g.requester) === body.subject
          && g.permission === body.permission);
        const result = index < 0
          ? { ok: false, error: 'grant_not_found' }
          : revokePermission({ actor: session.account.id,
            actorRole: session.account.role, grant: accessGrants[index],
            now: now().getTime() });
        if (result.ok) {
          const beforeGrant = accessGrants[index];
          accessGrants[index] = result.grant;
          try { persistAccess(); } catch {
            accessGrants[index] = beforeGrant;
            return fail(res, 503, 'access_store_unavailable');
          }
        }
        audit(session, result.ok ? 'access.assignment_revoked'
          : 'access.assignment_revoke_refused',
          String(body.subject || 'access'), body.reason,
          { permission: body.permission || null,
            error: result.error || null });
        return json(res, result.ok ? 200 : 422, result);
      }
      if (path === '/api/access/misuse-matrix' && req.method === 'GET') {
        const session = gate(req, res, { minRole: 'operator',
          permission: 'access:view' }); if (!session) return;
        const matrix = attemptedMisuseMatrix();
        audit(session, 'access.misuse_matrix', 'access-console',
          'Ran attempted misuse matrix', { ok: matrix.ok, checked: matrix.checked });
        return json(res, 200, { ok: matrix.ok, checked: matrix.checked,
          unexpected: matrix.unexpected });
      }
      if (path === '/api/challenge' && req.method === 'GET') {
        const session = gate(req, res); if (!session) return;
        let real;
        try { real = realChallengeItems(); }
        catch { return fail(res, 503, 'challenge_store_corrupt'); }
        return json(res, 200, {
          ok: true, joined: Boolean(adminStorage || supportStorePath),
          note: adminStorage || supportStorePath
            ? 'Real Challenge entries from the joined subscriber store, with legs and decision history, plus any local placeholder items.'
            : 'Not joined: GOAT_LOCAL_DB is not set for admin, so real Challenge entries are not in this queue.',
          queue: maskIdentity([...real, ...state.challengeQueue], session), prizes: maskIdentity(state.prizes, session), recordsStore: recordsStatus, identityHidden: !isOwner(session.account.role),
        });
      }
      if (path === '/api/code-hub' && req.method === 'GET') {
        const session = gate(req, res); if (!session) return;
        let real;
        try { real = realCodeHubItems(); }
        catch { return fail(res, 503, 'code_hub_store_corrupt'); }
        return json(res, 200, {
          ok: true, joined: Boolean(adminStorage || supportStorePath),
          note: adminStorage || supportStorePath
            ? 'Real shared codes from the joined subscriber store, with report and decision history, plus any local placeholder items.'
            : 'Not joined: GOAT_LOCAL_DB is not set for admin, so real shared codes are not in this queue.',
          queue: maskIdentity([...real, ...state.codeHubQueue], session), recordsStore: recordsStatus, identityHidden: !isOwner(session.account.role),
        });
      }
      if (path === '/api/support' && req.method === 'GET') {
        const session = gate(req, res); if (!session) return;
        let real;
        try { real = realSupportItems(); }
        catch { return fail(res, 503, 'support_store_corrupt'); }
        return json(res, 200, {
          ok: true, joined: Boolean(adminStorage || supportStorePath),
          note: adminStorage || supportStorePath
            ? 'Real user threads from the joined subscriber store, plus any local placeholder items.'
            : emptyNote,
          queue: maskIdentity([...real, ...state.supportQueue], session), recordsStore: recordsStatus, identityHidden: !isOwner(session.account.role),
          rule: adminStorage || supportStorePath
            ? 'Operators prepare drafts. Only the Owner approves. Send delivers the reply into the user thread under its reference. Placeholder items stay queued-not-sent.'
            : 'Not joined: GOAT_LOCAL_DB is not set for admin, so real user threads are not in this queue. Operators prepare drafts, only the Owner approves, and sending stays queued-not-sent.',
          articles: SUPPORT_ARTICLES, macros: SUPPORT_MACROS, tags: SUPPORT_TAGS,
          routes: SUPPORT_ROUTES, rota: SUPPORT_ROTA,
          reportProblem: { fields: ['tag', 'summary'], tags: SUPPORT_TAGS },
          satisfactionQuestion: 'Did this solve your problem? Reply yes or no.',
        });
      }
      if (path === '/api/openapi' && req.method === 'GET') {
        const session = gate(req, res, { minRole: 'admin' }); if (!session) return;
        return json(res, 200, buildCatalogue());
      }
      if (path === '/api/costs' && req.method === 'GET') {
        const session = gate(req, res); if (!session) return;
        if (!supportStorePath) {
          return json(res, 200, {
            ok: true, joined: false, source: null,
            note: 'Spend comes only from the labelled FinOps feed shape. No feed line means unknown, never guessed. Warn at 80 percent of cap, breach at 100 percent.',
            controlsStore: controlsStatus,
            ...costReport(),
          });
        }
        let data;
        try {
          data = readLocalData(['costFeed', 'entitlements', 'users']);
          const report = joinedCosts(data);
          return json(res, 200, {
            ok: true, joined: true, source: 'local store',
            asOf: now().toISOString(), asOfWAT: wat(now().getTime()),
            note: 'Spend comes only from the labelled FinOps feed shape stored in the shared local store. No feed line means unknown, never guessed. Paid users are real active paid entitlements. Warn at 80 percent of cap, breach at 100 percent.',
            controlsStore: controlsStatus,
            ...report,
          });
        } catch (e) {
          if (e instanceof SupportStoreCorrupt) return fail(res, 503, 'account_store_corrupt');
          throw e;
        }
      }
      if (path === '/api/trinity' && req.method === 'GET') {
        const session = gate(req, res, { minRole: 'admin', permission: 'agents:view' }); if (!session) return;
        const view = trinityDashboard.view(trinityActor(session));
        if (!view.ok) return fail(res, 403, view.error, { need: view.need });
        return json(res, 200, { ...view, controlsStore: controlsStatus });
      }
      if (path === '/api/analytics' && req.method === 'GET') {
        const session = gate(req, res, { minRole: 'admin', permission: 'vendors:view' }); if (!session) return;
        const actor = analyticsActor(session);
        const view = analyticsForActor(actor, {
          env, clarityProjectId: savedClarityProjectId,
        });
        audit(session, 'analytics.view', 'analytics',
          'Analytics tab viewed with separate counting and recording permissions.',
          { umami: view.umami.state, clarity: view.clarity.state });
        return json(res, 200, { ok: true, ...view, controlsStore: controlsStatus });
      }
      if (path === '/api/kill-switches' && req.method === 'GET') {
        const session = gate(req, res, { minRole: 'operator' }); if (!session) return;
        return json(res, 200, { ok: true, controlsStore: controlsStatus, switches: [...state.killSwitches].map(([name, engaged]) => ({ name, engaged })) });
      }
      if (path === '/api/audit' && req.method === 'GET') {
        const session = gate(req, res, { minRole: 'admin' }); if (!session) return;
        const actor = url.searchParams.get('actor');
        const reference = url.searchParams.get('reference');
        const action = url.searchParams.get('action');
        let all;
        try { all = auditLog.entries(); } catch (e) {
          if (e instanceof AuditStoreCorruptError) {
            return json(res, 503, { ok: false, error: 'audit_store_corrupt', chain: auditLog.verify() });
          }
          throw e;
        }
        const entries = all.filter((e) =>
          (!actor || e.actor === actor) && (!reference || e.reference === reference) && (!action || e.action === action));
        return json(res, 200, {
          ok: true, entries: [...entries].reverse(), total: all.length,
          filters: { actor, reference, action }, chain: auditLog.verify(),
          store: auditLog.kind, retention: auditRetention,
          note: 'Append-only and hash chained. No update or delete route exists.',
        });
      }
      if (path === '/api/audit/verify' && req.method === 'GET') {
        const session = gate(req, res, { minRole: 'admin' }); if (!session) return;
        const chain = auditLog.verify();
        return json(res, chain.ok ? 200 : 503,
          { ...chain, entries: chain.ok ? chain.entries : null, store: auditLog.kind, retention: auditRetention });
      }
      if (path === '/api/vendors' && req.method === 'GET') {
        const session = gate(req, res); if (!session) return;
        if (!supportStorePath) {
          const vendors = vendorReport();
          return json(res, 200, {
            ok: true, joined: false,
            note: 'Configured means only that the named setting is present. Its value is never read into this response. Health comes from the labelled cost feed report time, so a fresh feed proves reporting, not a live vendor call.',
            summary: {
              total: vendors.length,
              configured: vendors.filter((v) => v.configured).length,
              reporting: vendors.filter((v) => v.health === 'reporting').length,
              stale: vendors.filter((v) => v.health === 'stale').length,
              unknown: vendors.filter((v) => v.health === 'unknown').length,
            },
            vendors,
          });
        }
        try {
          const data = readLocalData(['vendorCalls', 'costFeed', 'entitlements']);
          const report = joinedVendorReport(data);
          return json(res, 200, {
            ok: true, joined: true,
            asOf: now().toISOString(), asOfWAT: wat(now().getTime()),
            note: 'Env presence is a boolean for the admin process only; its value is never read into this response. Health comes from the local store vendorCalls record and labelled cost feed. Unknown health is never shown green, and no live ping is invented.',
            ...report,
          });
        } catch (e) {
          if (e instanceof SupportStoreCorrupt) return fail(res, 503, 'account_store_corrupt');
          throw e;
        }
      }
      if (path === '/api/feature-flags' && req.method === 'GET') {
        const session = gate(req, res); if (!session) return;
        return json(res, 200, {
          ok: true,
          note: 'Flags persist in the shared store the user app reads. Beta cohort reads off for everyone until a beta cohort source is wired. Expired and unassigned flags alert here.',
          controlsStore: controlsStatus,
          ...flagReport(),
        });
      }
      if (path === '/api/abuse-rules' && req.method === 'GET') {
        const session = gate(req, res); if (!session) return;
        return json(res, 200, {
          ok: true, controlsStore: controlsStatus, rules: state.abuseRules,
          note: 'Threshold, action and owner per rule. Applying a rule needs the threshold met, a reason and an audit entry. Suspend needs admin plus step-up.',
        });
      }
      if (path === '/api/harm' && req.method === 'GET') {
        const session = gate(req, res); if (!session) return;
        const records = safeAccountRecords();
        return json(res, 200, {
          ok: true, controlsStore: controlsStatus, recordsStore: recordsStatus,
          accountStore: records ? 'joined' : 'corrupt_or_unjoined',
          controls: state.harmControls,
          selfExclusions: maskIdentity(records ? mergedSelfExclusions(records) : state.selfExclusions.map(exclusionView), session), identityHidden: !isOwner(session.account.role),
          rule: 'Lower-variance first, Lottery behind an explicit tap gate, cooling-off before higher-variance play. A self-exclusion cannot be reversed early by support or admin.',
          note: records
            ? 'Self-exclusions started in the public app join this list read only. The public app stores no end date for them, so no end date is shown or invented.'
            : 'The public app account store could not be read, so only admin records are shown and the true exclusion count is unknown, never zero.',
        });
      }
      if (path === '/api/announcements' && req.method === 'GET') {
        const session = gate(req, res); if (!session) return;
        const store = annRecords();
        if (store.corrupt) {
          return json(res, 200, {
            ok: true, recordsStore: recordsStatus, announcements: [], fallbackActive: false,
            alert: 'store_corrupt',
            note: 'The announcements store is corrupt. Subscribers see no announcements. The file is left untouched for repair.',
          });
        }
        return json(res, 200, {
          ok: true, recordsStore: recordsStatus,
          announcements: [...store.announcements].reverse().map(annView),
          fallbackActive: store.announcements.length === 0,
          note: 'Community announcements are read-only. Replies are disabled by design.',
        });
      }

      if (path === '/api/milestones' && req.method === 'GET') {
        const session = gate(req, res); if (!session) return;
        return json(res, 200, {
          ok: true, recordsStore: recordsStatus, milestones: state.milestones, phases: MILESTONE_PHASES, statuses: MILESTONE_STATUSES,
          note: '360 view of planned releases. Deferred beta items stay here so nothing is forgotten. Operators can add and edit plans; every change needs a reason and writes audit.',
        });
      }
      // Local placeholder queue items, so moderation flows can be exercised
      // before real records exist. Clearly labelled, never a real user,
      // win or payment.
      if (path === '/api/local-placeholder/queue-item' && req.method === 'POST') {
        const body = await readBody(req); if (!body) return fail(res, 400, 'invalid_json');
        const session = gate(req, res, { minRole: 'operator', mutation: true, reason: body.reason }); if (!session) return;
        const kinds = {
          challenge: ['challengeQueue', 'Local placeholder Challenge entry for queue testing'],
          'code-hub': ['codeHubQueue', 'Local placeholder Code Hub post for queue testing'],
          support: ['supportQueue', 'Local placeholder support thread for draft testing'],
          incident: ['incidents', 'Local placeholder withheld-board incident for queue testing'],
          prize: ['prizes', 'Local placeholder prize record for fulfilment testing'],
        };
        const spec = kinds[body.kind];
        if (!spec) return fail(res, 422, 'unknown_kind', { kinds: Object.keys(kinds) });
        const item = {
          id: `placeholder-${body.kind}-${++state.seq}`, placeholder: true,
          title: spec[1], status: body.kind === 'incident' ? 'open' : 'pending',
          draft: body.kind === 'support' ? 'Local placeholder draft reply. Approve or reject it to test the queue.' : undefined,
          createdAt: now().toISOString(),
        };
        const snapshot = snapshotQueues();
        state[spec[0]].push(item);
        if (!commitQueues(res, snapshot)) return;
        audit(session, 'local_placeholder.create', item.id, writtenReason(body.reason), { kind: body.kind });
        return json(res, 201, { ok: true, item });
      }

      // Mutations. Pattern: /api/<area>/<id>/<verb> or /api/<area>/<name>
      const seg = path.split('/').filter(Boolean).map(decodeURIComponent);
      if (req.method === 'POST' && seg[0] === 'api') {
        const body = await readBody(req); if (!body) return fail(res, 400, 'invalid_json');
        const reason = writtenReason(body.reason);

        // Real account records are read only in admin until public
        // app merge protection makes write-through safe. The normal
        // role, step-up, and reason gate runs first. Placeholder
        // records with the same identifier stay mutable for rehearsal
        // and hide the real record in the merged view.
        const accountMutation = (() => {
          if (seg[1] === 'users' && seg[2]
            && ['tier', 'suspend', 'role', 'beta-cohort', 'founding-badge', 'beta-consent'].includes(seg[3])) {
            return {
              kind: 'users', listName: 'users', id: seg[2],
              minRole: seg[3] === 'beta-consent' ? 'operator' : 'admin',
              stepUp: seg[3] !== 'beta-consent',
            };
          }
          if (seg[1] === 'entitlements' && seg[2] === 'grant' && !seg[3]) {
            return { kind: 'users', listName: 'users', id: String(body.userId ?? ''), minRole: 'admin', stepUp: true };
          }
          if (seg[1] === 'entitlements' && seg[2] && ['extend', 'revoke'].includes(seg[3])) {
            return { kind: 'entitlements', listName: 'entitlements', id: seg[2], minRole: 'admin', stepUp: true };
          }
          if (seg[1] === 'payments' && seg[2] && ['reconcile', 'refund'].includes(seg[3])) {
            return { kind: 'payments', listName: 'payments', id: seg[2], minRole: 'admin', stepUp: true };
          }
          if (seg[1] === 'harm' && seg[2] === 'self-exclusions' && !seg[3]) {
            return { kind: 'users', listName: 'users', id: String(body.userId ?? ''), minRole: 'operator', stepUp: false };
          }
          return null;
        })();
        if (accountMutation) {
          const session = gate(req, res, {
            minRole: accountMutation.minRole,
            stepUp: accountMutation.stepUp,
            mutation: true,
            reason,
          });
          if (!session) return;
          let records;
          try { records = accountRecords(); }
          catch { return fail(res, 503, 'account_store_corrupt'); }
          const real = records[accountMutation.kind]
            .find((record) => record.id === accountMutation.id);
          if (real && !find(accountMutation.listName, accountMutation.id)) {
            return denyRealAccountWrite(
              res, session, `${seg[1]}.${seg[3] || seg[2]}`, accountMutation.id, reason,
            );
          }
        }

        if (seg[1] === 'milestones' && !seg[2]) {
          const session = gate(req, res, { minRole: 'operator', mutation: true, reason }); if (!session) return;
          const title = String(body.title ?? '').trim().slice(0, 160);
          if (!title) return fail(res, 422, 'title_required');
          if (!MILESTONE_PHASES.includes(body.phase)) return fail(res, 422, 'unknown_phase', { phases: MILESTONE_PHASES });
          const status = body.status ?? 'planned';
          if (!MILESTONE_STATUSES.includes(status)) return fail(res, 422, 'unknown_status', { statuses: MILESTONE_STATUSES });
          const milestone = { id: `milestone-${++state.seq}`, title, phase: body.phase, status,
            notes: String(body.notes ?? '').trim().slice(0, 500), owner: String(body.owner ?? 'unassigned-local').trim().slice(0, 80) || 'unassigned-local',
            createdAt: now().toISOString(), updatedAt: now().toISOString() };
          state.milestones.push(milestone);
          if (!commitRecords(res, () => { state.milestones.pop(); state.seq -= 1; })) return;
          const entry = audit(session, 'milestone.create', milestone.id, reason, { title, phase: milestone.phase, status });
          return json(res, 201, { ok: true, milestone, auditId: entry.id });
        }
        if (seg[1] === 'milestones' && seg[2]) {
          const session = gate(req, res, { minRole: 'operator', mutation: true, reason }); if (!session) return;
          const milestone = find('milestones', seg[2]); if (!milestone) return fail(res, 404, 'milestone_not_found');
          if (body.phase !== undefined && !MILESTONE_PHASES.includes(body.phase)) return fail(res, 422, 'unknown_phase', { phases: MILESTONE_PHASES });
          if (body.status !== undefined && !MILESTONE_STATUSES.includes(body.status)) return fail(res, 422, 'unknown_status', { statuses: MILESTONE_STATUSES });
          const before = { ...milestone };
          if (body.title !== undefined) milestone.title = String(body.title).trim().slice(0, 160) || milestone.title;
          if (body.phase !== undefined) milestone.phase = body.phase;
          if (body.status !== undefined) milestone.status = body.status;
          if (body.notes !== undefined) milestone.notes = String(body.notes).trim().slice(0, 500);
          if (body.owner !== undefined) milestone.owner = String(body.owner).trim().slice(0, 80) || milestone.owner;
          milestone.updatedAt = now().toISOString();
          if (!commitRecords(res, () => Object.assign(milestone, before))) return;
          const entry = audit(session, 'milestone.update', milestone.id, reason, { before: { phase: before.phase, status: before.status }, after: { phase: milestone.phase, status: milestone.status } });
          return json(res, 200, { ok: true, milestone, auditId: entry.id });
        }
        if (seg[1] === 'kill-switches' && seg[2]) {
          const session = gate(req, res, { minRole: 'admin', stepUp: true, mutation: true, reason }); if (!session) return;
          if (!state.killSwitches.has(seg[2])) return fail(res, 404, 'unknown_switch');
          if (typeof body.engaged !== 'boolean') return fail(res, 422, 'engaged_must_be_boolean');
          const before = state.killSwitches.get(seg[2]);
          if (killPath) {
            try {
              writeKillSwitch(killPath, seg[2], body.engaged,
                { updatedBy: session.account.id, reason, now });
            } catch {
              return fail(res, 503, 'kill_switch_write_failed');
            }
          }
          state.killSwitches.set(seg[2], body.engaged);
          if (!commitControls(res, () => { state.killSwitches.set(seg[2], before);
            if (killPath) { try { writeKillSwitch(killPath, seg[2], before, { updatedBy: session.account.id, reason: 'rollback: controls write failed', now }); } catch {} }
          })) return;
          const entry = audit(session, 'kill_switch.toggle', seg[2], reason, { before, after: body.engaged });
          return json(res, 200, { ok: true, switch: { name: seg[2], engaged: body.engaged }, auditId: entry.id });
        }
        if (seg[1] === 'trinity' && seg[2] === 'chat-route' && !seg[3]) {
          const session = gate(req, res, { minRole: 'admin', stepUp: true, mutation: true, reason, permission: 'operations:administer' }); if (!session) return;
          const result = trinityDashboard.setChatRoute(trinityActor(session), body.route, reason);
          if (!result.ok) {
            const code = result.error === 'forbidden' ? 403
              : result.error === 'route_store_unavailable' ? 503 : 422;
            return fail(res, code, result.error, {
              need: result.need ?? undefined,
              routes: result.routes ?? undefined,
              auditId: result.auditId ?? undefined,
            });
          }
          return json(res, 200, { ok: true, before: result.before, chatRoute: result.chatRoute, boardReserveProtected: true, auditId: result.auditId });
        }
        if (seg[1] === 'trinity' && seg[2] === 'token-pass-tier' && !seg[3]) {
          const session = gate(req, res, { minRole: 'admin', stepUp: true, mutation: true, reason, permission: 'operations:administer' }); if (!session) return;
          const result = trinityDashboard.setTokenPassTier(trinityActor(session), body.tier, reason);
          if (!result.ok) {
            const code = result.error === 'forbidden' ? 403
              : result.error === 'tier_store_unavailable' ? 503 : 422;
            return fail(res, code, result.error, {
              need: result.need ?? undefined,
              tiers: result.tiers ?? undefined,
              auditId: result.auditId ?? undefined,
            });
          }
          return json(res, 200, { ok: true, before: result.before, tokenPassTier: result.tokenPassTier, buysNothing: true, auditId: result.auditId });
        }
        if (seg[1] === 'trinity' && seg[2] === 'model-pin' && !seg[3]) {
          const session = gate(req, res, { minRole: 'admin', stepUp: true, mutation: true, reason, permission: 'operations:administer' }); if (!session) return;
          const result = trinityDashboard.pinModel(trinityActor(session), {
            route: body.route, model: body.model,
            expiresAt: body.expiresAt, reason,
          });
          if (!result.ok) {
            return fail(res, result.error === 'owner_only' ? 403 : 422,
              result.error, { auditId: result.auditId ?? undefined });
          }
          return json(res, 200, { ok: true, route: result.route, model: result.model, expiresAt: result.expiresAt, auditId: result.auditId, modelVersions: trinityDashboard.modelVersionsView() });
        }
        if (seg[1] === 'trinity' && seg[2] === 'usage' && !seg[3]) {
          const session = gate(req, res, { minRole: 'admin', stepUp: true, mutation: true, reason, permission: 'operations:administer' }); if (!session) return;
          const recorded = trinityDashboard.recordUsage(
            body.event && typeof body.event === 'object' ? body.event : body);
          if (!recorded.ok) return fail(res, 422, recorded.error);
          const entry = audit(session, 'trinity.usage_recorded', 'token-pass-allowance', reason, {
            job: recorded.event.job, model: recorded.event.model,
            operator: recorded.event.operator, section: recorded.event.section,
            units: recorded.event.units, fallback: recorded.event.fallback,
            alertThresholds: recorded.alerts.map((alert) => alert.thresholdPercent),
          });
          return json(res, 200, { ok: true, event: recorded.event, alerts: recorded.alerts, allowance: trinityDashboard.allowanceView(), auditId: entry.id });
        }
        if (seg[1] === 'analytics' && seg[2] === 'clarity-project' && !seg[3]) {
          const session = gate(req, res, { minRole: 'admin', stepUp: true, mutation: true, reason, permission: 'operations:administer' }); if (!session) return;
          const actor = analyticsActor(session);
          if (!canUseAnalytics(actor, CLARITY_CONFIGURE_PERMISSION)) {
            audit(session, 'analytics.clarity_configure_denied', 'clarity-project', reason, {});
            return fail(res, 403, 'forbidden', { need: CLARITY_CONFIGURE_PERMISSION });
          }
          const projectId = typeof body.projectId === 'string' ? body.projectId.trim() : '';
          if (projectId !== '' && !validClarityProjectId(projectId)) {
            return fail(res, 422, 'clarity_project_id_invalid', {
              hint: 'Paste only the short alphanumeric project identifier from the Clarity project settings. Nothing was changed.',
            });
          }
          const before = savedClarityProjectId;
          savedClarityProjectId = projectId === '' ? null : projectId;
          if (!commitControls(res, () => { savedClarityProjectId = before; })) return;
          const entry = audit(session, 'analytics.clarity_project_saved', 'clarity-project', reason, {
            connected: Boolean(savedClarityProjectId),
          });
          return json(res, 200, {
            ok: true, connected: Boolean(savedClarityProjectId), auditId: entry.id,
            note: savedClarityProjectId
              ? 'Clarity project identifier saved from the owner setting. The public tag still loads only after analytics consent.'
              : 'Clarity project identifier cleared. The Clarity sub-tab returns to the honest not connected state.',
          });
        }
        if (seg[1] === 'feature-flags' && seg[2]) {
          const session = gate(req, res, { minRole: 'admin', stepUp: true, mutation: true, reason }); if (!session) return;
          if (!state.featureFlags.has(seg[2])) return fail(res, 404, 'unknown_flag');
          if (typeof body.enabled !== 'boolean') return fail(res, 422, 'enabled_must_be_boolean');
          if (body.cohort !== undefined && !FLAG_COHORTS.includes(body.cohort)) return fail(res, 422, 'unknown_cohort', { cohorts: FLAG_COHORTS });
          if (body.rolloutPercent !== undefined && (!Number.isFinite(body.rolloutPercent) || body.rolloutPercent < 0 || body.rolloutPercent > 100)) {
            return fail(res, 422, 'rollout_percent_0_to_100');
          }
          if (body.owner !== undefined && !String(body.owner).trim()) return fail(res, 422, 'owner_required');
          if (body.expiresAt !== undefined && Number.isNaN(new Date(body.expiresAt).getTime())) return fail(res, 422, 'expires_at_invalid');
          const before = { ...state.featureFlags.get(seg[2]) };
          const flag = {
            ...before, enabled: body.enabled,
            ...(body.cohort !== undefined ? { cohort: body.cohort } : {}),
            ...(body.rolloutPercent !== undefined ? { rolloutPercent: body.rolloutPercent } : {}),
            ...(body.owner !== undefined ? { owner: String(body.owner).trim() } : {}),
            ...(body.expiresAt !== undefined ? { expiresAt: new Date(body.expiresAt).toISOString() } : {}),
          };
          // Turning on needs a real owner and a future expiry.
          // Turning off is always allowed: rollback never waits
          // on paperwork. An expired flag keeps the current-main
          // refusal shape and audited denial.
          if (flag.enabled && (!flag.owner || flag.owner === 'unassigned-local')) {
            return fail(res, 422, 'flag_owner_required');
          }
          // Enabling a flag whose resulting expiry has already passed
          // would record a live switch on an ended flag. Refuse it
          // and audit the denial. Extending the expiry in the same
          // change, or disabling the flag, stays allowed.
          if (flag.enabled && new Date(flag.expiresAt).getTime() <= now().getTime()) {
            audit(session, 'feature_flag.toggle_denied', seg[2], reason, { expiresAt: flag.expiresAt, why: 'flag_expired' });
            return fail(res, 409, 'flag_expired', {
              expiresAt: flag.expiresAt,
              hint: 'This flag expiry has passed. Extend the expiry in the same change to enable it again.',
            });
          }
          let wroteFlagFile = false;
          if (flagPath) {
            try { writeFeatureFlag(flagPath, seg[2], flag); }
            catch { return fail(res, 503, 'feature_flag_write_failed'); }
            wroteFlagFile = true;
          }
          state.featureFlags.set(seg[2], flag);
          if (!commitControls(res, () => {
            state.featureFlags.set(seg[2], before);
            if (wroteFlagFile) {
              try { writeFeatureFlag(flagPath, seg[2], before); } catch { /* store status is named in health */ }
            }
          })) return;
          const entry = audit(session, 'feature_flag.toggle', seg[2], reason, { before: before.enabled, after: flag.enabled, cohort: flag.cohort, rolloutPercent: flag.rolloutPercent });
          return json(res, 200, { ok: true, flag: flagView(flag), auditId: entry.id });
        }
        if (seg[1] === 'users' && seg[2] && seg[3] === 'tier') {
          const session = gate(req, res, { minRole: 'admin', stepUp: true, mutation: true, reason }); if (!session) return;
          const user = find('users', seg[2]); if (!user) return fail(res, 404, 'user_not_found');
          if (!TIERS.some((t) => t.code === body.tier)) return fail(res, 422, 'unknown_tier');
          const snapshot = snapshotLocalAccounts();
          const before = user.tier; user.tier = body.tier;
          if (!commitLocalAccounts(res, snapshot)) return;
          const entry = audit(session, 'user.tier_change', user.id, reason, { before, after: body.tier });
          return json(res, 200, { ok: true, user: maskIdentity(user, session), auditId: entry.id });
        }
        if (seg[1] === 'users' && seg[2] && seg[3] === 'suspend') {
          const session = gate(req, res, { minRole: 'admin', stepUp: true, mutation: true, reason }); if (!session) return;
          const user = find('users', seg[2]); if (!user) return fail(res, 404, 'user_not_found');
          const snapshot = snapshotLocalAccounts();
          user.status = body.suspended ? 'suspended' : 'active';
          if (!commitLocalAccounts(res, snapshot)) return;
          const entry = audit(session, 'user.suspend_toggle', user.id, reason, { status: user.status });
          return json(res, 200, { ok: true, user: maskIdentity(user, session), auditId: entry.id });
        }
        if (seg[1] === 'users' && seg[2] && seg[3] === 'role') {
          const session = gate(req, res, { minRole: 'admin', stepUp: true, mutation: true, reason }); if (!session) return;
          const user = find('users', seg[2]); if (!user) return fail(res, 404, 'user_not_found');
          if (!ROLES.includes(body.role)) return fail(res, 422, 'unknown_role', { roles: ROLES });
          // Only the owner creates another owner or changes an
          // owner account. An admin may never promote itself or
          // demote the owner, because the owner assigns access.
          if (!isOwner(session.account.role)
            && (body.role === OWNER_ROLE || user.role === OWNER_ROLE)) {
            audit(session, 'user.role_change_refused', user.id, reason,
              { before: user.role ?? null, after: body.role,
                result: 'owner_assignment_only' });
            return fail(res, 403, 'owner_assignment_only');
          }
          const snapshot = snapshotLocalAccounts();
          const before = user.role ?? null; user.role = body.role;
          if (!commitLocalAccounts(res, snapshot)) return;
          const entry = audit(session, 'user.role_change', user.id, reason, { before, after: body.role });
          return json(res, 200, { ok: true, user: maskIdentity(userView(user), session), auditId: entry.id });
        }
        if (seg[1] === 'users' && seg[2] && seg[3] === 'beta-cohort') {
          const session = gate(req, res, { minRole: 'admin', stepUp: true, mutation: true, reason }); if (!session) return;
          const user = find('users', seg[2]); if (!user) return fail(res, 404, 'user_not_found');
          if (!['founding', 'beta', 'none'].includes(body.cohort)) return fail(res, 422, 'unknown_cohort');
          const snapshot = snapshotLocalAccounts();
          const before = user.betaCohort ?? null;
          user.betaCohort = body.cohort === 'none' ? null : body.cohort;
          if (body.cohort === 'founding') user.foundingBadge = true;
          if (!commitLocalAccounts(res, snapshot)) return;
          const entry = audit(session, 'user.beta_cohort', user.id, reason, { before, after: user.betaCohort });
          return json(res, 200, { ok: true, user: maskIdentity(userView(user), session), auditId: entry.id });
        }
        if (seg[1] === 'users' && seg[2] && seg[3] === 'founding-badge') {
          const session = gate(req, res, { minRole: 'admin', stepUp: true, mutation: true, reason }); if (!session) return;
          const user = find('users', seg[2]); if (!user) return fail(res, 404, 'user_not_found');
          if (typeof body.granted !== 'boolean') return fail(res, 422, 'granted_must_be_boolean');
          const snapshot = snapshotLocalAccounts();
          user.foundingBadge = body.granted;
          if (!commitLocalAccounts(res, snapshot)) return;
          const entry = audit(session, 'user.founding_badge', user.id, reason, { granted: body.granted });
          return json(res, 200, { ok: true, user: maskIdentity(userView(user), session), auditId: entry.id });
        }
        if (seg[1] === 'users' && seg[2] && seg[3] === 'beta-consent') {
          const session = gate(req, res, { minRole: 'operator', mutation: true, reason }); if (!session) return;
          const user = find('users', seg[2]); if (!user) return fail(res, 404, 'user_not_found');
          // One tick box for all consent, ticked by the user, plus a
          // consent version. Anything else records nothing.
          if (body.legalAccept !== true || !String(body.version ?? '').trim()) {
            return fail(res, 422, 'consent_incomplete', { need: 'legalAccept true (one tick box for all consent) and a consent version' });
          }
          const record = {
            id: `consent-${++state.seq}`, userId: user.id, version: String(body.version).trim(),
            legalAccept: true, oneTickBox: true,
            at: now().toISOString(), recordedBy: session.account.id, seededLocal: true,
          };
          state.consentRecords.push(record);
          if (!commitRecords(res, () => { state.consentRecords.pop(); state.seq -= 1; })) return;
          const entry = audit(session, 'user.beta_consent', user.id, reason, { version: record.version, recordId: record.id });
          return json(res, 201, { ok: true, record, auditId: entry.id });
        }
        if (seg[1] === 'entitlements' && seg[2] === 'grant' && !seg[3]) {
          const session = gate(req, res, { minRole: 'admin', stepUp: true, mutation: true, reason }); if (!session) return;
          const user = find('users', String(body.userId ?? '')); if (!user) return fail(res, 404, 'user_not_found');
          if (!TIERS.some((t) => t.code === body.tier)) return fail(res, 422, 'unknown_tier');
          if (!Number.isInteger(body.days) || body.days < 1 || body.days > 366) return fail(res, 422, 'days_1_to_366');
          if (activeExclusion(user.id)) {
            audit(session, 'entitlement.grant_denied', user.id, reason, { why: 'self_excluded' });
            return fail(res, 409, 'self_excluded', { hint: 'An active self-exclusion blocks entitlement grants until it ends.' });
          }
          const entitlement = {
            id: `ent-${++state.seq}`, userId: user.id, tier: body.tier, status: 'active',
            grantedAt: now().toISOString(),
            expiresAt: new Date(now().getTime() + body.days * 24 * 3600e3).toISOString(),
            seededLocal: true, source: 'admin-grant-local',
          };
          const snapshot = snapshotLocalAccounts();
          state.entitlements.push(entitlement);
          if (!commitLocalAccounts(res, snapshot)) return;
          const entry = audit(session, 'entitlement.grant', entitlement.id, reason, { userId: user.id, tier: body.tier, days: body.days });
          return json(res, 201, { ok: true, entitlement: maskIdentity(entitlement, session), auditId: entry.id });
        }
        if (seg[1] === 'entitlements' && seg[2] && seg[3] === 'extend') {
          const session = gate(req, res, { minRole: 'admin', stepUp: true, mutation: true, reason }); if (!session) return;
          const ent = find('entitlements', seg[2]); if (!ent) return fail(res, 404, 'entitlement_not_found');
          if (ent.status === 'revoked') return fail(res, 409, 'entitlement_revoked');
          if (!Number.isInteger(body.days) || body.days < 1 || body.days > 366) return fail(res, 422, 'days_1_to_366');
          // Extending access is granting more access, so an active
          // self-exclusion blocks it exactly as it blocks a new
          // grant. Without this check the extension route would
          // bypass the exclusion the grant route honours.
          if (activeExclusion(ent.userId)) {
            audit(session, 'entitlement.extend_denied', ent.id, reason, { userId: ent.userId, why: 'self_excluded' });
            return fail(res, 409, 'self_excluded', { hint: 'An active self-exclusion blocks entitlement extensions until it ends.' });
          }
          const base = Math.max(now().getTime(), new Date(ent.expiresAt ?? now()).getTime() || now().getTime());
          const snapshot = snapshotLocalAccounts();
          ent.expiresAt = new Date(base + body.days * 24 * 3600e3).toISOString();
          ent.status = 'active';
          if (!commitLocalAccounts(res, snapshot)) return;
          const entry = audit(session, 'entitlement.extend', ent.id, reason, { days: body.days, expiresAt: ent.expiresAt });
          return json(res, 200, { ok: true, entitlement: ent, auditId: entry.id });
        }
        if (seg[1] === 'entitlements' && seg[2] && seg[3] === 'revoke') {
          const session = gate(req, res, { minRole: 'admin', stepUp: true, mutation: true, reason }); if (!session) return;
          const ent = find('entitlements', seg[2]); if (!ent) return fail(res, 404, 'entitlement_not_found');
          // One decision only. Revoking an entitlement that is
          // already revoked, or that has already expired, would
          // record a second decision over a settled record, so it
          // is refused with the settled status named.
          const settled = entitlementStatus(ent);
          if (settled !== 'active') {
            return fail(res, 409, 'already_decided', { status: settled });
          }
          const snapshot = snapshotLocalAccounts();
          ent.status = 'revoked';
          if (!commitLocalAccounts(res, snapshot)) return;
          const entry = audit(session, 'entitlement.revoke', ent.id, reason, {});
          return json(res, 200, { ok: true, entitlement: ent, auditId: entry.id });
        }
        if (seg[1] === 'payments' && seg[2] && seg[3] === 'reconcile') {
          const session = gate(req, res, { minRole: 'admin', stepUp: true, mutation: true, reason }); if (!session) return;
          const pay = find('payments', seg[2]); if (!pay) return fail(res, 404, 'payment_not_found');
          // Reconciliation settles a paid payment once. A payment
          // that is not paid is still awaiting the provider, or its
          // credit is already recorded, so marking it reconciled
          // would settle a record that never settled. A payment
          // already reconciled is already decided, and reconciling
          // it again would overwrite the first reconciliation time
          // and write a second audit entry over a settled record.
          // All three settled spellings settle the same way.
          if (!SETTLED_PAYMENT_STATUSES.includes(pay.status)) {
            audit(session, 'payment.reconcile_denied', pay.id, reason, { status: pay.status, why: 'payment_not_reconcilable' });
            return fail(res, 409, 'payment_not_reconcilable', {
              status: pay.status,
              hint: 'Only a paid payment can be reconciled. A pending checkout is awaiting the provider, and a recorded credit is already settled.',
            });
          }
          if (pay.reconciled === true) {
            audit(session, 'payment.reconcile_denied', pay.id, reason, { reconciledAt: pay.reconciledAt ?? null, why: 'already_decided' });
            return fail(res, 409, 'already_decided', { reconciledAt: pay.reconciledAt ?? null });
          }
          const snapshot = snapshotLocalAccounts();
          pay.reconciled = true; pay.reconciledAt = now().toISOString();
          if (!commitLocalAccounts(res, snapshot)) return;
          const entry = audit(session, 'payment.reconcile', pay.id, reason, {});
          return json(res, 200, { ok: true, payment: pay, auditId: entry.id });
        }
        if (seg[1] === 'payments' && seg[2] && seg[3] === 'refund') {
          const session = gate(req, res, { minRole: 'admin', stepUp: true, mutation: true, reason }); if (!session) return;
          const pay = find('payments', seg[2]); if (!pay) return fail(res, 404, 'payment_not_found');
          // Credit follows the same settled spellings as
          // reconciliation. A payment that has not settled, or
          // whose credit is already recorded, cannot be credited.
          if (!SETTLED_PAYMENT_STATUSES.includes(pay.status)) return fail(res, 409, 'payment_not_creditable', { status: pay.status });
          // No refunds, credit only, except where law requires a
          // refund. This records service credit; no money moves here.
          const snapshot = snapshotLocalAccounts();
          pay.status = 'credit_recorded_local';
          pay.creditRecordedAt = now().toISOString();
          if (!commitLocalAccounts(res, snapshot)) return;
          const entry = audit(session, 'payment.credit_recorded', pay.id, reason, { moneyMoved: false });
          return json(res, 200, { ok: true, payment: pay, moneyMoved: false, note: 'Credit recorded locally. No refunds, credit only. No money moved.', auditId: entry.id });
        }
        if (seg[1] === 'board-runs' && seg[2] === 'incidents' && seg[3] && seg[4] === 'acknowledge') {
          const session = gate(req, res, { minRole: 'operator', mutation: true, reason }); if (!session) return;
          // The incident on the screen may be a real withheld
          // incident from the daily run records or a local
          // placeholder. Both are acknowledged the same way, and
          // the acknowledgement is saved in the durable records
          // file either way. One acknowledgement only: a second
          // is refused, and a fixed incident is not open to
          // acknowledge.
          const shown = allBoardIncidents().find((x) => x.id === seg[3]);
          if (!shown) return fail(res, 404, 'incident_not_found');
          if (shown.status === 'acknowledged') {
            return fail(res, 409, 'already_acknowledged', { status: shown.status });
          }
          if (shown.status !== 'open') {
            return fail(res, 409, 'incident_not_open', { status: shown.status });
          }
          const snapshot = snapshotQueues();
          let inc = find('incidents', seg[3]);
          if (!inc) {
            inc = { id: seg[3], status: 'open' };
            state.incidents.push(inc);
          }
          inc.status = 'acknowledged';
          inc.acknowledgedBy = session.account.id;
          inc.acknowledgedAt = now().toISOString();
          if (!commitQueues(res, snapshot)) return;
          const entry = audit(session, 'incident.acknowledge', inc.id, reason, {});
          const incident = allBoardIncidents().find((x) => x.id === seg[3]) ?? inc;
          return json(res, 200, { ok: true, incident, auditId: entry.id });
        }
        const moderation = [
          ['challenge', 'moderation', 'challengeQueue', 'challenge.moderation'],
          ['code-hub', 'moderation', 'codeHubQueue', 'code_hub.moderation'],
        ];
        for (const [area, verb, listName, action] of moderation) {
          if (seg[1] === area && seg[2] === verb && seg[3]) {
            const session = gate(req, res, { minRole: 'operator', mutation: true, reason }); if (!session) return;
            if (!['approve', 'reject'].includes(body.decision)) return fail(res, 422, 'decision_must_be_approve_or_reject');
            if (!find(listName, seg[3]) && (adminStorage || supportStorePath)) {
              // Real entries (Code Hub B24, Challenge B39) live in
              // the shared store. One decision only: a second is
              // 409, and the first stays in history and audit.
              const isChallenge = area === 'challenge';
              let store;
              try { store = isChallenge ? readChallengeEntries() : readCodeHubEntries(); }
              catch { return fail(res, 503, isChallenge ? 'challenge_store_corrupt' : 'code_hub_store_corrupt'); }
              const entry = store.entries.find((e) => e.id === seg[3]);
              if (!entry) return fail(res, 404, 'item_not_found');
              const baseData = structuredClone(store.data);
              const view = isChallenge ? challengeItem : codeHubItem;
              const item = view(entry);
              if (item.status !== 'pending') return fail(res, 409, 'already_decided', { status: item.status });
              const at = now().toISOString();
              if (isChallenge) {
                // Settlement status is untouched; moderation alone
                // decides queue state and leaderboard counting.
                entry.moderation = body.decision === 'approve' ? 'approved' : 'rejected';
              } else if (body.decision === 'approve') {
                entry.status = 'visible'; entry.moderation = 'approved';
                for (const r of entry.reports || []) r.active = false;
                entry.activeReportCount = 0;
              } else {
                entry.status = 'hidden'; entry.moderation = 'rejected';
              }
              entry.moderatedBy = session.account.id; entry.moderatedAt = at;
              entry.moderationHistory = [...(entry.moderationHistory || []),
                { decision: body.decision, by: session.account.id, at, reason }];
              writeSupportStore(store.data, [entry.id], baseData,
                isChallenge ? 'challengeEntries' : 'codeHubEntries');
              const auditEntry = audit(session, action, entry.id, reason, { decision: body.decision });
              return json(res, 200, { ok: true, item: view(entry), auditId: auditEntry.id });
            }
            const item = find(listName, seg[3]); if (!item) return fail(res, 404, 'item_not_found');
            if (item.status !== 'pending') return fail(res, 409, 'already_decided', { status: item.status });
            const snapshot = snapshotQueues();
            item.status = body.decision === 'approve' ? 'approved' : 'rejected';
            item.decidedBy = session.account.id; item.decidedAt = now().toISOString();
            if (!commitQueues(res, snapshot)) return;
            const entry = audit(session, action, item.id, reason, { decision: body.decision });
            return json(res, 200, { ok: true, item: maskIdentity(item, session), auditId: entry.id });
          }
        }
        if (seg[1] === 'challenge' && seg[2] === 'prizes' && seg[3] && seg[4] === 'fulfil') {
          const session = gate(req, res, { minRole: 'admin', stepUp: true, mutation: true, reason }); if (!session) return;
          const prize = find('prizes', seg[3]); if (!prize) return fail(res, 404, 'prize_not_found');
          if (prize.status !== 'pending') return fail(res, 409, 'already_decided', { status: prize.status });
          // Prize budget is a gated item. Fulfilment stays blocked until the
          // budget is approved outside this local UI.
          if (prize.budgetApproved !== true) {
            audit(session, 'challenge.prize_fulfil_denied', prize.id, reason, { why: 'prize_budget_gate' });
            return fail(res, 409, 'prize_budget_gate', { hint: 'Prize budget is gated. Fulfilment opens only after budget approval.' });
          }
          const snapshot = snapshotQueues();
          prize.status = 'fulfilled'; prize.fulfilledBy = session.account.id; prize.fulfilledAt = now().toISOString();
          if (!commitQueues(res, snapshot)) return;
          const entry = audit(session, 'challenge.prize_fulfil', prize.id, reason, {});
          return json(res, 200, { ok: true, prize: maskIdentity(prize, session), auditId: entry.id });
        }
        if (seg[1] === 'support' && seg[2] === 'report-problem' && !seg[3]) {
          const session = gate(req, res, { minRole: 'support', mutation: true, reason, permission: 'support:operate' }); if (!session) return;
          if (!SUPPORT_TAGS.includes(body.tag)) return fail(res, 422, 'unknown_tag', { tags: SUPPORT_TAGS });
          if (!String(body.summary ?? '').trim()) return fail(res, 422, 'summary_required');
          const item = {
            id: `support-${++state.seq}`, title: String(body.summary).trim().slice(0, 200),
            tag: body.tag, status: 'pending', draft: null,
            createdAt: now().toISOString(), seededLocal: true,
          };
          const snapshot = snapshotQueues();
          state.supportQueue.push(item);
          if (!commitQueues(res, snapshot)) return;
          const entry = audit(session, 'support.report_problem', item.id, reason, { tag: body.tag });
          return json(res, 201, { ok: true, item: maskIdentity(item, session), auditId: entry.id });
        }
        // Support drafts: support and operators prepare. Only the
        // owner, or an account the owner assigned support administer
        // who did not prepare the draft, approves or rejects. Admin
        // alone is not the owner. Send delivers into the real user
        // thread when joined; placeholder items stay queued not
        // sent. There is no auto-send path.
        if (seg[1] === 'support' && seg[2] && seg[3] === 'draft-prepare') {
          const session = gate(req, res, { minRole: 'support', mutation: true, reason, permission: 'support:operate' }); if (!session) return;
          const resolved = resolveSupportItem(res, seg[2]); if (!resolved) return;
          const { item } = resolved;
          if (!['pending', 'draft_rejected'].includes(item.status)) return fail(res, 409, 'already_decided', { status: item.status });
          const snapshot = snapshotQueues();
          if (typeof body.editedDraft === 'string' && body.editedDraft.trim()) item.draft = body.editedDraft.trim().slice(0, 2000);
          if (!item.draft) return fail(res, 422, 'draft_required');
          item.status = 'draft_prepared';
          item.preparedBy = session.account.id; item.preparedAt = now().toISOString();
          resolved.persist();
          if (!resolved.thread && !commitQueues(res, snapshot)) return;
          const entry = audit(session, 'support.draft_prepared', item.id, reason, { sent: false });
          return json(res, 200, { ok: true, item: maskIdentity(item, session), sent: false, auditId: entry.id });
        }
        if (seg[1] === 'support' && seg[2] && (seg[3] === 'draft-approve' || seg[3] === 'draft-reject')) {
          const session = gate(req, res, { minRole: 'support', stepUp: true, mutation: true, reason, permission: 'support:administer' }); if (!session) return;
          const resolved = resolveSupportItem(res, seg[2]); if (!resolved) return;
          const { item } = resolved;
          if (!isOwner(session.account.role)
            && item.preparedBy === session.account.id) {
            audit(session, 'support.approval_separation_denied', item.id, reason,
              { preparedBy: item.preparedBy });
            return fail(res, 403, 'support_approval_separation');
          }
          if (!['pending', 'draft_prepared'].includes(item.status)) return fail(res, 409, 'already_decided', { status: item.status });
          const snapshot = snapshotQueues();
          if (typeof body.editedDraft === 'string' && body.editedDraft.trim()) item.draft = body.editedDraft.trim().slice(0, 2000);
          // Approving nothing is not a decision: an empty or blank draft
          // cannot be approved (rejecting one stays allowed).
          if (seg[3] === 'draft-approve' && !String(item.draft || '').trim()) {
            return fail(res, 422, 'draft_required');
          }
          item.status = seg[3] === 'draft-approve' ? 'draft_approved' : 'draft_rejected';
          item.decidedBy = session.account.id; item.decidedAt = now().toISOString();
          item.approvedBy = seg[3] === 'draft-approve' ? session.account.id : null;
          item.approvedByRole = seg[3] === 'draft-approve' ? session.account.role : null;
          resolved.persist();
          if (!resolved.thread && !commitQueues(res, snapshot)) return;
          const entry = audit(session, 'support.draft_decision', item.id, reason, { decision: item.status, sent: false });
          return json(res, 200, { ok: true, item: maskIdentity(item, session), sent: false, note: resolved.thread ? 'Owner decision recorded. Send delivers the reply into the user thread.' : 'Owner decision recorded locally. Sending plugs in with the support channel at deploy.', auditId: entry.id });
        }
        if (seg[1] === 'support' && seg[2] && seg[3] === 'send') {
          const session = gate(req, res, { minRole: 'support', stepUp: true, mutation: true, reason, permission: 'support:administer' }); if (!session) return;
          const resolved = resolveSupportItem(res, seg[2]); if (!resolved) return;
          const { item, thread } = resolved;
          if (!isOwner(session.account.role)
            && !effectiveRestrictions(godModeRestrictions, now().getTime())
              .external_sharing.enabled) {
            audit(session, 'support.send_denied', item.id, reason,
              { why: 'external_sharing_disabled' });
            return fail(res, 403, 'external_sharing_disabled');
          }
          if (!isOwner(session.account.role)
            && item.preparedBy === session.account.id) {
            audit(session, 'support.send_denied', item.id, reason,
              { why: 'support_approval_separation' });
            return fail(res, 403, 'support_approval_separation');
          }
          const approverAccount = Object.values(ACCOUNTS)
            .find((account) => account.id === item.approvedBy);
          const approvalValid = item.approvedByRole === OWNER_ROLE
            || (approverAccount
              && accountPermissions(approverAccount)
                .includes('support:administer'));
          if (item.status !== 'draft_approved' || !approvalValid) {
            audit(session, 'support.send_denied', item.id, reason, { status: item.status, why: 'owner_approval_required' });
            return fail(res, 409, 'owner_approval_required', { status: item.status });
          }
          if (!String(item.draft || '').trim()) return fail(res, 422, 'draft_required');
          if (thread) {
            if (thread.status === 'closed') return fail(res, 409, 'thread_closed', { reference: thread.reference });
            const at = now().toISOString();
            thread.messages = thread.messages || [];
            thread.messages.push({ from: 'support', text: item.draft.trim(), at });
            thread.status = 'answered';
            item.status = 'answered'; item.draft = null; item.approvedBy = null; item.approvedByRole = null;
            item.messages = thread.messages;
            resolved.persist();
            const entry = audit(session, 'support.reply_sent', item.id, reason,
              { sent: true, delivered: 'in_app_thread', reference: thread.reference });
            return json(res, 200, { ok: true, item: maskIdentity(item, session), sent: true, delivered: 'in_app_thread',
              note: `Reply delivered into the user thread ${thread.reference}. Email stays gated on the domain.`, auditId: entry.id });
          }
          const snapshot = snapshotQueues();
          item.status = 'queued_not_sent';
          item.queuedAt = now().toISOString();
          if (!commitQueues(res, snapshot)) return;
          const entry = audit(session, 'support.queued_not_sent', item.id, reason, { sent: false });
          return json(res, 200, { ok: true, item: maskIdentity(item, session), sent: false, note: 'Queued, not sent. This placeholder item has no user thread. Real inboxes are gated on the domain.', auditId: entry.id });
        }
        if (seg[1] === 'abuse-rules' && seg[2] && seg[3] === 'apply') {
          const rule = state.abuseRules.find((r) => r.id === seg[2]);
          const suspend = rule?.action === 'suspend';
          const session = gate(req, res, { minRole: suspend ? 'admin' : 'operator', stepUp: suspend, mutation: true, reason }); if (!session) return;
          if (!rule) return fail(res, 404, 'unknown_rule');
          const user = find('users', String(body.userId ?? '')); if (!user) return fail(res, 404, 'user_not_found');
          if (!Number.isFinite(body.observed) || body.observed < rule.threshold) {
            return fail(res, 422, 'threshold_not_met', { threshold: rule.threshold, unit: rule.unit });
          }
          // The abuse flag and its effect live on the local user
          // record, so they save through the same durable records
          // commit as every other local account action. Without
          // this, a restart silently reverted a suspension, a
          // throttle, or a warning while the audit log still said
          // the action happened.
          const snapshot = snapshotLocalAccounts();
          user.abuseFlags = [...(user.abuseFlags ?? []), { rule: rule.id, action: rule.action, observed: body.observed, at: now().toISOString() }];
          if (rule.action === 'suspend') user.status = 'suspended';
          if (rule.action === 'throttle') user.throttled = true;
          if (rule.action === 'warn') user.warnings = (user.warnings ?? 0) + 1;
          if (!commitLocalAccounts(res, snapshot)) return;
          const entry = audit(session, 'abuse.action', user.id, reason, { rule: rule.id, action: rule.action, observed: body.observed, threshold: rule.threshold });
          return json(res, 200, { ok: true, rule, user: maskIdentity(userView(user), session), auditId: entry.id });
        }
        if (seg[1] === 'abuse-rules' && seg[2] && !seg[3]) {
          const session = gate(req, res, { minRole: 'admin', stepUp: true, mutation: true, reason }); if (!session) return;
          const rule = state.abuseRules.find((r) => r.id === seg[2]);
          if (!rule) return fail(res, 404, 'unknown_rule');
          if (body.threshold !== undefined && (!Number.isFinite(body.threshold) || body.threshold <= 0)) return fail(res, 422, 'threshold_must_be_positive');
          if (body.action !== undefined && !ABUSE_ACTIONS.includes(body.action)) return fail(res, 422, 'unknown_action', { actions: ABUSE_ACTIONS });
          if (body.owner !== undefined && !String(body.owner).trim()) return fail(res, 422, 'owner_required');
          const before = { ...rule };
          Object.assign(rule, {
            ...(body.threshold !== undefined ? { threshold: body.threshold } : {}),
            ...(body.action !== undefined ? { action: body.action } : {}),
            ...(body.owner !== undefined ? { owner: String(body.owner).trim() } : {}),
          });
          if (!commitControls(res, () => Object.assign(rule, before))) return;
          const entry = audit(session, 'abuse.rule_update', rule.id, reason, { before, after: { ...rule } });
          return json(res, 200, { ok: true, rule, auditId: entry.id });
        }
        if (seg[1] === 'harm' && seg[2] === 'controls' && !seg[3]) {
          const session = gate(req, res, { minRole: 'admin', stepUp: true, mutation: true, reason }); if (!session) return;
          if (body.coolingOffHours !== undefined && (!Number.isFinite(body.coolingOffHours) || body.coolingOffHours < 0)) return fail(res, 422, 'cooling_off_hours_invalid');
          for (const key of ['lowerVarianceFirst', 'lotteryTapGate']) {
            if (body[key] !== undefined && typeof body[key] !== 'boolean') return fail(res, 422, `${key}_must_be_boolean`);
          }
          const before = { ...state.harmControls };
          Object.assign(state.harmControls, {
            ...(body.coolingOffHours !== undefined ? { coolingOffHours: body.coolingOffHours } : {}),
            ...(body.lowerVarianceFirst !== undefined ? { lowerVarianceFirst: body.lowerVarianceFirst } : {}),
            ...(body.lotteryTapGate !== undefined ? { lotteryTapGate: body.lotteryTapGate } : {}),
          });
          if (!commitControls(res, () => { state.harmControls = before; })) return;
          const entry = audit(session, 'harm.controls_update', 'harm-controls', reason, { before, after: { ...state.harmControls } });
          return json(res, 200, { ok: true, controls: state.harmControls, auditId: entry.id });
        }
        if (seg[1] === 'harm' && seg[2] === 'self-exclusions' && !seg[3]) {
          const session = gate(req, res, { minRole: 'operator', mutation: true, reason }); if (!session) return;
          const user = find('users', String(body.userId ?? '')); if (!user) return fail(res, 404, 'user_not_found');
          const endsAt = new Date(body.endsAt ?? '');
          if (Number.isNaN(endsAt.getTime()) || endsAt.getTime() <= now().getTime()) return fail(res, 422, 'ends_at_must_be_future');
          const existing = activeExclusion(user.id);
          if (existing) {
            audit(session, 'harm.self_exclusion_denied', user.id, reason, { why: 'already_self_excluded', exclusionId: existing.id });
            return fail(res, 409, 'already_self_excluded', {
              hint: 'This user already has an active self-exclusion. A second one would split the record, so nothing was changed.',
            });
          }
          const exclusion = {
            id: `excl-${++state.seq}`, userId: user.id, status: 'active',
            startedAt: now().toISOString(), endsAt: endsAt.toISOString(), seededLocal: true,
          };
          state.selfExclusions.push(exclusion);
          if (!commitRecords(res, () => { state.selfExclusions.pop(); state.seq -= 1; })) return;
          const entry = audit(session, 'harm.self_exclusion_start', exclusion.id, reason, { userId: user.id, endsAt: exclusion.endsAt });
          return json(res, 201, { ok: true, exclusion: maskIdentity(exclusion, session), auditId: entry.id });
        }
        if (seg[1] === 'harm' && seg[2] === 'self-exclusions' && seg[3] && seg[4] === 'reverse') {
          const session = gate(req, res, { minRole: 'admin', stepUp: true, mutation: true, reason }); if (!session) return;
          const exclusion = find('selfExclusions', seg[3]); if (!exclusion) return fail(res, 404, 'exclusion_not_found');
          if (exclusion.status !== 'active') return fail(res, 409, 'already_decided', { status: exclusion.status });
          // An exclusion whose end date has passed reads expired on
          // every screen, and reversing it here is the close out that
          // records the ending, so it succeeds and is audited below.
          // Q14 hard rule: nobody reverses a self-exclusion early. Not
          // support, not admin. The denial itself is audited.
          if (new Date(exclusion.endsAt).getTime() > now().getTime()) {
            audit(session, 'harm.reverse_denied', exclusion.id, reason, { endsAt: exclusion.endsAt, why: 'cannot_reverse_early' });
            return fail(res, 409, 'cannot_reverse_early', { endsAt: exclusion.endsAt });
          }
          const beforeExclusion = { ...exclusion };
          exclusion.status = 'reversed';
          exclusion.reversedAt = now().toISOString();
          if (!commitRecords(res, () => {
            exclusion.status = beforeExclusion.status;
            if (beforeExclusion.reversedAt === undefined) delete exclusion.reversedAt;
            else exclusion.reversedAt = beforeExclusion.reversedAt;
          })) return;
          const entry = audit(session, 'harm.self_exclusion_reverse', exclusion.id, reason, { userId: exclusion.userId });
          return json(res, 200, { ok: true, exclusion: maskIdentity(exclusion, session), auditId: entry.id });
        }
        if (seg[1] === 'costs' && seg[2] === 'feed' && !seg[3]) {
          const session = gate(req, res, { minRole: 'admin', stepUp: true, mutation: true, reason }); if (!session) return;
          if (!Array.isArray(body.lines)) return fail(res, 422, 'lines_must_be_array');
          const beforeFeed = state.costFeed;
          state.costFeed = structuredClone(body.lines);
          if (!commitControls(res, () => { state.costFeed = beforeFeed; })) return;
          if (supportStorePath) {
            try {
              const data = readLocalData(['costFeed', 'vendorCalls']);
              const next = { ...data, costFeed: structuredClone(body.lines), costFeedUpdatedAt: now().toISOString() };
              writeSupportStore(next, ['cost-feed'], data, 'costFeed');
            } catch (e) {
              state.costFeed = beforeFeed;
              if (e instanceof SupportStoreCorrupt) return fail(res, 503, 'account_store_corrupt');
              throw e;
            }
            let data;
            try { data = readLocalData(['costFeed', 'entitlements', 'users']); }
            catch { return fail(res, 503, 'account_store_corrupt'); }
            const report = joinedCosts(data);
            const entry = audit(session, 'costs.feed_ingest', 'cost-feed', reason, {
              lines: body.lines.length, invalid: report.invalidFeedLines.length,
              alerts: report.alerts.map((a) => `${a.vendor}:${a.kind}`),
            });
            return json(res, 200, { ok: true, joined: true, ...report, auditId: entry.id });
          }
          const report = costReport();
          const entry = audit(session, 'costs.feed_ingest', 'cost-feed', reason, {
            lines: body.lines.length, invalid: report.invalidFeedLines.length,
            alerts: report.alerts.map((a) => `${a.vendor}:${a.kind}`),
          });
          return json(res, 200, { ok: true, ...report, auditId: entry.id });
        }
        if (seg[1] === 'announcements' && !seg[2]) {
          const session = gate(req, res, { minRole: 'admin', stepUp: true, mutation: true, reason, permission: 'announcements:administer' }); if (!session) return;
          if (!isOwner(session.account.role)
            && !effectiveRestrictions(godModeRestrictions, now().getTime())
              .external_sharing.enabled) {
            audit(session, 'announcement.publish_denied', 'announcements', reason,
              { why: 'external_sharing_disabled' });
            return fail(res, 403, 'external_sharing_disabled');
          }
          if (!String(body.title ?? '').trim() || !String(body.text ?? '').trim()) return fail(res, 422, 'title_and_text_required');
          const audience = validateAudience(body.audience,
            TIERS.map((t) => t.code).filter((c) => c !== 'free-trial'));
          if (!audience.ok) return fail(res, 422, audience.error);
          let expiresAt = null;
          if (body.expiresAt !== undefined && body.expiresAt !== null) {
            const at = new Date(body.expiresAt);
            if (Number.isNaN(at.getTime()) || at.getTime() <= now().getTime()) {
              return fail(res, 422, 'expires_at_must_be_future');
            }
            expiresAt = at.toISOString();
          }
          const title = String(body.title).trim().slice(0, 200);
          const text = String(body.text).trim().slice(0, 2000);
          let record;
          if (annPath) {
            // File first, audit after: a failed write answers 503
            // with state and audit untouched, so the screen never
            // claims a publish that did not persist.
            try {
              record = createAnnouncement(annPath, {
                title, body: text, audience: audience.audience, expiresAt,
                createdBy: session.account.id, now,
              });
            } catch { return fail(res, 503, 'announcement_write_failed'); }
          } else {
            // No shared file configured: keep the durable records
            // file path main already uses beside in-memory rehearsal.
            record = {
              id: `ann-${++state.seq}`, title, text,
              readOnly: true, repliesEnabled: false,
              audience: audience.audience, expiresAt,
              publishedAt: now().toISOString(), publishedBy: session.account.id, seededLocal: true,
            };
            state.announcements.push(record);
            if (!commitRecords(res, () => { state.announcements.pop(); state.seq -= 1; })) return;
          }
          const entry = audit(session, 'announcement.publish', record.id, reason,
            { readOnly: true, audience: record.audience, expiresAt: record.expiresAt });
          return json(res, 201, { ok: true, announcement: annView(record), auditId: entry.id });
        }
        if (seg[1] === 'announcements' && seg[2] && seg[3] === 'expire' && !seg[4]) {
          const session = gate(req, res, { minRole: 'admin', stepUp: true, mutation: true, reason, permission: 'announcements:administer' }); if (!session) return;
          let result;
          if (annPath) {
            try { result = expireAnnouncement(annPath, seg[2], { now }); }
            catch { return fail(res, 503, 'announcement_write_failed'); }
          } else {
            const record = state.announcements.find((r) => r.id === seg[2]);
            if (!record) result = null;
            else if (record.expiredAt) result = { record, changed: false };
            else {
              record.expiredAt = now().toISOString();
              if (!commitRecords(res, () => { delete record.expiredAt; })) return;
              result = { record, changed: true };
            }
          }
          if (!result) return fail(res, 404, 'announcement_not_found');
          const entry = result.changed
            ? audit(session, 'announcement.expire', result.record.id, reason, { readOnly: true })
            : null;
          return json(res, 200, {
            ok: true, announcement: annView(result.record),
            changed: result.changed, auditId: entry ? entry.id : null,
          });
        }
      }

      return fail(res, 404, 'not_found');
    } catch (e) {
      // Lock and merge refusals fail closed: nothing was written.
      // They are plain retryable client errors, not server faults,
      // so the operator sees what happened and what to do next.
      if (e && e.code === 'local_db_locked') {
        return fail(res, 409, 'store_locked', {
          message: 'Another writer is saving right now. Nothing was changed. Wait a moment and try again.',
        });
      }
      if (e && e.code === 'store_hardlinked') {
        return fail(res, 409, 'store_hardlinked', {
          message: 'The shared store file has an extra link, so saving could split it into two copies. Nothing was changed. Remove the extra link, then try again.',
        });
      }
      if (e && e.code === 'support_store_conflict') {
        return fail(res, 409, 'support_store_conflict', {
          message: 'This record changed while you were working. Nothing was overwritten. Reload the record and try again.',
          recordId: e.recordId || null,
          fields: Array.isArray(e.fields) ? e.fields : [],
        });
      }
      if (e instanceof SupportStoreCorrupt) {
        return fail(res, 503, 'support_store_corrupt', {
          message: 'The shared store could not be read. Nothing was changed.',
        });
      }
      return fail(res, 500, 'internal_error', { detail: String(e && e.message || e) });
    }
  });
  // Sweep timer. One sweep runs at server start and then on the named
  // interval. The alert routing restriction is checked inside every
  // sweep, so a disabled toggle sweeps nothing. The timer is unref'd
  // so it never holds the process open, and it stops on close.
  const sweepConfig = parseSweepInterval(env[NOTIFICATION_SWEEP_ENV]);
  let notificationSweepTimer = null;
  if (sweepConfig.ok) {
    notificationSweep.intervalMs = sweepConfig.ms;
    notificationSweep.timerState = 'scheduled';
    notificationSweepTimer = setInterval(() => {
      void runNotificationSweep('interval');
    }, sweepConfig.ms);
    if (typeof notificationSweepTimer.unref === 'function') {
      notificationSweepTimer.unref();
    }
    server.on('close', () => {
      if (notificationSweepTimer) clearInterval(notificationSweepTimer);
      notificationSweepTimer = null;
      notificationSweep.timerState = 'stopped';
    });
    queueMicrotask(() => { void runNotificationSweep('start'); });
  } else {
    notificationSweep.timerState = 'invalid_config';
    notificationSweep.configError = sweepConfig.error;
  }
  server.adminState = state;
  server.flushAdminStorage = flushAdminStorage;
  server.adminStorageStatus = adminStorageStatus;
  server.trinityDashboard = trinityDashboard;
  server.auditStore = auditLog;
  server.incidentDispatcher = incidentDispatcher;
  server.goatMcpServer = goatMcpServer;
  return server;
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const deployedDirect = ['NODE_ENV', 'GOAT_ENV', 'APP_ENV', 'ENVIRONMENT']
    .some((slot) => ['production', 'prod', 'staging', 'stage', 'preview']
      .includes(String(process.env[slot] ?? '').trim().toLowerCase()));
  if (deployedDirect || String(process.env.GOAT_STORAGE_MODE || '').toLowerCase() === 'neon') {
    throw new Error('admin_storage_async_required: start deployed administrator through app/admin-main.mjs so Neon storage loads before boot');
  }
  const port = Number(process.env.PORT || 8789);
  createApp().listen(port, '127.0.0.1', () => {
    console.log(`GOAT AI admin UI (local placeholder) at http://127.0.0.1:${port}`);
    console.log('Local placeholder accounts: viewer, support, operator, admin, owner. Password hash comes from ADMIN_UI_LOCAL_PASSWORD_HASH or the state-dir hash file; with neither, the first-run setup panel is served.');
  });
}
