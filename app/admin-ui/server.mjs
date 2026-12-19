// GOAT AI admin UI, local beta only. Standalone, no dependencies.
// Placeholder login, in-memory state seeded empty, no vendor keys, no money,
// no subscriber data. Privileged actions need a reason, a step-up check and
// an audit entry (Q54 shape). Real auth, database and vendors plug in at
// deploy time. Run: node server.mjs (PORT, default 8789).
// Set ADMIN_AUDIT_LOG_PATH for a durable file-backed audit chain.
import { createServer } from 'node:http';
import {
  existsSync, linkSync, mkdirSync, readFileSync, renameSync, unlinkSync, writeFileSync,
} from 'node:fs';
import { homedir } from 'node:os';
import { dirname, join } from 'node:path';
import { pbkdf2Sync, randomBytes, scryptSync, timingSafeEqual } from 'node:crypto';
import { fileURLToPath } from 'node:url';
import {
  createMemoryAuditStore, createFileAuditStore, AuditStoreCorruptError,
} from './audit-store.mjs';
import { buildCatalogue } from '../beta-ops/src/catalogue.mjs';

// Hash chain helpers live with the store adapters; re-exported so existing
// imports keep working.
export { auditHash, verifyAuditChain } from './audit-store.mjs';

const page = readFileSync(new URL('./index.html', import.meta.url), 'utf8');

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
export const ROLES = ['viewer', 'operator', 'admin'];
const RANK = { viewer: 1, operator: 2, admin: 3 };
const STEP_UP_WINDOW_MS = 5 * 60 * 1000;
const SESSION_TTL_MS = 8 * 60 * 60 * 1000;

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
  { code: 'free-trial', label: 'Free Trial', days: 1, naira: 0, chatDelaySeconds: null, note: 'One day, no chat.' },
  { code: 'jjc', label: 'JJC', days: 1, naira: 200, chatDelaySeconds: 60, note: 'Local rails once per 7 days.' },
  { code: 'obong-owo', label: 'Tier 2', days: 7, naira: 1899, chatDelaySeconds: 10, note: '30 days: 5999.' },
  { code: 'odogwu', label: 'Tier 3', days: 1, naira: 599, chatDelaySeconds: 0, note: '7 days: 3499. 30 days: 9999. Instant.' },
]);

const KILL_DEFAULTS = {
  'bundle:publish': false, 'bundle:serve': false,
  'feature:conversion': true, 'feature:payments': true, 'feature:llm-chat': true,
  'feature:challenge': true, 'feature:code-hub': true,
  'provider:gemini': true, 'provider:deepseek': true,
};

const FLAG_DEFAULTS = [
  'conversion', 'llm-chat', 'corners-shadow', 'challenge', 'code-hub',
  'loyalty', 'telegram-parity', 'payments', 'feeling-lucky',
];
// Q94: every flag carries an owner, an expiry and a rollout cohort. Local
// defaults are unassigned on purpose, so the expiry and owner alerts show
// until a real owner and date are set at deploy.
const flagDefault = (name) => ({
  name, enabled: false, owner: 'unassigned-local',
  expiresAt: '2027-01-15T00:00:00.000Z', cohort: 'founding-first', rolloutPercent: 0,
});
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
  { tier: 'jjc', window: 'within 24 hours', route: 'standard queue' },
  { tier: 'free-trial', window: 'within 24 hours', route: 'help articles first' },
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
  { method: 'GET', path: '/api/auth/me', minRole: 'viewer' },
  { method: 'POST', path: '/api/auth/step-up', minRole: 'operator' },
  { method: 'GET', path: '/api/overview', minRole: 'viewer' },
  { method: 'GET', path: '/api/users', minRole: 'viewer' },
  { method: 'GET', path: '/api/entitlements', minRole: 'viewer' },
  { method: 'GET', path: '/api/payments', minRole: 'viewer' },
  { method: 'GET', path: '/api/board-runs', minRole: 'viewer' },
  { method: 'GET', path: '/api/challenge', minRole: 'viewer' },
  { method: 'GET', path: '/api/code-hub', minRole: 'viewer' },
  { method: 'GET', path: '/api/support', minRole: 'viewer' },
  { method: 'GET', path: '/api/openapi', minRole: 'admin' },
  { method: 'GET', path: '/api/costs', minRole: 'viewer' },
  { method: 'GET', path: '/api/kill-switches', minRole: 'operator' },
  { method: 'GET', path: '/api/audit', minRole: 'admin' },
  { method: 'GET', path: '/api/audit/verify', minRole: 'admin' },
  { method: 'GET', path: '/api/vendors', minRole: 'viewer' },
  { method: 'GET', path: '/api/feature-flags', minRole: 'viewer' },
  { method: 'GET', path: '/api/abuse-rules', minRole: 'viewer' },
  { method: 'GET', path: '/api/harm', minRole: 'viewer' },
  { method: 'GET', path: '/api/announcements', minRole: 'viewer' },
  { method: 'GET', path: '/api/milestones', minRole: 'viewer' },
  { method: 'POST', path: '/api/milestones', minRole: 'operator' },
  { method: 'POST', path: '/api/milestones/:id', minRole: 'operator' },
  { method: 'POST', path: '/api/local-placeholder/queue-item', minRole: 'operator' },
  { method: 'POST', path: '/api/kill-switches/:name', minRole: 'admin', stepUp: true },
  { method: 'POST', path: '/api/feature-flags/:name', minRole: 'admin', stepUp: true },
  { method: 'POST', path: '/api/users/:id/tier', minRole: 'admin', stepUp: true },
  { method: 'POST', path: '/api/users/:id/suspend', minRole: 'admin', stepUp: true },
  { method: 'POST', path: '/api/users/:id/role', minRole: 'admin', stepUp: true },
  { method: 'POST', path: '/api/users/:id/beta-cohort', minRole: 'admin', stepUp: true },
  { method: 'POST', path: '/api/users/:id/founding-badge', minRole: 'admin', stepUp: true },
  { method: 'POST', path: '/api/users/:id/beta-consent', minRole: 'operator' },
  { method: 'POST', path: '/api/entitlements/grant', minRole: 'admin', stepUp: true },
  { method: 'POST', path: '/api/entitlements/:id/extend', minRole: 'admin', stepUp: true },
  { method: 'POST', path: '/api/entitlements/:id/revoke', minRole: 'admin', stepUp: true },
  { method: 'POST', path: '/api/payments/:id/reconcile', minRole: 'admin', stepUp: true },
  { method: 'POST', path: '/api/payments/:id/refund', minRole: 'admin', stepUp: true },
  { method: 'POST', path: '/api/board-runs/incidents/:id/acknowledge', minRole: 'operator' },
  { method: 'POST', path: '/api/challenge/moderation/:id', minRole: 'operator' },
  { method: 'POST', path: '/api/challenge/prizes/:id/fulfil', minRole: 'admin', stepUp: true },
  { method: 'POST', path: '/api/code-hub/moderation/:id', minRole: 'operator' },
  { method: 'POST', path: '/api/support/report-problem', minRole: 'operator' },
  { method: 'POST', path: '/api/support/:id/draft-prepare', minRole: 'operator' },
  { method: 'POST', path: '/api/support/:id/send', minRole: 'admin', stepUp: true },
  { method: 'POST', path: '/api/support/:id/draft-approve', minRole: 'admin', stepUp: true },
  { method: 'POST', path: '/api/support/:id/draft-reject', minRole: 'admin', stepUp: true },
  { method: 'POST', path: '/api/abuse-rules/:name/apply', minRole: 'operator' },
  { method: 'POST', path: '/api/abuse-rules/:name', minRole: 'admin', stepUp: true },
  { method: 'POST', path: '/api/harm/controls', minRole: 'admin', stepUp: true },
  { method: 'POST', path: '/api/harm/self-exclusions', minRole: 'operator' },
  { method: 'POST', path: '/api/harm/self-exclusions/:id/reverse', minRole: 'admin', stepUp: true },
  { method: 'POST', path: '/api/announcements', minRole: 'admin', stepUp: true },
  { method: 'POST', path: '/api/costs/feed', minRole: 'admin', stepUp: true },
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
].map(([name, purpose, envVar]) => ({ name, purpose, envVar }));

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

