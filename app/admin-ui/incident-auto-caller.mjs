// Incident auto-caller and repair dispatcher for God Mode.
//
// The gap this closes: the auto-repair router knew every trigger,
// severity, break class and forbidden touch, but nothing called it
// when a break actually happened. An operator had to notice and
// press a button. Now detectors read the joined operations records
// and raise incident events by themselves into one durable serial
// queue, and the dispatcher forms one task per incident.
//
// Dual mode, one dispatcher that never stops. Detection, queueing
// and forming tasks continue in both modes. Standalone, the
// existing Herdr worker and reviewer build executes the task.
// Connected, the dispatcher keeps passing each formed task to the
// Paperclip Chief Executive Officer through the handover seam to
// execute and manage. One execution lease per task prevents double
// execution. The Chief Executive Officer holds full scope inside
// the Herdr and repair subsystem, and the tools themselves still
// refuse forbidden touches and stop boundary, money, credential
// and standing rule matters for Peter. Runtime choice belongs to
// Paperclip, so nothing here names an agent program as the answer.
//
// Peter approved building the Model Context Protocol server and
// dual-mode handover against a fake Paperclip on 23 December 2026.
// The fake is proof only. Standalone stays the default until real
// Paperclip is provisioned, connects, and handover proof passes
// live. Connected mode without an injected seam still queues
// honestly with a named seam state and never fakes a handover.
//
// Failback follows Peter's decision. On disconnect, new and
// unacknowledged tasks fail back to standalone execution after
// five minutes without heartbeat. Board blocking tasks escalate
// to Peter on Slack at two minutes. Acknowledged in-flight tasks
// read unknown rather than being yanked back mid-flight.
import { createHash, randomUUID } from 'node:crypto';
import { assignRepair, TRIGGERS } from './auto-repair-router.mjs';
import { dispatchRepairViaHerdr } from './herdr-agents.mjs';
import { loadControlsFile, saveControlsFile } from './controls-store.mjs';

export const DETECTOR_TRIGGERS = Object.freeze([
  'withheld_board', 'preflight_failure', 'health_port_failure',
  'sequencer_death', 'gate_failure', 'booking_journal_mismatch',
  'delivery_receipt_missing', 'acquisition_coverage_collapse',
  'vendor_error_spike', 'model_cap_or_timeout', 'scoring_anomaly',
]);

export const FAILBACK_ESCALATE_MS = 2 * 60000;
export const FAILBACK_MS = 5 * 60000;
const DISPATCH_RETRY_MS = 5 * 60000;
const TERMINAL = ['done', 'failed', 'refused'];

const text = (value, limit = 240) => (typeof value === 'string'
  ? value.trim().slice(0, limit) || null : null);
const refs = (value) => (Array.isArray(value) ? value : [value])
  .map((ref) => text(ref, 200)).filter(Boolean).slice(0, 8);
const fingerprint = (parts) => createHash('sha256')
  .update(parts.join('|')).digest('hex').slice(0, 24);

function event(trigger, target, task, evidenceRefs, extra = {}) {
  const cleanRefs = refs(evidenceRefs);
  return {
    trigger, target, task,
    touches: Array.isArray(extra.touches) ? extra.touches : [],
    action: extra.action ?? null,
    evidenceRefs: cleanRefs,
    idempotencyKey: extra.idempotencyKey
      || `${trigger}:${fingerprint([trigger, target, ...cleanRefs,
        extra.fingerprintSeed || ''])}`,
  };
}

