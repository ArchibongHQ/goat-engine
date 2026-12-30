// Bookmaker canary runner (FK, Promise 24). It checks each wall
// direction through an injected adapter and stores one small
// record per direction: direction, status, time and source.
// Nothing else is stored. Booking codes, secrets and adapter
// error text are stripped here, whatever the adapter returns.
//
// This slice ships a fake adapter only. No live login, no stake
// and no browser runs here. A fake record is tagged source
// "fake" and the wall ignores it, so a local run can never read
// as live health. Only an adapter that marks itself live writes
// source "live", and no such adapter exists in this slice. The
// real one is a later gated step, checked on the deployed
// subscriber surface by phone before the line can close.

const STATUSES = new Set(['complete', 'partial', 'failed']);
const MAX_RECORDS = 500;

// Canned outcomes for local proof. A value may be a status
// string, a result object, an Error to throw, or a function of
// direction. A missing direction fails honestly.
export function createFakeCanaryAdapter(outcomes = {}) {
  const adapter = async (direction) => {
    const outcome = typeof outcomes === 'function'
      ? outcomes(direction) : outcomes[direction];
    if (outcome instanceof Error) throw outcome;
    if (typeof outcome === 'function') return outcome(direction);
    if (typeof outcome === 'string') return { status: outcome };
    return outcome ?? { status: 'failed' };
  };
  adapter.fake = true;
  adapter.live = false;
  return adapter;
}

async function checkOne(adapter, direction, timeoutMs) {
  let timer;
  try {
    const result = await Promise.race([
      Promise.resolve().then(() => adapter(direction)),
      new Promise((resolve) => {
        timer = setTimeout(() => resolve({ status: 'failed' }), timeoutMs);
        timer.unref?.();
      }),
    ]);
    const status = typeof result === 'string' ? result : result?.status;
    return STATUSES.has(status) ? status : 'failed';
  } catch {
    return 'failed';
  } finally {
    clearTimeout(timer);
  }
}

// Runs directions one at a time, then persists once. A store
// that is not an array refuses before any check runs, so a torn
// store is never overwritten and no check is wasted on it. A
// failed save rolls the records back and reports persisted
// false. Stale stays honest by doing nothing: no run, no new
// time, and the wall ages the last record on its own.
export async function runBookmakerCanary({
  db, adapter, directions, now = () => Date.now(), timeoutMs = 30000,
} = {}) {
  if (!Array.isArray(db?.data?.canaryRecords)) {
    throw new Error('canary_store_not_array: refusing to run or overwrite');
  }
  if (typeof adapter !== 'function') {
    throw new Error('canary_adapter_required');
  }
  const atMs = now();
  if (!Number.isFinite(atMs)) throw new Error('canary_clock_invalid');
  const unique = [...new Set((Array.isArray(directions) ? directions : [])
    .filter((d) => typeof d === 'string' && d.trim()).map((d) => d.trim()))];
  if (!unique.length) {
    return { ok: false, persisted: false, live: false,
      reason: 'canary_no_directions',
      counts: { checked: 0, complete: 0, partial: 0, failed: 0 }, records: [] };
  }
  const live = adapter.live === true && adapter.fake !== true;
  const source = live ? 'live' : 'fake';
  const at = new Date(atMs).toISOString();
  const records = [];
  for (const direction of unique) {
    const status = await checkOne(adapter, direction, timeoutMs);
    records.push({ direction, status, at, source });
  }
  const counts = { checked: records.length, complete: 0, partial: 0, failed: 0 };
  for (const r of records) counts[r.status] += 1;
  const before = db.data.canaryRecords;
  db.data.canaryRecords = [...before, ...records].slice(-MAX_RECORDS);
  try {
    db.save();
  } catch {
    db.data.canaryRecords = before;
    return { ok: false, persisted: false, live,
      reason: 'canary_persist_failed', counts, records: [] };
  }
  return { ok: true, persisted: true, live, counts, records };
}
