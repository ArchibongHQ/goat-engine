// Live-proof admin guard. Sits in front of app/admin-ui on a separate,
// loopback-only origin and enforces what upstream alone does not:
// step-up and a written reason on EVERY mutation, operator ones included.
// Reads and role checks stay upstream. Audit entries stay upstream too:
// one audit log, no overlay copy to drift.
// Admin is never public. This server binds 127.0.0.1 only. At deploy the
// same guard runs on the private admin origin behind the real auth
// provider roles, real MFA step-up and the private network. No real keys.
import { createServer } from 'node:http';
import { createHash } from 'node:crypto';
import { fileURLToPath } from 'node:url';
import { createApp } from '../admin-ui/server.mjs';
import {
  RANK, SCREENS, MUTATIONS, STEP_UP_WINDOW_MS, emptyState,
  reconciliationQueue, enrichFlag, enrichVendor, ABUSE_RULES,
  validateAbuseRule, filterAudit,
} from './policy.mjs';

const AUTH_EXEMPT = new Set(['/api/auth/login', '/api/auth/step-up', '/api/auth/logout']);
const tokenKey = (token) => createHash('sha256').update(String(token || '')).digest('hex');

export async function startLiveproofAdmin({ seed = {}, now = () => new Date(), port = 0, flagMeta = {}, env = process.env } = {}) {
  const upstream = createApp({ seed, now, env });
  await new Promise((r) => upstream.listen(0, '127.0.0.1', r));
  const upstreamBase = `http://127.0.0.1:${upstream.address().port}`;
  const steppedUpAt = new Map(); // token hash -> epoch ms, never the raw token

  const json = (res, code, body) => {
    res.writeHead(code, {
      'content-type': 'application/json', 'cache-control': 'no-store',
      'x-content-type-options': 'nosniff', 'x-frame-options': 'DENY',
      'referrer-policy': 'no-referrer',
    });
    res.end(JSON.stringify(body));
  };
  const fail = (res, code, error, extra = {}) => json(res, code, { ok: false, error, ...extra });
  const readBody = (req) => new Promise((resolve) => {
    let data = '';
    req.on('data', (c) => { data += c; if (data.length > 65536) req.destroy(); });
    req.on('end', () => resolve(data));
    req.on('error', () => resolve(''));
  });
  // Strict Bearer scheme: a bare token or another scheme is not auth.
  // Upstream alone strips an optional Bearer prefix, so the guard is the
  // boundary that refuses malformed Authorization headers before forwarding.
  const bearer = (req) => {
    const match = /^Bearer[ \t]+([^\s]+)$/i.exec(req.headers.authorization || '');
    return match ? match[1] : null;
  };
  // Decode each segment once, then re-encode it. The guard and upstream
  // then route on the same canonical path, so /%61pi/... cannot slip past
  // the /api/ mutation gate while upstream decodes it back to api. An
  // encoded slash stays inside its segment (%2F), never a new separator.
  const normalizePath = (pathname) => {
    try {
      const segments = pathname.split('/').filter(Boolean).map(decodeURIComponent);
      return `/${segments.map(encodeURIComponent).join('/')}`;
    } catch {
      return null;
    }
  };

  async function forward(req, path, rawBody) {
    const res = await fetch(upstreamBase + path, {
      method: req.method,
      headers: {
        'content-type': 'application/json',
        ...(req.headers.authorization ? { authorization: req.headers.authorization } : {}),
      },
      body: req.method === 'GET' || req.method === 'HEAD' ? undefined : rawBody || '{}',
    });
    return { status: res.status, type: res.headers.get('content-type') || 'application/json', text: await res.text() };
  }
  const sendForwarded = (res, f) => {
    res.writeHead(f.status, {
      'content-type': f.type, 'cache-control': 'no-store',
      'x-content-type-options': 'nosniff', 'x-frame-options': 'DENY',
      'referrer-policy': 'no-referrer',
    });
    res.end(f.text);
  };

  // Role for liveproof endpoints comes from the upstream session, so there
  // is one session store and one role source.
  async function sessionRole(req) {
    if (!bearer(req)) return null;
    const f = await forward({ method: 'GET', headers: req.headers }, '/api/auth/me', '');
    if (f.status !== 200) return null;
    return JSON.parse(f.text).account;
  }

  const server = createServer(async (req, res) => {
    const url = new URL(req.url, 'http://admin.internal');
    const path = normalizePath(url.pathname);
    try {
      if (path === null) return fail(res, 400, 'invalid_path');
      if (req.headers.authorization && !bearer(req)) return fail(res, 401, 'auth_required');
      if (path === '/health' && req.method === 'GET') {
        return json(res, 200, {
          ok: true, app: 'liveproof-admin', mode: 'local live proof, placeholder auth',
          public: false, bind: '127.0.0.1 only', separateOrigin: true,
          note: 'Admin never serves on the public origin. Deploy gate: real auth roles, real MFA, private network.',
        });
      }

      if (path.startsWith('/liveproof/') && req.method === 'GET') {
        const account = await sessionRole(req);
        if (!account) return fail(res, 401, 'auth_required');
        const need = path === '/liveproof/audit' ? 'admin'
          : path === '/liveproof/reconciliation' ? 'operator' : 'viewer';
        if (RANK[account.role] < RANK[need]) return fail(res, 403, 'forbidden', { need, have: account.role });

        if (path === '/liveproof/policy') {
          return json(res, 200, { ok: true, screens: SCREENS, mutations: MUTATIONS });
        }
        if (path === '/liveproof/reconciliation') {
          const f = await forward(req, '/api/payments', '');
          const body = JSON.parse(f.text);
          // Joined: real rows plus labelled seeded rehearsal rows.
          // Not joined: payments already is the seeded list.
          const payments = body.joined
            ? [...(body.payments || []), ...(body.seededPayments || [])]
            : (body.payments || []);
          return json(res, 200, { ok: true, ...reconciliationQueue(payments, { now: now() }) });
        }
        if (path === '/liveproof/vendors') {
          const f = await forward(req, '/api/vendors', '');
          const vendors = (JSON.parse(f.text).vendors || []).map(enrichVendor);
          return json(res, 200, { ok: true, vendors, ...emptyState('Vendor status', vendors) });
        }
        if (path === '/liveproof/flags') {
          const f = await forward(req, '/api/feature-flags', '');
          const flags = (JSON.parse(f.text).flags || [])
            .map((flag) => enrichFlag(flag, flagMeta[flag.name] || {}, now()));
          return json(res, 200, { ok: true, flags, alerts: flags.flatMap((x) => x.alerts.map((a) => ({ flag: x.name, alert: a }))) });
        }
        if (path === '/liveproof/abuse-rules') {
          const rules = ABUSE_RULES.map(validateAbuseRule);
          return json(res, 200, {
            ok: true, rules, ready: rules.every((r) => r.ready),
            note: 'Thresholds and owners wait on Q61 approval. Null and unassigned are honest, not defaults.',
          });
        }
        if (path === '/liveproof/audit') {
          const f = await forward(req, '/api/audit', '');
          const entries = JSON.parse(f.text).entries || [];
          const filtered = filterAudit(entries, {
            actor: url.searchParams.get('actor') || undefined,
            ref: url.searchParams.get('ref') || undefined,
            action: url.searchParams.get('action') || undefined,
          });
          return json(res, 200, { ok: true, total: entries.length, entries: filtered, ...emptyState('Audit log', filtered) });
        }
        return fail(res, 404, 'not_found');
      }

      const rawBody = req.method === 'GET' ? '' : await readBody(req);
      const isMutation = req.method === 'POST' && path.startsWith('/api/') && !AUTH_EXEMPT.has(path);
      if (isMutation) {
        const token = bearer(req);
        if (!token) return fail(res, 401, 'auth_required', { hint: 'Sign in first. Admin is never public.' });
        const at = steppedUpAt.get(tokenKey(token));
        const age = at == null ? null : now().getTime() - at;
        // A future step-up time (clock moved backwards) is not fresh.
        if (age === null || age < 0 || age > STEP_UP_WINDOW_MS) {
          return fail(res, 403, 'step_up_required', { hint: 'Every mutation needs step-up within 5 minutes, then retry. Real MFA plugs in at deploy.' });
        }
        let body = null;
        try { body = JSON.parse(rawBody || '{}'); } catch { return fail(res, 400, 'invalid_json'); }
        if (!body || typeof body !== 'object' || Array.isArray(body)) {
          return fail(res, 400, 'invalid_body');
        }
        // A reason is written text: no coercion of objects, arrays, numbers
        // or booleans, and zero-width format characters alone are blank.
        const reason = typeof body.reason === 'string'
          ? body.reason.replace(/\p{Cf}/gu, '').trim() : '';
        if (!reason) {
          return fail(res, 422, 'reason_required', { hint: 'Every mutation needs a written reason. It is stored in the audit log.' });
        }
      }

      const f = await forward(req, path + url.search, rawBody);
      if (path === '/api/auth/step-up' && f.status === 200 && bearer(req)) {
        steppedUpAt.set(tokenKey(bearer(req)), now().getTime());
      }
      if (path === '/api/auth/logout' && bearer(req)) steppedUpAt.delete(tokenKey(bearer(req)));
      return sendForwarded(res, f);
    } catch (e) {
      return fail(res, 500, 'internal_error', { detail: String((e && e.message) || e) });
    }
  });

  await new Promise((r) => server.listen(port, '127.0.0.1', r));
  return {
    server, upstream, upstreamState: upstream.adminState,
    base: `http://127.0.0.1:${server.address().port}`,
    close: () => { server.close(); upstream.close(); },
  };
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const port = Number(process.env.PORT || 8790);
  const app = await startLiveproofAdmin({ port });
  console.log(`GOAT AI live-proof admin guard at ${app.base} (loopback only, never public)`);
  console.log('Local placeholder accounts: viewer, operator, admin. Password comes from ADMIN_UI_LOCAL_PASSWORD.');
}
