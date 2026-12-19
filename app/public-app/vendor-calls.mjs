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
  readFileSync, renameSync, writeSync } from 'node:fs';
import { dirname } from 'node:path';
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
  const count = (v) => (Number.isSafeInteger(v) && v >= 0 ? v : 0);
  const costTotalsMicro = {};
  for (const [currency, micro] of Object.entries(prev?.costTotalsMicro || {})) {
    if (CURRENCY.test(currency) && Number.isSafeInteger(micro) && micro >= 0)
      costTotalsMicro[currency] = micro;
  }
  if (cost) costTotalsMicro[cost.currency] =
    (costTotalsMicro[cost.currency] || 0) + cost.amountMicro;
  const success = call.outcome === 'success';
  return {
    vendor: call.vendor,
    lastCallAt: atIso,
    lastOperation: call.operation,
    lastOutcome: call.outcome,
    lastLatencyMs: latencyMs,
    lastHttpStatus: httpStatus,
    lastSuccessfulCall: success ? atIso
      : (typeof prev?.lastSuccessfulCall === 'string' ? prev.lastSuccessfulCall : null),
    lastFailureAt: success
      ? (typeof prev?.lastFailureAt === 'string' ? prev.lastFailureAt : null)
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
export function createVendorCallRecorder({ storePath = null, now = () => Date.now() } = {}) {
  let memory = [];
  const readStore = () => {
    if (!existsSync(storePath)) return {};
    const parsed = JSON.parse(readFileSync(storePath, 'utf8'));
    if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed))
      throw new Error('store_not_an_object');
    return parsed;
  };
  const writeStore = (data) => {
    mkdirSync(dirname(storePath), { recursive: true });
    // Same atomic replace as the local store save: owner only,
    // crash leaves the old or the new file, never a torn one.
    const tmp = `${storePath}.tmp-${process.pid}-${randomBytes(6).toString('hex')}`;
    const fd = openSync(tmp, 'w', 0o600);
    try {
      writeSync(fd, JSON.stringify(data, null, 2));
      fsyncSync(fd);
    } finally { closeSync(fd); }
    renameSync(tmp, storePath);
  };
  return {
    record(call) {
      try {
        const atIso = new Date(now()).toISOString();
        if (!storePath) {
          const prev = memory.find((r) => r.vendor === call?.vendor) || null;
          const row = mergeVendorCall(prev, call, atIso);
          if (!row) return false;
          memory = [...memory.filter((r) => r.vendor !== row.vendor), row];
          return true;
        }
        // Re-read fresh and replace only the vendorCalls fields,
        // so a concurrent public app save keeps its collections.
        // The public app merge picks up the newer vendorCalls on
        // its next save. Shortcut: same small race window the
        // cost feed write already has, upgrade with the Neon
        // store at deploy.
        const data = readStore();
        const rows = Array.isArray(data.vendorCalls) ? data.vendorCalls : [];
        const prev = rows.find((r) => r?.vendor === call?.vendor) || null;
        const row = mergeVendorCall(prev, call, atIso);
        if (!row) return false;
        data.vendorCalls = [...rows.filter((r) => r?.vendor !== row.vendor), row];
        data.vendorCallsUpdatedAt = atIso;
        writeStore(data);
        return true;
      } catch {
        return false;
      }
    },
    list() {
      if (!storePath) return structuredClone(memory);
      try {
        const rows = readStore().vendorCalls;
        return Array.isArray(rows) ? structuredClone(rows) : [];
      } catch { return []; }
    },
  };
}
