// Prepared-head readiness contract for the local product surfaces.
// Purpose: one fail-closed view of Admin God Mode, frontend, backend,
// user dashboard and user chats before any domain, hosting or payment.
// Missing evidence is named, never invented as ready. Evidence is
// derived by the producer functions below from observed artefacts, so a
// caller cannot pass readiness by asserting bare booleans it invented:
// the boolean judge below is module-private, and the only exported
// entry points derive evidence from source artefacts first.
export const PREPARED_SURFACES = Object.freeze([
  'admin_god_mode', 'frontend', 'backend', 'user_dashboard', 'user_chats',
]);
export const ADMIN_STEP_UP_MINUTES = 5; // rule-map: D36 effect=gate
export const ADOPTED_CATEGORY_ROWS = 51;
// Exact adopted 51 contract order. This mirrors BOARD_51_DEFS in
// app/board-product/src/index.js; a frontend caller test pins the
// two lists equal so drift fails a test instead of silently
// accepting arbitrary category strings as adopted proof.
export const ADOPTED_51_CATEGORIES = Object.freeze([
  'STATS_BEST', 'STATS_BEST_TOP5', 'STATS_BEST_TOP10', 'STATS_GOALS',
  'STATS_BTTS', 'STATS_TEAM_GOALS', 'STATS_RESULT_HANDICAP',
  'STATS_HALVES', 'STATS_CORRECT_SCORE', 'STATS_CORNERS',
  'STATS_CARDS', 'STATS_SHOTS', 'STATS_FOULS', 'STATS_OFFSIDES',
  'STATS_PLAYER_SHOTS', 'LADDER_OVER15', 'LADDER_OVER25',
  'LADDER_WEH', 'STATS_TOP20', 'STATS_ODDS100', 'STATS_ODDS1000',
  'MORNING_KO', 'EVENING_KO', 'NONSENIOR', 'TOP39_PRICE_ONLY',
  'three_odds', 'lottery_ticket', 'steady_2', 'steady_5', 'bold_10',
  'bold_20', 'long_50', 'long_100', 'goal_rush', 'corners_10',
  'banker_treble', 'single_pick', 'singles_basket',
  'three_odds_enhanced', 'halves_10', 'value_picks', 'clean_sheet',
  'ev_plus_six', 'xg_10', 'nonsenior', 'overnight', 'oracle_best_40',
  'goat_best_40', 'oracle_goat_best_40', 'agreement_best_40',
  'arbiter_best_40',
]);
const ADOPTED_ROW_STATUSES = new Set([
  'booked', 'empty', 'short', 'alias', 'benchmark', 'print-only',
  'shadow-stripped', 'not-live', 'unknown-stripped', 'retired-stripped',
]);
const UNAVAILABLE_FIELDS = new Set(['probability', 'lowerBoundEv', 'story']);
const lagosDate = (ms) => new Intl.DateTimeFormat('en-CA', {
  timeZone: 'Africa/Lagos', year: 'numeric', month: '2-digit',
  day: '2-digit',
}).format(new Date(ms));

const obj = (v) => (v && typeof v === 'object' && !Array.isArray(v) ? v : {});
const arr = (v) => (Array.isArray(v) ? v : []);
const nonEmptyString = (v) => typeof v === 'string' && v.trim().length > 0; // rule-map: D36 effect=cap

// Evidence producers. Each takes observed artefacts from its surface
// owner and returns only exact booleans. Malformed or absent input
// yields false for that proof, never a pass.
// An owner audit proof needs a verified chain and at least one real
// owner action. Sign-in, sign-out, re-authentication and page views prove only
// that somebody arrived, so they never count on their own.
const isOwnerAuditAction = (entry) => {
  const e = obj(entry);
  const action = typeof e.action === 'string' ? e.action.trim() : '';
  return e.role === 'owner' && nonEmptyString(e.actor) && action.length > 0 // rule-map: D36 effect=cap
    && !action.startsWith('auth.') && action !== 'route.view'
    && action !== 'access.denied' && !action.endsWith('.view')
    && !action.endsWith('_view') && !action.endsWith('_view_refused');
};

// The acknowledgement mechanism is the gated operator route the admin
// server registers. Its exact shape is the mechanism proof that lets
// a clean queue, with no incident at all or only fixed incidents,
// count as acknowledged-ready without inventing an incident.
const ackMechanismProven = (mechanism) => {
  const m = obj(mechanism);
  return m.method === 'POST'
    && m.path === '/api/board-runs/incidents/:id/acknowledge'
    && m.min_role === 'operator' && m.permission === 'board:operate'; // rule-map: D36 effect=gate
};

