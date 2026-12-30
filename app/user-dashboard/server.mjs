// GOAT AI user dashboard, standalone local beta. Port 8790.
// No new dependencies, no hosting, no money, no subscriber data.
// The board feed reads the delivered daily bundle through the
// public-app loader. Telegram bot, screenshot OCR and X import are
// honest placeholders. Live scores run by injected AI search, sourced only. Responsible controls, meters, ticket maths,
// typed picks, export and delete run for real on local state.
// Run: node server.mjs   (PORT env overrides 8790)
import { createServer } from 'node:http';
import { readFileSync } from 'node:fs';
import {
  TIERS, REPORT_CATALOGUE, BOOKMAKERS, createDashboardStore, reportsForTier,
  splitSlip, editSwapMarket, reshapeSlip, parseTypedPicks, searchStrategies,
  scorePerformance, formatWAT,
} from './dashboard-core.mjs';
import { liveScoresFromSearch } from '../blocked-slice/index.mjs';
import { loadBoard, boardForTier } from '../public-app/board-feed.mjs';
import { linkStatusFor, recordedLinkSources, sportyBetLoadUrl, validBookingCode } from '../board-product/src/index.js';
import { resolveBuildIdentity } from '../build-identity.mjs';

const page = readFileSync(new URL('./index.html', import.meta.url), 'utf8');

