// Combined owner-only closeout caller for the prepared-heads contract.
// Purpose: gather every surface source from its real caller in one
// place, judge once, and name every missing proof. Frontend and
// backend are observed by their real caller modules imported here;
// no injected observer function is accepted, so a hand-written
// fixture observer can never complete readiness. Artefacts (the
// loaded board, chats bundle, mobile proof and booking receipts)
// and expected bindings arrive from the owner closeout route, which
// loads artefacts from server state and bindings from the operator
// record. Spend is never allowed from readiness alone.
import { adminPreparedSource } from './prepared-heads-caller.mjs';
import {
  observeChatsSource,
} from '../chat-agent/src/prepared-heads-chats-caller.mjs';
import { observeBackendSource } from '../public-app/prepared-heads-backend-caller.mjs';
import { observeDashboardSource } from '../public-app/prepared-heads-dashboard-caller.mjs';
import { observeFrontendSource } from '../public-app/prepared-heads-frontend-caller.mjs';
import { preparedHeadsFromSources } from '../public-app/prepared-heads.mjs';

const obj = (v) => (v && typeof v === 'object' && !Array.isArray(v) ? v : {});

// Run one real surface observer, failing closed by name when it
// throws or returns no source object. The observer is always the
// module imported above, never a caller-supplied function.
async function observeReal(observe) {
  try {
    const observed = obj(await observe());
    return {
      source: obj(observed.source),
      checks: obj(observed.checks),
      binding: observed.board_binding || observed.bundle_binding
        || observed.mobile_binding || null,
      observer: 'ran',
    };
  } catch {
    return { source: {}, checks: {}, binding: null, observer: 'failed' };
  }
}

// Gather all five surfaces and return the single combined verdict.
// Inputs: admin artefacts, chats bundle plus expected binding, the
// loaded board plus expected board binding, the mobile proof
// artefact plus its expected head, producer and source, booking
// receipts for the pipeline, and the exact owner spend approval
// flag. One loaded board feeds dashboard, frontend and the backend
// pipeline, so the surfaces judge the same artefact. Output carries
// per-surface verdicts, missing proof by name, observer status,
// checks and binding records; spend_allowed stays false without
// exact approval, and ok mirrors ready so a careless consumer
// cannot read a not-ready verdict as success.
export async function combinedCloseoutPreparedHeads({
  admin = {}, chats = {}, dashboard = {}, frontend = {},
  backend = {}, ownerSpendApproval = false,
} = {}) {
  const board = frontend.board || dashboard.board || null;
  const expectedBoard = frontend.expectedBoard
    || dashboard.expectedBoard || null;
  const nowMs = Number.isFinite(frontend.nowMs) ? frontend.nowMs
    : Number.isFinite(dashboard.nowMs) ? dashboard.nowMs : Date.now();
  // Admin artefacts are wrapped like every other surface: a throw
  // while reading server state names admin missing with observer
  // failed instead of rejecting the combined call, so the owner // rule-map: D36 effect=gate
  // route still returns a verdict and writes its audit entry.
  const adminObserved = await observeReal(
    () => ({ source: adminPreparedSource(admin) }));
  const chatsObserved = await observeReal(() => observeChatsSource(chats));
  const dashboardObserved = await observeReal(() => observeDashboardSource({
    ...dashboard, board, expectedBoard, nowMs,
  }));
  const frontendObserved = await observeReal(() => observeFrontendSource({
    board,
    expectedBoard,
    mobileProof: frontend.mobileProof || null,
    expectedHead: frontend.expectedHead || null,
    expectedMobileProducer: frontend.expectedMobileProducer || null,
    expectedMobileSource: frontend.expectedMobileSource || null,
    nowMs,
  }));
  // The pipeline always judges the one loaded board with the loaded
  // receipts and the expected board generation. A caller-supplied
  // pipelineArtefacts bundle is never read, so the backend cannot
  // prove its pipeline against a different board than dashboard
  // and frontend judged.
  const backendObserved = await observeReal(() => observeBackendSource({
    pipelineArtefacts: {
      board,
      receipts: backend.receipts || [],
      expected_generation_id: expectedBoard?.generation_id || null,
    },
    now: () => nowMs,
  }));
  const verdict = preparedHeadsFromSources({
    admin_god_mode: adminObserved.source,
    frontend: frontendObserved.source,
    backend: backendObserved.source,
    user_dashboard: dashboardObserved.source,
    user_chats: chatsObserved.source,
  }, { owner_spend_approval: ownerSpendApproval === true });
  return {
    ok: verdict.ready,
    ready: verdict.ready,
    spend_allowed: verdict.spend_allowed,
    surfaces: verdict.surfaces,
    missing: Object.fromEntries(Object.entries(verdict.surfaces)
      .map(([name, surface]) => [name, surface.missing])),
    observers: {
      admin: adminObserved.observer,
      chats: chatsObserved.observer,
      dashboard: dashboardObserved.observer,
      frontend: frontendObserved.observer,
      backend: backendObserved.observer,
    },
    checks: {
      admin: adminObserved.checks,
      chats: chatsObserved.checks,
      dashboard: dashboardObserved.checks,
      frontend: frontendObserved.checks,
      backend: backendObserved.checks,
    },
    bindings: {
      chats: chatsObserved.binding,
      dashboard: dashboardObserved.binding,
      frontend: frontendObserved.binding,
    },
    note: verdict.note,
  };
}