export function adminEvidence(source = {}) {
  const s = obj(source);
  const audit = arr(s.audit_entries);
  const runs = arr(s.board_runs);
  const incidents = arr(s.incidents);
  // Incident statuses are an allowlist, not a denylist: only a fixed
  // incident, or an acknowledged incident carrying its acknowledgement
  // proof, may sit in a ready queue. Open, unknown, malformed or
  // unproven acknowledged incidents all block, so a status nobody has
  // named can never fall through to the mechanism pass below.
  const blockingIncident = incidents.some((i) => {
    const incident = obj(i);
    return !(incident.status === 'fixed'
      || (incident.status === 'acknowledged'
        && incident.acknowledged === true));
  });
  const ackExercised = incidents.some((i) => obj(i).acknowledged === true
    && (obj(i).status === 'acknowledged' || obj(i).status === 'fixed'));
  return {
    owner_audit: s.audit_chain_verified === true
      && audit.some(isOwnerAuditAction),
    step_up_5min: s.step_up_minutes === ADMIN_STEP_UP_MINUTES,
    // Only a published board proves the board path. Withheld, checked
    // with no board, and no-record runs are named history, not proof.
    board_runs: runs.some((r) => obj(r).status === 'published'),
    incident_ack: !blockingIncident
      && (ackExercised || ackMechanismProven(s.incident_ack_mechanism)),
  };
}

export function frontendEvidence(source = {}) {
  const s = obj(source);
  const sections = arr(s.sections);
  const motion = obj(s.mobile_motion);
  const categories = arr(s.adopted_categories);
  const statuses = arr(s.adopted_statuses);
  const missingFields = arr(s.unavailable_missing_fields);
  const capturedMs = typeof motion.captured_at === 'string'
    ? Date.parse(motion.captured_at) : NaN;
  const nowMs = Date.now();
  return {
    // Exact section order only. The caller derives this from
    // visible containers and a bound featured renderer; a bare
    // section list with extra or reordered entries earns nothing.
    featured12_first: sections.length === 2
      && sections[0] === 'featured12'
      && sections[1] === 'adopted51'
      && s.featured_renderer_bound === true,
    // Scaffold alone never passes: exact categories in contract
    // order, lawful row statuses, at least one booked row, a
    // generation-bound board dated today in Nigerian time, and a
    // bound adopted renderer. Thin rows may ship empty or short;
    // an empty hand-made board has no booked row and fails here.
    adopted51_rows: s.adopted_rows === ADOPTED_CATEGORY_ROWS
      && categories.length === ADOPTED_CATEGORY_ROWS
      && categories.every((c, i) => c === ADOPTED_51_CATEGORIES[i])
      && statuses.length === ADOPTED_CATEGORY_ROWS
      && statuses.every((status) => ADOPTED_ROW_STATUSES.has(status))
      && statuses.includes('booked')
      && nonEmptyString(s.generation_id)
      && s.board_date === lagosDate(nowMs)
      && s.adopted_renderer_bound === true,
    // Booleans alone never pass: the device proof artefact must
    // carry its bound head, producer, source, record and content
    // hash, captured today in Nigerian time and not in the
    // future beyond a small clock skew.
    mobile_motion: motion.mobile_proven === true
      && motion.reduced_motion_respected === true
      && motion.motion_pause_exercised === true
      && nonEmptyString(motion.head)
      && nonEmptyString(motion.producer_id)
      && nonEmptyString(motion.source_id)
      && nonEmptyString(motion.record_id)
      && typeof motion.artefact_sha256 === 'string'
      && /^[0-9a-f]{64}$/.test(motion.artefact_sha256)
      && Number.isFinite(capturedMs)
      && capturedMs <= nowMs + 5 * 60 * 1000
      && lagosDate(capturedMs) === lagosDate(nowMs)
      && Number.isInteger(motion.viewport_width)
      && motion.viewport_width >= 240
      && motion.viewport_width <= 480,
    // Only the recorded explanation fields count, named inside
    // the exact unavailable note. A trivial invented field name
    // inside arbitrary text earns nothing.
    unavailable_verbatim: nonEmptyString(s.unavailable_text)
      && s.unavailable_text.includes(
        "Not publicly available in today's bundle:")
      && missingFields.length > 0
      && missingFields.every((m) => UNAVAILABLE_FIELDS.has(m)
        && s.unavailable_text.includes(m)),
  };
}

export function backendEvidence(source = {}) {
  const s = obj(source);
  const health = obj(s.health);
  const auth = obj(s.auth);
  const persistence = obj(s.persistence);
  return {
    // Health ok alone is a constant in the handler, and an identity
    // the caller injected into the server environment proves nothing.
    // It counts only when a bound-eligible artefact source reports
    // the expected commit from an independent operator record, build
    // binding is bound, the store mode is a named local mode, and
    // money movement is off. A direct caller-supplied expectation
    // never counts. A checkout-clean identity must also equal the
    // derived checkout head. Environment, dirty, invalid and
    // local-unversioned identities stay missing by name.
    api_health: health.status === 'ok'
      && health.build_binding === 'bound'
      && ['artefact-manifest', 'checkout-clean'].includes(health.build_source)
      && health.expected_build_source === 'operator-record'
      && nonEmptyString(health.build_id)
      && health.build_id === health.expected_build_id
      && (health.build_source !== 'checkout-clean'
        || health.build_id === health.checkout_head)
      && ['local-file', 'local-memory'].includes(health.database_mode)
      && health.money === false,
    // Session proof must show revocation after logout in an isolated
    // store, never a bare verified flag from real subscriber data.
    auth_session: auth.session_verified === true
      && auth.revoked_after_logout === true
      && auth.isolated_store === true,
    persistence: persistence.round_trip === true
      && persistence.reloaded_from_disk === true,
    // Pipeline counts only from verified booking receipts: every
    // booked code reconciled to a reload-exact receipt, never a
    // summary record asserting its own counts.
    board_pipeline: obj(s.pipeline).board_produced === true
      && obj(s.pipeline).booking_reload_exact === true
      && nonEmptyString(obj(s.pipeline).generation_id)
      && Number.isInteger(obj(s.pipeline).codes_booked)
      && obj(s.pipeline).codes_booked > 0
      && obj(s.pipeline).receipts_verified === obj(s.pipeline).codes_booked,
  };
}