export function createApp({ now = () => Date.now(), env = process.env, liveScoresSearch = null, boardLoader = null, buildIdentityRoot = undefined } = {}) {
  const store = createDashboardStore({ now });
  // Board feed: the same loader the public app uses, so both surfaces
  // read one delivered bundle with one tier fence. A loader failure
  // fails closed to an empty board with a named reason. The Free
  // Trial account sees the 3 odds slip code one time only, through
  // the reveal record on this local account store.
  const loadTierBoard = (tier) => {
    try {
      const board = boardLoader ? boardLoader() : loadBoard({ ...(env.GOAT_BOARD_DIR ? { dir: env.GOAT_BOARD_DIR } : {}), env });
      if (tier !== 'free-trial') return boardForTier(board, tier);
      const reveal = store.revealFreeTrialCode(board);
      return boardForTier(board, tier,
        { freeTrialSlip: reveal.slip, freeTrialRevealState: reveal.state });
    } catch {
      return boardForTier(null, tier);
    }
  };
  const boardFeedView = (tier, view = loadTierBoard(tier)) => {
    return {
      status: view.status === 'published' ? 'published' : (view.reason || view.status || 'empty'),
      date: view.date || null, tier: view.tier, access: view.access,
      counts: view.counts || null, coverage: view.coverage || null,
      // Lane 4826: the link served here is rebuilt from the
      // code, never passed through, and a missing or invalid
      // linkStatus is derived by checking the recorded link
      // against the code instead of labelling every coded row
      // canonical.
      items: (view.slips || []).map((x) => ({
        category: x.category, name: x.name,
        code: validBookingCode(x.code),
        bookmaker: sportyBetLoadUrl(x.code) ? 'SportyBet' : null,
        loadUrl: sportyBetLoadUrl(x.code),
        linkStatus: ['canonical', 'rebuilt_mismatch', 'no_code', 'code_refused']
          .includes(x.linkStatus) && x.loadUrl === sportyBetLoadUrl(x.code)
          ? x.linkStatus
          : linkStatusFor(x.code, recordedLinkSources(x), x.linkStatus),
        legs: x.legs || 0, combinedOdds: x.combinedOdds ?? null,
        status: x.status, copyText: validBookingCode(x.code),
      })),
      freeTrialPick: view.freeTrialPick || null,
      freeTrialSlip: view.freeTrialSlip || null,
      freeTrialRevealState: view.freeTrialRevealState || null,
      note: view.tier === 'free-trial' && view.freeTrialNote ? view.freeTrialNote
        : view.status === 'published'
        ? 'Codes come from the delivered daily board. Empty categories ship empty, never padded.'
        : 'No board received yet. Empty here means no board, never a hidden board.',
      view,
    };
  };
  // Data routes serve local placeholder state with no sign-in yet, so a
  // production start would expose them unauthenticated. Fail closed
  // until real auth is wired; local development is unchanged.
  if (env.NODE_ENV === 'production') throw new Error('user-dashboard: auth is not wired, refusing to start in production');
  // Identity comes from the running artefact, never the caller.
  // buildIdentityRoot is a test seam only. A seam root reports a
  // seam-named source and can never bind, even if a caller sets it.
  const buildIdentity = resolveBuildIdentity({ env, ...(buildIdentityRoot ? { rootDir: buildIdentityRoot, seam: true } : {}) });
  const buildId = buildIdentity.buildId;
  const json = (res, code, body) => {
    res.writeHead(code, { 'content-type': 'application/json' });
    res.end(JSON.stringify(body));
  };
  const readBody = (req) => new Promise((resolve) => {
    let data = '';
    req.on('data', (c) => { data += c; if (data.length > 262144) req.destroy(); });
    req.on('end', () => { try { resolve(JSON.parse(data || '{}')); } catch { resolve(null); } });
  });
  const blocked = (res) => {
    const block = store.accessBlock();
    if (!block) return false;
    json(res, 403, { ok: false, reason: block, note: 'Paused or self-excluded accounts keep export, delete, help and responsible controls only.' });
    return true;
  };

  return createServer(async (req, res) => {
    const url = new URL(req.url, 'http://localhost');
    const path = url.pathname;
    const method = req.method;
    try {
      store.applyPendingLimitRaise();
      if (path === '/' || path.startsWith('/dashboard')) {
        res.writeHead(200, { 'content-type': 'text/html; charset=utf-8' });
        return res.end(page);
      }
      if (path === '/health') {
        return json(res, 200, { ok: true, app: 'user-dashboard', mode: 'local-beta', money: false, subscriberData: false, buildId, buildSource: buildIdentity.source, port: 8790, deleted: store.state.deleted, accessBlock: store.accessBlock() });
      }
      if (path === '/api/dashboard' && method === 'GET') {
        const s = store.state;
        const tierView = s.deleted ? null : loadTierBoard(s.profile.tier);
        return json(res, 200, {
          ok: true, accessBlock: store.accessBlock(),
          profile: s.profile, settings: s.settings, responsible: s.responsible,
          meters: s.deleted ? null : store.meters(),
          reports: s.deleted ? [] : reportsForTier(s.profile.tier, tierView),
          slips: s.slips, history: s.history.slice(0, 50),
          telegram: { linked: s.telegram.linked, handle: s.telegram.handle },
          queue: s.queue,
          boardFeed: (() => { const { view, ...feed } = boardFeedView(s.profile.tier, tierView || boardForTier(null, s.profile.tier)); return feed; })(),
          feelingLucky: { available: false, code: null, status: 'whatsapp_only', note: 'Feeling Lucky is sent on WhatsApp once daily. It is never served in the app or dashboard.' },
          liveScores: { status: 'unavailable', label: 'AI search result, not a licensed live feed.', matches: [] },
          community: { status: 'placeholder', members: null, note: 'Community opens with the founding cohort. No member count is invented.' },
        });
      }
      if (path === '/api/tiers') return json(res, 200, { tiers: Object.values(TIERS), reports: REPORT_CATALOGUE, bookmakers: BOOKMAKERS });
      if (path === '/api/reports') {
        const tier = url.searchParams.get('tier') || store.state.profile.tier;
        const view = loadTierBoard(tier);
        const reports = reportsForTier(tier, view);
        if (!reports) return json(res, 422, { ok: false, reason: 'unknown_tier' });
        return json(res, 200, { ok: true, tier, reports, boardFeedStatus: view.status, boardDate: view.date || null });
      }
      if (path === '/api/board-feed') {
        const { view, ...feed } = boardFeedView(store.state.profile.tier);
        return json(res, 200, { ok: true, ...feed, deliveryNote: TIERS[store.state.profile.tier]?.deliveryNote || null });
      }
      if (path === '/api/feeling-lucky') {
        return json(res, 200, { ok: true, available: false, code: null, status: 'whatsapp_only', reason: 'whatsapp_only', note: 'Feeling Lucky is sent on WhatsApp once daily. It is never served in the app or dashboard.' });
      }
      if (path === '/api/live-scores') {
        // Day-one route: AI search, injected by the caller. No injected
        // search, or no query, means unavailable. Scores are never
        // invented and every match keeps its source and label.
        const query = (url.searchParams.get('q') || '').trim();
        const r = await liveScoresFromSearch({ query, search: liveScoresSearch });
        return json(res, 200, { ...r, note: r.status === 'ai-search'
          ? 'Sourced AI search results. Open the source and check the time before you act.'
          : 'Live scores run by AI search from day one. No sourced result right now. No scores are invented.' });
      }
      if (path === '/api/community') {
        return json(res, 200, { ok: true, status: 'placeholder', members: null, posts: [], note: 'Opens with the founding cohort. No members or posts are invented.' });
      }
      if (path === '/api/performance') {
        return json(res, 200, { ok: true, performance: scorePerformance(store.state.scored), entries: store.state.scored });
      }
      if (path === '/api/strategies') {
        return json(res, 200, { ok: true, strategies: searchStrategies(url.searchParams.get('q') || '', url.searchParams.get('risk') || null), note: 'Strategy catalogue search runs locally. Applying a strategy to live fixtures needs the board feed.' });
      }

      if (method === 'POST') {
        const body = await readBody(req);
        if (!body) return json(res, 400, { ok: false, reason: 'invalid_json' });
        const reply = (r, okCode = 200) => json(res, r.ok ? okCode : 422, r);

        // Responsible controls stay reachable while paused or excluded.
        if (path === '/api/responsible/pause') return reply(store.pause(body));
        if (path === '/api/responsible/self-exclude') return reply(store.selfExclude(body));
        if (path === '/api/responsible/limits') return reply(store.setLimits(body));
        if (path === '/api/responsible/check-spend') return reply(store.checkSpend(body.amountNaira, body.period));
        if (path === '/api/account/export') return reply(store.exportData());
        if (path === '/api/account/delete') return reply(store.deleteAccount(body));
        if (path === '/api/profile') return reply(store.updateProfile(body));
        if (path === '/api/settings') return reply(store.updateSettings(body));
        if (path === '/api/telegram/link-start') return reply(store.telegramLinkStart());
        if (path === '/api/telegram/link-confirm') return reply(store.telegramLinkConfirm(body));
        if (path === '/api/tier-preview') return reply(store.setTier(body.tier));

        // Everything below is blocked by pause or self-exclusion.
        if (blocked(res)) return undefined;

        if (path === '/api/slips') return reply(store.saveSlip(body), 201);
        if (path === '/api/tools/split') { const r = splitSlip(body); if (r.ok) store.recordUsage('queries'); return reply(r); }
        if (path === '/api/tools/edit-swap') { const r = editSwapMarket(body); if (r.ok) store.recordUsage('conversions'); return reply(r); }
        if (path === '/api/tools/reshape') { const r = reshapeSlip(body); if (r.ok) store.recordUsage('queries'); return reply(r); }
        if (path === '/api/tools/typed-picks') {
          if (body.bookmaker && !BOOKMAKERS.includes(body.bookmaker)) return json(res, 422, { ok: false, reason: 'bookmaker_required', bookmakers: BOOKMAKERS });
          const r = parseTypedPicks(body.text);
          if (r.ok) store.recordUsage('queries');
          return reply({ ...r, bookmaker: body.bookmaker || null });
        }
        if (path === '/api/tools/screenshot-import') {
          const { fileName, mimeType, sizeBytes } = body;
          if (!fileName || !['image/png', 'image/jpeg', 'image/webp'].includes(mimeType)) return json(res, 422, { ok: false, reason: 'image_file_required', accepted: ['image/png', 'image/jpeg', 'image/webp'] });
          if (typeof sizeBytes !== 'number' || sizeBytes <= 0 || sizeBytes > 10 * 1024 * 1024) return json(res, 422, { ok: false, reason: 'image_size_invalid', maxBytes: 10 * 1024 * 1024 });
          return json(res, 200, { ok: true, status: 'ocr-not-connected', legs: [], note: 'Screenshot shape accepted. OCR plugs in at deploy; no legs are guessed from an image locally.' });
        }
        if (path === '/api/tools/x-import') {
          const match = /^https:\/\/(x\.com|twitter\.com)\/[A-Za-z0-9_]{1,15}\/status\/\d+$/.test(String(body.url || '').trim());
          if (!match) return json(res, 422, { ok: false, reason: 'x_post_url_invalid', expected: 'https://x.com/<handle>/status/<id>' });
          return json(res, 200, { ok: true, status: 'x-import-not-connected', legs: [], note: 'Post URL shape accepted. Fetching and parsing plug in at deploy; no picks are invented.' });
        }
        if (path === '/api/performance/record') return reply(store.addScored(body), 201);
        if (path === '/api/queue/enqueue') return reply(store.enqueue(body), 201);
      }
      return json(res, 404, { ok: false, reason: 'not_found', atWAT: formatWAT(now()) });
    } catch (e) {
      return json(res, 500, { ok: false, reason: 'server_error', message: e.message });
    }
  });
}

if (import.meta.url === `file://${process.argv[1]}`) {
  const port = Number(process.env.PORT || 8790);
  createApp().listen(port, '127.0.0.1', () => console.log(`GOAT AI user dashboard (local) http://127.0.0.1:${port}`));
}
