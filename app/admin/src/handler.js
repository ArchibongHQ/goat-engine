// Admin skeleton (P1-25/26, PLAN Slice C): auth + role check on EVERY route.
// verify(token) is injected: mock locally, Clerk + Headscale live in Slice D.
// Zone 5 only — never public internet. No subscriber-data browsing.
import { timingSafeEqual } from 'node:crypto';
import { costDashboard } from './costs.js';
import { pairDashboardFromTelemetry, renderPairDashboardHtml }
  from '../../conversion/src/pair-dashboard.js';

const RANK = { viewer: 1, operator: 2, admin: 3 };
export const ROUTES = [
  { method: 'GET', path: '/admin', minRole: 'viewer' },
  { method: 'GET', path: '/admin/bundle', minRole: 'viewer' },
  { method: 'GET', path: '/admin/costs', minRole: 'viewer' },
  { method: 'GET', path: '/admin/conversion/pairs', minRole: 'operator' },
  { method: 'GET', path: '/admin/kill-switches', minRole: 'operator' },
  { method: 'POST', path: '/admin/kill-switches/:name', minRole: 'admin' },
  { method: 'GET', path: '/admin/audit', minRole: 'admin' },
];
const HEADERS = { 'content-type': 'application/json', 'x-content-type-options': 'nosniff',
  'x-frame-options': 'DENY', 'referrer-policy': 'no-referrer', 'cache-control': 'no-store' };

export function createAdminHandler({ verify, registry, audit, csrfToken,
  costs = [], bundleStatus = () => ({ state: 'unknown' }), pairTelemetry = null,
  maxAuthFailures = 10, alert = () => {} }) {
  if (typeof verify !== 'function' || !registry || !audit || !csrfToken)
    throw new Error('verify, registry, audit, csrfToken required');
  const failures = new Map(); // ip -> count (stub limiter; durable store Slice D)

  return async function handler(req, res) {
    const send = (status, obj) => { res.writeHead(status, HEADERS); res.end(JSON.stringify(obj)); };
    const sendHtml = (status, html) => {
      res.writeHead(status, { ...HEADERS, 'content-type': 'text/html; charset=utf-8' });
      res.end(html);
    };
    const url = new URL(req.url, 'http://admin.internal');
    const ip = req.socket?.remoteAddress ?? 'unknown';
    if ((failures.get(ip) ?? 0) >= maxAuthFailures) return send(429, { error: 'rate_limited' });

    // Auth first, before route matching: no route enumeration for anonymous callers.
    const token = /^Bearer (.+)$/.exec(req.headers.authorization ?? '')?.[1];
    let principal = null;
    try { principal = token ? await verify(token) : null; } catch { principal = null; }
    if (!principal?.id) {
      failures.set(ip, (failures.get(ip) ?? 0) + 1);
      audit.record({ type: 'auth_denied', path: url.pathname, ip });
      return send(401, { error: 'unauthenticated' });
    }
    failures.delete(ip); // successful auth clears the failure window
    const rank = Math.max(0, ...(principal.roles ?? []).map(r => RANK[r] ?? 0));

    const route = ROUTES.find(r => r.path === url.pathname) ??
      ROUTES.find(r => r.path.includes(':name') && url.pathname.startsWith(r.path.split(':name')[0]));
    if (!route) return send(404, { error: 'not_found' });
    if (req.method !== route.method) return send(405, { error: 'method_not_allowed' });
    if (rank < RANK[route.minRole]) {
      audit.record({ type: 'authz_denied', path: url.pathname, actor: principal.id, need: route.minRole });
      return send(403, { error: 'forbidden' });
    }

    if (route.path === '/admin') return send(200, { surface: 'admin', actor: principal.id,
      bundleServingAllowed: registry.bundleServingAllowed() });
    if (route.path === '/admin/bundle') return send(200, bundleStatus());
    if (route.path === '/admin/costs') return send(200, costDashboard(costs, { alert }));
    if (route.path === '/admin/conversion/pairs') {
      // CP-38: serve the pair dashboard from injected telemetry. Auth and
      // the operator role check already ran above. Unwired or broken
      // telemetry fails closed with a plain 503, never a fake empty board
      // and never the underlying error text.
      const format = url.searchParams.get('format') ?? 'json';
      if (format !== 'json' && format !== 'html') return send(400, { error: 'bad_format' });
      let dashboard;
      try {
        if (!pairTelemetry) throw new Error('unwired');
        dashboard = pairDashboardFromTelemetry(pairTelemetry);
      } catch {
        audit.record({ type: 'pair_dashboard_unavailable', path: url.pathname, actor: principal.id });
        return send(503, { error: 'pair_dashboard_unavailable' });
      }
      return format === 'html'
        ? sendHtml(200, renderPairDashboardHtml(dashboard))
        : send(200, dashboard);
    }
    if (route.path === '/admin/kill-switches') return send(200, { switches: registry.list() });
    if (route.path === '/admin/audit') return send(200, { entries: audit.entries() });

    // POST /admin/kill-switches/:name — CSRF + reason + audit, admin only (above).
    const given = Buffer.from(req.headers['x-csrf-token'] ?? '');
    const want = Buffer.from(csrfToken);
    if (given.length !== want.length || !timingSafeEqual(given, want)) {
      audit.record({ type: 'csrf_denied', path: url.pathname, actor: principal.id });
      return send(403, { error: 'csrf' });
    }
    let raw = '';
    for await (const chunk of req) { raw += chunk; if (raw.length > 4096) return send(413, { error: 'too_large' }); }
    let body; try { body = JSON.parse(raw || '{}'); } catch { return send(400, { error: 'bad_json' }); }
    const name = decodeURIComponent(url.pathname.slice('/admin/kill-switches/'.length));
    if (!registry.known(name)) return send(404, { error: 'unknown_switch' });
    try {
      return send(200, registry.set(name, body.engaged, { actor: principal.id, reason: body.reason }));
    } catch (e) { return send(400, { error: e.message }); }
  };
}
