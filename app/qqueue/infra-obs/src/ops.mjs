// Q73-Q77: R2 hygiene, board watchdog, recovery targets, performance
// budget, vendor exit. Pure evaluators over plain data; no live calls.

export const PLACEHOLDER = "PLACEHOLDER";

// Q73 R2 hygiene. Backup store only (decided: R2 only, Dropbox stopped).
export const R2_POLICY = {
  // Separate buckets and scoped tokens per purpose (Q73). Names only.
  buckets: { bundles: PLACEHOLDER, backups: PLACEHOLDER, uploads: PLACEHOLDER },
  bucket: PLACEHOLDER,
  publicAccess: false,
  versioning: true,
  signedUrls: "short-lived only",
  uploads: { sizeAndTypeLimits: true, scan: true, stripExif: true, note: "screenshots can contain usernames and balances" },
  prefixes: ["boards/", "backups/db/", "backups/config/", "exports/", "screenshots/", "bundles/"],
  retentionDays: { "boards/": 400, "backups/db/": 35, "backups/config/": 90, "exports/": 30, "screenshots/": 1, "bundles/": 90 },
  lifecycleRulesRequired: true,
};

// objects: [{ key, sizeBytes, lastModifiedIso }]; referenced: Set of keys
// the database still points at. Reports orphans and policy breaches.
export function auditR2(objects, referenced, nowIso, policy = R2_POLICY) {
  // Fail closed: an unreadable clock made every age NaN, so nothing
  // ever expired and the audit read ok. A bad row lands in invalid
  // instead of passing, and any breach list makes ok false.
  if (!Array.isArray(objects)) throw new Error("objects must be an array");
  if (!(referenced instanceof Set)) throw new Error("referenced must be a Set of keys");
  const nowMs = Date.parse(nowIso);
  if (!Number.isFinite(nowMs)) throw new Error("now time unreadable");
  if (!policy || !Array.isArray(policy.prefixes) || policy.prefixes.length === 0
      || policy.prefixes.some((x) => typeof x !== "string" || !x)) {
    throw new Error("policy prefixes must be non-empty strings");
  }
  for (const prefix of policy.prefixes) {
    const days = policy.retentionDays?.[prefix];
    if (!Number.isFinite(days) || days <= 0) throw new Error(`policy retention for ${prefix} must be a positive number`);
  }
  const orphans = [];
  const expired = [];
  const badPrefix = [];
  const invalid = [];
  const seen = new Set();
  let totalBytes = 0;
  objects.forEach((obj, i) => {
    const label = typeof obj?.key === "string" && obj.key ? obj.key : `object[${i}]`;
    if (!obj || typeof obj !== "object" || typeof obj.key !== "string" || !obj.key
        || seen.has(obj.key)
        || !Number.isFinite(obj.sizeBytes) || obj.sizeBytes < 0) {
      invalid.push(label);
      return;
    }
    seen.add(obj.key);
    const modifiedMs = Date.parse(obj.lastModifiedIso);
    if (!Number.isFinite(modifiedMs) || modifiedMs > nowMs) { invalid.push(obj.key); return; }
    totalBytes += obj.sizeBytes;
    const prefix = policy.prefixes.find((x) => obj.key.startsWith(x));
    if (!prefix) { badPrefix.push(obj.key); return; }
    if (!referenced.has(obj.key)) orphans.push(obj.key);
    if ((nowMs - modifiedMs) / 86400_000 > policy.retentionDays[prefix]) expired.push(obj.key);
  });
  return {
    ok: orphans.length === 0 && expired.length === 0 && badPrefix.length === 0 && invalid.length === 0,
    orphans, expired, badPrefix, invalid, totalBytes,
  };
}

// Q74 board watchdog. Expected board slots in WAT; state per slot.
// A withheld board is a known state, never reported as delivered.
export const BOARD_SLOTS_WAT = ["07:00", "13:00", "17:10"];
export const WATCHDOG = { lateAfterMinutes: 20, missingAfterMinutes: 60, timezone: "Africa/Lagos" };

export function watchdogState({ slotWat, nowWat, deliveredAtWat = null, withheld = false }) {
  // Fail closed on a bad clock: an unreadable time used to read as
  // pending with no escalation, so a missing board paged nobody.
  parseWat(slotWat, "slotWat");
  parseWat(nowWat, "nowWat");
  if (deliveredAtWat != null) parseWat(deliveredAtWat, "deliveredAtWat");
  if (withheld) return { slot: slotWat, state: "withheld", escalate: true };
  if (deliveredAtWat) {
    const lateMin = minutesBetween(slotWat, deliveredAtWat);
    return { slot: slotWat, state: lateMin > WATCHDOG.lateAfterMinutes ? "delivered-late" : "delivered", lateMinutes: Math.max(0, lateMin), escalate: false };
  }
  const waited = minutesBetween(slotWat, nowWat);
  if (waited >= WATCHDOG.missingAfterMinutes) return { slot: slotWat, state: "missing", waitedMinutes: waited, escalate: true };
  if (waited >= WATCHDOG.lateAfterMinutes) return { slot: slotWat, state: "late", waitedMinutes: waited, escalate: true };
  return { slot: slotWat, state: "pending", waitedMinutes: waited, escalate: false };
}

