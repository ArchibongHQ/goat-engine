// GOAT AI admin UI, local beta only. Standalone, no dependencies.
// Placeholder login, in-memory state seeded empty, no vendor keys, no money,
// no subscriber data. Privileged actions need a reason, a step-up check and
// an audit entry (Q54 shape). Real auth, database and vendors plug in at
// deploy time. Run: node server.mjs (PORT, default 8789)
import { createServer } from 'node:http';
import { readFileSync } from 'node:fs';
import { randomBytes, timingSafeEqual } from 'node:crypto';
import { fileURLToPath } from 'node:url';

const page = readFileSync(new URL('./index.html', import.meta.url), 'utf8');
export const ROLES = ['viewer', 'operator', 'admin'];
const RANK = { viewer: 1, operator: 2, admin: 3 };
const STEP_UP_WINDOW_MS = 5 * 60 * 1000;
const SESSION_TTL_MS = 8 * 60 * 60 * 1000;

// Local placeholder accounts. One per role so every gate can be exercised.
// The password is a labelled local placeholder, overridable by env, and must
// never be used outside a local machine. Deploy replaces this with the real
// auth provider plus role claims and a private network.
const LOCAL_PASSWORD = process.env.ADMIN_UI_LOCAL_PASSWORD || 'local-admin-placeholder';
const ACCOUNTS = Object.fromEntries(ROLES.map((role) => [role, { id: `local-${role}`, username: role, role }]));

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
  const list = (key) => (Array.isArray(seed[key]) ? structuredClone(seed[key]) : []);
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
    killSwitches: new Map(Object.entries(KILL_DEFAULTS)),
    featureFlags: new Map(FLAG_DEFAULTS.map((name) => [name, false])),
    audit: [],
    seq: 0,
  };
}