export function createApp({ now = () => new Date(), seed = {}, env = process.env, auditStore } = {}) {
  const state = createState(seed);
  // Default is the old in-memory log, unchanged. Set ADMIN_AUDIT_LOG_PATH
  // (or inject a store) for a durable file-backed chain that survives
  // restart. A corrupt file refuses to open: the app fails closed at boot.
  const auditLog = auditStore
    ?? (env.ADMIN_AUDIT_LOG_PATH
      ? createFileAuditStore(env.ADMIN_AUDIT_LOG_PATH)
      : createMemoryAuditStore());
  // Read-only view for existing consumers of state.audit. The store stays
  // the single source of truth; there is no second copy to drift.
  Object.defineProperty(state, 'audit', { get: () => auditLog.entries() });
  const sessions = new Map();
  const loginFailures = new Map(); // ip -> count, local lockout shape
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
  if (!password && !passwordHash && existsSync(hashFile)) {
    passwordHash = parsePasswordHash(readFileSync(hashFile, 'utf8').trim());
    if (!passwordHash) {
      throw new Error('admin password hash file is malformed: boot refused, fix or remove the hash file and restart');
    }
  }
  let setupRequired = !password && !passwordHash;
  const buildId = String(env.GOAT_BUILD_ID || env.GIT_SHA || '').trim() || 'local-unversioned';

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
  const sessionFor = (req) => {
    const s = sessions.get(bearer(req));
    if (!s || s.expiresAt < now().getTime()) return null;
    return s;
  };
  const sameSecret = (given) => {
    if (setupRequired) return false;
    if (passwordHash) {
      const derived = passwordHash.kind === 'pbkdf2'
        ? pbkdf2Sync(String(given || ''), passwordHash.salt,
          passwordHash.iterations, passwordHash.hash.length, 'sha256')
        : scryptSync(String(given || ''), passwordHash.salt,
          passwordHash.hash.length, { N: passwordHash.N, r: passwordHash.r, p: passwordHash.p });
      return timingSafeEqual(derived, passwordHash.hash);
    }
    const a = Buffer.from(String(given || ''));
    const b = Buffer.from(password);
    return a.length === b.length && timingSafeEqual(a, b);
  };
  // Append-only and hash chained. There is no update or delete path, and
  // entries are frozen before they are stored or returned.
  const audit = (session, action, target, reason, detail = {}) => auditLog.append({
    at: now().toISOString(), actor: session.account.id, role: session.account.role,
    action, target, reason, detail,
  });
  const fail = (res, code, error, extra = {}) => json(res, code, { ok: false, error, ...extra });

  // A written reason is text a person typed: no coercion of objects,
  // arrays, numbers or booleans, and zero-width format characters alone
  // are blank. Same rule the liveproof guard enforces, so the direct
  // admin surface cannot be used to bypass it.
  const writtenReason = (value) => (typeof value === 'string'
    ? value.replace(/\p{Cf}/gu, '').trim() : '');

  // Gate helper. Returns the session, or sends the error and returns null.
  // Order matters: auth, then role, then step-up, then reason. Every
  // mutation needs a non-empty reason and writes an audit entry.
  function gate(req, res, { minRole = 'viewer', stepUp = false, reason = null, mutation = false } = {}) {
    const session = sessionFor(req);
    if (!session) { fail(res, 401, 'auth_required', { hint: 'Sign in with a local placeholder account.' }); return null; }
    if (RANK[session.account.role] < RANK[minRole]) {
      fail(res, 403, 'forbidden', { need: minRole, have: session.account.role });
      return null;
    }
    if (stepUp && (!session.steppedUpAt || now().getTime() - session.steppedUpAt > STEP_UP_WINDOW_MS)) {
      fail(res, 403, 'step_up_required', { hint: 'Confirm the local placeholder password again, then retry within 5 minutes. Real MFA plugs in at deploy.' });
      return null;
    }
    if (mutation && !writtenReason(reason)) {
      fail(res, 422, 'reason_required', { hint: 'Every privileged action needs a written reason. It is stored in the audit log.' });
      return null;
    }
    // Fail closed before any state changes: a corrupt or tampered audit
    // log blocks mutations, so no privileged action runs unaudited.
    if (mutation && !auditLog.verify().ok) {
      fail(res, 503, 'audit_store_corrupt', { hint: 'Audit log failed verification. Mutations are blocked until it is repaired.' });
      return null;
    }
    return session;
  }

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
  const supportStorePath = env.GOAT_LOCAL_DB || null;
  class SupportStoreCorrupt extends Error {}
  const readSupportStore = () => {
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
  const writeSupportStore = (data) => {
    mkdirSync(dirname(supportStorePath), { recursive: true });
    const tmp = `${supportStorePath}.admin-${process.pid}.tmp`;
    writeFileSync(tmp, JSON.stringify(data, null, 2));
    renameSync(tmp, supportStorePath);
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
  const realSupportItems = () => (supportStorePath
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
    if (!supportStorePath) return { data: null, entries: [] };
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
    if (!supportStorePath) return { data: null, entries: [] };
    const { data } = readSupportStore();
    if (data.challengeEntries !== undefined && !Array.isArray(data.challengeEntries))
      throw new SupportStoreCorrupt('challenge store shape is wrong');
    data.challengeEntries = data.challengeEntries || [];
    return { data, entries: data.challengeEntries };
  };
  const realChallengeItems = () => readChallengeEntries().entries
    .filter((e) => e?.id && e?.category).map(challengeItem).reverse();
  // EH join: overview, users, payments, costs and vendors read the
  // same shared store the three queues already read. One reader,
  // re-read per request, never writes on a read screen. A missing
  // file is a joined empty store. A corrupt file or a collection
  // of the wrong shape throws, and each screen answers its own
  // 503 code. Corrupt never renders as empty.
  const readLocalStore = (collections = []) => {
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
  const coll = (data, name) => (data && Array.isArray(data[name]) ? data[name] : []);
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
  const screenMeta = (data, note) => ({
    joined: Boolean(data),
    source: data ? 'local store' : null,
    asOf: now().toISOString(),
    asOfWAT: wat(now().getTime()),
    note,
  });
  const notJoinedNote = (what) =>
    `Not joined: GOAT_LOCAL_DB is not set for admin, so real ${what} are not in this screen. Counts are unknown, not zero. Seeded rehearsal rows stay labelled and uncounted.`;
  const maskEmail = (email, role) => {
    if (!email || typeof email !== 'string') return null;
    if (RANK[role] >= RANK.operator) return email;
    const [local, domain] = email.split('@');
    return domain ? `${(local || '?').slice(0, 1)}***@${domain}` : '***';
  };
  const maskReference = (reference, role) => {
    if (!reference || typeof reference !== 'string') return null;
    if (RANK[role] >= RANK.operator) return reference;
    return `...${reference.slice(-6)}`;
  };
  // Entitlement state from the record alone: active inside the
  // paid window, grace for 7 days past expiry, then expired.
  const entitlementState = (ent) => {
    if (!ent) return { status: 'none', grace: false, expiresAt: null };
    const expiresMs = typeof ent.expiresAt === 'number'
      ? ent.expiresAt : new Date(ent.expiresAt ?? '').getTime();
    if (ent.status === 'revoked')
      return { status: 'revoked', grace: false, expiresAt: isoTime(ent.expiresAt) };
    if (!Number.isFinite(expiresMs))
      return { status: 'unknown', grace: false, expiresAt: null };
    const t = now().getTime();
    if (t < expiresMs) return { status: 'active', grace: false, expiresAt: isoTime(expiresMs) };
    if (t < expiresMs + 7 * 24 * 3600e3)
      return { status: 'grace', grace: true, expiresAt: isoTime(expiresMs) };
    return { status: 'expired', grace: false, expiresAt: isoTime(expiresMs) };
  };
  const paidUserCount = (data) => {
    if (!data) return null;
    const ids = new Set();
    for (const ent of coll(data, 'entitlements')) {
      if (!ent?.userId || !ent.tier || ent.tier === 'free-trial') continue;
      if (entitlementState(ent).status === 'active') ids.add(ent.userId);
    }
    return ids.size;
  };
  // Resolve a queue id to a mutable item plus a persist step.
  // Placeholder items live in memory; real threads persist to the
  // shared store. Returns null after sending 404 or 503.
  const resolveSupportItem = (res, id) => {
    const placeholder = find('supportQueue', id);
    if (placeholder) return { item: placeholder, thread: null, persist: () => {} };
    if (!supportStorePath) { fail(res, 404, 'item_not_found'); return null; }
    let store;
    try { store = readSupportStore(); }
    catch { fail(res, 503, 'support_store_corrupt'); return null; }
    const thread = store.threads.find((t) => t.id === id && isQueueThread(t));
    if (!thread) { fail(res, 404, 'item_not_found'); return null; }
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
      thread.approvedByRole = item.approvedByRole || null;
      thread.updatedAt = now().toISOString();
      writeSupportStore(store.data);
    };
    return { item, thread, persist };
  };
  // Counts for overview. Joined counts come from the real store.
  // Not joined, users, entitlements and payments are null, never
  // zero and never the seeded rehearsal count. Health and the
  // heartbeat call this with no store argument and keep the local
  // placeholder counts they already had.
  const counts = (data) => ({
    users: data === undefined ? state.users.length
      : data ? coll(data, 'users').length : null,
    entitlements: data === undefined ? state.entitlements.length
      : data ? coll(data, 'entitlements').length : null,
    payments: data === undefined ? state.payments.length
      : data ? coll(data, 'checkouts').length : null,
    boardRuns: state.boardRuns.length,
    openIncidents: state.incidents.filter((x) => x.status === 'open').length,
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
    announcements: state.announcements.length,
    milestones: state.milestones.length,
    consentRecords: state.consentRecords.length,
    selfExclusionsActive: state.selfExclusions.filter((x) => x.status === 'active').length,
    abuseRules: state.abuseRules.length,
  });
  // Seeded rehearsal user, allowlist field by field. The old
  // spread sent every stored field to the browser. Real users
  // carry a password hash object, a telegram id and a clerk id,
  // so no projection in this file spreads a user record again.
  const userView = (u) => ({
    id: u.id ?? null,
    email: u.email ?? null,
    displayName: u.displayName ?? null,
    tier: u.tier ?? null,
    status: u.status ?? 'active',
    role: u.role ?? null,
    betaCohort: u.betaCohort ?? null,
    foundingBadge: u.betaCohort === 'founding' || u.foundingBadge === true,
    seededLocal: true,
  });
  // Real user, allowlist only. Email is masked for viewer and
  // whole for operator and above. Telegram is a boolean. Clerk
  // shows last 4 characters at most. Password hash, salt, session
  // token hashes, raw telegram id and exclusion hashes never
  // leave. The sessions collection is never read here.
  const realUserView = (u, ent, usageRow, role) => {
    const stateOf = entitlementState(ent);
    const accountState = u.excluded ? 'excluded' : u.paused ? 'paused' : 'active';
    return {
      id: u.id ?? null,
      displayName: u.displayName || null,
      email: maskEmail(u.email, role),
      tier: ent?.tier ?? 'none',
      entitlementStatus: stateOf.status,
      entitlementExpiresAt: stateOf.expiresAt,
      entitlementGrace: stateOf.grace,
      accountState,
      status: accountState,
      telegramLinked: Boolean(u.telegramId),
      clerkIdLast4: typeof u.clerkId === 'string' && u.clerkId
        ? u.clerkId.slice(-4) : null,
      legalVersion: u.legalVersion ?? null,
      legalAcceptedAt: isoTime(u.legalAcceptedAt),
      createdAt: isoTime(u.createdAt),
      createdAtWAT: wat(u.createdAt),
      queriesToday: usageRow ? usageRow.queries ?? null : null,
      conversionsToday: usageRow ? usageRow.conversions ?? null : null,
      betaCohort: 'not recorded',
      foundingBadge: 'not recorded',
      source: 'local store',
    };
  };
  const usersProjection = (data, role) => {
    const seededUsers = state.users.map(userView);
    const betaCohort = {
      target: 50,
      targetNote: 'Beta target, not a measurement.',
      founding: null,
      foundingNote: 'Founding is not recorded on real rows yet.',
      seededFounding: state.users.filter((u) => u.betaCohort === 'founding').length,
    };
    if (!data) {
      return {
        ...screenMeta(null, notJoinedNote('users')),
        tiers: TIERS, users: seededUsers, seededUsers,
        counts: { users: null, seededUsers: seededUsers.length },
        consentRecords: state.consentRecords, betaCohort,
      };
    }
    const ents = new Map(coll(data, 'entitlements')
      .filter((e) => e?.userId).map((e) => [e.userId, e]));
    const today = lagosDay(now().getTime());
    const usage = new Map(coll(data, 'usage')
      .filter((x) => x?.userId && x.day === today).map((x) => [x.userId, x]));
    const users = coll(data, 'users').filter((u) => u?.id)
      .map((u) => realUserView(u, ents.get(u.id), usage.get(u.id), role));
    return {
      ...screenMeta(data, users.length
        ? 'Real user records from the local store, joined to entitlements and today usage. Seeded rehearsal rows are listed apart and uncounted.'
        : 'Joined to the local store. It holds no user records yet.'),
      tiers: TIERS, users, seededUsers,
      counts: { users: users.length, seededUsers: seededUsers.length },
      consentRecords: state.consentRecords, betaCohort,
    };
  };
  const paymentsProjection = (data, role) => {
    const seededPayments = state.payments.map((p) => ({
      id: p.id ?? null, userId: p.userId ?? null, amount: p.amount ?? null,
      reference: p.reference ?? null, status: p.status ?? null,
      reconciled: p.reconciled ?? null, entitled: p.entitled ?? null,
      amountKobo: p.amountKobo ?? null,
      expectedAmountKobo: p.expectedAmountKobo ?? null,
      createdAt: isoTime(p.createdAt),
      seededLocal: true,
    }));
    if (!data) {
      const byStatus = {};
      for (const p of state.payments)
        byStatus[p.status || 'unknown'] = (byStatus[p.status || 'unknown'] || 0) + 1;
      return {
        ...screenMeta(null, notJoinedNote('payments')),
        payments: seededPayments, seededPayments,
        reconciliation: {
          total: null, seededTotal: seededPayments.length, byStatus: {},
          seededByStatus: byStatus, mismatches: null,
          paidWithoutEntitlement: null,
          entitlementsWithoutPaidCheckout: null, stalePending: null,
          amountMismatch: 'not recorded locally', webhookEventCount: null,
          rule: 'Entitlement only by signed webhook. Reconciliation poller plugs in with the payment vendors at deploy.',
        },
      };
    }
    const checkouts = coll(data, 'checkouts').filter((c) => c?.reference);
    const ents = coll(data, 'entitlements').filter((e) => e?.userId);
    const entRefs = new Set(ents.map((e) => e.reference).filter(Boolean));
    const paidRefs = new Set(checkouts
      .filter((c) => c.status === 'paid').map((c) => c.reference));
    const payments = checkouts.map((c) => ({
      id: maskReference(c.reference, role),
      reference: maskReference(c.reference, role),
      userId: c.userId ?? null,
      provider: c.provider ?? null,
      rail: c.provider ?? null,
      tier: c.tier ?? null,
      days: c.days ?? null,
      amountMinor: Number.isFinite(c.amountMinor) ? c.amountMinor : null,
      amountNaira: Number.isFinite(c.amountMinor) ? c.amountMinor / 100 : null,
      currency: c.currency ?? null,
      status: c.status ?? 'unknown',
      createdAt: isoTime(c.createdAt),
      createdAtWAT: wat(c.createdAt),
      entitlementLinked: entRefs.has(c.reference),
      localPlaceholder: true,
      source: 'local store',
    }));
    const byStatus = {};
    for (const c of checkouts)
      byStatus[c.status || 'unknown'] = (byStatus[c.status || 'unknown'] || 0) + 1;
    const staleBefore = now().getTime() - 10 * 60e3;
    const paidWithoutEntitlement = checkouts
      .filter((c) => c.status === 'paid' && !entRefs.has(c.reference))
      .map((c) => maskReference(c.reference, role));
    const entitlementsWithoutPaidCheckout = ents
      .filter((e) => !e.reference || !paidRefs.has(e.reference))
      .map((e) => ({
        userId: e.userId, tier: e.tier ?? null,
        reference: maskReference(e.reference, role),
      }));
    const stalePending = checkouts
      .filter((c) => c.status === 'pending'
        && Number.isFinite(c.createdAt) && c.createdAt < staleBefore)
      .map((c) => maskReference(c.reference, role));
    return {
      ...screenMeta(data, payments.length
        ? 'Real checkout records from the local store. Local placeholder checkout rows: no money moves on the local rail, so a paid local checkout is never revenue.'
        : 'Joined to the local store. It holds no payment records yet. Local placeholder checkout rows: no money moves on the local rail.'),
      payments, seededPayments,
      reconciliation: {
        total: payments.length, seededTotal: seededPayments.length, byStatus,
        mismatches: paidWithoutEntitlement.length
          + entitlementsWithoutPaidCheckout.length + stalePending.length,
        paidWithoutEntitlement, entitlementsWithoutPaidCheckout, stalePending,
        stalePendingWindowMinutes: 10,
        amountMismatch: 'not recorded locally',
        underpaid: 'not recorded locally',
        webhookEventCount: coll(data, 'webhookEvents').length,
        rule: 'Entitlement only by signed webhook. Pending checkouts older than the 10 minute poll window are stale. Credit only, no refunds, except where law requires one.',
      },
    };
  };
  const entitlementsProjection = (data, role) => {
    const seededEntitlements = state.entitlements.map((e) => ({
      id: e.id ?? null, userId: e.userId ?? null, tier: e.tier ?? null,
      status: e.status ?? null, expiresAt: isoTime(e.expiresAt),
      seededLocal: true,
    }));
    if (!data) {
      return {
        ...screenMeta(null, notJoinedNote('entitlements')),
        entitlements: seededEntitlements, seededEntitlements,
        counts: { entitlements: null, seededEntitlements: seededEntitlements.length },
      };
    }
    const entitlements = coll(data, 'entitlements')
      .filter((e) => e?.userId).map((e) => {
        const stateOf = entitlementState(e);
        return {
          id: maskReference(e.reference, role) ?? e.userId,
          reference: maskReference(e.reference, role),
          userId: e.userId, tier: e.tier ?? null,
          provider: e.provider ?? null, status: stateOf.status,
          grace: stateOf.grace, grantedAt: isoTime(e.grantedAt),
          expiresAt: stateOf.expiresAt, expiresAtWAT: wat(e.expiresAt),
          source: 'local store',
        };
      });
    return {
      ...screenMeta(data, entitlements.length
        ? 'Real entitlement records from the local store. Seeded rehearsal rows are listed apart and uncounted.'
        : 'Joined to the local store. It holds no entitlement records yet.'),
      entitlements, seededEntitlements,
      counts: { entitlements: entitlements.length,
        seededEntitlements: seededEntitlements.length },
    };
  };
  const activeExclusion = (userId) => state.selfExclusions.find(
    (x) => x.userId === userId && x.status === 'active' && new Date(x.endsAt).getTime() > now().getTime(),
  );
  // Q83 FinOps feed shape: one line per vendor with spent, cap, currency,
  // period, source and asOf. Invalid lines are reported with capped
  // fields only, never guessed and never echoed whole. Warn at 80
  // percent of cap, breach at 100 percent. Paid users count real
  // active entitlements when joined, and are null when not joined,
  // so cost per paid user is never a division by rehearsal data.
  const costReport = (feedLines, paidUsers) => {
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
        return { vendor: v.name, spent: null, cap: null, currency: null, status: 'unknown', warnAtPercent: 80, breachAtPercent: 100, source: null, asOf: null, period: null };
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
  const costsProjection = (data) => {
    const feed = data ? coll(data, 'costFeed') : state.costFeed;
    const report = costReport(feed, paidUserCount(data));
    return {
      ...screenMeta(data, data
        ? (feed.length
          ? 'Cost feed read from the local store, so it survives an admin restart. No feed line means spend unknown, never zero. Warn at 80 percent of cap, breach at 100 percent.'
          : 'Joined to the local store. It holds no cost feed lines yet, so spend is unknown, never zero.')
        : `${notJoinedNote('costs')} Seeded rehearsal feed lines may show below and are never counted as paid users.`),
      ...report,
      seededFeedLines: data ? state.costFeed.length : 0,
    };
  };
  // Vendor catalogue rows with derived status only. Configured is
  // env presence in this process, boolean only, value never read
  // into the response. Absent means not visible to admin, not
  // proof the vendor is unconfigured. Health is derived from
  // vendorCalls records the vendor paths write on every real
  // call: fresh success, fresh failure, stale when the last call
  // is over 24 hours old, unknown when no record exists. Unknown
  // and stale never render green. No ping is invented here, and
  // stored call fields are re-sanitised on read, allowlist only.
  const vendorsProjection = (data) => {
    // Cap headroom comes from the joined cost report only. A
    // seeded rehearsal feed never fills a vendor row.
    const costs = data ? Object.fromEntries(costsProjection(data).rows
      .map((r) => [r.vendor, r])) : {};
    const calls = new Map(coll(data, 'vendorCalls')
      .filter((c) => c?.vendor || c?.name)
      .map((c) => [c.vendor || c.name, c]));
    const vendors = VENDORS.map((v) => {
      const configuredVisible = Boolean(env[v.envVar]);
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
      return {
        name: v.name, purpose: v.purpose, envVar: v.envVar,
        configuredVisible,
        status: configuredVisible ? 'visible_to_admin' : 'not_visible_to_admin',
        note: configuredVisible
          ? 'Env var present in the admin process. The value is never shown or logged here.'
          : 'Not visible to admin: the env var is absent in the admin process. That is not proof the vendor is unconfigured, because keys may live in the secure vault.',
        health, lastSuccessfulCall, lastFailureAt, lastFailureClass,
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
        capHeadroom: costs[v.name]?.headroom ?? null,
        costStatus: costs[v.name]?.status ?? 'unknown',
      };
    });
    return {
      ...screenMeta(data, data
        ? 'Vendor status derived from admin-process env visibility, vendorCalls records and the joined cost feed.'
        : `${notJoinedNote('vendor call records')} Env visibility below is admin-process only.`),
      vendors,
      counts: {
        vendors: vendors.length,
        notVisibleToAdmin: vendors.filter((v) => !v.configuredVisible).length,
        withRecordedFailure: vendors.filter((v) => v.health === 'failure_recorded').length,
        stale: vendors.filter((v) => v.health === 'stale').length,
        unknownHealth: vendors.filter((v) => v.health === 'unknown').length,
      },
    };
  };
  // Mutation fence. Read screens join real records, so a mutation
  // against a real id refuses with 409 instead of editing a
  // memory copy and reporting success. Seeded rehearsal ids keep
  // working. Wiring real mutations is the entitlement lane.
  const fenceReal = (res, kind, id) => {
    if (!supportStorePath || id === undefined || id === null) return false;
    let data;
    try {
      data = readLocalStore(['users', 'checkouts', 'entitlements']);
    } catch {
      fail(res, 503, `${kind}_store_corrupt`);
      return true;
    }
    const hit = kind === 'payments'
      ? coll(data, 'checkouts').some((c) => c?.reference === id)
      : kind === 'entitlements'
        ? coll(data, 'entitlements').some((e) => e
          && (e.id === id || e.reference === id || e.userId === id))
        : coll(data, 'users').some((u) => u?.id === id);
    if (!hit) return false;
    fail(res, 409, 'read_only_join', {
      hint: 'This is a real record from the local store. The admin join is read-only and the mutation path is not wired, so nothing was changed.',
    });
    return true;
  };
  const flagReport = () => {
    const flags = [...state.featureFlags.values()].map((f) => ({ ...f }));
    const alerts = [];
    for (const f of flags) {
      const expires = f.expiresAt ? new Date(f.expiresAt).getTime() : NaN;
      if (Number.isFinite(expires) && expires <= now().getTime()) alerts.push({ flag: f.name, kind: 'expired', expiresAt: f.expiresAt, owner: f.owner });
      else if (Number.isFinite(expires) && expires - now().getTime() <= 7 * 24 * 3600e3) alerts.push({ flag: f.name, kind: 'expiring_soon', expiresAt: f.expiresAt, owner: f.owner });
      if (!f.owner || f.owner === 'unassigned-local') alerts.push({ flag: f.name, kind: 'owner_unassigned', owner: f.owner ?? null });
    }
    return { flags, alerts };
  };
  const emptyNote = 'Local placeholder state. Empty until real records exist. Nothing here is invented.';

  const server = createServer(async (req, res) => {
    const url = new URL(req.url, 'http://localhost');
    const path = url.pathname;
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
        // Setup mode reports nothing beyond "waiting for first run".
        if (setupRequired) return json(res, 200, { ok: true, app: 'admin-ui', setupRequired: true, buildId });
        return json(res, 200, { ok: true, app: 'admin-ui', mode: 'local-beta-placeholder', money: false, subscriberData: false, buildId, counts: counts() });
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
        return json(res, 201, { ok: true, setupComplete: true, note: 'Sign in as admin with the password you just set. The same password is the step-up confirmation.' });
      }

      if (path === '/api/auth/login' && req.method === 'POST') {
        if (setupRequired) return fail(res, 503, 'setup_required', { hint: 'Set the admin password in the first-run panel first.' });
        const ip = req.socket?.remoteAddress ?? 'unknown';
        if ((loginFailures.get(ip) ?? 0) >= 10) return fail(res, 429, 'login_locked', { hint: 'Too many failed sign-ins from this address. Wait and retry.' });
        const body = await readBody(req); if (!body) return fail(res, 400, 'invalid_json');
        const account = ACCOUNTS[String(body.username || '').trim().toLowerCase()];
        if (!account || !sameSecret(body.password)) {
          loginFailures.set(ip, (loginFailures.get(ip) ?? 0) + 1);
          return fail(res, 401, 'invalid_credentials');
        }
        loginFailures.delete(ip);
        const token = randomBytes(24).toString('hex');
        sessions.set(token, { account, expiresAt: now().getTime() + SESSION_TTL_MS, steppedUpAt: null });
        return json(res, 200, { ok: true, token, account, mode: 'local placeholder login', note: 'Real auth provider and MFA plug in at deploy.' });
      }
      if (path === '/api/auth/logout' && req.method === 'POST') {
        sessions.delete(bearer(req));
        return json(res, 200, { ok: true });
      }
      if (path === '/api/auth/me' && req.method === 'GET') {
        const session = gate(req, res); if (!session) return;
        return json(res, 200, { ok: true, account: session.account, steppedUp: Boolean(session.steppedUpAt && now().getTime() - session.steppedUpAt <= STEP_UP_WINDOW_MS) });
      }
      if (path === '/api/auth/step-up' && req.method === 'POST') {
        const session = gate(req, res, { minRole: 'operator' }); if (!session) return;
        const body = await readBody(req); if (!body) return fail(res, 400, 'invalid_json');
        if (!sameSecret(body.password)) return fail(res, 401, 'step_up_failed');
        session.steppedUpAt = now().getTime();
        audit(session, 'auth.step_up', session.account.id, 'Step-up confirmation for privileged actions');
        return json(res, 200, { ok: true, steppedUp: true, windowMinutes: 5, note: 'Placeholder step-up. Real MFA plugs in at deploy.' });
      }

      if (path === '/api/heartbeat' && req.method === 'GET') {
        const session = gate(req, res); if (!session) return;
        res.writeHead(200, { 'content-type': 'text/event-stream', 'cache-control': 'no-store', connection: 'keep-alive', 'x-content-type-options': 'nosniff' });
        const tick = () => res.write(`event: heartbeat\ndata: ${JSON.stringify({ ok: true, at: now().toISOString(), buildId, counts: counts(), checks: { server: 'up', board: state.boardRuns.length ? 'seen' : 'none-yet', payments: 'test-mode-only', intercom: 'not-connected' } })}\n\n`);
        tick();
        const timer = setInterval(tick, 1000);
        req.on('close', () => clearInterval(timer));
        return;
      }
      if (path === '/api/overview' && req.method === 'GET') {
        const session = gate(req, res); if (!session) return;
        let data;
        try {
          data = readLocalStore(['users', 'entitlements', 'usage', 'checkouts',
            'webhookEvents', 'costFeed', 'vendorCalls', 'supportThreads',
            'challengeEntries', 'codeHubEntries']);
        } catch { return fail(res, 503, 'overview_store_corrupt'); }
        const role = session.account.role;
        const users = usersProjection(data, role);
        const payments = paymentsProjection(data, role);
        const costs = costsProjection(data);
        const vendors = vendorsProjection(data);
        const today = lagosDay(now().getTime());
        const paymentsToday = data
          ? coll(data, 'checkouts').filter((c) => Number.isFinite(c?.createdAt)
            && lagosDay(c.createdAt) === today).length
          : null;
        const queuePending = (real, seeded, statuses) => (data
          ? [...seeded, ...real].filter((x) => statuses.includes(x.status)).length
          : null);
        const tile = (id, label, count, source, screen) => ({
          id, label, count: data ? count : null, source, screen,
          asOf: now().toISOString(), asOfWAT: wat(now().getTime()),
          note: data ? null : 'Not joined: GOAT_LOCAL_DB is not set for admin.',
        });
        const tiles = [
          tile('users', 'Users', users.counts.users, 'local store users', 'users'),
          tile('payments-today', 'Payments today', paymentsToday,
            'local store checkouts', 'payments'),
          tile('payment-mismatches', 'Payment mismatches',
            payments.reconciliation.mismatches,
            'local store checkouts and entitlements', 'payments'),
          tile('cost-alerts', 'Cost warn or breach', costs.alerts.length,
            'local store costFeed', 'costs'),
          tile('vendors-not-visible', 'Vendors not visible to admin',
            vendors.counts.notVisibleToAdmin,
            'admin process env visibility', 'vendors'),
          tile('vendors-failed', 'Vendors with a recorded failure',
            vendors.counts.withRecordedFailure,
            'local store vendorCalls', 'vendors'),
          tile('support-pending', 'Open support',
            queuePending(coll(data, 'supportThreads').filter(isQueueThread)
              .map(threadItem), state.supportQueue, ['pending', 'draft_prepared']),
            'local store supportThreads', 'support'),
          tile('challenge-pending', 'Challenge pending',
            queuePending(coll(data, 'challengeEntries')
              .filter((e) => e?.id && e?.category).map(challengeItem),
            state.challengeQueue, ['pending']),
            'local store challengeEntries', 'challenge'),
          tile('code-hub-pending', 'Code Hub pending',
            queuePending(coll(data, 'codeHubEntries')
              .filter((e) => e?.id && e?.code).map(codeHubItem),
            state.codeHubQueue, ['pending']),
            'local store codeHubEntries', 'codehub'),
        ];
        const tierUsers = (code) => (data
          ? users.users.filter((u) => u.tier === code).length : null);
        return json(res, 200, {
          ok: true,
          mode: data ? 'local store join' : 'local placeholder',
          ...screenMeta(data, data
            ? 'Every tile derives from its source screen on the same local store read. Kill switch and flag tiles stay local.'
            : notJoinedNote('overview records')),
          counts: {
            ...counts(data),
            paymentsToday,
            paymentMismatches: data ? payments.reconciliation.mismatches : null,
            costAlerts: data ? costs.alerts.length : null,
            vendorsNotVisibleToAdmin: data ? vendors.counts.notVisibleToAdmin : null,
            vendorsWithRecordedFailure: data
              ? vendors.counts.withRecordedFailure : null,
          },
          tiles,
          tiers: TIERS.map((t) => ({ ...t, users: tierUsers(t.code) })),
          killSwitches: [...state.killSwitches]
            .map(([name, engaged]) => ({ name, engaged })),
        });
      }
      if (path === '/api/users' && req.method === 'GET') {
        const session = gate(req, res); if (!session) return;
        let data;
        try { data = readLocalStore(['users', 'entitlements', 'usage']); }
        catch { return fail(res, 503, 'users_store_corrupt'); }
        return json(res, 200, {
          ok: true, ...usersProjection(data, session.account.role),
        });
      }
      if (path === '/api/entitlements' && req.method === 'GET') {
        const session = gate(req, res); if (!session) return;
        let data;
        try { data = readLocalStore(['entitlements']); }
        catch { return fail(res, 503, 'entitlements_store_corrupt'); }
        return json(res, 200, {
          ok: true, ...entitlementsProjection(data, session.account.role),
        });
      }
      if (path === '/api/payments' && req.method === 'GET') {
        const session = gate(req, res); if (!session) return;
        let data;
        try {
          data = readLocalStore(['checkouts', 'entitlements', 'webhookEvents']);
        } catch { return fail(res, 503, 'payments_store_corrupt'); }
        return json(res, 200, {
          ok: true, ...paymentsProjection(data, session.account.role),
        });
      }
      if (path === '/api/board-runs' && req.method === 'GET') {
        const session = gate(req, res); if (!session) return;
        return json(res, 200, {
          ok: true, note: emptyNote, runs: state.boardRuns,
          incidents: state.incidents.map((i) => ({ fixAgentStatus: 'unknown', ...i })),
        });
      }
      if (path === '/api/challenge' && req.method === 'GET') {
        const session = gate(req, res); if (!session) return;
        let real;
        try { real = realChallengeItems(); }
        catch { return fail(res, 503, 'challenge_store_corrupt'); }
        return json(res, 200, {
          ok: true, joined: Boolean(supportStorePath),
          note: supportStorePath
            ? 'Real Challenge entries from the public app store, with legs and decision history, plus any local placeholder items.'
            : 'Not joined: GOAT_LOCAL_DB is not set for admin, so real Challenge entries are not in this queue.',
          queue: [...real, ...state.challengeQueue], prizes: state.prizes,
        });
      }
      if (path === '/api/code-hub' && req.method === 'GET') {
        const session = gate(req, res); if (!session) return;
        let real;
        try { real = realCodeHubItems(); }
        catch { return fail(res, 503, 'code_hub_store_corrupt'); }
        return json(res, 200, {
          ok: true, joined: Boolean(supportStorePath),
          note: supportStorePath
            ? 'Real shared codes from the public app store, with report and decision history, plus any local placeholder items.'
            : 'Not joined: GOAT_LOCAL_DB is not set for admin, so real shared codes are not in this queue.',
          queue: [...real, ...state.codeHubQueue],
        });
      }
      if (path === '/api/support' && req.method === 'GET') {
        const session = gate(req, res); if (!session) return;
        let real;
        try { real = realSupportItems(); }
        catch { return fail(res, 503, 'support_store_corrupt'); }
        return json(res, 200, {
          ok: true, joined: Boolean(supportStorePath),
          note: supportStorePath
            ? 'Real user threads from the shared local store, plus any local placeholder items.'
            : emptyNote,
          queue: [...real, ...state.supportQueue],
          rule: supportStorePath
            ? 'Operators prepare drafts. Only the owner role (admin) approves. Send delivers the reply into the user thread under its reference. Placeholder items stay queued-not-sent.'
            : 'Not joined: GOAT_LOCAL_DB is not set for admin, so real user threads are not in this queue. Operators prepare drafts, only the owner role (admin) approves, and sending stays queued-not-sent.',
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
        let data;
        try { data = readLocalStore(['costFeed', 'entitlements']); }
        catch { return fail(res, 503, 'costs_store_corrupt'); }
        return json(res, 200, { ok: true, ...costsProjection(data) });
      }
      if (path === '/api/kill-switches' && req.method === 'GET') {
        const session = gate(req, res, { minRole: 'operator' }); if (!session) return;
        return json(res, 200, { ok: true, switches: [...state.killSwitches].map(([name, engaged]) => ({ name, engaged })) });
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
          store: auditLog.kind,
          note: 'Append-only and hash chained. No update or delete route exists.',
        });
      }
      if (path === '/api/audit/verify' && req.method === 'GET') {
        const session = gate(req, res, { minRole: 'admin' }); if (!session) return;
        const chain = auditLog.verify();
        return json(res, chain.ok ? 200 : 503,
          { ...chain, entries: chain.ok ? chain.entries : null, store: auditLog.kind });
      }
      if (path === '/api/vendors' && req.method === 'GET') {
        const session = gate(req, res); if (!session) return;
        let data;
        try {
          data = readLocalStore(['vendorCalls', 'costFeed', 'entitlements']);
        } catch { return fail(res, 503, 'vendors_store_corrupt'); }
        return json(res, 200, { ok: true, ...vendorsProjection(data) });
      }
      if (path === '/api/feature-flags' && req.method === 'GET') {
        const session = gate(req, res); if (!session) return;
        return json(res, 200, {
          ok: true,
          note: 'Local flags only, each with owner, expiry and rollout cohort. Expired and unassigned flags alert here.',
          ...flagReport(),
        });
      }
      if (path === '/api/abuse-rules' && req.method === 'GET') {
        const session = gate(req, res); if (!session) return;
        return json(res, 200, {
          ok: true, rules: state.abuseRules,
          note: 'Threshold, action and owner per rule. Applying a rule needs the threshold met, a reason and an audit entry. Suspend needs admin plus step-up.',
        });
      }
      if (path === '/api/harm' && req.method === 'GET') {
        const session = gate(req, res); if (!session) return;
        return json(res, 200, {
          ok: true, controls: state.harmControls, selfExclusions: state.selfExclusions,
          rule: 'Lower-variance first, Lottery behind an explicit tap gate, cooling-off before higher-variance play. A self-exclusion cannot be reversed early by support or admin.',
        });
      }
      if (path === '/api/announcements' && req.method === 'GET') {
        const session = gate(req, res); if (!session) return;
        return json(res, 200, {
          ok: true, announcements: [...state.announcements].reverse(),
          note: 'Community announcements are read-only. Replies are disabled by design.',
        });
      }

      if (path === '/api/milestones' && req.method === 'GET') {
        const session = gate(req, res); if (!session) return;
        return json(res, 200, {
          ok: true, milestones: state.milestones, phases: MILESTONE_PHASES, statuses: MILESTONE_STATUSES,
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
        state[spec[0]].push(item);
        audit(session, 'local_placeholder.create', item.id, writtenReason(body.reason), { kind: body.kind });
        return json(res, 201, { ok: true, item });
      }

      // Mutations. Pattern: /api/<area>/<id>/<verb> or /api/<area>/<name>
      const seg = path.split('/').filter(Boolean).map(decodeURIComponent);
      if (req.method === 'POST' && seg[0] === 'api') {
        const body = await readBody(req); if (!body) return fail(res, 400, 'invalid_json');
        const reason = writtenReason(body.reason);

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
          const entry = audit(session, 'milestone.update', milestone.id, reason, { before: { phase: before.phase, status: before.status }, after: { phase: milestone.phase, status: milestone.status } });
          return json(res, 200, { ok: true, milestone, auditId: entry.id });
        }
        if (seg[1] === 'kill-switches' && seg[2]) {
          const session = gate(req, res, { minRole: 'admin', stepUp: true, mutation: true, reason }); if (!session) return;
          if (!state.killSwitches.has(seg[2])) return fail(res, 404, 'unknown_switch');
          if (typeof body.engaged !== 'boolean') return fail(res, 422, 'engaged_must_be_boolean');
          const before = state.killSwitches.get(seg[2]);
          state.killSwitches.set(seg[2], body.engaged);
          const entry = audit(session, 'kill_switch.toggle', seg[2], reason, { before, after: body.engaged });
          return json(res, 200, { ok: true, switch: { name: seg[2], engaged: body.engaged }, auditId: entry.id });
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
          state.featureFlags.set(seg[2], flag);
          const entry = audit(session, 'feature_flag.toggle', seg[2], reason, { before: before.enabled, after: flag.enabled, cohort: flag.cohort, rolloutPercent: flag.rolloutPercent });
          return json(res, 200, { ok: true, flag, auditId: entry.id });
        }
        if (seg[1] === 'users' && seg[2] && seg[3] === 'tier') {
          const session = gate(req, res, { minRole: 'admin', stepUp: true, mutation: true, reason }); if (!session) return;
          if (fenceReal(res, 'users', seg[2])) return;
          const user = find('users', seg[2]); if (!user) return fail(res, 404, 'user_not_found');
          if (!TIERS.some((t) => t.code === body.tier)) return fail(res, 422, 'unknown_tier');
          const before = user.tier; user.tier = body.tier;
          const entry = audit(session, 'user.tier_change', user.id, reason, { before, after: body.tier });
          return json(res, 200, { ok: true, user: userView(user), auditId: entry.id });
        }
        if (seg[1] === 'users' && seg[2] && seg[3] === 'suspend') {
          const session = gate(req, res, { minRole: 'admin', stepUp: true, mutation: true, reason }); if (!session) return;
          if (fenceReal(res, 'users', seg[2])) return;
          const user = find('users', seg[2]); if (!user) return fail(res, 404, 'user_not_found');
          user.status = body.suspended ? 'suspended' : 'active';
          const entry = audit(session, 'user.suspend_toggle', user.id, reason, { status: user.status });
          return json(res, 200, { ok: true, user: userView(user), auditId: entry.id });
        }
        if (seg[1] === 'users' && seg[2] && seg[3] === 'role') {
          const session = gate(req, res, { minRole: 'admin', stepUp: true, mutation: true, reason }); if (!session) return;
          if (fenceReal(res, 'users', seg[2])) return;
          const user = find('users', seg[2]); if (!user) return fail(res, 404, 'user_not_found');
          if (!ROLES.includes(body.role)) return fail(res, 422, 'unknown_role', { roles: ROLES });
          const before = user.role ?? null; user.role = body.role;
          const entry = audit(session, 'user.role_change', user.id, reason, { before, after: body.role });
          return json(res, 200, { ok: true, user: userView(user), auditId: entry.id });
        }
        if (seg[1] === 'users' && seg[2] && seg[3] === 'beta-cohort') {
          const session = gate(req, res, { minRole: 'admin', stepUp: true, mutation: true, reason }); if (!session) return;
          if (fenceReal(res, 'users', seg[2])) return;
          const user = find('users', seg[2]); if (!user) return fail(res, 404, 'user_not_found');
          if (!['founding', 'beta', 'none'].includes(body.cohort)) return fail(res, 422, 'unknown_cohort');
          const before = user.betaCohort ?? null;
          user.betaCohort = body.cohort === 'none' ? null : body.cohort;
          if (body.cohort === 'founding') user.foundingBadge = true;
          const entry = audit(session, 'user.beta_cohort', user.id, reason, { before, after: user.betaCohort });
          return json(res, 200, { ok: true, user: userView(user), auditId: entry.id });
        }
        if (seg[1] === 'users' && seg[2] && seg[3] === 'founding-badge') {
          const session = gate(req, res, { minRole: 'admin', stepUp: true, mutation: true, reason }); if (!session) return;
          if (fenceReal(res, 'users', seg[2])) return;
          const user = find('users', seg[2]); if (!user) return fail(res, 404, 'user_not_found');
          if (typeof body.granted !== 'boolean') return fail(res, 422, 'granted_must_be_boolean');
          user.foundingBadge = body.granted;
          const entry = audit(session, 'user.founding_badge', user.id, reason, { granted: body.granted });
          return json(res, 200, { ok: true, user: userView(user), auditId: entry.id });
        }
        if (seg[1] === 'users' && seg[2] && seg[3] === 'beta-consent') {
          const session = gate(req, res, { minRole: 'operator', mutation: true, reason }); if (!session) return;
          if (fenceReal(res, 'users', seg[2])) return;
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
          const entry = audit(session, 'user.beta_consent', user.id, reason, { version: record.version, recordId: record.id });
          return json(res, 201, { ok: true, record, auditId: entry.id });
        }
        if (seg[1] === 'entitlements' && seg[2] === 'grant' && !seg[3]) {
          const session = gate(req, res, { minRole: 'admin', stepUp: true, mutation: true, reason }); if (!session) return;
          if (fenceReal(res, 'users', String(body.userId ?? ''))) return;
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
          state.entitlements.push(entitlement);
          const entry = audit(session, 'entitlement.grant', entitlement.id, reason, { userId: user.id, tier: body.tier, days: body.days });
          return json(res, 201, { ok: true, entitlement, auditId: entry.id });
        }
        if (seg[1] === 'entitlements' && seg[2] && seg[3] === 'extend') {
          const session = gate(req, res, { minRole: 'admin', stepUp: true, mutation: true, reason }); if (!session) return;
          if (fenceReal(res, 'entitlements', seg[2])) return;
          const ent = find('entitlements', seg[2]); if (!ent) return fail(res, 404, 'entitlement_not_found');
          if (ent.status === 'revoked') return fail(res, 409, 'entitlement_revoked');
          if (!Number.isInteger(body.days) || body.days < 1 || body.days > 366) return fail(res, 422, 'days_1_to_366');
          const base = Math.max(now().getTime(), new Date(ent.expiresAt ?? now()).getTime() || now().getTime());
          ent.expiresAt = new Date(base + body.days * 24 * 3600e3).toISOString();
          ent.status = 'active';
          const entry = audit(session, 'entitlement.extend', ent.id, reason, { days: body.days, expiresAt: ent.expiresAt });
          return json(res, 200, { ok: true, entitlement: ent, auditId: entry.id });
        }
        if (seg[1] === 'entitlements' && seg[2] && seg[3] === 'revoke') {
          const session = gate(req, res, { minRole: 'admin', stepUp: true, mutation: true, reason }); if (!session) return;
          if (fenceReal(res, 'entitlements', seg[2])) return;
          const ent = find('entitlements', seg[2]); if (!ent) return fail(res, 404, 'entitlement_not_found');
          ent.status = 'revoked';
          const entry = audit(session, 'entitlement.revoke', ent.id, reason, {});
          return json(res, 200, { ok: true, entitlement: ent, auditId: entry.id });
        }
        if (seg[1] === 'payments' && seg[2] && seg[3] === 'reconcile') {
          const session = gate(req, res, { minRole: 'admin', stepUp: true, mutation: true, reason }); if (!session) return;
          if (fenceReal(res, 'payments', seg[2])) return;
          const pay = find('payments', seg[2]); if (!pay) return fail(res, 404, 'payment_not_found');
          pay.reconciled = true; pay.reconciledAt = now().toISOString();
          const entry = audit(session, 'payment.reconcile', pay.id, reason, {});
          return json(res, 200, { ok: true, payment: pay, auditId: entry.id });
        }
        if (seg[1] === 'payments' && seg[2] && seg[3] === 'refund') {
          const session = gate(req, res, { minRole: 'admin', stepUp: true, mutation: true, reason }); if (!session) return;
          if (fenceReal(res, 'payments', seg[2])) return;
          const pay = find('payments', seg[2]); if (!pay) return fail(res, 404, 'payment_not_found');
          if (pay.status !== 'paid') return fail(res, 409, 'payment_not_creditable', { status: pay.status });
          // No refunds, credit only, except where law requires a
          // refund. This records service credit; no money moves here.
          pay.status = 'credit_recorded_local';
          pay.creditRecordedAt = now().toISOString();
          const entry = audit(session, 'payment.credit_recorded', pay.id, reason, { moneyMoved: false });
          return json(res, 200, { ok: true, payment: pay, moneyMoved: false, note: 'Credit recorded locally. No refunds, credit only. No money moved.', auditId: entry.id });
        }
        if (seg[1] === 'board-runs' && seg[2] === 'incidents' && seg[3] && seg[4] === 'acknowledge') {
          const session = gate(req, res, { minRole: 'operator', mutation: true, reason }); if (!session) return;
          const inc = find('incidents', seg[3]); if (!inc) return fail(res, 404, 'incident_not_found');
          inc.status = 'acknowledged'; inc.acknowledgedBy = session.account.id;
          const entry = audit(session, 'incident.acknowledge', inc.id, reason, {});
          return json(res, 200, { ok: true, incident: inc, auditId: entry.id });
        }
        const moderation = [
          ['challenge', 'moderation', 'challengeQueue', 'challenge.moderation'],
          ['code-hub', 'moderation', 'codeHubQueue', 'code_hub.moderation'],
        ];
        for (const [area, verb, listName, action] of moderation) {
          if (seg[1] === area && seg[2] === verb && seg[3]) {
            const session = gate(req, res, { minRole: 'operator', mutation: true, reason }); if (!session) return;
            if (!['approve', 'reject'].includes(body.decision)) return fail(res, 422, 'decision_must_be_approve_or_reject');
            if (!find(listName, seg[3]) && supportStorePath) {
              // Real entries (Code Hub B24, Challenge B39) live in
              // the shared store. One decision only: a second is
              // 409, and the first stays in history and audit.
              const isChallenge = area === 'challenge';
              let store;
              try { store = isChallenge ? readChallengeEntries() : readCodeHubEntries(); }
              catch { return fail(res, 503, isChallenge ? 'challenge_store_corrupt' : 'code_hub_store_corrupt'); }
              const entry = store.entries.find((e) => e.id === seg[3]);
              if (!entry) return fail(res, 404, 'item_not_found');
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
              writeSupportStore(store.data);
              const auditEntry = audit(session, action, entry.id, reason, { decision: body.decision });
              return json(res, 200, { ok: true, item: view(entry), auditId: auditEntry.id });
            }
            const item = find(listName, seg[3]); if (!item) return fail(res, 404, 'item_not_found');
            if (item.status !== 'pending') return fail(res, 409, 'already_decided', { status: item.status });
            item.status = body.decision === 'approve' ? 'approved' : 'rejected';
            item.decidedBy = session.account.id; item.decidedAt = now().toISOString();
            const entry = audit(session, action, item.id, reason, { decision: body.decision });
            return json(res, 200, { ok: true, item, auditId: entry.id });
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
          prize.status = 'fulfilled'; prize.fulfilledBy = session.account.id; prize.fulfilledAt = now().toISOString();
          const entry = audit(session, 'challenge.prize_fulfil', prize.id, reason, {});
          return json(res, 200, { ok: true, prize, auditId: entry.id });
        }
        if (seg[1] === 'support' && seg[2] === 'report-problem' && !seg[3]) {
          const session = gate(req, res, { minRole: 'operator', mutation: true, reason }); if (!session) return;
          if (!SUPPORT_TAGS.includes(body.tag)) return fail(res, 422, 'unknown_tag', { tags: SUPPORT_TAGS });
          if (!String(body.summary ?? '').trim()) return fail(res, 422, 'summary_required');
          const item = {
            id: `support-${++state.seq}`, title: String(body.summary).trim().slice(0, 200),
            tag: body.tag, status: 'pending', draft: null,
            createdAt: now().toISOString(), seededLocal: true,
          };
          state.supportQueue.push(item);
          const entry = audit(session, 'support.report_problem', item.id, reason, { tag: body.tag });
          return json(res, 201, { ok: true, item, auditId: entry.id });
        }
        // Support drafts: operators prepare, only the owner role (admin,
        // stepped up) approves or rejects. Send delivers into the real
        // user thread when joined; placeholder items stay
        // queued-not-sent. There is no auto-send path.
        if (seg[1] === 'support' && seg[2] && seg[3] === 'draft-prepare') {
          const session = gate(req, res, { minRole: 'operator', mutation: true, reason }); if (!session) return;
          const resolved = resolveSupportItem(res, seg[2]); if (!resolved) return;
          const { item } = resolved;
          if (!['pending', 'draft_rejected'].includes(item.status)) return fail(res, 409, 'already_decided', { status: item.status });
          if (typeof body.editedDraft === 'string' && body.editedDraft.trim()) item.draft = body.editedDraft.trim().slice(0, 2000);
          if (!item.draft) return fail(res, 422, 'draft_required');
          item.status = 'draft_prepared';
          item.preparedBy = session.account.id; item.preparedAt = now().toISOString();
          resolved.persist();
          const entry = audit(session, 'support.draft_prepared', item.id, reason, { sent: false });
          return json(res, 200, { ok: true, item, sent: false, auditId: entry.id });
        }
        if (seg[1] === 'support' && seg[2] && (seg[3] === 'draft-approve' || seg[3] === 'draft-reject')) {
          const session = gate(req, res, { minRole: 'admin', stepUp: true, mutation: true, reason }); if (!session) return;
          const resolved = resolveSupportItem(res, seg[2]); if (!resolved) return;
          const { item } = resolved;
          if (!['pending', 'draft_prepared'].includes(item.status)) return fail(res, 409, 'already_decided', { status: item.status });
          if (typeof body.editedDraft === 'string' && body.editedDraft.trim()) item.draft = body.editedDraft.trim().slice(0, 2000);
          // Approving nothing is not a decision: an empty or blank draft
          // cannot be approved (rejecting one stays allowed).
          if (seg[3] === 'draft-approve' && !String(item.draft || '').trim()) {
            return fail(res, 422, 'draft_required');
          }
          item.status = seg[3] === 'draft-approve' ? 'draft_approved' : 'draft_rejected';
          item.decidedBy = session.account.id; item.decidedAt = now().toISOString();
          item.approvedByRole = seg[3] === 'draft-approve' ? session.account.role : null;
          resolved.persist();
          const entry = audit(session, 'support.draft_decision', item.id, reason, { decision: item.status, sent: false });
          return json(res, 200, { ok: true, item, sent: false, note: resolved.thread ? 'Owner decision recorded. Send delivers the reply into the user thread.' : 'Owner decision recorded locally. Sending plugs in with the support channel at deploy.', auditId: entry.id });
        }
        if (seg[1] === 'support' && seg[2] && seg[3] === 'send') {
          const session = gate(req, res, { minRole: 'admin', stepUp: true, mutation: true, reason }); if (!session) return;
          const resolved = resolveSupportItem(res, seg[2]); if (!resolved) return;
          const { item, thread } = resolved;
          if (item.status !== 'draft_approved' || item.approvedByRole !== 'admin') {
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
            item.status = 'answered'; item.draft = null; item.approvedByRole = null;
            item.messages = thread.messages;
            resolved.persist();
            const entry = audit(session, 'support.reply_sent', item.id, reason,
              { sent: true, delivered: 'in_app_thread', reference: thread.reference });
            return json(res, 200, { ok: true, item, sent: true, delivered: 'in_app_thread',
              note: `Reply delivered into the user thread ${thread.reference}. Email stays gated on the domain.`, auditId: entry.id });
          }
          item.status = 'queued_not_sent';
          item.queuedAt = now().toISOString();
          const entry = audit(session, 'support.queued_not_sent', item.id, reason, { sent: false });
          return json(res, 200, { ok: true, item, sent: false, note: 'Queued, not sent. This placeholder item has no user thread. Real inboxes are gated on the domain.', auditId: entry.id });
        }
        if (seg[1] === 'abuse-rules' && seg[2] && seg[3] === 'apply') {
          const rule = state.abuseRules.find((r) => r.id === seg[2]);
          const suspend = rule?.action === 'suspend';
          const session = gate(req, res, { minRole: suspend ? 'admin' : 'operator', stepUp: suspend, mutation: true, reason }); if (!session) return;
          if (!rule) return fail(res, 404, 'unknown_rule');
          if (fenceReal(res, 'users', String(body.userId ?? ''))) return;
          const user = find('users', String(body.userId ?? '')); if (!user) return fail(res, 404, 'user_not_found');
          if (!Number.isFinite(body.observed) || body.observed < rule.threshold) {
            return fail(res, 422, 'threshold_not_met', { threshold: rule.threshold, unit: rule.unit });
          }
          user.abuseFlags = [...(user.abuseFlags ?? []), { rule: rule.id, action: rule.action, observed: body.observed, at: now().toISOString() }];
          if (rule.action === 'suspend') user.status = 'suspended';
          if (rule.action === 'throttle') user.throttled = true;
          if (rule.action === 'warn') user.warnings = (user.warnings ?? 0) + 1;
          const entry = audit(session, 'abuse.action', user.id, reason, { rule: rule.id, action: rule.action, observed: body.observed, threshold: rule.threshold });
          return json(res, 200, { ok: true, rule, user: userView(user), auditId: entry.id });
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
          const entry = audit(session, 'harm.controls_update', 'harm-controls', reason, { before, after: { ...state.harmControls } });
          return json(res, 200, { ok: true, controls: state.harmControls, auditId: entry.id });
        }
        if (seg[1] === 'harm' && seg[2] === 'self-exclusions' && !seg[3]) {
          const session = gate(req, res, { minRole: 'operator', mutation: true, reason }); if (!session) return;
          if (fenceReal(res, 'users', String(body.userId ?? ''))) return;
          const user = find('users', String(body.userId ?? '')); if (!user) return fail(res, 404, 'user_not_found');
          const endsAt = new Date(body.endsAt ?? '');
          if (Number.isNaN(endsAt.getTime()) || endsAt.getTime() <= now().getTime()) return fail(res, 422, 'ends_at_must_be_future');
          const exclusion = {
            id: `excl-${++state.seq}`, userId: user.id, status: 'active',
            startedAt: now().toISOString(), endsAt: endsAt.toISOString(), seededLocal: true,
          };
          state.selfExclusions.push(exclusion);
          const entry = audit(session, 'harm.self_exclusion_start', exclusion.id, reason, { userId: user.id, endsAt: exclusion.endsAt });
          return json(res, 201, { ok: true, exclusion, auditId: entry.id });
        }
        if (seg[1] === 'harm' && seg[2] === 'self-exclusions' && seg[3] && seg[4] === 'reverse') {
          const session = gate(req, res, { minRole: 'admin', stepUp: true, mutation: true, reason }); if (!session) return;
          const exclusion = find('selfExclusions', seg[3]); if (!exclusion) return fail(res, 404, 'exclusion_not_found');
          if (exclusion.status !== 'active') return fail(res, 409, 'already_decided', { status: exclusion.status });
          // Q14 hard rule: nobody reverses a self-exclusion early. Not
          // support, not admin. The denial itself is audited.
          if (new Date(exclusion.endsAt).getTime() > now().getTime()) {
            audit(session, 'harm.reverse_denied', exclusion.id, reason, { endsAt: exclusion.endsAt, why: 'cannot_reverse_early' });
            return fail(res, 409, 'cannot_reverse_early', { endsAt: exclusion.endsAt });
          }
          exclusion.status = 'reversed';
          exclusion.reversedAt = now().toISOString();
          const entry = audit(session, 'harm.self_exclusion_reverse', exclusion.id, reason, { userId: exclusion.userId });
          return json(res, 200, { ok: true, exclusion, auditId: entry.id });
        }
        if (seg[1] === 'costs' && seg[2] === 'feed' && !seg[3]) {
          const session = gate(req, res, { minRole: 'admin', stepUp: true, mutation: true, reason }); if (!session) return;
          if (!Array.isArray(body.lines)) return fail(res, 422, 'lines_must_be_array');
          // One feed, and it is the stored one. Without the shared
          // store there is nowhere durable to put it, so refuse
          // instead of keeping a memory copy that dies on restart.
          if (!supportStorePath) {
            return fail(res, 409, 'cost_feed_not_joined', {
              hint: 'Not joined: GOAT_LOCAL_DB is not set for admin, so the cost feed cannot persist. Nothing was stored.',
            });
          }
          let data;
          try { data = readLocalStore(['costFeed', 'entitlements']); }
          catch { return fail(res, 503, 'costs_store_corrupt'); }
          data.costFeed = structuredClone(body.lines);
          data.costFeedUpdatedAt = now().toISOString();
          writeSupportStore(data);
          const report = costsProjection(data);
          const entry = audit(session, 'costs.feed_ingest', 'cost-feed', reason, {
            lines: body.lines.length, invalid: report.invalidFeedLines.length,
            alerts: report.alerts.map((a) => `${a.vendor}:${a.kind}`),
          });
          return json(res, 200, { ok: true, ...report, auditId: entry.id });
        }
        if (seg[1] === 'announcements' && !seg[2]) {
          const session = gate(req, res, { minRole: 'admin', stepUp: true, mutation: true, reason }); if (!session) return;
          if (!String(body.title ?? '').trim() || !String(body.text ?? '').trim()) return fail(res, 422, 'title_and_text_required');
          const announcement = {
            id: `ann-${++state.seq}`, title: String(body.title).trim().slice(0, 200),
            text: String(body.text).trim().slice(0, 2000),
            readOnly: true, repliesEnabled: false,
            publishedAt: now().toISOString(), publishedBy: session.account.id, seededLocal: true,
          };
          state.announcements.push(announcement);
          const entry = audit(session, 'announcement.publish', announcement.id, reason, { readOnly: true });
          return json(res, 201, { ok: true, announcement, auditId: entry.id });
        }
      }

      return fail(res, 404, 'not_found');
    } catch (e) {
      return fail(res, 500, 'internal_error', { detail: String(e && e.message || e) });
    }
  });
  server.adminState = state;
  server.auditStore = auditLog;
  return server;
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const port = Number(process.env.PORT || 8789);
  createApp().listen(port, '127.0.0.1', () => {
    console.log(`GOAT AI admin UI (local placeholder) at http://127.0.0.1:${port}`);
    console.log('Local placeholder accounts: viewer, operator, admin. Password hash comes from ADMIN_UI_LOCAL_PASSWORD_HASH or the state-dir hash file; with neither, the first-run setup panel is served.');
  });
}
