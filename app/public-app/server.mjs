// GOAT AI public app, built and run locally first. No hosting, no money,
// no subscriber data, no domain. Wires the real backend slices in memory:
// chat tiers, Challenge, Code Hub, Loyalty. Persistence, auth (Clerk),
// database (Neon) and payments (Paystack, Bachs) plug in at deploy time,
// after the rebrand name is chosen. Run: node server.mjs (PORT, default 8788)
import { createServer } from 'node:http';
import { readFileSync } from 'node:fs';
import { TIERS, getTierPolicy } from '../backend/chat-tiers/index.js';
import { CATEGORIES as CHALLENGE_CATEGORIES, PRIZE_MULTIPLIERS, createChallengeStore } from '../backend/challenge/index.js';
import { CATEGORIES as CODE_CATEGORIES, createCodeHub } from '../backend/code-hub/src/code-hub.js';
import { STREAK_LADDER, REDEEM_CATALOGUE, EARN_RULES, LoyaltyLedger } from '../backend/loyalty/src/loyalty.js';
import { createLocalDb, createLocalAuth, createLocalPayments, vendorStatus } from './local-services.mjs';
import { createVendorClients } from './vendors.mjs';
import { loadBoard, boardForTier } from './board-feed.mjs';
import { createDashboard } from './dashboard.mjs';
import { createChatTelegram } from './chat-telegram.mjs';
import { assertEnv, validateEnv } from '../liveproof-publicapp/liveproof.mjs';
import { createSessionAuthGuard } from '../liveproof-publicapp/session-auth.mjs';

export const PRICES = Object.freeze({
  'free-trial': [{ days: 1, naira: 0 }],
  jjc: [{ days: 1, naira: 200 }],
  'obong-owo': [{ days: 7, naira: 1899 }, { days: 30, naira: 5999 }],
  odogwu: [{ days: 1, naira: 599 }, { days: 7, naira: 3499 }, { days: 30, naira: 9999 }],
});

const page = readFileSync(new URL('./index.html', import.meta.url), 'utf8');

