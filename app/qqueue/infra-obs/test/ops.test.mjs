import { test } from "node:test";
import assert from "node:assert/strict";
import { auditR2, watchdogState, semanticBoardCheck, checkRecovery, checkPerfBudget, checkVendorExit, RECOVERY_TARGETS } from "../src/ops.mjs";

test("Q73 R2 audit finds orphans, expired and bad prefixes", () => {
  const objects = [
    { key: "boards/2026-12-16.json", sizeBytes: 100, lastModifiedIso: "2026-12-16T00:00:00Z" },
    { key: "boards/orphan.json", sizeBytes: 50, lastModifiedIso: "2026-12-16T00:00:00Z" },
    { key: "exports/old.csv", sizeBytes: 10, lastModifiedIso: "2026-10-01T00:00:00Z" },
    { key: "random/file.txt", sizeBytes: 1, lastModifiedIso: "2026-12-16T00:00:00Z" },
  ];
  const r = auditR2(objects, new Set(["boards/2026-12-16.json", "exports/old.csv"]), "2026-12-16T00:00:00Z");
  assert.deepEqual(r.orphans, ["boards/orphan.json"]);
  assert.deepEqual(r.expired, ["exports/old.csv"]);
  assert.deepEqual(r.badPrefix, ["random/file.txt"]);
  assert.equal(r.ok, false);
  assert.equal(r.totalBytes, 161);
});

test("Q74 watchdog states: pending, late, missing, withheld, delivered", () => {
  assert.equal(watchdogState({ slotWat: "07:00", nowWat: "07:10" }).state, "pending");
  assert.equal(watchdogState({ slotWat: "07:00", nowWat: "07:25" }).state, "late");
  const missing = watchdogState({ slotWat: "07:00", nowWat: "08:05" });
  assert.equal(missing.state, "missing");
  assert.equal(missing.escalate, true);
  assert.equal(watchdogState({ slotWat: "07:00", nowWat: "07:05", withheld: true }).state, "withheld");
  assert.equal(watchdogState({ slotWat: "07:00", nowWat: "07:30", deliveredAtWat: "07:12" }).state, "delivered");
  assert.equal(watchdogState({ slotWat: "07:00", nowWat: "07:30", deliveredAtWat: "07:25" }).state, "delivered-late");
});

test("Q74 watchdog refuses unreadable times instead of reading pending", () => {
  // A garbage clock used to give waitedMinutes NaN, state pending,
  // escalate false: a missing board that never pages anyone.
  assert.throws(() => watchdogState({ slotWat: "07:00", nowWat: "garbage" }), /nowWat must be HH:MM/);
  assert.throws(() => watchdogState({ slotWat: "25:99", nowWat: "07:10" }), /slotWat must be HH:MM/);
  assert.throws(() => watchdogState({ slotWat: "07:00", nowWat: "07:30", deliveredAtWat: "7am" }), /deliveredAtWat must be HH:MM/);
  assert.throws(() => watchdogState({ slotWat: "07:00", nowWat: null, withheld: true }), /nowWat must be HH:MM/);
});

test("Q74 semantic check refuses a bad clock and fractional counts", () => {
  assert.throws(
    () => semanticBoardCheck({ fixturesAcquired: 10, selectionsAssigned: 5, bundlePublished: false, nowWat: "garbage" }),
    /nowWat must be HH:MM/,
  );
  const frac = semanticBoardCheck({ fixturesAcquired: 0.5, selectionsAssigned: Number.NaN, bundlePublished: true, nowWat: "06:00" });
  assert.equal(frac.ok, false);
  assert.equal(frac.escalate, true);
  assert.match(frac.problems.join(), /positive integer/);
});

test("Q75 recovery refuses unreadable, future and NaN inputs", () => {
  const drilled = { ...RECOVERY_TARGETS, lastRestoreDrillIso: "2026-12-10T00:00:00Z" };
  assert.match(checkRecovery({ ...drilled, lastRestoreDrillIso: "garbage" }, "2026-12-16T00:00:00Z").problems.join(), /unreadable/);
  assert.match(checkRecovery({ ...drilled, lastRestoreDrillIso: "2027-01-01T00:00:00Z" }, "2026-12-16T00:00:00Z").problems.join(), /future/);
  assert.equal(checkRecovery(drilled, "garbage").ok, false);
  assert.equal(checkRecovery({ ...drilled, backupCadenceHours: Number.NaN }, "2026-12-16T00:00:00Z").ok, false);
  assert.equal(checkRecovery({ ...drilled, restoreDrillEveryDays: 0 }, "2026-12-16T00:00:00Z").ok, false);
});

