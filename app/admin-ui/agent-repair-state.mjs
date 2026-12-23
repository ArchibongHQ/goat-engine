// Durable God Mode auto-repair queue state.
//
// Dual-mode repair queue. The dispatcher never stops detecting,
// queueing, and forming tasks. Standalone, Herdr and repair execute
// themselves. Connected, each task passes to the Paperclip Chief
// Executive Officer under one execution lease. This store holds the
// serial queue, executor, mode, lease state, gate state, rollback
// state, and escalation record. Existing dispatch board, pairing,
// model routes, receipts, and budgets remain in their own surfaces.
//
// The file uses the same atomic whole-file replace as the other
// local admin stores. A corrupt file is named corrupt and blocks
// mutation. It never silently resets to an empty queue, because an
// empty queue would hide a break already detected.
import { loadControlsFile, saveControlsFile } from './controls-store.mjs';

const cleanText = (value, limit = 240) => (typeof value === 'string'
  ? value.trim().slice(0, limit) || null : null);
const cleanNumber = (value) => (typeof value === 'number'
  && Number.isFinite(value) && value >= 0 ? value : null);
const clone = (value) => structuredClone(value);

function validRecord(value) {
  return value && typeof value === 'object' && !Array.isArray(value)
    && typeof value.id === 'string' && value.id;
}

function validState(data) {
  return data && data.version === 1
    && Number.isInteger(data.seq) && data.seq >= 0
    && Array.isArray(data.queue) && data.queue.every(validRecord);
}

export function createAgentRepairStore({ path = null, now = () => Date.now() } = {}) {
  const loaded = loadControlsFile(path);
  let status = loaded.status;
  let data = { version: 1, seq: 0, queue: [] };
  if (loaded.data) {
    if (validState(loaded.data)) data = clone(loaded.data);
    else status = 'corrupt';
  }

  const persist = () => {
    if (!path) return;
    if (status === 'corrupt') throw new Error('agent repair store is corrupt');
    saveControlsFile(path, { ...data, updatedAt: new Date(now()).toISOString() });
  };
  const mutate = (change) => {
    if (status === 'corrupt') throw new Error('agent repair store is corrupt');
    const before = clone(data);
    const result = change();
    try {
      persist();
    } catch (error) {
      data = before;
      throw error;
    }
    return clone(result);
  };
  const stamp = () => new Date(now()).toISOString();
  // Queue position means place among repairs still waiting, not place
  // in the retained history. A finished head lets the next repair run.
  const waitingPosition = (queue, index) => {
    if (!['queued', 'running'].includes(queue[index]?.state)) return null;
    return queue.slice(0, index + 1)
      .filter((item) => ['queued', 'running'].includes(item.state)).length;
  };
  const withQueuePositions = (queue) => queue.map((item, index) => ({
    ...clone(item), queuePosition: waitingPosition(queue, index),
  }));

  return {
    get status() { return status; },
    get path() { return path; },
    snapshot() { return clone(data); },
    restore(snapshot) {
      if (!validState(snapshot)) throw new Error('invalid agent repair snapshot');
      return mutate(() => { data = clone(snapshot); return data; });
    },
    queue() { return withQueuePositions(data.queue); },
    enqueue(input = {}) {
      return mutate(() => {
        const at = stamp();
        const item = {
          id: `repair-${++data.seq}`,
          trigger: cleanText(input.trigger, 80),
          severity: cleanText(input.severity, 80),
          breakClass: cleanText(input.breakClass, 80),
          action: cleanText(input.action, 80),
          target: cleanText(input.target, 160),
          owner: cleanText(input.owner, 80),
          mode: cleanText(input.mode, 80),
          executor: cleanText(input.executor, 80),
          leaseState: cleanText(input.leaseState, 80),
          acknowledgedAt: cleanText(input.acknowledgedAt, 80),
          executionScope: cleanText(input.executionScope, 80),
          directiveTarget: cleanText(input.directiveTarget, 80),
          model: cleanText(input.model, 80),
          checker: cleanText(input.checker, 80),
          state: cleanText(input.state, 80) || 'queued',
          gateState: cleanText(input.gateState, 80) || 'pending_exact_head_gate',
          rollbackState: cleanText(input.rollbackState, 80) || 'available',
          needsPeterApproval: Boolean(input.needsPeterApproval),
          attempts: 0,
          escalation: null,
          createdAt: at,
          updatedAt: at,
        };
        data.queue.push(item);
        data.queue = data.queue.slice(-200);
        return { ...item,
          queuePosition: waitingPosition(data.queue, data.queue.length - 1) };
      });
    },
    updateQueue(id, patch = {}) {
      return mutate(() => {
        const index = data.queue.findIndex((row) => row.id === id);
        if (index < 0) return null;
        const item = data.queue[index];
        for (const key of ['state', 'action', 'target', 'owner', 'mode',
          'executor', 'leaseState', 'acknowledgedAt',
          'executionScope', 'directiveTarget', 'model', 'checker',
          'gateState', 'rollbackState', 'outcome', 'error']) {
          if (patch[key] !== undefined) item[key] = cleanText(patch[key], 240);
        }
        if (patch.attempts !== undefined) item.attempts = cleanNumber(patch.attempts) || 0;
        if (patch.needsPeterApproval !== undefined) {
          item.needsPeterApproval = Boolean(patch.needsPeterApproval);
        }
        if (patch.escalation !== undefined) {
          item.escalation = patch.escalation && typeof patch.escalation === 'object'
            ? clone(patch.escalation) : null;
        }
        item.updatedAt = stamp();
        return { ...clone(item), queuePosition: waitingPosition(data.queue, index) };
      });
    },
  };
}