export function dashboardEvidence(source = {}) {
  const s = obj(source);
  const history = arr(s.history_rows);
  return {
    tier_fence: obj(s.tier_fence).enforced === true, // rule-map: D36 effect=gate
    feeling_lucky_whatsapp_only: s.feeling_lucky_channel === 'whatsapp',
    history_rows: history.length > 0
      && history.every((r) => nonEmptyString(obj(r).kind)),
    settings: obj(s.settings).persisted === true,
    // Both fences must be observed: boardForTier views and the
    // createDashboard service itself. Either alone is not proof.
    featured12_tier_fence:
      obj(s.featured12).tier_fence_enforced === true // rule-map: D36 effect=gate
      && obj(s.featured12).service_fence_enforced === true, // rule-map: D36 effect=gate
  };
}

export function chatsEvidence(source = {}) {
  const s = obj(source);
  const order = arr(s.call_order);
  const numbers = arr(s.grounded_numbers);
  const quota = obj(s.quota); // rule-map: D36 effect=gate
  return {
    billing_before_model: order.indexOf('billing') >= 0
      && order.indexOf('model') > order.indexOf('billing'),
    grounded_numbers: numbers.length > 0
      && numbers.every((n) => Number.isFinite(obj(n).value)
        && nonEmptyString(obj(n).source)),
    personal_data_stripped_fallback:
      obj(s.personal_data).stripped === true
      && obj(s.personal_data).fallback_used === true,
    quota: Number.isInteger(quota.limit) && quota.limit > 0 // rule-map: D36 effect=cap
      && Number.isInteger(quota.used) && quota.used >= 0 // rule-map: D36 effect=cap
      && quota.used <= quota.limit, // rule-map: D36 effect=gate
  };
}

const PRODUCERS = {
  admin_god_mode: adminEvidence,
  frontend: frontendEvidence,
  backend: backendEvidence,
  user_dashboard: dashboardEvidence,
  user_chats: chatsEvidence,
};

// Derive the full evidence map from per-surface source artefacts.
// A missing source produces all-false evidence for that surface.
export function collectEvidence(sources = {}) {
  const s = obj(sources);
  return Object.fromEntries(
    PREPARED_SURFACES.map((name) => [name, PRODUCERS[name](s[name])]),
  );
}

// Internal judge only. It is deliberately not exported: production
// readiness must enter through preparedHeadsFromSources below, where
// evidence is derived from observed artefacts by the producers. A
// caller therefore cannot pass readiness by asserting bare booleans.
// Spend is a separate owner decision: local readiness alone never
// allows spend, so spend_allowed also requires exact approval.
function judgePreparedHeads(evidence = {}, options = {}) {
  const e = obj(evidence);
  const req = {
    admin_god_mode: ['owner_audit', 'step_up_5min', 'board_runs', 'incident_ack'],
    frontend: ['featured12_first', 'adopted51_rows', 'mobile_motion', 'unavailable_verbatim'],
    backend: ['api_health', 'auth_session', 'persistence', 'board_pipeline'],
    user_dashboard: ['tier_fence', 'feeling_lucky_whatsapp_only', 'history_rows', 'settings', 'featured12_tier_fence'], // rule-map: D36 effect=gate
    user_chats: ['billing_before_model', 'grounded_numbers', 'personal_data_stripped_fallback', 'quota'], // rule-map: D36 effect=gate
  };
  const surfaces = {};
  for (const name of PREPARED_SURFACES) {
    const missing = req[name].filter((k) => obj(e[name])[k] !== true); // rule-map: D36 effect=filter
    surfaces[name] = { ready: missing.length === 0, missing,
      status: missing.length === 0 ? 'ready_local' : 'not_ready' };
  }
  const ready = PREPARED_SURFACES.every((n) => surfaces[n].ready);
  const spendAllowed = ready && obj(options).owner_spend_approval === true;
  return { ready, spend_allowed: spendAllowed, surfaces,
    note: spendAllowed
      ? 'Local surfaces ready and owner approved spend.'
      : ready
        ? 'Local surfaces ready. Spend still needs owner approval.'
        : 'Not publicly available: missing local proof named per surface.' };
}

// Convenience entry: derive evidence from source artefacts, then judge.
export function preparedHeadsFromSources(sources = {}, options = {}) {
  return judgePreparedHeads(collectEvidence(sources), options);
}
