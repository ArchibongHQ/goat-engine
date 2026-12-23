// PROD-032 and PROD-033 Paperclip dual mode proof quality review.
//
// The existing injectedPaperclipProof covers held by default,
// dispatch, duplicate refusal, one forbidden touch and Paperclip
// down. This harness adds the cases that proof missed, all against
// the fake client, named fake in every identifier it returns:
// authentication refusal, budget pause, pending approval, retry
// after an outage creating exactly one issue, every forbidden
// touch refusing before any issue exists, garbage driver config
// falling back to off, and status wording that never reads healthy
// when Paperclip is not configured, unknown or stale.
//
// Real provisioning and a real connection stay blocked. They need a
// hosting purchase and Peter approval, which this lane does not do.
import {
  createFakePaperclipClient, createPaperclipMappingStore,
  dispatchRepairViaPaperclip, buildPaperclipStatus,
  syncPaperclipWindow, injectedPaperclipProof,
  resolveDispatchDriver, PAPERCLIP_DEFAULT_DRIVER,
} from '../admin-ui/paperclip-dispatch.mjs';
import { FORBIDDEN_TOUCHES } from '../admin-ui/auto-repair-router.mjs';

const NOW = Date.parse('2026-12-23T12:00:00+01:00'); // Nigerian time.
const fakeEvent = (incidentId, extra = {}) => ({
  incidentId, trigger: 'dashboard_injected_failure',
  breakClass: 'presentation', action: 'fix_joining_plumbing',
  stage: 'report', affectedFixtureCount: 1, gateResult: 'failed',
  ...extra,
});
const ON = { driverConfig: { presentation: 'paperclip' }, now: NOW };

export async function runPaperclipProof() {
  const checks = {};
  const base = await injectedPaperclipProof();
  checks.existingFakeProofPasses = base.ok === true
    && base.defaultDriver === 'off' && base.issuesCreated === 1;
  checks.defaultDriverOff = PAPERCLIP_DEFAULT_DRIVER === 'off'
    && resolveDispatchDriver('presentation', {}) === 'off'
    && resolveDispatchDriver('presentation', { presentation: 'yes' }) === 'off'
    && resolveDispatchDriver('presentation', null) === 'off'
    && resolveDispatchDriver('unknown-class', { presentation: 'paperclip' }) === 'off';

  // Every forbidden touch refuses before the fake client is called.
  const guardClient = createFakePaperclipClient();
  let forbiddenRefused = 0;
  for (const touch of FORBIDDEN_TOUCHES) {
    const result = await dispatchRepairViaPaperclip(
      fakeEvent(`fake-forbidden-${touch}`, { touches: [touch] }),
      { client: guardClient,
        mappingStore: createPaperclipMappingStore(), ...ON });
    if (!result.ok && result.stage === 'refused_before_dispatch'
      && result.needsPeterApproval) forbiddenRefused += 1;
  }
  checks.everyForbiddenTouchRefusedBeforeDispatch =
    forbiddenRefused === FORBIDDEN_TOUCHES.length
    && guardClient.calls.length === 0;

  // Error injected modes. Each must fail closed with its own reason
  // and create no issue.
  const modeResults = {};
  for (const mode of ['down', 'auth_refused', 'budget_paused']) {
    const client = createFakePaperclipClient({ mode });
    const result = await dispatchRepairViaPaperclip(
      fakeEvent(`fake-mode-${mode}`),
      { client, mappingStore: createPaperclipMappingStore(), ...ON });
    modeResults[mode] = { ok: result.ok, stage: result.stage,
      error: result.error ?? null };
  }
  checks.downFailsClosed = modeResults.down.ok === false
    && modeResults.down.error === 'paperclip_unavailable';
  checks.authRefusedFailsClosed = modeResults.auth_refused.ok === false
    && modeResults.auth_refused.stage === 'auth_refused';
  checks.budgetPausedFailsClosed = modeResults.budget_paused.ok === false
    && modeResults.budget_paused.error === 'paperclip_budget_or_rate_paused';

  // Pending approval is dispatched but not approved. The status
  // must say so, never queued as if running.
  const pending = await dispatchRepairViaPaperclip(
    fakeEvent('fake-pending-approval'),
    { client: createFakePaperclipClient({ mode: 'pending_approval' }),
      mappingStore: createPaperclipMappingStore(), ...ON });
  checks.pendingApprovalNamed = pending.ok === true
    && pending.status === 'pending_approval'
    && String(pending.issueId).startsWith('fake-');

  // Retry after an outage: one issue total, not two.
  const retryStore = createPaperclipMappingStore();
  await dispatchRepairViaPaperclip(fakeEvent('fake-retry-after-down'),
    { client: createFakePaperclipClient({ mode: 'down' }),
      mappingStore: retryStore, ...ON });
  const retryClient = createFakePaperclipClient();
  const retry = await dispatchRepairViaPaperclip(
    fakeEvent('fake-retry-after-down'),
    { client: retryClient, mappingStore: retryStore, ...ON });
  const retryAgain = await dispatchRepairViaPaperclip(
    fakeEvent('fake-retry-after-down'),
    { client: retryClient, mappingStore: retryStore, ...ON });
  checks.retryCreatesExactlyOneFakeIssue = retry.ok === true
    && retryAgain.stage === 'duplicate_refused'
    && retryClient.calls.filter((c) => c.method === 'createIssue').length === 1;

  // Status wording: not configured, unknown and stale never read
  // available. Fresh read only sync may read available, and even
  // then dispatch stays disabled in the status record.
  const notConfigured = buildPaperclipStatus({ configured: false, now: NOW });
  const unknown = buildPaperclipStatus({ configured: true,
    dashboard: { ok: false, error: 'paperclip_unavailable' }, now: NOW });
  const stale = buildPaperclipStatus({ configured: true,
    dashboard: { ok: true, agents: 2, tasks: 1 },
    lastSyncAt: new Date(NOW - 3600000).toISOString(), now: NOW });
  const fresh = buildPaperclipStatus({ configured: true,
    dashboard: { ok: true, agents: 2, tasks: 1 },
    lastSyncAt: new Date(NOW - 60000).toISOString(), now: NOW });
  checks.statusNeverHealthyWithoutFreshProof =
    notConfigured.state === 'not_configured'
    && unknown.state === 'unknown' && stale.state === 'stale'
    && fresh.state === 'available' && fresh.dispatchEnabled === false
    && fresh.taskCreationDefault === 'off';

  // Sync with no client keeps mappings visible and stale.
  const syncStore = createPaperclipMappingStore();
  await dispatchRepairViaPaperclip(fakeEvent('fake-sync-window'),
    { client: createFakePaperclipClient(), mappingStore: syncStore, ...ON });
  const syncDown = await syncPaperclipWindow({
    client: createFakePaperclipClient({ mode: 'down' }),
    mappingStore: syncStore, now: NOW });
  checks.syncDownReadsUnknownWithStaleTasks =
    syncDown.state === 'unknown'
    && syncDown.tasks.length === 1
    && syncDown.tasks[0].freshness === 'stale';

  return { fake: true, checks, modeResults,
    forbiddenTouchesChecked: FORBIDDEN_TOUCHES.length,
    harnessOk: Object.values(checks).every(Boolean),
    realProvisioning: 'blocked: hosting purchase and Peter approval first',
    realConnection: 'blocked: no real Paperclip exists to connect to' };
}