export function createApp({ now = () => new Date(), dbPath = process.env.GOAT_LOCAL_DB || null, env = process.env, boardDir = undefined, fetchImpl = undefined } = {}) {
  // P0: production fails closed on missing or placeholder vendor env.
  assertEnv(env);
  const production = validateEnv(env).mode === 'production';
  const db = createLocalDb({ path: dbPath });
  const auth = createLocalAuth({ db, now: () => now().getTime() });
  const payments = createLocalPayments({ db, prices: PRICES, now: () => now().getTime() });
  const bearer = (req) => (req.headers.authorization || '').replace(/^Bearer\s+/i, '') || null;
  const challenge = createChallengeStore({ now });
  const codeHub = createCodeHub({ now: () => now().getTime() });
  const loyalty = new LoyaltyLedger({ now: () => now().getTime() });
  const vendors = createVendorClients({ env, ...(fetchImpl ? { fetchImpl } : {}) });
  const dashboard = createDashboard({ db, payments, now: () => now().getTime() });
  const chatTelegram = createChatTelegram({ db, payments, vendors, now: () => now().getTime() });
  // P0: write routes take identity from the verified session only.
  const writeGuard = createSessionAuthGuard({ verifySession: (token) => auth.verify(token) });
  const guarded = async (req, path, body) => writeGuard.authorizeWrite({ method: req.method, path, headers: req.headers, body });

  const json = (res, code, body) => {
    res.writeHead(code, { 'content-type': 'application/json' });
    res.end(JSON.stringify(body));
  };
  const readBody = (req) => new Promise((resolve) => {
    let data = '';
    req.on('data', (c) => { data += c; if (data.length > 65536) req.destroy(); });
    req.on('end', () => { req.rawBody = data; try { resolve(JSON.parse(data || '{}')); } catch { resolve(null); } });
  });

  const server = createServer(async (req, res) => {
    const url = new URL(req.url, 'http://localhost');
    const path = url.pathname;
    try {
      if (path === '/' || path === '/challenge' || path === '/code-hub' || path === '/rewards' || path === '/dashboard' || path === '/board') {
        res.writeHead(200, { 'content-type': 'text/html; charset=utf-8' });
        return res.end(page);
      }
      if (path === '/health') return json(res, 200, { ok: true, mode: 'local-beta', money: false, subscriberData: false, app: 'public', database: db.mode, counts: db.counts() });
      if (path === '/api/vendors') return json(res, 200, { vendors: vendorStatus(env), note: 'Vendor accounts exist; keys plug in through env at deploy. Local placeholders run the same flows until then.' });
      if (path === '/api/auth/register' && req.method === 'POST') {
        const body = await readBody(req); if (!body) return json(res, 400, { error: 'invalid_json' });
        const r = auth.register(body); if (r.ok) { try { await vendors.email.send({ to: r.user.email, subject: 'Welcome to GOAT AI', text: 'Your local beta account is ready.' }); } catch (e) { await vendors.errors.capture(e, { route: 'register-welcome-email' }); } } return json(res, r.ok ? 201 : 422, r);
      }
      if (path === '/api/auth/login' && req.method === 'POST') {
        const body = await readBody(req); if (!body) return json(res, 400, { error: 'invalid_json' });
        const r = auth.login(body); return json(res, r.ok ? 200 : 401, r);
      }
      if (path === '/api/auth/logout' && req.method === 'POST') return json(res, 200, auth.logout(bearer(req)));
      if (path === '/api/auth/me') {
        const user = auth.verify(bearer(req));
        if (!user) return json(res, 401, { error: 'auth_required' });
        return json(res, 200, { user, entitlement: payments.entitlementFor(user.id) });
      }
      if (path === '/api/payments/checkout' && req.method === 'POST') {
        const user = auth.verify(bearer(req));
        if (!user) return json(res, 401, { error: 'auth_required' });
        const body = await readBody(req); if (!body) return json(res, 400, { error: 'invalid_json' });
        const r = payments.startCheckout({ userId: user.id, tier: body.tier, days: body.days, provider: body.provider });
        return json(res, r.ok ? 201 : 422, r);
      }
      if (path === '/api/payments/webhook' && req.method === 'POST') {
        const body = await readBody(req); if (!body) return json(res, 400, { error: 'invalid_json' });
        const r = payments.handleWebhook(req.rawBody, req.headers['x-local-signature']);
        return json(res, r.ok ? 200 : 422, r);
      }
      if (path === '/api/payments/simulate-success' && req.method === 'POST') {
        // P0: simulate-success never exists in production.
        if (production) return json(res, 404, { error: 'not_found' });
        const body = await readBody(req); if (!body) return json(res, 400, { error: 'invalid_json' });
        const r = payments.simulateProviderSuccess(body.reference);
        return json(res, r.ok ? 200 : 422, { ...r, note: 'Local placeholder only: stands in for the provider webhook. No money moved.' });
      }
      if (path === '/api/payments/entitlement') {
        const user = auth.verify(bearer(req));
        if (!user) return json(res, 401, { error: 'auth_required' });
        return json(res, 200, { entitlement: payments.entitlementFor(user.id) });
      }
      if (path === '/api/board' || path === '/api/board/slips' || path === '/api/board/fixtures') {
        const user = auth.verify(bearer(req));
        const entitlement = user ? payments.entitlementFor(user.id) : null;
        const board = boardForTier(loadBoard(boardDir === undefined ? {} : { dir: boardDir }), entitlement ? entitlement.tier : 'free-trial');
        if (path === '/api/board/slips') return json(res, 200, { status: board.status, date: board.date, access: board.access, slips: board.slips });
        if (path === '/api/board/fixtures') return json(res, 200, { status: board.status, date: board.date, access: board.access, counts: board.counts, fixtures: board.fixtures });
        return json(res, 200, board);
      }
      if (path === '/api/tiers') {
        return json(res, 200, { tiers: Object.keys(TIERS).map((t) => ({ ...getTierPolicy(t), prices: PRICES[t] })) });
      }
      if (path === '/api/chat' && req.method === 'POST') {
        const body = await readBody(req);
        if (!body) return json(res, 400, { error: 'invalid_json' });
        const user = auth.verify(bearer(req));
        if (!user) return json(res, 401, { error: 'auth_required', note: 'Sign in first. Billing is checked before any AI call; tier comes from your entitlement, never from the request.' });
        const r = await chatTelegram.submitChat({ userId: user.id, message: body.message || '', action: body.action || 'chat', channel: 'web' });
        return json(res, r.ok ? 200 : 422, { ...r, note: 'Billing and quota checked before AI; tier delay queues the answer. Local placeholder reply until a Gemini key is configured.' });
      }
      if (path === '/api/chat/status' && req.method === 'GET') {
        const user = auth.verify(bearer(req));
        if (!user) return json(res, 401, { error: 'auth_required' });
        const r = await chatTelegram.jobStatus(user.id, url.searchParams.get('id') || '');
        return json(res, r.ok ? 200 : 404, r);
      }
      if (path === '/api/chat/history' && req.method === 'GET') {
        const user = auth.verify(bearer(req));
        if (!user) return json(res, 401, { error: 'auth_required' });
        return json(res, 200, { history: chatTelegram.history(user.id) });
      }
      if (path === '/api/telegram/link-start' && req.method === 'POST') {
        const user = auth.verify(bearer(req));
        if (!user) return json(res, 401, { error: 'auth_required' });
        const r = chatTelegram.linkStart(user.id);
        return json(res, r.ok ? 200 : 422, r);
      }
      if (path === '/api/telegram/unlink' && req.method === 'POST') {
        const user = auth.verify(bearer(req));
        if (!user) return json(res, 401, { error: 'auth_required' });
        return json(res, 200, chatTelegram.unlink(user.id));
      }
      if (path === '/api/telegram' && req.method === 'GET') {
        const user = auth.verify(bearer(req));
        if (!user) return json(res, 401, { error: 'auth_required' });
        return json(res, 200, { telegram: chatTelegram.telegramStatus(user.id) });
      }
      if (path === '/api/telegram/webhook' && req.method === 'POST') {
        // Q67 local webhook: secret header, dedupe, kill switch that
        // spares the web. Live needs a public URL and the secret set
        // through Secure Vault; locally a test secret is used.
        if (env.GOAT_TELEGRAM_BOT_DISABLED === '1') return json(res, 503, { error: 'bot_disabled', note: 'Bot kill switch is on. The web app is unaffected.' });
        const expected = env.GOAT_TELEGRAM_WEBHOOK_SECRET || (production ? null : 'local-placeholder-webhook-secret');
        if (!expected || req.headers['x-telegram-bot-api-secret-token'] !== expected) return json(res, 401, { error: 'bad_webhook_secret' });
        const body = await readBody(req);
        if (!body) return json(res, 400, { error: 'invalid_json' });
        const r = await chatTelegram.handleWebhookUpdate(body);
        return json(res, r.status, r);
      }
      if (path === '/api/challenge/categories') {
        return json(res, 200, { categories: CHALLENGE_CATEGORIES, prizeMultipliers: PRIZE_MULTIPLIERS, maxPerDay: 5 });
      }
      if (path === '/api/challenge/submit' && req.method === 'POST') {
        const body = await readBody(req);
        if (!body) return json(res, 400, { error: 'invalid_json' });
        const a = await guarded(req, path, body); if (!a.ok) return json(res, a.status, { error: a.error });
        const result = challenge.submit(a.body);
        return json(res, result.ok ? 201 : 422, result);
      }
      if (path === '/api/challenge/leaderboard') {
        const period = url.searchParams.get('period') || 'day';
        return json(res, 200, challenge.leaderboard({ period, category: url.searchParams.get('category') || null }));
      }
      if (path === '/api/code-hub/categories') return json(res, 200, { categories: CODE_CATEGORIES });
      if (path === '/api/code-hub' && req.method === 'GET') {
        return json(res, 200, { entries: codeHub.list({ search: url.searchParams.get('search') || undefined, sort: url.searchParams.get('sort') || 'newest' }) });
      }
      if (path === '/api/code-hub' && req.method === 'POST') {
        const body = await readBody(req);
        if (!body) return json(res, 400, { error: 'invalid_json' });
        const a = await guarded(req, path, body); if (!a.ok) return json(res, a.status, { error: a.error });
        try { return json(res, 201, { entry: codeHub.submit(a.body) }); }
        catch (e) { return json(res, 422, { error: e.code || 'invalid', message: e.message }); }
      }
      if (path === '/api/code-hub/report' && req.method === 'POST') {
        const body = await readBody(req);
        if (!body) return json(res, 400, { error: 'invalid_json' });
        const a = await guarded(req, path, body); if (!a.ok) return json(res, a.status, { error: a.error });
        try { return json(res, 200, codeHub.report(a.body.id, { reporterId: a.body.reporterId, reason: a.body.reason })); }
        catch (e) { return json(res, 422, { error: e.code || 'invalid', message: e.message }); }
      }
      if (path === '/api/rewards') {
        return json(res, 200, { streakLadder: STREAK_LADDER, redeem: REDEEM_CATALOGUE, earnRules: EARN_RULES });
      }
      if (path === '/api/rewards/earn' && req.method === 'POST') {
        const body = await readBody(req);
        if (!body) return json(res, 400, { error: 'invalid_json' });
        const a = await guarded(req, path, body); if (!a.ok) return json(res, a.status, { error: a.error });
        try { return json(res, 201, loyalty.earn(a.body)); }
        catch (e) { return json(res, 422, { error: e.code || 'invalid', message: e.message }); }
      }
      if (path.startsWith('/api/dashboard')) {
        const user = auth.verify(bearer(req));
        if (!user) return json(res, 401, { error: 'auth_required' });
        if (path === '/api/dashboard' && req.method === 'GET') return json(res, 200, dashboard.get(user.id));
        if (path === '/api/dashboard/settings' && req.method === 'POST') {
          const body = await readBody(req); if (!body) return json(res, 400, { error: 'invalid_json' });
          const r = dashboard.updateSettings(user.id, body); return json(res, r.ok ? 200 : 422, r);
        }
        if (path === '/api/dashboard/pause' && req.method === 'POST') return json(res, 200, dashboard.pause(user.id));
        if (path === '/api/dashboard/self-exclude' && req.method === 'POST') return json(res, 200, dashboard.selfExclude(user.id));
        if (path === '/api/dashboard/export' && req.method === 'GET') return json(res, 200, dashboard.exportData(user.id));
        if (path === '/api/dashboard/account' && req.method === 'DELETE') return json(res, 200, dashboard.deleteAccount(user.id));
        return json(res, 404, { error: 'not_found' });
      }
      return json(res, 404, { error: 'not_found' });
    } catch (e) {
      return json(res, 500, { error: 'server_error', message: e.message });
    }
  });
  server.goat = { db, auth, payments, vendors, dashboard, chatTelegram };
  return server;
}

if (import.meta.url === `file://${process.argv[1]}`) {
  const port = Number(process.env.PORT || 8788);
  createApp().listen(port, '127.0.0.1', () => console.log(`GOAT AI public app (local) http://127.0.0.1:${port}`));
}