// Pure detectors over a joined snapshot. A missing source raises
// nothing: unknown is never dressed up as a break, and a healthy
// reading raises nothing either. Evidence travels by reference
// only. No slip code, pick, identity or secret enters a task.
export function detectIncidents(snapshot = {}) {
  const events = [];
  const s = snapshot || {};
  if (s.withheld?.open) {
    const date = text(s.withheld.date, 32) || 'today';
    const causes = refs(s.withheld.causes).join(', ') || 'named gate failure';
    events.push(event('withheld_board', `board-${date}`,
      `Board for ${date} is withheld (${causes}). Fix the named gate `
      + 'at cause, then rerun without double booking.',
      s.withheld.ref || `withheld_${date}.json`,
      { fingerprintSeed: causes }));
  }
  if (s.preflight && s.preflight.ok === false) {
    events.push(event('preflight_failure', 'board-preflight',
      'Board preflight failed. Fix the named preflight cause, then rerun.',
      s.preflight.ref || 'preflight'));
  }
  for (const port of Array.isArray(s.healthPorts) ? s.healthPorts : []) {
    if (port && port.ok === false) {
      events.push(event('health_port_failure', `health-port-${port.port}`,
        `Health port ${port.port} is not answering. Restore the `
        + 'service and prove health before the next board step.',
        port.ref || `health:${port.port}`,
        { action: 'restart' }));
    }
  }
  if (s.sequencer && s.sequencer.alive === false) {
    events.push(event('sequencer_death', 'board-sequencer',
      'The board sequencer is dead. Restart it and prove the queue '
      + 'resumes in named order with no double booking.',
      s.sequencer.ref || 'sequencer-heartbeat', { action: 'restart' }));
  }
  if (s.gate && s.gate.passed === false) {
    const failed = refs(s.gate.failedChecks).join(', ') || 'named check';
    events.push(event('gate_failure', 'board-gate',
      `Board gate failed (${failed}). Fix the cause, add the `
      + 'regression test, and rerun the exact head gate.',
      s.gate.ref || 'checklist.json', { fingerprintSeed: failed }));
  }
  if (s.bookingJournal?.mismatch) {
    events.push(event('booking_journal_mismatch', 'booking-journal',
      'Booking journal does not match the booked slips. Reconcile '
      + 'from the journal by market name, specifier and outcome. '
      + 'Never book twice to make the numbers agree.',
      s.bookingJournal.ref || 'booking-journal'));
  }
  const delivery = s.delivery;
  if (delivery && Number.isFinite(delivery.expected)
    && Number.isFinite(delivery.receipts)
    && delivery.receipts < delivery.expected) {
    events.push(event('delivery_receipt_missing', 'board-delivery',
      `Delivery receipts are missing: ${delivery.receipts} of `
      + `${delivery.expected} recorded. Prove each send from its `
      + 'receipt, resend only what never landed, never duplicate.',
      delivery.missingRefs?.length ? delivery.missingRefs : 'delivery-ledger',
      { fingerprintSeed: `${delivery.receipts}/${delivery.expected}` }));
  }
  const coverage = s.coverage;
  if (coverage && Number.isFinite(coverage.share)
    && Number.isFinite(coverage.floor) && coverage.share < coverage.floor) {
    events.push(event('acquisition_coverage_collapse', 'fixture-coverage',
      `Fixture coverage collapsed to ${coverage.share} against the `
      + `${coverage.floor} floor. Find which source went dead and `
      + 'restore it. Never pad the pool to hide the gap.',
      coverage.ref || 'coverage',
      { fingerprintSeed: String(coverage.share) }));
  }
  const vendor = s.vendor;
  if (vendor && Number.isFinite(vendor.errors)
    && Number.isFinite(vendor.threshold) && vendor.errors > vendor.threshold) {
    events.push(event('vendor_error_spike', text(vendor.name, 80) || 'vendor',
      `Vendor errors spiked to ${vendor.errors} over the `
      + `${vendor.threshold} threshold. Name the failing route and `
      + 'restore it or fall back honestly.',
      vendor.ref || 'vendor-health',
      { fingerprintSeed: String(vendor.errors) }));
  }
  if (s.model && (s.model.capped || s.model.timedOut)) {
    events.push(event('model_cap_or_timeout', 'model-route',
      'A model route hit its cap or timed out. Fall back by the '
      + 'approved route table and name the fallback in the record.',
      s.model.ref || 'model-receipts',
      { fingerprintSeed: s.model.capped ? 'capped' : 'timeout' }));
  }
  if (s.scoring?.anomaly) {
    events.push(event('scoring_anomaly', 'board-scoring',
      'Scoring anomaly: ' + (text(s.scoring.detail, 200)
        || 'settled results disagree with claimed confidence')
      + '. Check the settled record first, then the scoring join. '
      + 'Never rewrite '
      + 'a settled result to make the numbers agree.',
      s.scoring.ref || 'scoring',
      { fingerprintSeed: text(s.scoring.detail, 120) || 'anomaly' }));
  }
  return events;
}