export function createApp({ now = () => new Date(), seed = {}, env = process.env } = {}) {
  const state = createState(seed);
  const sessions = new Map();
  const password = env.ADMIN_UI_LOCAL_PASSWORD || LOCAL_PASSWORD;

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
    const a = Buffer.from(String(given || ''));
    const b = Buffer.from(password);
    return a.length === b.length && timingSafeEqual(a, b);
  };
  const audit = (session, action, target, reason, detail = {}) => {
    const entry = {
      id: `audit-${++state.seq}`, at: now().toISOString(),
      actor: session.account.id, role: session.account.role,
      action, target, reason, detail,
    };
    state.audit.push(entry);
    return entry;
  };
  const fail = (res, code, error, extra = {}) => json(res, code, { ok: false, error, ...extra });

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
    if (mutation && !String(reason || '').trim()) {
      fail(res, 422, 'reason_required', { hint: 'Every privileged action needs a written reason. It is stored in the audit log.' });
      return null;
    }
    return session;
  }

  const find = (listName, id) => state[listName].find((x) => x.id === id);
  const counts = () => ({
    users: state.users.length,
    entitlements: state.entitlements.length,
    payments: state.payments.length,
    boardRuns: state.boardRuns.length,
    openIncidents: state.incidents.filter((x) => x.status === 'open').length,
    challengePending: state.challengeQueue.filter((x) => x.status === 'pending').length,
    prizesPending: state.prizes.filter((x) => x.status === 'pending').length,
    codeHubPending: state.codeHubQueue.filter((x) => x.status === 'pending').length,
    supportPending: state.supportQueue.filter((x) => x.status === 'pending').length,
    killSwitchesEngaged: [...state.killSwitches.values()].filter(Boolean).length,
    auditEntries: state.audit.length,
  });
  const emptyNote = 'Local placeholder state. Empty until real records exist. Nothing here is invented.';

  const server = createServer(async (req, res) => {
    const url = new URL(req.url, 'http://localhost');
    const path = url.pathname;
    try {
      if (path === '/' && req.method === 'GET') {
        res.writeHead(200, { 'content-type': 'text/html; charset=utf-8', 'cache-control': 'no-store', 'x-frame-options': 'DENY' });
        return res.end(page);
      }
      if (path === '/health') {
        return json(res, 200, { ok: true, app: 'admin-ui', mode: 'local-beta-placeholder', money: false, subscriberData: false, counts: counts() });
      }

      if (path === '/api/auth/login' && req.method === 'POST') {
        const body = await readBody(req); if (!body) return fail(res, 400, 'invalid_json');
        const account = ACCOUNTS[String(body.username || '').trim().toLowerCase()];
        if (!account || !sameSecret(body.password)) return fail(res, 401, 'invalid_credentials');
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

      if (path === '/api/overview' && req.method === 'GET') {
        const session = gate(req, res); if (!session) return;
        return json(res, 200, {
          ok: true, mode: 'local placeholder', note: emptyNote, counts: counts(),
          tiers: TIERS.map((t) => ({ ...t, users: state.users.filter((u) => u.tier === t.code).length })),
          killSwitches: [...state.killSwitches].map(([name, engaged]) => ({ name, engaged })),
          vendorsNotConfigured: VENDORS.length,
        });
      }
      if (path === '/api/users' && req.method === 'GET') {
        const session = gate(req, res); if (!session) return;
        return json(res, 200, { ok: true, note: emptyNote, tiers: TIERS, users: state.users });
      }
      if (path === '/api/entitlements' && req.method === 'GET') {
        const session = gate(req, res); if (!session) return;
        return json(res, 200, { ok: true, note: emptyNote, entitlements: state.entitlements });
      }
      if (path === '/api/payments' && req.method === 'GET') {
        const session = gate(req, res); if (!session) return;
        const byStatus = {};
        for (const p of state.payments) byStatus[p.status || 'unknown'] = (byStatus[p.status || 'unknown'] || 0) + 1;
        return json(res, 200, {
          ok: true, note: emptyNote, payments: state.payments,
          reconciliation: {
            total: state.payments.length, byStatus,
            mismatches: state.payments.filter((p) => p.reconciled === false).length,
            rule: 'Entitlement only by signed webhook. Reconciliation poller plugs in with the payment vendors at deploy.',
          },
        });
      }
      if (path === '/api/board-runs' && req.method === 'GET') {
        const session = gate(req, res); if (!session) return;
        return json(res, 200, { ok: true, note: emptyNote, runs: state.boardRuns, incidents: state.incidents });
      }
      if (path === '/api/challenge' && req.method === 'GET') {
        const session = gate(req, res); if (!session) return;
        return json(res, 200, { ok: true, note: emptyNote, queue: state.challengeQueue, prizes: state.prizes });
      }
      if (path === '/api/code-hub' && req.method === 'GET') {
        const session = gate(req, res); if (!session) return;
        return json(res, 200, { ok: true, note: emptyNote, queue: state.codeHubQueue });
      }
      if (path === '/api/support' && req.method === 'GET') {
        const session = gate(req, res); if (!session) return;
        return json(res, 200, {
          ok: true, note: emptyNote, queue: state.supportQueue,
          rule: 'Drafts are approved by a person before anything is sent. Nothing sends from this local UI.',
        });
      }
      if (path === '/api/costs' && req.method === 'GET') {
        const session = gate(req, res); if (!session) return;
        return json(res, 200, {
          ok: true, note: 'No billing feed is wired locally, so spend is unknown, never guessed.',
          rows: VENDORS.map((v) => ({ vendor: v.name, spent: null, cap: null, status: 'not_configured', warnAtPercent: 80, breachAtPercent: 100 })),
        });
      }
      if (path === '/api/kill-switches' && req.method === 'GET') {
        const session = gate(req, res, { minRole: 'operator' }); if (!session) return;
        return json(res, 200, { ok: true, switches: [...state.killSwitches].map(([name, engaged]) => ({ name, engaged })) });
      }
      if (path === '/api/audit' && req.method === 'GET') {
        const session = gate(req, res, { minRole: 'admin' }); if (!session) return;
        return json(res, 200, { ok: true, entries: [...state.audit].reverse() });
      }
      if (path === '/api/vendors' && req.method === 'GET') {
        const session = gate(req, res); if (!session) return;
        return json(res, 200, { ok: true, vendors: VENDORS });
      }
      if (path === '/api/feature-flags' && req.method === 'GET') {
        const session = gate(req, res); if (!session) return;
        return json(res, 200, { ok: true, note: 'Local flags only. Changing one here changes local state and writes an audit entry.', flags: [...state.featureFlags].map(([name, enabled]) => ({ name, enabled })) });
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
        audit(session, 'local_placeholder.create', item.id, body.reason.trim(), { kind: body.kind });
        return json(res, 201, { ok: true, item });
      }

      // Mutations. Pattern: /api/<area>/<id>/<verb> or /api/<area>/<name>
      const seg = path.split('/').filter(Boolean).map(decodeURIComponent);
      if (req.method === 'POST' && seg[0] === 'api') {
        const body = await readBody(req); if (!body) return fail(res, 400, 'invalid_json');
        const reason = String(body.reason || '').trim();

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
          const before = state.featureFlags.get(seg[2]);
          state.featureFlags.set(seg[2], body.enabled);
          const entry = audit(session, 'feature_flag.toggle', seg[2], reason, { before, after: body.enabled });
          return json(res, 200, { ok: true, flag: { name: seg[2], enabled: body.enabled }, auditId: entry.id });
        }
        if (seg[1] === 'users' && seg[2] && seg[3] === 'tier') {
          const session = gate(req, res, { minRole: 'admin', stepUp: true, mutation: true, reason }); if (!session) return;
          const user = find('users', seg[2]); if (!user) return fail(res, 404, 'user_not_found');
          if (!TIERS.some((t) => t.code === body.tier)) return fail(res, 422, 'unknown_tier');
          const before = user.tier; user.tier = body.tier;
          const entry = audit(session, 'user.tier_change', user.id, reason, { before, after: body.tier });
          return json(res, 200, { ok: true, user, auditId: entry.id });
        }
        if (seg[1] === 'users' && seg[2] && seg[3] === 'suspend') {
          const session = gate(req, res, { minRole: 'admin', stepUp: true, mutation: true, reason }); if (!session) return;
          const user = find('users', seg[2]); if (!user) return fail(res, 404, 'user_not_found');
          user.status = body.suspended ? 'suspended' : 'active';
          const entry = audit(session, 'user.suspend_toggle', user.id, reason, { status: user.status });
          return json(res, 200, { ok: true, user, auditId: entry.id });
        }
        if (seg[1] === 'entitlements' && seg[2] && seg[3] === 'revoke') {
          const session = gate(req, res, { minRole: 'admin', stepUp: true, mutation: true, reason }); if (!session) return;
          const ent = find('entitlements', seg[2]); if (!ent) return fail(res, 404, 'entitlement_not_found');
          ent.status = 'revoked';
          const entry = audit(session, 'entitlement.revoke', ent.id, reason, {});
          return json(res, 200, { ok: true, entitlement: ent, auditId: entry.id });
        }
        if (seg[1] === 'payments' && seg[2] && seg[3] === 'reconcile') {
          const session = gate(req, res, { minRole: 'admin', stepUp: true, mutation: true, reason }); if (!session) return;
          const pay = find('payments', seg[2]); if (!pay) return fail(res, 404, 'payment_not_found');
          pay.reconciled = true; pay.reconciledAt = now().toISOString();
          const entry = audit(session, 'payment.reconcile', pay.id, reason, {});
          return json(res, 200, { ok: true, payment: pay, auditId: entry.id });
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
          prize.status = 'fulfilled'; prize.fulfilledBy = session.account.id; prize.fulfilledAt = now().toISOString();
          const entry = audit(session, 'challenge.prize_fulfil', prize.id, reason, {});
          return json(res, 200, { ok: true, prize, auditId: entry.id });
        }
        if (seg[1] === 'support' && seg[2] && (seg[3] === 'draft-approve' || seg[3] === 'draft-reject')) {
          const session = gate(req, res, { minRole: 'operator', mutation: true, reason }); if (!session) return;
          const item = find('supportQueue', seg[2]); if (!item) return fail(res, 404, 'item_not_found');
          if (item.status !== 'pending') return fail(res, 409, 'already_decided', { status: item.status });
          if (typeof body.editedDraft === 'string' && body.editedDraft.trim()) item.draft = body.editedDraft.trim();
          item.status = seg[3] === 'draft-approve' ? 'draft_approved' : 'draft_rejected';
          item.decidedBy = session.account.id; item.decidedAt = now().toISOString();
          const entry = audit(session, 'support.draft_decision', item.id, reason, { decision: item.status, sent: false });
          return json(res, 200, { ok: true, item, sent: false, note: 'Approved locally only. Sending plugs in with the support channel at deploy.', auditId: entry.id });
        }
      }

      return fail(res, 404, 'not_found');
    } catch (e) {
      return fail(res, 500, 'internal_error', { detail: String(e && e.message || e) });
    }
  });
  server.adminState = state;
  return server;
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const port = Number(process.env.PORT || 8789);
  createApp().listen(port, '127.0.0.1', () => {
    console.log(`GOAT AI admin UI (local placeholder) at http://127.0.0.1:${port}`);
    console.log('Local placeholder accounts: viewer, operator, admin. Password: local-admin-placeholder (or ADMIN_UI_LOCAL_PASSWORD).');
  });
}