function parseWat(value, label) {
  const m = /^([01]\d|2[0-3]):([0-5]\d)$/.exec(String(value ?? ""));
  if (!m) throw new Error(`${label} must be HH:MM WAT, got ${JSON.stringify(value ?? null)}`);
  return Number(m[1]) * 60 + Number(m[2]);
}

function minutesBetween(hhmmA, hhmmB) {
  return parseWat(hhmmB, "time") - parseWat(hhmmA, "time");
}

// Q75 recovery targets. Placeholder targets for beta; a restore drill
// record is required, because an untested backup is not a backup.
export const RECOVERY_TARGETS = {
  rtoHours: 4, // time to restore service after host loss
  rpoHours: 24, // worst data loss window for non-money data
  rpoMoneyTablesHours: 1, // Q75: money tables are tighter
  backupCadenceHours: 24,
  moneyBackupCadenceHours: 1,
  restoreDrillEveryDays: 90, // quarterly drills plus game days (Q82)
  lastRestoreDrillIso: null, // placeholder: no drill yet
};

export function checkRecovery(targets = RECOVERY_TARGETS, nowIso) {
  const problems = [];
  // Fail closed: NaN cadences and unreadable or future drill dates
  // used to compare false everywhere and read as healthy.
  for (const key of ["rpoHours", "rpoMoneyTablesHours", "backupCadenceHours", "moneyBackupCadenceHours", "restoreDrillEveryDays"]) {
    if (!Number.isFinite(targets[key]) || targets[key] <= 0) problems.push(`${key} must be a positive number`);
  }
  if (targets.backupCadenceHours > targets.rpoHours) problems.push("backup cadence exceeds RPO");
  if ((targets.moneyBackupCadenceHours ?? Infinity) > (targets.rpoMoneyTablesHours ?? 0)) problems.push("money backup cadence exceeds money RPO");
  const nowMs = Date.parse(nowIso);
  if (!Number.isFinite(nowMs)) problems.push("now time unreadable");
  if (!targets.lastRestoreDrillIso) problems.push("no restore drill recorded");
  else {
    const drillMs = Date.parse(targets.lastRestoreDrillIso);
    if (!Number.isFinite(drillMs)) problems.push("restore drill date unreadable");
    else if (Number.isFinite(nowMs) && drillMs > nowMs) problems.push("restore drill date is in the future");
    else if (Number.isFinite(nowMs) && (nowMs - drillMs) / 86400_000 > targets.restoreDrillEveryDays) problems.push("restore drill overdue");
  }
  return { ok: problems.length === 0, problems };
}

// Q76 load and mobile performance budget. Measured on a mid-range Android
// on a slow connection profile; numbers are beta budgets, not claims.
export const PERF_BUDGET = {
  lcpMs: 2500,
  inpMs: 200,
  cls: 0.1,
  jsBundleKbGzip: 200,
  apiP95Ms: 500,
  boardPageWeightKb: 500,
  chatP95Ms: 2000,
  dataLightMode: "text-first mode required for paid-data users",
  loadTest: { concurrentUsers: "10x-beta", errorRateMax: 0.02, durationMinutes: 15, stubbed: ["llm", "bookmaker"], scenarios: ["board-release-burst", "telegram-broadcast"] },
};

