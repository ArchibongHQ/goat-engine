// GOAT AI local backend. Localhost only, no hosting, no money, no subscriber data.
// Run: node server.mjs  (PORT env, default 8787)
import { createServer } from 'node:http';
import { createReadStream, existsSync, statSync } from 'node:fs';
import { createGzip } from 'node:zlib';
import { pipeline } from 'node:stream/promises';
import { join, basename } from 'node:path';
import { decideReportAccess } from './reports/index.js';
import { VIEW_ONLY_HEADERS, VIEW_ONLY_GUARD } from './reports/view-only.js';
import { TIERS, getTierPolicy, enforceDelay, normalizeTier } from './chat-tiers/index.js';
import { CATEGORIES } from './challenge/index.js';
import { STREAK_LADDER, REDEEM_CATALOGUE } from './loyalty/src/loyalty.js';
import { resolveBuildIdentity } from '../build-identity.mjs';
import { allowlistLog, requestTraceId, referenceId } from '../qqueue/infra-obs/src/observability.mjs';

const json = (res, code, body) => {
  res.writeHead(code, { 'content-type': 'application/json' });
  res.end(JSON.stringify(body, null, 2));
};

// Q79: one allowlisted record per request. The route is a matched
// label, never the raw path or query, so codes and secrets in a URL
// or header cannot reach the log.
const ROUTE_LABELS = new Set([
  '/', '/health', '/api/tiers', '/api/chat-delay',
  '/api/challenge/categories', '/api/reports/today',
  '/api/reports/today/report', '/api/reports/today/all-fixtures',
  '/api/loyalty',
]);
const defaultLog = (record) => console.log(JSON.stringify(record));

