// A21 ops refill: the beta-ops evaluators are the readers a gate trusts.
// A NaN spend, a future backup, a string "false" canary or a garbage
// allowlist expiry must never read as ok. Bad inputs fail closed, and
// honest inputs keep their old answers.
import test from "node:test";
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import {
  allowlistEntryValid, backupFreshness, canaryCheck, costCapCheck,
  doraMetrics, rotationDue, sloEvaluate,
} from "../src/ops-security.mjs";

test("cost cap blocks on unreadable spend, not only on a missing cap", () => {
  for (const spentMinor of [NaN, Infinity, -1, "900", null, undefined]) {
    const r = costCapCheck({ vendor: "gemini", spentMinor, capMinor: 1000 });
    assert.equal(r.blocked, true, `spentMinor=${String(spentMinor)}`);
    assert.equal(r.alert, true);
  }
  assert.equal(costCapCheck({ vendor: "gemini", spentMinor: 100, capMinor: "1000" }).blocked, true);
  assert.equal(costCapCheck(null).blocked, true);
  const ok = costCapCheck({ vendor: "gemini", spentMinor: 100, capMinor: 1000 });
  assert.deepEqual([ok.alert, ok.blocked, ok.ratio], [false, false, 0.1]);
});

test("SLO refuses impossible counts and unmeasured webhook times", () => {
  assert.equal(sloEvaluate({ boardOnTimeDays: 101, totalDays: 100 }).board.ok, false);
  assert.equal(sloEvaluate({ boardOnTimeDays: NaN, totalDays: 100 }).board.ok, false);
  assert.equal(sloEvaluate({ boardOnTimeDays: 99.5, totalDays: 100 }).board.ok, false);
  assert.equal(sloEvaluate({ boardOnTimeDays: -1, totalDays: 100 }).board.ok, false);
  assert.equal(sloEvaluate({ boardOnTimeDays: 99, totalDays: 100 }).board.ok, true);
  for (const webhookP95Sec of [-5, NaN, Infinity, "30"]) {
    const r = sloEvaluate({ boardOnTimeDays: 99, totalDays: 100, webhookP95Sec });
    assert.equal(r.webhookActivation.ok, false, `p95=${String(webhookP95Sec)}`);
    assert.match(r.wording, /not yet measured/);
  }
  assert.equal(sloEvaluate({ webhookP95Sec: 30 }).webhookActivation.ok, true);
  assert.equal(sloEvaluate(null).board.ok, false);
});

test("DORA prints not measured over bad inputs, never a made-up rate", () => {
  assert.equal(doraMetrics({ deploys: NaN, days: 28 }).deployFrequencyPerWeek, null);
  assert.equal(doraMetrics({ deploys: -4, days: 28 }).deployFrequencyPerWeek, null);
  assert.equal(doraMetrics({ deploys: 4, days: "28" }).deployFrequencyPerWeek, null);
  assert.equal(doraMetrics({ deploys: 4, days: 28, changeFailures: 5 }).changeFailureRate, null);
  assert.equal(doraMetrics({ deploys: 4, days: 28, changeFailures: NaN }).changeFailureRate, null);
  assert.equal(doraMetrics({ leadTimeHours: [2, NaN] }).leadTimeHoursAvg, null);
  assert.equal(doraMetrics({ leadTimeHours: [2, -1] }).leadTimeHoursAvg, null);
  assert.equal(doraMetrics({ restoreHours: "3" }).restoreHoursAvg, null);
  assert.deepEqual(doraMetrics(null), {
    deployFrequencyPerWeek: null, leadTimeHoursAvg: null,
    changeFailureRate: null, restoreHoursAvg: null,
  });
  const ok = doraMetrics({ deploys: 4, days: 28, leadTimeHours: [2, 4], changeFailures: 1, restoreHours: [1] });
  assert.deepEqual(ok, {
    deployFrequencyPerWeek: 1, leadTimeHoursAvg: 3,
    changeFailureRate: 0.25, restoreHoursAvg: 1,
  });
});

test("backup freshness and rotation alert on future dates and bad bars", () => {
  const now = "2026-12-18T00:00:00Z";
  assert.equal(backupFreshness({ lastBackupAt: "2026-12-19T00:00:00Z", now }).alert, true);
  assert.equal(backupFreshness({ lastBackupAt: "2026-12-17T23:00:00Z", now, maxAgeHours: NaN }).alert, true);
  assert.equal(backupFreshness({ lastBackupAt: "2026-12-17T23:00:00Z", now, maxAgeHours: "25" }).alert, true);
  assert.equal(backupFreshness({ lastBackupAt: "2026-12-17T23:00:00Z", now: "junk" }).alert, true);
  assert.equal(backupFreshness({ lastBackupAt: "2026-12-17T23:00:00Z", now }).alert, false);
  assert.equal(rotationDue({ name: "X", lastRotated: "2027-01-01", now }).due, true);
  assert.equal(rotationDue({ name: "X", lastRotated: "2026-12-01", now, maxAgeDays: NaN }).due, true);
  assert.equal(rotationDue({ name: "X", lastRotated: "2026-12-01", now }).due, false);
});

test("canary needs true booleans and allowlist needs a real expiry", () => {
  assert.equal(canaryCheck({ goldenSlipOk: "false", testPaymentOk: "false" }).ok, false);
  assert.equal(canaryCheck({ goldenSlipOk: 1, testPaymentOk: 1 }).ok, false);
  assert.equal(canaryCheck({ goldenSlipOk: true, testPaymentOk: true }).ok, true);
  const pinned = {
    sha256: createHash("sha256").update("fixture text").digest("hex"),
    expires: "2027-01-15", owner: "@ArchibongHQ",
  };
  assert.equal(allowlistEntryValid(pinned, "fixture text", new Date("2026-12-18")), true);
  assert.equal(allowlistEntryValid({ ...pinned, expires: "not-a-date" }, "fixture text", new Date("2026-12-18")), false);
  assert.equal(allowlistEntryValid({ ...pinned, expires: "2027-13-40" }, "fixture text", new Date("2026-12-18")), false);
  assert.equal(allowlistEntryValid(pinned, "fixture text", new Date("junk")), false);
  assert.equal(allowlistEntryValid({ ...pinned, owner: "  " }, "fixture text", new Date("2026-12-18")), false);
});
