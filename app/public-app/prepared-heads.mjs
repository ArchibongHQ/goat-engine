// Prepared-head readiness contract for the local product surfaces.
// Purpose: one fail-closed view of Admin God Mode, frontend, user
// dashboard and user chats before any domain, hosting or payment.
// Missing evidence is named, never invented as ready.
export const PREPARED_SURFACES = Object.freeze([
  'admin_god_mode', 'frontend', 'user_dashboard', 'user_chats',
]);
export const ADMIN_STEP_UP_MINUTES = 5;

const obj = (v) => (v && typeof v === 'object' && !Array.isArray(v) ? v : {});

// Inputs are evidence booleans from each surface owner. A surface is
// ready only when every required proof is exactly true.
export function preparedHeads(evidence = {}) {
  const e = obj(evidence);
  const req = {
    admin_god_mode: ['owner_audit', 'step_up_5min', 'board_runs', 'incident_ack'],
    frontend: ['featured12_first', 'adopted51_rows', 'mobile_motion', 'unavailable_verbatim'],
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
  return { ready, spend_allowed: ready, surfaces,
    note: ready ? 'Local surfaces ready. Spend still needs owner approval.'
      : 'Not publicly available: missing local proof named per surface.' };
}