// Durable serial queue. Same atomic whole-file replace as the
// other admin stores. A corrupt file blocks mutation and reads
// corrupt in health. It never resets to an empty queue, because
// an empty queue would hide a break already detected.
export function createIncidentQueueStore({ path = null,
  now = () => Date.now(), initialState = null, onChange = null,
  snapshotStatus = null } = {}) {
  // Snapshot backing works as in the agent repair store: load once
  // through the seam, mark dirty on mutation, corrupt blocks all.
  const snapshotBacked = typeof onChange === 'function';
  const loaded = snapshotBacked ? { status: 'empty', data: null }
    : loadControlsFile(path);
  let status = snapshotBacked ? (snapshotStatus || 'snapshot')
    : loaded.status;
  let data = { version: 1, seq: 0, queue: [] };
  const valid = (value) => value && value.version === 1
    && Number.isSafeInteger(value.seq) && value.seq >= 0
    && value.seq < Number.MAX_SAFE_INTEGER
    && Array.isArray(value.queue)
    && value.queue.every((item) => item && typeof item.id === 'string'
      && item.id && typeof item.idempotencyKey === 'string'
      && item.idempotencyKey)
    && new Set(value.queue.map((item) => item.id)).size
      === value.queue.length
    && new Set(value.queue.map((item) => item.idempotencyKey)).size
      === value.queue.length
    && value.seq >= value.queue.reduce((max, item) => Math.max(max,
      item.id.startsWith('incident-')
        ? (Number.isSafeInteger(
          Number(item.id.slice('incident-'.length)))
          ? Number(item.id.slice('incident-'.length)) : Infinity)
        : 0), 0);
  const initial = snapshotBacked ? initialState : loaded.data;
  if (initial) {
    if (valid(initial)) data = structuredClone(initial);
    else status = 'corrupt';
  }
  const persist = () => {
    if (status === 'corrupt') throw new Error('incident queue store is corrupt');
    if (snapshotBacked) {
      onChange(structuredClone({ ...data,
        updatedAt: new Date(now()).toISOString() }));
      return;
    }
    if (!path) return;
    saveControlsFile(path, { ...data,
      updatedAt: new Date(now()).toISOString() });
  };
  const mutate = (change) => {
    if (status === 'corrupt') throw new Error('incident queue store is corrupt');
    const before = structuredClone(data);
    const result = change();
    try { persist(); } catch (error) { data = before; throw error; }
    return structuredClone(result);
  };
  const stamp = () => new Date(now()).toISOString();
  return {
    get status() { return status; },
    snapshot() { return structuredClone(data); },
    queue() { return structuredClone(data.queue); },
    enqueue(input = {}) {
      return mutate(() => {
        const existing = data.queue.find(
          (item) => item.idempotencyKey === input.idempotencyKey);
        if (existing) return { item: existing, duplicate: true };
        // One step of headroom: minting at the bound would commit
        // a sequence the loader itself reads as corrupt on restart.
        if (data.seq >= Number.MAX_SAFE_INTEGER - 1) {
          throw new Error('incident queue sequence exhausted');
        }
        const at = stamp();
        const item = {
          id: `incident-${++data.seq}`,
          idempotencyKey: text(input.idempotencyKey, 200),
          trigger: text(input.trigger, 80),
          target: text(input.target, 160),
          task: text(input.task, 1000),
          touches: Array.isArray(input.touches)
            ? input.touches.map((t) => text(t, 80)).filter(Boolean) : [],
          action: text(input.action, 80),
          severity: text(input.severity, 80),
          breakClass: text(input.breakClass, 80),
          mode: text(input.mode, 40),
          executor: text(input.executor, 80),
          leaseState: text(input.leaseState, 80),
          evidenceRefs: refs(input.evidenceRefs),
          state: text(input.state, 40) || 'queued',
          seamState: text(input.seamState, 80),
          needsPeterApproval: Boolean(input.needsPeterApproval),
          refusedTouch: text(input.refusedTouch, 80),
          lease: input.lease ? structuredClone(input.lease) : null,
          attempts: 0,
          dispatchError: null,
          nextRetryAt: null,
          escalatedAt: null,
          outcome: null,
          createdAt: at,
          updatedAt: at,
        };
        data.queue.push(item);
        data.queue = data.queue.slice(-200);
        return { item, duplicate: false };
      });
    },
    update(id, patch = {}) {
      return mutate(() => {
        const item = data.queue.find((row) => row.id === id);
        if (!item) return null;
        for (const key of ['state', 'seamState', 'dispatchError',
          'nextRetryAt', 'escalatedAt', 'outcome', 'refusedTouch',
          'mode', 'executor', 'leaseState']) {
          if (patch[key] !== undefined) item[key] = patch[key];
        }
        if (patch.lease !== undefined) {
          item.lease = patch.lease ? structuredClone(patch.lease) : null;
        }
        if (patch.attempts !== undefined) item.attempts = patch.attempts;
        if (patch.needsPeterApproval !== undefined) {
          item.needsPeterApproval = Boolean(patch.needsPeterApproval);
        }
        item.updatedAt = stamp();
        return item;
      });
    },
  };
}

