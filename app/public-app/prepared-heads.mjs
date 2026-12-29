// Prepared-head readiness contract for the local product surfaces.
// Purpose: one fail-closed view of Admin God Mode, frontend, backend,
// user dashboard and user chats before any domain, hosting or payment.
// Missing evidence is named, never invented as ready. Evidence is
// derived by the producer functions below from observed artefacts, so a
// caller cannot pass readiness by asserting bare booleans it invented.
export const PREPARED_SURFACES = Object.freeze([
  'admin_god_mode', 'frontend', 'backend', 'user_dashboard', 'user_chats',
]);
export const ADMIN_STEP_UP_MINUTES = 5;
export const ADOPTED_CATEGORY_ROWS = 51;

const obj = (v) => (v && typeof v === 'object' && !Array.isArray(v) ? v : {});
const arr = (v) => (Array.isArray(v) ? v : []);
const nonEmptyString = (v) => typeof v === 'string' && v.trim().length > 0;

// Evidence producers. Each takes observed artefacts from its surface
// owner and returns only exact booleans. Malformed or absent input
// yields false for that proof, never a pass.
export function adminEvidence(source = {}) {
  const s = obj(source);
  const audit = arr(s.audit_entries);
  const runs = arr(s.board_runs);
  const incidents = arr(s.incidents);
  return {
    owner_audit: audit.length > 0
      && audit.every((e) => nonEmptyString(obj(e).actor) && nonEmptyString(obj(e).action)),
    step_up_5min: s.step_up_minutes === ADMIN_STEP_UP_MINUTES,
    board_runs: runs.length > 0
      && runs.every((r) => nonEmptyString(obj(r).status)),
    incident_ack: incidents.length > 0
      && incidents.every((i) => obj(i).acknowledged === true),
  };
}

export function frontendEvidence(source = {}) {
  const s = obj(source);
  const sections = arr(s.sections);
  const motion = obj(s.mobile_motion);
  return {
    featured12_first: sections[0] === 'featured12'
      && sections.indexOf('adopted51') > 0,
    adopted51_rows: s.adopted_rows === ADOPTED_CATEGORY_ROWS,
    mobile_motion: motion.mobile_proven === true
      && motion.reduced_motion_respected === true,
    unavailable_verbatim: nonEmptyString(s.unavailable_text)
      && s.unavailable_text.includes('Not publicly available'),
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
    tier_fence: obj(s.tier_fence).enforced === true,
    feeling_lucky_whatsapp_only: s.feeling_lucky_channel === 'whatsapp',
    history_rows: history.length > 0
      && history.every((r) => nonEmptyString(obj(r).kind)),
    settings: obj(s.settings).persisted === true,
  };
}

export function chatsEvidence(source = {}) {
  const s = obj(source);
  const order = arr(s.call_order);
  const numbers = arr(s.grounded_numbers);
  const quota = obj(s.quota);
  return {
    billing_before_model: order.indexOf('billing') >= 0
      && order.indexOf('model') > order.indexOf('billing'),
    grounded_numbers: numbers.length > 0
      && numbers.every((n) => Number.isFinite(obj(n).value)
        && nonEmptyString(obj(n).source)),
    personal_data_stripped_fallback:
      obj(s.personal_data).stripped === true
      && obj(s.personal_data).fallback_used === true,
    quota: Number.isInteger(quota.limit) && quota.limit > 0
      && Number.isInteger(quota.used) && quota.used >= 0
      && quota.used <= quota.limit,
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
    user_dashboard: ['tier_fence', 'feeling_lucky_whatsapp_only', 'history_rows', 'settings'],
    user_chats: ['billing_before_model', 'grounded_numbers', 'personal_data_stripped_fallback', 'quota'],
  };
  const surfaces = {};
  for (const name of PREPARED_SURFACES) {
    const missing = req[name].filter((k) => obj(e[name])[k] !== true);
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
