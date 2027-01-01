// Real user-dashboard caller for the prepared-heads readiness
// contract. Purpose: prove the tier fence, Feeling Lucky WhatsApp
// only, history rows and settings by running the real dashboard and
// board fence locally. History and settings run in an isolated
// temporary store and are read back after a fresh reload from disk,
// so a clean install proves the mechanism without a real user row
// and the update return value alone is never proof. The board must
// be the real loaded board for today in Nigerian time, bound by
// date, source and generation to what the closeout caller expected;
// a withheld,
// stale or hand-made board fails closed by name. No real subscriber
// data is touched, nothing is sent, and no spend is allowed from
// this caller alone. Other surfaces stay missing and named.
import { mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { boardForTier } from './board-feed.mjs';
import { createDashboard, historyRows } from './dashboard.mjs';
import { createLocalDb } from './local-services.mjs';
import {
  dashboardEvidence, preparedHeadsFromSources,
} from './prepared-heads.mjs';

const obj = (v) => (v && typeof v === 'object' && !Array.isArray(v) ? v : {});
const nonEmpty = (v) => typeof v === 'string' && v.trim().length > 0; // rule-map: D36 effect=cap
const BOARD_DATE = /^\d{4}-\d{2}-\d{2}$/;

// Board binding: the fence proof is only as real as the board it
// fences. Date must be today in Africa/Lagos, status must be
// published, source and generation must be named, and all must
// match the binding the closeout caller expected from an
// independent operator record. Date and source alone cannot tell
// a same-day republished board from the expected one.
function boardBinding(board, expected, nowMs) {
  const b = obj(board);
  const e = obj(expected);
  const today = new Intl.DateTimeFormat('en-CA', {
    timeZone: 'Africa/Lagos', year: 'numeric', month: '2-digit',
    day: '2-digit',
  }).format(new Date(nowMs));
  const binding = {
    board_date: typeof b.date === 'string' ? b.date : null,
    board_status: typeof b.status === 'string' ? b.status : null,
    source_id: nonEmpty(b.source) ? b.source : null,
    generation_id: nonEmpty(b.generationId || b.generation_id)
      ? (b.generationId || b.generation_id) : null,
    expected_date: today,
    bound: false,
    reason: null,
  };
  if (!BOARD_DATE.test(binding.board_date || '')) {
    binding.reason = 'board_date_missing_or_invalid';
  } else if (binding.board_date !== today) {
    binding.reason = 'board_date_stale';
  } else if (binding.board_status !== 'published') {
    binding.reason = 'board_not_published';
  } else if (!binding.source_id) {
    binding.reason = 'board_source_missing';
  } else if (!binding.generation_id) {
    binding.reason = 'board_generation_missing';
  } else if (e.board_date !== binding.board_date
    || e.source_id !== binding.source_id
    || e.generation_id !== binding.generation_id) {
    binding.reason = 'board_binding_mismatch';
  } else {
    binding.bound = true;
  }
  return binding;
}

const feelingLuckyOk = (view) => {
  const fl = obj(obj(view).feelingLucky);
  return fl.status === 'whatsapp_only' && fl.available === false
    && fl.code === null && Array.isArray(fl.legs) && fl.legs.length === 0;
};

const featuredSlips = (featured) => (Array.isArray(obj(featured).slips)
  ? featured.slips : []);
const featuredEmpty = (featured) => {
  const slips = featuredSlips(featured);
  return slips.length === 12 && slips.every((x) => x.code === null
    && x.loadUrl === null && Array.isArray(x.legs)
    && x.legs.length === 0);
};
const sameFeatured = (a, b) => JSON.stringify(a) === JSON.stringify(b);

// Direct createDashboard service probe. The provider deliberately
// returns the raw board, bypassing boardForTier, with a hostile
// Feeling Lucky row appended. Caller evidence therefore fails if
// the dashboard service fence regresses even when boardForTier
// still fences correctly. Paid output must match the paid
// boardForTier featured copy; free, withheld and absent boards
// must serve the empty named surface at top level and in reports.
function serviceFenceProbe(board, paidFeatured, nowMs) {
  const dir = mkdtempSync(join(tmpdir(), 'prepared-heads-service-'));
  const path = join(dir, 'db.json');
  const userId = 'local-prepared-heads-service-user';
  const now = () => nowMs;
  try {
    const db = createLocalDb({ path });
    db.data.users.push({
      id: userId, email: 'local@example.invalid',
      createdAt: new Date(nowMs).toISOString(),
      legalVersion: null, settings: {},
    });
    db.save();
    const hostileFeatured = {
      ...obj(board.featured12),
      slips: [...featuredSlips(board.featured12), {
        key: 'feeling_lucky_whatsapp', status: 'BOOKED',
        booking_code: 'LUCKY1',
        sportybet_link: 'https://evil.example/LUCKY1',
        legs: [{ fixture: 'E v F', market: 'Over', bookie_odds: 2 }],
      }],
    };
    const rawBoard = { ...board, featured12: hostileFeatured };
    const viewFor = (tier, providerBoard) => createDashboard({
      db,
      payments: {
        entitlementFor: () => (tier === 'free-trial' ? null : { tier }),
      },
      now,
      boardFor: () => providerBoard,
    }).get(userId);
    const noHostile = (view) => {
      const text = JSON.stringify(view.featured12)
        + JSON.stringify(view.reports.featured12);
      return !text.includes('LUCKY1') && !text.includes('evil.example')
        && sameFeatured(view.featured12, view.reports.featured12);
    };
    const free = viewFor('free-trial', rawBoard);
    const paid = viewFor('jjc', rawBoard);
    // A corrupt entitlement tier must not throw or unlock: the
    // service resolves it to free trial and names the empty
    // featured surface unknown_tier.
    const unknown = viewFor('not-a-real-tier', rawBoard);
    const constructorTier = viewFor('constructor', rawBoard);
    const withheld = { ...rawBoard, status: 'withheld' };
    const withheldFree = viewFor('free-trial', withheld);
    const withheldPaid = viewFor('jjc', withheld);
    const absentPaid = viewFor('jjc', null);
    // Slot 12 is Signed Final 4 and its actual code serves when
    // booked, so this fence checks identity and slot, never a
    // codeless slot 12. The hostile Feeling Lucky row appended
    // above must still be refused, which noHostile proves.
    return free.featured12.reason === 'free_trial_summary'
      && featuredEmpty(free.featured12) && noHostile(free)
      && unknown.featured12.reason === 'unknown_tier'
      && unknown.subscription?.tier === 'free-trial'
      && featuredEmpty(unknown.featured12) && noHostile(unknown)
      && constructorTier.featured12.reason === 'unknown_tier'
      && constructorTier.subscription?.tier === 'free-trial'
      && featuredEmpty(constructorTier.featured12)
      && noHostile(constructorTier)
      && sameFeatured(paid.featured12, paidFeatured)
      && featuredSlips(paid.featured12).length === 12
      && featuredSlips(paid.featured12).at(-1)?.key
        === 'signed_final_4'
      && featuredSlips(paid.featured12).at(-1)?.row_id
        === 'featured12_signed_final_4'
      && featuredSlips(paid.featured12).at(-1)?.slot === 12
      && noHostile(paid)
      && featuredEmpty(withheldFree.featured12) && noHostile(withheldFree)
      && featuredEmpty(withheldPaid.featured12) && noHostile(withheldPaid)
      && absentPaid.featured12.reason === 'no_board_published'
      && featuredEmpty(absentPaid.featured12) && noHostile(absentPaid);
  } catch {
    return false;
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
}

// Isolated store probes: one synthetic local user, real dashboard
// record and settings paths, then a fresh database instance over
// the same file reads history and settings back. The temporary
// store is removed afterwards; no real account is ever opened.
function isolatedProbes(nowMs) {
  const dir = mkdtempSync(join(tmpdir(), 'prepared-heads-dashboard-'));
  const path = join(dir, 'db.json');
  const userId = 'local-prepared-heads-user';
  const payments = { entitlementFor: () => null };
  const now = () => nowMs;
  try {
    const db = createLocalDb({ path });
    db.data.users.push({
      id: userId, email: 'local@example.invalid',
      createdAt: new Date(nowMs).toISOString(),
      legalVersion: null, settings: {},
    });
    db.save();
    const dashboard = createDashboard({ db, payments, now });
    dashboard.recordUsage(userId, 'query',
      { note: 'local history probe', token: 'must-be-stripped' });
    dashboard.recordUsage(userId, 'conversion',
      { note: 'local history probe' });
    dashboard.recordImport(userId, { note: 'local history probe' });
    const updated = dashboard.updateSettings(userId, {
      notifications: false, dailySpendLimitNaira: 5000, // rule-map: D36 effect=gate
      country: 'NG', language: 'pidgin',
    });

    // Fresh instance over the same file: proof is the reload, not
    // the in-memory objects or the update return value.
    const reloadedDb = createLocalDb({ path });
    const reloaded = createDashboard({ db: reloadedDb, payments, now });
    const view = reloaded.get(userId);
    const rows = ['query', 'conversion', 'import'].flatMap(
      (kind) => historyRows(reloadedDb.data.historyEvents, userId, kind));
    const settings = obj(view).settings || {};
    return {
      history_rows: rows,
      history_secret_stripped: rows.length === 3
        && !JSON.stringify(rows).includes('must-be-stripped'),
      settings_persisted: updated.ok === true
        && settings.notifications === false
        && settings.dailySpendLimitNaira === 5000
        && settings.country === 'NG'
        && settings.language === 'pidgin',
      dashboard_feeling_lucky: feelingLuckyOk(view),
    };
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
}

// Observe the dashboard source artefacts. A failed check yields a
// source shape the producer rejects, never a caller-asserted pass. // rule-map: D36 effect=gate
export function observeDashboardSource(options = {}) {
  const nowMs = Number.isFinite(options.nowMs) ? options.nowMs : Date.now();
  const binding = boardBinding(options.board, options.expectedBoard, nowMs);
  const checks = {
    board_bound: binding.bound,
    tier_fence: false,
    feeling_lucky_whatsapp_only: false,
    history_mechanism: false,
    settings_reload: false,
    featured12_tier_fence: false,
    featured12_service_fence: false,
  };
  if (!binding.bound) {
    return {
      source: {
        tier_fence: { enforced: false },
        featured12: {
          tier_fence_enforced: false,
          service_fence_enforced: false,
        },
        feeling_lucky_channel: null,
        history_rows: [],
        settings: { persisted: false },
      },
      checks,
      board_date: binding.board_date,
      board_binding: binding,
    };
  }

  const free = boardForTier(options.board, 'free-trial');
  const paid = boardForTier(options.board, 'jjc');
  const unknown = boardForTier(options.board, 'not-a-real-tier');
  const freeCodes = (free.slips || []).filter((s) => s && s.code); // rule-map: D36 effect=filter
  checks.tier_fence = free.access === 'summary' // rule-map: D36 effect=gate
    && freeCodes.length === 0
    && (free.fixtures || []).length === 0
    && paid.access === 'full'
    && (paid.slips || []).length > 0
    && unknown.tier === 'free-trial'
    && unknown.access === 'summary';

  // Featured 12 on the dashboard path: paid board view carries
  // the twelve named rows, free trial carries the empty named
  // surface with no code and no legs, slot 12 Signed Final 4
  // whose actual code serves when booked.
  const paidFeatured = Array.isArray(paid.featured12?.slips)
    ? paid.featured12.slips : [];
  const freeFeatured = Array.isArray(free.featured12?.slips)
    ? free.featured12.slips : [];
  checks.featured12_tier_fence = paidFeatured.length === 12 // rule-map: D36 effect=cap
    && freeFeatured.length === 12
    && freeFeatured.every((x) => x.code === null
      && Array.isArray(x.legs) && x.legs.length === 0)
    && paidFeatured.at(-1)?.key === 'signed_final_4'
    && paidFeatured.at(-1)?.row_id === 'featured12_signed_final_4'
    && paidFeatured.at(-1)?.slot === 12;
  // Board-view fencing alone is not dashboard evidence: probe
  // createDashboard itself with a raw provider board.
  checks.featured12_service_fence = serviceFenceProbe( // rule-map: D36 effect=gate
    options.board, paid.featured12, nowMs);
  const probes = isolatedProbes(nowMs);
  checks.feeling_lucky_whatsapp_only = feelingLuckyOk(free)
    && feelingLuckyOk(paid) && probes.dashboard_feeling_lucky;
  checks.history_mechanism = probes.history_rows.length === 3
    && probes.history_secret_stripped;
  checks.settings_reload = probes.settings_persisted;

  const source = {
    tier_fence: { enforced: checks.tier_fence },
    featured12: {
      tier_fence_enforced: checks.featured12_tier_fence,
      service_fence_enforced: checks.featured12_service_fence,
    },
    feeling_lucky_channel: checks.feeling_lucky_whatsapp_only
      ? 'whatsapp' : null,
    history_rows: checks.history_mechanism
      ? probes.history_rows.map((r) => ({ kind: r.kind })) : [],
    settings: { persisted: checks.settings_reload },
  };
  return {
    source, checks,
    board_date: binding.board_date,
    board_binding: binding,
  };
}

// Judge the user-dashboard surface from observed local runs. The
// full prepared-heads verdict is returned so missing admin,
// frontend, backend and chats proof stays named; spend is never
// allowed from this caller alone.
export function dashboardPreparedHeads(options = {}) {
  const observed = observeDashboardSource(options);
  const evidence = dashboardEvidence(observed.source);
  const verdict = preparedHeadsFromSources(
    { user_dashboard: observed.source });
  return {
    ok: true,
    user_dashboard: verdict.surfaces.user_dashboard,
    evidence,
    checks: observed.checks,
    board_date: observed.board_date,
    board_binding: observed.board_binding,
    ready: verdict.ready,
    spend_allowed: false,
    surfaces: verdict.surfaces,
    note: verdict.note,
  };
}