export function createIncidentDispatcher({
  store, auditStore = null, notify = null, herdrClient = null,
  paperclipHandover = null, mode = 'standalone', cwd = null,
  claimBarrier = null,
  now = () => Date.now(),
} = {}) {
  if (!store) throw new Error('incident dispatcher needs a queue store');
  let currentMode = mode === 'paperclip_connected'
    ? 'paperclip_connected' : 'standalone';
  let lastHeartbeatAt = null;
  const iso = (at = now()) => new Date(at).toISOString();
  const audit = (action, item, detail = {}) => auditStore?.append?.({
    at: iso(), actor: 'incident-auto-caller', role: 'system', action,
    target: item?.target || item?.trigger || 'incident-queue',
    reason: 'Incident auto-caller step recorded for God Mode.',
    detail: { queueId: item?.id || null, trigger: item?.trigger || null,
      severity: item?.severity || null, mode: currentMode, ...detail },
  });
  // Durable claim barrier. The dispatched transition must commit
  // before Herdr or the Paperclip handover is called, or a crash
  // resurrects the incident as queued and dispatch repeats. A
  // failed commit refuses the external call and requeues honestly.
  const claimDurably = async (item) => {
    if (typeof claimBarrier !== 'function') return true;
    try {
      await claimBarrier(item);
      return true;
    } catch {
      store.update(item.id, { state: 'queued', lease: null,
        seamState: 'claim_commit_failed',
        dispatchError: 'incident_claim_commit_failed',
        nextRetryAt: iso(now() + DISPATCH_RETRY_MS) });
      audit('incident.claim_commit_failed', item, {});
      return false;
    }
  };
  // Slack truth from the router record. Delivered means a receipt
  // exists. A dead letter, a quiet-hours hold, a disabled route, and
  // an unwired channel each read by their own name, never delivered.
  const slack = async (kind, item, summary) => {
    if (typeof notify !== 'function') {
      return { delivered: false, state: 'dead_letter_or_unwired' };
    }
    try {
      const result = await notify({ channel: 'slack', section: 'agents', kind,
        severity: item?.severity || 'degraded_quality', summary,
        soundSection: 'agents' });
      if (result?.quietHoursHeld) {
        return { delivered: false, state: 'quiet_hours_held' };
      }
      const sent = result?.receipts || result?.sent || null;
      if (Array.isArray(sent)) {
        return sent.some((entry) => entry.state === 'delivered')
          ? { delivered: true, state: 'delivered' }
          : { delivered: false, state: 'dead_letter_or_unwired' };
      }
      if (result?.deduplicated) {
        return { delivered: false, state: 'deduplicated_existing_alert' };
      }
      return result?.ok === false || result?.delivered === false
        ? { delivered: false, state: 'dead_letter_or_unwired' }
        : { delivered: true, state: 'handed_to_router' };
    } catch {
      return { delivered: false, state: 'dead_letter_or_unwired' };
    }
  };
  const waiting = () => store.queue()
    .filter((item) => !TERMINAL.includes(item.state));
  // Unknown work may still be executing with its holder, so it is
  // never redispatched. It does not block new work either: after
  // failback the dispatcher keeps passing new tasks to execution.
  const activeHead = () => waiting().find((item) =>
    ['dispatched', 'acknowledged'].includes(item.state)) || null;

  async function raise(input = {}, { source = 'detector' } = {}) {
    const assignment = assignRepair(input, {
      mode: currentMode === 'paperclip_connected'
        ? 'connected' : 'standalone' });
    const severity = assignment.severity
      || TRIGGERS[input.trigger]?.severity || 'degraded_quality';
    const { item, duplicate } = store.enqueue({
      ...input, severity,
      idempotencyKey: input.idempotencyKey
        || `${input.trigger}:${fingerprint([input.trigger || '',
          input.target || '', input.task || '',
          ...(input.touches || [])])}`,
      breakClass: assignment.breakClass || input.breakClass || null,
      mode: assignment.mode || 'standalone',
      executor: assignment.executor || assignment.owner || null,
      leaseState: assignment.mode === 'connected'
        ? 'awaiting_ceo_acknowledgement' : 'leased',
      state: assignment.ok ? 'queued' : 'refused',
      needsPeterApproval: !assignment.ok,
      refusedTouch: assignment.refusedTouch || null,
    });
    if (duplicate) {
      audit('incident.duplicate_suppressed', item, { source });
      return { ok: assignment.ok, item, duplicate: true, assignment };
    }
    audit('incident.raised', item, { source,
      evidenceRefs: item.evidenceRefs });
    if (!assignment.ok) {
      audit('incident.refused', item, { error: assignment.error,
        refusedTouch: assignment.refusedTouch || null });
      await slack('incident_refused_peter', item,
        'A repair was refused before dispatch and waits for Peter.');
      return { ok: false, item, duplicate: false, assignment };
    }
    audit('incident.queued', item, { source });
    return { ok: true, item, duplicate: false, assignment };
  }

  async function dispatchItem(item) {
    const lease = { id: `lease-${randomUUID()}`, holder: null,
      acquiredAt: iso(), heartbeatAt: iso(), acknowledgedAt: null };
    if (currentMode === 'paperclip_connected') {
      if (typeof paperclipHandover !== 'function') {
        if (item.seamState !== 'paperclip_seam_pending_peter_answer') {
          store.update(item.id, {
            seamState: 'paperclip_seam_pending_peter_answer' });
          audit('incident.handover_pending', item,
            { seamState: 'paperclip_seam_pending_peter_answer' });
        }
        return store.queue().find((row) => row.id === item.id);
      }
      lease.holder = 'paperclip-ceo';
      store.update(item.id, { state: 'dispatched', lease,
        seamState: 'handover_in_flight' });
      if (!await claimDurably(item)) {
        return store.queue().find((row) => row.id === item.id);
      }
      audit('incident.handover_started', item, { leaseId: lease.id });
      let ack = null;
      try {
        ack = await paperclipHandover({
          id: item.id, trigger: item.trigger, target: item.target,
          task: item.task, touches: item.touches,
          severity: item.severity, breakClass: item.breakClass,
          evidenceRefs: item.evidenceRefs, leaseId: lease.id,
        });
      } catch (error) {
        ack = { ok: false, error: String(error?.message || error) };
      }
      if (ack?.ok) {
        lease.acknowledgedAt = iso();
        const updated = store.update(item.id, { state: 'acknowledged',
          lease, seamState: 'acknowledged_by_ceo',
          dispatchError: null });
        audit('incident.handover_acknowledged', updated,
          { leaseId: lease.id, ackId: text(ack.ackId, 120) });
        await slack('incident_handed_to_ceo', updated,
          'An incident task was handed to the Paperclip Chief '
          + 'Executive Officer to execute.');
        return updated;
      }
      const updated = store.update(item.id, { state: 'queued',
        lease: null, seamState: 'handover_unacknowledged',
        dispatchError: text(ack?.error, 200) || 'handover_unacknowledged',
        attempts: item.attempts + 1,
        nextRetryAt: iso(now() + DISPATCH_RETRY_MS) });
      audit('incident.handover_unacknowledged', updated,
        { leaseId: lease.id, error: updated.dispatchError });
      return updated;
    }
    lease.holder = 'standalone-herdr';
    store.update(item.id, { state: 'dispatched', lease,
      seamState: 'standalone' });
    if (!await claimDurably(item)) {
      return store.queue().find((row) => row.id === item.id);
    }
    const result = await dispatchRepairViaHerdr(
      { trigger: item.trigger, target: item.target, task: item.task,
        touches: item.touches, action: item.action,
        breakClass: item.breakClass, severity: item.severity },
      { client: herdrClient, auditStore, cwd, now: now(),
        notify: async (note) => slack('incident_dispatched', item,
          note.summary || 'Repair dispatched to the standalone '
          + 'worker and reviewer.') });
    if (result.ok) {
      lease.acknowledgedAt = iso();
      const updated = store.update(item.id, { state: 'dispatched',
        lease, dispatchError: null,
        outcome: `worker:${result.workerName || 'deterministic'}`
          + ` reviewer:${result.reviewerName || 'none'}` });
      audit('incident.dispatched', updated, { leaseId: lease.id,
        workerName: result.workerName || null,
        reviewerName: result.reviewerName || null });
      return updated;
    }
    const updated = store.update(item.id, { state: 'queued',
      lease: null, dispatchError: text(result.error, 200)
        || 'dispatch_failed',
      attempts: item.attempts + 1,
      nextRetryAt: iso(now() + DISPATCH_RETRY_MS) });
    audit('incident.dispatch_failed', updated,
      { leaseId: lease.id, error: updated.dispatchError,
        stage: result.stage || null });
    return updated;
  }

  // Serial discipline: one active execution at a time, in queue
  // order. A head waiting out its retry backoff holds the line
  // honestly instead of later work jumping past a board break.
  async function dispatchQueued() {
    if (activeHead()) return { dispatched: null, reason: 'active_head' };
    const head = waiting().find((item) => item.state === 'queued');
    if (!head) return { dispatched: null, reason: 'queue_empty' };
    if (head.nextRetryAt && Date.parse(head.nextRetryAt) > now()) {
      return { dispatched: null, reason: 'retry_backoff', item: head };
    }
    const item = await dispatchItem(head);
    return { dispatched: item };
  }

  async function sweep(snapshot = {}) {
    const raised = [];
    for (const detected of detectIncidents(snapshot)) {
      raised.push(await raise(detected, { source: 'detector' }));
    }
    const dispatch = await dispatchQueued();
    const queue = store.queue();
    for (const entry of raised) {
      entry.item = queue.find((row) => row.id === entry.item.id)
        || entry.item;
    }
    return { raised, dispatch, queue, mode: currentMode };
  }

  async function recordOutcome(id, { ok, error = null } = {}) {
    const item = store.queue().find((row) => row.id === id);
    if (!item) return { ok: false, error: 'incident_not_found' };
    const updated = store.update(id, {
      state: ok ? 'done' : 'failed',
      outcome: ok ? 'repair_proven' : text(error, 200) || 'repair_failed',
      lease: item.lease ? { ...item.lease, releasedAt: iso() } : null,
    });
    audit(ok ? 'incident.outcome_done' : 'incident.outcome_failed',
      updated, { outcome: updated.outcome });
    await slack(ok ? 'incident_done' : 'incident_failed', updated,
      ok ? 'An incident repair finished with proof recorded.'
        : 'An incident repair failed and is named in the queue.');
    const dispatch = await dispatchQueued();
    return { ok: true, item: updated, dispatch };
  }

  // Restart recovery. Acknowledged and dispatched work both read
  // unknown because the executor may already hold it: the claim
  // commits before the external call, but acknowledgement is
  // recorded only after that call returns, so a crash in between
  // leaves dispatched work with no acknowledgement time that may
  // already be executing. Requeueing it would dispatch the same
  // external work twice. Unknown work is never redispatched and
  // does not block new queued work behind it.
  async function recover({ dispatchWork = true } = {}) {
    const requeued = [];
    const unknown = [];
    for (const item of store.queue()) {
      if (['acknowledged', 'dispatched'].includes(item.state)) {
        store.update(item.id, { state: 'unknown',
          seamState: 'unknown_after_restart' });
        audit('incident.recovered_unknown', item, {});
        unknown.push(item.id);
      }
    }
    const dispatch = dispatchWork ? await dispatchQueued() : null;
    return { requeued, unknown, dispatch, queue: store.queue() };
  }

  async function tick() {
    const result = { escalated: [], failedBack: false, mode: currentMode };
    if (currentMode !== 'paperclip_connected' || !lastHeartbeatAt) {
      return result;
    }
    const silentMs = now() - lastHeartbeatAt;
    if (silentMs >= FAILBACK_ESCALATE_MS) {
      for (const item of waiting()) {
        if (item.severity === 'board_blocking' && !item.escalatedAt
          && item.state !== 'acknowledged') {
          const updated = store.update(item.id, { escalatedAt: iso() });
          const slackResult = await slack(
            'paperclip_failback_escalation', updated,
            'Paperclip heartbeat is silent and a board blocking '
            + 'task is waiting. Peter can force the flip now.');
          audit('incident.failback_escalated', updated,
            { silentMs, slackDelivered: slackResult.delivered,
              slackState: slackResult.state });
          result.escalated.push(item.id);
        }
      }
    }
    if (silentMs >= FAILBACK_MS) {
      currentMode = 'standalone';
      result.failedBack = true;
      result.mode = currentMode;
      for (const item of store.queue()) {
        if (item.state === 'acknowledged') {
          store.update(item.id, { state: 'unknown',
            seamState: 'unknown_after_failback' });
          audit('incident.failback_unknown', item, { silentMs });
        } else if (item.state === 'dispatched') {
          // The handover may already have been accepted before
          // acknowledgement was recorded, so failback reads
          // unknown instead of dispatching the same work again.
          store.update(item.id, { state: 'unknown',
            seamState: 'unknown_after_failback' });
          audit('incident.failback_unknown', item, { silentMs });
        } else if (item.state === 'queued') {
          store.update(item.id, { seamState: 'standalone',
            nextRetryAt: null });
        }
      }
      const slackResult = await slack('paperclip_failed_back', null,
        'Paperclip heartbeat stayed silent for five minutes. '
        + 'Standalone repair execution resumed.');
      audit('incident.failed_back_mode', null,
        { silentMs, slackDelivered: slackResult.delivered,
          slackState: slackResult.state });
      result.dispatch = await dispatchQueued();
    }
    return result;
  }

  // One audited transition path for Model Context Protocol repair
  // tools. The queue store owns durability. This wrapper owns the
  // audit entry, so a tool cannot move a task silently.
  async function transition(id, patch = {}, { action, detail = {},
    notifyKind = null, notifySummary = null } = {}) {
    const before = store.queue().find((row) => row.id === id);
    if (!before) return { ok: false, error: 'incident_not_found' };
    const item = store.update(id, patch);
    audit(action || 'incident.transition', item,
      { fromState: before.state, toState: item.state, ...detail });
    if (notifyKind) {
      const slackResult = await slack(notifyKind, item,
        notifySummary || 'A repair task changed state in God Mode.');
      audit('incident.transition_notified', item,
        { kind: notifyKind, slackDelivered: slackResult.delivered,
          slackState: slackResult.state });
    }
    return { ok: true, item };
  }

  // Peter can force either mode. Forcing standalone follows the same
  // failback law: in-flight work reads unknown and is never
  // yanked back or dispatched twice,
  // and the dispatcher keeps queueing throughout.
  async function forceMode(next, { actor = 'peter' } = {}) {
    const target = next === 'connected' || next === 'paperclip_connected'
      ? 'paperclip_connected' : next === 'standalone' ? 'standalone' : null;
    if (!target) return { ok: false, error: 'unknown_repair_mode' };
    const previous = currentMode;
    if (target === 'paperclip_connected') {
      currentMode = target;
      lastHeartbeatAt = now();
    } else {
      currentMode = 'standalone';
      for (const item of store.queue()) {
        if (item.state === 'acknowledged') {
          store.update(item.id, { state: 'unknown',
            seamState: 'unknown_after_forced_failback' });
          audit('incident.forced_failback_unknown', item, { actor });
        } else if (item.state === 'dispatched'
          && item.lease?.holder === 'paperclip-ceo') {
          store.update(item.id, { state: 'unknown',
            seamState: 'unknown_after_forced_failback' });
          audit('incident.forced_failback_unknown', item, { actor });
        } else if (item.state === 'queued') {
          store.update(item.id, { seamState: 'standalone',
            nextRetryAt: null });
        }
      }
    }
    const slackResult = await slack('repair_mode_forced', null,
      target === 'standalone'
        ? 'Peter forced standalone repair execution. The dispatcher '
          + 'keeps queueing and standalone repair executes itself.'
        : 'Peter forced connected repair mode. The dispatcher keeps '
          + 'passing tasks to the Paperclip Chief Executive Officer.');
    audit('incident.mode_forced', null,
      { actor, previous, mode: currentMode,
        slackDelivered: slackResult.delivered,
        slackState: slackResult.state });
    const dispatch = target === 'standalone'
      ? await dispatchQueued() : null;
    return { ok: true, mode: currentMode, previous, dispatch };
  }

  return {
    raise, sweep, dispatchQueued, recordOutcome, recover, tick,
    transition, forceMode,
    queue: () => store.queue(),
    mode: () => currentMode,
    heartbeatInfo: () => ({
      mode: currentMode,
      lastHeartbeatAt: lastHeartbeatAt
        ? new Date(lastHeartbeatAt).toISOString() : null,
      silentMs: lastHeartbeatAt ? Math.max(0, now() - lastHeartbeatAt) : null,
      escalateAfterMs: FAILBACK_ESCALATE_MS,
      failbackAfterMs: FAILBACK_MS,
    }),
    setMode(next) {
      currentMode = next === 'paperclip_connected'
        ? 'paperclip_connected' : 'standalone';
      audit('incident.mode_changed', null, { mode: currentMode });
      return currentMode;
    },
    notePaperclipHeartbeat(at = now()) {
      lastHeartbeatAt = at;
      if (currentMode !== 'paperclip_connected') {
        currentMode = 'paperclip_connected';
      }
      return lastHeartbeatAt;
    },
    storeStatus: () => store.status,
  };
}
