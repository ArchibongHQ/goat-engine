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
// Owner audit proof counts owner-role entries only. Fixed incidents are
// resolved, so they need no acknowledgement and are excluded; open or
// acknowledged incidents are the ones that must prove acknowledgement.
// No such incident means no acknowledgement proof, never an invented pass.
export function adminPreparedSource({
  auditEntries, boardRuns, incidents, stepUpWindowMs,
} = {}) {
  return {
    audit_entries: arr(auditEntries)
      .filter((entry) => obj(entry).role === 'owner')
      .map((entry) => ({ actor: obj(entry).actor, action: obj(entry).action })),
    step_up_minutes: Number.isFinite(stepUpWindowMs)
      ? stepUpWindowMs / 60000 : null,
    board_runs: arr(boardRuns).map((run) => ({ status: obj(run).status })),
    incidents: arr(incidents)
      .filter((incident) => ['open', 'acknowledged'].includes(obj(incident).status))
      .map((incident) => ({
        acknowledged: obj(incident).status === 'acknowledged',
      })),
  };
}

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
