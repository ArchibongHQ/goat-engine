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
  const orphans = [];
  const expired = [];
  const badPrefix = [];
  for (const obj of objects) {
    const prefix = policy.prefixes.find((p) => obj.key.startsWith(p));
    if (!prefix) { badPrefix.push(obj.key); continue; }
    if (!referenced.has(obj.key)) orphans.push(obj.key);
    const ageDays = (Date.parse(nowIso) - Date.parse(obj.lastModifiedIso)) / 86400_000;
    if (ageDays > policy.retentionDays[prefix]) expired.push(obj.key);
  }
  return {
    ok: badPrefix.length === 0,
    orphans, expired, badPrefix,
    totalBytes: objects.reduce((sum, o) => sum + (o.sizeBytes ?? 0), 0),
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
  const breaches = [];
  for (const key of ["lcpMs", "inpMs", "cls", "jsBundleKbGzip", "apiP95Ms", "boardPageWeightKb", "chatP95Ms"]) {
    if (measured[key] != null && measured[key] > budget[key]) {
      breaches.push({ metric: key, measured: measured[key], budget: budget[key] });
    }
  }
  if (measured.loadErrorRate != null && measured.loadErrorRate > budget.loadTest.errorRateMax) {
    breaches.push({ metric: "loadErrorRate", measured: measured.loadErrorRate, budget: budget.loadTest.errorRateMax });
  }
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
  const incomplete = vendors
    .filter((v) => !v.exportFormat || !v.exitSteps?.length)
    .map((v) => v.vendor);
  const untested = vendors.filter((v) => !v.exportTested).map((v) => v.vendor);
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