test("Q75 recovery needs a fresh restore drill and cadence inside RPO", () => {
  assert.match(checkRecovery(RECOVERY_TARGETS, "2026-12-16T00:00:00Z").problems.join(), /no restore drill/);
  const drilled = { ...RECOVERY_TARGETS, lastRestoreDrillIso: "2026-12-10T00:00:00Z" };
  assert.equal(checkRecovery(drilled, "2026-12-16T00:00:00Z").ok, true);
  assert.equal(checkRecovery(drilled, "2027-04-01T00:00:00Z").ok, false); // quarterly drill overdue
  assert.equal(checkRecovery({ ...drilled, backupCadenceHours: 48 }, "2026-12-16T00:00:00Z").ok, false);
});

test("Q76 perf budget flags breaches only", () => {
  assert.equal(checkPerfBudget({ lcpMs: 2000, cls: 0.05 }).ok, true);
  const r = checkPerfBudget({ lcpMs: 4000, jsBundleKbGzip: 350, loadErrorRate: 0.05 });
  assert.equal(r.ok, false);
  assert.deepEqual(r.breaches.map((b) => b.metric), ["lcpMs", "jsBundleKbGzip", "loadErrorRate"]);
});

test("Q77 vendor exit complete but honestly untested", () => {
  const r = checkVendorExit();
  assert.equal(r.ok, true);
  assert.equal(r.untested.length, 5);
  assert.equal(checkVendorExit([{ vendor: "x", exportFormat: "", exitSteps: [], exportTested: true }]).ok, false);
});

// A15 ops refill, Q73/Q76/Q77 remainder: these three evaluators still
// read bad input as healthy. An unreadable audit clock made nothing
// expire, NaN perf numbers breached nothing, and an empty vendor list
// read as a complete exit plan.
test("Q73 R2 audit fails closed on bad clock, dates, sizes and breaches", () => {
  const now = "2026-12-16T00:00:00Z";
  const good = [{ key: "boards/a.json", sizeBytes: 10, lastModifiedIso: now }];
  assert.equal(auditR2(good, new Set(["boards/a.json"]), now).ok, true);
  // Orphan or expired alone is a breach, not ok.
  assert.equal(auditR2(good, new Set(), now).ok, false);
  const old = [{ key: "screenshots/a.png", sizeBytes: 1, lastModifiedIso: "2026-12-01T00:00:00Z" }];
  assert.equal(auditR2(old, new Set(["screenshots/a.png"]), now).ok, false);
  assert.throws(() => auditR2(good, new Set(), "garbage"), /now/);
  assert.throws(() => auditR2("boards/a.json", new Set(), now), /objects/);
  assert.throws(() => auditR2(good, ["boards/a.json"], now), /referenced/);
  for (const bad of [
    { key: "boards/a.json", sizeBytes: Number.NaN, lastModifiedIso: now },
    { key: "boards/a.json", sizeBytes: -5, lastModifiedIso: now },
    { key: "boards/a.json", sizeBytes: 10, lastModifiedIso: "garbage" },
    { key: "boards/a.json", sizeBytes: 10, lastModifiedIso: "2027-01-01T00:00:00Z" },
    { key: 42, sizeBytes: 10, lastModifiedIso: now },
  ]) {
    const r = auditR2([bad], new Set(["boards/a.json"]), now);
    assert.equal(r.ok, false);
    assert.equal(r.invalid.length, 1);
  }
  const dup = auditR2([...good, ...good], new Set(["boards/a.json"]), now);
  assert.equal(dup.ok, false);
  assert.deepEqual(dup.invalid, ["boards/a.json"]);
});

test("Q76 perf budget fails closed on NaN, negative and empty measures", () => {
  for (const measured of [
    { lcpMs: Number.NaN },
    { lcpMs: -1 },
    { lcpMs: "fast" },
    { loadErrorRate: 2 },
    { loadErrorRate: Number.NaN },
    {},
    { lcpMS: 100 },
    null,
  ]) {
    assert.throws(() => checkPerfBudget(measured), /measured|lcpMs|loadErrorRate/);
  }
  assert.equal(checkPerfBudget({ cls: 0 }).ok, true);
});

test("Q77 vendor exit fails closed on empty and mistyped entries", () => {
  assert.throws(() => checkVendorExit([]), /vendors/);
  assert.throws(() => checkVendorExit("host"), /vendors/);
  for (const v of [
    { vendor: "x", exportFormat: { dump: true }, exitSteps: ["go"], exportTested: true },
    { vendor: "x", exportFormat: "dump", exitSteps: [42], exportTested: true },
    { vendor: "x", exportFormat: "dump", exitSteps: ["  "], exportTested: true },
    { vendor: "x", exportFormat: "dump", exitSteps: ["go"], exportTested: "false" },
    { vendor: "", exportFormat: "dump", exitSteps: ["go"], exportTested: true },
  ]) {
    assert.equal(checkVendorExit([v]).ok, false);
  }
  const dup = checkVendorExit([
    { vendor: "x", exportFormat: "dump", exitSteps: ["go"], exportTested: true },
    { vendor: "x", exportFormat: "dump", exitSteps: ["go"], exportTested: true },
  ]);
  assert.equal(dup.ok, false);
});
