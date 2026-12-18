// A19: the beta-readiness check script must not exit 0 over a printed
// failure or an owner blocker it never listed. Q75 recovery, Q77 vendor
// exit and Q82 game days were printed but did not gate the exit code,
// and none of them reached the blocker list.
import test from "node:test";
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { checkExitCode, collectBlockers } from "../scripts/check.mjs";

const ok = { ok: true };
const allOk = { host: ok, images: ok, tunnel: ok, recovery: ok, vendors: ok, alerts: ok };

test("exit 0 only when every check is ok and no blocker remains", () => {
  assert.equal(checkExitCode(allOk, []), 0);
  assert.equal(checkExitCode(allOk, ["Q64 host not provisioned"]), 1);
  for (const key of Object.keys(allOk)) {
    assert.equal(checkExitCode({ ...allOk, [key]: { ok: false } }, []), 1, key);
  }
});

test("a missing or malformed check result exits 1, never crashes or passes", () => {
  assert.equal(checkExitCode({}, []), 1);
  assert.equal(checkExitCode(null, []), 1);
  assert.equal(checkExitCode(allOk, null), 1);
  assert.equal(checkExitCode({ ...allOk, recovery: { ok: "yes" } }, []), 1);
});

test("blocker list names recovery, vendor and game day blockers too", () => {
  const blockers = collectBlockers({
    beta: ["Q64 host not provisioned (hosting decision and spend)"],
    recovery: { ok: false, problems: ["no restore drill recorded"] },
    vendors: { ok: false, incomplete: ["database"], untested: ["telegram"] },
    gameDays: ["host-loss"],
  });
  assert.match(blockers.join("\n"), /Q64 host not provisioned/);
  assert.match(blockers.join("\n"), /Q75 recovery: no restore drill recorded/);
  assert.match(blockers.join("\n"), /Q77 vendor exit incomplete: database/);
  assert.match(blockers.join("\n"), /Q77 vendor export untested: telegram/);
  assert.match(blockers.join("\n"), /Q82 game day due: host-loss/);
  assert.deepEqual(
    collectBlockers({ beta: [], recovery: { ok: true, problems: [] }, vendors: { ok: true, incomplete: [], untested: [] }, gameDays: [] }),
    [],
  );
  assert.ok(collectBlockers({}).length > 0, "missing inputs read as blockers, not as clear");
});

test("the script itself exits 1 while owner blockers remain", () => {
  const script = fileURLToPath(new URL("../scripts/check.mjs", import.meta.url));
  const run = spawnSync(process.execPath, [script], { encoding: "utf8" });
  assert.match(run.stdout, /Q75 recovery: no restore drill recorded/);
  assert.match(run.stdout, /- Q75 recovery: no restore drill recorded/);
  assert.match(run.stdout, /- Q77 vendor export untested: /);
  assert.match(run.stdout, /- Q82 game day due: /);
  assert.equal(run.status, 1);
});
