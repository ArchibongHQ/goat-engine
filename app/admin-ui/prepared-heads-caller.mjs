// Real Admin God Mode caller for the prepared-heads readiness contract.
// Purpose: derive admin evidence from the artefacts the admin server
// already owns (audit chain, board run history, incident queue and the
// step-up window) instead of caller-asserted booleans. Other surfaces
// stay missing and named until their own real callers land, so overall
// readiness and spend remain fail-closed here.
import {
  adminEvidence, preparedHeadsFromSources,
} from '../public-app/prepared-heads.mjs';

const arr = (v) => (Array.isArray(v) ? v : []);
const obj = (v) => (v && typeof v === 'object' && !Array.isArray(v) ? v : {});

// Map real admin artefacts onto the adminEvidence source shape.
// Owner audit proof needs the server-verified chain result plus a real
// owner action; sign-in and view entries alone never pass. Every
// incident status is carried, so an open incident fails by name while
// a clean queue can pass through the registered acknowledgement route
// mechanism the server passes in from its own route manifest.
// Acknowledgement proof comes only from who acknowledged and when,
// never from the status word alone, so an acknowledged row with no
// acknowledgement record still fails the allowlist in adminEvidence.
export function adminPreparedSource({
  auditEntries, auditChainVerified, boardRuns, incidents,
  incidentAckMechanism, stepUpWindowMs,
} = {}) {
  const mechanism = obj(incidentAckMechanism);
  return {
    audit_entries: arr(auditEntries)
      .filter((entry) => obj(entry).role === 'owner') // rule-map: D36 effect=filter
      .map((entry) => ({
        actor: obj(entry).actor, role: obj(entry).role,
        action: obj(entry).action,
      })),
    audit_chain_verified: auditChainVerified === true,
    step_up_minutes: Number.isFinite(stepUpWindowMs)
      ? stepUpWindowMs / 60000 : null,
    board_runs: arr(boardRuns).map((run) => ({ status: obj(run).status })),
    incidents: arr(incidents).map((incident) => ({
      status: obj(incident).status,
      acknowledged: nonEmpty(obj(incident).acknowledgedBy)
        || nonEmpty(obj(incident).acknowledgedAt),
    })),
    incident_ack_mechanism: {
      method: mechanism.method, path: mechanism.path,
      min_role: mechanism.minRole ?? mechanism.min_role,
      permission: mechanism.permission,
    },
  };
}

const nonEmpty = (v) => typeof v === 'string' && v.trim().length > 0; // rule-map: D36 effect=cap

// Judge the admin surface from real artefacts. The full prepared-heads
// verdict is returned so missing frontend, backend, dashboard and chat
// proof stays named; spend is never allowed from this caller alone.
export function adminPreparedHeads(artefacts = {}) {
  const source = adminPreparedSource(artefacts);
  const evidence = adminEvidence(source);
  const verdict = preparedHeadsFromSources({ admin_god_mode: source });
  return {
    ok: true,
    admin_god_mode: verdict.surfaces.admin_god_mode,
    evidence,
    ready: verdict.ready,
    spend_allowed: false,
    surfaces: verdict.surfaces,
    note: verdict.note,
  };
}