export function checkPerfBudget(measured, budget = PERF_BUDGET) {
  // Fail closed: NaN compares false against every budget, so a broken
  // measurement read as inside budget, and measuring nothing read ok.
  if (!measured || typeof measured !== "object" || Array.isArray(measured)) {
    throw new Error("measured must be an object of metric values");
  }
  const breaches = [];
  let seen = 0;
  for (const key of ["lcpMs", "inpMs", "cls", "jsBundleKbGzip", "apiP95Ms", "boardPageWeightKb", "chatP95Ms"]) {
    if (!Number.isFinite(budget?.[key]) || budget[key] <= 0) throw new Error(`budget ${key} must be a positive number`);
    if (measured[key] == null) continue;
    if (!Number.isFinite(measured[key]) || measured[key] < 0) throw new Error(`measured ${key} must be a finite number, 0 or more`);
    seen += 1;
    if (measured[key] > budget[key]) breaches.push({ metric: key, measured: measured[key], budget: budget[key] });
  }
  const errorMax = budget?.loadTest?.errorRateMax;
  if (!Number.isFinite(errorMax) || errorMax < 0 || errorMax > 1) throw new Error("budget loadErrorRate max must be from 0 to 1");
  if (measured.loadErrorRate != null) {
    if (!Number.isFinite(measured.loadErrorRate) || measured.loadErrorRate < 0 || measured.loadErrorRate > 1) {
      throw new Error("measured loadErrorRate must be a finite number from 0 to 1");
    }
    seen += 1;
    if (measured.loadErrorRate > errorMax) {
      breaches.push({ metric: "loadErrorRate", measured: measured.loadErrorRate, budget: errorMax });
    }
  }
  if (seen === 0) throw new Error("measured holds no known metric; nothing was measured");
  return { ok: breaches.length === 0, breaches };
}

// Q77 vendor exit. Every vendor needs an export path and named exit steps
// before beta depends on it. Export tested means a real export was read
// back locally; placeholders say so honestly.
export const VENDOR_EXIT = [
  { vendor: "host-provider", role: "beta host", exportFormat: "disk image plus config in repo", exitSteps: ["rebuild from Q64 spec on new host", "restore from R2 backup", "repoint tunnel"], exportTested: false },
  { vendor: "cloudflare-r2", role: "backup store", exportFormat: "S3-compatible objects", exitSteps: ["sync objects to new store", "verify checksums", "swap endpoint config"], exportTested: false },
  { vendor: "database", role: "subscriber and board data", exportFormat: "SQL dump", exitSteps: ["restore dump locally", "run read-model rebuild", "cut over"], exportTested: false },
  { vendor: "telegram", role: "board delivery channel", exportFormat: "subscriber list in own database", exitSteps: ["fall back to polling or email delivery", "notify subscribers"], exportTested: false },
  { vendor: "llm-provider", role: "subscriber assistant", exportFormat: "prompts and eval sets in repo", exitSteps: ["swap adapter endpoint", "rerun eval harness", "check cost budget"], exportTested: false },
];

export function checkVendorExit(vendors = VENDOR_EXIT) {
  // Fail closed: an empty list read as a complete exit plan, an object
  // export format passed as present, and the string "false" counted
  // as a tested export.
  if (!Array.isArray(vendors) || vendors.length === 0) throw new Error("vendors must be a non-empty array");
  const incomplete = [];
  const untested = [];
  const seen = new Set();
  vendors.forEach((v, i) => {
    const name = typeof v?.vendor === "string" && v.vendor.trim() ? v.vendor.trim() : `vendor[${i}]`;
    const bad = !v || typeof v !== "object"
      || typeof v.vendor !== "string" || !v.vendor.trim() || seen.has(name)
      || typeof v.exportFormat !== "string" || !v.exportFormat.trim()
      || !Array.isArray(v.exitSteps) || v.exitSteps.length === 0
      || v.exitSteps.some((step) => typeof step !== "string" || !step.trim())
      || typeof v.exportTested !== "boolean";
    seen.add(name);
    if (bad) { incomplete.push(name); return; }
    if (!v.exportTested) untested.push(name);
  });
  return { ok: incomplete.length === 0, incomplete, untested };
}

// Q74 semantic watchdog: liveness is not enough. The bundle must show
// fixtures acquired and selections assigned, or the day is bad even if
// every process is up. Alert by 06:30 WAT if the bundle is unpublished.
export const WATCHDOG_ALERT_WAT = "06:30";
export function semanticBoardCheck({ fixturesAcquired, selectionsAssigned, bundlePublished, nowWat }) {
  parseWat(nowWat, "nowWat");
  const problems = [];
  if (!Number.isInteger(fixturesAcquired) || fixturesAcquired <= 0) problems.push("fixtures acquired must be a positive integer");
  if (!Number.isInteger(selectionsAssigned) || selectionsAssigned <= 0) problems.push("selections assigned must be a positive integer");
  if (typeof bundlePublished !== "boolean") problems.push("bundlePublished must be true or false");
  if (!bundlePublished && minutesBetween(WATCHDOG_ALERT_WAT, nowWat) >= 0) problems.push("bundle unpublished at 06:30 WAT");
  return { ok: problems.length === 0, problems, escalate: problems.length > 0, noBoardBehaviour: "credit path per Q15, never a fallback board" };
}

// Q77 Workers ADR trigger: revisit edge runtime only on measured latency.
export const WORKERS_ADR = {
  launch: "coolify-on-hetzner (placeholder)",
  revisitTrigger: "p95 chat latency over 3s from non-African region, two weeks running",
};
