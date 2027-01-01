// Vendor call writer seam. Every real vendor call lands one
// allowlisted summary row per vendor in the shared local store
// (vendorCalls), so admin vendor health is derived from records
// instead of staying unknown. One row per vendor, merged on each
// call: last outcome, operation, latency, http status, last
// success, last failure with its class, call counts and cost
// totals. Nothing else is ever written. No secret, prompt, answer,
// email, env value or vendor error text reaches this file, because
// the row is built field by field from the allowlist below and
// every other input field is dropped.
//
// Recording must never break the vendor call it describes. A
// corrupt or unwritable store returns false and leaves the file
// byte for byte as it was. Admin then keeps showing unknown,
// which is the honest state.
import { closeSync, existsSync, fsyncSync, mkdirSync, openSync,
  readFileSync, renameSync, statSync, writeSync } from 'node:fs';
import { dirname } from 'node:path';
import { canonicalLocalDbPath, withLocalDbSaveLock } from './local-services.mjs';
import { randomBytes } from 'node:crypto';

// Same catalogue names the admin vendors screen reads.
export const VENDOR_CALL_NAMES = Object.freeze([
  'Clerk', 'Neon', 'Paystack', 'Bachs', 'Resend', 'Upstash',
  'Sentry', 'Umami', 'Clarity', 'Metabase', 'Gemini', 'DeepSeek',
  'Cloudflare R2', 'Hetzner',
]);

export const VENDOR_FAILURE_CLASSES = Object.freeze([
  'http_4xx', 'http_5xx', 'timeout', 'network', 'invalid_reply',
  'unavailable', 'unknown',
]);

const OPERATION = /^[a-z][a-z0-9_]{0,63}$/;
const CURRENCY = /^[A-Z]{3}$/;

const failureClassOf = ({ failureClass, httpStatus }) => {
  if (VENDOR_FAILURE_CLASSES.includes(failureClass)) return failureClass;
  if (Number.isInteger(httpStatus) && httpStatus >= 500) return 'http_5xx';
  if (Number.isInteger(httpStatus) && httpStatus >= 400) return 'http_4xx';
  return 'unknown';
};

// Build the next summary row for one vendor from the previous row
// (or null) and one call. Returns null when the call is not
// recordable: unknown vendor, unshaped operation, bad outcome.
export function mergeVendorCall(prev, call, atIso) {
  if (!call || !VENDOR_CALL_NAMES.includes(call.vendor)) return null;
  if (!OPERATION.test(call.operation || '')) return null;
  if (!['success', 'failure'].includes(call.outcome)) return null;
  const latencyMs = Number.isFinite(call.latencyMs) && call.latencyMs >= 0
    ? Math.min(Math.round(call.latencyMs), 3_600_000) : null;
  const httpStatus = Number.isInteger(call.httpStatus)
    && call.httpStatus >= 100 && call.httpStatus <= 599
    ? call.httpStatus : null;
  const cost = call.cost && CURRENCY.test(call.cost.currency || '')
    && Number.isSafeInteger(call.cost.amountMicro)
    && call.cost.amountMicro >= 0
    ? { currency: call.cost.currency, amountMicro: call.cost.amountMicro }
    : null;
  const count = (v) => (Number.isSafeInteger(v) && v >= 0 ? Math.min(v, Number.MAX_SAFE_INTEGER - 1) : 0);
  const isoOrNull = (v) => (typeof v === 'string' && /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z$/.test(v) && Number.isFinite(Date.parse(v)) ? v : null);
  const costTotalsMicro = {};
  for (const [currency, micro] of Object.entries(prev?.costTotalsMicro || {})) {
    if (CURRENCY.test(currency) && Number.isSafeInteger(micro) && micro >= 0)
      costTotalsMicro[currency] = Math.min(micro, Number.MAX_SAFE_INTEGER - 1);
  }
  if (cost) costTotalsMicro[cost.currency] = Math.min(Number.MAX_SAFE_INTEGER,
    (costTotalsMicro[cost.currency] || 0) + cost.amountMicro);
  const success = call.outcome === 'success';
  return {
    vendor: call.vendor,
    lastCallAt: atIso,
    lastOperation: call.operation,
    lastOutcome: call.outcome,
    lastLatencyMs: latencyMs,
    lastHttpStatus: httpStatus,
    lastSuccessfulCall: success ? atIso
      : isoOrNull(prev?.lastSuccessfulCall),
    lastFailureAt: success
      ? isoOrNull(prev?.lastFailureAt)
      : atIso,
    lastFailureClass: success
      ? (VENDOR_FAILURE_CLASSES.includes(prev?.lastFailureClass)
        ? prev.lastFailureClass : null)
      : failureClassOf({ failureClass: call.failureClass, httpStatus }),
    successCount: count(prev?.successCount) + (success ? 1 : 0),
    failureCount: count(prev?.failureCount) + (success ? 0 : 1),
    lastCost: cost,
    costTotalsMicro,
    updatedAt: atIso,
  };
}