export function createApp({ env = process.env, buildIdentityRoot = undefined, log = defaultLog } = {}) {
  // Data routes have no sign-in yet, so a production start would expose
  // them unauthenticated. Fail closed until real auth is wired; local
  // development is unchanged.
  if (env.NODE_ENV === 'production') throw new Error('backend: auth is not wired, refusing to start in production');
  // Identity comes from the running artefact, never the caller.
  // buildIdentityRoot is a test seam only. A seam root reports a
  // seam-named source and can never bind, even if a caller sets it.
  const buildIdentity = resolveBuildIdentity({ env, ...(buildIdentityRoot ? { rootDir: buildIdentityRoot, seam: true } : {}) });
  const buildId = buildIdentity.buildId;
  return createServer((req, res) => {
  const startedAtMs = Date.now();
  const url = new URL(req.url, 'http://localhost');
  // Q78: one trace ID per request. A valid traceparent is accepted,
  // anything else mints fresh, so a planted header value can never
  // become the reference. The reference equals the trace ID, fits
  // the Q92 reference slot, and joins the error response to the log.
  const traceId = requestTraceId(req.headers.traceparent);
  const reference = referenceId({ traceId });
  res.setHeader('x-reference-id', reference);
  const reply = (code, body) => json(res, code,
    code >= 400 ? { ...body, referenceId: reference } : body);
  res.on('finish', () => {
    try {
      log(allowlistLog({
        ts: new Date().toISOString(),
        level: res.statusCode >= 500 ? 'error' : 'info',
        service: 'backend',
        traceId,
        route: ROUTE_LABELS.has(url.pathname) ? url.pathname : 'unmatched',
        status: res.statusCode,
        latencyMs: Date.now() - startedAtMs,
      }));
    } catch { /* logging must never break a request */ }
  });
  if (url.pathname === '/health') return reply(200, { ok: true, mode: 'local-only', money: false, subscriberData: false, app: 'backend', buildId, buildSource: buildIdentity.source });
  if (url.pathname === '/api/tiers') return reply(200, { tiers: Object.keys(TIERS).map((t) => getTierPolicy(t)) });
  if (url.pathname === '/api/chat-delay') {
    const tier = url.searchParams.get('tier') || 'jjc';
    const now = Date.now();
    // An unknown tier name is caller error, never a process crash.
    // Validate the name first: the tier table refuses an unknown name
    // with a RangeError and a blank name with a TypeError, and both
    // must answer the same named 400 while the server stays up.
    let tierId;
    try {
      tierId = normalizeTier(tier);
    } catch {
      return reply(400, { error: 'unknown_tier' });
    }
    return reply(200, enforceDelay({ tier: tierId, action: 'chat', enqueuedAtMs: now, nowMs: now }));
  }
  if (url.pathname === '/api/challenge/categories') return reply(200, { categories: CATEGORIES });

  const reportMatch = url.pathname.match(/^\/api\/reports\/today\/(report|all-fixtures)$/);
  if (url.pathname === '/api/reports/today' || reportMatch) {
    // Local proof only: production refuses to start until real auth
    // is wired above. Test users come from GOAT_TEST_USERS JSON:
    // {"user-id": {"tier": "jjc", "active": true}}.
    let users = {};
    try { users = JSON.parse(env.GOAT_TEST_USERS || '{}'); } catch { users = {}; }
    const userId = req.headers['x-goat-user-id'] || null;
    const user = userId ? users[userId] : null;
    const runDir = env.GOAT_REPORT_RUN_DIR || '';
    // Publish time is the report file time on disk. No public
    // publishing step exists (reversed 18 Dec 2026).
    const date = env.GOAT_REPORT_DATE || basename(runDir);
    let publishedAtMs = null;
    try { publishedAtMs = statSync(join(runDir, 'report.html')).mtimeMs; }
    catch { /* unpublished: metadata only */ }
    const kind = reportMatch ? reportMatch[1] : 'report';
    const decision = decideReportAccess({
      userId, tier: user?.tier, subscriptionActive: Boolean(user?.active),
      kind, early: url.searchParams.get('early') === '1',
      publishedAtMs, nowMs: Date.now(),
    });
    if (!reportMatch) {
      return reply(decision.allowed ? 200 : decision.status, {
        date, decision,
        preview: decision.preview ? 'Free preview only. Full report is paid.' : undefined,
      });
    }
    if (url.searchParams.has('download')) {
      return reply(403, { error: 'download_not_allowed', note: 'Reports are view only inside the dashboard.' });
    }
    if (!decision.allowed) return reply(decision.status, { error: decision.reason, decision });
    const file = kind === 'report' ? join(runDir, 'report.html')
      : join(runDir, `all_fixtures_${date}.html`);
    if (!runDir || !existsSync(file)) return reply(404, { error: 'report_not_published' });
    // Stream, never load whole: the all-fixtures file reached
    // 354 MB on 23 Dec 2026. Gzip transfer was about 14 MB.
    // View only and entitlement checks above stay unchanged.
    const wantsGzip = /\bgzip\b/.test(req.headers['accept-encoding'] || '');
    const headers = { ...VIEW_ONLY_HEADERS, vary: 'accept-encoding' };
    if (wantsGzip) headers['content-encoding'] = 'gzip';
    else headers['content-length'] = statSync(file).size + Buffer.byteLength(VIEW_ONLY_GUARD);
    res.writeHead(200, headers);
    async function* guarded() {
      for await (const chunk of createReadStream(file)) yield chunk;
      yield VIEW_ONLY_GUARD;
    }
    const source = guarded();
    const done = wantsGzip ? pipeline(source, createGzip(), res) : pipeline(source, res);
    done.catch(() => res.destroy());
    return undefined;
  }
  if (url.pathname === '/api/loyalty') return reply(200, { streakLadder: STREAK_LADDER, redeem: REDEEM_CATALOGUE });
  if (url.pathname === '/') {
    res.writeHead(200, { 'content-type': 'text/html' });
    return res.end(`<!doctype html><title>GOAT AI local backend</title>
<body style="font-family:system-ui;background:#060a07;color:#e8f5e9;padding:2rem">
<h1>GOAT AI local backend</h1>
<p>Localhost only. No hosting, no money, no subscriber data.</p>
<ul>
<li>Chat tiers: Free Trial no chat, JJC 60s, Obong Owo 10s, Odogwu instant</li>
<li>Challenge: submissions, pooling, settlement, leaderboards</li>
<li>Code Hub: compulsory bookmaker, recency, today-only expiry, moderation</li>
<li>Loyalty: hash-chained ledger, streak ladder, repair</li>
<li>Platform: auth/billing/quota/conversion stubs, webhook-only entitlement</li>
</ul>
<p>API: /health /api/tiers /api/chat-delay?tier=jjc /api/challenge/categories /api/loyalty</p>
</body>`);
  }
  return reply(404, { error: 'not_found' });
  });
}

export const server = createApp();

if (import.meta.url === `file://${process.argv[1]}`) {
  const port = Number(process.env.PORT || 8787);
  server.listen(port, '127.0.0.1', () => console.log(`GOAT AI local backend http://127.0.0.1:${port}`));
}
