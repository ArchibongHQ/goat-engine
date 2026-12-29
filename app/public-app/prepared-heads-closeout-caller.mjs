// Combined owner-only closeout caller for the prepared-heads contract.
// Purpose: gather every surface source from its real caller in one
// place, judge once, and name every missing proof. Admin artefacts,
// the chats bundle binding and the dashboard board binding are supplied
// by the closeout operator from independent records, never echoed from
// the artefacts themselves. Frontend and backend enter only through
// injected observer functions from their own caller lanes; without an
// observer those surfaces stay missing by name. Spend is never allowed
// from readiness alone.
import { adminPreparedSource } from '../admin-ui/prepared-heads-caller.mjs';
import {
  observeChatsSource,
} from '../chat-agent/src/prepared-heads-chats-caller.mjs';
import { observeDashboardSource } from './prepared-heads-dashboard-caller.mjs';
import { preparedHeadsFromSources } from './prepared-heads.mjs';

const obj = (v) => (v && typeof v === 'object' && !Array.isArray(v) ? v : {});

// Run an injected surface observer, failing closed by name when it is
// absent, throws, or returns no source object.
async function observeInjected(observer, options) {
  if (typeof observer !== 'function') {
    return { source: {}, checks: {}, observer: 'missing' };
  }
  try {
    const observed = obj(await observer(options));
    return {
      source: obj(observed.source),
      checks: obj(observed.checks),
      observer: 'ran',
    };
  } catch {
    return { source: {}, checks: {}, observer: 'failed' };
  }
}

// Gather all five surfaces and return the single combined verdict.
// Inputs: admin artefacts, chats bundle plus expected binding,
// dashboard board plus expected binding, optional frontend/backend
// observers, and the exact owner spend approval flag. Output carries
// per-surface verdicts, missing proof by name, observer status and the
// binding records; spend_allowed stays false without exact approval.
export async function combinedCloseoutPreparedHeads({
  admin = {}, chats = {}, dashboard = {},
  observeFrontend = null, observeBackend = null,
  frontendOptions = {}, backendOptions = {},
  ownerSpendApproval = false,
} = {}) {
  const adminSource = adminPreparedSource(admin);
  const chatsObserved = await observeChatsSource(chats);
  const dashboardObserved = observeDashboardSource(dashboard);
  const frontendObserved = await observeInjected(
    observeFrontend, frontendOptions);
  const backendObserved = await observeInjected(
    observeBackend, backendOptions);
  const verdict = preparedHeadsFromSources({
    admin_god_mode: adminSource,
    frontend: frontendObserved.source,
    backend: backendObserved.source,
    user_dashboard: dashboardObserved.source,
    user_chats: chatsObserved.source,
  }, { owner_spend_approval: ownerSpendApproval === true });
  return {
    ok: true,
    ready: verdict.ready,
    spend_allowed: verdict.spend_allowed,
    surfaces: verdict.surfaces,
    missing: Object.fromEntries(Object.entries(verdict.surfaces)
      .map(([name, surface]) => [name, surface.missing])),
    observers: {
      frontend: frontendObserved.observer,
      backend: backendObserved.observer,
    },
    checks: {
      chats: chatsObserved.checks,
      dashboard: dashboardObserved.checks,
      frontend: frontendObserved.checks,
      backend: backendObserved.checks,
    },
    bindings: {
      chats: chatsObserved.bundle_binding,
      dashboard: dashboardObserved.board_binding,
    },
    note: verdict.note,
  };
}