// Recorder over the shared local store file. With no store path it
// keeps rows in memory only, which is the test and placeholder
// shape. record() returns true when the row landed.
export function createVendorCallRecorder({ storePath: rawPath = null, now = () => Date.now() } = {}) {
  const storePath = rawPath ? canonicalLocalDbPath(rawPath) : null;
  let memory = [];
  let pending = [];
  let timer = null;
  const readStore = () => {
    if (!existsSync(storePath)) return {};
    const parsed = JSON.parse(readFileSync(storePath, 'utf8'));
    if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed))
      throw new Error('store_not_an_object');
    return parsed;
  };
  const writeStore = (data) => {
    mkdirSync(dirname(storePath), { recursive: true });
    const tmp = `${storePath}.tmp-${process.pid}-${randomBytes(6).toString('hex')}`;
    const fd = openSync(tmp, 'wx', 0o600);
    try { writeSync(fd, JSON.stringify(data, null, 2)); fsyncSync(fd); }
    finally { closeSync(fd); }
    renameSync(tmp, storePath);
  };
  // Batched flush: many vendor calls coalesce into one locked
  // whole-store replace at most every 250ms, never one sync rewrite
  // per request. Flush re-reads under the same save lock and
  // canonical path the local DB uses, so no snapshot clobbers a
  // concurrent save and a symlinked store is never split.
  const flush = () => {
    if (timer) { clearTimeout(timer); timer = null; }
    if (!storePath || !pending.length) return true;
    const batch = pending; pending = [];
    try {
      return withLocalDbSaveLock(storePath, () => {
        try { if (statSync(storePath).nlink > 1) return false; } catch { /* absent */ }
        const data = readStore();
        let rows = Array.isArray(data.vendorCalls) ? data.vendorCalls : [];
        let atIso = null;
        for (const { call, at } of batch) {
          const prev = rows.find((r) => r?.vendor === call.vendor) || null;
          const row = mergeVendorCall(prev, call, at);
          if (!row) continue;
          rows = [...rows.filter((r) => r?.vendor !== row.vendor), row];
          atIso = at;
        }
        if (!atIso) return false;
        data.vendorCalls = rows;
        data.vendorCallsUpdatedAt = atIso;
        writeStore(data);
        return true;
      });
    } catch { return false; }
  };
  return {
    record(call) {
      try {
        const atIso = new Date(now()).toISOString();
        if (!mergeVendorCall(null, call, atIso)) return false;
        if (!storePath) {
          const prev = memory.find((r) => r.vendor === call.vendor) || null;
          const row = mergeVendorCall(prev, call, atIso);
          memory = [...memory.filter((r) => r.vendor !== row.vendor), row];
          return true;
        }
        pending.push({ call, at: atIso });
        if (!timer) { timer = setTimeout(flush, 250); timer.unref?.(); }
        return true;
      } catch { return false; }
    },
    flush,
    list() {
      if (!storePath) return structuredClone(memory);
      flush();
      try {
        const rows = readStore().vendorCalls;
        return Array.isArray(rows) ? structuredClone(rows) : [];
      } catch { return []; }
    },
  };
}
